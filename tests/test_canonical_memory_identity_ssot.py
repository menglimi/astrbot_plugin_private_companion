"""Regression tests for the host-agnostic canonical memory identity contract and AstrBot SSOT."""

from __future__ import annotations

import ast
import asyncio
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

from astrbot_host.external_memory import (
    memory_read_request,
    prepare_background_external_memory,
    prepare_external_memory,
)
from astrbot_host.identity_derivation import derive_bot_id
from astrbot_host.memory_linkage import read_external_memory_summary
from astrbot_host.multi_session import MultiHostSession, MultiPrivateBridge
from astrbot_host.native_extensions.together.native_context import private_memory_session_context
from companion_v2.adapters.astrbot.memory_identity import (
    AstrBotMemoryIdentityResolver,
    adapter_platform_name_storage_key,
    resolve_astrbot_adapter_platform_name,
    resolve_astrbot_memory_identity,
    resolve_astrbot_runtime_self_id,
    runtime_self_id_storage_key,
)
from companion_v2.adapters.astrbot.memory_providers import ExternalMemoryProviderRegistry
from companion_v2.adapters.astrbot.memory_push import memory_push_provider
from companion_v2.adapters.astrbot.staging import AstrBotStagingSession, _StagingBridge
from companion_v2.capabilities.memory_identity import (
    CanonicalMemoryIdentity,
    MemoryIdentityResolver,
    resolve_canonical_memory_identity,
)
from companion_v2.capabilities.memory_push import (
    PUSH_PERSONA_LIFE,
    PUSH_PROACTIVE_MESSAGE,
    MemoryPushRecord,
    build_generated_photo_push_record,
    push_memory_id,
)
from companion_v2.execution.models import AudienceRef, TaskContext, TaskError, encode
from companion_v2.foundation.isolation import scan_source_tree
from companion_v2.foundation.refs import ScopeKind, ScopeRef, SubjectKind, SubjectRef
from companion_v2.identity_policy.models import AuthenticatedHostPrincipal, ResolvedIdentity, RoleBinding
from companion_v2.storage.runtime import StorageRuntime, guard_main_thread_sync_sqlite
from tests.test_memory_linkage import MemoryPluginDeclaration


ROOT = Path(__file__).resolve().parents[1]
NOW = datetime(2026, 12, 29, 3, 30, tzinfo=timezone.utc)


def _make_context(
    *,
    platform: str = "qq_official_channel",
    account_id: str | None = None,
    bot_id: str | None = None,
    user_id: str = "user_openid_001",
    role_id: str = "role_alpha",
    kind: ScopeKind = ScopeKind.PRIVATE,
) -> TaskContext:
    acct = platform if account_id is None else account_id
    derived = derive_bot_id(acct) if bot_id is None else bot_id
    scope = ScopeRef(
        "inst-ssot",
        platform,
        kind,
        user_id,
        derived,
        acct,
        f"conv-{kind.value}-{user_id}",
        user_id,
    )
    subject = SubjectRef("inst-ssot", SubjectKind.HUMAN, f"human:{user_id}")
    principal = AuthenticatedHostPrincipal("inst-ssot", "astrbot", platform, user_id, derived, acct)
    actor = ResolvedIdentity(principal, subject, "bind-ssot", 1, 1)
    role = SubjectRef("inst-ssot", SubjectKind.BOT, role_id)
    return TaskContext(actor, RoleBinding(scope, role, 1), AudienceRef(scope, (subject,)))


def _sqlite_authority(runtime: StorageRuntime):
    def _read(key: str):
        row = runtime.read_one("SELECT value FROM runtime_metadata WHERE key = ?", (key,))
        if row is None:
            return None
        import json

        return json.loads(row["value"])

    def _write(key: str, value):
        with runtime.transaction() as conn:
            conn.execute(
                "INSERT INTO runtime_metadata(key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, encode(value)),
            )

    return NS(read=_read, write=_write)


