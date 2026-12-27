"""Comprehensive tests for CEP v2 capability panels, service providers, ServiceGrants,
ready-hook broadcast, Dashboard admin routes, and all 4 generic runtime consumers.
"""

from __future__ import annotations

import asyncio
import base64
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch

from . import astrbot_data_root  # noqa: F401
from .test_cep_v1_and_game_compat_and_v2_security import NOW, _make_api, _make_private_context
from astrbot_host.extension_access import ServiceGrants, WindowGrants
from astrbot_host.extension_bus import (
    ALLOWED_CAPABILITY_SLOTS,
    ALLOWED_SERVICE_TYPES,
    CAPABILITY_PANEL_PROTOCOL_VERSION,
    SERVICE_ARTICLE_MAX_CHARS,
    SERVICE_AUDIO_TRANSCRIBE_MAX_CHARS,
    SERVICE_PROVIDER_MAX_TIMEOUT_SECONDS,
    SERVICE_PROVIDER_PROTOCOL_VERSION,
)
from astrbot_host.integration_api import IntegrationWebAPI
from astrbot_host.integration_registry import UnifiedCompanionExtensionAPI
from astrbot_host.multi_settings import PrivateTarget
from astrbot_host.native_extensions.reality.mobile_gateway import MobileGatewayMixin
from astrbot_host.native_extensions.together.speech_methods import TogetherSpeechMethods
from astrbot_host.web_read_material import build_cep_web_article_fetcher, read_page
from companion_v2.execution.models import TaskContext
from companion_v2.proactive.news_events import NewsContactEvents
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


