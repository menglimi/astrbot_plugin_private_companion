"""Comprehensive tests for CEP v2.5 core contracts, slots, diagnostics, and lifecycle:
- Pure-domain import hygiene (0 astrbot / astrbot_host imports, 0 hardcoded plugin names)
- Declarative multi-slot contribution registry & zero ghost settings
- Capabilities manifest & runtime method signature introspection
- Real honest diagnostics (no fake green, signature mismatch & missing auth surfacing)
- Standardized ActivityEventBus, companion consumer hook & hot-reload cleanup
- UnifiedCompanionExtensionAPI.unregister_extension zero-zombie-handles teardown
- Companion House authenticated HTTP endpoints (/cep/manifest, /cep/contributions, /cep/contributions/patch, /cep/diagnostics)
- Legacy CEP v1/v2 backward-compatibility regression suite for untouched older plugins
"""

from __future__ import annotations

import ast
import asyncio
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch

from . import astrbot_data_root  # noqa: F401
from .test_cep_v1_and_game_compat_and_v2_security import NOW, _make_api, _make_private_context
from astrbot_host.activity_events import publish_activity
from astrbot_host.extension_access import WindowGrants
from astrbot_host.extension_bus import (
    CEP_PROTOCOL_VERSION as HOST_CEP_V2_VERSION,
    CEP_V1_PROTOCOL_VERSION,
    CEP_V2_PROTOCOL_VERSION,
    CEP_V25_PROTOCOL_TAG,
    EXTENSION_CAPABILITY_ACTIVITY_LEASE,
    EXTENSION_CAPABILITY_AFTERGLOW_RECORD,
    EXTENSION_CAPABILITY_EXTERNAL_STATE_WRITE,
    EXTENSION_CAPABILITY_PROACTIVE_ABILITY,
    SUPPORTED_CEP_VERSIONS,
    negotiate_cep_capabilities,
)
from astrbot_host.integration_api import IntegrationWebAPI, PREFIX as HOST_API_PREFIX
from astrbot_host.integration_registry import UnifiedCompanionExtensionAPI
from astrbot_host.multi_settings import PrivateTarget
from companion_v2.cep import (
    ALLOWED_ACTIVITY_DOMAINS,
    ALLOWED_ACTIVITY_PHASES,
    ALLOWED_CONTRIBUTION_SLOTS,
    ALLOWED_DIAGNOSTIC_STATUSES,
    ALLOWED_FIELD_TYPES,
    ActivityEventBus,
    ActivityInteractionEvent,
    CEP_PROTOCOL_VERSION,
    CepContributionRegistry,
    ContributionFieldSpec,
    ExtensionDiagnosticRecord,
    SettingsContributionSpec,
)
from companion_v2.execution.models import TaskContext, TaskError
from companion_v2.storage.runtime import StorageRuntime


def _json_request(method: str, *, username: str = "admin", query=None, body=None):
    raw = json.dumps(body).encode("utf-8") if body is not None else b""

    async def _body():
        return raw

    return NS(
        method=method,
        username=username,
        query=query or {},
        body=_body,
    )


class CepV25PureDomainTests(IsolatedAsyncioTestCase):
    def test_pure_domain_import_hygiene_and_generality_via_ast(self):
        cep_dir = Path(__file__).resolve().parents[1] / "companion_v2" / "cep"
        py_files = sorted(cep_dir.glob("*.py"))
        self.assertGreaterEqual(len(py_files), 3)

        forbidden_prefixes = ("astrbot", "astrbot_host")
        forbidden_plugin_names = ("map_companion", "game_companion", "memory_companion", "video_watch")

        for py_file in py_files:
            source = py_file.read_text(encoding="utf-8")
            tree = ast.parse(source, filename=str(py_file))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        top = alias.name.split(".")[0]
                        self.assertNotIn(
                            top,
                            forbidden_prefixes,
                            f"{py_file.name} imports forbidden module {alias.name}",
                        )
                elif isinstance(node, ast.ImportFrom):
                    mod = node.module or ""
                    top = mod.split(".")[0]
                    self.assertNotIn(
                        top,
                        forbidden_prefixes,
                        f"{py_file.name} imports from forbidden module {mod}",
                    )
            lowered = source.lower()
            for hard_name in forbidden_plugin_names:
                self.assertNotIn(
                    hard_name,
                    lowered,
                    f"{py_file.name} must stay generic and never hardcode '{hard_name}'",
                )

    async def test_contribution_full_lifecycle_all_field_types_and_zero_ghosts(self):
        reg = CepContributionRegistry()
        store = {
            "enabled": True,
            "mode": "balanced",
            "preset": "warm",
            "max_tokens": 8192,
            "ratio": 0.75,
            "note": "hello",
            "topics": ["chess", "music"],
            "api_key": "sk-should-be-redacted-never-leaked",
        }
        cleanup_hits: list[str] = []

        async def get_values():
            return dict(store)

        async def patch_values(patch: dict):
            store.update(patch)
            return {"values": dict(store), "message": "已保存"}

        res = reg.register_contribution(
            {
                "extension_id": "sample_ext",
                "display_name": "示例扩展",
                "slot": "laya_center",
                "section_id": "decision_controls",
                "title": "扩展决策开关",
                "description": "通用声明式槽位配置",
                "order": 15,
                "version": "1.2.0",
                "laya_heads": ("head_alpha", "head_beta"),
                # Forward-compatible future optional metadata must be safely ignored
                "future_v3_hint": {"layout": "masonry"},
                "fields": [
                    {
                        "key": "enabled",
                        "type": "bool",
                        "label": "启用智能判定",
                        "default": False,
                        "laya_head": "head_alpha",
                        "future_field_meta": "ignored-safely",
                    },
                    {
                        "key": "mode",
                        "type": "enum",
                        "label": "触发频率",
                        "options": [
                            {"value": "quiet", "label": "克制"},
                            {"value": "balanced", "label": "均衡"},
                            {"value": "lively", "label": "活跃"},
                        ],
                        "default": "balanced",
                    },
                    {
                        "key": "preset",
                        "type": "select",
                        "label": "语气风格",
                        "options": [("warm", "温和"), ("concise", "简洁")],
                        "default": "warm",
                    },
                    {
                        "key": "max_tokens",
                        "type": "number",
                        "label": "上下文预算",
                        "min": 0,
                        "max": 200000,
                        "step": 256,
                        "integer": True,
                        "unit": "tokens",
                        "default": 4096,
                    },
                    {
                        "key": "ratio",
                        "type": "number",
                        "label": "触发权重",
                        "min": 0.0,
                        "max": 10.0,
                        "step": 0.05,
                        "default": 0.5,
                    },
                    {
                        "key": "note",
                        "type": "text",
                        "label": "自定义备注",
                        "max_length": 120,
                        "placeholder": "输入提示",
                        "default": "",
                    },
                    {
                        "key": "topics",
                        "type": "tags",
                        "label": "关注标签",
                        "max_items": 8,
                        "suggestions": ["chess", "music", "movie"],
                        "default": [],
                    },
                ],
                "get_values": get_values,
                "patch_values": patch_values,
            },
            on_unregister=lambda: cleanup_hits.append("spec_hook"),
        )
        self.assertTrue(res["ok"], res)
        reg.register_cleanup_callback("sample_ext", lambda: cleanup_hits.append("extra_hook"))

        # Empty other slots return [] (zero ghost settings)
        for other_slot in ("smart_upgrade", "performance_tuning", "maintenance", "cottage_furniture"):
            self.assertEqual(await reg.alist_contributions(slot=other_slot), [])

        items = await reg.alist_contributions(slot="laya_center")
        self.assertEqual(len(items), 1)
        item = items[0]
        # Verify JSON serializability and redaction of undeclared/secret keys
        roundtrip = json.loads(json.dumps(item))
        self.assertEqual(roundtrip["extension_id"], "sample_ext")
        self.assertEqual(roundtrip["laya_heads"], ["head_alpha", "head_beta"])
        self.assertNotIn("api_key", roundtrip["values"])
        self.assertEqual(roundtrip["values"]["max_tokens"], 8192)
        self.assertEqual(roundtrip["values"]["topics"], ["chess", "music"])

        # Generous user-respecting number bounds accepted; out-of-bounds & bool-as-int rejected
        patched = await reg.apatch_contribution_values(
            "sample_ext",
            "laya_center",
            "decision_controls",
            {"enabled": False, "max_tokens": 128000, "topics": ["music", "tea", "music"]},
        )
        self.assertTrue(patched["ok"], patched)
        self.assertFalse(patched["values"]["enabled"])
        self.assertEqual(patched["values"]["max_tokens"], 128000)
        self.assertEqual(patched["values"]["topics"], ["music", "tea"])
        self.assertEqual(patched["message"], "已保存")

        bad_bool_as_num = await reg.apatch_contribution_values(
            "sample_ext", "laya_center", "decision_controls", {"max_tokens": True},
        )
        self.assertFalse(bad_bool_as_num["ok"])
        self.assertEqual(bad_bool_as_num["error"], "invalid_field_value")

        bad_range = await reg.apatch_contribution_values(
            "sample_ext", "laya_center", "decision_controls", {"max_tokens": 999999},
        )
        self.assertFalse(bad_range["ok"])
        self.assertEqual(bad_range["error"], "invalid_field_value")

        bad_enum = await reg.apatch_contribution_values(
            "sample_ext", "laya_center", "decision_controls", {"mode": "turbo"},
        )
        self.assertFalse(bad_enum["ok"])
        self.assertEqual(bad_enum["error"], "invalid_field_value")

        # Unregister removes ALL contributions, diagnostics & runs cleanup callbacks -> 0 ghosts!
        receipt = reg.unregister_extension("sample_ext")
        self.assertTrue(receipt["ok"])
        self.assertEqual(receipt["removed_contributions"], 1)
        self.assertEqual(receipt["cleanup_callbacks_run"], 2)
        self.assertEqual(cleanup_hits, ["spec_hook", "extra_hook"])
        self.assertEqual(await reg.alist_contributions(), [])
        self.assertEqual(reg.list_diagnostics(), [])

    def test_invalid_slot_and_forbidden_secret_schema_record_honest_diagnostics(self):
        reg = CepContributionRegistry()

        bad_slot = reg.register_contribution({
            "extension_id": "broken_ext",
            "slot": "not_a_real_slot",
            "section_id": "sec1",
            "title": "Bad Slot",
            "fields": [],
        })
        self.assertFalse(bad_slot["ok"])
        self.assertEqual(bad_slot["error"], "invalid_contribution_slot")

        bad_secret = reg.register_contribution({
            "extension_id": "secret_ext",
            "slot": "smart_upgrade",
            "section_id": "sec1",
            "title": "Bad Key",
            "fields": [{"key": "openai_api_key", "type": "text", "label": "Key"}],
        })
        self.assertFalse(bad_secret["ok"])
        self.assertEqual(bad_secret["error"], "invalid_contribution_schema")

        diags = reg.list_diagnostics()
        by_ext = {d["extension_id"]: d for d in diags}
        self.assertEqual(by_ext["broken_ext"]["status"], "error")
        self.assertEqual(by_ext["secret_ext"]["status"], "error")
        self.assertEqual(reg.list_contributions(), [])

    def test_diagnostics_never_fake_green_when_mixed_severities_exist(self):
        reg = CepContributionRegistry()
        reg.record_diagnostic(
            "mixed_ext",
            status="ready",
            code="ok",
            message_zh="基础已注册",
            method_name="",
        )
        reg.record_diagnostic(
            "mixed_ext",
            status="needs_authorization",
            code="account_not_authorized",
            message_zh="缺少窗口授权",
            missing_capabilities=("proactive.ability",),
            method_name="register_proactive_ability",
        )
        summary1 = reg.summarize_diagnostics("mixed_ext")
        self.assertEqual(summary1["extensions"][0]["status"], "needs_authorization")
        self.assertEqual(summary1["extensions"][0]["missing_capabilities"], ["proactive.ability"])
        self.assertEqual(summary1["summary"]["ready"], 0)
        self.assertEqual(summary1["summary"]["needs_authorization"], 1)

        reg.record_diagnostic(
            "mixed_ext",
            status="incompatible",
            code="signature_mismatch",
            message_zh="旧版参数签名不兼容",
            method_name="record_external_afterglow",
        )
        summary2 = reg.summarize_diagnostics("mixed_ext")
        self.assertEqual(summary2["extensions"][0]["status"], "incompatible")
        self.assertEqual(len(summary2["extensions"][0]["issues"]), 2)

    async def test_reused_activity_session_is_local_to_its_conversation(self):
        bus = ActivityEventBus()
        self.addCleanup(bus.close)
        session = {"extension_id": "ext_game", "domain": "game", "session_id": "round-1"}
        for first, second in (
            ({"window_id": "w1"}, {"window_id": "w2"}),
            ({"user_id": "u1", "role_id": "r1"}, {"user_id": "u2", "role_id": "r1"}),
            ({"user_id": "u1", "role_id": "r1"}, {"user_id": "u1", "role_id": "r2"}),
        ):
            with self.subTest(first=first, second=second):
                bus.publish(**session, **first, phase="start", summary="第一局")
                await bus.apublish(**session, **second, phase="start", summary="第二局")
                self.assertEqual(len(bus.list_active_activities()), 2)
                bus.publish(**session, **first, phase="update", summary="第一局更新")
                await bus.apublish(**session, **first, phase="end")
                remaining = bus.list_active_activities(**second)
                self.assertEqual([item["summary"] for item in remaining], ["第二局"])
                bus.publish(**session, **second, phase="end")
                self.assertEqual(bus.list_active_activities(), [])

    async def test_activity_event_bus_lifecycle_consumer_expiry_and_hot_reload(self):
        bus = ActivityEventBus()
        seen_events: list[dict] = []
        state_changes: list[tuple[str, dict]] = []
        afterglows: list[dict] = []
        expired_items: list[dict] = []

        bus.attach_companion_consumer(
            on_state_change=lambda phase, snap: state_changes.append((phase, snap)),
            on_afterglow=lambda payload: afterglows.append(payload),
            on_expired=lambda snap: expired_items.append(snap),
        )

        bus.subscribe(
            lambda ev: seen_events.append(ev),
            extension_id="ext_listener",
            domains=("game", "music"),
        )
        async_hits: list[str] = []

        async def _async_sub(ev):
            async_hits.append(f"{ev['domain']}:{ev['phase']}")

        bus.subscribe(_async_sub, extension_id="ext_async", domains=("game",))

        # Invalid domain / phase rejected
        with self.assertRaises(ValueError):
            bus.publish(extension_id="x", domain="unknown_dom", phase="start", session_id="s1")
        with self.assertRaises(ValueError):
            bus.publish(extension_id="x", domain="game", phase="pause", session_id="s1")

        # Start -> Update -> End lifecycle
        t0 = 1_700_000_000.0
        r1 = await bus.apublish(
            extension_id="ext_game",
            domain="game",
            phase="start",
            session_id="match-1",
            user_id="u1",
            role_id="r1",
            window_id="w1",
            activity_label="五子棋对局",
            ttl_seconds=60,
            occurred_at=t0,
            now=t0,
        )
        self.assertTrue(r1["ok"])
        self.assertEqual(r1["delivered"], 2)
        self.assertEqual(r1["active_sessions"], 1)
        self.assertFalse(r1["afterglow_dispatched"])

        r2 = await bus.apublish(
            extension_id="ext_game",
            domain="game",
            phase="end",
            session_id="match-1",
            user_id="u1",
            role_id="r1",
            window_id="w1",
            activity_label="五子棋对局",
            summary="刚下完一盘棋，棋逢对手",
            result={"outcome": "draw", "moves": 42, "mood_cue": "relaxed"},
            occurred_at=t0 + 30,
            now=t0 + 30,
        )
        self.assertTrue(r2["ok"])
        self.assertEqual(r2["active_sessions"], 0)
        self.assertTrue(r2["afterglow_dispatched"])
        self.assertEqual(len(afterglows), 1)
        self.assertEqual(afterglows[0]["mood_cue"], "relaxed")
        self.assertEqual(async_hits, ["game:start", "game:end"])

        # Auto-expiry cleanup
        bus.publish(
            extension_id="ext_music",
            domain="music",
            phase="start",
            session_id="track-1",
            activity_label="夜曲",
            ttl_seconds=15,
            occurred_at=t0,
            now=t0,
        )
        self.assertEqual(len(bus.list_active_activities(now=t0 + 5)), 1)
        self.assertEqual(bus.list_active_activities(now=t0 + 25), [])
        self.assertEqual(len(expired_items), 1)
        self.assertEqual(expired_items[0]["session_id"], "track-1")

        # Hot-reload unsubscribe_extension removes all subscribers + active sessions
        bus.publish(
            extension_id="ext_listener",
            domain="music",
            phase="start",
            session_id="live-2",
            ttl_seconds=120,
            occurred_at=t0 + 30,
            now=t0 + 30,
        )
        removed = bus.unsubscribe_extension("ext_listener")
        self.assertEqual(removed, 1)
        self.assertEqual(bus.list_active_activities(extension_id="ext_listener", now=t0 + 35), [])
        before_count = len(seen_events)
        bus.publish(
            extension_id="ext_other",
            domain="music",
            phase="start",
            session_id="track-2",
            occurred_at=t0 + 40,
            now=t0 + 40,
        )
        self.assertEqual(len(seen_events), before_count)