class PureDomainContractAndPurityTests(unittest.TestCase):
    def test_pure_domain_memory_modules_have_zero_astrbot_or_host_imports(self):
        pure_files = tuple(sorted((ROOT / "companion_v2/capabilities").glob("*.py")))
        self.assertGreaterEqual(len(pure_files), 2)
        violations = []
        for path in pure_files:
            tree = ast.parse(path.read_text(encoding="utf-8-sig"), filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        if alias.name.split(".", 1)[0] in {"astrbot", "astrbot_host"}:
                            violations.append((path.name, node.lineno, alias.name))
                elif isinstance(node, ast.ImportFrom) and node.module:
                    if node.module.split(".", 1)[0] in {"astrbot", "astrbot_host"}:
                        violations.append((path.name, node.lineno, node.module))
        self.assertEqual(violations, [], f"Forbidden host imports in pure domain: {violations}")

        report = scan_source_tree(ROOT / "companion_v2", package_name="companion_v2")
        checked = {
            "capabilities/memory_identity.py",
            "capabilities/memory_push.py",
            "adapters/astrbot/memory_identity.py",
            "adapters/astrbot/memory_push.py",
        }
        hits = [v for v in report.violations if v.relative_path.replace("\\", "/") in checked]
        self.assertEqual(hits, [], f"Isolation violations in memory identity/push modules: {hits}")

    def test_canonical_memory_identity_standalone_value_object_and_projections(self):
        derived = derive_bot_id("standalone_channel_1")
        identity = CanonicalMemoryIdentity(
            platform="matrix",
            platform_instance_id="standalone_channel_1",
            owner_bot_id=derived,
            bot_id=derived,
            runtime_self_id="@companion:example.org",
            v2_derived_bot_id=derived,
        )
        # runtime_self_id enforces alignment across owner_bot_id and bot_id.
        self.assertEqual(identity.owner_bot_id, "@companion:example.org")
        self.assertEqual(identity.bot_id, "@companion:example.org")
        self.assertEqual(identity.runtime_self_id, "@companion:example.org")
        self.assertEqual(identity.v2_derived_bot_id, derived)
        self.assertEqual(
            identity.read_identity_block(),
            {
                "platform": "matrix",
                "platform_instance_id": "standalone_channel_1",
                "owner_bot_id": "@companion:example.org",
                "bot_id": "@companion:example.org",
                "runtime_self_id": "@companion:example.org",
                "v2_derived_bot_id": derived,
            },
        )
        self.assertEqual(
            identity.write_payload_fields(),
            {
                "platform": "matrix",
                "platform_instance_id": "standalone_channel_1",
                "owner_bot_id": "@companion:example.org",
                "bot_id": "@companion:example.org",
                "runtime_self_id": "@companion:example.org",
            },
        )

        # Standalone custom resolver satisfies pure-domain MemoryIdentityResolver without AstrBot.
        class _StandaloneResolver:
            def resolve(self, context, *, record_kind="", fallback_platform="") -> CanonicalMemoryIdentity:
                return resolve_canonical_memory_identity(
                    scope=getattr(context, "scope", None),
                    record_platform=fallback_platform,
                    adapter_platform_name="standalone_ws",
                    resolved={"runtime_self_id": "ws_bot_42"},
                )

        resolver: MemoryIdentityResolver = _StandaloneResolver()
        ctx = _make_context(platform="ws_instance_1")
        resolved = resolver.resolve(ctx, record_kind=PUSH_PERSONA_LIFE)
        self.assertEqual(resolved.platform, "standalone_ws")
        self.assertEqual(resolved.platform_instance_id, "ws_instance_1")
        self.assertEqual(resolved.owner_bot_id, "ws_bot_42")
        self.assertEqual(resolved.runtime_self_id, "ws_bot_42")

        # Dirty V2 derived hash in runtime_self_id is stripped and popped from metadata.
        dirty = CanonicalMemoryIdentity(
            platform="custom_im",
            platform_instance_id="custom_channel_1",
            owner_bot_id=derived,
            runtime_self_id=derived,
            v2_derived_bot_id=derived,
        )
        self.assertEqual(dirty.runtime_self_id, "")
        meta = {"runtime_self_id": derived, "keep": "yes"}
        dirty.apply_to_metadata(meta)
        self.assertNotIn("runtime_self_id", meta)
        self.assertEqual(meta["platform_instance_id"], "custom_channel_1")
        self.assertEqual(meta["owner_bot_id"], derived)
        self.assertEqual(meta["bot_id"], derived)
        self.assertEqual(meta["v2_derived_bot_id"], derived)
        self.assertEqual(meta["keep"], "yes")


class CanonicalMemoryIdentitySSOTTests(MemoryPluginDeclaration, unittest.IsolatedAsyncioTestCase):
    async def test_provider_write_payload_emits_top_level_canonical_fields_and_cleans_dirty_runtime_id(self):
        ctx = _make_context(platform="qq_official_channel")
        derived = ctx.scope.bot_id
        qq_inst = NS(meta=lambda: NS(name="qq_official", id="qq_official_channel"))
        plugin = object()
        native = NS(
            get_all_stars=lambda: [NS(star_cls=plugin, activated=True)],
            get_platform_inst=lambda pid: qq_inst if pid == "qq_official_channel" else None,
        )
        registry = ExternalMemoryProviderRegistry(native)
        self.addCleanup(registry.close)
        writes = []

        async def write_cb(payload):
            writes.append(payload)
            return payload["memory_id"]

        registry.register("memory_companion", plugin=plugin, write=write_cb, handles_model_memory=True)

        port = memory_push_provider(
            native,
            identity_resolver=lambda _c, record_kind="": {
                "runtime_self_id": "unknown_selfid",
                "owner_bot_id": "unknown_selfid",
                "adapter_platform_name": "qq_official",
                "persona_id": "companion_star",
                "bot_name": "companion_star",
            },
        )
        dream = MemoryPushRecord(
            memory_id=push_memory_id(PUSH_PERSONA_LIFE, "journal", "dream-canonical"),
            content="昨晚梦见走在海边栈道上。",
            kind=PUSH_PERSONA_LIFE,
            scope="unknown",
            session_id="private_companion_v2:journal:dream",
            platform="qq_official_channel",
            metadata=(("runtime_self_id", "stale_caller_id"), ("journal_kind", "dream")),
            context=ctx,
        )
        self.assertEqual(await port.push(dream), dream.memory_id)
        written = writes[-1]

        # Explicit top-level canonical fields prevent v1 writers from reading raw context.scope.bot_id.
        self.assertEqual(written["platform"], "qq_official")
        self.assertEqual(written["platform_instance_id"], "qq_official_channel")
        self.assertEqual(written["owner_bot_id"], "unknown_selfid")
        self.assertEqual(written["bot_id"], "unknown_selfid")
        self.assertEqual(written["runtime_self_id"], "unknown_selfid")
        self.assertEqual(written["subject"]["id"], "unknown_selfid")
        self.assertEqual(written["metadata"]["runtime_self_id"], "unknown_selfid")
        self.assertEqual(written["metadata"]["owner_bot_id"], "unknown_selfid")
        self.assertEqual(written["metadata"]["bot_id"], "unknown_selfid")
        self.assertEqual(written["metadata"]["platform_instance_id"], "qq_official_channel")
        self.assertEqual(written["metadata"]["v2_derived_bot_id"], derived)
        # context.scope remains strictly untouched for authorization/lease verification.
        self.assertEqual(written["context"]["scope"], ctx.scope.document())
        self.assertEqual(written["context"]["scope"]["bot_id"], derived)
        self.assertEqual(written["context"]["scope"]["platform"], "qq_official_channel")

        # Dirty/empty/V2-derived metadata["runtime_self_id"] is popped and omitted from top-level payload.
        tg_ctx = _make_context(platform="tg_channel_alpha")
        tg_derived = tg_ctx.scope.bot_id
        native_no_probe = NS(get_all_stars=lambda: [NS(star_cls=plugin, activated=True)])
        reg2 = ExternalMemoryProviderRegistry(native_no_probe)
        self.addCleanup(reg2.close)
        dirty_writes = []

        async def write_dirty(payload):
            dirty_writes.append(payload)
            return payload["memory_id"]

        reg2.register("memory_companion", plugin=plugin, write=write_dirty, handles_model_memory=True)
        port_empty = memory_push_provider(
            native_no_probe,
            identity_resolver=lambda _c: {"adapter_platform_name": "telegram"},
        )
        for bad in ("", "   ", "self", "bot", "unknown", tg_derived):
            with self.subTest(bad=bad):
                rec = MemoryPushRecord(
                    memory_id=push_memory_id(PUSH_PROACTIVE_MESSAGE, "proactive", f"dirty-{bad}"),
                    content="早安问候。",
                    kind=PUSH_PROACTIVE_MESSAGE,
                    scope="private",
                    session_id="tg_channel_alpha:FriendMessage:user_openid_001",
                    platform="tg_channel_alpha",
                    metadata=(("runtime_self_id", bad),),
                    context=tg_ctx,
                )
                self.assertEqual(await port_empty.push(rec), rec.memory_id)
                last = dirty_writes[-1]
                self.assertNotIn("runtime_self_id", last)
                self.assertNotIn("runtime_self_id", last["metadata"])
                self.assertEqual(last["owner_bot_id"], tg_derived)
                self.assertEqual(last["bot_id"], tg_derived)
                self.assertEqual(last["platform"], "telegram")
                self.assertEqual(last["platform_instance_id"], "tg_channel_alpha")
                self.assertEqual(last["metadata"]["platform_instance_id"], "tg_channel_alpha")

    async def test_persists_adapter_platform_name_for_offline_dream_and_keeps_platform_instance_id(self):
        with TemporaryDirectory() as tmp:
            runtime = StorageRuntime.open(data_root=Path(tmp), installation_id="inst-ssot")
            try:
                authority = _sqlite_authority(runtime)

                # 1. Online phase: inbound QQ Official C2C & Telegram events persist BOTH runtime_self_id and adapter name.
                bridge_online = object.__new__(MultiPrivateBridge)
                bridge_online.authority = authority
                bridge_online.context = NS(get_platform_inst=lambda _pid: None)
                bridge_online._runtime_self_ids = {}

                c2c_event = NS(
                    platform_meta=NS(name="qq_official", id="qq_official_channel"),
                    message_obj=NS(type=NS(value="FriendMessage"), self_id="unknown_selfid"),
                    get_self_id=lambda: "unknown_selfid",
                )
                self.assertEqual(bridge_online.remember_runtime_self_id(c2c_event), "unknown_selfid")
                self.assertEqual(
                    authority.read(adapter_platform_name_storage_key("qq_official_channel")),
                    "qq_official",
                )
                self.assertEqual(
                    authority.read(runtime_self_id_storage_key("qq_official_channel", "qq_official_channel", "private")),
                    "unknown_selfid",
                )

                tg_event = NS(
                    platform_meta=NS(name="telegram", id="tg_channel_alpha"),
                    message_obj=NS(type=NS(value="FriendMessage"), self_id="demo_tg_bot"),
                    get_self_id=lambda: "demo_tg_bot",
                )
                self.assertEqual(bridge_online.remember_runtime_self_id(tg_event), "demo_tg_bot")
                self.assertEqual(
                    authority.read(adapter_platform_name_storage_key("tg_channel_alpha")),
                    "telegram",
                )

                # 2. Offline early-morning dream after restart: get_platform_inst returns None!
                bridge_offline = object.__new__(MultiPrivateBridge)
                bridge_offline.authority = authority
                bridge_offline.context = NS(get_platform_inst=lambda _pid: None)
                bridge_offline._runtime_self_ids = {}
                bridge_offline.personas = {}

                self.assertEqual(bridge_offline.adapter_platform_name("qq_official_channel"), "qq_official")
                self.assertEqual(
                    bridge_offline.runtime_self_id("qq_official_channel", "qq_official_channel", scope_kind="private"),
                    "unknown_selfid",
                )
                # Scope-divergent untyped isolation stays enforced even while offline.
                self.assertEqual(bridge_offline.runtime_self_id("qq_official_channel", "qq_official_channel"), "")
                self.assertEqual(bridge_offline.adapter_platform_name("tg_channel_alpha"), "telegram")
                self.assertEqual(bridge_offline.runtime_self_id("tg_channel_alpha", "tg_channel_alpha"), "demo_tg_bot")

                offline_session = NS(
                    bridge=bridge_offline,
                    settings=NS(personas=()),
                    runtime=runtime,
                    now=lambda: NOW,
                )
                ctx_qq = _make_context(platform="qq_official_channel")
                plugin = object()
                native = NS(
                    get_all_stars=lambda: [NS(star_cls=plugin, activated=True)],
                    get_platform_inst=lambda _pid: None,
                )
                registry = ExternalMemoryProviderRegistry(native)
                self.addCleanup(registry.close)
                writes = []

                async def write_cb(payload):
                    writes.append(payload)
                    return payload["memory_id"]

                registry.register("memory_companion", plugin=plugin, write=write_cb, handles_model_memory=True)
                port = memory_push_provider(
                    native,
                    identity_resolver=lambda c, record_kind="": MultiHostSession._memory_push_identity(
                        offline_session, c, record_kind=record_kind
                    ),
                )
                dream = MemoryPushRecord(
                    memory_id=push_memory_id(PUSH_PERSONA_LIFE, "journal", "offline-dream"),
                    content="凌晨四点半做了一个关于星空的梦。",
                    kind=PUSH_PERSONA_LIFE,
                    scope="unknown",
                    session_id="private_companion_v2:journal:dream",
                    platform="qq_official_channel",
                    context=ctx_qq,
                )
                self.assertEqual(await port.push(dream), dream.memory_id)
                written = writes[-1]
                # Zero flapping back to ("qq_official_channel", "bot-...")!
                self.assertEqual(written["platform"], "qq_official")
                self.assertEqual(written["platform_instance_id"], "qq_official_channel")
                self.assertEqual(written["owner_bot_id"], "unknown_selfid")
                self.assertEqual(written["bot_id"], "unknown_selfid")
                self.assertEqual(written["runtime_self_id"], "unknown_selfid")
                self.assertEqual(written["subject"]["id"], "unknown_selfid")

                # 3. Unprobed/offline fallback adapter ALWAYS preserves platform_instance_id for alias lookup.
                ctx_custom = _make_context(platform="unprobed_channel_1")
                custom_rec = MemoryPushRecord(
                    memory_id=push_memory_id(PUSH_PERSONA_LIFE, "journal", "unprobed-dream"),
                    content="今日随记。",
                    kind=PUSH_PERSONA_LIFE,
                    scope="unknown",
                    session_id="private_companion_v2:journal:diary",
                    platform="unprobed_channel_1",
                    context=ctx_custom,
                )
                self.assertEqual(await port.push(custom_rec), custom_rec.memory_id)
                fallback = writes[-1]
                self.assertEqual(fallback["platform"], "unprobed_channel_1")
                self.assertEqual(fallback["platform_instance_id"], "unprobed_channel_1")
                self.assertEqual(fallback["metadata"]["platform_instance_id"], "unprobed_channel_1")
                self.assertEqual(fallback["owner_bot_id"], ctx_custom.scope.bot_id)
                self.assertNotIn("runtime_self_id", fallback)
                self.assertNotIn("runtime_self_id", fallback["metadata"])
            finally:
                runtime.close()

    async def test_memory_push_fallback_probing_and_staging_session_identity_wiring(self):
        # 1. Direct memory_push_provider(native) with NO identity_resolver still probes runtime_self_id & adapter name!
        qq_inst = NS(meta=lambda: NS(name="qq_official", id="qq_official_channel"))
        tg_inst = NS(
            meta=lambda: NS(name="telegram", id="tg_channel_alpha"),
            application=NS(bot=NS(username="demo_tg_bot")),
        )
        plugin = object()
        native = NS(
            get_all_stars=lambda: [NS(star_cls=plugin, activated=True)],
            get_platform_inst=lambda pid: {
                "qq_official_channel": qq_inst,
                "tg_channel_alpha": tg_inst,
            }.get(pid),
        )
        registry = ExternalMemoryProviderRegistry(native)
        self.addCleanup(registry.close)
        writes = []

        async def write_cb(payload):
            writes.append(payload)
            return payload["memory_id"]

        registry.register("memory_companion", plugin=plugin, write=write_cb, handles_model_memory=True)

        # No identity_resolver at all:
        port_bare = memory_push_provider(native)
        qq_ctx = _make_context(platform="qq_official_channel")
        tg_ctx = _make_context(platform="tg_channel_alpha")
        for ctx, want_plat, want_self in (
            (qq_ctx, "qq_official", "unknown_selfid"),
            (tg_ctx, "telegram", "demo_tg_bot"),
        ):
            rec = MemoryPushRecord(
                memory_id=push_memory_id(PUSH_PERSONA_LIFE, "journal", f"bare-{want_plat}"),
                content="单会话模式下的梦境记录。",
                kind=PUSH_PERSONA_LIFE,
                scope="unknown",
                session_id="private_companion_v2:journal:dream",
                platform=ctx.scope.platform,
                context=ctx,
            )
            self.assertEqual(await port_bare.push(rec), rec.memory_id)
            written = writes[-1]
            self.assertEqual(written["platform"], want_plat)
            self.assertEqual(written["platform_instance_id"], ctx.scope.platform)
            self.assertEqual(written["owner_bot_id"], want_self)
            self.assertEqual(written["runtime_self_id"], want_self)
            self.assertEqual(written["subject"]["id"], want_self)

        # Failing identity_resolver falls back cleanly to live probing rather than degrading to bot-...
        def _boom(_ctx):
            raise RuntimeError("resolver failed")

        port_broken = memory_push_provider(native, identity_resolver=_boom)
        rec_broken = MemoryPushRecord(
            memory_id=push_memory_id(PUSH_PERSONA_LIFE, "journal", "broken-resolver"),
            content="降级探活测试。",
            kind=PUSH_PERSONA_LIFE,
            scope="unknown",
            session_id="private_companion_v2:journal:dream",
            platform="qq_official_channel",
            context=qq_ctx,
        )
        self.assertEqual(await port_broken.push(rec_broken), rec_broken.memory_id)
        self.assertEqual(writes[-1]["owner_bot_id"], "unknown_selfid")
        self.assertEqual(writes[-1]["platform"], "qq_official")

        # 2. Single-session _StagingBridge + AstrBotStagingSession._memory_push_identity persist & resolve offline too!
        with TemporaryDirectory() as tmp:
            runtime = StorageRuntime.open(data_root=Path(tmp), installation_id="inst-ssot")
            try:
                bridge = object.__new__(_StagingBridge)
                bridge.target = qq_ctx
                bridge.context = native
                bridge._identity_runtime = runtime
                bridge._runtime_self_ids = {}
                bridge._persisted_runtime_self_ids = {}
                bridge._adapter_platform_names = {}
                bridge._persisted_adapter_platform_names = {}

                staging_session = object.__new__(AstrBotStagingSession)
                staging_session._context = native
                staging_session.bridge = bridge
                staging_session.runtime = runtime
                staging_session.profile = NS(persona=NS(persona_id="companion_star"))
                staging_session.application = NS(now=lambda: NOW)

                resolved_online = staging_session._memory_push_identity(qq_ctx, record_kind=PUSH_PERSONA_LIFE)
                self.assertEqual(resolved_online["owner_bot_id"], "unknown_selfid")
                self.assertEqual(resolved_online["runtime_self_id"], "unknown_selfid")
                self.assertEqual(resolved_online["adapter_platform_name"], "qq_official")
                self.assertEqual(resolved_online["persona_id"], "companion_star")
                self.assertEqual(resolved_online["bot_name"], "companion_star")

                # Read getter does not write SQLite implicitly; explicit push/flush persists off-loop.
                staging_port = memory_push_provider(native, identity_resolver=staging_session._memory_push_identity)
                staging_rec = MemoryPushRecord(
                    memory_id=push_memory_id(PUSH_PERSONA_LIFE, "journal", "staging-online"),
                    content="单会话在线记录。",
                    kind=PUSH_PERSONA_LIFE,
                    scope="unknown",
                    session_id="private_companion_v2:journal:dream",
                    platform="qq_official_channel",
                    context=qq_ctx,
                )
                self.assertEqual(await staging_port.push(staging_rec), staging_rec.memory_id)

                # After restart with platform offline, staging still resolves from SQLite runtime_metadata!
                bridge_offline = object.__new__(_StagingBridge)
                bridge_offline.target = qq_ctx
                bridge_offline.context = NS(get_platform_inst=lambda _pid: None)
                bridge_offline._identity_runtime = runtime
                bridge_offline._runtime_self_ids = {}
                bridge_offline._persisted_runtime_self_ids = {}
                bridge_offline._adapter_platform_names = {}
                bridge_offline._persisted_adapter_platform_names = {}

                staging_offline = object.__new__(AstrBotStagingSession)
                staging_offline._context = NS(get_platform_inst=lambda _pid: None)
                staging_offline.bridge = bridge_offline
                staging_offline.runtime = runtime
                staging_offline.profile = NS(persona=NS(persona_id="companion_star"))
                staging_offline.application = NS(now=lambda: NOW)

                resolved_offline = staging_offline._memory_push_identity(qq_ctx, record_kind=PUSH_PERSONA_LIFE)
                self.assertEqual(resolved_offline["owner_bot_id"], "unknown_selfid")
                self.assertEqual(resolved_offline["runtime_self_id"], "unknown_selfid")
                self.assertEqual(resolved_offline["adapter_platform_name"], "qq_official")
            finally:
                runtime.close()

        # Static verification that staging.py wires identity_resolver into memory_push_provider.
        staging_src = (ROOT / "companion_v2/adapters/astrbot/staging.py").read_text(encoding="utf-8")
        self.assertIn("memory_push_provider(context, identity_resolver=self._memory_push_identity)", staging_src)

    async def test_group_generated_photo_persona_life_unifies_role_owner_on_qq_official(self):
        for adapter_name in ("qq_official", "qq_official_webhook"):
            with self.subTest(adapter_name=adapter_name):
                channel_id = f"{adapter_name}_channel"
                group_ctx = _make_context(
                    platform=channel_id,
                    user_id="group_openid_9001",
                    kind=ScopeKind.GROUP,
                )
                system_ctx = _make_context(
                    platform=channel_id,
                    user_id="sys_life_01",
                    kind=ScopeKind.SYSTEM,
                )
                inst = NS(meta=lambda: NS(name=adapter_name, id=channel_id))
                stored = {}
                authority = NS(
                    read=lambda k: stored.get(k),
                    write=lambda k, v: stored.__setitem__(k, v),
                )
                bridge = object.__new__(MultiPrivateBridge)
                bridge.authority = authority
                bridge.context = NS(get_platform_inst=lambda pid, i=inst, c=channel_id: i if pid == c else None)
                bridge._runtime_self_ids = {}
                bridge.personas = {}

                session = NS(bridge=bridge, settings=NS(personas=()), runtime=None, now=lambda: NOW)
                plugin = object()
                native = NS(
                    get_all_stars=lambda: [NS(star_cls=plugin, activated=True)],
                    get_platform_inst=lambda pid, i=inst, c=channel_id: i if pid == c else None,
                )
                registry = ExternalMemoryProviderRegistry(native)
                self.addCleanup(registry.close)
                writes = []

                async def write_cb(payload):
                    writes.append(payload)
                    return payload["memory_id"]

                registry.register("memory_companion", plugin=plugin, write=write_cb, handles_model_memory=True)
                port = memory_push_provider(
                    native,
                    identity_resolver=lambda c, record_kind="": MultiHostSession._memory_push_identity(
                        session, c, record_kind=record_kind
                    ),
                )

                # Case A: group generated_photo BEFORE any group event cached -> must NOT fall back to bot-...!
                photo_rec = build_generated_photo_push_record(
                    group_ctx, artifact_id="art-grp-1", caption="窗边夕阳"
                )
                self.assertIsNotNone(photo_rec)
                self.assertEqual(photo_rec.kind, PUSH_PERSONA_LIFE)
                self.assertEqual(photo_rec.visibility, "bot_self")
                self.assertEqual(await port.push(photo_rec), photo_rec.memory_id)
                self.assertEqual(writes[-1]["owner_bot_id"], "unknown_selfid")
                self.assertEqual(writes[-1]["runtime_self_id"], "unknown_selfid")
                self.assertEqual(writes[-1]["subject"]["id"], "unknown_selfid")
                self.assertEqual(writes[-1]["platform"], adapter_name)

                # Case B: AFTER a group event caches group_bot_openid_88 -> PUSH_PERSONA_LIFE STILL unifies to unknown_selfid!
                grp_event = NS(
                    platform_meta=NS(name=adapter_name, id=channel_id),
                    message_obj=NS(type=NS(value="GroupMessage"), self_id="group_bot_openid_88", group_id="group_openid_9001"),
                    get_self_id=lambda: "group_bot_openid_88",
                )
                self.assertEqual(bridge.remember_runtime_self_id(grp_event), "group_bot_openid_88")
                photo_rec_2 = build_generated_photo_push_record(
                    group_ctx, artifact_id="art-grp-2", caption="雨后咖啡馆"
                )
                self.assertEqual(await port.push(photo_rec_2), photo_rec_2.memory_id)
                self.assertEqual(writes[-1]["owner_bot_id"], "unknown_selfid")
                self.assertEqual(writes[-1]["runtime_self_id"], "unknown_selfid")
                self.assertEqual(writes[-1]["subject"]["id"], "unknown_selfid")

                # Even with a legacy 1-arg identity_resolver wrapper, AstrBotMemoryPush unifies PUSH_PERSONA_LIFE!
                port_legacy_1arg = memory_push_provider(
                    native,
                    identity_resolver=lambda c: MultiHostSession._memory_push_identity(session, c),
                )
                self.assertEqual(await port_legacy_1arg.push(photo_rec_2), photo_rec_2.memory_id)
                self.assertEqual(writes[-1]["owner_bot_id"], "unknown_selfid")
                self.assertEqual(writes[-1]["runtime_self_id"], "unknown_selfid")

                # Case C: Untyped/SYSTEM-scope PUSH_PERSONA_LIFE also unifies to unknown_selfid.
                sys_life = MemoryPushRecord(
                    memory_id=push_memory_id(PUSH_PERSONA_LIFE, "journal", f"sys-{adapter_name}"),
                    content="角色独立生活随笔。",
                    kind=PUSH_PERSONA_LIFE,
                    scope="unknown",
                    session_id="private_companion_v2:journal:diary",
                    platform=channel_id,
                    context=system_ctx,
                )
                self.assertEqual(await port.push(sys_life), sys_life.memory_id)
                self.assertEqual(writes[-1]["owner_bot_id"], "unknown_selfid")
                self.assertEqual(writes[-1]["runtime_self_id"], "unknown_selfid")

                # Case D: Group PUSH_PROACTIVE_MESSAGE MUST keep group scope isolation (uses group_bot_openid_88, NOT unknown_selfid).
                grp_proactive = MemoryPushRecord(
                    memory_id=push_memory_id(PUSH_PROACTIVE_MESSAGE, "proactive", f"grp-{adapter_name}"),
                    content="群里晚上好呀。",
                    kind=PUSH_PROACTIVE_MESSAGE,
                    scope="group",
                    session_id=f"private_companion_v2:proactive:group_openid_9001",
                    platform=channel_id,
                    context=group_ctx,
                )
                self.assertEqual(await port.push(grp_proactive), grp_proactive.memory_id)
                self.assertEqual(writes[-1]["owner_bot_id"], "group_bot_openid_88")
                self.assertEqual(writes[-1]["runtime_self_id"], "group_bot_openid_88")
                self.assertEqual(writes[-1]["session_id"], f"{channel_id}:GroupMessage:group_openid_9001")

    def test_linked_memory_identity_uses_canonical_ssot_instead_of_raw_account_id(self):
        cases = (
            (
                "qq_official",
                _make_context(platform="qq_official_channel"),
                NS(meta=lambda: NS(name="qq_official", id="qq_official_channel")),
                {"owner_bot_id": "unknown_selfid", "platform_name": "qq_official"},
            ),
            (
                "telegram",
                _make_context(platform="tg_channel_alpha"),
                NS(
                    meta=lambda: NS(name="telegram", id="tg_channel_alpha"),
                    application=NS(bot=NS(username="demo_tg_bot")),
                ),
                {"owner_bot_id": "demo_tg_bot", "platform_name": "telegram"},
            ),
            (
                "discord",
                _make_context(platform="dc_channel_alpha"),
                NS(
                    meta=lambda: NS(name="discord", id="dc_channel_alpha"),
                    client=NS(user=NS(id=987654321)),
                ),
                {"owner_bot_id": "987654321", "platform_name": "discord"},
            ),
            (
                "onebot",
                _make_context(platform="onebot_alpha", account_id="1000012345", bot_id="bot-1000012345"),
                NS(meta=lambda: NS(name="aiocqhttp", id="onebot_alpha")),
                {"owner_bot_id": "1000012345", "platform_name": "aiocqhttp"},
            ),
            (
                "wechat_native",
                _make_context(platform="wx_native_channel"),
                NS(meta=lambda: NS(name="wechat_native", id="wx_native_channel"), bot_self_id="wxid_bot_01"),
                {"owner_bot_id": "wxid_bot_01", "platform_name": "wechat_native"},
            ),
        )
        for label, ctx, platform_inst, expected in cases:
            with self.subTest(adapter=label):
                session = NS(
                    bridge=NS(platform=lambda scope, p=platform_inst, s=ctx.scope: p if scope is s else None),
                    runtime=None,
                )
                self.assertEqual(MultiHostSession._linked_memory_identity(session, ctx), expected)

        # wechat_native remains strictly fail-closed on missing/placeholder/derived self_id.
        derived_wx = derive_bot_id("wx_native_channel")
        for bad_self in ("", "self", None, derived_wx):
            with self.subTest(bad_wechat_self=bad_self), self.assertRaises(TaskError) as caught:
                platform_inst = NS(meta=lambda: NS(name="wechat_native", id="wx_native_channel"), bot_self_id=bad_self)
                session = NS(bridge=NS(platform=lambda _s, p=platform_inst: p), runtime=None)
                MultiHostSession._linked_memory_identity(session, _make_context(platform="wx_native_channel"))
            self.assertEqual(caught.exception.code, "account_link_memory_scope_unavailable")

    async def test_memory_read_request_attaches_host_neutral_identity_block_and_keeps_lease(self):
        ctx = _make_context(platform="qq_official_channel")
        derived = ctx.scope.bot_id
        qq_inst = NS(meta=lambda: NS(name="qq_official", id="qq_official_channel"))
        plugin = object()
        native = NS(
            get_all_stars=lambda: [NS(star_cls=plugin, activated=True)],
            get_platform_inst=lambda pid: qq_inst if pid == "qq_official_channel" else None,
        )

        # 1. Direct memory_read_request with AstrBot native_context attaches host-neutral identity alongside context.scope.
        req = memory_read_request(ctx, purpose="recall", query="昨晚做了什么梦", native_context=native)
        self.assertEqual(req["context"]["scope"], ctx.scope.document())
        self.assertEqual(
            req["identity"],
            {
                "platform": "qq_official",
                "platform_instance_id": "qq_official_channel",
                "owner_bot_id": "unknown_selfid",
                "bot_id": "unknown_selfid",
                "runtime_self_id": "unknown_selfid",
                "v2_derived_bot_id": derived,
            },
        )

        # 2. Lease verification remains 100% compatible with the added identity block.
        registry = ExternalMemoryProviderRegistry(native)
        self.addCleanup(registry.close)
        captured_reads = []
        captured_summaries = []

        async def read_cb(request):
            captured_reads.append(request)
            return {"items": [{"id": "m1", "content": "记得你喜欢雨夜看书。"}]}

        async def summary_cb(request):
            captured_summaries.append(request)
            return {"state": "ready", "ok": True, "counts": {"other": 1, "total": 1}}

        registry.register("memory_companion", plugin=plugin, read=read_cb, summary=summary_cb)
        entry = registry.select("read")
        leased = registry.issue_memory_read(entry, req, lambda: {"revision": 1, "members": []})
        self.assertEqual(registry.authorize_memory_read(leased), {"revision": 1, "members": []})

        # 3. End-to-end through prepare_external_memory, prepare_background_external_memory, and read_external_memory_summary.
        with TemporaryDirectory() as tmp:
            runtime = StorageRuntime.open(data_root=Path(tmp), installation_id="inst-ssot")
            try:
                policy = NS(automatic_context=True, context_items=4, context_chars=1200, query_chars=200)
                access = NS(check=lambda _c: None, policy_for=lambda _c: policy)
                resolver = AstrBotMemoryIdentityResolver(native, runtime=runtime)
                app = NS(
                    runtime=runtime,
                    host_context=native,
                    memory=NS(writer=NS(access=access)),
                    memory_push=memory_push_provider(native, identity_resolver=lambda c: resolver.resolve(c)),
                )

                fg = await prepare_external_memory(native, app, ctx, NS(text="你还记得我喜欢什么吗"))
                self.assertIsNotNone(fg)
                bg = await prepare_background_external_memory(native, app, ctx, query="梦境", purpose="recall")
                self.assertIsNotNone(bg)
                self.assertEqual(len(captured_reads), 2)
                for item_req in captured_reads:
                    self.assertEqual(item_req["identity"]["platform"], "qq_official")
                    self.assertEqual(item_req["identity"]["platform_instance_id"], "qq_official_channel")
                    self.assertEqual(item_req["identity"]["owner_bot_id"], "unknown_selfid")
                    self.assertEqual(item_req["identity"]["runtime_self_id"], "unknown_selfid")
                    self.assertEqual(item_req["identity"]["v2_derived_bot_id"], derived)
                    self.assertEqual(item_req["context"]["scope"]["bot_id"], derived)

                controller = NS(
                    context=native,
                    session=NS(application=app, bridge=None, runtime=runtime),
                    last_session=None,
                )
                summary = await read_external_memory_summary(controller, ctx)
                self.assertEqual(summary["state"], "ready")
                self.assertEqual(len(captured_summaries), 1)
                self.assertEqual(captured_summaries[0]["identity"]["owner_bot_id"], "unknown_selfid")
                self.assertEqual(captured_summaries[0]["identity"]["platform"], "qq_official")

                # Together room private memory context resolves via the same SSOT even without _memory_push_identity.
                room_ctx = private_memory_session_context(
                    NS(session=NS(bridge=None), application=app, context=ctx),
                    NS(
                        platform="qq_official_channel",
                        session_id="user_openid_001",
                        account_id="qq_official_channel",
                        bot_id=derived,
                        persona_id="companion_star",
                    ),
                    "今天一起看了什么",
                )
                self.assertEqual(room_ctx["platform"], "qq_official")
                self.assertEqual(room_ctx["platform_instance_id"], "qq_official_channel")
                self.assertEqual(room_ctx["bot_id"], "unknown_selfid")
            finally:
                runtime.close()

    async def test_adapter_type_change_on_same_platform_id_invalidates_stale_runtime_self_id(self):
        with TemporaryDirectory() as tmp:
            runtime = StorageRuntime.open(data_root=Path(tmp), installation_id="inst-ssot")
            try:
                authority = _sqlite_authority(runtime)

                # 1. Initially configured as Telegram and persisted to SQLite.
                bridge_tg = object.__new__(MultiPrivateBridge)
                bridge_tg.authority = authority
                bridge_tg.context = NS(get_platform_inst=lambda _pid: None)
                tg_event = NS(
                    platform_meta=NS(name="telegram", id="channel_shared"),
                    message_obj=NS(type=NS(value="FriendMessage"), self_id="old_tg_bot"),
                    get_self_id=lambda: "old_tg_bot",
                )
                self.assertEqual(bridge_tg.remember_runtime_self_id(tg_event), "old_tg_bot")
                self.assertEqual(authority.read(adapter_platform_name_storage_key("channel_shared")), "telegram")
                self.assertEqual(
                    authority.read(runtime_self_id_storage_key("channel_shared", "channel_shared", "private")),
                    "old_tg_bot",
                )

                # 2. Reconfigured to qq_official on the SAME platform_id after restart.
                qq_inst = NS(meta=lambda: NS(name="qq_official", id="channel_shared"))
                bridge_qq = object.__new__(MultiPrivateBridge)
                bridge_qq.authority = authority
                bridge_qq.context = NS(get_platform_inst=lambda pid: qq_inst if pid == "channel_shared" else None)

                # Live probe wins immediately without trusting stale Telegram runtime_self_id.
                self.assertEqual(bridge_qq.adapter_platform_name("channel_shared"), "qq_official")
                self.assertEqual(
                    bridge_qq.runtime_self_id("channel_shared", "channel_shared", scope_kind="private"),
                    "unknown_selfid",
                )
                self.assertEqual(
                    bridge_qq.runtime_self_id("channel_shared", "channel_shared", scope_kind="group"),
                    "",
                )
                self.assertEqual(bridge_qq.runtime_self_id("channel_shared", "channel_shared"), "")

                # Direct bridge=None resolution with live_inst also rejects stale persisted Telegram ID.
                self.assertEqual(
                    resolve_astrbot_runtime_self_id(
                        "channel_shared",
                        "channel_shared",
                        scope_kind="group",
                        platform_inst=qq_inst,
                        runtime=runtime,
                    ),
                    "",
                )

                # 3. Reconfigured to Discord on the SAME platform_id -> live Discord ID beats stale Telegram ID.
                dc_inst = NS(
                    meta=lambda: NS(name="discord", id="channel_shared"),
                    client=NS(user=NS(id=987654321)),
                )
                bridge_dc = object.__new__(MultiPrivateBridge)
                bridge_dc.authority = authority
                bridge_dc.context = NS(get_platform_inst=lambda pid: dc_inst if pid == "channel_shared" else None)
                self.assertEqual(
                    bridge_dc.runtime_self_id("channel_shared", "channel_shared", scope_kind="private"),
                    "987654321",
                )
                self.assertEqual(bridge_dc.adapter_platform_name("channel_shared"), "discord")

                # Explicit flush clears stale Telegram rows and persists Discord identity atomically.
                self.assertTrue(bridge_dc.flush_identity_persistence())
                self.assertEqual(authority.read(adapter_platform_name_storage_key("channel_shared")), "discord")
                self.assertEqual(
                    authority.read(runtime_self_id_storage_key("channel_shared", "channel_shared", "private")),
                    "987654321",
                )

                # 4. Reconfigured to aiocqhttp (no live bot_self_id probe) -> must NOT leak Discord ID.
                ob_inst = NS(meta=lambda: NS(name="aiocqhttp", id="channel_shared"))
                bridge_ob = object.__new__(MultiPrivateBridge)
                bridge_ob.authority = authority
                bridge_ob.context = NS(get_platform_inst=lambda pid: ob_inst if pid == "channel_shared" else None)
                self.assertEqual(bridge_ob.adapter_platform_name("channel_shared"), "aiocqhttp")
                self.assertEqual(
                    bridge_ob.runtime_self_id("channel_shared", "channel_shared", scope_kind="private"),
                    "",
                )
                self.assertTrue(bridge_ob.flush_identity_persistence())

                # Even after offline restart post-flush, stale IDs stay purged.
                bridge_offline = object.__new__(MultiPrivateBridge)
                bridge_offline.authority = authority
                bridge_offline.context = NS(get_platform_inst=lambda _pid: None)
                self.assertEqual(bridge_offline.adapter_platform_name("channel_shared"), "aiocqhttp")
                self.assertEqual(
                    bridge_offline.runtime_self_id("channel_shared", "channel_shared", scope_kind="private"),
                    "",
                )
            finally:
                runtime.close()

    async def test_wechat_native_login_rotation_and_unauthenticated_fail_closed(self):
        with TemporaryDirectory() as tmp:
            runtime = StorageRuntime.open(data_root=Path(tmp), installation_id="inst-ssot")
            try:
                authority = _sqlite_authority(runtime)
                ctx = _make_context(platform="wx_channel_main")
                derived = ctx.scope.bot_id

                # 1. Previously logged in as wxid_alice and persisted.
                bridge_prev = object.__new__(MultiPrivateBridge)
                bridge_prev.authority = authority
                bridge_prev.context = NS(get_platform_inst=lambda _pid: None)
                wx_event = NS(
                    platform_meta=NS(name="wechat_native", id="wx_channel_main"),
                    message_obj=NS(type=NS(value="FriendMessage"), self_id="wxid_alice"),
                    get_self_id=lambda: "wxid_alice",
                )
                self.assertEqual(bridge_prev.remember_runtime_self_id(wx_event), "wxid_alice")

                # 2. Logged out / unauthenticated live instance -> fail closed across push, read, and linked paths.
                wx_logged_out = NS(meta=lambda: NS(name="wechat_native", id="wx_channel_main"), bot_self_id="")
                plugin = object()
                native_out = NS(
                    get_all_stars=lambda: [NS(star_cls=plugin, activated=True)],
                    get_platform_inst=lambda pid: wx_logged_out if pid == "wx_channel_main" else None,
                )
                bridge_out = object.__new__(MultiPrivateBridge)
                bridge_out.authority = authority
                bridge_out.context = native_out
                bridge_out.personas = {}
                self.assertEqual(
                    bridge_out.runtime_self_id("wx_channel_main", "wx_channel_main", scope_kind="private"),
                    "",
                )

                registry_out = ExternalMemoryProviderRegistry(native_out)
                self.addCleanup(registry_out.close)
                writes_out = []
                reads_out = []

                async def write_out(payload):
                    writes_out.append(payload)
                    return payload["memory_id"]

                async def read_out(request):
                    reads_out.append(request)
                    return {"items": [{"id": "m1", "content": "note"}]}

                registry_out.register("memory_companion", plugin=plugin, write=write_out, read=read_out)
                session_out = object.__new__(MultiHostSession)
                session_out.bridge = bridge_out
                session_out.settings = NS(personas=())
                session_out.runtime = runtime
                session_out.now = lambda: NOW

                port_out = memory_push_provider(native_out, identity_resolver=session_out._memory_push_identity)
                rec_out = MemoryPushRecord(
                    memory_id=push_memory_id(PUSH_PERSONA_LIFE, "journal", "wx-logged-out"),
                    content="未登录态隔离校验。",
                    kind=PUSH_PERSONA_LIFE,
                    scope="unknown",
                    session_id="private_companion_v2:journal:diary",
                    platform="wx_channel_main",
                    metadata=(("runtime_self_id", "wxid_alice"), ("owner_bot_id", "wxid_alice")),
                    context=ctx,
                )
                self.assertEqual(await port_out.push(rec_out), rec_out.memory_id)
                self.assertNotIn("runtime_self_id", writes_out[-1])
                self.assertNotIn("runtime_self_id", writes_out[-1]["metadata"])
                self.assertEqual(writes_out[-1]["owner_bot_id"], derived)

                policy = NS(automatic_context=True, context_items=4, context_chars=1200, query_chars=200)
                app_out = NS(
                    runtime=runtime,
                    host_context=native_out,
                    memory=NS(writer=NS(access=NS(check=lambda _c: None, policy_for=lambda _c: policy))),
                    memory_push=port_out,
                )
                self.assertIsNotNone(await prepare_external_memory(native_out, app_out, ctx, NS(text="你好")))
                self.assertNotIn("runtime_self_id", reads_out[-1]["identity"])
                self.assertEqual(reads_out[-1]["identity"]["owner_bot_id"], derived)

                # Case-insensitive WeChat_Native check in _linked_memory_identity stays fail-closed.
                wx_upper_out = NS(meta=lambda: NS(name="WeChat_Native", id="wx_channel_main"), bot_self_id="")
                with self.assertRaises(TaskError) as caught:
                    MultiHostSession._linked_memory_identity(
                        NS(bridge=NS(platform=lambda _s: wx_upper_out), runtime=runtime),
                        ctx,
                    )
                self.assertEqual(caught.exception.code, "account_link_memory_scope_unavailable")

                # 3. Re-logged in as wxid_bob -> live wxid_bob immediately beats stale cached/persisted wxid_alice.
                wx_bob = NS(meta=lambda: NS(name="wechat_native", id="wx_channel_main"), bot_self_id="wxid_bob")
                native_bob = NS(
                    get_all_stars=lambda: [NS(star_cls=plugin, activated=True)],
                    get_platform_inst=lambda pid: wx_bob if pid == "wx_channel_main" else None,
                )
                bridge_bob = object.__new__(MultiPrivateBridge)
                bridge_bob.authority = authority
                bridge_bob.context = native_bob
                bridge_bob.personas = {}
                bridge_bob._runtime_self_ids = {("wx_channel_main", "wx_channel_main", "private"): "wxid_alice"}

                self.assertEqual(
                    bridge_bob.runtime_self_id("wx_channel_main", "wx_channel_main", scope_kind="private"),
                    "wxid_bob",
                )
                registry_bob = ExternalMemoryProviderRegistry(native_bob)
                self.addCleanup(registry_bob.close)
                writes_bob = []
                reads_bob = []

                async def write_bob(payload):
                    writes_bob.append(payload)
                    return payload["memory_id"]

                async def read_bob(request):
                    reads_bob.append(request)
                    return {"items": [{"id": "m2", "content": "bob note"}]}

                registry_bob.register("memory_companion", plugin=plugin, write=write_bob, read=read_bob)
                session_bob = object.__new__(MultiHostSession)
                session_bob.bridge = bridge_bob
                session_bob.settings = NS(personas=())
                session_bob.runtime = runtime
                session_bob.now = lambda: NOW

                port_bob = memory_push_provider(native_bob, identity_resolver=session_bob._memory_push_identity)
                rec_bob = MemoryPushRecord(
                    memory_id=push_memory_id(PUSH_PERSONA_LIFE, "journal", "wx-bob"),
                    content="新微信号登录记录。",
                    kind=PUSH_PERSONA_LIFE,
                    scope="unknown",
                    session_id="private_companion_v2:journal:diary",
                    platform="wx_channel_main",
                    context=ctx,
                )
                self.assertEqual(await port_bob.push(rec_bob), rec_bob.memory_id)
                self.assertEqual(writes_bob[-1]["runtime_self_id"], "wxid_bob")
                self.assertEqual(writes_bob[-1]["owner_bot_id"], "wxid_bob")

                app_bob = NS(
                    runtime=runtime,
                    host_context=native_bob,
                    memory=NS(writer=NS(access=NS(check=lambda _c: None, policy_for=lambda _c: policy))),
                    memory_push=port_bob,
                )
                self.assertIsNotNone(await prepare_external_memory(native_bob, app_bob, ctx, NS(text="你好")))
                self.assertEqual(reads_bob[-1]["identity"]["runtime_self_id"], "wxid_bob")
                self.assertEqual(reads_bob[-1]["identity"]["owner_bot_id"], "wxid_bob")
            finally:
                runtime.close()

    async def test_read_getters_never_write_sqlite_and_async_paths_pass_main_thread_guard(self):
        with TemporaryDirectory() as tmp:
            runtime = StorageRuntime.open(data_root=Path(tmp), installation_id="inst-ssot")
            try:
                ctx = _make_context(platform="qq_official_channel")
                qq_inst = NS(meta=lambda: NS(name="qq_official", id="qq_official_channel"))
                plugin = object()
                native = NS(
                    get_all_stars=lambda: [NS(star_cls=plugin, activated=True)],
                    get_platform_inst=lambda pid: qq_inst if pid == "qq_official_channel" else None,
                )

                # Track every write transaction on runtime.
                tx_calls = []
                orig_tx = runtime.transaction

                def tracked_tx(*args, **kwargs):
                    tx_calls.append(1)
                    return orig_tx(*args, **kwargs)

                runtime.transaction = tracked_tx
                try:
                    bridge = object.__new__(MultiPrivateBridge)
                    bridge.authority = runtime
                    bridge.context = native
                    bridge.personas = {}

                    # 1. Read getters perform ZERO SQLite write transactions, even inside read_snapshot()!
                    with runtime.read_snapshot():
                        self.assertEqual(bridge.adapter_platform_name("qq_official_channel"), "qq_official")
                        self.assertEqual(
                            bridge.runtime_self_id("qq_official_channel", "qq_official_channel", scope_kind="private"),
                            "unknown_selfid",
                        )
                        canon = resolve_astrbot_memory_identity(
                            ctx, native_context=native, bridge=bridge, runtime=runtime
                        )
                        self.assertEqual(canon.platform, "qq_official")
                        self.assertEqual(canon.runtime_self_id, "unknown_selfid")
                    self.assertEqual(tx_calls, [], "Read getters must never open SQLite write transactions")
                finally:
                    runtime.transaction = orig_tx

                # 1b. Store deduplication & cached_read negative miss caching avoid duplicate SQLite reads.
                read_calls = []
                orig_read_one = runtime.read_one

                def tracked_read_one(*args, **kwargs):
                    read_calls.append(args[0])
                    return orig_read_one(*args, **kwargs)

                runtime.read_one = tracked_read_one
                try:
                    auth_wrapper = NS(runtime=runtime, read=lambda k: None)
                    miss_bridge = object.__new__(MultiPrivateBridge)
                    miss_bridge.authority = runtime
                    miss_bridge.context = NS(get_platform_inst=lambda _pid: None)
                    self.assertEqual(
                        resolve_astrbot_adapter_platform_name(
                            "missing_channel", bridge=miss_bridge, runtime=runtime, authority=auth_wrapper
                        ),
                        "",
                    )
                    first_reads = len(read_calls)
                    self.assertLessEqual(first_reads, 1)
                    # Second lookup on unchanged runtime_metadata hits epoch-validated miss cache (0 SQLite reads).
                    self.assertEqual(
                        resolve_astrbot_adapter_platform_name(
                            "missing_channel", bridge=miss_bridge, runtime=runtime, authority=auth_wrapper
                        ),
                        "",
                    )
                    self.assertEqual(len(read_calls), first_reads)
                finally:
                    runtime.read_one = orig_read_one

                # 2. All async push/read/summary/remember paths pass under guard_main_thread_sync_sqlite("raise")!
                registry = ExternalMemoryProviderRegistry(native)
                self.addCleanup(registry.close)
                writes = []
                reads = []
                summaries = []

                async def write_cb(payload):
                    writes.append(payload)
                    return payload["memory_id"]

                async def read_cb(request):
                    reads.append(request)
                    return {"items": [{"id": "m1", "content": "记得你喜欢雨夜。"}]}

                async def summary_cb(request):
                    summaries.append(request)
                    return {"state": "ready", "ok": True, "counts": {"other": 2, "total": 2}}

                registry.register("memory_companion", plugin=plugin, write=write_cb, read=read_cb, summary=summary_cb)

                # Fresh cold bridge against real StorageRuntime.
                cold_bridge = object.__new__(MultiPrivateBridge)
                cold_bridge.authority = runtime
                cold_bridge.context = native
                cold_bridge.personas = {}
                session = object.__new__(MultiHostSession)
                session.bridge = cold_bridge
                session.settings = NS(personas=())
                session.runtime = runtime
                session.now = lambda: NOW

                port = memory_push_provider(native, identity_resolver=session._memory_push_identity)
                policy = NS(automatic_context=True, context_items=4, context_chars=1200, query_chars=200)
                app = NS(
                    runtime=runtime,
                    host_context=native,
                    memory=NS(writer=NS(access=NS(check=lambda _c: None, policy_for=lambda _c: policy))),
                    memory_push=port,
                )
                controller = NS(context=native, session=NS(application=app, bridge=cold_bridge, runtime=runtime,
                                _canonical_memory_identity=session._canonical_memory_identity), last_session=None)

                with guard_main_thread_sync_sqlite("raise"):
                    # Async push (includes resolve_push_user_name + off-loop persistence flush)
                    rec = MemoryPushRecord(
                        memory_id=push_memory_id(PUSH_PERSONA_LIFE, "journal", "guard-push"),
                        content="异步持久化验证。",
                        kind=PUSH_PERSONA_LIFE,
                        scope="unknown",
                        session_id="private_companion_v2:journal:dream",
                        platform="qq_official_channel",
                        context=ctx,
                    )
                    self.assertEqual(await port.push(rec), rec.memory_id)

                    # Read paths must NOT call resolve_push_user_name AND must not run sync SQLite on main loop!
                    with patch(
                        "companion_v2.capabilities.memory_push.resolve_push_user_name",
                        side_effect=AssertionError("read path must not query resolve_push_user_name"),
                    ):
                        fg = await prepare_external_memory(native, app, ctx, NS(text="你好"))
                        self.assertIsNotNone(fg)
                        bg = await prepare_background_external_memory(native, app, ctx, query="梦境")
                        self.assertIsNotNone(bg)
                        summary = await read_external_memory_summary(controller, ctx)
                        self.assertEqual(summary["state"], "ready")

                self.assertEqual(writes[-1]["owner_bot_id"], "unknown_selfid")
                self.assertEqual(reads[-1]["identity"]["owner_bot_id"], "unknown_selfid")
                self.assertEqual(summaries[-1]["identity"]["owner_bot_id"], "unknown_selfid")
            finally:
                runtime.close()

    async def test_partial_canonical_identity_upgrades_and_ascii_derived_and_standalone_bot_id_handling(self):
        # 1. Partial CanonicalMemoryIdentity (platform == platform_instance_id) must still trigger live host probe
        #    and unify PUSH_PERSONA_LIFE on scope-divergent platforms.
        qq_inst = NS(meta=lambda: NS(name="qq_official", id="qq_official_channel"))
        group_ctx = _make_context(platform="qq_official_channel", user_id="group_openid_42", kind=ScopeKind.GROUP)
        partial = CanonicalMemoryIdentity(
            platform="qq_official_channel",
            platform_instance_id="qq_official_channel",
            owner_bot_id=group_ctx.scope.bot_id,
            v2_derived_bot_id=group_ctx.scope.bot_id,
        )
        plugin = object()
        native = NS(
            get_all_stars=lambda: [NS(star_cls=plugin, activated=True)],
            get_platform_inst=lambda pid: qq_inst if pid == "qq_official_channel" else None,
        )
        upgraded = resolve_astrbot_memory_identity(
            group_ctx,
            record_kind=PUSH_PERSONA_LIFE,
            native_context=native,
            resolved=partial,
        )
        self.assertEqual(upgraded.platform, "qq_official")
        self.assertEqual(upgraded.platform_instance_id, "qq_official_channel")
        self.assertEqual(upgraded.owner_bot_id, "unknown_selfid")
        self.assertEqual(upgraded.runtime_self_id, "unknown_selfid")

        registry = ExternalMemoryProviderRegistry(native)
        self.addCleanup(registry.close)
        writes = []

        async def write_cb(payload):
            writes.append(payload)
            return payload["memory_id"]

        registry.register("memory_companion", plugin=plugin, write=write_cb, handles_model_memory=True)
        port_partial = memory_push_provider(native, identity_resolver=lambda _c: partial)
        photo_rec = build_generated_photo_push_record(group_ctx, artifact_id="art-partial-1", caption="海边日落")
        self.assertEqual(await port_partial.push(photo_rec), photo_rec.memory_id)
        self.assertEqual(writes[-1]["platform"], "qq_official")
        self.assertEqual(writes[-1]["owner_bot_id"], "unknown_selfid")
        self.assertEqual(writes[-1]["runtime_self_id"], "unknown_selfid")

        # 2. ASCII V2 derived IDs ("bot-<account>", "staging-bot") in runtime_self_id MUST trigger live probing.
        tg_inst = NS(
            meta=lambda: NS(name="telegram", id="tg_channel_ascii"),
            application=NS(bot=NS(username="live_tg_bot")),
        )
        native_tg = NS(
            get_all_stars=lambda: [NS(star_cls=plugin, activated=True)],
            get_platform_inst=lambda pid: tg_inst if pid == "tg_channel_ascii" else None,
        )
        tg_ctx = _make_context(platform="tg_channel_ascii", bot_id="bot-tg_channel_ascii")
        for ascii_derived in ("bot-tg_channel_ascii", "bot-1000012345", "staging-bot"):
            with self.subTest(ascii_derived=ascii_derived):
                res = resolve_astrbot_memory_identity(
                    tg_ctx,
                    native_context=native_tg,
                    resolved={"adapter_platform_name": "telegram", "runtime_self_id": ascii_derived},
                )
                self.assertEqual(res.runtime_self_id, "live_tg_bot")
                self.assertEqual(res.owner_bot_id, "live_tg_bot")

        reg_tg = ExternalMemoryProviderRegistry(native_tg)
        self.addCleanup(reg_tg.close)
        tg_writes = []

        async def write_tg(payload):
            tg_writes.append(payload)
            return payload["memory_id"]

        reg_tg.register("memory_companion", plugin=plugin, write=write_tg, handles_model_memory=True)
        port_ascii = memory_push_provider(
            native_tg,
            identity_resolver=lambda _c: {"adapter_platform_name": "telegram", "runtime_self_id": "staging-bot"},
        )
        tg_rec = MemoryPushRecord(
            memory_id=push_memory_id(PUSH_PERSONA_LIFE, "journal", "ascii-derived-probe"),
            content="派生标识恢复探活。",
            kind=PUSH_PERSONA_LIFE,
            scope="unknown",
            session_id="private_companion_v2:journal:diary",
            platform="tg_channel_ascii",
            context=tg_ctx,
        )
        self.assertEqual(await port_ascii.push(tg_rec), tg_rec.memory_id)
        self.assertEqual(tg_writes[-1]["runtime_self_id"], "live_tg_bot")
        self.assertEqual(tg_writes[-1]["owner_bot_id"], "live_tg_bot")

        # 3. Concrete standalone scope.bot_id is preserved in runtime_self_id & NOT misclassified as v2_derived_bot_id.
        for concrete_bot in ("@companion:example.org", "ws_bot_42"):
            with self.subTest(concrete_bot=concrete_bot):
                standalone_scope = ScopeRef(
                    "inst-standalone",
                    "matrix_channel",
                    ScopeKind.PRIVATE,
                    "@user:example.org",
                    concrete_bot,
                    "matrix_channel",
                    "conv-standalone",
                    "@user:example.org",
                )
                canon = resolve_canonical_memory_identity(
                    scope=standalone_scope,
                    adapter_platform_name="matrix",
                    resolved={"runtime_self_id": concrete_bot},
                )
                self.assertEqual(canon.runtime_self_id, concrete_bot)
                self.assertEqual(canon.owner_bot_id, concrete_bot)
                self.assertEqual(canon.bot_id, concrete_bot)
                self.assertEqual(canon.v2_derived_bot_id, "")

                # Even without explicit runtime_self_id, concrete standalone scope.bot_id remains concrete owner.
                canon_scope_only = resolve_canonical_memory_identity(
                    scope=standalone_scope,
                    adapter_platform_name="matrix",
                )
                self.assertEqual(canon_scope_only.owner_bot_id, concrete_bot)
                self.assertEqual(canon_scope_only.v2_derived_bot_id, "")

    async def test_multi_bot_qq_official_isolation_and_mixed_wiring_live_priority(self):
        with TemporaryDirectory() as tmp:
            runtime = StorageRuntime.open(data_root=Path(tmp), installation_id="inst-ssot")
            try:
                authority = _sqlite_authority(runtime)
                inst_a = NS(meta=lambda: NS(name="qq_official", id="qq_bot_a"))
                inst_b = NS(meta=lambda: NS(name="qq_official", id="qq_bot_b"))
                bridge = object.__new__(MultiPrivateBridge)
                bridge.authority = authority
                bridge.context = NS(
                    get_platform_inst=lambda pid: {"qq_bot_a": inst_a, "qq_bot_b": inst_b}.get(pid)
                )
                bridge.personas = {}

                grp_a = NS(
                    platform_meta=NS(name="qq_official", id="qq_bot_a"),
                    message_obj=NS(type=NS(value="GroupMessage"), self_id="group_openid_a", group_id="grp-a"),
                    get_self_id=lambda: "group_openid_a",
                )
                grp_b = NS(
                    platform_meta=NS(name="qq_official", id="qq_bot_b"),
                    message_obj=NS(type=NS(value="GroupMessage"), self_id="group_openid_b", group_id="grp-b"),
                    get_self_id=lambda: "group_openid_b",
                )
                self.assertEqual(bridge.remember_runtime_self_id(grp_a), "group_openid_a")
                self.assertEqual(bridge.remember_runtime_self_id(grp_b), "group_openid_b")

                ctx_a = _make_context(platform="qq_bot_a", user_id="grp-a", kind=ScopeKind.GROUP)
                ctx_b = _make_context(platform="qq_bot_b", user_id="grp-b", kind=ScopeKind.GROUP)
                id_a = resolve_astrbot_memory_identity(ctx_a, bridge=bridge, runtime=runtime)
                id_b = resolve_astrbot_memory_identity(ctx_b, bridge=bridge, runtime=runtime)

                self.assertEqual(id_a.platform, "qq_official")
                self.assertEqual(id_b.platform, "qq_official")
                self.assertEqual(id_a.platform_instance_id, "qq_bot_a")
                self.assertEqual(id_b.platform_instance_id, "qq_bot_b")
                self.assertNotEqual(id_a.v2_derived_bot_id, id_b.v2_derived_bot_id)
                self.assertEqual(id_a.runtime_self_id, "group_openid_a")
                self.assertEqual(id_b.runtime_self_id, "group_openid_b")
                self.assertNotEqual(
                    adapter_platform_name_storage_key("qq_bot_a"),
                    adapter_platform_name_storage_key("qq_bot_b"),
                )
                self.assertNotEqual(
                    runtime_self_id_storage_key("qq_bot_a", "qq_bot_a", "group"),
                    runtime_self_id_storage_key("qq_bot_b", "qq_bot_b", "group"),
                )

                # Switching qq_bot_a to Discord does NOT disturb qq_bot_b's cached or persisted identity!
                dc_a = NS(meta=lambda: NS(name="discord", id="qq_bot_a"), client=NS(user=NS(id=555001)))
                bridge.context = NS(
                    get_platform_inst=lambda pid: {"qq_bot_a": dc_a, "qq_bot_b": inst_b}.get(pid)
                )
                self.assertEqual(bridge.runtime_self_id("qq_bot_a", "qq_bot_a", scope_kind="group"), "555001")
                self.assertEqual(bridge.runtime_self_id("qq_bot_b", "qq_bot_b", scope_kind="group"), "group_openid_b")

                # Mixed-wiring caller: live native_context beats bridge with context=None and stale cached name.
                stale_bridge = object.__new__(MultiPrivateBridge)
                stale_bridge.authority = NS(read=lambda _k: None)
                stale_bridge.context = None
                stale_bridge._adapter_platform_names = {"qq_bot_a": "telegram"}
                live_native = NS(get_platform_inst=lambda pid: dc_a if pid == "qq_bot_a" else None)
                self.assertEqual(
                    resolve_astrbot_adapter_platform_name("qq_bot_a", native_context=live_native, bridge=stale_bridge),
                    "discord",
                )

                # CanonicalMemoryIdentity returned from session resolver is accepted by together native_context.
                priv_ctx = _make_context(platform="qq_bot_b", user_id="user_001", kind=ScopeKind.PRIVATE)
                room_ctx = private_memory_session_context(
                    NS(
                        session=NS(
                            bridge=bridge,
                            _canonical_memory_identity=lambda c, native_context=None: resolve_astrbot_memory_identity(
                                c, native_context=native_context, bridge=bridge, runtime=runtime
                            ),
                        ),
                        application=NS(host_context=bridge.context, runtime=runtime),
                        context=priv_ctx,
                    ),
                    NS(
                        platform="qq_bot_b",
                        session_id="user_001",
                        account_id="qq_bot_b",
                        bot_id=priv_ctx.scope.bot_id,
                        persona_id="companion_star",
                    ),
                    "一起看电影",
                )
                self.assertEqual(room_ctx["platform"], "qq_official")
                self.assertEqual(room_ctx["platform_instance_id"], "qq_bot_b")
                self.assertEqual(room_ctx["bot_id"], "unknown_selfid")
            finally:
                runtime.close()

    async def test_upgraded_db_pre_flush_adapter_switch_invalidates_persisted_runtime_self_id(self):
        with TemporaryDirectory() as tmp:
            runtime = StorageRuntime.open(data_root=Path(tmp), installation_id="inst-ssot")
            try:
                authority = _sqlite_authority(runtime)
                # Legacy upgraded DB: runtime_self_id rows exist, but adapter_platform_name has never been written.
                authority.write(runtime_self_id_storage_key("legacy_channel", "legacy_channel", "private"), "old_tg_bot")
                authority.write(runtime_self_id_storage_key("legacy_channel", "legacy_channel", ""), "old_tg_bot")
                authority.write(runtime_self_id_storage_key("legacy_channel", "acct_alt", "private"), "old_tg_alt")
                self.assertIsNone(authority.read(adapter_platform_name_storage_key("legacy_channel")))

                tg_inst = NS(meta=lambda: NS(name="telegram", id="legacy_channel"))
                bridge = object.__new__(MultiPrivateBridge)
                bridge.authority = runtime
                bridge.context = NS(get_platform_inst=lambda pid: tg_inst if pid == "legacy_channel" else None)

                # Observe live telegram without flushing adapter_platform_name to SQLite.
                self.assertEqual(bridge.adapter_platform_name("legacy_channel"), "telegram")
                self.assertEqual(
                    bridge.runtime_self_id("legacy_channel", "legacy_channel", scope_kind="private"),
                    "old_tg_bot",
                )
                self.assertIsNone(authority.read(adapter_platform_name_storage_key("legacy_channel")))

                # Switch adapter mid-session before flush to aiocqhttp (no dynamic bot_self_id probe).
                ob_inst = NS(meta=lambda: NS(name="aiocqhttp", id="legacy_channel"))
                bridge.context = NS(get_platform_inst=lambda pid: ob_inst if pid == "legacy_channel" else None)
                self.assertEqual(bridge.adapter_platform_name("legacy_channel"), "aiocqhttp")
                self.assertEqual(
                    bridge.runtime_self_id("legacy_channel", "legacy_channel", scope_kind="private"),
                    "",
                )
                self.assertEqual(
                    bridge.runtime_self_id("legacy_channel", "acct_alt", scope_kind="private"),
                    "",
                )

                # Flush must atomically purge old runtime_self_id rows and write new adapter_platform_name.
                self.assertTrue(bridge.flush_identity_persistence())
                self.assertEqual(authority.read(adapter_platform_name_storage_key("legacy_channel")), "aiocqhttp")
                self.assertIsNone(authority.read(runtime_self_id_storage_key("legacy_channel", "legacy_channel", "private")))
                self.assertIsNone(authority.read(runtime_self_id_storage_key("legacy_channel", "legacy_channel", "")))
                self.assertIsNone(authority.read(runtime_self_id_storage_key("legacy_channel", "acct_alt", "private")))

                # Offline restart post-flush must remain clean.
                offline = object.__new__(MultiPrivateBridge)
                offline.authority = runtime
                offline.context = NS(get_platform_inst=lambda _pid: None)
                self.assertEqual(offline.adapter_platform_name("legacy_channel"), "aiocqhttp")
                self.assertEqual(
                    offline.runtime_self_id("legacy_channel", "legacy_channel", scope_kind="private"),
                    "",
                )
            finally:
                runtime.close()

    async def test_adapter_switch_blocks_unguarded_stub_bridge_and_strips_stale_resolved_hints(self):
        with TemporaryDirectory() as tmp:
            runtime = StorageRuntime.open(data_root=Path(tmp), installation_id="inst-ssot")
            try:
                authority = _sqlite_authority(runtime)
                authority.write(adapter_platform_name_storage_key("channel_stub"), "telegram")
                authority.write(runtime_self_id_storage_key("channel_stub", "channel_stub", "private"), "old_tg_bot")
                authority.write(runtime_self_id_storage_key("channel_stub", "channel_stub", ""), "old_tg_bot")
                # Also test when platform_id itself equals the old adapter name ("telegram").
                authority.write(adapter_platform_name_storage_key("telegram"), "telegram")
                authority.write(runtime_self_id_storage_key("telegram", "telegram", "private"), "old_tg_named")

                ob_inst = NS(meta=lambda: NS(name="aiocqhttp", id="channel_stub"))
                ob_named_inst = NS(meta=lambda: NS(name="aiocqhttp", id="telegram"))
                native = NS(
                    get_platform_inst=lambda pid: {
                        "channel_stub": ob_inst,
                        "telegram": ob_named_inst,
                    }.get(pid)
                )

                # Mutable stub bridge that blindly returns stale runtime_self_id regardless of invalidation.
                stub_bridge = NS(
                    adapter_platform_name=lambda _pid: "telegram",
                    runtime_self_id=lambda _pid, _aid, scope_kind="": "old_tg_bot",
                )
                self.assertEqual(
                    resolve_astrbot_runtime_self_id(
                        "channel_stub",
                        "channel_stub",
                        scope_kind="private",
                        platform_inst=ob_inst,
                        bridge=stub_bridge,
                        runtime=runtime,
                    ),
                    "",
                )
                # Even on a second call after _identity_lock exists on stub_bridge, stale stub value is never used.
                self.assertEqual(
                    resolve_astrbot_runtime_self_id(
                        "channel_stub",
                        "channel_stub",
                        scope_kind="private",
                        platform_inst=ob_inst,
                        bridge=stub_bridge,
                        runtime=runtime,
                    ),
                    "",
                )

                # A real bridge that captured a fresh post-switch event before flush still resolves the fresh ID.
                real_bridge = object.__new__(MultiPrivateBridge)
                real_bridge.authority = runtime
                real_bridge.context = native
                self.assertEqual(
                    resolve_astrbot_runtime_self_id(
                        "channel_stub",
                        "channel_stub",
                        scope_kind="private",
                        native_context=native,
                        bridge=real_bridge,
                        runtime=runtime,
                    ),
                    "",
                )
                ob_event = NS(
                    platform_meta=NS(name="aiocqhttp", id="channel_stub"),
                    message_obj=NS(type=NS(value="FriendMessage"), self_id="1000099999"),
                    get_self_id=lambda: "1000099999",
                )
                self.assertEqual(
                    real_bridge.remember_runtime_self_id(ob_event, scope_kind="private", persist=False),
                    "1000099999",
                )
                # For aiocqhttp, event_account_id resolves to message.self_id ("1000099999").
                self.assertEqual(
                    resolve_astrbot_runtime_self_id(
                        "channel_stub",
                        "1000099999",
                        scope_kind="private",
                        native_context=native,
                        bridge=real_bridge,
                        runtime=runtime,
                    ),
                    "1000099999",
                )
                # The old telegram account_id key must still stay invalidated (never leak "old_tg_bot").
                self.assertEqual(
                    resolve_astrbot_runtime_self_id(
                        "channel_stub",
                        "channel_stub",
                        scope_kind="private",
                        native_context=native,
                        bridge=real_bridge,
                        runtime=runtime,
                    ),
                    "",
                )

                # Stale resolved hints without a distinct adapter_platform_name must NOT survive adapter switches.
                ctx_stub = _make_context(platform="channel_stub")
                ctx_named = _make_context(platform="telegram")
                stale_cases = [
                    (
                        "dict_omitting_adapter_no_bridge",
                        ctx_stub,
                        None,
                        {"runtime_self_id": "old_tg_bot", "owner_bot_id": "old_tg_bot"},
                        None,
                    ),
                    (
                        "dict_omitting_adapter_with_stub_bridge",
                        ctx_stub,
                        stub_bridge,
                        {"runtime_self_id": "old_tg_bot", "owner_bot_id": "old_tg_bot"},
                        {"runtime_self_id": "old_tg_bot", "owner_bot_id": "old_tg_bot"},
                    ),
                    (
                        "fallback_canonical_same_platform_and_instance",
                        ctx_stub,
                        None,
                        CanonicalMemoryIdentity(
                            platform="channel_stub",
                            platform_instance_id="channel_stub",
                            owner_bot_id="old_tg_bot",
                            runtime_self_id="old_tg_bot",
                            v2_derived_bot_id=ctx_stub.scope.bot_id,
                        ),
                        None,
                    ),
                    (
                        "platform_id_equals_old_adapter_name",
                        ctx_named,
                        None,
                        {"adapter_platform_name": "telegram", "runtime_self_id": "old_tg_named"},
                        {"runtime_self_id": "old_tg_named", "owner_bot_id": "old_tg_named"},
                    ),
                ]
                for label, ctx_case, bridge_case, resolved_hint, meta_hint in stale_cases:
                    with self.subTest(case=label):
                        canon = resolve_astrbot_memory_identity(
                            ctx_case,
                            native_context=native,
                            bridge=bridge_case,
                            runtime=runtime,
                            resolved=resolved_hint,
                            metadata=meta_hint,
                        )
                        self.assertEqual(canon.platform, "aiocqhttp")
                        self.assertEqual(canon.runtime_self_id, "")
                        self.assertEqual(canon.owner_bot_id, ctx_case.scope.bot_id)
                        self.assertEqual(canon.bot_id, ctx_case.scope.bot_id)
            finally:
                runtime.close()

    async def test_cold_bridge_remember_private_session_zero_main_thread_sqlite_and_guard_error_no_miss_poison(self):
        with TemporaryDirectory() as tmp:
            runtime = StorageRuntime.open(data_root=Path(tmp), installation_id="inst-ssot")
            try:
                authority = _sqlite_authority(runtime)

                for bridge_kind in ("multi", "staging"):
                    pid = f"cold_channel_{bridge_kind}"
                    authority.write(adapter_platform_name_storage_key(pid), "telegram")
                    authority.write(runtime_self_id_storage_key(pid, pid, "private"), "old_tg_priv")
                    authority.write(runtime_self_id_storage_key(pid, pid, "group"), "old_tg_grp")
                    authority.write(runtime_self_id_storage_key(pid, pid, ""), "old_tg_priv")

                    ob_event = NS(
                        platform_meta=NS(name="aiocqhttp", id=pid),
                        session=NS(session_id="user_001"),
                        message_obj=NS(
                            type=NS(value="FriendMessage"),
                            self_id="1000012345",
                            session_id="user_001",
                            sender=NS(user_id="user_001"),
                        ),
                        get_self_id=lambda: "1000012345",
                    )

                    if bridge_kind == "multi":
                        bridge = object.__new__(MultiPrivateBridge)
                        bridge.authority = runtime
                        bridge.context = NS(get_platform_inst=lambda _pid: None)
                        bridge._private_sessions = {}
                    else:
                        ctx_stage = _make_context(platform=pid)
                        bridge = object.__new__(_StagingBridge)
                        bridge.target = NS(scope=ctx_stage.scope)
                        bridge._identity_runtime = runtime
                        bridge.context = NS(get_platform_inst=lambda _pid: None)
                        bridge._private_sessions = {}

                    main_thread_reads = []
                    orig_read_one = runtime.read_one

                    def tracked_read_one(*args, **kwargs):
                        if threading.current_thread() is threading.main_thread():
                            main_thread_reads.append(args[0])
                        return orig_read_one(*args, **kwargs)

                    runtime.read_one = tracked_read_one
                    try:
                        with self.subTest(bridge_kind=bridge_kind):
                            with guard_main_thread_sync_sqlite("raise"):
                                session_id = bridge.remember_private_session(ob_event)
                            self.assertEqual(session_id, "user_001")
                            self.assertEqual(
                                main_thread_reads,
                                [],
                                "remember_private_session must not run sync SQLite reads on the event loop",
                            )
                            self.assertNotIn(
                                ("adapter", pid),
                                getattr(bridge, "_identity_miss_cache", {}),
                            )
                            # Synchronize with the off-loop executor flush.
                            await asyncio.to_thread(bridge.flush_identity_persistence)
                            self.assertEqual(authority.read(adapter_platform_name_storage_key(pid)), "aiocqhttp")
                            expected_aid = "1000012345" if bridge_kind == "multi" else pid
                            self.assertEqual(
                                authority.read(runtime_self_id_storage_key(pid, expected_aid, "private")),
                                "1000012345",
                            )
                            self.assertEqual(
                                authority.read(runtime_self_id_storage_key(pid, expected_aid, "")),
                                "1000012345",
                            )
                            # Deferred adapter-mismatch invalidation must purge stale telegram rows.
                            if bridge_kind == "multi":
                                self.assertIsNone(authority.read(runtime_self_id_storage_key(pid, pid, "private")))
                                self.assertIsNone(authority.read(runtime_self_id_storage_key(pid, pid, "")))
                            self.assertIsNone(authority.read(runtime_self_id_storage_key(pid, pid, "group")))
                    finally:
                        runtime.read_one = orig_read_one

                # Direct sync read under guard_main_thread_sync_sqlite("raise") propagates and never poisons miss cache.
                guarded_pid = "guarded_channel"
                authority.write(adapter_platform_name_storage_key(guarded_pid), "telegram")
                guarded_bridge = object.__new__(MultiPrivateBridge)
                guarded_bridge.authority = runtime
                guarded_bridge.context = NS(get_platform_inst=lambda _pid: None)
                with guard_main_thread_sync_sqlite("raise"):
                    with self.assertRaises(RuntimeError):
                        guarded_bridge.adapter_platform_name(guarded_pid)
                self.assertNotIn(("adapter", guarded_pid), getattr(guarded_bridge, "_identity_miss_cache", {}))
                # Subsequent off-loop lookup observes the real persisted value.
                self.assertEqual(
                    await asyncio.to_thread(guarded_bridge.adapter_platform_name, guarded_pid),
                    "telegram",
                )

                # Transient non-guard read failure also never poisons _identity_miss_cache.
                transient_pid = "transient_channel"
                calls = {"n": 0}

                def flaky_read(key: str):
                    calls["n"] += 1
                    if calls["n"] == 1:
                        raise OSError("transient read failure")
                    if key == adapter_platform_name_storage_key(transient_pid):
                        return "discord"
                    return None

                flaky_bridge = object.__new__(MultiPrivateBridge)
                flaky_bridge.authority = NS(read=flaky_read, runtime=runtime)
                flaky_bridge.context = NS(get_platform_inst=lambda _pid: None)
                self.assertEqual(flaky_bridge.adapter_platform_name(transient_pid), "")
                self.assertNotIn(("adapter", transient_pid), getattr(flaky_bridge, "_identity_miss_cache", {}))
                self.assertEqual(flaky_bridge.adapter_platform_name(transient_pid), "discord")

                # Together fallback upgrades partial CanonicalMemoryIdentity when _canonical_memory_identity fails.
                qq_inst = NS(meta=lambda: NS(name="qq_official", id="qq_fallback_ch"))
                qq_ctx = _make_context(platform="qq_fallback_ch", user_id="user_t1", kind=ScopeKind.PRIVATE)
                partial_canon = CanonicalMemoryIdentity(
                    platform="qq_fallback_ch",
                    platform_instance_id="qq_fallback_ch",
                    owner_bot_id=qq_ctx.scope.bot_id,
                    v2_derived_bot_id=qq_ctx.scope.bot_id,
                )
                room_ctx = private_memory_session_context(
                    NS(
                        session=NS(
                            bridge=None,
                            _canonical_memory_identity=lambda _c, native_context=None: None,
                            _memory_push_identity=lambda _c: partial_canon,
                        ),
                        application=NS(
                            host_context=NS(
                                get_platform_inst=lambda pid: qq_inst if pid == "qq_fallback_ch" else None
                            ),
                            runtime=runtime,
                        ),
                        context=qq_ctx,
                    ),
                    NS(
                        platform="qq_fallback_ch",
                        session_id="user_t1",
                        account_id="qq_fallback_ch",
                        bot_id=qq_ctx.scope.bot_id,
                        persona_id="companion_star",
                    ),
                    "晚安",
                )
                self.assertEqual(room_ctx["platform"], "qq_official")
                self.assertEqual(room_ctx["platform_instance_id"], "qq_fallback_ch")
                self.assertEqual(room_ctx["bot_id"], "unknown_selfid")
            finally:
                runtime.close()


if __name__ == "__main__":
    unittest.main()
