"""Regression tests for canonical external memory push identity across proactive, journal, and shared experience."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from types import SimpleNamespace as NS
import unittest

from astrbot_host.multi_session import MultiHostSession
from companion_v2.adapters.astrbot.memory_providers import ExternalMemoryProviderRegistry
from companion_v2.adapters.astrbot.memory_push import (
    PUSH_SOURCE_PLUGIN,
    canonical_astrbot_session_id,
    memory_push_provider,
)
from companion_v2.capabilities.memory_push import (
    PUSH_PERSONA_LIFE,
    PUSH_PROACTIVE_MESSAGE,
    PUSH_SHARED_EXPERIENCE,
    MemoryPushRecord,
    push_memory_id,
    resolve_push_user_name,
    sanitize_memory_push_id,
    sanitize_memory_push_name,
)
from companion_v2.execution.models import TaskContext, encode
from companion_v2.foundation.refs import AudienceRef, ScopeKind, ScopeRef, SubjectKind, SubjectRef
from companion_v2.identity_policy.models import AuthenticatedHostPrincipal, ResolvedIdentity, RoleBinding
from companion_v2.memory.person.access import OWNER as PERSON_OWNER, card_id, owner_key
from companion_v2.memory.person.models import KIND as PERSON_KIND, empty_document
from companion_v2.relationships.profile import (
    GROUP as REL_GROUP,
    RelationshipProfileConfigurationOwner,
    configuration_fields as rel_fields,
    target_for as rel_target_for,
)
from tests.proactive_support import ContactFixture
from tests.test_management_access import NOW, ROLE, SCOPE
from tests.test_memory_linkage import MemoryPluginDeclaration


def _make_context(
    *,
    platform="onebot_qq",
    kind=ScopeKind.PRIVATE,
    native_scope_id="200",
    bot_id="bot-1",
    account_id="100",
    conversation_id="conv-1",
    session_id="200",
    role_id="persona-star",
):
    scope = ScopeRef("inst-1", platform, kind, native_scope_id, bot_id, account_id, conversation_id, session_id)
    subject = SubjectRef("inst-1", SubjectKind.HUMAN, "user-200")
    principal = AuthenticatedHostPrincipal("inst-1", "astrbot", platform, native_scope_id, bot_id, account_id)
    actor = ResolvedIdentity(principal=principal, subject=subject, binding_id="bind-1", binding_revision=1, policy_revision=1)
    role = SubjectRef("inst-1", SubjectKind.BOT, role_id)
    binding = RoleBinding(scope=scope, role=role, revision=1)
    return TaskContext(actor=actor, role_binding=binding, audience=AudienceRef(scope, (subject,)))


class CanonicalSessionAndSanitizerTests(unittest.TestCase):
    def test_canonical_astrbot_session_id_handles_private_group_wechat_and_idempotency(self):
        priv_qq = ScopeRef("inst-1", "onebot_qq", ScopeKind.PRIVATE, "200", "bot-1", "100", "conv-1", "200")
        self.assertEqual(canonical_astrbot_session_id(priv_qq), "onebot_qq:FriendMessage:200")

        # WeChat Native session_id may contain colons internally; must still wrap with platform:FriendMessage:.
        priv_wx = ScopeRef("inst-1", "wx-main", ScopeKind.PRIVATE, "wxid_peer", "bot-wx", "wxid_bot", "c1", "acct1:wxid_peer")
        self.assertEqual(canonical_astrbot_session_id(priv_wx), "wx-main:FriendMessage:acct1:wxid_peer")

        # Already-canonical session_id is idempotent (no double prefix).
        already = ScopeRef("inst-1", "onebot_qq", ScopeKind.PRIVATE, "200", "bot-1", "100", "c1", "onebot_qq:FriendMessage:200")
        self.assertEqual(canonical_astrbot_session_id(already), "onebot_qq:FriendMessage:200")

        # Group scope maps cleanly to GroupMessage.
        grp = ScopeRef("inst-1", "onebot_qq", ScopeKind.GROUP, "9001", "bot-1", "100", "cg1", "9001")
        self.assertEqual(canonical_astrbot_session_id(grp), "onebot_qq:GroupMessage:9001")

        # Unresolved private scope falls back to native_scope_id.
        unresolved = ScopeRef("inst-1", "onebot_qq", ScopeKind.PRIVATE, "200")
        self.assertEqual(canonical_astrbot_session_id(unresolved), "onebot_qq:FriendMessage:200")

        # Non-chat scopes & None return empty string.
        sys_scope = ScopeRef("inst-1", "onebot_qq", ScopeKind.SYSTEM, "sys-1")
        self.assertEqual(canonical_astrbot_session_id(sys_scope), "")
        self.assertEqual(canonical_astrbot_session_id(None), "")

    def test_sanitizers_never_emit_unknown_sentinels(self):
        for bad in ("unknown", "UNKNOWN", " Unknown ", "none", "null", "n/a", "未知", "未知用户", "", "   ", None):
            self.assertEqual(sanitize_memory_push_name(bad), "")
        for bad_id in ("unknown", "UNKNOWN", "none", "null", "", "   ", None):
            self.assertEqual(sanitize_memory_push_id(bad_id), "")
        self.assertEqual(sanitize_memory_push_name("  阿星  "), "阿星")


class MemoryPushAdapterIdentityTests(MemoryPluginDeclaration, unittest.IsolatedAsyncioTestCase):
    async def test_video_watch_push_keeps_attribution_in_both_bridge_paths(self):
        plugin = object()
        native = NS(get_all_stars=lambda: [NS(star_cls=plugin, activated=True)])
        registry = ExternalMemoryProviderRegistry(native)
        self.addCleanup(registry.close)
        writes = []

        async def write(payload):
            writes.append(payload)
            return payload["memory_id"]

        registry.register("memory_companion", plugin=plugin, write=write)
        record = MemoryPushRecord(memory_id="watch-receipt", content="电影里的乘客收到了巧克力。",
                                  tags=("video_watch",), metadata=(("event_type", "video_watch"),))
        self.assertEqual(await memory_push_provider(native).push(record), record.memory_id)
        bridge = self.live_plugin()
        await memory_push_provider(None).push(record)
        legacy = bridge.only("record_persona_life")
        self.assertEqual(writes[0]["content"], legacy["content"])
        self.assertTrue(writes[0]["content"].startswith("观看记录。"))
        self.assertIn(record.content, writes[0]["content"])

    async def test_proactive_push_canonicalizes_and_enriches_both_registered_write_and_legacy_bridge(self):
        ctx = _make_context()
        record = MemoryPushRecord(
            memory_id=push_memory_id(PUSH_PROACTIVE_MESSAGE, "proactive", "contact-1"),
            content="我主动说过：今天记得早点休息呀。",
            kind=PUSH_PROACTIVE_MESSAGE,
            scope="private",
            session_id="private_companion_v2:proactive:200",
            platform="onebot_qq",
            occurred_at="2026-11-30T10:00:00+00:00",
            tags=("proactive", "proactive_message", "bot_action"),
            metadata=(("event_type", "proactive_message"), ("clean_visible_text", "今天记得早点休息呀。")),
            confidence=0.92,
            importance=0.58,
            context=ctx,
        )
        resolver = lambda _ctx: {"persona_id": "星野", "bot_name": "星野", "user_name": "阿星"}

        # 1. Registered external write provider path (MemoryCompanion CompanionMemoryLinkage._write).
        plugin = object()
        native = NS(get_all_stars=lambda: [NS(star_cls=plugin, activated=True)])
        registry = ExternalMemoryProviderRegistry(native)
        self.addCleanup(registry.close)
        captured_writes = []

        async def write_cb(payload):
            captured_writes.append(payload)
            return payload["memory_id"]

        registry.register("memory_companion", plugin=plugin, write=write_cb, handles_model_memory=True)
        port_registered = memory_push_provider(native, identity_resolver=resolver)
        self.assertEqual(await port_registered.push(record), record.memory_id)
        self.assertEqual(len(captured_writes), 1)
        written = captured_writes[0]
        self.assertEqual(written["session_id"], "onebot_qq:FriendMessage:200")
        self.assertEqual(written["platform"], "onebot_qq")
        self.assertEqual(written["visibility"], "private_pair")
        self.assertEqual(written["subject"], {"kind": "bot", "id": "100", "name": "星野", "role": "companion"})
        self.assertEqual(written["object"], {"kind": "user", "id": "200", "name": "阿星", "role": "proactive_target"})
        meta = written["metadata"]
        self.assertEqual(meta["user_id"], "200")
        self.assertEqual(meta["user_name"], "阿星")
        self.assertEqual(meta["owner_bot_id"], "100")
        self.assertEqual(meta["bot_id"], "100")
        self.assertEqual(meta["v2_derived_bot_id"], "bot-1")
        self.assertEqual(meta["persona_id"], "星野")
        self.assertEqual(meta["bot_name"], "星野")
        self.assertEqual(meta["role_id"], "persona-star")
        self.assertEqual(meta["synthetic_session_id"], "private_companion_v2:proactive:200")

        # 2. Legacy bridge path (owner.handle.record_proactive_message).
        bridge = self.live_plugin()
        port_legacy = memory_push_provider(None, identity_resolver=resolver)
        self.assertIsNotNone(await port_legacy.push(record))
        call = bridge.only("record_proactive_message")
        kw = call["kwargs"]
        self.assertEqual(kw["session_id"], "onebot_qq:FriendMessage:200")
        self.assertEqual(kw["visibility"], "private_pair")
        self.assertEqual(kw["subject"], {"kind": "bot", "id": "100", "name": "星野", "role": "companion"})
        self.assertEqual(kw["object"], {"kind": "user", "id": "200", "name": "阿星", "role": "proactive_target"})
        self.assertEqual(kw["metadata"]["user_id"], "200")
        self.assertEqual(kw["metadata"]["user_name"], "阿星")
        self.assertEqual(kw["metadata"]["owner_bot_id"], "100")
        self.assertEqual(kw["metadata"]["persona_id"], "星野")
        self.assertEqual(kw["metadata"]["synthetic_session_id"], "private_companion_v2:proactive:200")

    async def test_proactive_group_and_unknown_name_sanitization_and_failing_resolver(self):
        # Private push with literal "unknown" in metadata and failing identity_resolver.
        priv_ctx = _make_context()
        priv_rec = MemoryPushRecord(
            memory_id=push_memory_id(PUSH_PROACTIVE_MESSAGE, "proactive", "contact-unknown"),
            content="我主动说过：晚上好。",
            kind=PUSH_PROACTIVE_MESSAGE,
            scope="private",
            session_id="private_companion_v2:proactive:200",
            platform="onebot_qq",
            metadata=(("user_name", "unknown"), ("persona_id", "[%None]")),
            context=priv_ctx,
        )
        bridge = self.live_plugin()

        def broken_resolver(_ctx):
            raise RuntimeError("resolver boom")

        port = memory_push_provider(None, identity_resolver=broken_resolver)
        self.assertIsNotNone(await port.push(priv_rec))
        kw = bridge.calls[-1]["kwargs"]
        self.assertEqual(kw["session_id"], "onebot_qq:FriendMessage:200")
        self.assertNotIn("user_name", kw["metadata"])
        self.assertNotIn("persona_id", kw["metadata"])
        self.assertEqual(kw["object"]["name"], "")
        self.assertNotIn("unknown", json.dumps(kw, ensure_ascii=False).lower())

        # Group proactive push maps to GroupMessage + group object.
        grp_ctx = _make_context(kind=ScopeKind.GROUP, native_scope_id="9001", session_id="9001")
        grp_rec = MemoryPushRecord(
            memory_id=push_memory_id(PUSH_PROACTIVE_MESSAGE, "proactive", "contact-grp"),
            content="我主动说过：大家晚上好。",
            kind=PUSH_PROACTIVE_MESSAGE,
            scope="group",
            session_id="private_companion_v2:proactive:9001",
            platform="onebot_qq",
            context=grp_ctx,
        )
        self.assertIsNotNone(await port.push(grp_rec))
        grp_kw = bridge.calls[-1]["kwargs"]
        self.assertEqual(grp_kw["session_id"], "onebot_qq:GroupMessage:9001")
        self.assertEqual(grp_kw["group_id"], "9001")
        self.assertEqual(grp_kw["object"], {"kind": "group", "id": "9001", "role": "proactive_target"})

    async def test_persona_life_preserves_journal_session_id_while_enriching_bot_and_persona(self):
        ctx = _make_context()
        record = MemoryPushRecord(
            memory_id=push_memory_id(PUSH_PERSONA_LIFE, "journal", "diary-1"),
            content="我在 2026-11-30 写下了日记（随记）：今天练了半小时琴。",
            kind=PUSH_PERSONA_LIFE,
            scope="unknown",
            session_id="private_companion_v2:journal:diary",
            tags=("journal", "diary", "persona_life"),
            metadata=(("journal_kind", "diary"), ("local_date", "2026-11-30")),
            context=ctx,
        )
        bridge = self.live_plugin()
        port = memory_push_provider(None, identity_resolver=lambda _c: {"persona_id": "星野", "bot_name": "星野"})
        self.assertIsNotNone(await port.push(record))
        kw = bridge.only("record_persona_life")["kwargs"]
        self.assertEqual(kw["scope"], "unknown")
        self.assertEqual(kw["session_id"], "private_companion_v2:journal:diary")
        self.assertEqual(kw["visibility"], "bot_self")
        self.assertEqual(kw["platform"], "onebot_qq")
        self.assertEqual(kw["metadata"]["owner_bot_id"], "100")
        self.assertEqual(kw["metadata"]["bot_id"], "100")
        self.assertEqual(kw["metadata"]["v2_derived_bot_id"], "bot-1")
        self.assertEqual(kw["metadata"]["persona_id"], "星野")
        self.assertEqual(kw["metadata"]["role_id"], "persona-star")
        self.assertEqual(kw["subject"], {"kind": "bot", "id": "100", "name": "星野", "role": "companion"})

    async def test_shared_experience_enriches_user_name_and_persona_and_rejects_unknown(self):
        ctx = _make_context()
        record = MemoryPushRecord(
            memory_id=push_memory_id(PUSH_SHARED_EXPERIENCE, "together_room", "room-1"),
            content="我们一起看完了一段钢琴演出。",
            kind=PUSH_SHARED_EXPERIENCE,
            scope="private",
            session_id="onebot_qq:FriendMessage:200",
            platform="onebot_qq",
            visibility="private_owner",
            metadata=(
                ("source", "together_room"),
                ("visibility", "private_owner"),
                ("memory_type", "shared_watch"),
                ("user_id", "200"),
                ("user_name", "unknown"),
                ("bot_id", "bot-1"),
                ("owner_bot_id", "100"),
            ),
            context=ctx,
        )
        plugin = object()
        native = NS(get_all_stars=lambda: [NS(star_cls=plugin, activated=True)])
        registry = ExternalMemoryProviderRegistry(native)
        self.addCleanup(registry.close)
        captured = []

        async def write_cb(payload):
            captured.append(payload)
            return payload["memory_id"]

        registry.register("memory_companion", plugin=plugin, write=write_cb, handles_model_memory=True)
        port = memory_push_provider(
            native,
            identity_resolver=lambda _c: {"persona_id": "星野", "bot_name": "星野", "user_name": "阿星"},
        )
        self.assertEqual(await port.push(record), record.memory_id)
        written = captured[0]
        self.assertEqual(written["session_id"], "onebot_qq:FriendMessage:200")
        self.assertEqual(written["visibility"], "private_pair")
        self.assertEqual(written["metadata"]["user_name"], "阿星")
        self.assertEqual(written["metadata"]["persona_id"], "星野")
        self.assertEqual(written["object"], {"kind": "user", "id": "200", "name": "阿星", "role": "shared_experience_partner"})


class ProactiveEndToEndIdentityPushTests(MemoryPluginDeclaration, ContactFixture, unittest.IsolatedAsyncioTestCase):
    async def test_proactive_contact_resolves_preferred_address_and_acquaintance_and_pushes_canonical_umo(self):
        bridge = self.live_plugin()
        app = await self.enabled(
            memory_push=memory_push_provider(
                None,
                identity_resolver=lambda _ctx: {"persona_id": "星野", "bot_name": "星野"},
            )
        )
        ctx = TaskContext(
            self.important,
            self.identity.resolve_role(SCOPE, observed_at=NOW).unwrap(),
            AudienceRef(SCOPE, (self.important.subject,)),
        )
        # Seed acquaintance card first and verify fallback when relationship profile has no nickname.
        owner = owner_key(ctx)
        doc = empty_document()
        doc["platform_nickname"] = "昵称小雨"
        with app.runtime.transaction() as conn:
            conn.execute(
                "INSERT INTO memory_views VALUES (?, ?, ?, 1, 'active', ?, ?, ?)",
                (card_id(owner), owner, PERSON_KIND, encode(doc), encode({"owner": PERSON_OWNER}), NOW.isoformat()),
            )
        self.assertEqual(resolve_push_user_name(app.runtime, ctx, at=NOW), "昵称小雨")

        # Configure authoritative relationship profile default_nickname; must override platform nickname.
        rel_owner = RelationshipProfileConfigurationOwner(app.runtime)
        rel_owner.write(
            rel_target_for(ctx),
            rel_fields(),
            changes={f"{REL_GROUP}.default_nickname": "阿星"},
            reset=(),
            expected_revision=0,
            observed_at=NOW,
        )
        self.assertEqual(resolve_push_user_name(app.runtime, ctx, at=NOW), "阿星")

        # Run real proactive contact end-to-end.
        task = (await self.contact(app)).unwrap().task
        self.assertEqual((task.state, task.effect), ("succeeded", "committed"))
        await self.delivery_state(app, task.task_id, "delivered")
        await self.until(lambda: bool(bridge.calls))
        call = bridge.only("record_proactive_message")
        kw = call["kwargs"]
        self.assertEqual(kw["session_id"], f"{SCOPE.platform}:FriendMessage:{SCOPE.session_id}")
        self.assertEqual(kw["visibility"], "private_pair")
        self.assertEqual(kw["source_plugin"], PUSH_SOURCE_PLUGIN)
        self.assertEqual(kw["metadata"]["user_id"], SCOPE.native_scope_id)
        self.assertEqual(kw["metadata"]["user_name"], "阿星")
        self.assertEqual(kw["metadata"]["owner_bot_id"], SCOPE.account_id)
        self.assertEqual(kw["metadata"]["bot_id"], SCOPE.account_id)
        self.assertEqual(kw["metadata"]["v2_derived_bot_id"], SCOPE.bot_id)
        self.assertEqual(kw["metadata"]["persona_id"], "星野")
        self.assertEqual(kw["metadata"]["role_id"], ROLE.subject_id)
        self.assertEqual(kw["metadata"]["synthetic_session_id"], f"private_companion_v2:proactive:{SCOPE.native_scope_id}")
        self.assertEqual(kw["subject"], {"kind": "bot", "id": SCOPE.account_id, "name": "星野", "role": "companion"})
        self.assertEqual(kw["object"], {"kind": "user", "id": SCOPE.native_scope_id, "name": "阿星", "role": "proactive_target"})

    def test_multi_host_session_identity_resolver_extracts_persona_and_suppresses_sentinels(self):
        ctx = _make_context(role_id="role-star")
        fake_session = NS(
            bridge=NS(
                personas={
                    ("bot-1", "星野"): NS(bot_id="bot-1", persona_id="星野", role=NS(subject_id="role-star")),
                }
            ),
            settings=NS(personas=()),
            runtime=None,
            now=lambda: datetime(2026, 11, 30, 10, 0, tzinfo=timezone.utc),
        )
        resolved = MultiHostSession._memory_push_identity(fake_session, ctx)
        self.assertEqual(resolved["owner_bot_id"], "100")
        self.assertEqual(resolved["bot_id"], "100")
        self.assertEqual(resolved["v2_derived_bot_id"], "bot-1")
        self.assertEqual(resolved["persona_id"], "星野")
        self.assertEqual(resolved["bot_name"], "星野")
        self.assertEqual(resolved["role_id"], "role-star")
        self.assertNotIn("user_name", resolved)

        # Generic "default" persona_id stays in persona_id but never pollutes bot_name; "[%None]" is dropped.
        default_session = NS(
            bridge=NS(
                personas={
                    ("bot-1", "[%None]"): NS(bot_id="bot-1", persona_id="[%None]", role=NS(subject_id="role-none")),
                    ("bot-1", "default"): NS(bot_id="bot-1", persona_id="default", role=NS(subject_id="role-def")),
                }
            ),
            settings=NS(personas=()),
            runtime=None,
            now=lambda: datetime(2026, 11, 30, 10, 0, tzinfo=timezone.utc),
        )
        res_none = MultiHostSession._memory_push_identity(default_session, _make_context(role_id="role-none"))
        self.assertNotIn("persona_id", res_none)
        self.assertNotIn("bot_name", res_none)
        res_def = MultiHostSession._memory_push_identity(default_session, _make_context(role_id="role-def"))
        self.assertEqual(res_def["persona_id"], "default")
        self.assertNotIn("bot_name", res_def)

    async def test_resolved_runtime_self_id_precedence_and_dirty_metadata_cleanup(self):
        ctx = _make_context(platform="我的电报实例", bot_id="bot-0123456789abcdef0123456789abcdef", account_id="我的电报实例")
        plugin = object()
        native = NS(get_all_stars=lambda: [NS(star_cls=plugin, activated=True)])
        registry = ExternalMemoryProviderRegistry(native)
        self.addCleanup(registry.close)
        writes = []

        async def write_cb(payload):
            writes.append(payload)
            return payload["memory_id"]

        registry.register("memory_companion", plugin=plugin, write=write_cb, handles_model_memory=True)

        # Host-resolved runtime_self_id retains precedence over caller-supplied metadata.
        port_resolved = memory_push_provider(
            native,
            identity_resolver=lambda _c: {
                "runtime_self_id": "resolved_host_self_id",
                "owner_bot_id": "resolved_host_self_id",
                "adapter_platform_name": "telegram",
            },
        )
        rec_resolved = MemoryPushRecord(
            memory_id=push_memory_id(PUSH_PROACTIVE_MESSAGE, "proactive", "resolved-precedence"),
            content="我主动说过：晚上好。",
            kind=PUSH_PROACTIVE_MESSAGE,
            scope="private",
            session_id="我的电报实例:FriendMessage:200",
            platform="我的电报实例",
            metadata=(("runtime_self_id", "caller_meta_self_id"),),
            context=ctx,
        )
        self.assertEqual(await port_resolved.push(rec_resolved), rec_resolved.memory_id)
        written = writes[-1]
        self.assertEqual(written["metadata"]["runtime_self_id"], "resolved_host_self_id")
        self.assertEqual(written["metadata"]["owner_bot_id"], "resolved_host_self_id")
        self.assertEqual(written["metadata"]["bot_id"], "resolved_host_self_id")
        self.assertEqual(written["subject"]["id"], "resolved_host_self_id")

        # Empty, whitespace, sentinel, or V2-derived metadata["runtime_self_id"] must be popped
        # when no concrete runtime_self_id is available.
        port_empty = memory_push_provider(
            native,
            identity_resolver=lambda _c: {"adapter_platform_name": "telegram"},
        )
        for dirty in ("", "   ", "self", "bot", "bot-0123456789abcdef0123456789abcdef"):
            with self.subTest(dirty=dirty):
                rec_dirty = MemoryPushRecord(
                    memory_id=push_memory_id(PUSH_PROACTIVE_MESSAGE, "proactive", f"dirty-{dirty}"),
                    content="我主动说过：晚安。",
                    kind=PUSH_PROACTIVE_MESSAGE,
                    scope="private",
                    session_id="我的电报实例:FriendMessage:200",
                    platform="我的电报实例",
                    metadata=(("runtime_self_id", dirty),),
                    context=ctx,
                )
                self.assertEqual(await port_empty.push(rec_dirty), rec_dirty.memory_id)
                self.assertNotIn("runtime_self_id", writes[-1]["metadata"])


if __name__ == "__main__":
    unittest.main()
