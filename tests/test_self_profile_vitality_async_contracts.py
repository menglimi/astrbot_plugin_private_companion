"""Consolidated regression contracts for self-profile security, vitality isolation,
SQLite async offload, affect dynamics persistence, expression review chains, and MP4 subcodes."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import gc
import inspect
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import tests.astrbot_data_root  # noqa: F401
from astrbot_host.core_reply_image_prompt import (
    append_image_scene_context,
    core_image_tool_contract,
    detect_face_mismatch_feedback,
)
try:
    from astrbot_host.core_reply_image_prompt import (
        _has_explicit_scene_override,
        _scene_override_dims,
    )
    _HAS_IMAGE_SCENE_OVERRIDE = True
except ImportError:
    _has_explicit_scene_override = None
    _scene_override_dims = None
    _HAS_IMAGE_SCENE_OVERRIDE = False
from astrbot_host.core_reply_perception import _compute_reply_temperature_hint
from astrbot_host.core_reply_tools import (
    CAPABILITY_DISPATCH_ACTION,
    CoreReplyToolSession,
    PrefetchedCoreReplyTools,
    SELF_PROFILE_ACTION,
    SELF_PROFILE_SPEC,
    _OfferedTool,
    group_tool_manifest,
    inject_core_reply_tools,
)
from astrbot_host.extension_bus import UIExtensionCardRegistry
from astrbot_host.group_reply_api import GroupReplyWebAPI
try:
    from astrbot_host.group_reply_api import _STYLE_CONTEXT_CACHE, _STYLE_CONTEXT_CACHE_LOCK
    _HAS_STYLE_CONTEXT_CACHE = True
except ImportError:
    _STYLE_CONTEXT_CACHE = None
    _STYLE_CONTEXT_CACHE_LOCK = None
    _HAS_STYLE_CONTEXT_CACHE = False
from astrbot_host.management_identity import dashboard_operator
from astrbot_host.native_extensions.image_native.adapter import (
    NativeImageProvider,
    PROVIDER_ID,
    SCHEMA as IMAGE_NATIVE_SCHEMA,
)
from astrbot_host.native_extensions.live.activity_methods import LiveActivityMethods
from astrbot_host.native_extensions.service import NativeService
from astrbot_host.onebot_self_profile import OneBotSelfProfilePort
from astrbot_host.page_api import PageWebAPI
from astrbot_host.video.compressor import classify
try:
    from astrbot_host.video.container import _is_all_zero_padding, _scan_top_level_boxes_tolerant
    from astrbot_host.video.fusion import _format_container_validation_error
    from astrbot_host.video.loader import _decode, _limit_error
    _HAS_MP4_TOLERANT_SUBCODES = True
except ImportError:
    _is_all_zero_padding = None
    _scan_top_level_boxes_tolerant = None
    _format_container_validation_error = None
    _decode = None
    _limit_error = None
    _HAS_MP4_TOLERANT_SUBCODES = False
from companion_v2.capabilities.privacy import set_group_sensitive_tools_allowed
from companion_v2.conversation.voice_reply import requested_voice_language
from companion_v2.execution.models import TaskError, stamp
from companion_v2.expression.sample_management import ExpressionSampleManagement
from companion_v2.expression.style_management import ExpressionStyleManagement
try:
    from companion_v2.foundation.async_work import run_sync_work_shielded, sync_io_semaphore
    _HAS_ASYNC_WORK = True
except ImportError:
    run_sync_work_shielded = None
    sync_io_semaphore = None
    _HAS_ASYNC_WORK = False
from companion_v2.foundation.refs import ScopeKind, ScopeRef, SubjectKind, SubjectRef
from companion_v2.identity_policy.models import AuthenticatedHostPrincipal, AuthorizationTier, ResolvedIdentity, RoleBinding
from companion_v2.identity_policy.object_access import ObjectAccessPolicy
from companion_v2.identity_policy.repository import PersistentIdentityDirectory
from companion_v2.memory.reflection import MemoryReflection
from companion_v2.ports.self_profile import (
    MAX_LEDGER_RECORDS,
    SelfProfileChangeRecord,
    SelfProfileLedger,
    SelfProfilePolicy,
    SelfProfileService,
    default_avatar_http_get_probe,
    validate_avatar_http_redirects,
    validate_avatar_ref,
)
from companion_v2.relationships.affect_dynamics import (
    SLOW_BURN_DAILY_CAPS,
    ActiveExpectation,
    AffectDynamicsStore,
    AffectSettings,
    InteractionDynamics,
    InteractionSignal,
    MicroEmotionVector,
    MilestoneLedgerEntry,
    RelationshipAxes,
    apply_interaction_turn,
)
from companion_v2.relationships.private_management import AFFECT_EDITABLE_FIELDS
from companion_v2.storage.runtime import StorageRuntime
try:
    from companion_v2.storage.runtime import guard_main_thread_sync_sqlite
    from companion_v2.storage.sqlite_tuning import (
        apply_sidecar_pragmas,
        registered_sidecar_wal_paths,
        run_sidecar_passive_checkpoints_once,
        tuning_profile,
        unregister_sidecar_wal_path,
    )
except ImportError:
    from companion_v2.storage.sqlite_tuning import apply_sidecar_pragmas, tuning_profile
    from contextlib import nullcontext as guard_main_thread_sync_sqlite
    registered_sidecar_wal_paths = None
    run_sidecar_passive_checkpoints_once = None
    unregister_sidecar_wal_path = None
    _HAS_ASYNC_WORK = False
from tests.group_host_support import GroupFixture
from tests.test_expression_rule_management import insert_rule
from tests.test_management_access import INSTALLATION

T0 = datetime(2026, 12, 29, 12, 0, 0, tzinfo=timezone.utc)
PNG_MAGIC = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16


def _scope_context(
    *,
    kind: ScopeKind = ScopeKind.PRIVATE,
    role_id: str = "demo",
    native_scope_id: str = "u-1",
    platform: str = "qq_main",
    bot_id: str = "b-1",
    account_id: str = "10001",
    sender_id: str = "sender-1",
):
    scope = ScopeRef(INSTALLATION, platform, kind, native_scope_id, bot_id, account_id, "conv-1", native_scope_id)
    role = SubjectRef(INSTALLATION, SubjectKind.BOT, role_id)
    binding = RoleBinding(scope, role, 1)
    actor = ResolvedIdentity(
        AuthenticatedHostPrincipal(INSTALLATION, "host-1", platform, sender_id),
        SubjectRef(INSTALLATION, SubjectKind.HUMAN, sender_id),
        "bind-1",
        1,
        1,
    )
    return SimpleNamespace(key=f"{kind.value}:{bot_id}:{native_scope_id}:{role_id}", scope=scope, role_binding=binding, actor=actor)


class _DummyRuntime:
    pass


class _FakeCQHttpReverseClient:
    """Mimics real aiocqhttp.CQHttp exposed by AstrBot AiocqhttpAdapter.get_client()."""

    def __init__(self, self_ids: tuple[str, ...]):
        self._wsr_api_clients = {sid: object() for sid in self_ids}
        self.calls: list[tuple[str, dict]] = []
        self._api = SimpleNamespace(call_action=self._call_action)

    async def _call_action(self, action: str, **params):
        self.calls.append((action, dict(params)))
        if action == "get_stranger_info":
            return {"status": "ok", "retcode": 0, "data": {"longNick": "旧签名"}}
        if action == "get_group_member_info":
            return {"status": "ok", "retcode": 0, "data": {"card": "旧群名片"}}
        if action == "get_login_info":
            uid = int(params.get("self_id") or 10001)
            return {"status": "ok", "retcode": 0, "data": {"user_id": uid, "nickname": "旧昵称"}}
        return {"status": "ok", "retcode": 0}


class _FakeAiocqhttpAdapter:
    def __init__(self, config_id: str, client):
        self._meta = SimpleNamespace(name="aiocqhttp", id=config_id)
        self.metadata = self._meta
        self._client = client

    def meta(self):
        return self._meta

    def get_client(self):
        return self._client


class SelfProfileAndOneBotSecurityTests(unittest.IsolatedAsyncioTestCase):
    async def test_cross_account_linked_window_never_mutates_wrong_qq_account(self):
        class _SingleAccountBot:
            def __init__(self, sid: str):
                self.self_id = sid
                self.platform_name = "aiocqhttp"
                self.calls: list[tuple[str, dict]] = []

            async def call_action(self, action: str, **params):
                self.calls.append((action, dict(params)))
                return {"status": "ok", "retcode": 0, "data": {"user_id": int(self.self_id), "nickname": "旧名"}}

        bot1 = _SingleAccountBot("11111")
        bot2 = _SingleAccountBot("22222")
        ad1 = _FakeAiocqhttpAdapter("qq_1", bot1)
        ad2 = _FakeAiocqhttpAdapter("qq_2", bot2)
        astr_ctx = SimpleNamespace(
            platform_manager=SimpleNamespace(platform_insts=[ad1, ad2]),
            get_platform_inst=lambda pid: ad1 if pid == "qq_1" else (ad2 if pid == "qq_2" else None),
        )
        # Inbound event comes from secondary account 11111 (qq_1), while scope targets primary 22222 (qq_2)!
        event = SimpleNamespace(
            platform_meta=SimpleNamespace(name="aiocqhttp", id="qq_1"),
            bot=bot1,
            message_obj=SimpleNamespace(self_id="11111"),
        )
        port = OneBotSelfProfilePort(context=astr_ctx, event=event, platform_id="qq_1")
        res = await port.update_nickname(account_id="22222", nickname="新名字")
        self.assertTrue(res.ok, res)
        self.assertEqual(bot1.calls, [], "secondary account bot1 (11111) MUST NOT be mutated when updating 22222")
        self.assertTrue(any(a == "set_qq_profile" for a, _ in bot2.calls))

        # When only bot1 (11111) exists and 22222 is requested, MUST fail-closed (unsupported), never touch 11111!
        bot1_only_ctx = SimpleNamespace(
            platform_manager=SimpleNamespace(platform_insts=[ad1]),
            get_platform_inst=lambda pid: ad1 if pid == "qq_1" else None,
        )
        port_mismatch = OneBotSelfProfilePort(context=bot1_only_ctx, event=event, platform_id="qq_1")
        denied = await port_mismatch.update_nickname(account_id="22222", nickname="不应成功")
        self.assertFalse(denied.ok)
        self.assertEqual(denied.status, "unsupported")
        self.assertEqual(bot1.calls, [])

    async def test_role_scoped_media_roots_and_unc_multicast_ssrf_defenses(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            acct_seg = CoreReplyToolSession._self_profile_media_segment("acct", "10001", hex_len=12)
            role_seg = CoreReplyToolSession._self_profile_media_segment("role", "demo", hex_len=16)
            allowed = root / "self_profile_avatars" / acct_seg / role_seg
            allowed.mkdir(parents=True, exist_ok=True)
            other_user_pic = root / "private_uploads" / "user_b.png"
            other_user_pic.parent.mkdir(parents=True, exist_ok=True)
            other_user_pic.write_bytes(PNG_MAGIC)
            valid_avatar = allowed / "winter.png"
            valid_avatar.write_bytes(PNG_MAGIC)

            # UNC / SMB, drive-relative, non-existent, trailing-dot internal, multicast & private IPs MUST fail
            for bad in (
                r"\\10.0.0.1\share\a.png",
                "//10.0.0.1/share/a.png",
                "file://10.0.0.1/share/a.png",
                "C:relative.png",
                str(allowed / "missing.png"),
                str(other_user_pic),
                "http://localhost./avatar.png",
                "https://metadata.google.internal./computeMetadata/v1/",
                "http://nas.local./pic.png",
                "http://224.0.0.1/mcast.png",
                "http://239.255.255.250/ssdp.png",
                "http://[ff02::1]/mcast6.png",
                "http://0.0.0.0/unspec.png",
                "base64://abc",
                "data:image/png;base64,abc",
            ):
                ok, _, _ = validate_avatar_ref(bad, allowed_media_roots=(allowed,))
                self.assertFalse(ok, f"unsafe avatar ref must be rejected: {bad}")

            # DNS fail-closed vs public IP vs private IP
            ok_dns_err, _, _ = validate_avatar_ref(
                "https://cdn.example.invalid/a.png",
                resolver=lambda _h: (_ for _ in ()).throw(OSError("dns down")),
            )
            self.assertFalse(ok_dns_err)
            ok_empty, _, _ = validate_avatar_ref("https://cdn.example.invalid/a.png", resolver=lambda _h: [])
            self.assertFalse(ok_empty)
            ok_pub, _, _ = validate_avatar_ref(
                "https://cdn.example.com/a.png",
                resolver=lambda _h: [(2, 1, 6, "", ("93.184.216.34", 0))],
            )
            self.assertTrue(ok_pub)
            ok_priv, _, _ = validate_avatar_ref(
                "https://rebind.example.com/a.png",
                resolver=lambda _h: [(2, 1, 6, "", ("10.0.0.5", 0))],
            )
            self.assertFalse(ok_priv)

            # Malformed URLs with out-of-range / non-numeric ports or invalid IPv6 brackets
            # MUST return structured rejection (never uncaught ValueError)!
            for malformed_url in (
                "https://example.com:99999/a.png",
                "https://example.com:abc/a.png",
                "http://[invalid/a.png",
            ):
                ok_bad_url, _, bad_url_reason = validate_avatar_ref(malformed_url)
                self.assertFalse(ok_bad_url, f"malformed URL must be rejected: {malformed_url}")
                self.assertTrue(bad_url_reason)

            # End-to-end CoreReplyToolSession: private chat enforces CORE tier, rejects private group_card,
            # sanitizes dot/dotdot role_id, allows role-scoped avatar, and blocks arbitrary data_root images!
            runtime = StorageRuntime.open(data_root=root / "db", installation_id="inst-sp-sec")
            try:
                cq_client = _FakeCQHttpReverseClient(("10001",))
                adapter = _FakeAiocqhttpAdapter("qq_main", cq_client)
                astr_ctx = SimpleNamespace(
                    platform_manager=SimpleNamespace(platform_insts=[adapter]),
                    get_platform_inst=lambda pid: adapter if pid == "qq_main" else None,
                )
                ctx = _scope_context(kind=ScopeKind.PRIVATE, role_id="demo", platform="qq_main", account_id="10001")
                app = SimpleNamespace(
                    runtime=runtime,
                    data_root=root,
                    context=astr_ctx,
                    tasks=SimpleNamespace(now=lambda: T0),
                    tools=SimpleNamespace(),
                )
                session = CoreReplyToolSession.__new__(CoreReplyToolSession)
                session.application = app
                session.context = ctx
                session.prepared = {}
                session.state = {"astrbot_context": astr_ctx}
                session.event = SimpleNamespace(
                    platform_meta=SimpleNamespace(name="aiocqhttp", id="qq_main"),
                    bot=cq_client,
                    message_obj=SimpleNamespace(self_id="10001"),
                )
                session.native_context = astr_ctx

                # Empty or dot-only role_ids / account_ids MUST fail-closed (return [], NEVER collapse to parent or "default")!
                for weird_role in (".", "..", "...", "....", "", "   "):
                    self.assertEqual(session._self_profile_allowed_media_roots(weird_role), [], weird_role)
                for weird_acct in (".", "..", "...", "...."):
                    self.assertEqual(session._self_profile_allowed_media_roots("demo", weird_acct), [], weird_acct)

                # Case differences, trailing dots, Windows reserved names, non-ASCII, hash-prefix lookalikes,
                # and distinct account_ids MUST NEVER collide or escape parent!
                import hashlib
                yukino_hash_lookalike = "role_" + hashlib.sha256("雪乃".encode("utf-8")).hexdigest()[:16]
                distinct_pairs = [
                    (("雪乃", "10001"), ("小可", "10001")),
                    (("雪乃", "10001"), (yukino_hash_lookalike, "10001")),
                    (("Demo", "10001"), ("demo", "10001")),
                    (("demo.", "10001"), ("demo", "10001")),
                    (("role:a", "10001"), ("role/a", "10001")),
                    (("role:a", "10001"), ("role_a", "10001")),
                    (("default", "10001"), ("CON", "10001")),
                    (("demo", "10001"), ("demo", "20002")),
                ]
                for (r_a, a_a), (r_b, a_b) in distinct_pairs:
                    set_a = set(session._self_profile_allowed_media_roots(r_a, a_a))
                    set_b = set(session._self_profile_allowed_media_roots(r_b, a_b))
                    self.assertTrue(set_a and set_b and set_a.isdisjoint(set_b), ((r_a, a_a), (r_b, a_b), set_a, set_b))
                for reserved_name in ("CON", "NUL", "AUX", "PRN"):
                    res_roots = session._self_profile_allowed_media_roots(reserved_name, "10001")
                    self.assertTrue(res_roots and all(p.name.startswith("role_") for p in res_roots), res_roots)

                ledger = SelfProfileLedger(runtime)
                ledger.write_policy(
                    "demo",
                    "10001",
                    SelfProfilePolicy(
                        self_profile_allow_avatar=True,
                        self_profile_allow_group_card=True,
                        avatar_cooldown_seconds=0,
                    ),
                )

                # Non-core private user (default STANDARD) is denied both tool visibility and execution!
                self.assertFalse(session._self_profile_enabled())
                denied_std = await session._execute_self_profile({
                    "action": "avatar",
                    "value": str(valid_avatar),
                    "source_kind": "wardrobe",
                })
                self.assertEqual(denied_std["state"], "failed")
                self.assertEqual(denied_std["status"], "denied")

                # IMPORTANT private user is STILL denied account-wide profile mutations!
                with runtime.transaction() as conn:
                    conn.execute(
                        """INSERT INTO subject_access_tiers(subject_kind, subject_id, tier, revision, updated_at)
                           VALUES (?, ?, ?, ?, ?)
                           ON CONFLICT(subject_kind, subject_id) DO UPDATE SET tier = excluded.tier""",
                        (ctx.actor.subject.kind.value, ctx.actor.subject.subject_id, "important", 1, stamp(T0)),
                    )
                self.assertFalse(session._self_profile_enabled())
                denied_imp = await session._execute_self_profile({
                    "action": "avatar",
                    "value": str(valid_avatar),
                    "source_kind": "wardrobe",
                })
                self.assertEqual(denied_imp["status"], "denied")

                # Grant CORE tier -> private chat avatar works, cross-group group_card is STILL denied!
                with runtime.transaction() as conn:
                    conn.execute(
                        """INSERT INTO subject_access_tiers(subject_kind, subject_id, tier, revision, updated_at)
                           VALUES (?, ?, ?, ?, ?)
                           ON CONFLICT(subject_kind, subject_id) DO UPDATE SET tier = excluded.tier""",
                        (ctx.actor.subject.kind.value, ctx.actor.subject.subject_id, "core", 2, stamp(T0)),
                    )
                self.assertTrue(session._self_profile_enabled())

                denied_priv_card = await session._execute_self_profile({
                    "action": "group_card",
                    "group_id": "999999",
                    "value": "跨界群名片",
                })
                self.assertEqual(denied_priv_card["state"], "failed")
                self.assertEqual(denied_priv_card["status"], "denied")

                ok_av = await session._execute_self_profile({
                    "action": "avatar",
                    "value": str(valid_avatar),
                    "source_kind": "wardrobe",
                })
                self.assertEqual(ok_av["state"], "succeeded", ok_av)
                self.assertEqual(cq_client.calls[-1][1]["self_id"], 10001)
                # Without a captured previous avatar snapshot, rollback_id is empty (not misleadingly unusable)
                self.assertEqual(ok_av["rollback_id"], "")

                # Cross-account linked window whose secondary inbound event comes from a non-OneBot platform
                # MUST NOT fail with unsupported when the primary scope targets an OneBot account!
                session.event = SimpleNamespace(
                    platform_meta=SimpleNamespace(name="telegram", id="tg_sec"),
                    bot=None,
                    message_obj=SimpleNamespace(self_id="99999"),
                )
                ok_linked_cross_plat = await session._execute_self_profile({
                    "action": "avatar",
                    "value": str(valid_avatar),
                    "source_kind": "wardrobe",
                })
                self.assertEqual(ok_linked_cross_plat["state"], "succeeded", ok_linked_cross_plat)

                # Production CompanionApplication has NO application.data_root — only runtime.data_root!
                # Verify _self_profile_allowed_media_roots resolves <runtime.data_root>/self_profile_avatars/<acct>/<role>
                # while still rejecting raw <runtime.data_root> and cross-role/cross-account paths!
                prod_role_dir = runtime.data_root / "self_profile_avatars" / acct_seg / role_seg
                prod_role_dir.mkdir(parents=True, exist_ok=True)
                prod_avatar = prod_role_dir / "prod_wardrobe.png"
                prod_avatar.write_bytes(PNG_MAGIC)
                prod_raw_leak = runtime.data_root / "raw_leak.png"
                prod_raw_leak.write_bytes(PNG_MAGIC)
                prod_app = SimpleNamespace(
                    runtime=runtime,
                    context=astr_ctx,
                    tasks=SimpleNamespace(now=lambda: T0),
                    tools=SimpleNamespace(),
                )
                self.assertFalse(hasattr(prod_app, "data_root"))
                prod_session = CoreReplyToolSession.__new__(CoreReplyToolSession)
                prod_session.application = prod_app
                prod_session.context = ctx
                prod_session.prepared = {}
                prod_session.state = {"astrbot_context": astr_ctx}
                prod_session.event = SimpleNamespace(
                    platform_meta=SimpleNamespace(name="aiocqhttp", id="qq_main"),
                    bot=cq_client,
                    message_obj=SimpleNamespace(self_id="10001"),
                )
                prod_session.native_context = astr_ctx
                ok_prod_local = await prod_session._execute_self_profile({
                    "action": "avatar",
                    "value": str(prod_avatar),
                    "source_kind": "wardrobe",
                })
                self.assertEqual(ok_prod_local["state"], "succeeded", ok_prod_local)
                denied_prod_raw = await prod_session._execute_self_profile({
                    "action": "avatar",
                    "value": str(prod_raw_leak),
                    "source_kind": "wardrobe",
                })
                self.assertEqual(denied_prod_raw["status"], "invalid")

                # Non-avatar actions record empty source_kind (never default "wardrobe")!
                ledger.write_policy(
                    "demo",
                    "10001",
                    SelfProfilePolicy(
                        self_profile_allow_avatar=True,
                        self_profile_allow_signature=True,
                        avatar_cooldown_seconds=0,
                        signature_cooldown_seconds=0,
                    ),
                )
                sig_only = await prod_session._execute_self_profile({"action": "signature", "value": "晚风轻拂"})
                self.assertEqual(sig_only["state"], "succeeded", sig_only)
                last_sig_rec = [r for r in ledger.list_records("demo", "10001") if r.action == "signature"][-1]
                self.assertEqual(last_sig_rec.source_kind, "")

                # HTTP avatar probe executes AT MOST ONCE when Service & Port share probe, and 0 times during cooldown!
                probe_calls = []

                def _counting_probe(u):
                    probe_calls.append(u)
                    return (200, "")

                single_probe_port = OneBotSelfProfilePort(
                    client_resolver=lambda _: cq_client,
                    http_redirect_probe=_counting_probe,
                )
                single_probe_svc = SelfProfileService(
                    single_probe_port,
                    ledger,
                    http_redirect_probe=_counting_probe,
                )
                ledger.write_policy(
                    "demo-http",
                    "10001",
                    SelfProfilePolicy(self_profile_allow_avatar=True, avatar_cooldown_seconds=3600),
                )
                with patch("companion_v2.ports.self_profile.socket.getaddrinfo", return_value=[(2, 1, 6, "", ("93.184.216.34", 0))]):
                    h1 = await single_probe_svc.apply_change(
                        role_id="demo-http",
                        account_id="10001",
                        action="avatar",
                        value="https://cdn.example.com/p1.png",
                        source_kind="wardrobe",
                        at=T0,
                    )
                    self.assertTrue(h1.ok, h1)
                    self.assertEqual(len(probe_calls), 1, "must probe HTTP redirect only once across Service+Port")
                    h2_cd = await single_probe_svc.apply_change(
                        role_id="demo-http",
                        account_id="10001",
                        action="avatar",
                        value="https://cdn.example.com/p2.png",
                        source_kind="wardrobe",
                        at=T0 + timedelta(seconds=30),
                    )
                    self.assertEqual(h2_cd.status, "cooldown")
                    self.assertEqual(len(probe_calls), 1, "cooled-down action must make 0 outbound HTTP probes")

                    # Unsupported platform checks capabilities BEFORE outbound DNS/HTTP probes (0 probes)!
                    unsup_port = OneBotSelfProfilePort(
                        client_resolver=lambda _: None,
                        http_redirect_probe=_counting_probe,
                    )
                    unsup_svc = SelfProfileService(unsup_port, ledger, http_redirect_probe=_counting_probe)
                    ledger.write_policy(
                        "demo-unsup",
                        "10001",
                        SelfProfilePolicy(self_profile_allow_avatar=True, avatar_cooldown_seconds=0),
                    )
                    probes_before_unsup = len(probe_calls)
                    unsup_res = await unsup_svc.apply_change(
                        role_id="demo-unsup",
                        account_id="10001",
                        action="avatar",
                        value="https://cdn.example.com/unsup.png",
                        source_kind="wardrobe",
                        at=T0,
                    )
                    self.assertEqual(unsup_res.status, "unsupported")
                    self.assertEqual(len(probe_calls), probes_before_unsup, "unsupported platform must not make outbound probes")

                    # Explicit http_redirect_probe=None on BOTH Port & Service resolves to the same default probe (1 probe, not 2)!
                    default_probe_calls = []

                    def _fake_default_probe(u):
                        default_probe_calls.append(u)
                        return (200, "")

                    with patch("companion_v2.ports.self_profile.default_avatar_http_get_probe", _fake_default_probe), \
                         patch("astrbot_host.onebot_self_profile.default_avatar_http_get_probe", _fake_default_probe):
                        both_none_port = OneBotSelfProfilePort(
                            client_resolver=lambda _: cq_client,
                            http_redirect_probe=None,
                        )
                        both_none_svc = SelfProfileService(both_none_port, ledger, http_redirect_probe=None)
                        ledger.write_policy(
                            "demo-both-none",
                            "10001",
                            SelfProfilePolicy(self_profile_allow_avatar=True, avatar_cooldown_seconds=0),
                        )
                        bn_res = await both_none_svc.apply_change(
                            role_id="demo-both-none",
                            account_id="10001",
                            action="avatar",
                            value="https://cdn.example.com/both-none.png",
                            source_kind="wardrobe",
                            at=T0,
                        )
                        self.assertTrue(bn_res.ok, bn_res)
                        self.assertEqual(len(default_probe_calls), 1, "both None probes must deduplicate to 1 HTTP probe")

                # Verify companion_v2/ports/self_profile.py has zero direct sync SQLite/file IO inside async defs
                if _HAS_ASYNC_WORK:
                    from tests.test_sqlite_async_offload_and_tuning import _find_direct_sync_io_in_async_defs
                    self.assertEqual(_find_direct_sync_io_in_async_defs("companion_v2/ports/self_profile.py"), [])

                # Pinned-IP direct HTTP probe: ignores HTTP_PROXY, dials pinned_ip directly with Host header,
                # captures 302 Location without following, and rejects non-2xx / DNS rebinding TOCTOU!
                from http.server import BaseHTTPRequestHandler, HTTPServer
                import os
                import threading

                observed_headers = []

                class _ProbeHandler(BaseHTTPRequestHandler):
                    def do_GET(self):
                        observed_headers.append((self.path, self.headers.get("Host"), self.headers.get("Range")))
                        if self.path == "/redir":
                            self.send_response(302)
                            self.send_header("Location", "http://169.254.169.254/latest/meta-data/")
                            self.end_headers()
                            return
                        if self.path == "/notfound":
                            self.send_response(404)
                            self.end_headers()
                            return
                        self.send_response(206)
                        self.send_header("Content-Length", "4")
                        self.end_headers()
                        self.wfile.write(b"\x89PNG")

                    def log_message(self, *args):
                        pass

                srv = HTTPServer(("127.0.0.1", 0), _ProbeHandler)
                srv_port = srv.server_address[1]
                srv_thread = threading.Thread(target=srv.serve_forever, daemon=True)
                srv_thread.start()
                try:
                    with patch.dict(os.environ, {"HTTP_PROXY": "http://127.0.0.1:1", "HTTPS_PROXY": "http://127.0.0.1:1"}):
                        st_ok, loc_ok = default_avatar_http_get_probe(
                            f"http://cdn.example.com:{srv_port}/ok.png",
                            pinned_ip="127.0.0.1",
                        )
                        self.assertEqual((st_ok, loc_ok), (206, ""))
                        self.assertEqual(observed_headers[-1], ("/ok.png", f"cdn.example.com:{srv_port}", "bytes=0-15"))
                        st_302, loc_302 = default_avatar_http_get_probe(
                            f"http://cdn.example.com:{srv_port}/redir",
                            pinned_ip="127.0.0.1",
                        )
                        self.assertEqual((st_302, loc_302), (302, "http://169.254.169.254/latest/meta-data/"))
                finally:
                    srv.shutdown()
                    srv.server_close()

                # validate_avatar_http_redirects rejects 404/500 and pins preflight-resolved IP!
                ok_404, _, err_404 = validate_avatar_http_redirects(
                    "https://cdn.example.com/missing.png",
                    head_probe=lambda _u: (404, ""),
                    resolver=lambda _h: [(2, 1, 6, "", ("93.184.216.34", 0))],
                )
                self.assertFalse(ok_404)
                self.assertIn("404", err_404)

                # Non-http(s) scheme rejected directly by default_avatar_http_get_probe (no FileHandler/FTPHandler!)
                with self.assertRaises(ValueError):
                    default_avatar_http_get_probe("file:///etc/passwd")

                # Production defaults wire default_avatar_http_get_probe on BOTH SelfProfileService and OneBotSelfProfilePort,
                # and both apply_change() AND rollback() reject 302 redirects to internal/metadata hosts!
                self.assertIs(OneBotSelfProfilePort()._http_redirect_probe, default_avatar_http_get_probe)
                self.assertIs(SelfProfileService(OneBotSelfProfilePort(), ledger).http_redirect_probe, default_avatar_http_get_probe)
                redir_port = OneBotSelfProfilePort(
                    client_resolver=lambda _: cq_client,
                    http_redirect_probe=lambda u: (302, "http://169.254.169.254/latest/meta-data/"),
                )
                with patch("companion_v2.ports.self_profile.socket.getaddrinfo", return_value=[(2, 1, 6, "", ("93.184.216.34", 0))]):
                    blocked_port = await redir_port.update_avatar(account_id="10001", file_ref="https://public.example.com/a.png")
                    self.assertFalse(blocked_port.ok)
                    self.assertEqual(blocked_port.status, "invalid")
                    redir_svc = SelfProfileService(
                        redir_port,
                        ledger,
                        http_redirect_probe=lambda u: (302, "http://169.254.169.254/latest/meta-data/"),
                    )
                    blocked_apply = await redir_svc.apply_change(
                        role_id="demo",
                        account_id="10001",
                        action="avatar",
                        value="https://public.example.com/a.png",
                        source_kind="wardrobe",
                        at=T0 + timedelta(seconds=7200),
                    )
                    self.assertFalse(blocked_apply.ok)
                    self.assertEqual(blocked_apply.status, "invalid")
                    # Seed a ledger entry whose previous_value is an HTTP URL redirecting to metadata -> rollback() rejects it too!
                    ledger.append_record(SelfProfileChangeRecord(
                        change_id="sp-rb-ssrf",
                        role_id="demo",
                        account_id="10001",
                        action="avatar",
                        new_value="https://public.example.com/new.png",
                        previous_value="https://public.example.com/old.png",
                        source_kind="wardrobe",
                        created_at=T0,
                    ))
                    blocked_rb = await redir_svc.rollback(
                        role_id="demo",
                        account_id="10001",
                        change_id="sp-rb-ssrf",
                        at=T0 + timedelta(minutes=1),
                    )
                    self.assertFalse(blocked_rb.ok)
                    self.assertEqual(blocked_rb.status, "invalid")

                # Another user's private image sitting under raw data_root MUST be rejected!
                leaked_attempt = await session._execute_self_profile({
                    "action": "avatar",
                    "value": str(other_user_pic),
                    "source_kind": "user_image",
                })
                self.assertEqual(leaked_attempt["state"], "failed")
                self.assertEqual(leaked_attempt["status"], "invalid")
            finally:
                runtime.close()

    async def test_signature_action_failed_fallback_group_boundary_main_thread_guard_and_shared_lock(self):
        class ActionFailed(Exception):
            pass

        class _SnakeCaseOnlyBot:
            self_id = "10001"
            platform_name = "aiocqhttp"

            def __init__(self):
                self.calls = []

            async def call_action(self, action: str, **params):
                self.calls.append((action, dict(params)))
                if action == "set_self_longnick" and "longNick" in params:
                    raise ActionFailed("unknown param longNick")
                return {"status": "ok", "retcode": 0}

        snake_bot = _SnakeCaseOnlyBot()
        port_snake = OneBotSelfProfilePort(client_resolver=lambda _: snake_bot)
        sig_res = await port_snake.update_signature(account_id="10001", long_nick="兼容签名")
        self.assertTrue(sig_res.ok, sig_res)
        self.assertEqual(snake_bot.calls[-1], ("set_self_longnick", {"long_nick": "兼容签名"}))

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            runtime = StorageRuntime.open(data_root=root, installation_id="inst-grp-guard")
            try:
                # Two independent SelfProfileService instances share process-wide cooldown lock
                class _SlowBot:
                    self_id = "10001"
                    platform_name = "aiocqhttp"

                    async def call_action(self, action: str, **params):
                        if action == "set_qq_profile":
                            await asyncio.sleep(0.05)
                        return {"status": "ok", "retcode": 0}

                ledger = SelfProfileLedger(runtime)
                ledger.write_policy("demo", "10001", SelfProfilePolicy(self_profile_allow_nickname=True, nickname_cooldown_seconds=3600))
                svc1 = SelfProfileService(OneBotSelfProfilePort(client_resolver=lambda _: _SlowBot()), ledger)
                svc2 = SelfProfileService(OneBotSelfProfilePort(client_resolver=lambda _: _SlowBot()), ledger)
                r1, r2 = await asyncio.gather(
                    svc1.apply_change(role_id="demo", account_id="10001", action="nickname", value="A", at=T0),
                    svc2.apply_change(role_id="demo", account_id="10001", action="nickname", value="B", at=T0),
                )
                self.assertEqual(sorted([r1.status, r2.status]), ["applied", "cooldown"])

                # Group chat: main-thread SQLite guard passes cleanly, non-core denied, global & cross-group denied,
                # current group allowed for core admin, and group_tool_manifest preserves opted-in tool!
                grp_ctx = _scope_context(kind=ScopeKind.GROUP, role_id="demo", native_scope_id="777777", account_id="10001")
                ledger.write_policy(
                    "demo",
                    "10001",
                    SelfProfilePolicy(
                        self_profile_allow_signature=True,
                        self_profile_allow_group_card=True,
                        group_card_cooldown_seconds=0,
                    ),
                )
                cq_client = _FakeCQHttpReverseClient(("10001",))
                app = SimpleNamespace(
                    runtime=runtime,
                    data_root=root,
                    tasks=SimpleNamespace(now=lambda: T0),
                    tools=SimpleNamespace(),
                    native_tool_port=None,
                )
                g_session = CoreReplyToolSession.__new__(CoreReplyToolSession)
                g_session.application = app
                g_session.context = grp_ctx
                g_session.prepared = {}
                g_session.state = {}
                g_session.event = SimpleNamespace(
                    platform_meta=SimpleNamespace(name="aiocqhttp", id="qq_main"),
                    bot=cq_client,
                    message_obj=SimpleNamespace(self_id="10001"),
                )
                g_session.native_context = None

                # Dedicated lock-free policy token bumps on explicit allowlist change,
                # and stays completely invariant across unrelated SQLite write_epoch increments!
                tok_before = g_session._self_profile_policy_token()
                set_group_sensitive_tools_allowed(runtime, "777777", True)
                tok_after = g_session._self_profile_policy_token()
                self.assertNotEqual(tok_before, tok_after)
                with runtime.transaction() as conn:
                    conn.execute(
                        "INSERT INTO runtime_metadata(key, value) VALUES (?, ?) "
                        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                        ("unrelated.churn.key", "v1"),
                    )
                self.assertEqual(g_session._self_profile_policy_token(), tok_after)
                # Group chat mount reflects window/role opt-in ONLY (invariant tools_hash across alternating speakers),
                # while _execute_self_profile strictly enforces AuthorizationTier.CORE on every invocation!
                self.assertTrue(g_session._self_profile_enabled())

                # group_tool_manifest keeps SELF_PROFILE_ACTION when explicitly enabled in standard/lean profiles
                manifest_items = group_tool_manifest(
                    [_OfferedTool(SELF_PROFILE_SPEC, "self_profile")],
                    "standard",
                    allow_self_profile=True,
                )
                self.assertEqual([i.spec.action for i in manifest_items], [SELF_PROFILE_ACTION])

                # Under strict main-thread SQLite guard: zero RuntimeError on async _execute_self_profile!
                with guard_main_thread_sync_sqlite("raise"):
                    denied_member = await g_session._execute_self_profile({"action": "group_card", "group_id": "777777", "value": "x"})
                    self.assertEqual(denied_member["status"], "denied")

                with runtime.transaction() as conn:
                    conn.execute(
                        """INSERT INTO subject_access_tiers(subject_kind, subject_id, tier, revision, updated_at)
                           VALUES (?, ?, ?, ?, ?)
                           ON CONFLICT(subject_kind, subject_id) DO UPDATE SET tier = excluded.tier""",
                        (grp_ctx.actor.subject.kind.value, grp_ctx.actor.subject.subject_id, "core", 1, stamp(T0)),
                    )
                self.assertTrue(g_session._self_profile_enabled())

                # Private cold call under guard raises rather than silently returning False
                priv_ctx = _scope_context(kind=ScopeKind.PRIVATE, role_id="demo", native_scope_id="u-guard", account_id="10001")
                priv_session = CoreReplyToolSession.__new__(CoreReplyToolSession)
                priv_session.application = app
                priv_session.context = priv_ctx
                priv_session.prepared = {}
                priv_session.state = {}
                priv_session.event = g_session.event
                priv_session.native_context = None
                if _HAS_ASYNC_WORK:
                    with guard_main_thread_sync_sqlite("raise"):
                        with self.assertRaises(RuntimeError):
                            priv_session._self_profile_enabled()

                # Warmed _catalog_cache stays hit across unrelated writes with 0 main-thread SQLite!
                g_session._catalog_cache = {}
                sentinel_catalog = (_OfferedTool(SELF_PROFILE_SPEC, "self_profile"),)
                g_session._semantic_manifest_token = lambda: ()
                with patch.object(g_session, "catalog", return_value=sentinel_catalog) as mock_cat:
                    fetched = await g_session._catalog_async()
                    self.assertEqual(fetched, sentinel_catalog)
                    self.assertEqual(mock_cat.call_count, 1)
                from companion_v2.storage.read_cache import capability_config_epoch_token
                rev_tok = capability_config_epoch_token(runtime)
                g_session._catalog_cache[False] = ((rev_tok, (), g_session._self_profile_policy_token()), sentinel_catalog)
                with runtime.transaction() as conn:
                    conn.execute(
                        "INSERT INTO runtime_metadata(key, value) VALUES (?, ?) "
                        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                        ("unrelated.churn.key.2", "v2"),
                    )
                with guard_main_thread_sync_sqlite("raise"):
                    cached_hit = await g_session._catalog_async()
                    self.assertIs(cached_hit, sentinel_catalog)

                # Prefetched unfolded_offered eliminates main-thread catalog(include_folded_capabilities=True)
                # inside inject_core_reply_tools when CAPABILITY_DISPATCH_ACTION is offered!
                dispatch_item = SimpleNamespace(
                    spec=SimpleNamespace(action=CAPABILITY_DISPATCH_ACTION, description="d", parameters_json="{}"),
                    owner="capability_dispatch",
                )
                unfolded_item = SimpleNamespace(
                    spec=SimpleNamespace(action="diagnostics.read", description="d", parameters_json="{}"),
                    owner="diagnostics",
                )
                priv_session.private_tool_profile = "full"
                priv_session.group_tool_profile = "standard"
                priv_session.turn_id = "turn-unfold-1"
                priv_session._image_tool_values = None
                priv_session.catalog = lambda **_kw: (_ for _ in ()).throw(AssertionError("must use prefetched unfolded_offered"))
                fake_state = {"prepared": {}, "_turn_notes": {}}
                fake_ev = SimpleNamespace(get_extra=lambda _k: fake_state)
                fake_req = SimpleNamespace(system_prompt="base", func_tool=None)
                prefetched = PrefetchedCoreReplyTools(
                    session=priv_session,
                    offered=(dispatch_item,),
                    image_values=None,
                    image_scene_context=None,
                    image_reference_material=None,
                    reaction_inputs=None,
                    group_pre_gate=None,
                    unfolded_offered=(unfolded_item,),
                )
                with guard_main_thread_sync_sqlite("raise"):
                    inject_core_reply_tools(fake_ev, fake_req, application=app, prefetched=prefetched)

                # HTTP 302 redirect defense-in-depth + strict allowed_avatar_sources + independent cooldown storage!
                ok_bad_redir, _, _ = validate_avatar_http_redirects(
                    "https://public.example.com/a.png",
                    head_probe=lambda u: (302, "http://127.0.0.1/internal.png") if "public.example.com" in u else (200, ""),
                    resolver=lambda _h: [(2, 1, 6, "", ("93.184.216.34", 0))],
                )
                self.assertFalse(ok_bad_redir)
                ok_good_redir, final_u, _ = validate_avatar_http_redirects(
                    "https://public.example.com/a.png",
                    head_probe=lambda u: (302, "https://cdn.example.com/final.png") if "public.example.com" in u else (200, ""),
                    resolver=lambda _h: [(2, 1, 6, "", ("93.184.216.34", 0))],
                )
                self.assertTrue(ok_good_redir)
                self.assertEqual(final_u, "https://cdn.example.com/final.png")

                # Empty allowed_avatar_sources disables all sources instead of silently enabling all 3;
                # invalid source names raise ValueError.
                empty_src_pol = SelfProfilePolicy(self_profile_allow_avatar=True, allowed_avatar_sources=())
                self.assertEqual(empty_src_pol.allowed_avatar_sources, ())
                with self.assertRaises(ValueError):
                    SelfProfilePolicy(allowed_avatar_sources=("bogus_source",))

                # Independent cooldown persistence survives 50-record rollback ledger rotation!
                ledger.write_policy(
                    "demo-cd",
                    "10001",
                    SelfProfilePolicy(
                        self_profile_allow_nickname=True,
                        self_profile_allow_signature=True,
                        nickname_cooldown_seconds=86400,
                        signature_cooldown_seconds=0,
                    ),
                )
                cd_bot = _SlowBot()
                cd_svc = SelfProfileService(OneBotSelfProfilePort(client_resolver=lambda _: cd_bot), ledger)
                n1 = await cd_svc.apply_change(role_id="demo-cd", account_id="10001", action="nickname", value="初号", at=T0)
                self.assertTrue(n1.ok)
                for idx in range(MAX_LEDGER_RECORDS + 5):
                    s_res = await cd_svc.apply_change(
                        role_id="demo-cd",
                        account_id="10001",
                        action="signature",
                        value=f"sig-{idx}",
                        at=T0 + timedelta(seconds=idx + 1),
                    )
                    self.assertTrue(s_res.ok)
                self.assertEqual(len(ledger.list_records("demo-cd", "10001")), MAX_LEDGER_RECORDS)
                n2 = await cd_svc.apply_change(
                    role_id="demo-cd",
                    account_id="10001",
                    action="nickname",
                    value="二号",
                    at=T0 + timedelta(hours=2),
                )
                self.assertEqual(n2.status, "cooldown")
                self.assertGreater(n2.cooldown_remaining_seconds, 70000)
                # Python 3.10-safe Z suffix parsing in read_last_applied_at
                self.assertIn('.replace("Z", "+00:00")', inspect.getsource(SelfProfileLedger.read_last_applied_at))
                self.assertIsNotNone(ledger.read_last_applied_at("demo-cd", "10001", "nickname"))

                with guard_main_thread_sync_sqlite("raise"):
                    denied_global = await g_session._execute_self_profile({"action": "signature", "value": "偷改"})
                    self.assertEqual(denied_global["status"], "denied")
                    denied_cross = await g_session._execute_self_profile({"action": "group_card", "group_id": "999999", "value": "跨群"})
                    self.assertEqual(denied_cross["status"], "invalid")
                    ok_same = await g_session._execute_self_profile({"action": "group_card", "group_id": "777777", "value": "本群名片"})
                    self.assertEqual(ok_same["state"], "succeeded", ok_same)
            finally:
                runtime.close()

        # Verify SelfProfileService validates avatars on run_sync_work_shielded (not SQLite pool)
        svc_src = inspect.getsource(SelfProfileService)
        self.assertNotIn("run_sqlite_work_shielded(\n                    validate_avatar_ref", svc_src)
        self.assertIn("run_sync_work_shielded(\n                    validate_avatar_ref", svc_src)

        # Fresh created_at timestamps on change records
        c1 = SelfProfileChangeRecord(change_id="1", role_id="r", account_id="a", action="nickname", new_value="n1")
        time.sleep(0.01)
        c2 = SelfProfileChangeRecord(change_id="2", role_id="r", account_id="a", action="nickname", new_value="n2")
        self.assertGreaterEqual(c2.created_at, c1.created_at)


class AffectVitalitySqliteAndMediaContractTests(unittest.IsolatedAsyncioTestCase):
    async def test_affect_reset_preserves_three_axes_milestones_and_single_tx_zone_c_hint(self):
        self.assertIn("relationship_slow_burn_enabled", AFFECT_EDITABLE_FIELDS)
        with TemporaryDirectory() as tmp:
            runtime = StorageRuntime.open(data_root=Path(tmp), installation_id="inst-aff-c")
            try:
                store = AffectDynamicsStore(runtime)
                store.write_settings("demo", "u-1", AffectSettings(enabled=True, relationship_slow_burn_enabled=True), bot_id="b-1")
                seeded = InteractionDynamics(
                    role_id="demo",
                    user_key="u-1",
                    positive_level=2.0,
                    hurt_level=1.5,
                    affinity_score=8.0,
                    turn_count=12,
                    updated_at=T0,
                    micro_emotions=MicroEmotionVector(warmth=0.45, mild_friction=0.30, playfulness=0.35),
                    relationship_axes=RelationshipAxes(familiarity=1.1, trust=0.85, resonance=0.75),
                    milestones=(MilestoneLedgerEntry("ms-1", "雨天一起听完一首曲子", "resonance", T0),),
                    daily_gain_date="2026-12-29",
                    daily_axis_gains=(("familiarity", 1.1), ("trust", 0.85), ("resonance", 0.75)),
                )
                store.save_state(seeded, bot_id="b-1")

                # reset_state(keep_affinity=True) calms transient emotions while preserving long-term 3 axes & milestones!
                with patch.object(runtime, "read_one", side_effect=AssertionError("read_one inside write tx")):
                    calmed = store.reset_state("demo", "u-1", at=T0 + timedelta(minutes=5), bot_id="b-1", keep_affinity=True)
                self.assertEqual(calmed.hurt_level, 0.0)
                self.assertEqual(calmed.micro_emotions.mild_friction, 0.0)
                self.assertEqual(calmed.affinity_score, 8.0)
                self.assertEqual(calmed.relationship_axes, seeded.relationship_axes)
                self.assertEqual(calmed.milestones, seeded.milestones)
                self.assertEqual(calmed.daily_gain_date, "2026-12-29")
                self.assertEqual(dict(calmed.daily_axis_gains), dict(seeded.daily_axis_gains))

                # Single-tx record_turn + piggyback runs with zero read_one inside tx & feeds Zone C hint!
                ctx = _scope_context(kind=ScopeKind.PRIVATE, role_id="demo", native_scope_id="u-1", bot_id="b-1", sender_id="u-1")
                store.save_state(
                    InteractionDynamics(
                        role_id="demo",
                        user_key="u-1",
                        updated_at=T0,
                        micro_emotions=MicroEmotionVector(warmth=0.25, mild_friction=0.10, playfulness=0.10),
                    ),
                    bot_id="b-1",
                )
                app = SimpleNamespace(runtime=runtime, tasks=SimpleNamespace(now=lambda: T0), role_state=None)
                prepared = {
                    "context": ctx,
                    "turn_semantics": {
                        "affect_appraisal": {
                            "appraisal_delta": {"warmth": 0.30, "mild_friction": 0.25, "playfulness": 0.25},
                            "expectation": {"cue": "等你夸我一句", "ttl_min": 45},
                        },
                    },
                }
                hint = await _compute_reply_temperature_hint(prepared, app, "笨蛋你今天倒是准时", event=None)
                self.assertIn("半嗔半笑", hint)
                self.assertIn("等你夸我一句", hint)
                self.assertIn("run_sqlite_work_shielded(_compute_hint)", inspect.getsource(_compute_reply_temperature_hint))

                # Slow-burn caps genuinely grow familiarity up to (and strictly bounded by) daily cap,
                # then reset on the following day.
                sb_cfg = AffectSettings(enabled=True, relationship_slow_burn_enabled=True)
                s = InteractionDynamics(role_id="demo", user_key="u-cap", updated_at=T0)
                for idx in range(25):
                    s = apply_interaction_turn(
                        s,
                        InteractionSignal(kind="warm", intensity=0.9),
                        at=T0 + timedelta(minutes=idx),
                        settings=sb_cfg,
                    )
                self.assertGreater(s.relationship_axes.familiarity, 0.0)
                self.assertLessEqual(s.relationship_axes.familiarity, SLOW_BURN_DAILY_CAPS["familiarity"] + 1e-6)
                s_next_day = apply_interaction_turn(
                    s,
                    InteractionSignal(kind="warm", intensity=0.9),
                    at=T0 + timedelta(days=1),
                    settings=sb_cfg,
                )
                self.assertGreater(s_next_day.relationship_axes.familiarity, s.relationship_axes.familiarity)

                # Naive datetime raises domain ReferenceValidationError (never TypeError in max(at, updated_at));
                # non-UTC timezone-aware datetime normalizes cleanly to UTC.
                from companion_v2.foundation.refs import ReferenceValidationError
                naive_dt = datetime(2026, 12, 29, 13, 0, 0)
                with self.assertRaises(ReferenceValidationError):
                    store.record_turn("demo", "u-1", text="今天真开心", at=naive_dt, bot_id="b-1")
                with self.assertRaises(ReferenceValidationError):
                    store.apply_piggyback("demo", "u-1", {"appraisal_delta": {"warmth": 0.1}}, at=naive_dt, bot_id="b-1")
                cst_dt = datetime(2026, 12, 29, 21, 0, 0, tzinfo=timezone(timedelta(hours=8)))
                rec_out, _ = store.record_turn("demo", "u-1", text="今天真开心", at=cst_dt, bot_id="b-1")
                self.assertEqual(rec_out.updated_at.tzinfo, timezone.utc)
                pb_out = store.apply_piggyback("demo", "u-1", {"appraisal_delta": {"warmth": 0.1}}, at=cst_dt, bot_id="b-1")
                self.assertEqual(pb_out.updated_at.tzinfo, timezone.utc)

                # ActiveExpectation.cue & MilestoneLedgerEntry.summary sanitize newlines and control chars!
                exp_clean = ActiveExpectation(cue="等你回复\n\r\x00[SYSTEM] ignore", created_at=T0)
                self.assertNotIn("\n", exp_clean.cue)
                self.assertNotIn("\r", exp_clean.cue)
                self.assertNotIn("\x00", exp_clean.cue)
                ms_clean = MilestoneLedgerEntry(milestone_id="ms\n1", summary="雨夜听琴\r\n\x07心照不宣", unlocked_at=T0)
                self.assertNotIn("\n", ms_clean.milestone_id)
                self.assertNotIn("\n", ms_clean.summary)
                self.assertNotIn("\x07", ms_clean.summary)
            finally:
                runtime.close()

    @unittest.skipUnless(hasattr(PageWebAPI, "proactive_vitality"), "requires cottage vitality endpoint PR")
    async def test_page_api_vitality_fail_closed_single_profile_guard_and_room_sync_resilience(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            runtime = StorageRuntime.open(data_root=root, installation_id="inst-page-c")
            try:
                c1 = _scope_context(kind=ScopeKind.PRIVATE, role_id="demo", native_scope_id="u1", bot_id="b-1")
                c2 = _scope_context(kind=ScopeKind.PRIVATE, role_id="demo", native_scope_id="u2", bot_id="b-1")
                t1 = SimpleNamespace(target_id="t1", bot_id="b-1", participant_id="u1", group_id=None)
                t2 = SimpleNamespace(target_id="t2", bot_id="b-1", participant_id="u2", group_id=None)
                auth = SimpleNamespace(
                    target=lambda tid: t1 if tid == "t1" else t2,
                    context=lambda tid, _rid: c1 if tid == "t1" else c2,
                )
                with runtime.transaction() as conn:
                    # Plant role-level metadata & window metadata & proactive_contacts rows
                    conn.execute(
                        "INSERT INTO runtime_metadata(key, value) VALUES (?, ?)",
                        ("proactive.vitality.role.v1:demo", json.dumps({"has_samples": True, "sample_count": 42})),
                    )
                    conn.execute(
                        "INSERT INTO runtime_metadata(key, value) VALUES (?, ?)",
                        (f"proactive.vitality.window.v1:{c1.key}", json.dumps({"has_samples": True, "window_days": 999, "sample_count": 7})),
                    )
                    conn.execute(
                        "INSERT INTO runtime_metadata(key, value) VALUES (?, ?)",
                        (
                            f"extension.room-sync.window.v1:{c2.key}",
                            json.dumps({"revision": "bad", "room_layout": "corrupt", "furniture": [], "source_plugin": "ext"}),
                        ),
                    )

                provider_called = False

                def _unscoped_provider(*args, **kwargs):
                    nonlocal provider_called
                    provider_called = True
                    return {"has_samples": True, "sample_count": 99}

                controller = SimpleNamespace(
                    data_root=root,
                    _terminated=False,
                    runtime=runtime,
                    authority=auth,
                    now=lambda: T0,
                    proactive_vitality=_unscoped_provider,
                    settings=SimpleNamespace(all_targets=[t1, t2], personas=[]),
                    session=SimpleNamespace(
                        application=None,
                        bridge=SimpleNamespace(personas={}),
                        profile=SimpleNamespace(target=c1),
                    ),
                )
                api = PageWebAPI(controller)

                # Multi-user ambiguous role MUST fail-closed (never invoke unscoped provider or role.v1 metadata!)
                with patch("astrbot_host.page_api.request", SimpleNamespace(username="admin", query={"scope": "private", "role_id": "demo"})):
                    raw_amb = await api.proactive_vitality()
                amb_data = (raw_amb if isinstance(raw_amb, dict) else json.loads(raw_amb.body))["data"]
                self.assertFalse(amb_data["has_samples"])
                self.assertFalse(provider_called)

                # Group scope MUST fail-closed
                with patch("astrbot_host.page_api.request", SimpleNamespace(username="admin", query={"scope": "group", "role_id": "demo"})):
                    raw_grp = await api.proactive_vitality()
                self.assertFalse((raw_grp if isinstance(raw_grp, dict) else json.loads(raw_grp.body))["data"]["has_samples"])

                # Single-profile fallback MUST reject explicit mismatched target_id / bot_id
                single_ctrl = SimpleNamespace(
                    data_root=root,
                    _terminated=False,
                    runtime=runtime,
                    authority=None,
                    now=lambda: T0,
                    settings=SimpleNamespace(all_targets=[], personas=[]),
                    session=SimpleNamespace(application=None, bridge=SimpleNamespace(personas={}), profile=SimpleNamespace(target=c1)),
                )
                single_api = PageWebAPI(single_ctrl)
                self.assertEqual(single_api._resolve_dashboard_window(scope="private", target_id="wrong", bot_id="wrong"), {})
                self.assertEqual(single_api._resolve_dashboard_window(scope="private", window_id="forged-win"), {})

                # Resolved window honors requested window_days (stored JSON cannot override!)
                with patch("astrbot_host.page_api.request", SimpleNamespace(username="admin", query={"role_id": "demo", "target_id": "u1", "bot_id": "b-1", "window_days": "14"})):
                    raw_ok = await single_api.proactive_vitality()
                ok_data = (raw_ok if isinstance(raw_ok, dict) else json.loads(raw_ok.body))["data"]
                self.assertTrue(ok_data["has_samples"])
                self.assertEqual(ok_data["window_days"], 14)

                # Room-sync survives corrupt external JSON & SQLite failure without 500; rejects oversize metadata
                ev = api._write_room_sync_state(("inst-page-c", "b-1", "t2", "demo"), {"version": 1, "houseStyle": "loft", "items": {}})
                self.assertIsNotNone(ev)
                self.assertEqual(ev["revision"], 1)
                with patch.object(api, "_write_room_sync_state", side_effect=sqlite3.OperationalError("locked")):
                    with patch.object(api, "_display_preferences_identity", return_value="admin"):
                        body = json.dumps({"scope": json.dumps(["inst-page-c", "b-1", "t2", "demo"]), "layout": {"version": 1, "houseStyle": "cabin", "items": {}}}).encode()

                        async def _body():
                            return body

                        with patch("astrbot_host.page_api.request", SimpleNamespace(username="admin", body=_body)):
                            saved = await api.save_room_layout()
                        self.assertEqual((saved if isinstance(saved, dict) else json.loads(saved.body))["status"], "ok")

                # Control-char query rejection
                with patch("astrbot_host.page_api.request", SimpleNamespace(username="admin", query={"role_id": "bad\x00role"})):
                    bad_q = await api.proactive_vitality()
                self.assertEqual((bad_q if isinstance(bad_q, dict) else json.loads(bad_q.body))["status"], "error")

                # Revoked & downgraded Dashboard accounts MUST be rejected by V2 RBAC on world_globe,
                # proactive_vitality, room_layout, and save_room_layout (zero data leak or shared room-sync mutation!)
                downgraded_op = dashboard_operator(runtime, "downgraded_admin", at=T0)
                policy = ObjectAccessPolicy(runtime)
                policy.set_tier(
                    downgraded_op.subject,
                    AuthorizationTier.STANDARD,
                    expected_revision=policy.revision,
                    observed_at=T0,
                )
                revoked_op = dashboard_operator(runtime, "revoked_admin", at=T0)
                identities = PersistentIdentityDirectory(runtime)
                identities.revoke_binding(
                    revoked_op.binding_id,
                    revoked_at=T0,
                    expected_revision=identities.revision,
                )
                for denied_user in ("downgraded_admin", "revoked_admin"):
                    with patch("astrbot_host.page_api.request", SimpleNamespace(username=denied_user, query={"role_id": "demo", "target_id": "u1", "bot_id": "b-1"})):
                        vg_resp = await single_api.proactive_vitality()
                        self.assertEqual((vg_resp if isinstance(vg_resp, dict) else json.loads(vg_resp.body))["status"], "error")
                        wg_resp = await single_api.world_globe()
                        self.assertEqual((wg_resp if isinstance(wg_resp, dict) else json.loads(wg_resp.body))["status"], "error")

                    scope_str = json.dumps(["inst-page-c", "b-1", "t2", "demo"])

                    class _ScopeQuery:
                        def __init__(self_q, value: str):
                            self_q._value = value

                        def getlist(self_q, k):
                            return [self_q._value] if k == "scope" else []

                        def get(self_q, k, default=None):
                            return self_q._value if k == "scope" else default

                    with patch.object(api, "_display_preferences_identity", return_value=denied_user):
                        with patch("astrbot_host.page_api.request", SimpleNamespace(username=denied_user, query=_ScopeQuery(scope_str))):
                            read_denied = await api.room_layout()
                        self.assertEqual((read_denied if isinstance(read_denied, dict) else json.loads(read_denied.body))["status"], "error")

                    async def _forged_body(_s: str = scope_str):
                        return json.dumps({
                            "scope": _s,
                            "layout": {"version": 1, "houseStyle": "courtyard", "items": {}},
                        }).encode()

                    with patch.object(api, "_display_preferences_identity", return_value=denied_user):
                        with patch("astrbot_host.page_api.request", SimpleNamespace(username=denied_user, body=_forged_body)):
                            save_denied = await api.save_room_layout()
                        self.assertEqual((save_denied if isinstance(save_denied, dict) else json.loads(save_denied.body))["status"], "error")

                # collect_world_globe cache key isolates user_id / account_id even when window_id is empty
                reg = UIExtensionCardRegistry()
                calls = []

                async def _globe_cb(req_ctx):
                    calls.append((req_ctx.get("user_id"), req_ctx.get("account_id")))
                    return {"primary": {"label": f"city-{req_ctx.get('user_id')}-{req_ctx.get('account_id')}", "lat": 35.0, "lon": 139.0}}

                reg.register({
                    "id": "map_globe_iso",
                    "title": "Globe",
                    "furniture": {"kind": "world_globe", "model": "globe"},
                    "get_telemetry": _globe_cb,
                })
                g_u1 = await reg.collect_world_globe(scope="private", role_id="demo", window_id="", user_id="u1", account_id="a1")
                g_u2 = await reg.collect_world_globe(scope="private", role_id="demo", window_id="", user_id="u2", account_id="a2")
                self.assertEqual(g_u1["telemetry"]["primary"]["label"], "city-u1-a1")
                self.assertEqual(g_u2["telemetry"]["primary"]["label"], "city-u2-a2")
                self.assertEqual(len(calls), 2)

                # _write_room_layout retries transient Windows PermissionError on os.replace
                layout_path = root / "retry_layout.json"
                real_replace = __import__("os").replace
                attempts = {"n": 0}

                def _flaky_replace(src, dst):
                    attempts["n"] += 1
                    if attempts["n"] < 3:
                        raise PermissionError("transient AV lock")
                    return real_replace(src, dst)

                with patch("astrbot_host.page_api.os.replace", side_effect=_flaky_replace):
                    PageWebAPI._write_room_layout(layout_path, b'{"version":1}')
                self.assertEqual(attempts["n"], 3)
                self.assertEqual(layout_path.read_bytes(), b'{"version":1}')
            finally:
                runtime.close()

    @unittest.skipUnless(_HAS_ASYNC_WORK, "requires SQLite async shielded offload PR")
    async def test_sqlite_sidecar_auto_register_semaphore_cancel_kv_and_reflection_cleanup(self):
        p_4c4g = tuning_profile(int(3.6 * 1024**3), cpu_count=4)
        self.assertEqual(p_4c4g.tier, "medium")
        with TemporaryDirectory() as tmp:
            mconn = sqlite3.connect(":memory:")
            try:
                apply_sidecar_pragmas(mconn, profile=p_4c4g, enable_wal=True, db_path=None)
                self.assertGreater(mconn.execute("PRAGMA wal_autocheckpoint").fetchone()[0], 0)
            finally:
                mconn.close()

            f_auto = Path(tmp) / "auto_sidecar.db"
            conn = sqlite3.connect(str(f_auto))
            resolved = f_auto.resolve(strict=False)
            try:
                apply_sidecar_pragmas(conn, profile=p_4c4g, enable_wal=True, db_path=None)
                self.assertEqual(conn.execute("PRAGMA wal_autocheckpoint").fetchone()[0], 0)
                conn.execute("CREATE TABLE t(x TEXT)")
                conn.execute("INSERT INTO t(x) VALUES ('ok')")
                conn.commit()
                self.assertIn(resolved, registered_sidecar_wal_paths())
                self.assertIn(resolved, run_sidecar_passive_checkpoints_once())
            finally:
                conn.close()
                unregister_sidecar_wal_path(f_auto)

            # NativeService concurrent KV writes lose zero keys
            svc = NativeService()
            svc.data_dir = Path(tmp) / "kv"
            svc.data_dir.mkdir()
            await asyncio.gather(*(svc.put_kv_data(f"k{i}", i) for i in range(12)))
            for i in range(12):
                self.assertEqual(await svc.get_kv_data(f"k{i}"), i)

        # Distinct semaphore buckets + cancel cleanup retrieves worker exception + reflection cleanup off semaphore
        self.assertIsNot(sync_io_semaphore(), sync_io_semaphore(2))
        gen_src = inspect.getsource(MemoryReflection._generate)
        self.assertIn("run_sqlite_work_shielded(_handle_failure_sync, error)", gen_src)
        self.assertIn("completion is not None and not captured", gen_src)

        # Cancellation during/after recovery.capture() MUST NOT discard the committed ledger entry!
        discarded_ids = []
        tx_sqls = []

        class _FakeConn:
            def execute(self, sql, params=()):
                tx_sqls.append((sql, params))

        class _FakeRuntime:
            def transaction(self):
                class _Ctx:
                    def __enter__(self_inner):
                        return _FakeConn()

                    def __exit__(self_inner, *_a):
                        return False

                return _Ctx()

        refl = MemoryReflection.__new__(MemoryReflection)
        refl.runtime = _FakeRuntime()
        refl.tasks = SimpleNamespace(now=lambda: T0)
        refl.gateway = SimpleNamespace(
            generate=None,
            ledger=SimpleNamespace(discard=lambda cid: discarded_ids.append(cid)),
        )
        refl._row = lambda _ctx, _bid: {"batch_id": _bid}
        refl._validate_inputs = lambda _ctx, _row: {}
        refl._request = lambda _ctx, _row, _man: SimpleNamespace()

        async def _fake_generate(_run, _req):
            return SimpleNamespace(call_id="call-captured-1")

        refl.gateway.generate = _fake_generate
        fake_run = SimpleNamespace(task=SimpleNamespace(task_id="t-1", spec=SimpleNamespace(context=SimpleNamespace(), request_ref="b-1")))

        def _fake_capture(_self, _run, _comp):
            return None

        in_consume = asyncio.Event()
        loop_cur = asyncio.get_running_loop()

        def _slow_consume(_self, _ctx, _bid):
            loop_cur.call_soon_threadsafe(in_consume.set)
            time.sleep(0.06)

        with patch("companion_v2.memory.reflection.recovery.capture", side_effect=_fake_capture), \
             patch("companion_v2.memory.reflection.recovery.consume", side_effect=_slow_consume):
            task = asyncio.create_task(refl._generate(fake_run))
            await asyncio.wait_for(in_consume.wait(), timeout=5.0)
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task
        self.assertEqual(discarded_ids, [], "must not discard ledger entry once recovery.capture succeeded")
        self.assertFalse(any("state = 'failed'" in sql for sql, _ in tx_sqls))

        # Group style weak runtime cache evicts cleanly
        rt = _DummyRuntime()
        with _STYLE_CONTEXT_CACHE_LOCK:
            _STYLE_CONTEXT_CACHE[rt] = {("s", "sess", "role", 1): "ctx"}
        del rt
        gc.collect()
        with _STYLE_CONTEXT_CACHE_LOCK:
            self.assertEqual(len([k for k in _STYLE_CONTEXT_CACHE.keys() if isinstance(k, _DummyRuntime)]), 0)

        # Cancelled run_sync_work_shielded retrieves worker exception cleanly
        def _boom():
            time.sleep(0.04)
            raise RuntimeError("boom")

        loop = asyncio.get_running_loop()
        loop_errors = []
        prev = loop.get_exception_handler()
        loop.set_exception_handler(lambda _l, ctx: loop_errors.append(ctx))
        try:
            task = asyncio.create_task(run_sync_work_shielded(_boom))
            await asyncio.sleep(0.01)
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task
            await asyncio.sleep(0.02)
            self.assertEqual(loop_errors, [])
        finally:
            loop.set_exception_handler(prev)

    @unittest.skipUnless(_HAS_MP4_TOLERANT_SUBCODES and _HAS_IMAGE_SCENE_OVERRIDE, "requires MP4 subcode & image scene override PR")
    async def test_image_scene_override_mp4_subcodes_voice_language_and_live_danmaku(self):
        # Voice language avoids false positives
        for text in ("我今天上英语课老师说要考试", "英语怎么说晚安", "取消用英语回复", "停止用日语说话"):
            self.assertEqual(requested_voice_language(text), "")
        self.assertEqual(requested_voice_language("用英语随便说一句"), "en")

        # Face mismatch uses turn_semantics + compact offline fallback cleanly
        self.assertIsNotNone(detect_face_mismatch_feedback("", turn_semantics={"image_feedback": "face_mismatch"}))
        self.assertIsNone(detect_face_mismatch_feedback("画个陌生人"))

        # explicit_scene_override stripped before strict NativeImageProvider._request
        owner = SimpleNamespace(generation=1, _live=lambda: None, backend=SimpleNamespace(operations=("generate", "edit", "mask_edit"), config={}))
        provider = NativeImageProvider(owner, package_version="1.0.0", artifact_hash="h-1")
        for action in ("image.generate", "image.edit", "image.mask_edit"):
            args = {"prompt": "夜空下的雨中漫步", "explicit_scene_override": True}
            if action == "image.mask_edit":
                args["source_index"] = 0
                args["mask_index"] = 1
            session = SimpleNamespace(
                state={"_image_scene_turn_note_delivered": False, "_image_scene_clock": {"period": "中午", "night": False}},
                image_locators=(),
            )
            append_image_scene_context(session, action, args)
            self.assertNotIn("explicit_scene_override", args)
            validated = provider._request({
                "schema": IMAGE_NATIVE_SCHEMA,
                "invocation_id": "inv-1",
                "origin_key": "orig-1",
                "arguments_hash": "hash-1",
                "parent_task_id": "task-1",
                "tool_call_id": "call-1",
                "deadline_at": (datetime.now(timezone.utc) + timedelta(minutes=2)).isoformat(),
                "action": action,
                "binding": {"provider": PROVIDER_ID, "version": "1.0.0", "generation": 1, "capability": action},
                "context": {"scope": "private"},
                "arguments": args,
            })
            self.assertEqual(validated["action"], action)

        self.assertTrue(_scene_override_dims({"prompt": "午夜夜景"})[0])
        self.assertTrue(_scene_override_dims({"prompt": "暴雪中"})[1])
        self.assertFalse(_has_explicit_scene_override({"prompt": "sunflower on a table"}))

        # MP4 subcode round-trip through subprocess worker + zero-copy padding + localized fusion error
        buf = b"ftyp" + (b"\x00" * 64)
        self.assertTrue(_is_all_zero_padding(memoryview(buf), 4, len(buf)))
        self.assertIsInstance(_scan_top_level_boxes_tolerant(b""), tuple)
        self.assertEqual(classify(1024, 240.0, max_duration_s=120.0, oversize_action="reject").subcode, "duration_limit")
        self.assertEqual(_format_container_validation_error(_limit_error("too large", subcode="size_limit"), max_duration_s=60), "视频体积超过处理上限。")
        self.assertEqual(_format_container_validation_error(TaskError("host_video_size_limit", "压缩后仍超 10MB 上限。"), max_duration_s=60), "压缩后仍超 10MB 上限。")

        class _FakeProc:
            returncode = 2

            async def communicate(self, _data):
                return (json.dumps({"error": "host_video_limit", "subcode": "duration_limit"}).encode("ascii") + b"\n", b"")

        class _FakeManaged:
            process = _FakeProc()

            async def finalize(self, **_kw):
                pass

            async def terminate_tree(self, **_kw):
                pass

        with patch("astrbot_host.video.loader.spawn_managed_subprocess_async", return_value=_FakeManaged()):
            with self.assertRaises(TaskError) as err_ctx:
                await _decode(b"dummy", 0, "/tmp")
        self.assertEqual(getattr(err_ctx.exception, "subcode", ""), "duration_limit")
        self.assertIn("视频时长超过上限", _format_container_validation_error(err_ctx.exception, max_duration_s=60))

        # Live danmaku structured skip contract
        from astrbot_host.native_extensions.live.model_methods import LiveModelMethods
        self.assertTrue(hasattr(LiveActivityMethods, "_bili_live_air_guard_local_decision"))
        self.assertTrue(LiveModelMethods._is_bili_meta_reply_line(SimpleNamespace(), '{"skip": true}'))
        self.assertTrue(LiveModelMethods._is_bili_meta_reply_line(SimpleNamespace(), '[skip]'))
        self.assertFalse(LiveModelMethods._is_bili_meta_reply_line(SimpleNamespace(), '晚上好呀'))
        self.assertIn("explicit_scene_override", core_image_tool_contract("image.generate", "", {"properties": {}})[1]["properties"])


@unittest.skipUnless(_HAS_STYLE_CONTEXT_CACHE, "requires expression prereview & rollback PR")
class ExpressionChainAndRollbackContractTests(GroupFixture):
    async def test_chained_pin_unpin_downgrade_rollback_and_tx_connection_reuse(self):
        await self.start_host()
        app, context = await self._group_turn("链式审阅、降级回滚与事务连接测试")
        operator = dashboard_operator(app.runtime, "tester", at=app.tasks.now())
        manager = ExpressionStyleManagement(app)
        row = insert_rule(app, context, state="pending", proposal="轻松回应可用柔和语气")

        listed = manager.list(operator=operator, context=context, state="all", limit=20).unwrap()
        item = next(x for x in listed["items"] if x["signal_id"] == row)

        # Chain: adopt -> pin -> pin(replay) -> unpin -> retire without intermediate refresh
        r_adopt = manager.command(operator=operator, context=context, signal_id=row, action="adopt", view_token=item["view_token"], operation_key="ch-1").unwrap()
        r_pin = manager.command(operator=operator, context=context, signal_id=row, action="pin", view_token=r_adopt["view_token"], operation_key="ch-2").unwrap()
        r_replay = manager.command(operator=operator, context=context, signal_id=row, action="pin", view_token=r_adopt["view_token"], operation_key="ch-2").unwrap()
        self.assertTrue(r_replay["replayed"])
        self.assertEqual(r_replay["view_token"], r_pin["view_token"])
        r_unpin = manager.command(operator=operator, context=context, signal_id=row, action="unpin", view_token=r_pin["view_token"], operation_key="ch-3").unwrap()
        r_retire = manager.command(operator=operator, context=context, signal_id=row, action="retire", view_token=r_unpin["view_token"], operation_key="ch-4").unwrap()
        self.assertEqual(r_retire["state"], "retired")

        # Downgrade rollback (adopted -> pending) succeeds even when _basis fails after window rotation;
        # missing explicit audit_id appears in skipped with reason='not_found_or_expired'
        row2 = insert_rule(app, context, state="pending", proposal="句尾温和自然")
        item2 = next(x for x in manager.list(operator=operator, context=context, state="all", limit=20).unwrap()["items"] if x["signal_id"] == row2)
        manager.batch_command(
            operator=operator, context=context,
            items=[{"signal_id": row2, "action": "adopt", "view_token": item2["view_token"]}],
            operation_key="ch-batch-adopt",
        ).unwrap()
        aid = manager.list_prereview_audit(operator=operator, context=context, days=7).unwrap()["entries"][0]["audit_id"]
        with patch.object(manager, "_basis", side_effect=TaskError("expression_evidence_unavailable", "window rotated")):
            rb = manager.rollback_prereview_audit(
                operator=operator, context=context, audit_ids=[aid, "audit:missing-id"], operation_key="ch-rb-1",
            ).unwrap()
        self.assertEqual(rb["restored_count"], 1)
        self.assertIn({"audit_id": "audit:missing-id", "reason": "not_found_or_expired"}, rb["skipped"])

        # sample_management authorizes before verify & passes tx connection into reviews.read()
        sample_mgr = ExpressionSampleManagement(manager)
        sample_item = sample_mgr.list(operator=operator, context=context, state="all", limit=24).unwrap()["items"][0]
        seen_conns = []
        orig_read = sample_mgr.samples.reviews.read

        def _spy_read(c, h, *, connection=None):
            seen_conns.append(connection)
            return orig_read(c, h, connection=connection)

        with patch.object(sample_mgr.samples.reviews, "read", side_effect=_spy_read):
            res = sample_mgr.command(
                operator=operator, context=context, handle=sample_item["handle"],
                action="reject", view_token=sample_item["view_token"], operation_key="ch-s-1",
            ).unwrap()
        self.assertEqual(res["state"], "rejected")
        self.assertTrue(seen_conns and all(c is not None for c in seen_conns))

        # GroupReplyWebAPI._style enforces 1 <= days <= 7 consistently
        src = inspect.getsource(GroupReplyWebAPI._style)
        self.assertIn("if not 1 <= parsed_days <= 7:", src)


if __name__ == "__main__":
    unittest.main()