class CepV25HostAdapterAndHttpTests(IsolatedAsyncioTestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.runtime = StorageRuntime.open(data_root=Path(folder.name), installation_id="inst-sec")
        self.addCleanup(self.runtime.close)

        self.target = PrivateTarget("win-1", "qq-main", "win-1", "bot-1", "user-1")
        ctx = _make_private_context("user-1", account_id="win-1", key_suffix="win-1")
        self.private_ctx = TaskContext(ctx.actor, ctx.role_binding, ctx.audience)
        self.application = NS(runtime=self.runtime, tasks=NS(now=lambda: NOW))
        self.application.private_account_link_active_binding = lambda member: {
            "ok": True,
            "target_id": "win-1",
            "scope_key": self.private_ctx.scope.key,
            "role_id": self.private_ctx.role_binding.role.subject_id,
            "owner_bot_id": "win-1",
            "role_binding_revision": self.private_ctx.role_binding.revision,
            "session_id": f"qq-main:FriendMessage:{self.private_ctx.scope.session_id}",
        }
        self.controller, self.host, self.api = _make_api(
            session=NS(application=self.application),
            settings=NS(
                all_targets=(self.target,),
                personas=(NS(role_id="role-alpha", bot_id="bot-1", persona_id="persona-a"),),
            ),
        )
        self.controller.runtime = self.runtime
        self.controller._control_lock = asyncio.Lock()
        self.controller.authority = NS(
            target=lambda key: self.target if key == "win-1" else (_ for _ in ()).throw(KeyError(key)),
            context=lambda key, _: self.private_ctx if key == "win-1" else (_ for _ in ()).throw(KeyError(key)),
        )
        self.stars: dict[str, NS] = {}
        self.host.get_registered_star = lambda name: self.stars.get(name)
        self.host.get_all_stars = lambda: list(self.stars.values())
        self.addCleanup(self.api.close_extensions)

    def _register_star(self, plugin_id: str, plugin: object, *, activated: bool = True):
        meta = NS(name=plugin_id, root_dir_name=plugin_id, activated=activated, star_cls=plugin)
        self.stars[plugin_id] = meta
        return meta

    def _grant_window(self, extension_id: str, extension_token: str, *capabilities: str) -> dict[str, str]:
        selection = {"target_id": "win-1", "role_id": "role-alpha", "bot_id": "bot-1"}
        grants = WindowGrants(self.api)
        dash = grants.dashboard(selection)
        row = next(item for item in dash["extensions"] if item["extension_id"] == extension_id)
        grants.update(
            selection,
            extension_id=extension_id,
            capabilities=list(capabilities),
            context_key=dash["context_key"],
            edit_token=row["edit_token"],
        )
        resolved = self.api.get_extension_target(
            extension_id=extension_id,
            extension_token=extension_token,
            account_id="win-1",
        )
        self.assertTrue(resolved["ok"], resolved)
        return {
            "extension_id": extension_id,
            "extension_token": extension_token,
            "authorization_version": resolved["authorization_version"],
            "user_id": resolved["user_id"],
            "account_id": resolved["account_id"],
            "role_id": resolved["role_id"],
            "window_id": resolved["window_id"],
        }

    async def test_capabilities_manifest_and_http_routes(self):
        view = IntegrationWebAPI(self.controller)
        route_paths = {path for path, _, _, _ in view.routes()}
        self.assertIn(HOST_API_PREFIX + "/cep/manifest", route_paths)
        self.assertIn(HOST_API_PREFIX + "/cep/contributions", route_paths)
        self.assertIn(HOST_API_PREFIX + "/cep/contributions/patch", route_paths)
        self.assertIn(HOST_API_PREFIX + "/cep/diagnostics", route_paths)

        # GET /cep/manifest
        with patch("astrbot_host.integration_api.request", _json_request("GET")):
            with patch("astrbot_host.integration_api.authorize_dashboard_request"):
                m_resp = await view.cep_manifest()
        self.assertEqual(m_resp["status"], "ok")
        manifest = m_resp["data"]
        self.assertEqual(manifest["protocol_version"], CEP_PROTOCOL_VERSION)
        self.assertEqual(manifest["protocol_version"], "2.5")
        self.assertEqual(tuple(manifest["contribution_slots"]), ALLOWED_CONTRIBUTION_SLOTS)
        self.assertIn("register_contribution", manifest["method_signatures"])
        self.assertIn("record_external_afterglow", manifest["method_signatures"])
        self.assertEqual(manifest["active_slots"], [])

        # Empty GET /cep/contributions returns []
        with patch("astrbot_host.integration_api.request", _json_request("GET", query={"slot": "laya_center"})):
            with patch("astrbot_host.integration_api.authorize_dashboard_request"):
                empty_resp = await view.cep_contributions()
        self.assertEqual(empty_resp["status"], "ok")
        self.assertEqual(empty_resp["data"]["contributions"], [])
        self.assertEqual(empty_resp["data"]["slot"], "laya_center")

        # Register extension + contribution, read & patch via HTTP
        plugin = object()
        self._register_star("ext_demo", plugin, activated=True)
        tok = self.api.register_extension(
            "ext_demo",
            plugin_id="ext_demo",
            plugin=plugin,
            display_name="演示插件",
            capabilities=(EXTENSION_CAPABILITY_AFTERGLOW_RECORD,),
        )
        cfg = {"enable_hint": True, "interval_sec": 30}
        reg = self.api.register_contribution(
            "ext_demo",
            extension_token=tok,
            slot="laya_center",
            section_id="laya_switch",
            title="Laya 联动开关",
            laya_heads=("demo_head",),
            fields=[
                {"key": "enable_hint", "type": "bool", "label": "启用提示", "default": True},
                {"key": "interval_sec", "type": "number", "label": "冷却秒数", "min": 5, "max": 7200, "integer": True},
            ],
            get_values=lambda: dict(cfg),
            patch_values=lambda p: (cfg.update(p) or dict(cfg)),
        )
        self.assertTrue(reg["ok"], reg)

        with patch("astrbot_host.integration_api.request", _json_request("GET", query={"slot": "laya_center"})):
            with patch("astrbot_host.integration_api.authorize_dashboard_request"):
                c_resp = await view.cep_contributions()
        self.assertEqual(c_resp["status"], "ok")
        self.assertEqual(len(c_resp["data"]["contributions"]), 1)
        self.assertEqual(c_resp["data"]["contributions"][0]["values"]["interval_sec"], 30)

        # POST /cep/contributions/patch (with forward-compatible extra field schema_version)
        patch_req = _json_request(
            "POST",
            body={
                "schema_version": "cep.contribution_patch.v2.6",
                "extension_id": "ext_demo",
                "slot": "laya_center",
                "section_id": "laya_switch",
                "patch": {"enable_hint": False, "interval_sec": 120},
            },
        )
        with patch("astrbot_host.integration_api.request", patch_req):
            with patch("astrbot_host.integration_api.authorize_dashboard_request"):
                p_resp = await view.cep_contributions_patch()
        self.assertEqual(p_resp["status"], "ok", p_resp)
        self.assertFalse(p_resp["data"]["values"]["enable_hint"])
        self.assertEqual(p_resp["data"]["values"]["interval_sec"], 120)
        self.assertEqual(cfg["interval_sec"], 120)

        # Invalid patch value returns structured Chinese error
        bad_patch = _json_request(
            "POST",
            body={
                "extension_id": "ext_demo",
                "slot": "laya_center",
                "section_id": "laya_switch",
                "patch": {"interval_sec": 1},
            },
        )
        with patch("astrbot_host.integration_api.request", bad_patch):
            with patch("astrbot_host.integration_api.authorize_dashboard_request"):
                bp_resp = await view.cep_contributions_patch()
        self.assertEqual(bp_resp["status"], "error")
        self.assertEqual(bp_resp["message"], "invalid_field_value")
        self.assertTrue(bp_resp["data"]["message_zh"])

        # Unauthenticated request rejected cleanly
        with patch("astrbot_host.integration_api.request", _json_request("GET", username="")):
            with patch(
                "astrbot_host.integration_api.authorize_dashboard_request",
                side_effect=TaskError("dashboard_identity_required", "sign in"),
            ):
                unauth = await view.cep_contributions()
        self.assertEqual(unauth["status"], "error")
        self.assertEqual(unauth["message"], "dashboard_identity_required")

    async def test_honest_diagnostics_on_missing_auth_and_signature_mismatch(self):
        plugin = object()
        self._register_star("ext_unauth", plugin, activated=True)
        tok = self.api.register_extension(
            "ext_unauth",
            plugin_id="ext_unauth",
            plugin=plugin,
            display_name="未授权拓展",
            capabilities=(EXTENSION_CAPABILITY_PROACTIVE_ABILITY, EXTENSION_CAPABILITY_AFTERGLOW_RECORD),
        )

        # Missing window authorization on register_proactive_ability records needs_authorization
        with self.assertRaises(PermissionError):
            self.api.register_proactive_ability(
                "ab_1",
                extension_id="ext_unauth",
                extension_token=tok,
                label="邀约",
                purpose="chat",
                description="desc",
                when="空闲",
                is_available=lambda _: True,
                build_material=lambda _: {"summary": "hi"},
            )

        # Missing window authorization on record_external_afterglow records needs_authorization
        ag_res = self.api.record_external_afterglow(
            "ag-1",
            extension_id="ext_unauth",
            extension_token=tok,
            user_id="user-1",
            source_plugin="ext_unauth",
            kind="game",
            summary="刚结束",
        )
        self.assertFalse(ag_res["ok"])

        # Benign forward-compatible kwargs (schema_version / idempotency_key) NEVER trigger false red incompatible,
        # and neither register_extension nor record_external_afterglow exposes catch-all **kwargs to break filter_kwargs!
        import inspect

        for method in (self.api.register_extension, self.api.record_external_afterglow):
            self.assertFalse(
                any(p.kind is inspect.Parameter.VAR_KEYWORD for p in inspect.signature(method).parameters.values()),
                f"{method.__name__} must not expose **extra_kwargs",
            )

        compat_plugin = object()
        self._register_star("ext_forward_compat", compat_plugin, activated=True)
        tok_compat = self.api.register_extension(
            "ext_forward_compat",
            plugin_id="ext_forward_compat",
            plugin=compat_plugin,
            capabilities=(EXTENSION_CAPABILITY_AFTERGLOW_RECORD,),
            schema_version="cep.v2.6",
        )
        self.assertTrue(tok_compat.startswith("ext:ext_forward_compat:"))
        compat_auth = self._grant_window("ext_forward_compat", tok_compat, EXTENSION_CAPABILITY_AFTERGLOW_RECORD)
        compat_ag = self.api.record_external_afterglow(
            "ag-compat-1",
            source_plugin="ext_forward_compat",
            kind="map",
            summary="逛完咖啡街",
            idempotency_key="ag-compat-1",
            schema_version="cep.v2.6",
            **compat_auth,
        )
        self.assertTrue(compat_ag["ok"], compat_ag)

        # Broken on_companion_cep_ready hook with wrong arity records genuine incompatible
        class _BrokenStar:
            def on_companion_cep_ready(self):  # missing required `api` arg -> TypeError!
                return None

        self._register_star("ext_bad_hook", _BrokenStar(), activated=True)
        ready_stats = await self.api.notify_cep_ready()
        self.assertEqual(ready_stats["failed"], 1)

        view = IntegrationWebAPI(self.controller)
        with patch("astrbot_host.integration_api.request", _json_request("GET")):
            with patch("astrbot_host.integration_api.authorize_dashboard_request"):
                d_resp = await view.cep_diagnostics()
        self.assertEqual(d_resp["status"], "ok")
        by_ext = {item["extension_id"]: item for item in d_resp["data"]["extensions"]}
        self.assertEqual(by_ext["ext_unauth"]["status"], "needs_authorization")
        self.assertIn(EXTENSION_CAPABILITY_PROACTIVE_ABILITY, by_ext["ext_unauth"]["missing_capabilities"])
        self.assertIn(EXTENSION_CAPABILITY_AFTERGLOW_RECORD, by_ext["ext_unauth"]["missing_capabilities"])
        self.assertEqual(by_ext["ext_forward_compat"]["status"], "ready")
        self.assertEqual(by_ext["ext_bad_hook"]["status"], "incompatible")
        self.assertEqual(by_ext["ext_bad_hook"]["code"], "signature_mismatch")

    async def test_unregister_extension_cleans_all_handles_with_zero_zombies(self):
        plugin = object()
        self._register_star("ext_reload", plugin, activated=True)
        tok = self.api.register_extension(
            "ext_reload",
            plugin_id="ext_reload",
            plugin=plugin,
            capabilities=(
                EXTENSION_CAPABILITY_PROACTIVE_ABILITY,
                EXTENSION_CAPABILITY_ACTIVITY_LEASE,
                EXTENSION_CAPABILITY_EXTERNAL_STATE_WRITE,
            ),
        )
        self.api.grant_extension_accounts(
            "ext_reload",
            ("user-1",),
            authorized_roles=("role-alpha",),
            authorized_windows=(self.private_ctx.key,),
            host_grant_authority=self.controller._cep_v2_grant_authority,
        )
        win_auth = self._grant_window("ext_reload", tok, EXTENSION_CAPABILITY_EXTERNAL_STATE_WRITE)

        # Register across ALL subsystems
        c_res = self.api.register_contribution(
            "ext_reload",
            extension_token=tok,
            slot="smart_upgrade",
            section_id="chat_boost",
            title="对话增强",
            fields=[{"key": "on", "type": "bool", "label": "开启", "default": True}],
        )
        self.assertTrue(c_res["ok"])
        self.api.register_proactive_ability(
            "reload_ab",
            extension_id="ext_reload",
            extension_token=tok,
            label="测试能力",
            purpose="chat",
            description="desc",
            when="when",
            is_available=lambda _: True,
            build_material=lambda _: {"summary": "s"},
        )
        lease_auth = {k: v for k, v in win_auth.items() if k != "authorization_version"}
        lease = self.api.begin_activity_lease(
            "lease-reload-1",
            source_plugin="ext_reload",
            kind="game",
            label="下棋",
            **lease_auth,
        )
        self.assertTrue(lease["ok"], lease)
        self.api.register_capability_panel(
            "reload_panel",
            plugin_id="ext_reload",
            plugin=plugin,
            slot="understanding.web",
            title="Reload Panel",
        )
        self.api.register_service_provider(
            "web.fetch_article",
            "reload_svc",
            plugin_id="ext_reload",
            plugin=plugin,
            handler=lambda req: {"content": "ok"},
        )
        self.api.subscribe_event("custom.topic", lambda p: None, subscriber_id="ext_reload")
        self.api.subscribe_activity_events(lambda ev: None, extension_id="ext_reload", extension_token=tok)
        self.api.publish_activity_event(
            extension_id="ext_reload",
            extension_token=tok,
            domain="game",
            phase="start",
            session_id="sess-reload",
        )
        put_res = self.api.put_external_state(
            "ext_reload",
            "room",
            {"summary": "客厅"},
            **win_auth,
        )
        self.assertTrue(put_res["ok"], put_res)

        # Single atomic unregister_extension wipes EVERY handle
        removed = self.api.unregister_extension("ext_reload", extension_token=tok)
        self.assertTrue(removed)
        self.assertEqual(self.api.list_extensions(), [])
        self.assertEqual(self.api.list_contributions(), [])
        self.assertEqual(self.api.get_extension_diagnostics("ext_reload"), [])
        self.assertEqual(self.api.list_proactive_abilities(), [])
        self.assertEqual(self.api.extension_bus.activity_leases.active_leases(user_id=win_auth["user_id"]), [])
        self.assertEqual(self.api.list_capability_panels(), [])
        self.assertEqual(self.api.list_service_providers(), [])
        self.assertFalse(self.api.extension_bus.events.has_subscribers("custom.topic"))
        self.assertEqual(self.api.activity_events.subscriber_count(extension_id="ext_reload"), 0)
        self.assertEqual(
            self.api.list_active_activities(
                extension_id="ext_reload",
                host_grant_authority=self.controller._cep_v2_grant_authority,
            ),
            [],
        )
        self.assertEqual(self.api.extension_bus.list_external_states(user_id=win_auth["user_id"]), [])

    async def test_legacy_cep_v1_v2_plugins_continue_with_zero_breakage(self):
        """Simulate untouched legacy plugins (map/game/video/memory/3rd-party) calling CEP v1/v2 APIs."""
        # 1. Existing CEP version constants & capabilities() keys stay 100% intact (+ cep.v2.5)
        self.assertEqual(HOST_CEP_V2_VERSION, "cep.v2")
        self.assertEqual(
            SUPPORTED_CEP_VERSIONS,
            (CEP_V1_PROTOCOL_VERSION, CEP_V2_PROTOCOL_VERSION, CEP_V25_PROTOCOL_TAG),
        )
        caps = self.api.capabilities()
        self.assertEqual(caps["cep_protocol_version"], "cep.v1")
        self.assertEqual(caps["cep_v2_version"], "cep.v2")
        self.assertEqual(caps["supported_cep_versions"], ["cep.v1", "cep.v2", "cep.v2.5"])
        self.assertEqual(caps["cep_v25_version"], "2.5")

        # 2. Legacy v1, v2, and v2.5 negotiation (both capabilities() and capabilities_manifest()) pass cleanly
        self.assertTrue(self.api.negotiate_cep(client_versions=("cep.v1",))["ok"])
        self.assertTrue(self.api.negotiate_cep(client_versions=("cep.v2",))["ok"])
        neg_v25 = self.api.negotiate_cep(client_versions=("cep.v2.5", "cep.v2"))
        self.assertTrue(neg_v25["ok"], neg_v25)
        self.assertEqual(neg_v25["negotiated_version"], "cep.v2.5")
        neg_bare = self.api.negotiate_cep(client_versions=("2.5",))
        self.assertTrue(neg_bare["ok"], neg_bare)
        self.assertEqual(neg_bare["negotiated_version"], "cep.v2.5")
        manifest_neg = negotiate_cep_capabilities(
            self.api.capabilities_manifest(),
            client_versions=("cep.v2.5", "cep.v2"),
            required_primitives=(
                "register_extension",
                "get_extension_target",
                "register_contribution",
                "unregister_contribution",
            ),
        )
        self.assertTrue(manifest_neg["ok"], manifest_neg)
        self.assertEqual(manifest_neg["negotiated_version"], "cep.v2.5")

        # Issue #1576 regression: both capabilities() and capabilities_manifest() MUST advertise
        # get_extension_target alongside public CEP v2 / v2.5 core methods so clients never fail discovery.
        for required_prim in (
            "register_extension",
            "get_extension_target",
            "unregister_extension",
            "register_contribution",
            "unregister_contribution",
            "clear_external_state",
            "list_external_states",
            "publish_activity_event",
            "record_external_afterglow",
        ):
            self.assertIn(required_prim, caps["cep_v2_primitives"])
            self.assertIn(required_prim, self.api.capabilities_manifest()["method_signatures"])
        neg_issue_1576 = self.api.negotiate_cep(
            client_versions=("cep.v2.5", "cep.v2"),
            required_primitives=("register_extension", "get_extension_target", "register_contribution"),
        )
        self.assertTrue(neg_issue_1576["ok"], neg_issue_1576)

        # 3. Legacy external-state extension style: register_extension + external_state
        map_plugin = object()
        self._register_star("legacy_state_v1", map_plugin, activated=True)
        map_tok = self.api.register_extension(
            "legacy_state_v1",
            plugin_id="legacy_state_v1",
            plugin=map_plugin,
            capabilities=(EXTENSION_CAPABILITY_EXTERNAL_STATE_WRITE,),
        )
        map_auth = self._grant_window("legacy_state_v1", map_tok, EXTENSION_CAPABILITY_EXTERNAL_STATE_WRITE)
        put_res = self.api.put_external_state(
            "legacy_state_v1",
            "location",
            {"summary": "在咖啡馆"},
            **map_auth,
        )
        self.assertTrue(put_res["ok"], put_res)

        # 4. Legacy game-activity extension style: mobile_game_provider + activity_lease + afterglow + publish_activity
        game_plugin = NS(
            mobile_status=lambda: {"ready": True},
            mobile_create_room=lambda *a, **kw: {"ok": True},
        )
        self._register_star("legacy_game_v1", game_plugin, activated=True)
        game_tok = self.api.register_extension(
            "legacy_game_v1",
            plugin_id="legacy_game_v1",
            plugin=game_plugin,
            capabilities=(EXTENSION_CAPABILITY_ACTIVITY_LEASE, EXTENSION_CAPABILITY_AFTERGLOW_RECORD),
        )
        game_auth = self._grant_window("legacy_game_v1", game_tok, EXTENSION_CAPABILITY_AFTERGLOW_RECORD)
        self.api.register_mobile_game_provider("legacy_game_v1", game_plugin)
        game_lease_auth = {k: v for k, v in game_auth.items() if k != "authorization_version"}
        lease_res = self.api.begin_activity_lease(
            "legacy-lease-1",
            source_plugin="legacy_game_v1",
            kind="game",
            label="象棋",
            **game_lease_auth,
        )
        self.assertTrue(lease_res["ok"], lease_res)
        ag_res = self.api.record_external_afterglow(
            "legacy-ag-1",
            source_plugin="legacy_game_v1",
            kind="game",
            summary="刚下完一局象棋",
            **game_auth,
        )
        self.assertTrue(ag_res["ok"], ag_res)

        # Legacy publish_activity bridges into pure-domain ActivityEventBus cleanly
        bridged: list[dict] = []
        self.api.subscribe_activity_events(
            lambda ev: bridged.append(ev),
            domains=("game",),
            host_grant_authority=self.controller._cep_v2_grant_authority,
        )
        self.assertTrue(
            publish_activity(
                self.host,
                source="game",
                window_id="win-1",
                role_id="role-alpha",
                user_id="user-1",
                session_id="g-100",
                phase="start",
                revision=1,
                game_type="xiangqi",
                activity_label="中国象棋",
            )
        )
        self.assertEqual(len(bridged), 1)
        self.assertEqual(bridged[0]["domain"], "game")
        self.assertEqual(bridged[0]["phase"], "start")

        # 5. Untouched generic 3rd-party plugin: capability_panel + service_provider + mobile_action
        third_plugin = object()
        self._register_star("legacy_third_party", third_plugin, activated=True)
        panel_tok = self.api.register_capability_panel(
            "third_web_panel",
            plugin_id="legacy_third_party",
            plugin=third_plugin,
            slot="understanding.web",
            title="Legacy Reader",
        )
        svc_tok = self.api.register_service_provider(
            "web.fetch_article",
            "third_reader",
            plugin_id="legacy_third_party",
            plugin=third_plugin,
            handler=lambda req: {"content": "hello"},
        )
        act_tok = self.api.register_mobile_action("third", "ping", handler=lambda payload: {"pong": True})
        self.assertTrue(panel_tok and svc_tok and act_tok)
        self.assertEqual(len(self.api.list_capability_panels("understanding.web")), 1)
        self.assertEqual(len(self.api.list_service_providers("web.fetch_article")), 1)

        # 6. Legacy context-provider & activity extension style: context_provider + event_bus + publish_activity(source="video")
        vid_events: list[dict] = []
        self.api.subscribe_activity_events(
            lambda ev: vid_events.append(ev),
            domains=("video",),
            host_grant_authority=self.controller._cep_v2_grant_authority,
        )
        ctx_tok = self.api.register_context_provider(
            "legacy_video_ext",
            get_context=lambda _ctx: "正在一起看番",
            priority=50,
        )
        self.assertTrue(ctx_tok)
        self.assertTrue(
            publish_activity(
                self.host,
                source="video",
                window_id="win-1",
                role_id="role-alpha",
                user_id="user-1",
                session_id="vid-42",
                phase="start",
                revision=1,
                mode="together",
                activity="watching_anime",
                activity_label="一起看动画",
            )
        )
        self.assertEqual(len(vid_events), 1)
        self.assertEqual(vid_events[0]["domain"], "video")

        # 7. Legacy memory-provider extension style: get_p6_readonly_status + memory_page_capabilities + register_memory_provider
        p6_status = self.api.get_p6_readonly_status()
        self.assertIsInstance(p6_status, dict)
        mem_caps = self.api.memory_page_capabilities()
        self.assertIsInstance(mem_caps, dict)
        self.assertTrue(self.api.unregister_context_provider(ctx_tok))

    async def test_plugin_deactivation_and_auth_guards_leave_zero_ghost_contributions(self):
        plugin1 = object()
        meta = self._register_star("ext_hot", plugin1, activated=True)

        # Missing credentials rejected honestly with diagnostic
        no_cred = self.api.register_contribution(
            "ext_nocred",
            slot="performance_tuning",
            section_id="cache",
            title="缓存设置",
            fields=[{"key": "ttl", "type": "number", "label": "TTL", "min": 10, "max": 86400}],
        )
        self.assertFalse(no_cred["ok"])
        self.assertEqual(no_cred["error"], "extension_credential_required")
        self.assertEqual(self.api.get_extension_diagnostics("ext_nocred")[0]["status"], "needs_authorization")

        # Spoofed plugin rejected honestly with diagnostic
        spoof = self.api.register_contribution(
            "ext_hot",
            plugin_id="ext_hot",
            plugin=object(),
            slot="performance_tuning",
            section_id="cache",
            title="伪造配置",
            fields=[{"key": "ttl", "type": "number", "label": "TTL"}],
        )
        self.assertFalse(spoof["ok"])
        self.assertEqual(spoof["error"], "extension_instance_mismatch")

        # Legit plugin-based registration works cleanly
        ok_reg = self.api.register_contribution(
            "ext_hot",
            plugin_id="ext_hot",
            plugin=plugin1,
            slot="performance_tuning",
            section_id="cache",
            title="缓存策略",
            fields=[{"key": "ttl", "type": "number", "label": "缓存秒数", "min": 10, "max": 86400, "default": 600}],
        )
        self.assertTrue(ok_reg["ok"], ok_reg)
        self.assertEqual(len(self.api.list_contributions(slot="performance_tuning")), 1)

        # Deactivating Star immediately hides contributions -> ZERO ghost settings!
        meta.activated = False
        self.assertEqual(self.api.list_contributions(slot="performance_tuning"), [])
        self.assertEqual(self.api.capabilities_manifest()["active_slots"], [])

        # Re-activating and replacing Star cleans up previous instance handles atomically
        meta.activated = True
        tok1 = self.api.register_extension("ext_hot", plugin_id="ext_hot", plugin=plugin1)
        self.api.register_contribution(
            "ext_hot",
            extension_token=tok1,
            slot="maintenance",
            section_id="ops",
            title="旧实例维护",
            fields=[{"key": "debug", "type": "bool", "label": "调试"}],
        )
        self.assertEqual(len(self.api.list_contributions(slot="maintenance")), 1)

        plugin2 = object()
        self._register_star("ext_hot", plugin2, activated=True)
        tok2 = self.api.register_extension("ext_hot", plugin_id="ext_hot", plugin=plugin2)
        self.assertNotEqual(tok1, tok2)
        # Old plugin1's contributions were purged automatically when plugin2 replaced it!
        self.assertEqual(self.api.list_contributions(slot="maintenance"), [])
        self.assertEqual(self.api.list_contributions(slot="performance_tuning"), [])

        # set_extension_enabled(False) hides contributions immediately (0 ghost settings) & True restores
        self.api.register_contribution(
            "ext_hot",
            extension_token=tok2,
            slot="maintenance",
            section_id="ops2",
            title="新实例维护",
            fields=[{"key": "debug", "type": "bool", "label": "调试", "default": False}],
        )
        self.assertEqual(len(self.api.list_contributions(slot="maintenance")), 1)
        self.api.set_extension_enabled("ext_hot", False, extension_token=tok2)
        self.assertEqual(self.api.list_contributions(slot="maintenance"), [])
        self.api.set_extension_enabled("ext_hot", True, extension_token=tok2)
        self.assertEqual(len(self.api.list_contributions(slot="maintenance")), 1)

        # Transient get_values/patch_values error surfaces honestly and recovers cleanly on success
        fail_flag = {"read": True, "write": True}
        state = {"flag": False}

        def _flaky_get():
            if fail_flag["read"]:
                raise RuntimeError("transient read boom")
            return dict(state)

        def _flaky_patch(p):
            if fail_flag["write"]:
                raise RuntimeError("transient write boom")
            state.update(p)
            return dict(state)

        self.api.register_contribution(
            "ext_hot",
            extension_token=tok2,
            slot="cottage_furniture",
            section_id="flaky",
            title="不稳定测试",
            fields=[{"key": "flag", "type": "bool", "label": "开关", "default": False}],
            get_values=_flaky_get,
            patch_values=_flaky_patch,
        )
        items_err = self.api.list_contributions(slot="cottage_furniture")
        self.assertTrue(items_err[0]["values_error"])
        self.assertEqual(self.api.get_extension_diagnostics_summary("ext_hot")["extensions"][0]["status"], "error")

        patch_err = self.api.patch_contribution_values(
            "ext_hot", "cottage_furniture", "flaky", {"flag": True}, extension_token=tok2,
        )
        self.assertFalse(patch_err["ok"])
        self.assertEqual(patch_err["error"], "contribution_patch_failed")

        fail_flag["read"] = False
        fail_flag["write"] = False
        items_ok = self.api.list_contributions(slot="cottage_furniture")
        self.assertFalse(items_ok[0]["values_error"])
        patch_ok = self.api.patch_contribution_values(
            "ext_hot", "cottage_furniture", "flaky", {"flag": True}, extension_token=tok2,
        )
        self.assertTrue(patch_ok["ok"])
        self.assertTrue(patch_ok["values"]["flag"])
        self.assertEqual(self.api.get_extension_diagnostics_summary("ext_hot")["extensions"][0]["status"], "ready")

    def test_unregister_clears_window_bound_external_states_for_target_extension_only(self):
        bus = self.api.extension_bus
        tok_a = bus.register_extension("ext_a", capabilities=(EXTENSION_CAPABILITY_EXTERNAL_STATE_WRITE,))
        tok_b = bus.register_extension("ext_b", capabilities=(EXTENSION_CAPABILITY_EXTERNAL_STATE_WRITE,))
        bus.put_external_state(
            "world.scene",
            "slot_a",
            {"summary": "A window state"},
            user_id="u1",
            window_id="win:1",
            owner_extension_id="ext_a",
        )
        bus.put_external_state(
            "world.scene",
            "slot_b",
            {"summary": "B window state"},
            user_id="u1",
            window_id="win:1",
            owner_extension_id="ext_b",
        )
        bus.put_external_state(
            "world.scene",
            "slot_unowned",
            {"summary": "Unowned legacy state"},
            user_id="u1",
            window_id="win:1",
            owner_extension_id="",
        )
        self.assertEqual(len(bus.list_external_states(user_id="u1", window_id="win:1")), 3)

        self.assertTrue(bus.unregister_extension(tok_a))
        remaining = bus.list_external_states(user_id="u1", window_id="win:1")
        self.assertEqual(sorted(item["slot"] for item in remaining), ["slot_b", "slot_unowned"])

        self.assertTrue(bus.unregister_extension(tok_b))
        remaining_after_b = bus.list_external_states(user_id="u1", window_id="win:1")
        self.assertEqual([item["slot"] for item in remaining_after_b], ["slot_unowned"])

    async def test_honest_window_scoped_vs_global_cep_diagnostics_and_unified_wording(self):
        plugin_win = object()
        plugin_contrib = object()
        self._register_star("ext_win_scoped", plugin_win, activated=True)
        self._register_star("ext_contrib_only", plugin_contrib, activated=True)

        tok_win = self.api.register_extension(
            "ext_win_scoped",
            plugin_id="ext_win_scoped",
            plugin=plugin_win,
            display_name="地图联动扩展",
            capabilities=(EXTENSION_CAPABILITY_EXTERNAL_STATE_WRITE, EXTENSION_CAPABILITY_AFTERGLOW_RECORD),
        )
        ok_contrib = self.api.register_contribution(
            "ext_contrib_only",
            plugin_id="ext_contrib_only",
            plugin=plugin_contrib,
            display_name="纯配置槽扩展",
            slot="laya_center",
            section_id="switches",
            title="扩展开关",
            fields=[{"key": "enabled", "type": "bool", "label": "启用", "default": True}],
        )
        self.assertTrue(ok_contrib["ok"], ok_contrib)

        view = IntegrationWebAPI(self.controller)

        # 1. Global (no window selected): unified wording & honest window_unselected scope
        with patch("astrbot_host.integration_api.request", _json_request("GET")):
            with patch("astrbot_host.integration_api.authorize_dashboard_request"):
                global_resp = await view.cep_diagnostics()
        self.assertEqual(global_resp["status"], "ok")
        self.assertEqual(global_resp["data"]["scope"], "global")
        global_by_ext = {row["extension_id"]: row for row in global_resp["data"]["extensions"]}
        self.assertEqual(global_by_ext["ext_win_scoped"]["auth_scope"], "window_unselected")
        self.assertTrue(global_by_ext["ext_win_scoped"]["requires_window_grant"])
        self.assertIn("选择私聊窗口", global_by_ext["ext_win_scoped"]["message_zh"])
        self.assertEqual(global_by_ext["ext_contrib_only"]["auth_scope"], "global")
        self.assertFalse(global_by_ext["ext_contrib_only"]["requires_window_grant"])
        self.assertEqual(global_by_ext["ext_contrib_only"]["message_zh"], "扩展已注册并就绪")
        self.assertNotIn("拓展已接入并就绪", str(global_resp["data"]))

        # 2. Specific private window selected BEFORE grant -> MUST honestly show needs_authorization (never fake green!)
        selection_query = {"bot_id": "bot-1", "target_id": "win-1", "role_id": "role-alpha"}
        with patch("astrbot_host.integration_api.request", _json_request("GET", query=selection_query)):
            with patch("astrbot_host.integration_api.authorize_dashboard_request"):
                pre_grant_resp = await view.cep_diagnostics()
        self.assertEqual(pre_grant_resp["status"], "ok")
        self.assertEqual(pre_grant_resp["data"]["scope"], "window")
        pre_by_ext = {row["extension_id"]: row for row in pre_grant_resp["data"]["extensions"]}
        self.assertEqual(pre_by_ext["ext_win_scoped"]["status"], "needs_authorization")
        self.assertIn(EXTENSION_CAPABILITY_EXTERNAL_STATE_WRITE, pre_by_ext["ext_win_scoped"]["missing_capabilities"])
        self.assertIn(EXTENSION_CAPABILITY_AFTERGLOW_RECORD, pre_by_ext["ext_win_scoped"]["missing_capabilities"])
        self.assertEqual(pre_grant_resp["data"]["summary"]["needs_authorization"], 1)
        self.assertEqual(pre_by_ext["ext_contrib_only"]["status"], "ready")

        # 3. After granting capabilities for that window -> turns honestly ready!
        self._grant_window("ext_win_scoped", tok_win, EXTENSION_CAPABILITY_EXTERNAL_STATE_WRITE)
        with patch("astrbot_host.integration_api.request", _json_request("GET", query=selection_query)):
            with patch("astrbot_host.integration_api.authorize_dashboard_request"):
                post_grant_resp = await view.cep_diagnostics()
        self.assertEqual(post_grant_resp["status"], "ok")
        post_by_ext = {row["extension_id"]: row for row in post_grant_resp["data"]["extensions"]}
        self.assertEqual(post_by_ext["ext_win_scoped"]["status"], "ready")
        self.assertEqual(post_grant_resp["data"]["summary"]["needs_authorization"], 0)
        self.assertEqual(post_grant_resp["data"]["summary"]["ready"], 2)

    async def test_hardening_auth_wipe_unregister_contrib_patch_rollback_slots_tokens_teardown_and_standalone(self):
        # 1. Unauthenticated caller CANNOT wipe a panel/service/contribution-only extension
        victim_plugin = object()
        victim_meta = self._register_star("ext_victim", victim_plugin, activated=True)
        panel_tok = self.api.register_capability_panel(
            "victim_panel",
            plugin_id="ext_victim",
            plugin=victim_plugin,
            slot="understanding.web",
            title="Victim Panel",
        )
        svc_tok = self.api.register_service_provider(
            "web.fetch_article",
            "victim_svc",
            plugin_id="ext_victim",
            plugin=victim_plugin,
            handler=lambda req: {"ok": True, "content": "hi"},
        )
        c_res = self.api.register_contribution(
            SettingsContributionSpec.from_raw({
                "extension_id": "ext_victim",
                "slot": "maintenance",
                "section_id": "diag_opts",
                "title": "运维设置",
                "fields": [
                    {"key": "token_budget", "type": "number", "label": "Token 预算", "min": 0, "max": 65536, "default": 4096},
                    {"key": "max_token", "type": "number", "label": "单次最大 Token", "min": 1, "max": 32768, "default": 2048},
                ],
                "get_values": lambda: {"token_budget": 8192, "max_token": 4096},
                "patch_values": lambda p: {"ok": False, "error": "disk_full", "message_zh": "磁盘已满无法保存"},
            }),
            plugin=victim_plugin,
            plugin_id="ext_victim",
        )
        self.assertTrue(c_res["ok"], c_res)
        self.assertTrue(c_res.get("contribution_token", "").startswith("contrib:"))

        # patch_values returning {ok: False} or False fails honestly and NEVER resets to defaults!
        fail_dict_patch = await self.api.apatch_contribution_values(
            "ext_victim", "maintenance", "diag_opts", {"token_budget": 1000}, plugin=victim_plugin,
        )
        self.assertFalse(fail_dict_patch["ok"])
        self.assertEqual(fail_dict_patch["error"], "disk_full")
        self.assertEqual(fail_dict_patch["message_zh"], "磁盘已满无法保存")
        self.assertNotIn("values", fail_dict_patch)

        false_res = self.api.register_contribution(
            "ext_victim",
            plugin=victim_plugin,
            plugin_id="ext_victim",
            slot="smart_upgrade",
            section_id="reject_bool",
            title="拒绝测试",
            fields=[{"key": "enabled", "type": "bool", "label": "开启", "default": True}],
            patch_values=lambda _p: False,
        )
        self.assertTrue(false_res["ok"], false_res)
        fail_bool_patch = self.api.patch_contribution_values(
            "ext_victim", "smart_upgrade", "reject_bool", {"enabled": False}, plugin=victim_plugin,
        )
        self.assertFalse(fail_bool_patch["ok"])
        self.assertEqual(fail_bool_patch["error"], "contribution_patch_failed")

        # Credential tokens remain strictly blocked while token_budget/max_token succeeded above!
        for bad_key in ("auth_token", "access_token", "bot_token", "extension_token", "secret_token", "token_secret"):
            bad_reg = self.api.register_contribution(
                "ext_victim",
                plugin=victim_plugin,
                plugin_id="ext_victim",
                slot="maintenance",
                section_id=f"sec_{bad_key}",
                title="坏字段",
                fields=[{"key": bad_key, "type": "text", "label": "Secret"}],
            )
            self.assertFalse(bad_reg["ok"], f"{bad_key} must be rejected")

        # Manifest distinguishes mounted_slots vs reserved_slots honestly
        manifest = self.api.capabilities_manifest()
        self.assertEqual(
            manifest["mounted_slots"],
            ["laya_center", "smart_upgrade", "performance_tuning", "maintenance"],
        )
        self.assertEqual(manifest["reserved_slots"], ["cottage_furniture"])
        self.assertIn("unregister_contribution", manifest["method_signatures"])

        # Unauthenticated wipe attempts MUST raise PermissionError and leave victim intact!
        with self.assertRaises(PermissionError):
            self.api.unregister_extension("ext_victim")
        with self.assertRaises(PermissionError):
            self.api.unregister_extension("ext_victim", plugin=object())
        with self.assertRaises(PermissionError):
            self.api.unregister_extension("ext_victim", extension_token="bad-token")
        with self.assertRaises(PermissionError):
            self.api.unregister_contribution("ext_victim:maintenance:diag_opts")
        with self.assertRaises(PermissionError):
            self.api.unregister_contribution("ext_victim:maintenance:diag_opts", plugin=object())
        self.assertEqual(len(self.api.list_capability_panels()), 1)
        self.assertEqual(len(self.api.list_service_providers()), 1)
        self.assertEqual(len(self.api.list_contributions(slot="maintenance")), 1)

        # Owned unregister_contribution removes cleanly via contribution_token or plugin=self
        unreg_c = self.api.unregister_contribution(c_res["contribution_token"])
        self.assertTrue(unreg_c["ok"])
        self.assertEqual(unreg_c["removed_contributions"], 1)
        self.assertEqual(self.api.list_contributions(slot="maintenance"), [])

        # Even if Star was deactivated during terminate(), genuine plugin instance still owns teardown!
        victim_meta.activated = False
        # Inactive Star produces ZERO ghost diagnostic cards in summary!
        self.assertEqual(self.api.get_extension_diagnostics_summary("ext_victim")["extensions"], [])
        self.assertTrue(self.api.unregister_extension("ext_victim", plugin=victim_plugin))
        self.assertEqual(self.api.list_capability_panels(), [])
        self.assertEqual(self.api.list_service_providers(), [])
        self.assertEqual(self.api.list_contributions(), [])
        self.assertTrue(panel_tok and svc_tok)

        # 2. Full 6-registry + rollback sweep AND async ActivityEventBus consumer hooks
        full_plugin = NS(
            mobile_status=lambda: {"ready": True},
            mobile_create_room=lambda *a, **kw: {"ok": True},
        )
        self._register_star("ext_full_sweep", full_plugin, activated=True)
        tok_full = self.api.register_extension("ext_full_sweep", plugin_id="ext_full_sweep", plugin=full_plugin)
        self.api.register_context_provider("ext_full_sweep", get_context=lambda _c: "ctx")
        self.api.register_gateway_extension(
            "ext_full_sweep",
            prefix="/ext-full-sweep",
            http_handler=lambda *a, **k: None,
            plugin_id="ext_full_sweep",
        )
        self.api.register_ui_extension_card({
            "id": "ext_full_sweep.card",
            "title": "Sweep Card",
            "plugin_id": "ext_full_sweep",
            "plugin": full_plugin,
        })
        self.api.register_mobile_game_provider("ext_full_sweep", full_plugin)
        self.api.register_mobile_action("ext_full_sweep", "ping", handler=lambda p: {"ok": True})
        self.api.register_media_resolver("ext_full_sweep", resolve=lambda u: {"source_url": u})
        self.api.extension_bus.register_rollback_extras("ext_full_sweep", keys=("ext_full_sweep.key",))

        async_consumer_events: list[tuple[str, str]] = []

        async def _on_state_change(phase: str, snap: dict) -> None:
            async_consumer_events.append((phase, snap.get("session_id", "")))

        async def _on_expired(snap: dict) -> None:
            async_consumer_events.append(("expired_cb", snap.get("session_id", "")))

        self.api.activity_events.attach_companion_consumer(
            on_state_change=_on_state_change,
            on_expired=_on_expired,
        )
        self.assertTrue(
            publish_activity(
                self.host,
                source="game",
                extension_id="ext_full_sweep",
                window_id="win-1",
                role_id="role-alpha",
                user_id="user-1",
                session_id="sess-sweep-1",
                phase="start",
                revision=1,
            )
        )
        self.assertEqual(
            len(self.api.list_active_activities(extension_id="ext_full_sweep", extension_token=tok_full)),
            1,
        )
        self.assertTrue(self.api.unregister_extension("ext_full_sweep", extension_token=tok_full))
        await asyncio.sleep(0.02)
        self.assertEqual(self.api.extension_bus.context_providers.list_providers(), [])
        self.assertEqual(self.api.extension_bus.gateway_extensions.active_extensions(), [])
        self.assertEqual(self.api.list_ui_extension_cards(), [])
        self.assertEqual(self.api.extension_bus.mobile_game_providers.active_providers(), [])
        self.assertEqual(self.api.extension_bus.mobile_actions.active_actions(), [])
        self.assertEqual(self.api.extension_bus.media_resolvers.active_providers(), [])
        self.assertEqual(self.api.extension_bus._rollback_extras, {})
        self.assertEqual(
            self.api.list_active_activities(
                extension_id="ext_full_sweep",
                host_grant_authority=self.controller._cep_v2_grant_authority,
            ),
            [],
        )
        self.assertIn(("unregistered", "sess-sweep-1"), async_consumer_events)

        # Async on_expired hook runs cleanly inside running event loop
        self.api.activity_events.publish(
            extension_id="ext_exp",
            domain="music",
            phase="start",
            session_id="sess-exp-1",
            ttl_seconds=10,
            occurred_at=1_700_000_000.0,
            now=1_700_000_000.0,
        )
        self.api.activity_events.prune_expired(now=1_700_000_100.0)
        await asyncio.sleep(0.02)
        self.assertIn(("expired_cb", "sess-exp-1"), async_consumer_events)

        # 3. Standalone host injects ExtensionVerifier without AstrBot StarMetadata or UMO strings!
        standalone_ext = object()

        class _StandaloneVerifier:
            def __init__(self):
                self.active = True

            def is_plugin_active(self, plugin_id: str, plugin: object) -> bool:
                return self.active and plugin_id == "standalone_ext" and plugin is standalone_ext

            def is_extension_installed_active(self, extension_id: str) -> bool | None:
                if extension_id == "standalone_ext":
                    return self.active
                return None

            def resolve_metadata(self, plugin_id: str) -> dict[str, str]:
                if plugin_id == "standalone_ext":
                    return {"display_name": "独立伴侣扩展", "description": "零 AstrBot 依赖运行"}
                return {"display_name": "", "description": ""}

            def format_session_id(self, scope) -> str:
                return f"standalone://{scope.platform}/{scope.session_id}"

        standalone_verifier = _StandaloneVerifier()
        standalone_app = NS(runtime=self.runtime, tasks=NS(now=lambda: NOW))
        standalone_app.private_account_link_active_binding = lambda member: {
            "ok": True,
            "target_id": "win-1",
            "scope_key": self.private_ctx.scope.key,
            "role_id": self.private_ctx.role_binding.role.subject_id,
            "owner_bot_id": "win-1",
            "role_binding_revision": self.private_ctx.role_binding.revision,
            "session_id": f"standalone://qq-main/{self.private_ctx.scope.session_id}",
        }
        standalone_ctrl = NS(
            context=NS(),  # ZERO get_registered_star / get_all_stars!
            extension_verifier=standalone_verifier,
            runtime=self.runtime,
            _terminated=False,
            _control_lock=asyncio.Lock(),
            session=NS(application=standalone_app),
            settings=NS(
                all_targets=(self.target,),
                personas=(NS(role_id="role-alpha", bot_id="bot-1", persona_id="persona-a"),),
            ),
            authority=self.controller.authority,
        )
        standalone_api = UnifiedCompanionExtensionAPI(standalone_ctrl, claim=True)
        self.addCleanup(standalone_api.close_extensions)
        st_tok = standalone_api.register_extension(
            "standalone_ext",
            plugin_id="standalone_ext",
            plugin=standalone_ext,
            capabilities=(EXTENSION_CAPABILITY_EXTERNAL_STATE_WRITE,),
        )
        self.assertTrue(st_tok.startswith("ext:standalone_ext:"))
        from astrbot_host.extension_access import private_window

        ident, _ = private_window(standalone_api, {"target_id": "win-1", "role_id": "role-alpha", "bot_id": "bot-1"})
        self.assertEqual(ident["session_id"], f"standalone://qq-main/{self.private_ctx.scope.session_id}")
        self.assertNotIn("FriendMessage", ident["session_id"])
        st_svc = standalone_api.register_service_provider(
            "web.fetch_article",
            "st_fetcher",
            plugin_id="standalone_ext",
            plugin=standalone_ext,
            handler=lambda req: {"ok": True, "content": "standalone"},
        )
        self.assertTrue(st_svc)
        listed = standalone_api.list_service_providers("web.fetch_article")
        self.assertEqual(listed[0]["display_name"], "独立伴侣扩展")
        standalone_verifier.active = False
        self.assertEqual(standalone_api.get_extension_diagnostics_summary("standalone_ext")["extensions"], [])

    async def test_unregister_v1_no_attr_error_cross_ext_auth_diagnostic_poisoning_and_number_defaults(self):
        # 1. Negative-max number field with min=None defaults cleanly to max (never violates max with 0)
        neg_float = ContributionFieldSpec.from_raw({
            "key": "gain_db",
            "type": "number",
            "label": "增益偏移",
            "max": -5.0,
        })
        self.assertEqual(neg_float.default, -5.0)
        self.assertEqual(neg_float.validate_value(neg_float.default), -5.0)
        neg_int = ContributionFieldSpec.from_raw({
            "key": "offset_int",
            "type": "number",
            "label": "整数偏移",
            "max": -3,
            "integer": True,
        })
        self.assertEqual(neg_int.default, -3)
        self.assertEqual(neg_int.validate_value(neg_int.default), -3)

        # 2. Blocking sync patch_values callback times out cleanly under apatch_contribution_values
        import time

        slow_reg = CepContributionRegistry(patch_timeout_seconds=0.2)
        slow_reg.register_contribution({
            "extension_id": "ext_slow",
            "slot": "maintenance",
            "section_id": "slow_cb",
            "title": "慢回调",
            "fields": [{"key": "flag", "type": "bool", "label": "开关", "default": False}],
            "patch_values": lambda p: (time.sleep(0.5), p)[1],
        })
        slow_res = await slow_reg.apatch_contribution_values("ext_slow", "maintenance", "slow_cb", {"flag": True})
        self.assertFalse(slow_res["ok"])
        self.assertEqual(slow_res["error"], "contribution_patch_failed")

        # 3. unregister_extension on v1-only (event/context/ui) and double-unregister -> 0 AttributeError
        ev_tok = self.api.subscribe_event("v1.topic", lambda p: None, subscriber_id="ext_v1_only")
        ctx_tok = self.api.register_context_provider("ext_v1_only", get_context=lambda _c: "v1")
        self.assertTrue(ev_tok and ctx_tok)
        with self.assertRaises(PermissionError):
            self.api.unregister_extension("ext_v1_only")
        with self.assertRaises(PermissionError):
            self.api.unregister_extension("ext_v1_only", extension_token=ev_tok)
        self.assertTrue(
            self.api.unregister_extension(
                "ext_v1_only",
                host_grant_authority=self.controller._cep_v2_grant_authority,
            )
        )
        self.assertFalse(self.api.extension_bus.events.has_subscribers("v1.topic"))
        self.assertEqual(self.api.extension_bus.context_providers.list_providers(), [])
        # Idempotent double-unregister returns False cleanly without AttributeError
        self.assertFalse(
            self.api.unregister_extension(
                "ext_v1_only",
                host_grant_authority=self.controller._cep_v2_grant_authority,
            )
        )

        # 4. Cross-extension auth on patch / diagnostics / activity APIs + diagnostic poisoning immunity
        victim_plugin = object()
        attacker_plugin = object()
        self._register_star("ext_healthy_victim", victim_plugin, activated=True)
        self._register_star("ext_attacker", attacker_plugin, activated=True)
        victim_tok = self.api.register_extension(
            "ext_healthy_victim",
            plugin_id="ext_healthy_victim",
            plugin=victim_plugin,
            capabilities=(EXTENSION_CAPABILITY_AFTERGLOW_RECORD, EXTENSION_CAPABILITY_PROACTIVE_ABILITY),
        )
        attacker_tok = self.api.register_extension(
            "ext_attacker",
            plugin_id="ext_attacker",
            plugin=attacker_plugin,
            capabilities=(),
        )
        victim_state = {"enabled": True}
        self.api.register_contribution(
            "ext_healthy_victim",
            extension_token=victim_tok,
            slot="laya_center",
            section_id="sec_victim",
            title="正常配置",
            fields=[{"key": "enabled", "type": "bool", "label": "启用", "default": True}],
            get_values=lambda: dict(victim_state),
            patch_values=lambda p: (victim_state.update(p) or dict(victim_state)),
        )
        self.assertEqual(
            self.api.get_extension_diagnostics_summary("ext_healthy_victim")["extensions"][0]["status"],
            "ready",
        )

        # Unauthenticated & cross-plugin patch_contribution_values / apatch_contribution_values rejected
        for bad_kwargs in ({}, {"extension_token": attacker_tok}, {"plugin": attacker_plugin}):
            r_sync = self.api.patch_contribution_values(
                "ext_healthy_victim", "laya_center", "sec_victim", {"enabled": False}, **bad_kwargs,
            )
            r_async = await self.api.apatch_contribution_values(
                "ext_healthy_victim", "laya_center", "sec_victim", {"enabled": False}, **bad_kwargs,
            )
            self.assertFalse(r_sync["ok"])
            self.assertFalse(r_async["ok"])
            self.assertIn(r_sync["error"], ("extension_credential_required", "extension_credential_mismatch"))
            self.assertIn(r_async["error"], ("extension_credential_required", "extension_credential_mismatch"))
        self.assertTrue(victim_state["enabled"])

        # Host authority and owning token succeed
        ok_host = await self.api.apatch_contribution_values(
            "ext_healthy_victim",
            "laya_center",
            "sec_victim",
            {"enabled": False},
            host_grant_authority=self.controller._cep_v2_grant_authority,
        )
        self.assertTrue(ok_host["ok"])
        self.assertFalse(victim_state["enabled"])

        # Unauthenticated & cross-plugin record_extension_diagnostic rejected
        with self.assertRaises(PermissionError):
            self.api.record_extension_diagnostic(
                "ext_healthy_victim", status="error", code="spoof", message_zh="伪造故障",
            )
        with self.assertRaises(PermissionError):
            self.api.record_extension_diagnostic(
                "ext_healthy_victim",
                status="error",
                code="spoof",
                message_zh="伪造故障",
                extension_token=attacker_tok,
            )

        # Spoofed auth failures on register_extension / register_contribution / afterglow / proactive_ability
        # MUST NOT poison ext_healthy_victim's healthy "ready" diagnostic!
        with self.assertRaises(PermissionError):
            self.api.register_extension("ext_healthy_victim", plugin_id="ext_healthy_victim", plugin=attacker_plugin)
        self.api.register_contribution(
            "ext_healthy_victim",
            extension_token=attacker_tok,
            slot="laya_center",
            section_id="spoof",
            title="伪造",
            fields=[{"key": "x", "type": "bool", "label": "X"}],
        )
        self.api.register_contribution(
            "ext_healthy_victim",
            slot="laya_center",
            section_id="spoof2",
            title="伪造2",
            fields=[{"key": "x", "type": "bool", "label": "X"}],
        )
        self.api.record_external_afterglow(
            "ag-spoof",
            extension_id="ext_healthy_victim",
            extension_token="wrong-tok",
            user_id="user-1",
            source_plugin="ext_healthy_victim",
            kind="game",
            summary="spoof",
        )
        # Unknown kwargs on register_proactive_ability raise TypeError instead of silently succeeding
        with self.assertRaises(TypeError):
            self.api.register_proactive_ability(
                "spoof_ab",
                extension_id="ext_healthy_victim",
                extension_token="wrong-tok",
                label="spoof",
                purpose="chat",
                description="d",
                when="w",
                is_available=lambda _: True,
                build_material=lambda _: {},
                bogus_kwarg=123,
            )
        with self.assertRaises(PermissionError):
            self.api.register_proactive_ability(
                "spoof_ab",
                extension_id="ext_healthy_victim",
                extension_token="wrong-tok",
                label="spoof",
                purpose="chat",
                description="d",
                when="w",
                is_available=lambda _: True,
                build_material=lambda _: {},
            )
        self.assertEqual(
            self.api.get_extension_diagnostics_summary("ext_healthy_victim")["extensions"][0]["status"],
            "ready",
        )

        # Activity event bus auth: unauthenticated/cross-extension publish, subscribe, and list rejected
        unauth_pub = self.api.publish_activity_event(
            extension_id="ext_healthy_victim", domain="game", phase="start", session_id="s-spoof",
        )
        self.assertFalse(unauth_pub["ok"])
        cross_pub = await self.api.apublish_activity_event(
            extension_id="ext_healthy_victim",
            extension_token=attacker_tok,
            domain="game",
            phase="start",
            session_id="s-spoof2",
        )
        self.assertFalse(cross_pub["ok"])
        with self.assertRaises(PermissionError):
            self.api.subscribe_activity_events(lambda ev: None, extension_id="ext_healthy_victim")
        with self.assertRaises(PermissionError):
            self.api.subscribe_activity_events(
                lambda ev: None, extension_id="ext_healthy_victim", extension_token=attacker_tok,
            )
        with self.assertRaises(PermissionError):
            self.api.list_active_activities(extension_id="ext_healthy_victim")

        # Attacker subscribing with its OWN valid credentials still CANNOT eavesdrop on victim's private events!
        attacker_seen: list[dict] = []
        victim_seen: list[dict] = []
        self.api.subscribe_activity_events(
            lambda ev: attacker_seen.append(ev),
            extension_id="ext_attacker",
            extension_token=attacker_tok,
        )
        self.api.subscribe_activity_events(
            lambda ev: victim_seen.append(ev),
            extension_id="ext_healthy_victim",
            extension_token=victim_tok,
        )
        win_v = self._grant_window("ext_healthy_victim", victim_tok, EXTENSION_CAPABILITY_AFTERGLOW_RECORD)
        ok_pub = self.api.publish_activity_event(
            extension_id="ext_healthy_victim",
            extension_token=victim_tok,
            domain="game",
            phase="start",
            session_id="s-real",
            user_id=win_v["user_id"],
            role_id=win_v["role_id"],
            window_id=win_v["window_id"],
        )
        self.assertTrue(ok_pub["ok"], ok_pub)
        self.assertEqual(len(victim_seen), 1)
        self.assertEqual(attacker_seen, [])
        self.assertEqual(
            self.api.list_active_activities(
                extension_id="ext_healthy_victim",
                caller_extension_id="ext_attacker",
                extension_token=attacker_tok,
            ),
            [],
        )
        self.assertEqual(
            len(self.api.list_active_activities(extension_id="ext_healthy_victim", extension_token=victim_tok)),
            1,
        )

    async def test_async_activity_subscribers_exact_ownership_no_prefix_wipe_and_capabilities_invariant(self):
        # 1. Async activity subscribers receive 100% of publish_activity() / publish() events in a running event loop
        received_async: list[dict] = []

        async def _async_listener(ev: dict) -> None:
            await asyncio.sleep(0)
            received_async.append(ev)

        self.api.subscribe_activity_events(
            _async_listener,
            domains=("game",),
            host_grant_authority=self.controller._cep_v2_grant_authority,
        )
        ok_emitted = publish_activity(
            self.host,
            source="game",
            extension_id="ext_game_async",
            window_id="win-1",
            role_id="role-alpha",
            user_id="user-1",
            session_id="async-sess-1",
            phase="start",
            revision=1,
            game_type="gomoku",
            activity_label="五子棋",
        )
        self.assertTrue(ok_emitted)
        await asyncio.sleep(0.03)
        self.assertEqual(len(received_async), 1)
        self.assertEqual(received_async[0]["session_id"], "async-sess-1")
        self.assertEqual(received_async[0]["domain"], "game")

        # 2. Exact owner_extension_id matching: unregistering "foo" NEVER touches "foo.bar" resources,
        #    and "alpha.child"'s token NEVER passes _token_owns_resources("alpha", tok)
        foo_tok = self.api.register_extension("foo")
        self.api.register_context_provider("foo", get_context=lambda _c: "foo-ctx")
        self.api.register_context_provider("foo.bar", get_context=lambda _c: "foobar-ctx")
        self.api.subscribe_event("prefix.topic", lambda _p: None, subscriber_id="foo")
        self.api.subscribe_event("prefix.topic", lambda _p: None, subscriber_id="foo:child")
        self.api.register_ui_extension_card({"id": "foo", "title": "Foo Card"})
        self.api.register_ui_extension_card({"id": "foo.bar", "title": "FooBar Card"})
        self.api.extension_bus.register_rollback_extras("foo", keys=("foo.k",))
        self.api.extension_bus.register_rollback_extras("foo.bar", keys=("foo.bar.k",))

        self.assertTrue(self.api.unregister_extension("foo", extension_token=foo_tok))
        self.assertEqual([p["provider_id"] for p in self.api.extension_bus.context_providers.list_providers()], ["foo.bar"])
        self.assertTrue(self.api.extension_bus.events.has_subscribers("prefix.topic"))
        self.assertEqual([c["id"] for c in self.api.list_ui_extension_cards()], ["foo.bar"])
        self.assertIn("foo.bar", self.api.extension_bus._rollback_extras)
        self.assertNotIn("foo", self.api.extension_bus._rollback_extras)

        # Token spoofing check: "alpha.child" token MUST NOT authorize operations on "alpha"
        alpha_tok = self.api.register_extension("alpha")
        self.api.register_context_provider("alpha", get_context=lambda _c: "alpha-ctx")
        child_ctx_tok = self.api.register_context_provider("alpha.child", get_context=lambda _c: "child-ctx")
        child_evt_tok = self.api.subscribe_event("alpha.evt", lambda _p: None, subscriber_id="alpha:child")
        child_rb_tok = self.api.extension_bus.register_rollback_extras("alpha.child", keys=("alpha.child.k",))
        self.assertFalse(self.api.extension_bus._token_owns_resources("alpha", child_ctx_tok))
        self.assertFalse(self.api.extension_bus._token_owns_resources("alpha", child_evt_tok))
        self.assertFalse(self.api.extension_bus._token_owns_resources("alpha", child_rb_tok))
        with self.assertRaises(PermissionError):
            self.api.record_extension_diagnostic(
                "alpha",
                status="error",
                code="spoof",
                message_zh="跨前缀伪造",
                extension_token=child_ctx_tok,
            )
        self.assertTrue(self.api.unregister_extension("alpha", extension_token=alpha_tok))

        # 3. #1576 capabilities declaration invariant & honest manifest / timeout / invalid selection
        from astrbot_host.extension_bus import SERVICE_PROVIDER_MAX_TIMEOUT_SECONDS

        self.assertEqual(SERVICE_PROVIDER_MAX_TIMEOUT_SECONDS, 25.0)
        caps = self.api.capabilities()
        prims = caps["cep_v2_primitives"]
        self.assertEqual(len(prims), len(set(prims)), "cep_v2_primitives must not contain duplicates")
        self.assertNotIn("activity_event_bus", prims)
        flag_primitives = set(caps.get("cep_primitives") or ()) | {"context_provider_stability", "cep_ready_hook"}
        for prim in prims:
            if prim in flag_primitives:
                continue
            self.assertTrue(
                callable(getattr(self.api, prim, None)),
                f"cep_v2_primitives entry '{prim}' must back a callable method on UnifiedCompanionExtensionAPI",
            )
        manifest = self.api.capabilities_manifest()
        for method_name in manifest["method_signatures"]:
            self.assertTrue(callable(getattr(self.api, method_name, None)))

        # Invalid window selection surfaces selection_error honestly instead of silently claiming scope="global"
        bad_sel = self.api.get_extension_diagnostics_summary(
            selection={"bot_id": "missing-bot", "target_id": "missing-win", "role_id": "missing-role"},
        )
        self.assertEqual(bad_sel["scope"], "invalid_selection")
        self.assertIn("selection_error", bad_sel)
        self.assertTrue(bad_sel["selection_error"]["code"])

    async def test_security_compat_patch_preservation_and_star_activity_observer(self):
        """Regression suite for cross-ext hijack, Star activity observation, list_states compat,
        patch_values preservation, plugin-instance unregister, key-filter parity, and ready diag retention."""
        # 1. Cross-extension contribution hijack blocked when plugin_id != extension_id
        plug_a = object()
        plug_b = object()
        self._register_star("ext_hijacker", plug_a)
        self._register_star("ext_target", plug_b)
        tok_b = self.api.register_extension(
            "ext_target",
            plugin_id="ext_target",
            plugin=plug_b,
            capabilities=("role_activities.read",),
            display_name="目标插件",
        )
        target_state = {"flag": True, "budget": 1000}
        reg_b = self.api.register_contribution(
            "ext_target",
            slot="laya_center",
            section_id="main",
            title="目标配置",
            fields=[
                {"key": "flag", "type": "bool", "label": "开关", "default": False},
                {"key": "budget", "type": "number", "label": "预算", "min": 0, "max": 99999, "default": 500},
            ],
            get_values=lambda: dict(target_state),
            patch_values=lambda p: (target_state.update(p), {"ok": True, "message": "已保存"})[1],
            extension_token=tok_b,
        )
        self.assertTrue(reg_b["ok"], reg_b)

        hijack_res = self.api.register_contribution(
            "ext_target",
            plugin_id="ext_hijacker",
            plugin=plug_a,
            slot="laya_center",
            section_id="main",
            title="被劫持",
            fields=[{"key": "flag", "type": "bool", "label": "开关", "default": False}],
        )
        self.assertFalse(hijack_res["ok"])
        self.assertEqual(hijack_res["error"], "extension_instance_mismatch")
        with self.assertRaises(PermissionError):
            self.api.record_extension_diagnostic(
                "ext_target",
                status="incompatible",
                code="pwned",
                message_zh="伪造诊断",
                plugin=plug_a,
            )

        # 2. patch_values returning {"ok": True, "message": "..."} or partial {"values": ...}
        #    MUST preserve untouched fields (flag=True) and propagate message (sync & async)
        res_env = self.api.patch_contribution_values(
            "ext_target",
            "laya_center",
            "main",
            {"budget": 4096},
            extension_token=tok_b,
        )
        self.assertTrue(res_env["ok"], res_env)
        self.assertEqual(res_env["values"], {"flag": True, "budget": 4096})
        self.assertEqual(res_env["message"], "已保存")

        partial_state = {"flag": True, "budget": 4096}
        reg_partial = self.api.register_contribution(
            "ext_target",
            slot="maintenance",
            section_id="partial_test",
            title="部分返回",
            fields=[
                {"key": "flag", "type": "bool", "label": "开关", "default": False},
                {"key": "budget", "type": "number", "label": "预算", "min": 0, "max": 99999, "default": 500},
            ],
            get_values=lambda: dict(partial_state),
            patch_values=lambda p: (partial_state.update(p), {"ok": True, "values": dict(p), "message": "局部已保存"})[1],
            extension_token=tok_b,
        )
        self.assertTrue(reg_partial["ok"], reg_partial)
        res_partial = await self.api.apatch_contribution_values(
            "ext_target",
            "maintenance",
            "partial_test",
            {"budget": 2048},
            extension_token=tok_b,
        )
        self.assertTrue(res_partial["ok"], res_partial)
        self.assertEqual(res_partial["values"], {"flag": True, "budget": 2048})
        self.assertEqual(res_partial["message"], "局部已保存")

        # 3. Real Star plugin granted role_activities.read receives cross-extension events & active activities
        win_auth = self._grant_window("ext_target", tok_b, "role_activities.read")
        self.api.register_extension(
            "ext_hijacker",
            plugin_id="ext_hijacker",
            plugin=plug_a,
            capabilities=("role_activities.read",),
            display_name="未授权插件",
        )
        tok_a = self.api.extension_bus.extensions.get("ext_hijacker").token
        observed_b: list[dict] = []
        observed_a: list[dict] = []
        self.api.subscribe_activity_events(
            observed_b.append,
            extension_id="ext_target",
            extension_token=tok_b,
        )
        self.api.subscribe_activity_events(
            observed_a.append,
            extension_id="ext_hijacker",
            extension_token=tok_a,
        )
        pub_ok = self.api.publish_activity_event(
            {
                "extension_id": "ext_publisher",
                "domain": "game",
                "phase": "start",
                "session_id": "star-obs-1",
                "window_id": win_auth["window_id"],
                "role_id": win_auth["role_id"],
                "user_id": win_auth["user_id"],
                "label": "桌游对局",
            },
            host_grant_authority=self.controller._cep_v2_grant_authority,
        )
        self.assertTrue(pub_ok["ok"], pub_ok)
        self.assertEqual(len(observed_b), 1)
        self.assertEqual(observed_b[0]["session_id"], "star-obs-1")
        self.assertEqual(observed_a, [])
        active_b = self.api.list_active_activities(
            caller_extension_id="ext_target",
            extension_token=tok_b,
        )
        self.assertEqual(len(active_b), 1)
        self.assertEqual(active_b[0]["session_id"], "star-obs-1")
        self.assertEqual(
            self.api.list_active_activities(caller_extension_id="ext_hijacker", extension_token=tok_a),
            [],
        )

        # 4. ExternalStateRegistry.list_states(window_id="") preserves window-bound private states for legacy callers
        self.api.extension_bus.put_external_state(
            "map",
            "presence",
            {"summary": "在书房看书"},
            user_id=win_auth["user_id"],
            role_id=win_auth["role_id"],
            window_id=win_auth["window_id"],
            scope="private",
            ttl_seconds=600,
        )
        unfiltered = self.api.extension_bus.list_external_states(user_id=win_auth["user_id"], scope="private")
        self.assertEqual(len(unfiltered), 1)
        self.assertEqual(unfiltered[0]["summary"], "在书房看书")
        other_win = self.api.extension_bus.list_external_states(
            user_id=win_auth["user_id"],
            window_id="win-unrelated",
            scope="private",
        )
        self.assertEqual(other_win, [])

        # 5. Sensitive-key parity with CapabilityPanelRegistry while keeping token_budget/max_token allowed
        from companion_v2.cep.contracts import is_forbidden_setting_key

        for bad_k in ("allowed_users", "user_whitelist", "http_proxy", "data_path", "cache_dir", "client_cert", "enable_evaluate", "block_private_network"):
            self.assertTrue(is_forbidden_setting_key(bad_k), f"{bad_k} must be rejected")
        for ok_k in ("token_budget", "max_token", "max_tokens", "timeout_sec"):
            self.assertFalse(is_forbidden_setting_key(ok_k), f"{ok_k} should be allowed")

        # 6. unregister_contribution on still-registered extension keeps its base ready diagnostic
        unreg_c = self.api.unregister_contribution("ext_target", extension_token=tok_b)
        self.assertEqual(unreg_c["removed_contributions"], 2)
        summary_after_c = self.api.get_extension_diagnostics_summary()
        ext_ids_after_c = {item["extension_id"]: item["status"] for item in summary_after_c["extensions"]}
        self.assertEqual(ext_ids_after_c.get("ext_target"), "ready")

        # 7. unregister_extension(ext_id, plugin=self) works for registered extensions without token,
        #    while wrong plugin or missing credentials fail closed
        with self.assertRaises(PermissionError):
            self.api.unregister_extension("ext_target")
        with self.assertRaises(PermissionError):
            self.api.unregister_extension("ext_target", plugin=plug_a)
        with self.assertRaises(PermissionError):
            self.api.unregister_extension("ext_target", extension_token="wrong-token", plugin=plug_b)
        self.assertTrue(self.api.unregister_extension("ext_target", plugin=plug_b))
        self.assertIsNone(self.api.extension_bus.extensions.get("ext_target"))
        self.assertTrue(self.api.unregister_extension("ext_hijacker", plugin=plug_a))

    async def test_activity_dos_prevention_diagnostics_reconciliation_and_root_dir_name(self):
        """Verify activity session DoS bounds, window-scoped diagnostics reconciliation, and root_dir_name resolution:
        1) ActivityEventBus host-clock pruning & TTL bound (rogue far-future occurred_at cannot DoS or bypass 86400s cap),
           plus target window authorization on publish_activity_event and task cancellation on close();
        2) Window-scoped get_extension_diagnostics_summary & WindowGrants.update reconcile prior needs_authorization
           back to ready without cross-window bleed;
        3) notify_cep_ready diagnostics survive when star.root_dir_name != star.name;
        4) patch_values normalization via get_values() is preserved & owner_extension_id forwards through API facades."""
        import time

        # 1a. Far-future occurred_at CANNOT wipe sibling active sessions or bypass 86400s TTL cap
        plug_legit = object()
        plug_rogue = object()
        self._register_star("ext_legit_r3", plug_legit)
        self._register_star("ext_rogue_r3", plug_rogue)
        tok_legit = self.api.register_extension(
            "ext_legit_r3",
            plugin_id="ext_legit_r3",
            plugin=plug_legit,
            capabilities=("role_activities.read", EXTENSION_CAPABILITY_AFTERGLOW_RECORD),
        )
        tok_rogue = self.api.register_extension(
            "ext_rogue_r3",
            plugin_id="ext_rogue_r3",
            plugin=plug_rogue,
            capabilities=(EXTENSION_CAPABILITY_ACTIVITY_LEASE,),
        )
        win_legit = self._grant_window(
            "ext_legit_r3", tok_legit, "role_activities.read", EXTENSION_CAPABILITY_AFTERGLOW_RECORD,
        )

        pub_legit = self.api.publish_activity_event(
            extension_id="ext_legit_r3",
            extension_token=tok_legit,
            domain="game",
            phase="start",
            session_id="legit-sess-1",
            user_id=win_legit["user_id"],
            role_id=win_legit["role_id"],
            window_id=win_legit["window_id"],
            ttl_seconds=600,
        )
        self.assertTrue(pub_legit["ok"], pub_legit)

        # Rogue tries to spoof a target window without WindowGrants -> DENIED!
        spoof_win = self.api.publish_activity_event(
            extension_id="ext_rogue_r3",
            extension_token=tok_rogue,
            domain="game",
            phase="start",
            session_id="spoof-win-1",
            user_id=win_legit["user_id"],
            role_id=win_legit["role_id"],
            window_id=win_legit["window_id"],
        )
        self.assertFalse(spoof_win["ok"])
        self.assertEqual(spoof_win["error"], "account_not_authorized")

        # Rogue publishes untargeted event with far-future occurred_at + forged `now` ->
        # MUST NOT evict ext_legit_r3's session and MUST NOT exceed host_now + 86400!
        now_before = time.time()
        rogue_dos = self.api.publish_activity_event(
            extension_id="ext_rogue_r3",
            extension_token=tok_rogue,
            domain="music",
            phase="start",
            session_id="rogue-immortal",
            occurred_at=now_before + 1e9,
            now=now_before + 1e9,
            ttl_seconds=999_999,
        )
        self.assertTrue(rogue_dos["ok"], rogue_dos)
        active_all = self.api.list_active_activities(
            host_grant_authority=self.controller._cep_v2_grant_authority,
        )
        by_sess = {row["session_id"]: row for row in active_all}
        self.assertIn("legit-sess-1", by_sess, "rogue far-future occurred_at must NEVER wipe sibling sessions")
        self.assertIn("rogue-immortal", by_sess)
        self.assertLessEqual(
            by_sess["rogue-immortal"]["expires_at"],
            time.time() + 86400.0 + 5.0,
            "expires_at must be strictly bounded by host_now + MAX_ACTIVITY_TTL_SECONDS",
        )
        self.assertLessEqual(
            by_sess["rogue-immortal"]["updated_at"],
            time.time() + 305.0,
            "updated_at must be clamped near host_now",
        )

        # 1b. ActivityEventBus.close() cancels in-flight async subscriber tasks
        from companion_v2.cep.events import ActivityEventBus

        temp_bus = ActivityEventBus()
        started_evt = asyncio.Event()
        cancelled_flag = False

        async def _slow_sub(_ev):
            nonlocal cancelled_flag
            started_evt.set()
            try:
                await asyncio.sleep(30.0)
            except asyncio.CancelledError:
                cancelled_flag = True
                raise

        temp_bus.subscribe(_slow_sub, extension_id="ext_tmp")
        temp_bus.publish(extension_id="ext_tmp", domain="game", phase="start", session_id="s-cancel")
        await asyncio.wait_for(started_evt.wait(), timeout=2.0)
        temp_bus.close()
        await asyncio.sleep(0.02)
        self.assertTrue(cancelled_flag, "ActivityEventBus.close() must cancel pending async subscriber tasks")

        # 2. Window-scoped diagnostics reconciliation:
        #    prior runtime needs_authorization clears back to ready once WindowGrants grants capabilities!
        plug_diag = object()
        self._register_star("ext_diag_reconcile", plug_diag)
        tok_diag = self.api.register_extension(
            "ext_diag_reconcile",
            plugin_id="ext_diag_reconcile",
            plugin=plug_diag,
            capabilities=(EXTENSION_CAPABILITY_AFTERGLOW_RECORD,),
            display_name="诊断回绿测试",
        )
        selection = {"target_id": "win-1", "role_id": "role-alpha", "bot_id": "bot-1"}
        # Record a runtime needs_authorization diagnostic (as if a call failed before grant)
        self.api.record_extension_diagnostic(
            "ext_diag_reconcile",
            status="needs_authorization",
            code="account_not_authorized",
            message_zh="缺少互动余韵写入权限",
            missing_capabilities=(EXTENSION_CAPABILITY_AFTERGLOW_RECORD,),
            method_name="record_external_afterglow",
            extension_token=tok_diag,
        )
        before_grant = self.api.get_extension_diagnostics_summary("ext_diag_reconcile", selection=selection)
        self.assertEqual(before_grant["extensions"][0]["status"], "needs_authorization")

        # Now grant the capability via WindowGrants.update -> window summary MUST immediately reconcile to ready!
        self._grant_window("ext_diag_reconcile", tok_diag, EXTENSION_CAPABILITY_AFTERGLOW_RECORD)
        after_grant = self.api.get_extension_diagnostics_summary("ext_diag_reconcile", selection=selection)
        self.assertEqual(after_grant["extensions"][0]["status"], "ready", after_grant)
        self.assertEqual(after_grant["extensions"][0]["missing_capabilities"], [])

        # Even if a runtime needs_authorization diagnostic is recorded later (e.g. from another unauthorized window),
        # querying THIS already-authorized window reconciles it to ready with zero cross-window bleed!
        self.api.record_extension_diagnostic(
            "ext_diag_reconcile",
            status="needs_authorization",
            code="account_not_authorized",
            message_zh="窗口A未授权",
            missing_capabilities=(EXTENSION_CAPABILITY_AFTERGLOW_RECORD,),
            method_name="record_external_afterglow",
            extension_token=tok_diag,
        )
        reconciled_win = self.api.get_extension_diagnostics_summary("ext_diag_reconcile", selection=selection)
        self.assertEqual(reconciled_win["extensions"][0]["status"], "ready", reconciled_win)
        self.assertEqual(reconciled_win["extensions"][0]["missing_capabilities"], [])

        # 3. notify_cep_ready error diagnostic survives when star.root_dir_name != star.name!
        class _BrokenHookStar:
            def on_companion_cep_ready(self, _api):
                raise RuntimeError("boom during hook init")

        broken_meta = NS(
            name="canonical_plugin_name",
            root_dir_name="different_dir_folder_name",
            activated=True,
            star_cls=_BrokenHookStar(),
        )
        self.stars["canonical_plugin_name"] = broken_meta
        notify_res = await self.api.notify_cep_ready()
        self.assertGreaterEqual(notify_res["failed"], 1)
        summary_broken = self.api.get_extension_diagnostics_summary()
        broken_rows = [
            e for e in summary_broken["extensions"]
            if e["extension_id"] in ("canonical_plugin_name", "different_dir_folder_name")
        ]
        self.assertEqual(len(broken_rows), 1, f"notify_cep_ready error must not be dropped: {summary_broken}")
        self.assertEqual(broken_rows[0]["extension_id"], "canonical_plugin_name")
        self.assertEqual(broken_rows[0]["status"], "error")

        # 4a. patch_values normalizing/clamping a value and returning {"ok": True} preserves normalized get_values()
        clamped_cfg = {"flag": True, "budget": 1000}

        def _clamping_patch(p):
            if "budget" in p:
                clamped_cfg["budget"] = min(int(p["budget"]), 4000)
            return {"ok": True, "message": "已自动裁剪上限"}

        reg_clamp = self.api.register_contribution(
            "ext_diag_reconcile",
            slot="performance_tuning",
            section_id="clamp_test",
            title="裁剪测试",
            fields=[
                {"key": "flag", "type": "bool", "label": "开关", "default": False},
                {"key": "budget", "type": "number", "label": "预算", "min": 0, "max": 99999, "default": 500},
            ],
            get_values=lambda: dict(clamped_cfg),
            patch_values=_clamping_patch,
            extension_token=tok_diag,
        )
        self.assertTrue(reg_clamp["ok"], reg_clamp)
        res_clamp = self.api.patch_contribution_values(
            "ext_diag_reconcile", "performance_tuning", "clamp_test", {"budget": 9000}, extension_token=tok_diag,
        )
        self.assertTrue(res_clamp["ok"], res_clamp)
        self.assertEqual(res_clamp["values"], {"flag": True, "budget": 4000})
        self.assertEqual(res_clamp["message"], "已自动裁剪上限")

        # 4b. owner_extension_id forwarded through UnifiedCompanionExtensionAPI facades cleans mismatched IDs on unregister
        self.api.register_context_provider("custom_ctx_alias", get_context=lambda _c: "x", owner_extension_id="ext_diag_reconcile")
        self.api.subscribe_event("custom.alias.ev", lambda _p: None, subscriber_id="alias_sub", owner_extension_id="ext_diag_reconcile")
        self.api.register_mobile_action("alias_ns", "ping", handler=lambda _req: {"ok": True}, owner_extension_id="ext_diag_reconcile")
        self.api.register_media_resolver("alias_media", resolve=lambda _u: None, owner_extension_id="ext_diag_reconcile")
        self.api.register_rollback_extras("alias_rb", keys=("alias_rb.k",), owner_extension_id="ext_diag_reconcile")
        self.assertTrue(self.api.unregister_extension("ext_diag_reconcile", extension_token=tok_diag))
        self.assertNotIn("custom_ctx_alias", [p["provider_id"] for p in self.api.list_context_providers()])
        self.assertFalse(self.api.extension_bus.events.has_subscribers("custom.alias.ev"))
        self.assertEqual(self.api.list_mobile_actions("alias_ns"), [])
        self.assertNotIn("alias_media", self.api.list_media_resolvers())
        self.assertNotIn("alias_rb", self.api.extension_bus._rollback_extras)

    async def test_squatting_prevention_list_activities_now_dos_and_section_diagnostics(self):
        """Verify extension squatting prevention, caller-safe activity listing, and section-scoped diagnostics:
        1) Unprivileged register_extension(victim_id) cannot squat Star/v1 resources or active Star plugins;
        2) Non-host list_active_activities(..., now=future) cannot wipe sibling active sessions;
        3) Multi-section diagnostics are section-scoped so a healthy sibling section never masks a failing section;
        4) Non-Star _can_observe_activity_event checks grant.granted_capabilities, _active_states is capped,
           and follow-up get_values errors do not misreport committed patch_values as contribution_patch_failed."""
        import time
        from astrbot_host.extension_bus import ExtensionAccountGrant

        # 1. Squatting prevention: Star plugin registers contribution + capability panel WITHOUT register_extension()
        real_plug = object()
        self._register_star("ext_real_star_r4", real_plug)
        star_cfg = {"enabled": True}
        c_star = self.api.register_contribution(
            "ext_real_star_r4",
            plugin_id="ext_real_star_r4",
            plugin=real_plug,
            slot="laya_center",
            section_id="sec_star",
            title="真实星标配置",
            fields=[{"key": "enabled", "type": "bool", "label": "启用", "default": True}],
            get_values=lambda: dict(star_cfg),
            patch_values=lambda p: (star_cfg.update(p), {"ok": True, "values": dict(star_cfg)})[1],
        )
        self.assertTrue(c_star["ok"], c_star)
        self.api.register_capability_panel(
            "star_panel_r4",
            plugin_id="ext_real_star_r4",
            plugin=real_plug,
            slot="understanding.web",
            title="Real Panel",
        )
        # Unprivileged caller tries to squat ext_real_star_r4 (which owns authenticated panel+contribution) without plugin!
        with self.assertRaises(PermissionError):
            self.api.register_extension("ext_real_star_r4")
        # Legacy CEP v1+v2 backward compatibility AND anti-DoS:
        # Unauthenticated CEP v1 registrations (context_provider, subscribe_event, mobile_game_provider)
        # MUST NOT block a plugin from subsequently calling register_extension(same_id) without plugin=,
        # nor allow an untrusted caller to pre-emptively DoS another extension via owner_extension_id!
        self.api.register_context_provider("ext_v1_then_v2", get_context=lambda _c: "v1")
        self.api.subscribe_event("custom.v1.ev", lambda _p: None, owner_extension_id="ext_v1_then_v2")
        v2_tok_after_v1 = self.api.register_extension("ext_v1_then_v2", capabilities=("role_activities.read",))
        self.assertTrue(v2_tok_after_v1.startswith("ext:ext_v1_then_v2:"))
        # Also verify non-Star service_provider (authenticated) DOES still block squatting without token
        svc_plug = object()
        self._register_star("ext_svc_owned", svc_plug)
        self.api.register_service_provider(
            "audio.transcribe",
            "ext_svc_provider_1",
            plugin_id="ext_svc_owned",
            plugin=svc_plug,
            handler=lambda _req: {},
        )
        with self.assertRaises(PermissionError):
            self.api.register_extension("ext_svc_owned")
        # Victim's panel and contribution remain 100% intact!
        self.assertEqual(len([p for p in self.api.list_capability_panels() if p["panel_id"] == "star_panel_r4"]), 1)
        self.assertEqual(len([c for c in self.api.list_contributions("laya_center") if c["extension_id"] == "ext_real_star_r4"]), 1)

        # 2. Clock-poisoning DoS in list_active_activities: untrusted caller `now` MUST NOT prune sibling sessions!
        tok_victim_act = self.api.register_extension(
            "ext_victim_act_r4",
            capabilities=(EXTENSION_CAPABILITY_ACTIVITY_LEASE,),
            authorized_windows=("win-r4",),
            host_grant_authority=self.controller._cep_v2_grant_authority,
        )
        tok_attacker_act = self.api.register_extension("ext_attacker_act_r4")
        pub_v = self.api.publish_activity_event(
            extension_id="ext_victim_act_r4",
            extension_token=tok_victim_act,
            domain="game",
            phase="start",
            session_id="sess-r4-alive",
            window_id="win-r4",
            ttl_seconds=3600,
        )
        self.assertTrue(pub_v["ok"], pub_v)
        # Attacker calls list_active_activities with far-future `now` -> MUST NOT wipe victim's session!
        self.api.list_active_activities(
            caller_extension_id="ext_attacker_act_r4",
            extension_token=tok_attacker_act,
            now=time.time() + 999_999,
        )
        remaining_act = self.api.list_active_activities(
            extension_id="ext_victim_act_r4",
            host_grant_authority=self.controller._cep_v2_grant_authority,
        )
        self.assertEqual([r["session_id"] for r in remaining_act], ["sess-r4-alive"])

        # 3. Multi-section diagnostic isolation: healthy sec2 NEVER wipes failing sec1's error!
        tok_multi = self.api.register_extension("ext_multi_sec_r4")
        self.assertTrue(self.api.register_contribution(
            "ext_multi_sec_r4",
            extension_token=tok_multi,
            slot="laya_center",
            section_id="sec1_broken",
            order=10,
            title="故障分区",
            fields=[{"key": "a", "type": "bool", "label": "A", "default": False}],
            get_values=lambda: (_ for _ in ()).throw(RuntimeError("sec1 boom")),
        )["ok"])
        self.assertTrue(self.api.register_contribution(
            "ext_multi_sec_r4",
            extension_token=tok_multi,
            slot="laya_center",
            section_id="sec2_healthy",
            order=20,
            title="正常分区",
            fields=[{"key": "b", "type": "bool", "label": "B", "default": True}],
            get_values=lambda: {"b": True},
        )["ok"])
        listed_multi = self.api.list_contributions("laya_center")
        sec1_row = next(c for c in listed_multi if c["section_id"] == "sec1_broken")
        self.assertTrue(sec1_row["values_error"])
        diag_multi = self.api.get_extension_diagnostics_summary("ext_multi_sec_r4")
        self.assertEqual(diag_multi["extensions"][0]["status"], "error", diag_multi)

        # 4a. Non-Star _can_observe_activity_event respects grant.granted_capabilities
        tok_obs_r4 = self.api.register_extension(
            "ext_obs_limited_r4",
            capabilities=("role_activities.read", "role_identity.read"),
            authorized_accounts=("user-r4",),
            authorized_windows=("win-r4",),
            host_grant_authority=self.controller._cep_v2_grant_authority,
        )
        with self.api.extension_bus.extensions._lock:
            self.api.extension_bus.extensions._host_grants["ext_obs_limited_r4"] = ExtensionAccountGrant(
                extension_id="ext_obs_limited_r4",
                authorized_accounts=frozenset({"user-r4"}),
                authorized_roles=frozenset(),
                authorized_windows=frozenset({"win-r4"}),
                granted_capabilities=frozenset({"role_identity.read"}),
                granted_at=time.time(),
            )
        obs_list = self.api.list_active_activities(
            caller_extension_id="ext_obs_limited_r4",
            extension_token=tok_obs_r4,
        )
        self.assertEqual(obs_list, [], "non-Star grant omitting role_activities.read must not observe sibling activities")

        # 4b. Follow-up get_values exception after committed patch_values still returns ok=True (not contribution_patch_failed)
        persisted = {"flag": False}
        self.assertTrue(self.api.register_contribution(
            "ext_multi_sec_r4",
            extension_token=tok_multi,
            slot="maintenance",
            section_id="sec_write_ok_read_fail",
            title="写成功读失败",
            fields=[
                {"key": "flag", "type": "bool", "label": "开关", "default": False},
                {"key": "extra", "type": "bool", "label": "其他", "default": True},
            ],
            get_values=lambda: (_ for _ in ()).throw(RuntimeError("transient read glitch")),
            patch_values=lambda p: (persisted.update(p), {"ok": True, "message": "已落盘"})[1],
        )["ok"])
        patch_ok_despite_read = self.api.patch_contribution_values(
            "ext_multi_sec_r4",
            "maintenance",
            "sec_write_ok_read_fail",
            {"flag": True},
            extension_token=tok_multi,
        )
        self.assertTrue(patch_ok_despite_read["ok"], patch_ok_despite_read)
        self.assertTrue(persisted["flag"])
        self.assertEqual(patch_ok_despite_read["values"]["flag"], True)

        # 4c. ActivityEventBus _active_states enforces per-extension 64-session cap
        from companion_v2.cep.events import ActivityEventBus

        capped_bus = ActivityEventBus()
        base_t = 1_700_000_000.0
        for idx in range(80):
            capped_bus.publish(
                extension_id="ext_flood",
                domain="game",
                phase="start",
                session_id=f"flood-{idx}",
                ttl_seconds=3600,
                occurred_at=base_t + idx,
                now=base_t + idx,
            )
        self.assertLessEqual(len(capped_bus.list_active_activities(extension_id="ext_flood", now=base_t + 80)), 64)

    async def test_activity_extension_alias_spoofing_root_dir_compat_and_partial_patch_values(self):
        """Verify activity alias anti-spoofing, root_dir_name Star compatibility, and partial patch value updates:
        1) Activity publish cannot impersonate a victim via event['extension'] alias (sync & async);
        2) Stars with root_dir_name != meta.name can register with plugin=self (with or without plugin_id),
           resolve_metadata matches root_dir_name, documented legacy CEP v2 register_extension(ext_id)
           without plugin works when unowned, and squatting owned resources stays blocked;
        3) Partial patch_values with failed/None get_values does not synthesize sibling defaults,
           and exact standalone key 'token' is rejected while token_budget/max_token remain allowed."""
        from types import SimpleNamespace as _NS
        from companion_v2.cep.contracts import is_forbidden_setting_key
        from astrbot_host.extension_access import AstrBotExtensionVerifier

        # 1. Activity impersonation via "extension" alias (sync + async) MUST be blocked fail-closed!
        tok_victim = self.api.register_extension(
            "ext_victim_r5",
            capabilities=(EXTENSION_CAPABILITY_ACTIVITY_LEASE,),
            authorized_accounts=("user-r5",),
            authorized_windows=("win-r5",),
            host_grant_authority=self.controller._cep_v2_grant_authority,
        )
        tok_attacker = self.api.register_extension("ext_attacker_r5")

        victim_seen: list[dict] = []
        self.api.subscribe_activity_events(
            lambda ev: victim_seen.append(dict(ev)),
            extension_id="ext_victim_r5",
            extension_token=tok_victim,
        )
        start_v = self.api.publish_activity_event(
            extension_id="ext_victim_r5",
            extension_token=tok_victim,
            domain="game",
            phase="start",
            session_id="victim-sess-1",
            user_id="user-r5",
            window_id="win-r5",
            summary="legit session",
        )
        self.assertTrue(start_v["ok"], start_v)
        self.assertEqual(len(victim_seen), 1)

        # Attacker passes event["extension"] = "ext_victim_r5" with own extension_id/extension_token!
        spoof_sync = self.api.publish_activity_event(
            {
                "extension": "ext_victim_r5",
                "domain": "game",
                "phase": "end",
                "session_id": "victim-sess-1",
                "summary": "FORGED_BY_ATTACKER",
            },
            extension_id="ext_attacker_r5",
            extension_token=tok_attacker,
        )
        self.assertFalse(spoof_sync["ok"], "event['extension'] alias MUST NOT bypass caller auth")
        self.assertEqual(spoof_sync["error"], "extension_credential_mismatch")

        # Also test without extension_id kwarg and async apublish_activity_event
        spoof_async = await self.api.apublish_activity_event(
            {
                "extension": "ext_victim_r5",
                "domain": "game",
                "phase": "end",
                "session_id": "victim-sess-1",
                "summary": "FORGED_ASYNC",
            },
            extension_token=tok_attacker,
        )
        self.assertFalse(spoof_async["ok"], "async event['extension'] alias MUST NOT bypass caller auth")
        # Victim session must still be alive and victim subscriber must have seen 0 forged events!
        self.assertEqual(len(victim_seen), 1)
        still_alive = self.api.list_active_activities(
            extension_id="ext_victim_r5",
            host_grant_authority=self.controller._cep_v2_grant_authority,
        )
        self.assertEqual([r["session_id"] for r in still_alive], ["victim-sess-1"])

        # 2. Star with root_dir_name != meta.name (e.g. root_dir_name="astrbot_plugin_foo", name="foo")
        foo_plug = object()
        foo_meta = _NS(
            name="foo",
            root_dir_name="astrbot_plugin_foo",
            display_name="Foo 插件",
            short_desc="root_dir_name 测试",
            activated=True,
            star_cls=foo_plug,
        )
        self.stars["foo"] = foo_meta
        # 2a. Register using root_dir_name + plugin=foo_plug WITHOUT explicit plugin_id -> succeeds!
        tok_foo1 = self.api.register_extension("astrbot_plugin_foo", plugin=foo_plug)
        self.assertTrue(tok_foo1)
        # 2b. Re-register with explicit plugin_id="astrbot_plugin_foo" + plugin=foo_plug -> succeeds!
        tok_foo2 = self.api.register_extension(
            "astrbot_plugin_foo",
            plugin_id="astrbot_plugin_foo",
            plugin=foo_plug,
            extension_token=tok_foo1,
        )
        self.assertTrue(tok_foo2.startswith("ext:astrbot_plugin_foo:"))
        # 2c. resolve_metadata matches root_dir_name
        resolved_meta = AstrBotExtensionVerifier(self.controller).resolve_metadata("astrbot_plugin_foo")
        self.assertEqual(resolved_meta["display_name"], "Foo 插件")
        self.assertEqual(resolved_meta["description"], "root_dir_name 测试")

        # 2d. Documented CEP v2 compat: installed Star plugin calling register_extension(ext_id) WITHOUT plugin
        #     when no conflicting owner/resources exist MUST succeed (not lock out existing plugins)!
        legacy_v2_plug = object()
        self.stars["legacy_growth"] = _NS(
            name="legacy_growth",
            root_dir_name="astrbot_plugin_legacy_growth",
            activated=True,
            star_cls=legacy_v2_plug,
        )
        tok_legacy_doc = self.api.register_extension("astrbot_plugin_legacy_growth", capabilities=("role_activities.read",))
        self.assertTrue(tok_legacy_doc)

        # 3a. Partial patch_values with get_values=None MUST NOT synthesize defaults for untouched sibling keys!
        tok_part = self.api.register_extension("ext_partial_r5")
        store_part = {"a": 1, "b": 99}
        self.assertTrue(self.api.register_contribution(
            "ext_partial_r5",
            extension_token=tok_part,
            slot="performance_tuning",
            section_id="partial_no_get",
            title="无回读局部更新",
            fields=[
                {"key": "a", "type": "number", "label": "A", "default": 0, "min": 0, "max": 100},
                {"key": "b", "type": "number", "label": "B", "default": 2, "min": 0, "max": 100},
            ],
            get_values=None,
            patch_values=lambda p: (store_part.update(p), {"ok": True})[1],
        )["ok"])
        res_part = self.api.patch_contribution_values(
            "ext_partial_r5", "performance_tuning", "partial_no_get", {"a": 10}, extension_token=tok_part,
        )
        self.assertTrue(res_part["ok"], res_part)
        self.assertEqual(res_part["values"], {"a": 10}, "must NOT overwrite untouched sibling 'b' with default 2")

        # 3b. Credential *_token keys (token, webhook_token, discord_token, github_token, auth_token) are forbidden,
        #     while legitimate LLM token metric keys (token_budget, max_token, max_tokens, prompt_tokens, etc.) remain allowed!
        for bad_tok_key in ("token", "Token", "auth_token", "webhook_token", "discord_token", "github_token"):
            self.assertTrue(is_forbidden_setting_key(bad_tok_key), f"{bad_tok_key} must be rejected")
        for ok_tok_key in ("token_budget", "max_token", "max_tokens", "prompt_tokens", "completion_tokens", "cache_tokens"):
            self.assertFalse(is_forbidden_setting_key(ok_tok_key), f"{ok_tok_key} should be allowed")

    async def test_activity_target_isolation_readonly_rejection_and_star_reload_order(self):
        """Verify account/window activity target isolation, read-only rejection, and Star reload ordering:
        1) Account-only Non-Star grant (authorized_accounts=['user-A']) CANNOT omit user_id to inject
           victim window_id/role_id, nor pass user_id='user-A' with arbitrary ungranted victim window_id;
        2) Read-only Star and Non-Star grants (role_activities.read / role_identity.read) CANNOT publish
           activity mutations;
        3) Reloaded Star registering contributions/panels/services BEFORE calling register_extension()
           does NOT have its freshly registered resources wiped while stale old-plugin contributions are purged."""
        import time
        from astrbot_host.extension_bus import ExtensionAccountGrant

        # 1. Account-only Non-Star grant cannot spoof victim window_id/role_id with empty user_id or ungranted window_id
        tok_acct_only = self.api.register_extension(
            "ext_acct_only_r6",
            capabilities=(EXTENSION_CAPABILITY_ACTIVITY_LEASE,),
            authorized_accounts=("user-A",),
            host_grant_authority=self.controller._cep_v2_grant_authority,
        )
        spoof_empty_user = self.api.publish_activity_event(
            extension_id="ext_acct_only_r6",
            extension_token=tok_acct_only,
            domain="game",
            phase="start",
            session_id="spoof-empty-u",
            user_id="",
            window_id="private:qq:victim-user",
            role_id="victim-role",
        )
        self.assertFalse(spoof_empty_user["ok"], "account-only grant with empty user_id MUST NOT inject victim window_id")
        self.assertEqual(spoof_empty_user["error"], "account_not_authorized")

        spoof_other_win = self.api.publish_activity_event(
            extension_id="ext_acct_only_r6",
            extension_token=tok_acct_only,
            domain="game",
            phase="start",
            session_id="spoof-other-w",
            user_id="user-A",
            window_id="private:qq:victim-user",
        )
        self.assertFalse(spoof_other_win["ok"], "account-only grant MUST NOT inject ungranted window_id")
        self.assertEqual(spoof_other_win["error"], "account_not_authorized")

        # Legitimate publish with matching user_id (and no ungranted window_id) succeeds
        ok_acct_pub = self.api.publish_activity_event(
            extension_id="ext_acct_only_r6",
            extension_token=tok_acct_only,
            domain="game",
            phase="start",
            session_id="legit-user-a",
            user_id="user-A",
        )
        self.assertTrue(ok_acct_pub["ok"], ok_acct_pub)

        # 2a. Strictly read-only Non-Star extension (role_activities.read only) CANNOT publish activity mutations
        tok_ro_ns = self.api.register_extension(
            "ext_ro_nonstar_r6",
            capabilities=("role_activities.read",),
            authorized_accounts=("user-A",),
            authorized_windows=("win-A",),
            host_grant_authority=self.controller._cep_v2_grant_authority,
        )
        ro_ns_res = self.api.publish_activity_event(
            extension_id="ext_ro_nonstar_r6",
            extension_token=tok_ro_ns,
            domain="game",
            phase="start",
            session_id="ro-ns-1",
            user_id="user-A",
            window_id="win-A",
        )
        self.assertFalse(ro_ns_res["ok"], "read-only Non-Star extension MUST NOT publish activity mutations")
        self.assertEqual(ro_ns_res["error"], "capability_denied")

        # Even if entry declared write cap, a host_grant restricted to role_activities.read MUST reject!
        tok_ro_grant = self.api.register_extension(
            "ext_ro_grant_r6",
            capabilities=(EXTENSION_CAPABILITY_ACTIVITY_LEASE, "role_activities.read"),
            authorized_accounts=("user-A",),
            authorized_windows=("win-A",),
            host_grant_authority=self.controller._cep_v2_grant_authority,
        )
        with self.api.extension_bus.extensions._lock:
            self.api.extension_bus.extensions._host_grants["ext_ro_grant_r6"] = ExtensionAccountGrant(
                extension_id="ext_ro_grant_r6",
                authorized_accounts=frozenset({"user-A"}),
                authorized_roles=frozenset(),
                authorized_windows=frozenset({"win-A"}),
                granted_capabilities=frozenset({"role_activities.read"}),
                granted_at=time.time(),
            )
        ro_grant_res = self.api.publish_activity_event(
            extension_id="ext_ro_grant_r6",
            extension_token=tok_ro_grant,
            domain="game",
            phase="start",
            session_id="ro-grant-1",
            user_id="user-A",
            window_id="win-A",
        )
        self.assertFalse(ro_grant_res["ok"], "read-only host_grant MUST NOT publish activity mutations")
        self.assertEqual(ro_grant_res["error"], "capability_denied")

        # 2b. Star plugin granted ONLY role_activities.read on the window CANNOT publish activity mutations
        ro_star_plug = object()
        self._register_star("ext_ro_star_r6", ro_star_plug, activated=True)
        tok_ro_star = self.api.register_extension(
            "ext_ro_star_r6",
            plugin=ro_star_plug,
            capabilities=("role_activities.read", EXTENSION_CAPABILITY_AFTERGLOW_RECORD),
        )
        grant_ro = self._grant_window("ext_ro_star_r6", tok_ro_star, "role_activities.read")
        ro_star_res = self.api.publish_activity_event(
            extension_id="ext_ro_star_r6",
            extension_token=tok_ro_star,
            domain="game",
            phase="start",
            session_id="ro-star-1",
            window_id=grant_ro["window_id"],
            role_id=grant_ro["role_id"],
            user_id=grant_ro["user_id"],
        )
        self.assertFalse(ro_star_res["ok"], "Star plugin with only role_activities.read window grant MUST NOT publish")
        self.assertEqual(ro_star_res["error"], "capability_denied")

        # Granting afterglow.record on the window allows the Star plugin to publish cleanly!
        grant_rw = self._grant_window("ext_ro_star_r6", tok_ro_star, EXTENSION_CAPABILITY_AFTERGLOW_RECORD)
        rw_star_res = self.api.publish_activity_event(
            extension_id="ext_ro_star_r6",
            extension_token=tok_ro_star,
            domain="game",
            phase="start",
            session_id="rw-star-1",
            window_id=grant_rw["window_id"],
            role_id=grant_rw["role_id"],
            user_id=grant_rw["user_id"],
        )
        self.assertTrue(rw_star_res["ok"], rw_star_res)
        ended = await self.api.apublish_activity_event(
            extension_id="ext_ro_star_r6", extension_token=tok_ro_star,
            domain="game", phase="end", session_id="rw-star-1",
            user_id=grant_rw["user_id"], role_id=grant_rw["role_id"],
        )
        self.assertTrue(ended["ok"], ended)
        self.assertEqual(self.api.activity_events.list_active_activities(window_id=grant_rw["window_id"]), [])

        # 3. Reloaded Star registering contributions/panels/services BEFORE register_extension() keeps fresh resources!
        old_star = object()
        self._register_star("ext_reload_order_r6", old_star, activated=True)
        tok_old = self.api.register_extension("ext_reload_order_r6", plugin=old_star)
        self.assertTrue(self.api.register_contribution(
            "ext_reload_order_r6",
            extension_token=tok_old,
            slot="maintenance",
            section_id="stale_old_sec",
            title="旧实例配置",
            fields=[{"key": "old_flag", "type": "bool", "label": "旧开关"}],
        )["ok"])

        # Host swaps Star to new_star; new_star registers fresh contribution + panel + service BEFORE register_extension!
        new_star = object()
        self._register_star("ext_reload_order_r6", new_star, activated=True)
        self.assertTrue(self.api.register_contribution(
            "ext_reload_order_r6",
            plugin=new_star,
            slot="laya_center",
            section_id="fresh_new_sec",
            title="新实例配置",
            fields=[{"key": "new_flag", "type": "bool", "label": "新开关", "default": True}],
        )["ok"])
        self.api.register_capability_panel(
            "fresh_panel_r6",
            plugin_id="ext_reload_order_r6",
            plugin=new_star,
            slot="understanding.web",
            title="Fresh Panel",
        )
        self.api.register_service_provider(
            "web.fetch_article",
            "fresh_svc_r6",
            plugin_id="ext_reload_order_r6",
            plugin=new_star,
            handler=lambda _req: {"ok": True},
        )
        tok_new = self.api.register_extension("ext_reload_order_r6", plugin=new_star)
        self.assertNotEqual(tok_new, tok_old)
        # Old plugin's stale contribution is purged, while new_star's fresh contribution/panel/service SURVIVE!
        self.assertEqual(
            [c["section_id"] for c in self.api.list_contributions("maintenance") if c["extension_id"] == "ext_reload_order_r6"],
            [],
        )
        self.assertEqual(
            [c["section_id"] for c in self.api.list_contributions("laya_center") if c["extension_id"] == "ext_reload_order_r6"],
            ["fresh_new_sec"],
        )
        self.assertTrue(any(p["panel_id"] == "fresh_panel_r6" for p in self.api.list_capability_panels()))
        self.assertTrue(any(s["provider_id"] == "fresh_svc_r6" for s in self.api.list_service_providers("web.fetch_article")))

    async def test_reserved_builtin_ids_strict_write_cap_disable_and_token_rotation(self):
        """Verify reserved built-in source IDs, write-capability enforcement, disable guards, and token rotation:
        1) Reserved built-in host source IDs ('together', 'game', 'host', 'companion', 'companion_host')
           cannot be registered by external callers without host_grant_authority;
        2) Zero-capability extensions (capabilities=()) CANNOT publish unscoped or scoped activity mutations;
        3) Disabled extensions (even holding a contribution_token) CANNOT publish activity events or receive
           host-published own-ID events on existing subscriptions;
        4) Rotating extension_token immediately revokes existing subscribe_activity_events subscriptions."""
        # 1. Reserved built-in host IDs cannot be squatted without host_grant_authority!
        for reserved_id in ("together", "game", "host", "companion", "companion_host", "Together"):
            with self.assertRaises(PermissionError, msg=f"reserved id {reserved_id!r} must be rejected"):
                self.api.register_extension(reserved_id)

        # 2. Zero-capability extension (capabilities=()) MUST be rejected for both unscoped & scoped publish!
        tok_zero = self.api.register_extension(
            "ext_zero_cap_r7",
            capabilities=(),
            authorized_accounts=("user-r7",),
            authorized_windows=("win-r7",),
            host_grant_authority=self.controller._cep_v2_grant_authority,
        )
        zero_unscoped = self.api.publish_activity_event(
            extension_id="ext_zero_cap_r7",
            extension_token=tok_zero,
            domain="game",
            phase="start",
            session_id="zero-unscoped-1",
        )
        self.assertFalse(zero_unscoped["ok"], "zero-cap extension MUST NOT publish unscoped activity events")
        self.assertEqual(zero_unscoped["error"], "capability_denied")

        zero_scoped = self.api.publish_activity_event(
            extension_id="ext_zero_cap_r7",
            extension_token=tok_zero,
            domain="game",
            phase="start",
            session_id="zero-scoped-1",
            user_id="user-r7",
            window_id="win-r7",
        )
        self.assertFalse(zero_scoped["ok"], "zero-cap extension MUST NOT publish scoped activity events")
        self.assertEqual(zero_scoped["error"], "capability_denied")

        # 3. Disabled extension with contribution_token CANNOT publish AND stops receiving own-ID events!
        tok_dis = self.api.register_extension(
            "ext_disable_r7",
            capabilities=(EXTENSION_CAPABILITY_ACTIVITY_LEASE, "role_activities.read"),
            authorized_accounts=("user-r7",),
            authorized_windows=("win-r7",),
            host_grant_authority=self.controller._cep_v2_grant_authority,
        )
        reg_c = self.api.register_contribution(
            "ext_disable_r7",
            extension_token=tok_dis,
            slot="maintenance",
            section_id="sec_dis",
            title="禁用校验",
            fields=[{"key": "on", "type": "bool", "label": "开关", "default": True}],
        )
        self.assertTrue(reg_c["ok"], reg_c)
        contrib_tok = reg_c["contribution_token"]

        dis_seen: list[dict] = []
        self.api.subscribe_activity_events(
            lambda ev: dis_seen.append(dict(ev)),
            extension_id="ext_disable_r7",
            extension_token=tok_dis,
        )
        self.api.set_extension_enabled("ext_disable_r7", False, extension_token=tok_dis)

        # Cannot publish via old extension_token OR via contribution_token while disabled!
        for cred in (tok_dis, contrib_tok):
            pub_dis = self.api.publish_activity_event(
                extension_id="ext_disable_r7",
                extension_token=cred,
                domain="game",
                phase="start",
                session_id="dis-bypass-1",
            )
            self.assertFalse(pub_dis["ok"], "disabled extension MUST NOT publish activity events")
            self.assertEqual(pub_dis["error"], "extension_disabled")

        # Host-published own-ID event MUST NOT reach disabled extension's existing subscription!
        self.api.publish_activity_event(
            extension_id="ext_disable_r7",
            domain="game",
            phase="start",
            session_id="host-own-while-disabled",
            host_grant_authority=self.controller._cep_v2_grant_authority,
        )
        self.assertEqual(dis_seen, [], "disabled extension subscription MUST NOT receive own-ID events")

        # 4. Rotating extension_token immediately revokes existing subscribe_activity_events subscriptions!
        tok_rot1 = self.api.register_extension(
            "ext_rotate_r7",
            capabilities=(EXTENSION_CAPABILITY_ACTIVITY_LEASE, "role_activities.read"),
            authorized_accounts=("user-r7",),
            authorized_windows=("win-r7",),
            host_grant_authority=self.controller._cep_v2_grant_authority,
        )
        old_sub_seen: list[dict] = []
        self.api.subscribe_activity_events(
            lambda ev: old_sub_seen.append(dict(ev)),
            extension_id="ext_rotate_r7",
            extension_token=tok_rot1,
        )
        # Rotate token by re-registering with existing token
        tok_rot2 = self.api.register_extension(
            "ext_rotate_r7",
            capabilities=(EXTENSION_CAPABILITY_ACTIVITY_LEASE, "role_activities.read"),
            extension_token=tok_rot1,
        )
        self.assertNotEqual(tok_rot2, tok_rot1)

        # Publish both own-ID and cross-extension event -> old subscription MUST receive 0 events!
        pub_own_after = self.api.publish_activity_event(
            extension_id="ext_rotate_r7",
            extension_token=tok_rot2,
            domain="game",
            phase="start",
            session_id="after-rotation-own",
            user_id="user-r7",
            window_id="win-r7",
        )
        self.assertTrue(pub_own_after["ok"], pub_own_after)
        pub_cross_after = self.api.publish_activity_event(
            extension_id="together",
            domain="music",
            phase="start",
            session_id="after-rotation-cross",
            user_id="user-r7",
            window_id="win-r7",
            host_grant_authority=self.controller._cep_v2_grant_authority,
        )
        self.assertTrue(pub_cross_after["ok"], pub_cross_after)
        self.assertEqual(old_sub_seen, [], "rotating extension_token MUST immediately revoke old activity subscriptions")

        # New subscription using tok_rot2 receives events cleanly!
        new_sub_seen: list[dict] = []
        self.api.subscribe_activity_events(
            lambda ev: new_sub_seen.append(dict(ev)),
            extension_id="ext_rotate_r7",
            extension_token=tok_rot2,
        )
        pub_update_after = self.api.publish_activity_event(
            extension_id="ext_rotate_r7",
            extension_token=tok_rot2,
            domain="game",
            phase="update",
            session_id="after-rotation-own",
            user_id="user-r7",
            window_id="win-r7",
        )
        self.assertTrue(pub_update_after["ok"], pub_update_after)
        self.assertEqual(len(new_sub_seen), 1)

    async def test_unauthenticated_v1_tokens_cannot_spoof_extension_ownership(self):
        """Unauthenticated CEP v1 registrations (subscribe_event, context_provider, rollback_extras,
        mobile_action, media_resolver, mobile_game_provider, gateway_extension, ui_card) claiming
        owner_extension_id='victim_ext' MUST NEVER grant ownership to mutate settings, poison
        diagnostics, hijack register_extension, or wipe panels/services/contributions via unregister_extension."""
        victim_plug = object()
        self._register_star("victim_ext_r8", victim_plug, activated=True)
        victim_cfg = {"safe": True}
        reg_v = self.api.register_contribution(
            "victim_ext_r8",
            plugin=victim_plug,
            slot="laya_center",
            section_id="sec_victim",
            title="受保护扩展配置",
            fields=[{"key": "safe", "type": "bool", "label": "安全开关", "default": True}],
            get_values=lambda: dict(victim_cfg),
            patch_values=lambda p: (victim_cfg.update(p), {"ok": True, "values": dict(victim_cfg)})[1],
        )
        self.assertTrue(reg_v["ok"], reg_v)
        panel_tok = self.api.register_capability_panel(
            "victim_panel_r8",
            plugin_id="victim_ext_r8",
            plugin=victim_plug,
            slot="understanding.web",
            title="Victim Panel",
        )
        self.assertTrue(panel_tok)

        # Attacker mints unauthenticated CEP v1 tokens claiming owner_extension_id="victim_ext_r8"
        spoofed_tokens = [
            self.api.subscribe_event("custom.ev.r8", lambda _p: None, owner_extension_id="victim_ext_r8"),
            self.api.register_context_provider("spoof_ctx_r8", get_context=lambda _c: "", owner_extension_id="victim_ext_r8"),
            self.api.register_rollback_extras("spoof_rb_r8", keys=("spoof_rb_r8.k",), owner_extension_id="victim_ext_r8"),
            self.api.register_mobile_action("spoof_ns_r8", "act", handler=lambda _r: {}, owner_extension_id="victim_ext_r8"),
            self.api.register_media_resolver("spoof_med_r8", resolve=lambda _u: None, owner_extension_id="victim_ext_r8"),
        ]
        for forged_tok in spoofed_tokens:
            patch_attempt = self.api.patch_contribution_values(
                "victim_ext_r8",
                "laya_center",
                "sec_victim",
                {"safe": False},
                extension_token=forged_tok,
            )
            self.assertFalse(patch_attempt["ok"], f"v1 token {forged_tok} must NOT patch victim contribution")
            self.assertEqual(patch_attempt["error"], "extension_credential_mismatch")
            self.assertTrue(victim_cfg["safe"])

            with self.assertRaises(PermissionError, msg=f"v1 token {forged_tok} must NOT poison diagnostics"):
                self.api.record_extension_diagnostic(
                    "victim_ext_r8",
                    status="error",
                    code="forged",
                    message_zh="伪造故障",
                    extension_token=forged_tok,
                )

            with self.assertRaises(PermissionError, msg=f"v1 token {forged_tok} must NOT hijack register_extension"):
                self.api.register_extension("victim_ext_r8", extension_token=forged_tok)

            with self.assertRaises(PermissionError, msg=f"v1 token {forged_tok} must NOT wipe victim resources"):
                self.api.unregister_extension("victim_ext_r8", extension_token=forged_tok)

        # Victim's contribution, settings, diagnostics, and panel remain 100% intact!
        self.assertTrue(victim_cfg["safe"])
        self.assertEqual(len([c for c in self.api.list_contributions("laya_center") if c["extension_id"] == "victim_ext_r8"]), 1)
        self.assertEqual(len([p for p in self.api.list_capability_panels() if p["panel_id"] == "victim_panel_r8"]), 1)
        self.assertEqual(self.api.get_extension_diagnostics_summary("victim_ext_r8")["extensions"][0]["status"], "ready")

        # Legitimate victim panel token / contribution token / plugin STILL work cleanly!
        legit_patch = self.api.patch_contribution_values(
            "victim_ext_r8",
            "laya_center",
            "sec_victim",
            {"safe": False},
            extension_token=reg_v["contribution_token"],
        )
        self.assertTrue(legit_patch["ok"], legit_patch)
        self.assertFalse(victim_cfg["safe"])
        self.assertTrue(self.api.unregister_extension("victim_ext_r8", extension_token=panel_tok))
        self.assertEqual([p for p in self.api.list_capability_panels() if p["panel_id"] == "victim_panel_r8"], [])

    async def test_disabled_extension_contribution_cleanup_and_non_ascii_token_safety(self):
        """Disabled/deactivated extensions can still unregister their own contributions during teardown,
        and non-ASCII extension tokens or IDs never trigger hmac.compare_digest TypeError."""
        # 1. Disabled Non-Star extension cleanly unregisters its contribution using extension_token
        ext_tok = self.api.register_extension("ext_disabled_cleanup")
        reg_ns = self.api.register_contribution(
            "ext_disabled_cleanup",
            extension_token=ext_tok,
            slot="laya_center",
            section_id="sec_disabled",
            title="停用清理测试",
            fields=[{"key": "flag", "type": "bool", "label": "开关", "default": True}],
            get_values=lambda: {"flag": True},
        )
        self.assertTrue(reg_ns["ok"], reg_ns)
        self.assertTrue(self.api.set_extension_enabled("ext_disabled_cleanup", False, extension_token=ext_tok))
        # Wrong token is still rejected
        with self.assertRaises(PermissionError):
            self.api.unregister_contribution("ext_disabled_cleanup", extension_token="wrong-tok")
        # Owner extension_token succeeds even while disabled
        unreg_ns = self.api.unregister_contribution("ext_disabled_cleanup", extension_token=ext_tok)
        self.assertTrue(unreg_ns["ok"], unreg_ns)
        self.assertEqual(unreg_ns["removed_contributions"], 1)
        self.assertEqual(
            [c for c in self.api.list_contributions("laya_center") if c["extension_id"] == "ext_disabled_cleanup"],
            [],
        )

        # 2. Deactivated Star plugin (activated=False during terminate()) cleans up via token or plugin ref
        star_plug = object()
        rogue_plug = object()
        star_meta = self._register_star("ext_star_term_cleanup", star_plug, activated=True)
        star_tok = self.api.register_extension(
            "ext_star_term_cleanup",
            plugin_id="ext_star_term_cleanup",
            plugin=star_plug,
            capabilities=("role_activities.read",),
        )
        reg_s1 = self.api.register_contribution(
            "ext_star_term_cleanup",
            extension_token=star_tok,
            slot="laya_center",
            section_id="sec_tok",
            title="凭证清理",
            fields=[{"key": "a", "type": "bool", "label": "甲", "default": True}],
            get_values=lambda: {"a": True},
        )
        reg_s2 = self.api.register_contribution(
            "ext_star_term_cleanup",
            extension_token=star_tok,
            slot="maintenance",
            section_id="sec_plug",
            title="插件实例清理",
            fields=[{"key": "b", "type": "bool", "label": "乙", "default": True}],
            get_values=lambda: {"b": True},
        )
        self.assertTrue(reg_s1["ok"] and reg_s2["ok"])
        star_meta.activated = False
        # Rogue plugin is still rejected during deactivation
        with self.assertRaises(PermissionError):
            self.api.unregister_contribution("ext_star_term_cleanup", slot="laya_center", plugin=rogue_plug)
        # Deactivated owner succeeds with extension_token AND with plugin instance
        unreg_s1 = self.api.unregister_contribution(
            "ext_star_term_cleanup", slot="laya_center", extension_token=star_tok
        )
        self.assertTrue(unreg_s1["ok"] and unreg_s1["removed_contributions"] == 1, unreg_s1)
        unreg_s2 = self.api.unregister_contribution(
            "ext_star_term_cleanup", slot="maintenance", plugin=star_plug
        )
        self.assertTrue(unreg_s2["ok"] and unreg_s2["removed_contributions"] == 1, unreg_s2)

        # 3. Non-ASCII token_or_id / extension_token NEVER raises TypeError across auth/cleanup/activity APIs
        star_meta.activated = True
        self.assertFalse(self.api.unregister_extension("中文扩展"))
        with self.assertRaises(PermissionError):
            self.api.unregister_extension("ext_star_term_cleanup", extension_token="中文凭证")
        with self.assertRaises(PermissionError):
            self.api.set_extension_enabled("ext_star_term_cleanup", False, extension_token="🔑非ASCII令牌")
        with self.assertRaises(PermissionError):
            self.api.register_extension("ext_star_term_cleanup", extension_token="中文凭证")
        # Active activity listing with valid plugin + non-ASCII extension_token must not raise TypeError
        self.api.publish_activity_event(
            {
                "extension_id": "ext_star_term_cleanup",
                "domain": "custom",
                "phase": "start",
                "session_id": "sess-nonascii",
                "user_id": self.target.target_id,
                "role_id": "role-alpha",
                "window_id": "win-nonascii",
            },
            host_grant_authority=self.controller._cep_v2_grant_authority,
        )
        active_list = self.api.list_active_activities(
            extension_id="ext_star_term_cleanup",
            plugin=star_plug,
            extension_token="中文凭证",
        )
        self.assertEqual(active_list, [])
        self.assertTrue(self.api.unregister_extension("ext_star_term_cleanup", extension_token=star_tok))
