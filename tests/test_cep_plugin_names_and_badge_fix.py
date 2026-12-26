"""Regression tests for dynamic StarMetadata plugin naming, phantom needs_review
badge eradication, and low-risk activity_lease.manage decoupling.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch

from . import astrbot_data_root  # noqa: F401
from .test_cep_v1_and_game_compat_and_v2_security import NOW, _make_api, _make_private_context
from astrbot_host.extension_access import (
    WINDOW_CAPABILITIES,
    ServiceGrants,
    WindowGrants,
    _resolve_plugin_metadata,
)
from astrbot_host.extension_bus import EXTENSION_CAPABILITY_ACTIVITY_LEASE
from astrbot_host.integration_api import IntegrationWebAPI
from astrbot_host.multi_settings import PrivateTarget
from companion_v2.execution.models import TaskContext, encode
from companion_v2.storage.runtime import StorageRuntime


def _json_request(method: str, *, username: str = "admin", query=None, body=None):
    raw = json.dumps(body).encode("utf-8") if body is not None else b""

    async def _body():
        return raw

    class _Query(dict):
        def getlist(self, key):
            val = self.get(key)
            return [] if val is None else [val]

    return NS(
        method=method,
        username=username,
        query=_Query(query or {}),
        body=_body,
    )


class CepPluginNamesAndBadgeFixTests(IsolatedAsyncioTestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.runtime = StorageRuntime.open(data_root=Path(folder.name), installation_id="inst-sec")
        self.addCleanup(self.runtime.close)

        self.target = PrivateTarget("win-1", "qq-main", "win-1", "bot-1", "solo-user")
        ctx = _make_private_context("solo-user", account_id="win-1", key_suffix="win-1")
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
        self.selection = {"target_id": "win-1", "role_id": "role-alpha", "bot_id": "bot-1"}
        self.addCleanup(self.api.close_extensions)

    def _register_star(
        self,
        plugin_id: str,
        plugin: object,
        *,
        activated: bool = True,
        display_name=None,
        desc=None,
        short_desc=None,
    ):
        meta = NS(
            name=plugin_id,
            root_dir_name=plugin_id,
            activated=activated,
            star_cls=plugin,
            display_name=display_name,
            desc=desc,
            short_desc=short_desc,
        )
        self.stars[plugin_id] = meta
        return meta

    def test_resolve_plugin_metadata_dynamic_extraction_and_fail_safety(self):
        plugin = object()
        self._register_star(
            "example.dynamic_map",
            plugin,
            display_name="  动态地图插件\n副标题忽略  ",
            short_desc="",
            desc="\n   第一行简介：支持 3D 地球、室内房间、天气同步、日程同频与跨扩展足迹联动，\x07超长描述文本超过八十个字符时会被干净截断以保证移动端选择器卡片单行排版整齐绝不撑爆布局。   \n第二行详细说明不应出现在摘要中",
        )
        resolved = _resolve_plugin_metadata(self.controller, "example.dynamic_map")
        self.assertEqual(resolved["display_name"], "动态地图插件")
        self.assertTrue(resolved["description"].startswith("第一行简介：支持 3D 地球"))
        self.assertNotIn("第二行", resolved["description"])
        self.assertNotIn("\x07", resolved["description"])
        self.assertLessEqual(len(resolved["description"]), 80)
        self.assertTrue(resolved["description"].endswith("…"))

        # short_desc takes precedence over desc when non-empty
        self._register_star(
            "example.short_desc_plugin",
            object(),
            display_name="短摘要插件",
            short_desc="精简短简介",
            desc="较长的完整描述",
        )
        resolved_short = _resolve_plugin_metadata(self.controller, "example.short_desc_plugin")
        self.assertEqual(resolved_short, {"display_name": "短摘要插件", "description": "精简短简介"})

        # Fail-safe across missing/broken stubs, mismatched names, and non-string attributes
        self.assertEqual(_resolve_plugin_metadata(None, "example.dynamic_map"), {"display_name": "", "description": ""})
        self.assertEqual(_resolve_plugin_metadata(NS(), "example.dynamic_map"), {"display_name": "", "description": ""})
        self.assertEqual(_resolve_plugin_metadata(self.controller, ""), {"display_name": "", "description": ""})
        self.assertEqual(_resolve_plugin_metadata(self.controller, "unknown.plugin"), {"display_name": "", "description": ""})

        broken_ctrl = NS(context=NS(get_registered_star=lambda _id: (_ for _ in ()).throw(RuntimeError("boom"))))
        self.assertEqual(_resolve_plugin_metadata(broken_ctrl, "example.dynamic_map"), {"display_name": "", "description": ""})

        bad_meta_ctrl = NS(context=NS(get_registered_star=lambda _id: NS(name="other.id", display_name="错名", desc="错描述")))
        self.assertEqual(_resolve_plugin_metadata(bad_meta_ctrl, "example.dynamic_map"), {"display_name": "", "description": ""})

        non_str_ctrl = NS(context=NS(get_registered_star=lambda _id: NS(name="example.bad_types", display_name=123, desc=object())))
        self.assertEqual(_resolve_plugin_metadata(non_str_ctrl, "example.bad_types"), {"display_name": "", "description": ""})

    async def test_window_grants_display_name_priority_chain_and_description(self):
        p_explicit = object()
        p_star = object()
        p_saved = object()
        p_fallback = object()

        self._register_star("example.explicit", p_explicit, display_name="星图名-被覆盖", desc="显式名插件简介")
        self._register_star("example.star_only", p_star, display_name="动态中文星图名", desc="自动读取 StarMetadata 简介\n第二行")
        self._register_star("example.saved_only", p_saved, display_name=None, desc="仅已存名称简介")
        self._register_star("example.id_fallback", p_fallback, display_name="", desc="")

        # Pre-seed saved grant row for example.saved_only to verify tier 3 (saved.display_name)
        from astrbot_host.extension_access import _key

        with self.runtime.transaction() as conn:
            conn.execute(
                "INSERT INTO runtime_metadata(key,value) VALUES(?,?)",
                (
                    _key("example.saved_only", self.selection),
                    encode({
                        "selection": self.selection,
                        "identity": "stale-window",
                        "plugin_id": "example.saved_only",
                        "display_name": "历史保存中文名",
                        "capabilities": ["role_context.read"],
                        "version": "v0",
                        "grant_source": "manual",
                    }),
                ),
            )

        self.api.register_extension(
            "example.explicit", plugin_id="example.explicit", plugin=p_explicit,
            display_name="显式传入名", capabilities=("role_context.read",),
        )
        self.api.register_extension(
            "example.star_only", plugin_id="example.star_only", plugin=p_star,
            capabilities=("role_context.read",),
        )
        self.api.register_extension(
            "example.saved_only", plugin_id="example.saved_only", plugin=p_saved,
            capabilities=("role_context.read",),
        )
        self.api.register_extension(
            "example.id_fallback", plugin_id="example.id_fallback", plugin=p_fallback,
            capabilities=("role_context.read",),
        )

        # Verify over HTTP GET /integration/permissions as well
        view = IntegrationWebAPI(self.controller)
        req = _json_request("GET", query=self.selection)
        with patch("astrbot_host.integration_api.request", req):
            with patch("astrbot_host.integration_api.authorize_dashboard_request"):
                resp = await view.permissions()
        self.assertEqual(resp["status"], "ok", resp)
        by_id = {row["extension_id"]: row for row in resp["data"]["extensions"]}

        self.assertEqual(by_id["example.explicit"]["display_name"], "显式传入名")
        self.assertEqual(by_id["example.explicit"]["description"], "显式名插件简介")
        self.assertEqual(by_id["example.star_only"]["display_name"], "动态中文星图名")
        self.assertEqual(by_id["example.star_only"]["description"], "自动读取 StarMetadata 简介")
        self.assertEqual(by_id["example.saved_only"]["display_name"], "历史保存中文名")
        self.assertEqual(by_id["example.saved_only"]["description"], "仅已存名称简介")
        self.assertEqual(by_id["example.id_fallback"]["display_name"], "example.id_fallback")
        self.assertEqual(by_id["example.id_fallback"]["description"], "")

        # Saving example.star_only persists resolved StarMetadata.display_name so disconnect preserves it
        grants = WindowGrants(self.api)
        dash = grants.dashboard(self.selection)
        star_row = next(r for r in dash["extensions"] if r["extension_id"] == "example.star_only")
        grants.update(
            self.selection,
            extension_id="example.star_only",
            capabilities=["role_context.read"],
            context_key=dash["context_key"],
            edit_token=star_row["edit_token"],
        )
        # Simulate plugin disconnected and metadata gone -> saved.display_name preserves Chinese name
        self.stars["example.star_only"].activated = False
        self.stars["example.star_only"].display_name = None
        dash_after = grants.dashboard(self.selection)
        disconnected_row = next(r for r in dash_after["extensions"] if r["extension_id"] == "example.star_only")
        self.assertFalse(disconnected_row["connected"])
        self.assertEqual(disconnected_row["display_name"], "动态中文星图名")

    async def test_service_provider_registry_and_grants_priority_chain_and_description(self):
        p_explicit = object()
        p_star = object()
        p_saved = object()
        p_fallback = object()

        self._register_star("example.svc_explicit", p_explicit, display_name="星图服务名", desc="显式服务简介")
        self._register_star("example.svc_star", p_star, display_name="网页正文抓取", desc="通用正文提取与去噪\n多行说明")
        self._register_star("example.svc_saved", p_saved, display_name=None, desc="已存服务简介")
        self._register_star("example.svc_fallback", p_fallback, display_name="", desc="")

        dummy_handler = lambda req: {"ok": True, "status": "full", "title": "T", "content": "C"}

        self.api.register_service_provider(
            "web.fetch_article", "prov.explicit",
            plugin_id="example.svc_explicit", plugin=p_explicit,
            display_name="显式服务名", handler=dummy_handler, priority=80,
        )
        self.api.register_service_provider(
            "web.fetch_article", "prov.star",
            plugin_id="example.svc_star", plugin=p_star,
            display_name="", handler=dummy_handler, priority=70,
        )
        self.api.register_service_provider(
            "audio.transcribe", "prov.saved",
            plugin_id="example.svc_saved", plugin=p_saved,
            display_name="", handler=lambda req: {"ok": True, "transcript": "hi"}, priority=60,
        )
        self.api.register_service_provider(
            "audio.transcribe", "prov.fallback",
            plugin_id="example.svc_fallback", plugin=p_fallback,
            display_name="", handler=lambda req: {"ok": True, "transcript": "hi"}, priority=50,
        )

        # Seed saved service display_name for prov.saved
        from astrbot_host.extension_access import _service_key

        with self.runtime.transaction() as conn:
            conn.execute(
                "INSERT INTO runtime_metadata(key,value) VALUES(?,?)",
                (
                    _service_key("audio.transcribe", "prov.saved"),
                    encode({
                        "service_type": "audio.transcribe",
                        "provider_id": "prov.saved",
                        "plugin_id": "example.svc_saved",
                        "display_name": "已存语音服务名",
                        "enabled": True,
                        "version": "s1",
                    }),
                ),
            )

        # 1. Direct ServiceProviderRegistry.list_providers() resolves explicit -> StarMetadata -> plugin_id
        raw_providers = {p["provider_id"]: p for p in self.api.extension_bus.service_providers.list_providers()}
        self.assertEqual(raw_providers["prov.explicit"]["display_name"], "显式服务名")
        self.assertEqual(raw_providers["prov.explicit"]["description"], "显式服务简介")
        self.assertEqual(raw_providers["prov.star"]["display_name"], "网页正文抓取")
        self.assertEqual(raw_providers["prov.star"]["description"], "通用正文提取与去噪")
        self.assertEqual(raw_providers["prov.fallback"]["display_name"], "example.svc_fallback")
        self.assertEqual(raw_providers["prov.fallback"]["description"], "")

        # 2. Active entry itself carries resolved StarMetadata display_name
        star_entry = self.api.extension_bus.service_providers.get_entry("web.fetch_article", "prov.star")
        self.assertEqual(star_entry.display_name, "网页正文抓取")

        # 3. ServiceGrants.list_services() and HTTP POST /integration/services enforce all 4 priority tiers
        grants = ServiceGrants(self.api)
        listed = {s["provider_id"]: s for s in grants.list_services()}
        self.assertEqual(listed["prov.explicit"]["display_name"], "显式服务名")
        self.assertEqual(listed["prov.star"]["display_name"], "网页正文抓取")
        self.assertEqual(listed["prov.star"]["description"], "通用正文提取与去噪")
        self.assertEqual(listed["prov.saved"]["display_name"], "已存语音服务名")
        self.assertEqual(listed["prov.saved"]["description"], "已存服务简介")
        self.assertEqual(listed["prov.fallback"]["display_name"], "example.svc_fallback")
        self.assertEqual(listed["prov.fallback"]["description"], "")

        # HTTP /integration/services toggle preserves resolved name & description
        view = IntegrationWebAPI(self.controller)
        req = _json_request("POST", body={
            "service_type": "web.fetch_article",
            "provider_id": "prov.star",
            "enabled": False,
        })
        with patch("astrbot_host.integration_api.request", req):
            with patch("astrbot_host.integration_api.authorize_dashboard_request"):
                svc_resp = await view.services()
        self.assertEqual(svc_resp["status"], "ok", svc_resp)
        self.assertEqual(svc_resp["data"]["service"]["display_name"], "网页正文抓取")
        self.assertEqual(svc_resp["data"]["service"]["description"], "通用正文提取与去噪")
        self.assertFalse(svc_resp["data"]["service"]["enabled"])

    def test_phantom_needs_review_and_pending_count_eradicated(self):
        browser_plugin = object()
        map_plugin = object()
        self._register_star(
            "example.browser_tool", browser_plugin,
            display_name="浏览器助手", desc="协作浏览网页并报告忙碌租约",
        )
        self._register_star(
            "example.world_map", map_plugin,
            display_name="陪伴地图", desc="通用世界与房间联动",
        )

        # Register tool-only plugin declaring ONLY activity_lease.manage (zero WINDOW_CAPABILITIES)
        self.api.register_extension(
            "example.browser_tool",
            plugin_id="example.browser_tool",
            plugin=browser_plugin,
            display_name="浏览器助手",
            capabilities=(EXTENSION_CAPABILITY_ACTIVITY_LEASE,),
        )
        grants = WindowGrants(self.api)
        dash = grants.dashboard(self.selection)
        # Pure non-window extension MUST NOT appear with 15 all-disabled switches or trigger pending_count=1!
        self.assertEqual(dash["extensions"], [])
        self.assertEqual(dash["pending_count"], 0)

        # Direct _entry_view check also confirms needs_review is False when requested == []
        entry = self.api.extension_bus.extensions.get("example.browser_tool")
        view = grants._entry_view("example.browser_tool", dash["context_key"], entry, {})
        self.assertEqual(view["requested"], [])
        self.assertFalse(view["needs_review"])

        # Add a real window extension -> pending_count == 1 (only the window extension!)
        self.api.register_extension(
            "example.world_map",
            plugin_id="example.world_map",
            plugin=map_plugin,
            capabilities=("role_identity.read", "role_context.read"),
        )
        dash2 = grants.dashboard(self.selection)
        self.assertEqual([item["extension_id"] for item in dash2["extensions"]], ["example.world_map"])
        self.assertEqual(dash2["pending_count"], 1)
        self.assertTrue(dash2["extensions"][0]["needs_review"])
        self.assertEqual(dash2["extensions"][0]["display_name"], "陪伴地图")

        # After manually approving world_map -> pending_count drops cleanly to 0 (browser_tool never pollutes it)
        dash3 = grants.update(
            self.selection,
            extension_id="example.world_map",
            capabilities=["role_identity.read", "role_context.read"],
            context_key=dash2["context_key"],
            edit_token=dash2["extensions"][0]["edit_token"],
        )
        self.assertEqual(dash3["pending_count"], 0)
        self.assertFalse(dash3["extensions"][0]["needs_review"])

        # Historical edge case: if a plugin previously held saved WINDOW_CAPABILITIES and later drops
        # all WINDOW_CAPABILITIES, it remains visible so the user can revoke it, with needs_review=False.
        from astrbot_host.extension_access import _key

        with self.runtime.transaction() as conn:
            conn.execute(
                "INSERT INTO runtime_metadata(key,value) VALUES(?,?)",
                (
                    _key("example.browser_tool", self.selection),
                    encode({
                        "selection": self.selection,
                        "identity": dash3["context_key"],
                        "plugin_id": "example.browser_tool",
                        "display_name": "浏览器助手",
                        "capabilities": ["role_context.read"],
                        "version": "legacy-v1",
                        "grant_source": "manual",
                    }),
                ),
            )
        dash4 = grants.dashboard(self.selection)
        browser_row = next(r for r in dash4["extensions"] if r["extension_id"] == "example.browser_tool")
        self.assertEqual(browser_row["requested"], [])
        self.assertEqual(browser_row["granted"], ["role_context.read"])
        self.assertFalse(browser_row["needs_review"])
        self.assertEqual(dash4["pending_count"], 0)

    def test_activity_lease_decoupled_full_lifecycle_without_window_grant(self):
        browser_plugin = object()
        self._register_star("example.browser_tool", browser_plugin, display_name="浏览器助手")
        token = self.api.register_extension(
            "example.browser_tool",
            plugin_id="example.browser_tool",
            plugin=browser_plugin,
            display_name="浏览器助手",
            capabilities=(EXTENSION_CAPABILITY_ACTIVITY_LEASE,),
        )

        # Never appears in WindowGrants review
        dash = WindowGrants(self.api).dashboard(self.selection)
        self.assertEqual(dash["extensions"], [])
        self.assertEqual(dash["pending_count"], 0)

        # 1. get_extension_target with explicit user_id returns minimal lease-only receipt (zero private attrs)
        target = self.api.get_extension_target(
            extension_id="example.browser_tool",
            extension_token=token,
            user_id="solo-user",
        )
        self.assertTrue(target["ok"], target)
        self.assertEqual(target["user_id"], "solo-user")
        self.assertEqual(target["role_id"], "role-alpha")
        self.assertEqual(target["capabilities"], [EXTENSION_CAPABILITY_ACTIVITY_LEASE])
        self.assertEqual(target["authorization_version"], "")
        for sensitive_key in ("persona_id", "session_id", "owner_bot_id"):
            self.assertNotIn(sensitive_key, target)

        # 2. begin -> busy -> heartbeat -> active_activity_leases -> end -> not busy
        t0 = 1_700_000_000.0
        began = self.api.begin_activity_lease(
            "browser-session-1",
            extension_id="example.browser_tool",
            extension_token=token,
            user_id=target["user_id"],
            account_id=target["account_id"],
            role_id=target["role_id"],
            window_id=target["window_id"],
            source_plugin="example.browser_tool",
            kind="browser_assist",
            label="正在协作操作浏览器",
            ttl_seconds=240,
            now=t0,
        )
        self.assertTrue(began["ok"], began)
        self.assertTrue(self.api.extension_bus.is_external_busy(user_id="solo-user", role_id="role-alpha", now=t0 + 10))

        hb = self.api.heartbeat_activity_lease(
            "browser-session-1",
            extension_id="example.browser_tool",
            extension_token=token,
            ttl_seconds=300,
            user_id=target["user_id"],
            account_id=target["account_id"],
            role_id=target["role_id"],
            window_id=target["window_id"],
            now=t0 + 60,
        )
        self.assertTrue(hb["ok"], hb)
        self.assertEqual(hb["heartbeat_count"], 1)

        # Heartbeat without optional target args also works for owner
        hb2 = self.api.heartbeat_activity_lease(
            "browser-session-1",
            extension_id="example.browser_tool",
            extension_token=token,
            now=t0 + 120,
        )
        self.assertTrue(hb2["ok"], hb2)
        self.assertEqual(hb2["heartbeat_count"], 2)

        active = self.api.active_activity_leases(
            extension_id="example.browser_tool",
            extension_token=token,
            user_id="solo-user",
            now=t0 + 125,
        )
        self.assertEqual(len(active), 1)
        self.assertEqual(active[0]["lease_id"], "browser-session-1")

        ended = self.api.end_activity_lease(
            "browser-session-1",
            extension_id="example.browser_tool",
            extension_token=token,
            outcome="completed",
            summary="浏览器协作结束",
            user_id=target["user_id"],
            account_id=target["account_id"],
            role_id=target["role_id"],
            window_id=target["window_id"],
            now=t0 + 130,
        )
        self.assertTrue(ended["ok"], ended)
        self.assertTrue(ended["ended"])
        self.assertFalse(self.api.extension_bus.is_external_busy(user_id="solo-user", role_id="role-alpha", now=t0 + 135))

    async def test_activity_lease_decoupling_enforces_security_boundaries_and_hybrid_plugins(self):
        plugin_a = object()
        plugin_b = object()
        hybrid_plugin = object()
        self._register_star("example.tool_a", plugin_a, display_name="工具A")
        self._register_star("example.tool_b", plugin_b, display_name="工具B")
        self._register_star("example.hybrid", hybrid_plugin, display_name="混合插件")

        tok_a = self.api.register_extension(
            "example.tool_a", plugin_id="example.tool_a", plugin=plugin_a,
            capabilities=(EXTENSION_CAPABILITY_ACTIVITY_LEASE,),
        )
        tok_b = self.api.register_extension(
            "example.tool_b", plugin_id="example.tool_b", plugin=plugin_b,
            capabilities=(EXTENSION_CAPABILITY_ACTIVITY_LEASE,),
        )
        tok_h = self.api.register_extension(
            "example.hybrid", plugin_id="example.hybrid", plugin=hybrid_plugin,
            capabilities=(EXTENSION_CAPABILITY_ACTIVITY_LEASE, "external_state.write"),
        )

        # 1. Omitting user_id/account_id/window_id MUST fail closed (no user enumeration)
        self.assertEqual(
            self.api.get_extension_target(extension_id="example.tool_a", extension_token=tok_a)["reason"],
            "account_not_authorized",
        )
        self.assertEqual(
            self.api.begin_activity_lease(
                "l-no-user", extension_id="example.tool_a", extension_token=tok_a,
                kind="browser_assist", label="无目标",
            )["reason"],
            "target_not_found",
        )

        # 2. Ghost user / ghost role rejected fail-closed
        self.assertEqual(
            self.api.get_extension_target(
                extension_id="example.tool_a", extension_token=tok_a, user_id="ghost-user",
            )["reason"],
            "target_not_found",
        )
        self.assertEqual(
            self.api.begin_activity_lease(
                "l-ghost-role", extension_id="example.tool_a", extension_token=tok_a,
                user_id="solo-user", role_id="ghost-role", kind="browser_assist", label="错角色",
            )["reason"],
            "role_not_found",
        )

        # 3. Cross-plugin lease hijack & source_plugin spoofing rejected; active_activity_leases isolated
        t0 = 1_700_001_000.0
        self.assertEqual(
            self.api.begin_activity_lease(
                "l-spoof", extension_id="example.tool_a", extension_token=tok_a,
                user_id="solo-user", source_plugin="example.tool_b",
                kind="browser_assist", label="伪装来源", now=t0,
            )["reason"],
            "account_not_authorized",
        )
        ok_a = self.api.begin_activity_lease(
            "lease-a", extension_id="example.tool_a", extension_token=tok_a,
            user_id="solo-user", kind="browser_assist", label="工具A工作中", now=t0,
        )
        self.assertTrue(ok_a["ok"], ok_a)
        self.assertEqual(
            self.api.heartbeat_activity_lease("lease-a", extension_id="example.tool_b", extension_token=tok_b, now=t0 + 5)["reason"],
            "account_not_authorized",
        )
        self.assertEqual(
            self.api.end_activity_lease("lease-a", extension_id="example.tool_b", extension_token=tok_b, now=t0 + 5)["reason"],
            "account_not_authorized",
        )
        # Tool B cannot inspect Tool A's active leases
        self.assertEqual(
            self.api.active_activity_leases(
                extension_id="example.tool_b", extension_token=tok_b, user_id="solo-user", now=t0 + 5,
            ),
            [],
        )
        self.assertEqual(
            self.api.active_activity_leases(
                extension_id="example.tool_b", extension_token=tok_b, user_id="solo-user",
                source_plugin="example.tool_a", now=t0 + 5,
            ),
            [],
        )

        # 4. Deactivating Star immediately revokes activity_lease access
        self.stars["example.tool_a"].activated = False
        self.assertEqual(
            self.api.heartbeat_activity_lease("lease-a", extension_id="example.tool_a", extension_token=tok_a, now=t0 + 10)["reason"],
            "unregistered_extension",
        )
        self.assertEqual(
            self.api.end_activity_lease("lease-a", extension_id="example.tool_a", extension_token=tok_a, now=t0 + 10)["reason"],
            "unregistered_extension",
        )
        self.assertEqual(
            self.api.get_extension_target(
                extension_id="example.tool_a", extension_token=tok_a, user_id="solo-user",
            )["reason"],
            "unregistered_extension",
        )

        # 5. Hybrid plugin: WindowGrants tracks ONLY WINDOW_CAPABILITIES, private writes remain blocked
        #    until explicit user approval, while activity_lease.manage works before & after approval.
        grants = WindowGrants(self.api)
        dash = grants.dashboard(self.selection)
        self.assertEqual([item["extension_id"] for item in dash["extensions"]], ["example.hybrid"])
        hybrid_view = dash["extensions"][0]
        self.assertEqual(hybrid_view["requested"], ["external_state.write"])
        self.assertNotIn(EXTENSION_CAPABILITY_ACTIVITY_LEASE, WINDOW_CAPABILITIES)
        self.assertTrue(hybrid_view["needs_review"])
        self.assertEqual(dash["pending_count"], 1)

        # Before window grant: external_state.write blocked, activity_lease works
        self.assertEqual(
            self.api.put_external_state(
                "world.scene", "s1", {"summary": "blocked"},
                extension_id="example.hybrid", extension_token=tok_h, user_id="solo-user",
            )["reason"],
            "account_not_authorized",
        )
        lease_h = self.api.begin_activity_lease(
            "lease-hybrid", extension_id="example.hybrid", extension_token=tok_h,
            user_id="solo-user", kind="coop", label="混合插件租约", now=t0 + 15,
        )
        self.assertTrue(lease_h["ok"], lease_h)

        # After approving external_state.write: full receipt carries BOTH capabilities
        grants.update(
            self.selection,
            extension_id="example.hybrid",
            capabilities=["external_state.write"],
            context_key=dash["context_key"],
            edit_token=hybrid_view["edit_token"],
        )
        full_target = self.api.get_extension_target(
            extension_id="example.hybrid", extension_token=tok_h, user_id="solo-user",
        )
        self.assertTrue(full_target["ok"], full_target)
        self.assertTrue(full_target["authorization_version"])
        self.assertEqual(
            full_target["capabilities"],
            [EXTENSION_CAPABILITY_ACTIVITY_LEASE, "external_state.write"],
        )

    def test_activity_lease_works_on_multi_window_same_user_and_bindings_host(self):
        # 1. Multi-window host with two targets for the same user_id
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        runtime = StorageRuntime.open(data_root=Path(folder.name), installation_id="inst-sec")
        self.addCleanup(runtime.close)
        targets = {
            k: PrivateTarget(k, "qq-main", k, "bot-1", "shared-user")
            for k in ("t1", "t2")
        }
        ctxs = {
            k: TaskContext(
                _make_private_context("shared-user", account_id=k, key_suffix=k).actor,
                _make_private_context("shared-user", account_id=k, key_suffix=k).role_binding,
                _make_private_context("shared-user", account_id=k, key_suffix=k).audience,
            )
            for k in ("t1", "t2")
        }
        app = NS(runtime=runtime, tasks=NS(now=lambda: NOW))
        app.private_account_link_active_binding = lambda m: {
            "ok": True,
            "target_id": m["account_id"],
            "scope_key": ctxs[m["account_id"]].scope.key,
            "role_id": ctxs[m["account_id"]].role_binding.role.subject_id,
            "owner_bot_id": m["account_id"],
            "role_binding_revision": ctxs[m["account_id"]].role_binding.revision,
            "session_id": f"qq-main:FriendMessage:{ctxs[m['account_id']].scope.session_id}",
        }
        ctrl, host, api = _make_api(
            session=NS(application=app),
            settings=NS(
                all_targets=tuple(targets.values()),
                personas=(NS(role_id="role-alpha", bot_id="bot-1", persona_id="persona-a"),),
            ),
        )
        ctrl.runtime = runtime
        ctrl.authority = NS(target=targets.__getitem__, context=lambda k, _: ctxs[k])
        plugin = object()
        host.get_registered_star = lambda name: (
            NS(name="example.browser_mw", activated=True, star_cls=plugin, display_name="多窗口浏览器")
            if name == "example.browser_mw" else None
        )
        self.addCleanup(api.close_extensions)
        tok = api.register_extension(
            "example.browser_mw", plugin_id="example.browser_mw", plugin=plugin,
            capabilities=(EXTENSION_CAPABILITY_ACTIVITY_LEASE,),
        )
        tgt = api.get_extension_target(extension_id="example.browser_mw", extension_token=tok, user_id="shared-user")
        self.assertTrue(tgt["ok"], tgt)
        self.assertEqual(tgt["user_id"], "shared-user")
        self.assertEqual(tgt["window_id"], "")  # Does not guess one arbitrary window among two
        res = api.begin_activity_lease(
            "mw-lease", extension_id="example.browser_mw", extension_token=tok,
            user_id=tgt["user_id"], role_id=tgt["role_id"],
            kind="browser_assist", label="多窗口协作", now=1_700_002_000.0,
        )
        self.assertTrue(res["ok"], res)
        self.assertTrue(api.extension_bus.is_external_busy(user_id="shared-user", now=1_700_002_005.0))

        # 2. Single-profile bindings host (no controller.authority)
        priv_ctx = _make_private_context("single-u", role_id="role-solo")
        app_single = NS(state_maintenance=NS(bindings={priv_ctx.key: (priv_ctx, "R")}))
        _ctrl_s, host_s, api_s = _make_api(session=NS(application=app_single))
        plugin_s = object()
        host_s.get_registered_star = lambda name: (
            NS(name="example.browser_single", activated=True, star_cls=plugin_s)
            if name == "example.browser_single" else None
        )
        self.addCleanup(api_s.close_extensions)
        tok_s = api_s.register_extension(
            "example.browser_single", plugin_id="example.browser_single", plugin=plugin_s,
            capabilities=(EXTENSION_CAPABILITY_ACTIVITY_LEASE,),
        )
        res_s = api_s.begin_activity_lease(
            "single-lease", extension_id="example.browser_single", extension_token=tok_s,
            user_id="single-u", kind="browser_assist", label="单配置协作", now=1_700_003_000.0,
        )
        self.assertTrue(res_s["ok"], res_s)
        self.assertTrue(api_s.extension_bus.is_external_busy(user_id="single-u", role_id="role-solo", now=1_700_003_005.0))

        # 3. Empty host (0 configured private targets) MUST fail closed
        _ctrl_e, host_e, api_e = _make_api(
            session=NS(application=NS(runtime=runtime, tasks=NS(now=lambda: NOW))),
            settings=NS(all_targets=(), personas=()),
        )
        _ctrl_e.runtime = runtime
        _ctrl_e.authority = NS(target=lambda k: (_ for _ in ()).throw(KeyError(k)), context=lambda k, _: (_ for _ in ()).throw(KeyError(k)))
        plugin_e = object()
        host_e.get_registered_star = lambda name: (
            NS(name="example.browser_empty", activated=True, star_cls=plugin_e)
            if name == "example.browser_empty" else None
        )
        self.addCleanup(api_e.close_extensions)
        tok_e = api_e.register_extension(
            "example.browser_empty", plugin_id="example.browser_empty", plugin=plugin_e,
            capabilities=(EXTENSION_CAPABILITY_ACTIVITY_LEASE,),
        )
        self.assertEqual(
            api_e.begin_activity_lease(
                "empty-lease", extension_id="example.browser_empty", extension_token=tok_e,
                user_id="solo-user", kind="browser_assist", label="空宿主", now=1_700_003_010.0,
            )["reason"],
            "target_not_found",
        )
        self.assertEqual(
            api_e.active_activity_leases(
                extension_id="example.browser_empty", extension_token=tok_e, scope="group",
            ),
            [],
        )
