"""End-to-end runtime wiring tests for self_profile config, storage.sqlite_low_io, and expression prereview_mode."""

from __future__ import annotations

import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

from astrbot_host.core_reply_tools import CoreReplyToolSession
from astrbot_host.host_options_api import HostOptionsWebAPI
from astrbot_host.storage_api import StorageWebAPI
from companion_v2.execution.models import digest
from companion_v2.expression.configuration import DEFAULTS as EXPR_DEFAULTS
try:
    from companion_v2.expression.prereview import PrereviewAuditLog
    _HAS_PREREVIEW = True
except ImportError:
    PrereviewAuditLog = None  # type: ignore[assignment]
    _HAS_PREREVIEW = False
from companion_v2.foundation.refs import ScopeKind, ScopeRef, SubjectKind, SubjectRef
from companion_v2.identity_policy.models import AuthenticatedHostPrincipal, ResolvedIdentity, RoleBinding
try:
    from companion_v2.ports.self_profile import (
        SelfProfileCapabilities,
        SelfProfileLedger,
        SelfProfilePolicy,
        SelfProfileResult,
        SelfProfileService,
        merge_self_profile_policy,
    )
    _HAS_SELF_PROFILE = True
except ImportError:
    SelfProfileCapabilities = None  # type: ignore[assignment]
    SelfProfileLedger = None  # type: ignore[assignment]
    SelfProfilePolicy = None  # type: ignore[assignment]
    SelfProfileResult = None  # type: ignore[assignment]
    SelfProfileService = None  # type: ignore[assignment]
    merge_self_profile_policy = None  # type: ignore[assignment]
    _HAS_SELF_PROFILE = False
from companion_v2.storage.runtime import StorageRuntime
from companion_v2.storage.sqlite_tuning import active_sqlite_tuning_profile, clear_active_sqlite_tuning_profile
from companion_v2.storage.tuning_config import clear_active_performance_plan, resolve_performance_plan
from tests import test_expression_v1_pipeline as pipeline
from tests.group_host_support import GroupFixture, group_config
from tests.test_expression_v1_pipeline import RULE, ExpressionFixture, materials
from tests.test_host_application import HostFixture
from tests.test_management_access import INSTALLATION
from tests.test_role_tool_loop import answered


class _FakeSelfProfilePort:
    def __init__(self):
        self.avatar_calls: list[tuple[str, str]] = []

    async def capabilities(self, *, account_id: str, platform: str = "") -> SelfProfileCapabilities:
        return SelfProfileCapabilities(
            platform=platform or "onebot",
            avatar=True,
            signature=True,
            nickname=True,
            group_card=True,
        )

    async def update_avatar(self, *, account_id: str, file_ref: str) -> SelfProfileResult:
        self.avatar_calls.append((account_id, file_ref))
        return SelfProfileResult(ok=True, status="applied", action="avatar", new_value=file_ref)

    async def update_signature(self, *, account_id: str, long_nick: str) -> SelfProfileResult:
        return SelfProfileResult(ok=True, status="applied", action="signature", new_value=long_nick)

    async def update_nickname(self, *, account_id: str, nickname: str, personal_note: str | None = None) -> SelfProfileResult:
        return SelfProfileResult(ok=True, status="applied", action="nickname", new_value=nickname)

    async def update_group_card(self, *, account_id: str, group_id: str, card: str) -> SelfProfileResult:
        return SelfProfileResult(ok=True, status="applied", action="group_card", new_value=card)