class CepV2CapabilityAndServiceProtocolTests(IsolatedAsyncioTestCase):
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

    async def test_o1_empty_short_circuit_and_capabilities_matrix(self):
        caps = self.api.capabilities()
        self.assertEqual(caps["protocols"]["capability_panels"], CAPABILITY_PANEL_PROTOCOL_VERSION)
        self.assertEqual(caps["protocols"]["service_providers"], SERVICE_PROVIDER_PROTOCOL_VERSION)
        self.assertEqual(set(caps["capability_panel_slots"]), ALLOWED_CAPABILITY_SLOTS)
        self.assertEqual(set(caps["service_provider_types"]), ALLOWED_SERVICE_TYPES)
        window_methods = ("register_extension", "get_extension_target")
        self.assertTrue(set(window_methods).issubset(caps["cep_v2_primitives"]))
        self.assertTrue(self.api.negotiate_cep(client_versions=("cep.v2",), required_primitives=window_methods)["ok"])
        for prim in (
            "register_capability_panel",
            "unregister_capability_panel",
            "register_service_provider",
            "unregister_service_provider",
            "invoke_service_provider",
            "cep_ready_hook",
        ):
            self.assertIn(prim, caps["cep_v2_primitives"])

        neg = self.api.negotiate_cep(
            client_versions=("cep.v2",),
            required_primitives=("register_capability_panel", "register_service_provider", "cep_ready_hook"),
        )
        self.assertTrue(neg["ok"], neg)

        # Empty O(1) short-circuits across registries and HTTP route
        self.assertEqual(self.api.list_capability_panels(), [])
        self.assertEqual(await self.api.collect_capability_panels(), [])
        self.assertEqual(self.api.list_service_providers(), [])
        self.assertIsNone(await self.api.invoke_service_provider("web.fetch_article", {"url": "https://example.org"}))
        self.assertIsNone(await self.api.invoke_service_provider("audio.transcribe", {"audio_bytes": b"abc"}))

        view = IntegrationWebAPI(self.controller)
        req = _json_request("GET")
        with patch("astrbot_host.integration_api.request", req):
            with patch("astrbot_host.integration_api.authorize_dashboard_request"):
                resp = await view.panels()
        self.assertEqual(resp["status"], "ok")
        self.assertEqual(resp["data"], {"ok": True, "panels": [], "services": []})

    async def test_panel_schema_slot_secret_and_plugin_active_validation(self):
        plugin = object()
        self._register_star("example.web_reader", plugin, activated=True)

        # Anti-spoofing: wrong plugin instance or inactive star rejected
        with self.assertRaises(PermissionError):
            self.api.register_capability_panel(
                "example.web_reader.spoof",
                plugin_id="example.web_reader",
                plugin=object(),
                slot="understanding.web",
                title="Spoofed",
            )
        inactive_plugin = object()
        self._register_star("example.inactive", inactive_plugin, activated=False)
        with self.assertRaises(PermissionError):
            self.api.register_capability_panel(
                "example.inactive.panel",
                plugin_id="example.inactive",
                plugin=inactive_plugin,
                slot="understanding.web",
                title="Inactive",
            )

        # Invalid slot, secondary_slots > 2, duplicate primary slot, title > 48, subtitle > 120, disallowed icon
        with self.assertRaises(ValueError):
            self.api.register_capability_panel(
                "example.bad_slot", plugin_id="example.web_reader", plugin=plugin,
                slot="unknown.slot", title="Bad Slot",
            )
        with self.assertRaises(ValueError):
            self.api.register_capability_panel(
                "example.too_many_sec", plugin_id="example.web_reader", plugin=plugin,
                slot="understanding.web",
                secondary_slots=("models.search", "models.voice", "perception.external"),
                title="Too Many",
            )
        with self.assertRaises(ValueError):
            self.api.register_capability_panel(
                "example.dup_sec", plugin_id="example.web_reader", plugin=plugin,
                slot="understanding.web", secondary_slots=("understanding.web",), title="Dup",
            )
        with self.assertRaises(ValueError):
            self.api.register_capability_panel(
                "example.long_title", plugin_id="example.web_reader", plugin=plugin,
                slot="understanding.web", title="T" * 49,
            )
        with self.assertRaises(ValueError):
            self.api.register_capability_panel(
                "example.long_sub", plugin_id="example.web_reader", plugin=plugin,
                slot="understanding.web", title="OK", subtitle="S" * 121,
            )
        with self.assertRaises(ValueError):
            self.api.register_capability_panel(
                "example.bad_icon", plugin_id="example.web_reader", plugin=plugin,
                slot="understanding.web", title="OK", icon="javascript:alert(1)",
            )

        # Disallowed setting types & forbidden secret/high-risk field names
        with self.assertRaises(ValueError):
            self.api.register_capability_panel(
                "example.bad_type", plugin_id="example.web_reader", plugin=plugin,
                slot="understanding.web", title="OK",
                settings_schema=[{"key": "mode", "type": "secret", "label": "Secret"}],
            )
        for bad_key in (
            "api_key", "secret_value", "password", "auth_token", "cookie_jar",
            "binary_path", "proxy_url", "admin_only", "enable_evaluate", "enable_upload",
            "allowed_users", "user_whitelist",
        ):
            with self.assertRaises(ValueError, msg=f"expected rejection for {bad_key}"):
                self.api.register_capability_panel(
                    f"example.bad.{bad_key}", plugin_id="example.web_reader", plugin=plugin,
                    slot="understanding.web", title="OK",
                    settings_schema=[{"key": bad_key, "type": "bool", "label": "Bad"}],
                )

        # > 4 actions rejected
        with self.assertRaises(ValueError):
            self.api.register_capability_panel(
                "example.too_many_actions", plugin_id="example.web_reader", plugin=plugin,
                slot="understanding.web", title="OK",
                actions=[{"id": f"act_{i}", "label": f"Act {i}"} for i in range(5)],
            )

    async def test_panel_status_sanitization_cache_timeout_and_hijack_protection(self):
        plugin_a = object()
        plugin_b = object()
        self._register_star("example.web_reader", plugin_a, activated=True)
        self._register_star("example.action_tool", plugin_b, activated=True)

        status_calls = 0

        def get_status():
            nonlocal status_calls
            status_calls += 1
            return {
                "state": "ready",
                "state_label": "运行正常",
                "summary": "直连 http://alice:s3cr3t@proxy.local:7890 token sk-1234567890abcdef",
                "version": "1.2.3",
                "api_key": "sk-must-be-stripped",
                "metrics": [
                    {"label": "缓存目录", "value": r"C:\Users\Alice\secret.db", "detail": "/home/alice/.config/key.json"},
                ],
                "badges": [{"label": "安全沙箱", "tone": "ok"}],
                "warnings": ["读取 /etc/shadow 失败"],
                "values": {
                    "enabled": True,
                    "timeout_sec": 15,
                    "secret_leak": "must-not-appear",
                    "undeclared_key": "drop-me",
                },
            }

        tok = self.api.register_capability_panel(
            "example.web_reader.main",
            plugin_id="example.web_reader",
            plugin=plugin_a,
            slot="understanding.web",
            secondary_slots=("models.search",),
            title="示例网页阅读器",
            subtitle="通用正文抓取",
            icon="globe",
            priority=60,
            get_status=get_status,
            settings_schema=[
                {"key": "enabled", "type": "bool", "label": "启用", "default": True},
                {"key": "timeout_sec", "type": "int", "label": "超时", "min": 5, "max": 60, "default": 15},
                {"key": "engine_label", "type": "text_readonly", "label": "引擎", "default": "default"},
            ],
        )
        self.assertTrue(tok.startswith("panel:"))

        # Another active plugin cannot hijack the same panel_id
        with self.assertRaises(PermissionError):
            self.api.register_capability_panel(
                "example.web_reader.main",
                plugin_id="example.action_tool",
                plugin=plugin_b,
                slot="action.capabilities",
                title="Hijack",
            )

        # Register a second slow panel to verify 1.5s timeout isolation
        async def slow_status():
            await asyncio.sleep(3.0)
            return {"state": "ready"}

        self.api.register_capability_panel(
            "example.action_tool.slow",
            plugin_id="example.action_tool",
            plugin=plugin_b,
            slot="action.capabilities",
            title="示例慢速工具",
            icon="compass",
            get_status=slow_status,
        )

        # Primary slot filtering & secret/path sanitization
        web_panels = await self.api.collect_capability_panels("understanding.web")
        self.assertEqual(len(web_panels), 1)
        panel = web_panels[0]
        dumped = json.dumps(panel, ensure_ascii=False)
        for leaked in ("s3cr3t", "sk-1234567890abcdef", "sk-must-be-stripped", "Alice", "/home/alice", "/etc/shadow", "must-not-appear", "undeclared_key"):
            self.assertNotIn(leaked, dumped)
        self.assertIn("[redacted]", panel["summary"])
        self.assertIn("[local-path]", panel["metrics"][0]["value"])
        self.assertIn("[local-path]", panel["metrics"][0]["detail"])
        self.assertEqual(panel["values"], {"enabled": True, "timeout_sec": 15, "engine_label": "default"})
        self.assertTrue(panel["revision"])

        # Secondary slot match returns the panel
        search_panels = await self.api.collect_capability_panels("models.search")
        self.assertEqual(len(search_panels), 1)
        self.assertEqual(search_panels[0]["panel_id"], "example.web_reader.main")
        # 3s TTL cache prevented a second get_status invocation
        self.assertEqual(status_calls, 1)

        # force_refresh bypasses cache
        await self.api.collect_capability_panels("understanding.web", force_refresh=True)
        self.assertEqual(status_calls, 2)

        # Timeout isolation: slow panel degrades without failing healthy panel
        all_panels = await self.api.extension_bus.capability_panels.collect_panels(
            status_timeout_seconds=0.1,
            force_refresh=True,
        )
        by_id = {p["panel_id"]: p for p in all_panels}
        self.assertEqual(by_id["example.web_reader.main"]["state"], "ready")
        self.assertEqual(by_id["example.action_tool.slow"]["state"], "degraded")
        self.assertTrue(by_id["example.action_tool.slow"]["warnings"])

        # Unregister removes panel cleanly
        self.assertTrue(self.api.unregister_capability_panel(tok))
        self.assertEqual(await self.api.collect_capability_panels("understanding.web"), [])

    async def test_notify_cep_ready_load_order_and_hot_reload(self):
        events: list[str] = []

        class SyncPlugin:
            def on_companion_cep_ready(self, api):
                events.append(f"sync:{id(api)}")
                api.register_capability_panel(
                    "example.sync.panel",
                    plugin_id="example.sync",
                    plugin=self,
                    slot="understanding.image",
                    title="Sync Panel",
                    icon="image",
                )

        class AsyncPlugin:
            async def on_companion_cep_ready(self, api):
                await asyncio.sleep(0)
                events.append(f"async:{id(api)}")
                api.register_capability_panel(
                    "example.async.panel",
                    plugin_id="example.async",
                    plugin=self,
                    slot="perception.external",
                    title="Async Panel",
                    icon="radar",
                )

        class BrokenPlugin:
            def on_companion_cep_ready(self, api):
                raise RuntimeError("boom")

        class InactivePlugin:
            def on_companion_cep_ready(self, api):
                events.append("inactive-should-not-run")

        self._register_star("example.sync", SyncPlugin(), activated=True)
        self._register_star("example.broken", BrokenPlugin(), activated=True)
        self._register_star("example.async", AsyncPlugin(), activated=True)
        self._register_star("example.inactive", InactivePlugin(), activated=False)

        summary = await self.api.notify_cep_ready()
        self.assertEqual(summary, {"notified": 2, "failed": 1})
        self.assertEqual(len(self.api.list_capability_panels()), 2)
        self.assertFalse(any("inactive" in e for e in events))

        # Simulate hot-reload: old bus closed, new API claimed, notify_cep_ready re-mounts all stars
        self.api.close_extensions()
        api2 = UnifiedCompanionExtensionAPI(self.controller, claim=True)
        self.addCleanup(api2.close_extensions)
        summary2 = await api2.notify_cep_ready()
        self.assertEqual(summary2, {"notified": 2, "failed": 1})
        self.assertEqual(len(api2.list_capability_panels()), 2)

    async def test_service_grants_default_on_instant_revoke_persistence_and_display_name(self):
        plugin = object()
        self._register_star("example.web_reader", plugin, activated=True)

        async def fetch_handler(req):
            return {
                "ok": True,
                "status": "full",
                "title": "Example Title",
                "content": "Example body content",
                "final_url": req["url"],
            }

        self.api.register_service_provider(
            "web.fetch_article",
            "example.web_reader",
            plugin_id="example.web_reader",
            plugin=plugin,
            display_name="示例网页阅读器",
            handler=fetch_handler,
            priority=60,
        )

        # Option A: stateless utility service is enabled by default
        grants = ServiceGrants(self.api)
        self.assertTrue(grants.is_service_enabled("web.fetch_article", "example.web_reader"))
        res1 = await self.api.invoke_service_provider("web.fetch_article", {"url": "https://example.org/a"})
        self.assertIsNotNone(res1)
        self.assertTrue(res1["ok"])

        # Instant 1-click disable persists in SQLite runtime_metadata
        updated = grants.set_service_enabled("web.fetch_article", "example.web_reader", False)
        self.assertFalse(updated["enabled"])
        self.assertIsNone(await self.api.invoke_service_provider("web.fetch_article", {"url": "https://example.org/a"}))

        # Persistence check across fresh UnifiedCompanionExtensionAPI facade
        api_fresh = UnifiedCompanionExtensionAPI(self.controller, claim=False)
        self.assertFalse(ServiceGrants(api_fresh).is_service_enabled("web.fetch_article", "example.web_reader"))
        self.assertIsNone(await api_fresh.invoke_service_provider("web.fetch_article", {"url": "https://example.org/a"}))

        # Re-enable immediately restores invocation
        grants.set_service_enabled("web.fetch_article", "example.web_reader", True)
        res2 = await api_fresh.invoke_service_provider("web.fetch_article", {"url": "https://example.org/a"})
        self.assertIsNotNone(res2)
        self.assertTrue(res2["ok"])

        # WindowGrants remains strictly fail-closed and exposes display_name + services
        ext_plugin = object()
        self._register_star("example.action_tool", ext_plugin, activated=True)
        tok = self.api.register_extension(
            "example.action_tool",
            plugin_id="example.action_tool",
            display_name="示例行动工具",
            plugin=ext_plugin,
            capabilities=("external_state.write",),
        )
        self.assertEqual(
            self.api.get_extension_target(extension_id="example.action_tool", extension_token=tok)["reason"],
            "account_not_authorized",
        )
        dash = WindowGrants(self.api).dashboard({"target_id": "win-1", "role_id": "role-alpha", "bot_id": "bot-1"})
        ext_row = next(item for item in dash["extensions"] if item["extension_id"] == "example.action_tool")
        self.assertEqual(ext_row["display_name"], "示例行动工具")
        self.assertEqual(ext_row["granted"], [])
        self.assertTrue(ext_row["needs_review"])
        self.assertEqual(len(dash["services"]), 1)
        self.assertEqual(dash["services"][0]["display_name"], "示例网页阅读器")

    async def test_service_provider_priority_fallback_reentrancy_clipping_and_hard_stop(self):
        p_high = object()
        p_low = object()
        self._register_star("example.high", p_high, activated=True)
        self._register_star("example.low", p_low, activated=True)

        calls: list[str] = []
        mode = {"high": "blocked"}

        async def high_handler(req):
            calls.append("high")
            if mode["high"] == "blocked":
                return {"ok": False, "status": "blocked", "reason": "ssrf_blocked"}
            if mode["high"] == "challenge":
                return {"ok": False, "status": "challenge", "reason": "captcha_required"}
            if mode["high"] == "error":
                raise RuntimeError("transient_error")
            if mode["high"] == "reentrant":
                # Attempting recursive call to same service must not loop infinitely
                nested = await self.api.invoke_service_provider("web.fetch_article", {"url": req["url"]})
                return {"ok": True, "status": "full", "title": "Re", "content": f"nested={nested['provider_id'] if nested else 'none'}"}
            return {"ok": True, "status": "full", "title": "Huge", "content": "X" * (SERVICE_ARTICLE_MAX_CHARS + 5000)}

        async def low_handler(req):
            calls.append("low")
            return {"ok": True, "status": "full", "title": "Fallback", "content": "Fallback content"}

        self.api.register_service_provider(
            "web.fetch_article", "example.high", plugin_id="example.high", plugin=p_high,
            handler=high_handler, priority=80, timeout_seconds=99.0,  # clamped <= 25s
        )
        self.api.register_service_provider(
            "web.fetch_article", "example.low", plugin_id="example.low", plugin=p_low,
            handler=low_handler, priority=40,
        )
        # Verify timeout clamped <= 25s
        high_entry = self.api.extension_bus.service_providers.active_entries("web.fetch_article")[0]
        self.assertLessEqual(high_entry.timeout_seconds, SERVICE_PROVIDER_MAX_TIMEOUT_SECONDS)

        # Hard stop on blocked: NEVER falls back to low_handler
        res_blocked = await self.api.invoke_service_provider("web.fetch_article", {"url": "https://example.org/p"})
        self.assertEqual(res_blocked["status"], "blocked")
        self.assertFalse(res_blocked["ok"])
        self.assertEqual(calls, ["high"])

        # Hard stop on challenge: NEVER falls back to low_handler
        calls.clear()
        mode["high"] = "challenge"
        res_challenge = await self.api.invoke_service_provider("web.fetch_article", {"url": "https://example.org/c"})
        self.assertEqual(res_challenge["status"], "challenge")
        self.assertFalse(res_challenge["ok"])
        self.assertEqual(calls, ["high"])

        # Transient error falls back cleanly to lower priority provider
        calls.clear()
        mode["high"] = "error"
        res_fallback = await self.api.invoke_service_provider("web.fetch_article", {"url": "https://example.org/ok"})
        self.assertTrue(res_fallback["ok"])
        self.assertEqual(res_fallback["provider_id"], "example.low")
        self.assertEqual(calls, ["high", "low"])

        # Re-entrancy guard skips already-active high provider cleanly
        calls.clear()
        mode["high"] = "reentrant"
        res_re = await self.api.invoke_service_provider("web.fetch_article", {"url": "https://example.org/re"})
        self.assertTrue(res_re["ok"])
        self.assertEqual(res_re["content"], "nested=example.low")

        # Content clipping <= 24000
        mode["high"] = "huge"
        res_huge = await self.api.invoke_service_provider("web.fetch_article", {"url": "https://example.org/big"})
        self.assertEqual(len(res_huge["content"]), SERVICE_ARTICLE_MAX_CHARS)

        # Audio transcript clipping <= 8192
        p_voice = object()
        self._register_star("example.voice_stt", p_voice, activated=True)
        self.api.register_service_provider(
            "audio.transcribe", "example.voice_stt", plugin_id="example.voice_stt", plugin=p_voice,
            handler=lambda req: {"ok": True, "transcript": "音" * (SERVICE_AUDIO_TRANSCRIBE_MAX_CHARS + 500)},
            priority=60,
        )
        res_audio = await self.api.invoke_service_provider("audio.transcribe", {"audio_bytes": b"RIFF"})
        self.assertEqual(len(res_audio["transcript"]), SERVICE_AUDIO_TRANSCRIBE_MAX_CHARS)

    async def test_web_read_and_news_enrichment_consumers(self):
        plugin = object()
        self._register_star("example.web_reader", plugin, activated=True)
        behavior = {"mode": "full"}

        async def fetch_handler(req):
            if behavior["mode"] == "blocked":
                return {"ok": False, "status": "blocked", "reason": "policy_blocked"}
            if behavior["mode"] == "challenge":
                return {"ok": False, "status": "challenge", "reason": "anti_bot_gate"}
            if behavior["mode"] == "fail":
                return {"ok": False, "status": "error", "reason": "upstream_down"}
            return {
                "ok": True,
                "status": "full",
                "title": "示例文章标题",
                "content": "这是通过通用服务抓到的完整正文摘录。",
                "final_url": req["url"],
                "source_tier": "tier1",
                "from_cache": True,
            }

        self.api.register_service_provider(
            "web.fetch_article",
            "example.web_reader",
            plugin_id="example.web_reader",
            plugin=plugin,
            display_name="示例网页阅读器",
            handler=fetch_handler,
            priority=60,
        )
        cep_fetcher = build_cep_web_article_fetcher(self.controller)
        fallback_calls: list[str] = []

        async def deepseek_fallback(url):
            fallback_calls.append(url)
            return {"title": "回退标题", "content": "回退正文"}

        # 1. Full hit via CEP service
        page = await read_page(None, "https://8.8.8.8/story", fetch=deepseek_fallback, service_fetch=cep_fetcher)
        self.assertEqual(page["status"], "full")
        self.assertEqual(page["basis"], "cep_service")
        self.assertEqual(page["title"], "示例文章标题")
        self.assertTrue(page["from_cache"])
        self.assertEqual(fallback_calls, [])

        # 2. Hard-stop on blocked & challenge (neither local HTML nor fallback called!)
        behavior["mode"] = "blocked"
        page_blk = await read_page(None, "https://8.8.8.8/blocked", fetch=deepseek_fallback, service_fetch=cep_fetcher)
        self.assertEqual(page_blk["status"], "blocked")
        self.assertEqual(fallback_calls, [])

        behavior["mode"] = "challenge"
        page_chl = await read_page(None, "https://8.8.8.8/challenge", fetch=deepseek_fallback, service_fetch=cep_fetcher)
        self.assertEqual(page_chl["status"], "challenge")
        self.assertEqual(fallback_calls, [])

        # 3. Private URL blocked locally BEFORE service is invoked
        behavior["mode"] = "full"
        page_priv = await read_page(None, "http://127.0.0.1/secret", fetch=deepseek_fallback, service_fetch=cep_fetcher)
        self.assertEqual(page_priv["status"], "blocked")

        # 4. Disabled via ServiceGrants -> falls back seamlessly to local/DeepSeek
        ServiceGrants(self.api).set_service_enabled("web.fetch_article", "example.web_reader", False)

        class _BrokenSession:
            def get(self, *_a, **_kw):
                raise RuntimeError("local_failed")

        page_fb = await read_page(_BrokenSession(), "https://8.8.8.8/fb", fetch=deepseek_fallback, service_fetch=cep_fetcher)
        self.assertEqual(page_fb["status"], "full")
        self.assertEqual(page_fb["basis"], "deepseek_fetch")
        self.assertEqual(fallback_calls, ["https://8.8.8.8/fb"])

        # 5. NewsContactEvents._enrich_selected_article works across RSS ("host") & HotTrend ("hot") & Search!
        ServiceGrants(self.api).set_service_enabled("web.fetch_article", "example.web_reader", True)
        contacts_stub = NS(runtime=self.runtime, tasks=NS(now=lambda: NOW))
        news_events = NewsContactEvents(contacts_stub, port=None, article_fetcher=cep_fetcher)
        self.addCleanup(news_events.close)
        rss_port = NS(kind="host", source_label="示例 RSS")
        base_article = {
            "title": "原标题",
            "summary": "简短 RSS 摘要",
            "source": "示例 RSS",
            "url": "https://8.8.8.8/rss-item",
            "published_at": NOW.isoformat(),
        }
        enriched = await news_events._enrich_selected_article(rss_port, base_article)
        self.assertEqual(enriched["title"], "示例文章标题")
        self.assertIn("网页正文摘录：这是通过通用服务抓到的完整正文摘录。", enriched["summary"])
        self.assertIn("原摘要：简短 RSS 摘要", enriched["summary"])

        # Hard-stop on challenge in news enrichment (does NOT bypass to search port.fetch_article)
        behavior["mode"] = "challenge"
        port_calls: list[str] = []

        async def _port_fetch(url):
            port_calls.append(url)
            return {"title": "Bypassed", "content": "Should not run"}

        search_port = NS(kind="search", fetch_article=_port_fetch)
        not_bypassed = await news_events._enrich_selected_article(search_port, base_article)
        self.assertEqual(not_bypassed, base_article)
        self.assertEqual(port_calls, [])

        # Confirm multi_controller wires both deepseek_fetch and cep_article_fetcher
        multi_src = (Path(__file__).resolve().parents[1] / "astrbot_host" / "multi_controller.py").read_text(encoding="utf-8")
        self.assertIn("build_cep_web_article_fetcher(self)", multi_src)
        self.assertIn("fetch=deepseek_fetch", multi_src)
        self.assertIn("service_fetch=cep_article_fetcher", multi_src)

    async def test_audio_transcribe_mobile_moment_and_together_consumers(self):
        plugin = object()
        self._register_star("example.voice_stt", plugin, activated=True)

        async def stt_handler(req):
            return {
                "ok": True,
                "transcript": f"识别结果({req.get('purpose')})",
                "engine": "example_asr",
                "model": "v1",
            }

        self.api.register_service_provider(
            "audio.transcribe",
            "example.voice_stt",
            plugin_id="example.voice_stt",
            plugin=plugin,
            display_name="示例语音听觉",
            handler=stt_handler,
            priority=60,
        )

        # 1. Mobile moment transcription with AstrBot global STT disabled
        class DummyMobileGateway(MobileGatewayMixin):
            def __init__(self, host_ctx, host_api):
                self.context = host_ctx
                self._api = host_api

            def v2_host_api(self):
                return self._api

        self.host.get_using_stt_provider = lambda *_a, **_kw: None
        gw = DummyMobileGateway(self.host, self.api)
        audio_b64 = base64.b64encode(b"RIFF0000WAVE").decode("ascii")
        text = await gw._mobile_transcribe_moment_audio(audio_b64, "audio/wav")
        self.assertEqual(text, "识别结果(mobile_moment)")

        # 2. Together room STT fallback when global STT is off
        class DummyTogetherSpeech(TogetherSpeechMethods):
            def __init__(self, host_ctx, controller):
                self.context = host_ctx
                self.controller = controller
                self.stt_provider_id = ""

        speech = DummyTogetherSpeech(self.host, self.controller)
        provider = speech._get_stt_provider()
        self.assertIsNotNone(provider)
        self.assertEqual(provider.meta()["model"], "示例语音听觉")
        with TemporaryDirectory() as tmp:
            wav = Path(tmp) / "sample.wav"
            wav.write_bytes(b"RIFF0000WAVE")
            room_text = await provider.get_text(str(wav))
        self.assertEqual(room_text, "识别结果(together_call)")

        # 3. Disabling audio.transcribe via ServiceGrants immediately disables both consumers
        ServiceGrants(self.api).set_service_enabled("audio.transcribe", "example.voice_stt", False)
        self.assertEqual(await gw._mobile_transcribe_moment_audio(audio_b64, "audio/wav"), "")
        self.assertIsNone(speech._get_stt_provider())
        self.assertIsNone(speech._room_stt_provider(NS(native_v2=None)))

    async def test_dashboard_http_routes_end_to_end(self):
        plugin = object()
        self._register_star("example.web_reader", plugin, activated=True)
        state = {"enabled": True, "timeout_sec": 15, "mode": "balanced", "cleared": 0}

        def get_status():
            return {
                "state": "ready" if state["enabled"] else "disabled",
                "state_label": "已就绪" if state["enabled"] else "已关闭",
                "summary": f"已清理 {state['cleared']} 次",
                "version": "2.0.0",
                "metrics": [{"label": "超时", "value": f"{state['timeout_sec']}s"}],
                "badges": [{"label": "只读安全", "tone": "ok"}],
                "values": {
                    "enabled": state["enabled"],
                    "timeout_sec": state["timeout_sec"],
                    "mode": state["mode"],
                    "readonly_info": "v2",
                },
            }

        def update_settings(changes):
            state.update(changes)
            return {"ok": True, "message": "已保存设置"}

        def run_action(action_id):
            if action_id == "clear_cache":
                state["cleared"] += 1
                return {"ok": True, "message": "缓存已清空"}
            return {"ok": False, "message": "未知动作"}

        self.api.register_capability_panel(
            "example.web_reader.main",
            plugin_id="example.web_reader",
            plugin=plugin,
            slot="understanding.web",
            secondary_slots=("models.search",),
            title="示例网页阅读器",
            subtitle="通用正文抓取与缓存",
            icon="globe",
            priority=60,
            get_status=get_status,
            settings_schema=[
                {"key": "enabled", "type": "bool", "label": "启用", "default": True},
                {"key": "timeout_sec", "type": "int", "label": "超时", "min": 5, "max": 60, "default": 15},
                {"key": "mode", "type": "select", "label": "模式", "options": ["fast", "balanced"], "default": "balanced"},
                {"key": "readonly_info", "type": "text_readonly", "label": "版本", "default": "v2"},
            ],
            update_settings=update_settings,
            actions=[{"id": "clear_cache", "label": "清空缓存", "icon": "trash-2"}],
            run_action=run_action,
            service_types=("web.fetch_article",),
            config_route="/#/extension/plugins",
        )
        self.api.register_service_provider(
            "web.fetch_article",
            "example.web_reader",
            plugin_id="example.web_reader",
            plugin=plugin,
            display_name="示例网页阅读器",
            handler=lambda req: {"ok": True, "status": "full", "title": "T", "content": "C"},
            priority=60,
        )

        view = IntegrationWebAPI(self.controller)
        route_paths = {item[0] for item in view.routes()}
        self.assertIn("/astrbot_plugin_private_companion/integration/panels", route_paths)
        self.assertIn("/astrbot_plugin_private_companion/integration/panels/settings", route_paths)
        self.assertIn("/astrbot_plugin_private_companion/integration/panels/action", route_paths)
        self.assertIn("/astrbot_plugin_private_companion/integration/services", route_paths)

        # 1. GET /integration/panels?slot=understanding.web
        with patch("astrbot_host.integration_api.request", _json_request("GET", query={"slot": "understanding.web"})):
            with patch("astrbot_host.integration_api.authorize_dashboard_request"):
                resp = await view.panels()
        self.assertEqual(resp["status"], "ok")
        self.assertTrue(resp["data"]["ok"])
        self.assertEqual(len(resp["data"]["panels"]), 1)
        panel = resp["data"]["panels"][0]
        self.assertEqual(panel["panel_id"], "example.web_reader.main")
        self.assertEqual(len(panel["services"]), 1)
        self.assertTrue(panel["services"][0]["enabled"])
        rev = panel["revision"]

        # Invalid slot rejected fail-closed
        with patch("astrbot_host.integration_api.request", _json_request("GET", query={"slot": "invalid.slot"})):
            with patch("astrbot_host.integration_api.authorize_dashboard_request"):
                bad_slot = await view.panels()
        self.assertEqual(bad_slot["status"], "error")
        self.assertEqual(bad_slot["message"], "invalid_capability_slot")

        # 2. POST /integration/panels/settings (valid update)
        with patch(
            "astrbot_host.integration_api.request",
            _json_request("POST", body={"panel_id": "example.web_reader.main", "revision": rev, "changes": {"timeout_sec": 30, "mode": "fast"}}),
        ):
            with patch("astrbot_host.integration_api.authorize_dashboard_request"):
                saved = await view.panel_settings()
        self.assertEqual(saved["status"], "ok", saved)
        self.assertTrue(saved["data"]["ok"])
        self.assertEqual(saved["data"]["panel"]["values"]["timeout_sec"], 30)
        self.assertEqual(saved["data"]["panel"]["values"]["mode"], "fast")
        new_rev = saved["data"]["panel"]["revision"]
        self.assertNotEqual(new_rev, rev)

        # Stale revision fails with panel_revision_conflict
        with patch(
            "astrbot_host.integration_api.request",
            _json_request("POST", body={"panel_id": "example.web_reader.main", "revision": rev, "changes": {"timeout_sec": 20}}),
        ):
            with patch("astrbot_host.integration_api.authorize_dashboard_request"):
                conflict = await view.panel_settings()
        self.assertEqual(conflict["status"], "error")
        self.assertEqual(conflict["message"], "panel_revision_conflict")

        # Out-of-bounds / readonly / undeclared / secret keys rejected BEFORE calling update_settings
        for bad_changes in (
            {"timeout_sec": 999},
            {"timeout_sec": True},
            {"mode": "unknown_opt"},
            {"readonly_info": "tamper"},
            {"undeclared": 1},
            {"api_key": "steal"},
        ):
            with patch(
                "astrbot_host.integration_api.request",
                _json_request("POST", body={"panel_id": "example.web_reader.main", "revision": new_rev, "changes": bad_changes}),
            ):
                with patch("astrbot_host.integration_api.authorize_dashboard_request"):
                    rej = await view.panel_settings()
            self.assertEqual(rej["status"], "error", f"should fail for {bad_changes}")
            self.assertEqual(rej["message"], "invalid_panel_settings")

        # 3. POST /integration/panels/action
        with patch(
            "astrbot_host.integration_api.request",
            _json_request("POST", body={"panel_id": "example.web_reader.main", "action_id": "clear_cache"}),
        ):
            with patch("astrbot_host.integration_api.authorize_dashboard_request"):
                act = await view.panel_action()
        self.assertEqual(act["status"], "ok")
        self.assertTrue(act["data"]["ok"])
        self.assertEqual(act["data"]["message"], "缓存已清空")
        self.assertIn("已清理 1 次", act["data"]["panel"]["summary"])

        # Unknown action rejected
        with patch(
            "astrbot_host.integration_api.request",
            _json_request("POST", body={"panel_id": "example.web_reader.main", "action_id": "rm_rf"}),
        ):
            with patch("astrbot_host.integration_api.authorize_dashboard_request"):
                bad_act = await view.panel_action()
        self.assertEqual(bad_act["status"], "error")
        self.assertEqual(bad_act["message"], "invalid_panel_action")

        # 4. POST /integration/services
        with patch(
            "astrbot_host.integration_api.request",
            _json_request("POST", body={"service_type": "web.fetch_article", "provider_id": "example.web_reader", "enabled": False}),
        ):
            with patch("astrbot_host.integration_api.authorize_dashboard_request"):
                svc_resp = await view.services()
        self.assertEqual(svc_resp["status"], "ok")
        self.assertFalse(svc_resp["data"]["service"]["enabled"])
        self.assertFalse(ServiceGrants(self.api).is_service_enabled("web.fetch_article", "example.web_reader"))