@unittest.skipUnless(_HAS_SELF_PROFILE, "requires self_profile module")
class SelfProfileConfigWiringTests(unittest.TestCase):
    def test_config_self_profile_merges_only_when_proactive_enabled_and_mounts_tool(self):
        with tempfile.TemporaryDirectory() as tmp:
            runtime = StorageRuntime.open(data_root=Path(tmp), installation_id=INSTALLATION)
            try:
                role = SubjectRef(INSTALLATION, SubjectKind.BOT, "role-1")
                user = SubjectRef(INSTALLATION, SubjectKind.HUMAN, "user-1")
                with runtime.transaction() as conn:
                    conn.execute(
                        """INSERT INTO subject_access_tiers(subject_kind, subject_id, tier, revision, updated_at)
                           VALUES (?, ?, ?, ?, ?)
                           ON CONFLICT(subject_kind, subject_id) DO UPDATE SET tier = excluded.tier""",
                        (user.kind.value, user.subject_id, "core", 1, "2026-01-01T00:00:00+00:00"),
                    )
                scope = ScopeRef(INSTALLATION, "onebot", ScopeKind.PRIVATE, "u-1", "bot-1", "10001", "conv-1", "u-1")
                ctx = SimpleNamespace(
                    scope=scope,
                    role_binding=RoleBinding(scope, role, 1),
                    actor=ResolvedIdentity(
                        AuthenticatedHostPrincipal(INSTALLATION, "host-1", "onebot", "20002"),
                        user,
                        "b-1",
                        1,
                        1,
                    ),
                )

                # Default safe policy: proactive_enabled=False -> disabled even if allow_avatar=True
                merged_off = merge_self_profile_policy(
                    SelfProfilePolicy(),
                    {"proactive_enabled": False, "allow_avatar": True},
                )
                self.assertFalse(merged_off.self_profile_allow_avatar)

                app = SimpleNamespace(
                    runtime=runtime,
                    config={"self_profile": {"proactive_enabled": False, "allow_avatar": True}},
                )
                executor = CoreReplyToolSession.__new__(CoreReplyToolSession)
                executor.application = app
                executor.context = ctx
                executor.event = None
                executor.state = {}
                executor.prepared = None
                token_off = executor._self_profile_policy_token()
                self.assertFalse(executor._self_profile_enabled())

                # Turning ON proactive_enabled + allow_avatar in config activates tool mounting & rotates token
                app.config["self_profile"]["proactive_enabled"] = True
                token_on = executor._self_profile_policy_token()
                self.assertNotEqual(token_off, token_on)
                self.assertTrue(executor._self_profile_enabled())

                # Ledger with config_override reflects merged policy without clobbering SQLite row
                pol = SelfProfileLedger(runtime, config_override=app.config["self_profile"]).read_policy("role-1", "10001")
                self.assertTrue(pol.self_profile_proactive_enabled)
                self.assertTrue(pol.self_profile_allow_avatar)
                self.assertFalse(pol.self_profile_allow_signature)
                raw_pol = SelfProfileLedger(runtime).read_policy("role-1", "10001")
                self.assertFalse(raw_pol.self_profile_allow_avatar)
            finally:
                runtime.close()


@unittest.skipUnless(_HAS_SELF_PROFILE, "requires self_profile module")
class SelfProfilePolicyMergePreservationTests(unittest.IsolatedAsyncioTestCase):
    async def test_merge_preserves_proactive_flag_avatar_whitelist_and_custom_cooldowns(self):
        with tempfile.TemporaryDirectory() as tmp:
            runtime = StorageRuntime.open(data_root=Path(tmp), installation_id=INSTALLATION)
            try:
                base = SelfProfilePolicy(
                    self_profile_allow_avatar=False,
                    self_profile_allow_signature=False,
                    self_profile_allow_nickname=False,
                    self_profile_allow_group_card=False,
                    self_profile_proactive_enabled=False,
                    allowed_avatar_sources=("wardrobe",),
                    signature_cooldown_seconds=8888,
                    avatar_cooldown_seconds=7777,
                    nickname_cooldown_seconds=9999,
                    group_card_cooldown_seconds=6666,
                )
                ledger = SelfProfileLedger(runtime)
                ledger.write_policy("role-1", "10001", base)

                cfg_sec = {"proactive_enabled": True, "allow_avatar": True}
                merged = merge_self_profile_policy(base, cfg_sec)
                self.assertTrue(merged.self_profile_proactive_enabled)
                self.assertTrue(merged.self_profile_allow_avatar)
                self.assertFalse(merged.self_profile_allow_signature)
                self.assertEqual(merged.allowed_avatar_sources, ("wardrobe",))
                self.assertEqual(merged.signature_cooldown_seconds, 8888)
                self.assertEqual(merged.avatar_cooldown_seconds, 7777)
                self.assertEqual(merged.nickname_cooldown_seconds, 9999)
                self.assertEqual(merged.group_card_cooldown_seconds, 6666)

                port = _FakeSelfProfilePort()
                service = SelfProfileService(
                    port,
                    SelfProfileLedger(runtime, config_override=cfg_sec),
                    allowed_media_roots=(Path(tmp),),
                )
                avatar_file = Path(tmp) / "wardrobe.png"
                avatar_file.write_bytes(b"\x89PNG\r\n\x1a\n")
                # Disallowed source kind must stay blocked by the preserved whitelist
                blocked = await service.apply_change(
                    role_id="role-1",
                    account_id="10001",
                    action="avatar",
                    value=str(avatar_file),
                    source_kind="selfie",
                    reason="test",
                    proactive=True,
                )
                self.assertFalse(blocked.ok)
                self.assertEqual(port.avatar_calls, [])

                # Allowed source kind succeeds even on proactive=True
                applied = await service.apply_change(
                    role_id="role-1",
                    account_id="10001",
                    action="avatar",
                    value=str(avatar_file),
                    source_kind="wardrobe",
                    reason="test",
                    proactive=True,
                )
                self.assertTrue(applied.ok, applied)
                self.assertEqual(applied.status, "applied")
                self.assertEqual(len(port.avatar_calls), 1)
                self.assertEqual(port.avatar_calls[0][0], "10001")
            finally:
                runtime.close()


@unittest.skipUnless(_HAS_SELF_PROFILE, "requires self_profile module")
class SelfProfileRealMultiControllerWiringTests(GroupFixture, unittest.IsolatedAsyncioTestCase):
    async def test_real_controller_and_host_options_api_drive_core_reply_tool_session(self):
        config = group_config(delivery_mode="preview", group_delivery_mode="preview")
        self.controller = self.make_controller(config)

        def save_cfg(candidate):
            # Replace controller.config with a brand-new dict to ensure resolver reads live config
            self.controller.config = dict(candidate)

        self.controller.save_plugin_config = save_cfg
        await self.start_host()
        try:
            app = self.controller.session.application
            self.assertFalse(hasattr(app, "config"))
            self.assertTrue(callable(getattr(app, "host_config_resolver", None)))

            role = SubjectRef(self.controller.runtime.installation_id, SubjectKind.BOT, "role-real-1")
            user = SubjectRef(self.controller.runtime.installation_id, SubjectKind.HUMAN, "user-real-1")
            with self.controller.runtime.transaction() as conn:
                conn.execute(
                    """INSERT INTO subject_access_tiers(subject_kind, subject_id, tier, revision, updated_at)
                       VALUES (?, ?, ?, ?, ?)
                       ON CONFLICT(subject_kind, subject_id) DO UPDATE SET tier = excluded.tier""",
                    (user.kind.value, user.subject_id, "core", 1, "2026-01-01T00:00:00+00:00"),
                )
            scope = ScopeRef(
                self.controller.runtime.installation_id,
                "onebot",
                ScopeKind.PRIVATE,
                "u-real-1",
                "bot-1",
                "10001",
                "conv-real-1",
                "u-real-1",
            )
            ctx = SimpleNamespace(
                scope=scope,
                role_binding=RoleBinding(scope, role, 1),
                actor=ResolvedIdentity(
                    AuthenticatedHostPrincipal(self.controller.runtime.installation_id, "host-1", "onebot", "20002"),
                    user,
                    "b-real-1",
                    1,
                    1,
                ),
            )
            session = CoreReplyToolSession.__new__(CoreReplyToolSession)
            session.application = app
            session.context = ctx
            session.event = None
            session.state = {}
            session.prepared = None

            token_before = session._self_profile_policy_token()
            self.assertFalse(session._self_profile_enabled())

            # Save self_profile flags via real HostOptionsWebAPI (model_runtime)
            host_api = HostOptionsWebAPI(self.controller)
            view_before = host_api._view()
            edit_token = view_before["edit_tokens"]["model_runtime"]
            req_post = SimpleNamespace(
                username="admin",
                query={},
                body=AsyncMock(
                    return_value=json.dumps({
                        "edit_token": edit_token,
                        "changes": {
                            "self_profile_proactive_enabled": True,
                            "self_profile_allow_avatar": True,
                        },
                    }).encode("utf-8")
                ),
            )
            with patch("astrbot_host.host_options_api.request", req_post), \
                 patch.object(host_api, "_operator", return_value=object()):
                resp = await host_api.model_runtime()
            self.assertEqual(resp["status"], "ok", resp)

            # Real application reads replaced controller.config via host_config_resolver
            self.assertEqual(session._self_profile_config().get("proactive_enabled"), True)
            self.assertEqual(session._self_profile_config().get("allow_avatar"), True)
            token_after = session._self_profile_policy_token()
            self.assertNotEqual(token_before, token_after)
            self.assertTrue(session._self_profile_enabled())
        finally:
            await self.controller.terminate()


class SqliteLowIoWiringTests(unittest.IsolatedAsyncioTestCase):
    def tearDown(self):
        clear_active_performance_plan()
        clear_active_sqlite_tuning_profile()

    def test_resolve_performance_plan_honors_storage_sqlite_low_io(self):
        plan_default = resolve_performance_plan(
            {"storage": {"sqlite_low_io": False}},
            total_memory_bytes=16 * 1024**3,
            cpu_count=8,
            is_32bit=False,
        )
        self.assertGreater(plan_default.sqlite_profile.mmap_size, 0)

        plan_low = resolve_performance_plan(
            {"storage": {"sqlite_low_io": True}},
            total_memory_bytes=16 * 1024**3,
            cpu_count=8,
            is_32bit=False,
        )
        self.assertEqual(plan_low.sqlite_profile.tier, "low_io")
        self.assertEqual(plan_low.sqlite_profile.mmap_size, 0)
        self.assertEqual(plan_low.sqlite_profile.sidecar_mmap_size, 0)
        self.assertEqual(plan_low.values["mmap_size_mb"], 0)
        self.assertEqual(plan_low.values["sidecar_mmap_size_mb"], 0)
        self.assertEqual(plan_low.sqlite_profile.reader_pool_size, 3)

    def test_sqlite_low_io_never_enlarges_cache_or_bypasses_anti_oom_on_low_memory_host(self):
        plan_eco = resolve_performance_plan(
            {"storage": {"sqlite_low_io": False}},
            total_memory_bytes=1 * 1024**3,
            cpu_count=2,
            is_32bit=False,
        )
        plan_eco_low = resolve_performance_plan(
            {"storage": {"sqlite_low_io": True}},
            total_memory_bytes=1 * 1024**3,
            cpu_count=2,
            is_32bit=False,
        )
        self.assertEqual(plan_eco_low.sqlite_profile.tier, "low_io")
        self.assertEqual(plan_eco_low.sqlite_profile.mmap_size, 0)
        self.assertEqual(plan_eco_low.sqlite_profile.sidecar_mmap_size, 0)
        self.assertLessEqual(plan_eco_low.values["cache_size_mb"], plan_eco.values["cache_size_mb"])
        self.assertLessEqual(plan_eco_low.sqlite_profile.cache_size_kib, plan_eco.sqlite_profile.cache_size_kib)
        self.assertLessEqual(plan_eco_low.sqlite_profile.reader_pool_size, plan_eco.sqlite_profile.reader_pool_size)

        # Tiny cgroup container: Anti-OOM clamps cache_size_mb below 16 MB; low_io must keep it clamped
        plan_cgroup = resolve_performance_plan(
            {"storage": {"sqlite_low_io": False}, "performance": {"profile": "ultra", "cache_size_mb": 256}},
            total_memory_bytes=16 * 1024**3,
            cgroup_limit_bytes=512 * 1024**2,
            cpu_count=4,
            is_32bit=False,
        )
        plan_cgroup_low = resolve_performance_plan(
            {"storage": {"sqlite_low_io": True}, "performance": {"profile": "ultra", "cache_size_mb": 256}},
            total_memory_bytes=16 * 1024**3,
            cgroup_limit_bytes=512 * 1024**2,
            cpu_count=4,
            is_32bit=False,
        )
        self.assertLessEqual(plan_cgroup_low.values["cache_size_mb"], plan_cgroup.values["cache_size_mb"])
        self.assertLessEqual(plan_cgroup_low.sqlite_profile.cache_size_kib, plan_cgroup.sqlite_profile.cache_size_kib)

    async def test_storage_api_reads_saves_and_hot_applies_sqlite_low_io(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            runtime = StorageRuntime.open(data_root=root, installation_id=INSTALLATION)
            try:
                cfg: dict = {"storage": {"path": "", "backup_path": "", "retention_count": 10, "retention_days": 90}}
                saved_box = []

                def save_cfg(candidate):
                    cfg.clear()
                    cfg.update(candidate)
                    saved_box.append(candidate)

                controller = SimpleNamespace(
                    config=cfg,
                    data_root=root,
                    default_data_root=root,
                    runtime=runtime,
                    session=None,
                    last_session=None,
                    _control_lock=AsyncMock(),
                    _terminated=False,
                    save_plugin_config=save_cfg,
                )
                import asyncio
                controller._control_lock = asyncio.Lock()
                api = StorageWebAPI(controller)

                # GET status reports sqlite_low_io=False by default
                req_get = SimpleNamespace(username="admin", query={}, body=AsyncMock(return_value=b""))
                with patch("astrbot_host.storage_api.request", req_get), \
                     patch.object(api, "_operator", return_value=object()):
                    st = await api.status()
                self.assertEqual(st["status"], "ok")
                self.assertIs(st["data"]["sqlite_low_io"], False)

                # POST save with sqlite_low_io=True persists config and hot-applies low_io profile
                payload = json.dumps({
                    "action": "save",
                    "path": "",
                    "backup_path": "",
                    "retention_count": 10,
                    "retention_days": 90,
                    "auto_backup_enabled": False,
                    "auto_backup_interval_minutes": 1440,
                    "sqlite_low_io": True,
                }).encode("utf-8")
                req_post = SimpleNamespace(username="admin", query={}, body=AsyncMock(return_value=payload))
                with patch("astrbot_host.storage_api.request", req_post), \
                     patch.object(api, "_operator", return_value=object()):
                    res = await api.update()
                self.assertEqual(res["status"], "ok", res)
                self.assertIs(res["data"]["sqlite_low_io"], True)
                self.assertIs(cfg["storage"]["sqlite_low_io"], True)
                self.assertEqual(active_sqlite_tuning_profile().tier, "low_io")
                self.assertEqual(active_sqlite_tuning_profile().mmap_size, 0)
                self.assertEqual(runtime.tuning_profile.tier, "low_io")
            finally:
                runtime.close()


@unittest.skipUnless(_HAS_PREREVIEW, "requires expression prereview module")
class ExpressionPrereviewModeWiringTests(ExpressionFixture, HostFixture, unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        super().setUp()
        self.expression_profiles()
        self.model_behavior = self._prereview_model
        self._echo_flag = False
        self._confidence = 0.92

    async def _prereview_model(self, envelope):
        if envelope.original.output_format == "role_expression_learning":
            source = json.loads(materials(envelope, "role_expression_samples")[0].payload)
            handles = [item["handle"] for item in source["samples"][:2]]
            return answered(json.dumps({
                "summary": "表达预审测试",
                "signals": [
                    {
                        **RULE,
                        "dimension": "diction" if self._echo_flag else "punctuation",
                        "proposal": "嘛，看在你表现不错的份上就配合你一下吧" if self._echo_flag else "轻松聊天句尾可用波浪号缓和语气",
                        "confidence": self._confidence,
                        "evidence_handles": handles[:1] if self._echo_flag else handles,
                        "is_persona_roleplay_echo": self._echo_flag,
                    },
                ],
            }, ensure_ascii=False))
        return await self.expression_model(envelope)

    async def _run_mode(self, prereview_mode: str, *, echo: bool = False, confidence: float = 0.92):
        self.assertEqual(EXPR_DEFAULTS["prereview_mode"], "manual")
        self._echo_flag = echo
        self._confidence = confidence
        host = await self.start()
        app = host.application
        context = await pipeline.ExpressionReplyPipelineTests.seed(self, host)
        self.configure_expression(
            app,
            {
                "private_learning_enabled": True,
                "auto_adopt_enabled": False,
                "auto_adopt_min_confidence": 0.8,
                "prereview_mode": prereview_mode,
            },
        )
        await self.learn_now(app, context)
        rows = [
            dict(r)
            for r in app.runtime.read_all(
                "SELECT dimension, state, decided_by FROM expression_style_signals ORDER BY ordinal ASC",
                (),
            )
        ]
        owner_key = digest(app.expression_samples.role_owner(context))
        scope_key = digest(context.scope)
        audits = PrereviewAuditLog(app.runtime).list_recent(
            owner_key,
            (scope_key,),
            at=app.tasks.now(),
            days=7,
        )
        return rows, audits

    async def test_manual_mode_keeps_candidates_pending(self):
        rows, audits = await self._run_mode("manual", echo=False)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["state"], "pending")
        self.assertEqual(len(audits), 0)

    async def test_batch_assisted_keeps_pending_and_records_tier_a_audit(self):
        rows, audits = await self._run_mode("batch_assisted", echo=False)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["state"], "pending")
        self.assertTrue(any(a["actor"] == "batch_assisted" and a["tier"] == "A" for a in audits), audits)

    async def test_safe_auto_trial_adopts_tier_a_and_records_audit(self):
        rows_a, audits_a = await self._run_mode("safe_auto_trial", echo=False, confidence=0.92)
        self.assertEqual(len(rows_a), 1)
        self.assertEqual(rows_a[0]["state"], "adopted")
        self.assertEqual(rows_a[0]["decided_by"], "safe_auto_trial")
        self.assertTrue(
            any(a["actor"] == "safe_auto_trial" and a["next_state"] == "adopted" and a["tier"] == "A" for a in audits_a),
            audits_a,
        )

    async def test_safe_auto_trial_blocks_tier_b_roleplay_echo(self):
        rows_b, audits_b = await self._run_mode("safe_auto_trial", echo=True, confidence=0.92)
        self.assertFalse(any(r["state"] == "adopted" for r in rows_b), rows_b)
        self.assertFalse(any(a["next_state"] == "adopted" for a in audits_b), audits_b)
        self.assertTrue(
            any(a["next_state"] == "filtered" and a["tier"] == "B" for a in audits_b),
            audits_b,
        )

    async def test_safe_auto_trial_keeps_low_confidence_tier_c_pending(self):
        rows_c, audits_c = await self._run_mode("safe_auto_trial", echo=False, confidence=0.65)
        self.assertEqual(len(rows_c), 1)
        self.assertEqual(rows_c[0]["state"], "pending")
        self.assertIsNone(rows_c[0]["decided_by"])
        self.assertEqual(len(audits_c), 0)
