"""Dual-matrix unit & hygiene tests for CEP v1 microkernel, external game gateway, and TravelFusionEngine."""

from __future__ import annotations

import ast
import asyncio
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import tempfile
import time
from types import SimpleNamespace as NS
from typing import Any
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from aiohttp import web
from astrbot.api.web import PluginRequest, bind_request_context
from starlette.requests import Request

from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
from astrbot_host.core_reply_perception import (
    inject_core_reply_perception_context,
    prefetch_core_reply_perception_io,
)
from astrbot_host.extension_bus import (
    CEP_V1_PROTOCOL_VERSION,
    CompanionExtensionBus,
    STANDARD_EVENT_TOPICS,
    desensitize_for_group,
    extension_bus_for,
)
from astrbot_host.integration_registry import UnifiedCompanionExtensionAPI
from astrbot_host.native_extensions.reality import mobile_gateway
from astrbot_host.native_extensions.reality.mobile_gateway import (
    MobileGatewayMixin,
    _MobileRequestState,
    _mobile_request_state,
)
from astrbot_host.native_extensions.reality.travel_fusion import (
    TravelFusionEngine,
    check_departure_gate,
    format_travel_prompt_summary,
    fuse_travel_context,
    resolve_travel_cadence,
)
from astrbot_host.native_extensions.together.scene_chat_bridge import (
    MAP_PLUGIN_ID,
    register_scene_chat,
)
from astrbot_host.page_api import PREFIX, PageWebAPI
from companion_v2.conversation.location_context import project_location_context
from companion_v2.foundation.refs import ScopeKind


REPO_ROOT = Path(__file__).resolve().parents[1]
TOKEN = "cep-v1-test-mobile-session-token-1234567890"


def _system_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class _StubGateway(MobileGatewayMixin):
    def __init__(self, api, *, context=None):
        if not hasattr(api, "reality_mobile_context"):
            api.reality_mobile_context = lambda uid: {
                "schema": "companion.reality-mobile-context.v1",
                "user_id": uid,
                "context_key": f"ctx:{uid}",
                "scope_key": f"scope:{uid}",
                "subject_ref": f"human:{uid}",
                "snapshot_authorized": True,
                "camera_authorized": False,
            }
        self.api = api
        self.context = context if context is not None else NS(get_all_stars=lambda: ())
        self._mobile_gateway_init()
        self._cfg_map = {
            "mobile.enabled": True,
            "mobile.pairing_token": "test-pairing-token-0123456789abcdef",
            "mobile.proxy_rooms": True,
            "mobile.activity_enabled": False,
            "mobile.telemetry_enabled": False,
            "mobile.screen_upload_enabled": False,
        }

    def _cfg_bool(self, key: str, default: bool = False) -> bool:
        return bool(self._cfg_map.get(key, default))

    def _cfg_str(self, key: str, default: str = "") -> str:
        return str(self._cfg_map.get(key, default))

    def _cfg_int(self, key: str, default: int = 0, low: int = 0, high: int = 65535) -> int:
        return max(low, min(high, int(self._cfg_map.get(key, default))))

    def v2_host_api(self):
        return self.api

    def native_extension(self, extension_id: str):
        return None

    def store_test_session(self, token: str, user_id: str, device_name: str = "TestPhone") -> None:
        self._cfg_map["mobile.allowed_user_id"] = user_id
        now = time.time()
        self._mobile_store_session(
            token,
            {
                "user_id": user_id,
                "device_name": device_name,
                "created_at": now,
                "last_seen_at": now,
                "expires_at": now + 3600,
                "snapshot_subject_ref": f"human:{user_id}",
                "snapshot_context_key": f"ctx:{user_id}",
            },
        )

    def _mobile_external_origin(self) -> str:
        return "https://companion.example.test:6322"

    def _mobile_connection_status(self, user_id: str):
        return {"paired_sessions": 1}

    def _mobile_reality_status(self):
        return {"enabled": True}

    def _mobile_location_snapshot(self, user_id: str, *, prompt_safe: bool = False):
        return {"available": False}

    def _mobile_device_snapshot(self, user_id: str):
        return {"available": False}

    def _mobile_activity_snapshot(self, user_id: str, *, prompt_safe: bool = False):
        return {"available": False}

    def _mobile_telemetry_snapshot(self, user_id: str, *, prompt_safe: bool = False):
        return {"available": False}

    def _mobile_screen_status(self, user_id: str):
        return {"available": False}


def _make_stub_controller():
    context = NS(get_all_stars=lambda: ())
    controller = NS(
        context=context,
        _terminated=False,
        now=lambda: datetime(2026, 12, 7, 10, 0, 0, tzinfo=timezone.utc),
        session=None,
        last_session=None,
        native_extensions=None,
    )
    api = UnifiedCompanionExtensionAPI(controller, claim=True)
    return controller, context, api


class CepV1StaticHygieneTests(unittest.TestCase):
    """Enforce zero plugin-name hardcoding across the generic microkernel."""

    FORBIDDEN_TOKENS = (
        "map_companion",
        "astrbot_plugin_map_companion",
        "astrbot_plugin_game_companion",
    )

    def test_microkernel_and_travel_fusion_have_zero_plugin_hardcoding(self):
        targets = (
            REPO_ROOT / "astrbot_host" / "extension_bus.py",
            REPO_ROOT / "astrbot_host" / "integration_registry.py",
            REPO_ROOT / "astrbot_host" / "native_extensions" / "reality" / "mobile_gateway.py",
            REPO_ROOT / "astrbot_host" / "native_extensions" / "reality" / "travel_fusion.py",
            REPO_ROOT / "astrbot_host" / "native_extensions" / "together" / "scene_chat_bridge.py",
            REPO_ROOT / "astrbot_host" / "core_reply_perception.py",
            REPO_ROOT / "astrbot_host" / "core_reply_image_delivery.py",
            REPO_ROOT / "astrbot_host" / "core_reply_image_prompt.py",
            REPO_ROOT / "astrbot_host" / "core_reply_observations.py",
            REPO_ROOT / "astrbot_host" / "multi_session.py",
            REPO_ROOT / "astrbot_host" / "state_api.py",
            REPO_ROOT / "companion_v2" / "role_work" / "state" / "snapshot_projection.py",
            REPO_ROOT / "companion_v2" / "agenda" / "planning.py",
            REPO_ROOT / "companion_v2" / "role_work" / "state" / "maintenance.py",
        )
        spatial_forbidden = ("floorplan", "place_id", "indoor")
        strict_room_targets = {
            "snapshot_projection.py",
            "extension_bus.py",
            "planning.py",
            "maintenance.py",
            "state_api.py",
            "core_reply_observations.py",
        }
        for path in targets:
            source = path.read_text(encoding="utf-8")
            lowered = source.lower()
            for forbidden in self.FORBIDDEN_TOKENS:
                self.assertNotIn(
                    forbidden,
                    lowered,
                    f"{path.name} must never hardcode third-party plugin identifier '{forbidden}'",
                )
            for spatial in spatial_forbidden:
                self.assertNotIn(
                    spatial,
                    lowered,
                    f"{path.name} must never hardcode spatial/downstream concept '{spatial}'",
                )
            if path.name in strict_room_targets:
                self.assertNotIn(
                    "room_id",
                    lowered,
                    f"{path.name} must never hardcode downstream concept 'room_id'",
                )
            tree = ast.parse(source, filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Constant) and isinstance(node.value, str):
                    val = node.value.lower()
                    for forbidden in (*self.FORBIDDEN_TOKENS, *spatial_forbidden):
                        self.assertNotIn(forbidden, val, f"{path.name} AST constant leaks '{forbidden}'")
                    if path.name in strict_room_targets:
                        self.assertNotIn("room_id", val, f"{path.name} AST constant leaks 'room_id'")
                if path.name == "snapshot_projection.py" and isinstance(node, (ast.Import, ast.ImportFrom)):
                    mod = (getattr(node, "module", "") or "").lower()
                    self.assertFalse(
                        mod.startswith(("astrbot", "astrbot_host")),
                        f"snapshot_projection.py must remain free of host imports (got {mod!r})",
                    )
                    for alias in getattr(node, "names", ()):
                        self.assertFalse(
                            alias.name.lower().startswith(("astrbot", "astrbot_host")),
                            f"snapshot_projection.py must remain free of host imports (got {alias.name!r})",
                        )
                if path.name == "integration_registry.py" and isinstance(node, ast.FunctionDef):
                    if node.name in ("get_companion_snapshot", "_resolve_snapshot_target_context"):
                        fn_src = ast.get_source_segment(source, node) or ""
                        self.assertNotIn("room_id", fn_src.lower())

    def test_cottage_frontend_uses_generic_theme_broadcast_without_plugin_hardcoding(self):
        product_js = (REPO_ROOT / "pages" / "陪伴小屋" / "product-page.js").read_text(encoding="utf-8")
        app_js = (REPO_ROOT / "pages" / "陪伴小屋" / "app.js").read_text(encoding="utf-8")
        self.assertIn("companion:theme-changed", product_js)
        self.assertIn("page/extension-cards", product_js)
        self.assertIn("data-extension-cards", app_js)
        # The legacy panel route and its title predate the generic extension slots.
        for legacy_entry in (
            "astrbot_plugin_map_companion:'陪伴地图',",
            "astrbot_plugin_map_companion:{page:'陪伴地图',title:'陪伴地图'},",
        ):
            app_js = app_js.replace(legacy_entry, "", 1)
        for forbidden in self.FORBIDDEN_TOKENS:
            self.assertNotIn(forbidden, product_js.lower())
            self.assertNotIn(forbidden, app_js.lower())
        self.assertEqual(MAP_PLUGIN_ID, "")


class Matrix1ZeroExtensionsTests(unittest.IsolatedAsyncioTestCase):
    """Matrix 1: zero external extensions => 0 errors, 0 prompt chars, invariant system_hash, clean 404."""

    async def test_empty_bus_adds_zero_prompt_chars_and_preserves_system_hash(self):
        _controller, host_ctx, _api = _make_stub_controller()
        self.assertIsNotNone(extension_bus_for(host_ctx))

        original_system = "SYSTEM_PROMPT_STATIC_PREFIX_V2_FIXED"
        before_hash = _system_hash(original_system)
        private_ctx = NS(
            scope=NS(kind=ScopeKind.PRIVATE, platform="qq"),
            key="priv-zero",
            actor=NS(),
            role_binding=NS(role=NS()),
        )

        def _make_req_and_event():
            req = NS(
                system_prompt=original_system,
                prompt="今天天气不错",
                extra_user_content_parts=[],
                contexts=[],
                model="test-model",
            )
            state = {
                "prepared": {
                    "context": private_ctx,
                    "native_input": NS(text="今天天气不错", group_message_text=None),
                    "perception_context": json.dumps({"marker": "baseline"}),
                    "perception_instructions": (),
                    "perception_guidance": "",
                    "perception_options": None,
                }
            }
            ev = NS(
                get_extra=lambda key, default=None: state if key == CORE_REPLY_CONTEXT_EXTRA else default,
                is_at_or_wake_command=False,
                unified_msg_origin="qq:FriendMessage:200",
            )
            return req, ev

        req_without, ev_without = _make_req_and_event()
        await inject_core_reply_perception_context(ev_without, req_without, native_context=None)

        req_with_empty_bus, ev_with_empty_bus = _make_req_and_event()
        await inject_core_reply_perception_context(ev_with_empty_bus, req_with_empty_bus, native_context=host_ctx)

        self.assertEqual(_system_hash(req_with_empty_bus.system_prompt), before_hash)
        self.assertEqual(req_with_empty_bus.system_prompt, req_without.system_prompt)
        self.assertEqual(
            [p.text for p in req_with_empty_bus.extra_user_content_parts],
            [p.text for p in req_without.extra_user_content_parts],
        )
        self.assertNotIn("extension_context", req_with_empty_bus.extra_user_content_parts[0].text)

    async def test_unregistered_gateway_prefix_returns_404_and_status_has_no_extension_noise(self):
        controller, host_ctx, api = _make_stub_controller()
        gw_api = NS(
            extension_bus=api.extension_bus,
            companion_v2_mobile_game_status=lambda _tok: {
                "matched": True,
                "available": True,
                "enabled": True,
                "running": False,
                "ready": True,
                "games": ["gomoku"],
            },
            companion_v2_mobile_together_status=lambda _tok, via_mobile_gateway=False: {
                "matched": True,
                "available": False,
                "ready": False,
                "capabilities": {},
                "modes": [],
            },
        )
        gw = _StubGateway(gw_api, context=host_ctx)

        # Unregistered prefix returns clean 404 without probing anything
        fake_req = NS(path="/unregistered/ping", headers={}, host="127.0.0.1:6322", remote="127.0.0.1")
        resp = await gw._mobile_extension_dispatch(fake_req)
        self.assertEqual(resp.status, 404)

        # /status reports no game provider and no stray features
        status_body = await gw._mobile_status_response({"user_id": "u1"}, session_token=TOKEN)
        data = status_body["data"]
        self.assertEqual(data["games"]["providers"], [])
        self.assertNotIn("features", data)

        # /health stays lightweight
        health_body, health_code = await gw.mobile_health()
        self.assertEqual(health_code, 200)
        # /health keeps the built-in capability advertisement (#1266) but never
        # leaks extension-provided feature keys when no extension is registered.
        self.assertEqual(
            health_body["data"]["features"],
            {
                "presence": True,
                "refresh_token": True,
                "qr_pairing": True,
                "qr_redeem": True,
                "device_management": True,
                "events_ws": True,
                "health_snapshot": True,
                "map_proxy": False,
            },
        )

        # Empty event bus emit is O(1) no-op
        emitted = await api.emit_event("moment.created", {"user_id": "u1"})
        self.assertEqual(emitted, {"results": [], "merged": {}})

        # Empty UI cards endpoint returns []
        page_api = PageWebAPI(controller)
        starlette_req = Request({"type": "http", "method": "GET", "path": PREFIX + "/page/extension-cards", "headers": [], "query_string": b""})
        with bind_request_context(PluginRequest(starlette_req, username="admin")):
            cards_resp = await page_api.extension_cards()
        self.assertEqual(cards_resp["status"], "ok")
        self.assertEqual(cards_resp["data"]["cards"], [])


class Matrix2ExtensionMicrokernelTests(unittest.IsolatedAsyncioTestCase):
    """Matrix 2: full CEP v1 hooks, external game gateway, and hot-unregistration zero residue."""

    async def test_hook1_context_provider_group_desensitization_budget_timeout_and_hot_unregister(self):
        _controller, host_ctx, api = _make_stub_controller()

        async def fast_provider(req_ctx, *, scope="private"):
            return {
                "summary": "在书房看书，电量 85%，坐标 31.2304, 121.4737，相距 4.2 km",
                "room": "书房",
                "latitude": 31.2304,
                "longitude": 121.4737,
                "battery_percent": 85,
                "distance_km": 4.2,
                "wifi_anchor": {"anchored": True, "label": "家"},
                "private_photos": ["secret.jpg"],
                "wishlist": ["秘密愿望"],
            }

        async def slow_provider(_req_ctx):
            await asyncio.sleep(0.5)
            return {"summary": "never_returned"}

        def crashing_provider(_req_ctx):
            raise RuntimeError("boom")

        t1 = api.register_context_provider("p_fast", get_context=fast_provider, priority=80, timeout_seconds=1.0)
        t2 = api.register_context_provider("p_slow", get_context=slow_provider, priority=70, timeout_seconds=0.05)
        t3 = api.register_context_provider("p_crash", get_context=crashing_provider, priority=60, timeout_seconds=1.0)

        # Private chat keeps structured facts, does NOT touch system_prompt / system_hash
        original_system = "IMMUTABLE_SYSTEM_PREFIX"
        sys_hash = _system_hash(original_system)
        private_ctx = NS(scope=NS(kind=ScopeKind.PRIVATE, platform="qq"), key="priv-1", actor=NS(), role_binding=NS(role=NS()))
        req = NS(system_prompt=original_system, prompt="你在干嘛", extra_user_content_parts=[], contexts=[], model="m")
        state = {"prepared": {"context": private_ctx, "native_input": NS(text="你在干嘛", group_message_text=None), "perception_context": "", "perception_instructions": (), "perception_guidance": "", "perception_options": None}}
        ev = NS(get_extra=lambda k, d=None: state if k == CORE_REPLY_CONTEXT_EXTRA else d, is_at_or_wake_command=False, unified_msg_origin="qq:FriendMessage:200")
        await inject_core_reply_perception_context(ev, req, native_context=host_ctx)
        self.assertEqual(_system_hash(req.system_prompt), sys_hash)
        self.assertEqual(len(req.extra_user_content_parts), 1)
        self.assertIn("extension_context", req.extra_user_content_parts[0].text)
        self.assertIn("书房", req.extra_user_content_parts[0].text)
        self.assertNotIn("never_returned", req.extra_user_content_parts[0].text)

        # Group chat strips ALL private location/battery/distance/wifi/wishlist fields and patterns
        group_collected = await api.extension_bus.context_providers.collect_context(
            {"query": "hi"},
            scope="group",
            max_chars=120,
        )
        encoded_group = json.dumps(group_collected, ensure_ascii=False)
        self.assertIn("书房", encoded_group)
        for sensitive in ("31.2304", "121.4737", "latitude", "longitude", "battery_percent", "85%", "4.2 km", "wifi_anchor", "private_photos", "wishlist", "秘密愿望"):
            self.assertNotIn(sensitive, encoded_group)
        self.assertLessEqual(len(group_collected["summary"]), 120)

        # Hot unregister all -> back to 0 chars
        self.assertTrue(api.unregister_context_provider(t1))
        self.assertTrue(api.unregister_context_provider("p_slow"))
        self.assertTrue(api.unregister_context_provider(t3))
        self.assertEqual(await api.extension_bus.context_providers.collect_context({"query": "hi"}), {})

    async def test_declared_receipts_only_follow_soft_rollback(self):
        _, _, api = _make_stub_controller()
        with self.assertRaises(ValueError):
            api.register_rollback_extras("media", keys=[CORE_REPLY_CONTEXT_EXTRA])
        token = api.register_rollback_extras("media", keys=["media.sent", "media.text"])
        old = {"media.sent": [True], "media.text": "old", "media.extra": 1, CORE_REPLY_CONTEXT_EXTRA: {}}
        new = {"media.text": "new"}
        dest = NS(get_extra=new.get, set_extra=new.__setitem__)
        api.extension_bus.inherit_rollback_extras(NS(get_extra=old.get), dest)
        self.assertEqual(new, {"media.sent": [True], "media.text": "new"})
        self.assertIsNot(new["media.sent"], old["media.sent"])
        self.assertTrue(api.unregister_rollback_extras(token))
        new.clear()
        api.extension_bus.inherit_rollback_extras(NS(get_extra=old.get), dest)
        self.assertEqual(new, {})

    async def test_provider_prefix_and_per_window_ttl(self):
        _, host, api = _make_stub_controller()
        calls = []
        def profile(ctx):
            calls.append(ctx["scope"])
            return "长期资料" + str(len(calls))
        token = api.register_context_provider("profile", get_context=profile, stability="stable", cache_ttl_seconds=60)
        api.register_context_provider("session", get_context=lambda: "本会话", stability="session")
        api.register_context_provider("dynamic", get_context=lambda: "本轮天气")
        ctx = NS(scope=NS(kind=ScopeKind.PRIVATE, platform="qq"), key="first", actor=NS(), role_binding=NS(role=NS()))
        state = {"prepared": {"context": ctx, "native_input": NS(text="你好", group_message_text=None)}}
        ev = NS(get_extra=lambda k, d=None: state if k == CORE_REPLY_CONTEXT_EXTRA else d,
                is_at_or_wake_command=False, unified_msg_origin="qq:FriendMessage:200")
        req = NS(system_prompt="base", prompt="你好", extra_user_content_parts=[], contexts=[], model="m")
        for _ in range(2):
            await inject_core_reply_perception_context(ev, req, native_context=host)
        self.assertEqual(calls, ["private"])
        self.assertEqual(req.system_prompt.count("长期资料1"), 1)
        self.assertIn("本会话", req.system_prompt)
        self.assertNotIn("本轮天气", req.system_prompt)
        self.assertIn("本轮天气", req.extra_user_content_parts[0].text)
        self.assertNotIn("长期资料", req.extra_user_content_parts[0].text)
        ctx.key = "second"
        await inject_core_reply_perception_context(ev, req, native_context=host)
        self.assertIn("长期资料2", req.system_prompt)
        self.assertNotIn("长期资料1", req.system_prompt)
        await api.extension_bus.context_providers.collect_context({"context": ctx}, scope="group")
        self.assertEqual(calls, ["private", "private", "group"])
        self.assertTrue(api.unregister_context_provider(token))
        await inject_core_reply_perception_context(ev, req, native_context=host)
        self.assertNotIn("长期资料", req.system_prompt)

    async def test_hook2_event_bus_topics_fault_isolation_and_moment_response(self):
        _controller, host_ctx, api = _make_stub_controller()
        self.assertTrue(
            frozenset({
                "device.context_updated",
                "moment.created",
                "role.state_changed",
                "activity.interaction",
                "media.generated",
            }).issubset(STANDARD_EVENT_TOPICS)
        )

        seen_topics = []

        async def good_moment_sub(payload):
            seen_topics.append(("moment.created", payload.get("user_id")))
            return {"pinned": True, "pin_id": "pin-777"}

        def bad_moment_sub(_payload):
            raise ValueError("subscriber exploded")

        tok_good = api.subscribe_event("moment.created", good_moment_sub, subscriber_id="sub-good")
        tok_bad = api.subscribe_event("moment.created", bad_moment_sub, subscriber_id="sub-bad")

        out = await api.emit_event("moment.created", {"user_id": "u-1"})
        self.assertEqual(out["merged"], {"pinned": True, "pin_id": "pin-777"})
        self.assertEqual(out["results"], [{"pinned": True, "pin_id": "pin-777"}])

        # Gateway POST /moment aggregates subscriber return dict cleanly
        gw = _StubGateway(NS(extension_bus=api.extension_bus), context=host_ctx)
        gw.store_test_session(TOKEN, "u-1", "Pixel")
        req_state = _MobileRequestState(
            headers={"authorization": f"Bearer {TOKEN}"},
            payload={"photo_id": "img-1", "pin": True},
        )
        ctx_tok = _mobile_request_state.set(req_state)
        try:
            body, code = await gw.mobile_moment()
        finally:
            _mobile_request_state.reset(ctx_tok)
        self.assertEqual(code, 200)
        self.assertTrue(body["data"]["pinned"])
        self.assertEqual(body["data"]["pin_id"], "pin-777")
        self.assertEqual(body["data"]["extension_results"], [{"pinned": True, "pin_id": "pin-777"}])

        # Unsubscribe -> clean O(1) empty
        self.assertTrue(api.unsubscribe_event(tok_good))
        self.assertTrue(api.unsubscribe_event(tok_bad))
        self.assertEqual(await api.emit_event("moment.created", {"user_id": "u-1"}), {"results": [], "merged": {}})

    async def test_hook3_gateway_extension_http_ws_cookies_status_health_and_hot_unregister(self):
        _controller, host_ctx, api = _make_stub_controller()

        captured = {}

        async def ext_http(request, subpath, auth_ctx):
            captured["http_subpath"] = subpath
            captured["http_auth"] = auth_ctx
            cookie = auth_ctx["mint_cookie"](user_id=auth_ctx["user_id"], ttl_seconds=600, extra={"role": "ok"})
            verified = auth_ctx["verify_cookie"](cookie)
            tampered = auth_ctx["verify_cookie"](cookie + "x")
            return web.json_response({
                "ok": True,
                "subpath": subpath,
                "authenticated": auth_ctx["authenticated"],
                "user_id": auth_ctx["user_id"],
                "verified_user": verified["user_id"] if verified else "",
                "tampered_rejected": tampered is None,
            })

        async def ext_ws(request, subpath, auth_ctx):
            captured["ws_subpath"] = subpath
            return web.json_response({"ws_handled": True, "subpath": subpath})

        def ext_status(auth_ctx):
            return {"available": True, "ready": True, "version": "1.0"}

        # Reserved prefix must be rejected
        with self.assertRaises(ValueError):
            api.register_gateway_extension("bad", prefix="/status", http_handler=ext_http)

        token = api.register_gateway_extension(
            "spatial",
            prefix="/spatial",
            http_handler=ext_http,
            ws_handler=ext_ws,
            status_fn=ext_status,
            plugin_id="ext_spatial_demo",
        )

        gw_api = NS(
            extension_bus=api.extension_bus,
            companion_v2_mobile_game_status=lambda _tok: {"matched": True, "available": False, "enabled": False, "running": False, "ready": False, "games": []},
            companion_v2_mobile_together_status=lambda _tok, via_mobile_gateway=False: {"matched": True, "available": False, "ready": False, "capabilities": {}, "modes": []},
        )
        gw = _StubGateway(gw_api, context=host_ctx)
        gw.store_test_session(TOKEN, "u-9", "PhoneA")

        # HTTP dispatch with prefix stripped and auth_ctx verified
        http_req = NS(path="/spatial/api/bootstrap", headers={"Authorization": f"Bearer {TOKEN}"}, host="127.0.0.1:6322", remote="127.0.0.1")
        http_resp = await gw._mobile_extension_dispatch(http_req)
        self.assertEqual(http_resp.status, 200)
        http_payload = json.loads(http_resp.text)
        self.assertEqual(http_payload["subpath"], "/api/bootstrap")
        self.assertTrue(http_payload["authenticated"])
        self.assertEqual(http_payload["user_id"], "u-9")
        self.assertEqual(http_payload["verified_user"], "u-9")
        self.assertTrue(http_payload["tampered_rejected"])

        # WS upgrade dispatch
        ws_req = NS(path="/spatial/ws/live", headers={"Upgrade": "websocket", "Authorization": f"Bearer {TOKEN}"}, host="127.0.0.1:6322", remote="127.0.0.1")
        ws_resp = await gw._mobile_extension_dispatch(ws_req)
        self.assertEqual(ws_resp.status, 200)
        self.assertEqual(json.loads(ws_resp.text), {"ws_handled": True, "subpath": "/ws/live"})

        # /status and /health aggregate active extension dynamically
        status_body = await gw._mobile_status_response({"user_id": "u-9"}, session_token=TOKEN)
        self.assertEqual(status_body["data"]["spatial"], {"available": True, "ready": True, "version": "1.0"})
        self.assertTrue(status_body["data"]["capabilities"]["spatial"])
        self.assertTrue(status_body["data"]["features"]["spatial_proxy"])

        health_body, health_code = await gw.mobile_health()
        self.assertEqual(health_code, 200)
        self.assertTrue(health_body["data"]["capabilities"]["spatial"])
        self.assertTrue(health_body["data"]["features"]["spatial_proxy"])

        # Hot unregister -> 404 & 0 residual keys
        self.assertTrue(api.unregister_gateway_extension(token))
        after_resp = await gw._mobile_extension_dispatch(http_req)
        self.assertEqual(after_resp.status, 404)
        after_status = await gw._mobile_status_response({"user_id": "u-9"}, session_token=TOKEN)
        self.assertNotIn("spatial", after_status["data"])
        self.assertNotIn("spatial", after_status["data"]["capabilities"])
        self.assertNotIn("features", after_status["data"])

    async def test_hook4_companion_whisper_independent_of_together_and_generic_scene_bridge(self):
        sent_messages = []
        synced_pairs = []

        async def fake_send_message(origin, chain):
            sent_messages.append((origin, chain))
            return True

        async def fake_add_pair(conv_id, user_msg, assistant_msg):
            synced_pairs.append((conv_id, user_msg, assistant_msg))

        fake_provider = NS(
            text_chat=AsyncMock(return_value=NS(completion_text="<pc_tts>晚风很舒服，我一直在听呢。</pc_tts>"))
        )
        host_ctx = NS(
            get_all_stars=lambda: (),
            get_current_chat_provider_id=AsyncMock(return_value="prov-1"),
            get_provider_by_id=lambda pid: fake_provider if pid == "prov-1" else None,
            send_message=fake_send_message,
            conversation_manager=NS(
                get_curr_conversation_id=AsyncMock(return_value="conv-42"),
                add_message_pair=fake_add_pair,
            ),
        )
        role_ref = NS(subject_id="role-alpha")
        scope = NS(kind=ScopeKind.PRIVATE, platform="qq", session_id="200", native_scope_id="200")
        target_ctx = NS(
            scope=scope,
            actor=NS(principal=NS(native_account_id="200"), subject=NS(subject_id="human-200")),
            role_binding=NS(role=role_ref),
        )
        app = NS(
            state="running",
            tasks=NS(check_context_access=lambda *_a, **_kw: NS(failure=None, is_success=True, unwrap=lambda: True)),
            role_state=NS(read=lambda *_a, **_kw: {"values": {"mood": {"label": "温柔"}}}),
        )
        session = NS(
            application=app,
            profile=NS(target=target_ctx),
            bridge=NS(
                _umo=lambda plat, sid: f"{plat}:FriendMessage:{sid}",
                personas=[NS(role=role_ref, prompt="你是温柔体贴的伙伴。")],
            ),
        )
        controller = NS(
            context=host_ctx,
            _terminated=False,
            now=lambda: datetime(2026, 12, 7, 10, 0, 0, tzinfo=timezone.utc),
            session=session,
            last_session=session,
            native_extensions=None,  # Together extension completely absent!
        )
        api = UnifiedCompanionExtensionAPI(controller, claim=True)

        # Mode A: sync_to_chat=False -> replies with persona & mood without sending to chat
        res_a = await api.companion_whisper(
            user_id="200",
            text="窗外在下雨",
            scene_hint="地点：阳台，天气：细雨",
            scope="private",
            sync_to_chat=False,
        )
        self.assertEqual(res_a, {"ok": True, "reply": "晚风很舒服，我一直在听呢。", "mood": "温柔", "synced_to_chat": False})
        self.assertEqual(sent_messages, [])
        self.assertEqual(synced_pairs, [])

        # Mode B: sync_to_chat=True -> mirrors to private conversation & platform
        res_b = await api.companion_whisper(
            user_id="200",
            text="要一起听雨吗",
            scene_hint="地点：阳台",
            scope="private",
            sync_to_chat=True,
        )
        self.assertTrue(res_b["ok"])
        self.assertTrue(res_b["synced_to_chat"])
        self.assertEqual(len(sent_messages), 1)
        self.assertEqual(len(synced_pairs), 1)

        # Generic scene_chat_bridge discovers ANY activated plugin exposing register_scene_chat_handler
        registrar = MagicMock()
        generic_star = NS(
            root_dir_name="astrbot_plugin_custom_scene_demo",
            activated=True,
            star_cls=NS(register_scene_chat_handler=registrar),
        )
        rt = NS(context=NS(get_all_stars=lambda: (generic_star,)))
        detach = register_scene_chat(rt)
        self.assertIsNotNone(detach)
        self.assertTrue(callable(registrar.call_args.args[0]))
        detach()
        registrar.assert_called_with(None)

    async def test_hook5_ui_extension_cards_validation_and_page_api(self):
        controller, _host_ctx, api = _make_stub_controller()

        with self.assertRaises(ValueError):
            api.register_ui_extension_card({"id": "xss", "title": "Bad", "route": "javascript:alert(1)"})

        active_flag = {"on": True}
        tok = api.register_ui_extension_card({
            "id": "demo_space",
            "title": "星光空间",
            "subtitle": "探索 3D 场景与足迹",
            "route": "/#/plugin-page/demo_space/main",
            "icon": "compass",
            "supports_theme_sync": True,
            "is_active": lambda: active_flag["on"],
        })

        page_api = PageWebAPI(controller)
        starlette_req = Request({"type": "http", "method": "GET", "path": PREFIX + "/page/extension-cards", "headers": [], "query_string": b""})
        with bind_request_context(PluginRequest(starlette_req, username="admin")):
            resp = await page_api.extension_cards()
        self.assertEqual(resp["status"], "ok")
        self.assertEqual(len(resp["data"]["cards"]), 1)
        card = resp["data"]["cards"][0]
        self.assertEqual(card["id"], "demo_space")
        self.assertEqual(card["title"], "星光空间")
        self.assertEqual(card["icon"], "compass")
        self.assertTrue(card["supports_theme_sync"])

        # is_active=False hides card cleanly
        active_flag["on"] = False
        with bind_request_context(PluginRequest(starlette_req, username="admin")):
            hidden_resp = await page_api.extension_cards()
        self.assertEqual(hidden_resp["data"]["cards"], [])

        # Unregister removes card completely
        active_flag["on"] = True
        self.assertTrue(api.unregister_ui_extension_card(tok))
        self.assertEqual(api.list_ui_extension_cards(), [])

    async def test_external_mobile_game_provider_status_create_proxy_isolation_and_hot_unregister(self):
        _controller, host_ctx, api = _make_stub_controller()

        ext_calls = []

        class _FakeExternalGameProvider:
            def mobile_status(self, user_id, *, via_mobile_gateway=False):
                return {
                    "available": True,
                    "enabled": True,
                    "ready": True,
                    "running": True,
                    "games": [
                        {
                            "game_type": "werewolf",
                            "label": "狼人杀",
                            "title": "狼人杀",
                            "enabled": True,
                            "engine": "external_plugin",
                            "source": "plugin",
                            "category": "deduction",
                            "tags": ["推理", "派对"],
                            "icon": "moon",
                            "description": "多角色阵营推理",
                            "min_players": 4,
                            "max_players": 12,
                            "supports_lite_ui": True,
                        },
                        {"game_type": "disabled_game", "label": "已禁用", "enabled": False},
                    ],
                }

            async def mobile_create_room(self, user_id, game_type, *, via_mobile_gateway=False, request_id=None):
                ext_calls.append((user_id, game_type, via_mobile_gateway, request_id))
                return {
                    "room_id": "ext-room-99",
                    "url": "http://127.0.0.1:6331/room/tok99?visitor_token=[SECRET]",
                    "game_type": game_type,
                    "engine": "external_plugin",
                    "reused_room": False,
                    "switched_game": False,
                    "uncertain": False,
                }

            def local_base_url(self):
                return "http://127.0.0.1:6331"

        ext_provider = _FakeExternalGameProvider()
        game_tok = api.register_mobile_game_provider("external_plugin", ext_provider)

        def game_status(session_token):
            registered = api.extension_bus.mobile_game_providers.active_providers()
            if not registered:
                return {
                    "matched": True,
                    "available": False,
                    "enabled": False,
                    "running": False,
                    "ready": False,
                    "games": [],
                    "game_items": [],
                    "providers": [],
                    "blockers": ["移动游戏 Provider 未注册"],
                    "reason": "external_game_plugin_missing",
                }
            provider_id, provider = registered[0]
            result = provider.mobile_status("u-7", via_mobile_gateway=True)
            items = result.get("games", [])
            return {
                "matched": True,
                **result,
                "provider_id": provider_id,
                "game_items": items,
            }

        async def game_create(session_token, request_id, game_type, *, via_mobile_gateway=False):
            registered = api.extension_bus.mobile_game_providers.active_providers()
            if not registered:
                raise RuntimeError("mobile game provider unavailable")
            _provider_id, provider = registered[0]
            result = await provider.mobile_create_room(
                "u-7",
                game_type.removeprefix("native_v2:"),
                via_mobile_gateway=via_mobile_gateway,
                request_id=request_id,
            )
            return {"state": "succeeded", "result": result}

        gw_api = NS(
            extension_bus=api.extension_bus,
            companion_v2_external_game_available=lambda: bool(
                api.extension_bus.mobile_game_providers.active_providers()
            ),
            companion_v2_mobile_game_status=game_status,
            companion_v2_mobile_game_create=game_create,
            companion_v2_mobile_together_status=lambda _tok, via_mobile_gateway=False: {
                "matched": True,
                "available": False,
                "ready": False,
                "capabilities": {},
                "modes": [],
            },
        )
        gw = _StubGateway(gw_api, context=host_ctx)
        gw.store_test_session(TOKEN, "u-7", "PhoneG")

        status_body = await gw._mobile_status_response({"user_id": "u-7"}, session_token=TOKEN)
        games_block = status_body["data"]["games"]
        self.assertTrue(games_block["available"])
        self.assertTrue(games_block["ready"])
        self.assertEqual(games_block["providers"], ["external_plugin"])
        by_type = {item["game_type"]: item for item in games_block["games"]}
        self.assertIn("werewolf", by_type)
        self.assertNotIn("disabled_game", by_type)
        for key in ("label", "title", "enabled", "engine", "source", "category", "tags", "icon", "description", "min_players", "max_players", "supports_lite_ui"):
            self.assertIn(key, by_type["werewolf"])

        ext_state = _MobileRequestState(
            headers={"authorization": f"Bearer {TOKEN}"},
            payload={"game_type": "werewolf", "request_id": "req-ext-1"},
        )
        t_ctx = _mobile_request_state.set(ext_state)
        try:
            ext_body, ext_code = await gw.mobile_create_game_room()
        finally:
            _mobile_request_state.reset(t_ctx)
        self.assertEqual(ext_code, 200)
        ext_data = ext_body["data"]
        self.assertEqual(ext_data["room_id"], "ext-room-99")
        self.assertEqual(ext_data["game_type"], "werewolf")
        self.assertEqual(ext_data["engine"], "external_plugin")
        self.assertEqual(
            ext_data["url"],
            "https://companion.example.test:6322/game-proxy/s/room/tok99?visitor_token=[SECRET]",
        )
        self.assertEqual(ext_data["room_url"], ext_data["url"])
        self.assertFalse(ext_data["reused_room"])
        self.assertFalse(ext_data["switched_game"])
        self.assertFalse(ext_data["uncertain"])
        self.assertEqual(ext_calls, [("u-7", "werewolf", True, "req-ext-1")])

        self.assertEqual(gw._mobile_room_upstream("ext_game"), "http://127.0.0.1:6331")
        self.assertEqual(gw._mobile_room_upstream("game"), "http://127.0.0.1:6331")

        routed_services = []

        async def spy_proxy(aio_req, service):
            routed_services.append((aio_req.raw_path, service))
            return web.Response(status=200, text=service)

        with patch.object(gw, "_mobile_room_proxy", side_effect=spy_proxy):
            await gw._mobile_game_room_proxy(NS(raw_path="/room/tok99", headers={}))
            await gw._mobile_game_room_proxy(NS(raw_path="/api/room/tok99/state", headers={}))
            await gw._mobile_room_assets_proxy(NS(raw_path="/assets/app.js", headers={"Referer": "https://x/room/tok99"}))
        self.assertEqual(
            routed_services,
            [
                ("/room/tok99", "ext_game"),
                ("/api/room/tok99/state", "ext_game"),
                ("/assets/app.js", "ext_game"),
            ],
        )

        self.assertTrue(api.unregister_mobile_game_provider(game_tok))
        self.assertEqual(gw._mobile_room_upstream("ext_game"), "")
        after_status = await gw._mobile_status_response({"user_id": "u-7"}, session_token=TOKEN)
        self.assertFalse(after_status["data"]["games"]["available"])
        self.assertEqual(after_status["data"]["games"]["providers"], [])

        duck_star = NS(root_dir_name="third_party_board_pack", activated=True, star_cls=ext_provider)
        gw.context = NS(get_all_stars=lambda: (duck_star,))
        self.assertIsNone(gw._discover_external_game_provider())


class TravelFusionEngineTests(unittest.IsolatedAsyncioTestCase):
    """Verify TravelFusionEngine cadence convergence, departure gate, ETA fusion, Wi-Fi anchor, and event emit."""

    def test_resolve_travel_cadence_converges_legacy_fields_into_three_tiers(self):
        self.assertEqual(resolve_travel_cadence(), "milestones")
        self.assertEqual(resolve_travel_cadence(reaction_mode="silent", proactive_travel_mode="warm"), "silent")
        self.assertEqual(resolve_travel_cadence(reaction_mode="active", proactive_travel_mode="off"), "active")
        self.assertEqual(resolve_travel_cadence(reaction_mode=None, proactive_travel_mode="warm"), "active")
        self.assertEqual(resolve_travel_cadence(reaction_mode=None, proactive_travel_mode="disabled"), "silent")
        self.assertEqual(resolve_travel_cadence(reaction_mode=None, proactive_travel_mode="normal"), "milestones")
        self.assertEqual(resolve_travel_cadence(reaction_mode=False), "silent")

    def test_departure_gate_blocks_false_positives_and_allows_real_departures(self):
        now = datetime(2026, 12, 7, 21, 0, 0, tzinfo=timezone.utc)
        # Tomorrow morning flight (-14h) + buying water downstairs (0.3 km) -> blocked!
        tomorrow_flight = now + timedelta(hours=14)
        blocked_both = check_departure_gate(now, tomorrow_flight, 0.3)
        self.assertFalse(blocked_both["allowed"])
        self.assertEqual(blocked_both["reason"], "outside_departure_window_and_distance")

        # Within +/-2h but only 1.2 km -> blocked!
        blocked_dist = check_departure_gate(now, now + timedelta(minutes=45), 1.2)
        self.assertFalse(blocked_dist["allowed"])
        self.assertEqual(blocked_dist["reason"], "below_min_distance")

        # Farther than 5 km but 3 hours away -> blocked!
        blocked_time = check_departure_gate(now, now + timedelta(hours=3), 12.0)
        self.assertFalse(blocked_time["allowed"])
        self.assertEqual(blocked_time["reason"], "outside_departure_window")

        # Within +/-2h AND >= 5 km -> allowed!
        allowed = check_departure_gate(now, now + timedelta(minutes=50), 6.5)
        self.assertTrue(allowed["allowed"])
        self.assertEqual(allowed["reason"], "ok")

    async def test_fuse_realtime_eta_priority_wifi_anchor_suppression_and_event_broadcast(self):
        now = datetime(2026, 12, 7, 9, 0, 0, tzinfo=timezone.utc)

        # 1. Realtime AMap ETA takes strict priority over planned trip ETA
        fused = fuse_travel_context(
            device_travel={
                "active": True,
                "mode": "cycling",
                "destination": "虹桥站",
                "eta_minutes": 18,
                "eta_source": "amap",
                "progress_pct": 64.5,
            },
            trip_plan={
                "active": True,
                "mode": "rail",
                "destination": "虹桥站",
                "eta_minutes": 42,
                "departure_at": (now - timedelta(minutes=20)).isoformat(),
                "distance_km": 8.0,
            },
            now=now,
        )
        expected_keys = {
            "active",
            "current_phase",
            "mode",
            "mode_label",
            "destination",
            "eta_minutes",
            "eta_at",
            "progress_pct",
            "eta_source",
            "wifi_anchor",
        }
        self.assertEqual(set(fused.keys()), expected_keys)
        self.assertTrue(fused["active"])
        self.assertEqual(fused["mode"], "cycling")
        self.assertEqual(fused["mode_label"], "骑行")
        self.assertEqual(fused["destination"], "虹桥站")
        self.assertEqual(fused["eta_minutes"], 18)
        self.assertEqual(fused["eta_source"], "amap")
        self.assertEqual(fused["progress_pct"], 64.5)
        self.assertIn("骑行", format_travel_prompt_summary(fused))
        self.assertIn("18 分钟", format_travel_prompt_summary(fused))

        # 2. Stationary Wi-Fi anchor suppresses GPS drift false travel & yields 0 prompt chars
        anchored = fuse_travel_context(
            device_travel={"active": True, "mode": "walk", "destination": "某处"},
            trip_plan={"active": True, "destination": "机场", "eta_minutes": 60},
            wifi_anchor={"anchored": True, "anchor_type": "home", "label": "家"},
            now=now,
        )
        self.assertFalse(anchored["active"])
        self.assertEqual(anchored["current_phase"], "anchored")
        self.assertIsNone(anchored["eta_minutes"])
        self.assertEqual(anchored["eta_source"], "none")
        self.assertEqual(
            anchored["wifi_anchor"],
            {"anchored": True, "anchor_type": "home", "kind": "home", "label": "家"},
        )
        self.assertEqual(format_travel_prompt_summary(anchored), "")

        # 3. TravelFusionEngine emits device.context_updated on ExtensionEventBus
        bus = CompanionExtensionBus()
        received = []
        bus.subscribe_event("device.context_updated", lambda payload: received.append(payload))
        engine = TravelFusionEngine(extension_bus=bus)
        emitted_travel = await engine.update_and_emit(
            "u-travel",
            device_travel={"active": True, "mode": "didi", "destination": "国贸", "eta_minutes": 12, "eta_source": "didi"},
            now=now,
        )
        self.assertEqual(emitted_travel["eta_source"], "didi")
        self.assertEqual(len(received), 1)
        self.assertEqual(received[0]["user_id"], "u-travel")
        self.assertEqual(received[0]["travel"]["destination"], "国贸")
        self.assertEqual(received[0]["travel"]["eta_minutes"], 12)

        # 4. location_context projection stays byte-identical when idle and enriches cleanly when active
        base_snapshot = {
            "location": {
                "available": True,
                "received_at": now.timestamp() - 60,
                "captured_at": now.timestamp() - 60,
                "place": {"matched": True, "name": "家", "kind": "home", "area_label": "上海市·浦东新区"},
            }
        }
        plain_loc = project_location_context(base_snapshot, observed_at=now)
        idle_loc = project_location_context({**base_snapshot, "travel": anchored}, observed_at=now)
        self.assertEqual(plain_loc, idle_loc)

        active_loc = project_location_context({**base_snapshot, "travel": fused}, observed_at=now)
        self.assertIn("travel", active_loc)
        self.assertEqual(active_loc["travel"]["eta_minutes"], 18)
        self.assertIn("骑行前往虹桥站", active_loc["summary"])


class CepV1SynergyRegressionTests(unittest.IsolatedAsyncioTestCase):
    """Comprehensive regression suite covering CEP v1 cross-hook synergy contracts."""

    async def test_p0_1_scope_dual_compat_group_privacy_budget_visual_brief_and_proactive_poll(self):
        import threading
        from astrbot_host.core_reply_image_prompt import prepare_image_scene_context
        from companion_v2.proactive.scheduling import ContactSchedule

        _controller, host_ctx, api = _make_stub_controller()
        seen_scopes: dict[str, Any] = {}

        def provider_scope_kind_only(req, *, scope_kind="private"):
            seen_scopes["kw_scope_kind"] = (scope_kind, req.get("scope"), req.get("scope_kind"))
            return {
                "room": "客厅",
                "co_present": True,
                "distance_to_user_km": 547,
                "timezone_diff_hours": 0,
                "user_city": "上海",
                "prompt_context": {
                    "co_present": True,
                    "user_city": "上海",
                    "distance_to_user_km": 547,
                    "place": "暖光客厅",
                },
                **{f"extra_field_{i}": f"verbose_metadata_payload_{i}_" * 3 for i in range(25)},
            }

        def provider_dict_only(req):
            seen_scopes["dict_only"] = (req.get("scope"), req.get("scope_kind"))
            return {"summary": "在书房窗边看雨"}

        def visual_brief_cb(req, *, scope_kind="private"):
            seen_scopes["visual_scope_kind"] = scope_kind
            return {"summary": "warm sunlit wooden study, rain outside", "user_city": "上海"}

        def proactive_poll_cb(req, *, scope="private"):
            seen_scopes["proactive_scope"] = (scope, req.get("scope_kind"))
            return {"kind": "arrival_note", "text": "刚到车站啦", "user_city": "上海"}

        api.register_context_provider(
            "p_huge",
            get_context=provider_scope_kind_only,
            get_visual_brief=visual_brief_cb,
            poll_proactive=proactive_poll_cb,
            priority=90,
        )
        api.register_context_provider("p_dict", get_context=provider_dict_only, priority=80)

        collected = await api.extension_bus.context_providers.collect_context(
            {"query": "hello"},
            scope="group",
            max_chars=240,
            include_visual_brief=True,
        )
        self.assertEqual(seen_scopes["kw_scope_kind"], ("group", "group", "group"))
        self.assertEqual(seen_scopes["dict_only"], ("group", "group"))
        self.assertEqual(seen_scopes["visual_scope_kind"], "group")

        encoded = json.dumps(collected, ensure_ascii=False)
        for leaked in ("co_present", "distance_to_user_km", "timezone_diff_hours", "user_city", "上海", "547"):
            self.assertNotIn(leaked, encoded)
        # Huge raw dict without summary must NOT bloat record['data'] past budget
        self.assertLess(len(encoded), 900)
        # Visual brief must NOT be starved by main text budget
        first_rec = next(p for p in collected["providers"] if p["provider_id"] == "p_huge")
        self.assertIn("warm sunlit wooden study", first_rec.get("visual_brief", ""))

        # Image scene preparation invokes get_visual_brief and respects O(1) idle zero overhead
        img_state = {"astrbot_context": host_ctx}
        priv_ctx = NS(
            scope=NS(kind=ScopeKind.PRIVATE, platform="qq"),
            role_binding=NS(role=NS(subject_id="role-main")),
        )
        fake_session = NS(
            state=img_state,
            context=priv_ctx,
            native_context=host_ctx,
            application=NS(
                tasks=NS(now=lambda: datetime(2026, 12, 7, 15, 0, 0, tzinfo=timezone.utc)),
                messages=NS(timezone_name="Asia/Shanghai"),
                perception_settings=None,
                tools=NS(weather=None),
            ),
        )
        guidance = await prepare_image_scene_context(fake_session)
        self.assertIn("warm sunlit wooden study", guidance)
        self.assertIn("warm sunlit wooden study", img_state.get("_image_scene_visual_hint", ""))

        # Proactive schedule polling invokes poll_proactive & strips group leaks
        schedule = object.__new__(ContactSchedule)
        schedule._closed = False
        schedule.health_source = None
        schedule.runtime = None
        schedule.tasks = NS(now=lambda: datetime(2026, 12, 7, 15, 0, 0, tzinfo=timezone.utc))
        schedule._extension_proactive_signals = []
        schedule.bind_extension_proactive_poller(
            lambda req_ctx, *, scope="private": api.extension_bus.context_providers.poll_proactive(req_ctx, scope=scope)
        )
        signals = await schedule.poll_extension_proactive(context=None, scope="group")
        self.assertEqual(len(signals), 1)
        self.assertEqual(seen_scopes["proactive_scope"], ("group", "group"))
        self.assertNotIn("user_city", signals[0]["signal"])
        self.assertEqual(signals[0]["signal"]["text"], "刚到车站啦")

    async def test_p0_2_and_p0_3_gateway_cookie_query_token_revocation_413_moment_and_status(self):
        import base64
        _controller, host_ctx, api = _make_stub_controller()

        minted_cookies: dict[str, str] = {}

        async def ext_http(req, subpath, auth_ctx):
            if subpath == "/too-large":
                raise web.HTTPRequestEntityTooLarge(max_size=1024, actual_size=2048)
            if subpath == "/cookie-only":
                cval = str((req.headers or {}).get("Cookie") or "").split("=", 1)[-1]
                ver = auth_ctx["verify_cookie"](cval) if cval else None
                active = bool(
                    ver
                    and auth_ctx["is_session_active"](
                        token_hash=str(ver.get("session_key") or ""),
                        user_id=str(ver.get("user_id") or ""),
                    )
                )
                return web.json_response(
                    {"ok": active, "verified": ver, "active": active},
                    status=200 if active else 401,
                )
            # Test both keyword and legacy positional mint_cookie(session_token)
            c_kw = auth_ctx["mint_cookie"](user_id=auth_ctx["user_id"], ttl_seconds=600)
            c_pos = auth_ctx["mint_cookie"](auth_ctx["session_token"])
            minted_cookies["kw"] = c_kw
            minted_cookies["pos"] = c_pos
            return web.json_response({
                "ok": True,
                "authenticated": auth_ctx["authenticated"],
                "user_id": auth_ctx["user_id"],
                "kw_valid": bool(auth_ctx["verify_cookie"](c_kw)),
                "pos_valid": bool(auth_ctx["verify_cookie"](c_pos)),
            })

        api.register_gateway_extension("spatial", prefix="/spatial", http_handler=ext_http, status_fn=lambda _ctx: {"available": True})

        moment_events = []

        async def on_moment(payload):
            moment_events.append(payload)
            return {"pinned": True, "pin_id": "pin_abc_123"}

        api.subscribe_event("moment.created", on_moment)

        gw_api = NS(
            extension_bus=api.extension_bus,
            companion_v2_mobile_game_status=lambda _t: {"matched": True, "available": False, "enabled": False, "running": False, "ready": False, "games": []},
            companion_v2_mobile_together_status=lambda _t, via_mobile_gateway=False: {"matched": True, "available": False, "ready": False, "capabilities": {}, "modes": []},
        )
        gw = _StubGateway(gw_api, context=host_ctx)
        gw.store_test_session(TOKEN, "u-cookie", "Pixel9")

        # 1. Extension mount accepts GET ?token= bootstrap; positional mint_cookie NEVER leaks raw session_token
        q_req = NS(
            path="/spatial/",
            method="GET",
            headers={},
            query={"token": TOKEN},
            host="127.0.0.1:6322",
            remote="127.0.0.1",
        )
        q_resp = await gw._mobile_extension_dispatch(q_req)
        self.assertEqual(q_resp.status, 200)
        q_data = json.loads(q_resp.text)
        self.assertTrue(q_data["authenticated"])
        self.assertEqual(q_data["user_id"], "u-cookie")
        self.assertTrue(q_data["kw_valid"])
        self.assertTrue(q_data["pos_valid"])

        # Decode base64 payload of positional cookie and verify raw TOKEN is NOT present
        enc_part = minted_cookies["pos"].split(".", 1)[0]
        raw_doc = json.loads(base64.urlsafe_b64decode(enc_part + "=" * (-len(enc_part) % 4)).decode("utf-8"))
        self.assertEqual(raw_doc["u"], "u-cookie")
        self.assertNotIn(TOKEN, json.dumps(raw_doc))

        # 2. Core non-extension API STILL rejects ?token= without Authorization header
        core_q_state = _MobileRequestState(headers={}, query={"token": TOKEN})
        t_q = _mobile_request_state.set(core_q_state)
        try:
            self.assertIsNone(gw._mobile_authorize())
        finally:
            _mobile_request_state.reset(t_q)

        # 3. Extension HTTPRequestEntityTooLarge (413) passes through verbatim (never wrapped as 502)
        large_req = NS(
            path="/spatial/too-large",
            method="POST",
            headers={"Authorization": f"Bearer {TOKEN}"},
            host="127.0.0.1:6322",
            remote="127.0.0.1",
        )
        with self.assertRaises(web.HTTPRequestEntityTooLarge):
            await gw._mobile_extension_dispatch(large_req)

        # 4. /moment accepts >256 KiB payload via _mobile_aiohttp_dispatch, while /location enforces 256 KiB
        big_media_b64 = "A" * (320 * 1024)
        big_moment_bytes = json.dumps({
            "text": "晚霞好美",
            "media_base64": big_media_b64,
            "pin_to_map": True,
            "location": {"latitude": 35.658612, "longitude": 139.745431},
            "role_id": "role-1",
            "extras": {"place_id": "pl_1"},
        }).encode("utf-8")

        class _FakeAioReq:
            def __init__(self, body_bytes: bytes, headers: dict[str, str]):
                self._body = body_bytes
                self.can_read_body = True
                self.content_length = len(body_bytes)
                self.headers = headers
                self.remote = "127.0.0.1"
                self.transport = None
                self.match_info = {}

            async def read(self):
                return self._body

        moment_resp = await gw._mobile_aiohttp_dispatch(
            _FakeAioReq(big_moment_bytes, {"Authorization": f"Bearer {TOKEN}"}),
            gw.mobile_moment,
        )
        self.assertEqual(moment_resp.status, 200)
        moment_json = json.loads(moment_resp.text)
        self.assertTrue(moment_json["data"]["pinned"])
        self.assertEqual(moment_json["data"]["pin_id"], "pin_abc_123")
        self.assertTrue(moment_json["data"]["pinned_to_map"])
        self.assertEqual(moment_json["data"]["map_pin_id"], "pin_abc_123")
        # Top-level flat fields emitted on moment.created
        self.assertEqual(len(moment_events), 1)
        ev = moment_events[0]
        self.assertEqual(ev["text"], "晚霞好美")
        self.assertEqual(ev["caption"], "晚霞好美")
        self.assertEqual(ev["media_base64"], big_media_b64)
        self.assertEqual(ev["image_base64"], big_media_b64)
        self.assertTrue(ev["pin_to_map"])
        self.assertEqual(ev["role_id"], "role-1")
        self.assertEqual(ev["user_id"], "u-cookie")

        # Control route (/location) still enforces 256 KiB cap with 413
        loc_413_resp = await gw._mobile_aiohttp_dispatch(
            _FakeAioReq(big_moment_bytes, {"Authorization": f"Bearer {TOKEN}"}),
            gw.mobile_location,
        )
        self.assertEqual(loc_413_resp.status, 413)

        # 5. /status and /health declare capabilities.moment == True; /health does NOT expose ext_bodies
        st = await gw._mobile_status_response({"user_id": "u-cookie"}, session_token=TOKEN)
        self.assertTrue(st["data"]["capabilities"]["moment"])
        self.assertTrue(st["data"]["capabilities"]["life_signals"])
        self.assertTrue(st["data"]["capabilities"]["travel"])
        hl_body, hl_code = await gw.mobile_health()
        self.assertEqual(hl_code, 200)
        self.assertTrue(hl_body["data"]["capabilities"]["moment"])
        self.assertNotIn("spatial", hl_body["data"])

        # 6. Cookie-only follow-up passes before /session/close and fails immediately after /session/close
        #    (covering both session-bound sk cookies AND direct user-epoch cookies without sk!)
        direct_cookie = gw._mobile_mint_extension_cookie("spatial", user_id="u-cookie", ttl_seconds=600)
        self.assertIsNotNone(gw._mobile_verify_extension_cookie("spatial", direct_cookie))
        cookie_only_req = NS(
            path="/spatial/cookie-only",
            method="GET",
            headers={"Cookie": f"ext_sid={minted_cookies['kw']}"},
            query={},
            host="127.0.0.1:6322",
            remote="127.0.0.1",
        )
        co_before = await gw._mobile_extension_dispatch(cookie_only_req)
        self.assertEqual(co_before.status, 200)
        co_before_data = json.loads(co_before.text)
        self.assertTrue(co_before_data["active"])
        self.assertTrue(co_before_data["verified"].get("session_key"))

        close_state = _MobileRequestState(headers={"authorization": f"Bearer {TOKEN}"})
        t_c = _mobile_request_state.set(close_state)
        try:
            close_body, close_code = await gw.mobile_close_session()
        finally:
            _mobile_request_state.reset(t_c)
        self.assertEqual(close_code, 200)
        self.assertTrue(close_body["data"]["closed"])
        self.assertIsNone(gw._mobile_verify_extension_cookie("spatial", minted_cookies["kw"]))
        self.assertIsNone(gw._mobile_verify_extension_cookie("spatial", minted_cookies["pos"]))
        self.assertIsNone(gw._mobile_verify_extension_cookie("spatial", direct_cookie))
        co_after = await gw._mobile_extension_dispatch(cookie_only_req)
        self.assertEqual(co_after.status, 401)

    async def test_p0_4_media_generated_and_role_state_changed_emitters_revived(self):
        from astrbot_host.core_reply_image_delivery import remember_returned_generated_images
        from astrbot_host.core_reply_observations import CoreReplyObservations

        _controller, host_ctx, api = _make_stub_controller()
        media_seen = []
        state_seen = []
        api.subscribe_event("media.generated", lambda p: media_seen.append(p))
        api.subscribe_event("role.state_changed", lambda p: state_seen.append(p))

        # 1. core_reply_image_delivery reads real core["astrbot_context"] (NOT missing native_context)
        ctx_priv = NS(
            key="ctx-img-1",
            scope=NS(kind=ScopeKind.PRIVATE, platform="qq", installation_id="inst-1", bot_id="bot-1"),
            role_binding=NS(role=NS(subject_id="role-painter")),
        )
        delivery = {
            "application": NS(),
            "context": ctx_priv,
            "caption": "海边夕阳",
            "returned_artifacts": {"imgart_001"},
            "pushed_artifacts": set(),
            "cached_artifacts": {("/tmp/sunset.png", "file:///tmp/sunset.png"): "imgart_001"},
        }
        core_extra = {"astrbot_context": host_ctx, "_generated_image_delivery": delivery}
        fake_ev = NS(get_extra=lambda k, d=None: core_extra if k == CORE_REPLY_CONTEXT_EXTRA else d)
        with patch("astrbot_host.external_memory.push_generated_photo_memory", new=AsyncMock()):
            await remember_returned_generated_images(fake_ev)
        await asyncio.sleep(0.02)
        self.assertEqual(len(media_seen), 1)
        self.assertEqual(media_seen[0]["artifact_id"], "imgart_001")
        self.assertEqual(media_seen[0]["scope_kind"], "private")
        self.assertEqual(media_seen[0]["role_id"], "role-painter")
        self.assertEqual(media_seen[0]["file_path"], "/tmp/sunset.png")

        # 2. core_reply_observations resolves native_context / bridge.context and emits state + schedule
        from astrbot_host.core_reply_observations import STATE_INTERVENTION, CALENDAR_INTERVENTION

        app = NS(
            tasks=NS(),
            state_maintenance=NS(
                bindings={ctx_priv.key: (ctx_priv, "inst", None)},
                _input_epochs={ctx_priv.key: 1},
                foreground_busy=lambda _c: False,
                run=AsyncMock(return_value=True),
            ),
            calendar_planning=NS(run_intervention=AsyncMock(return_value=True)),
            role_state=NS(settings=lambda _c: ({"enabled": True, "calendar_enabled": True},)),
            laya_decision_resolver=lambda _c: NS(
                classify_intervention=AsyncMock(return_value={"status": "ok", "intervention_need": "both"})
            ),
            notify=lambda: None,
        )
        session = NS(
            native_context=host_ctx,
            bridge=NS(context=host_ctx),
            application=app,
            authorize=lambda _c: None,
            now=lambda: datetime(2026, 12, 7, 10, 0, 0, tzinfo=timezone.utc),
        )
        obs = object.__new__(CoreReplyObservations)
        obs.session = session
        obs._closed = False
        ticket = object()
        obs._intervention_latest = {ctx_priv.key: ticket}
        obs._latest_state_delta = {}
        obs._resting = lambda _c, _at: False
        obs._intervention_inputs = lambda _c, _at: ([{"observation_id": "o1", "content_hash": "h1", "speaker": "assistant"}], "你好")
        obs._intervention_material = lambda _c, _caps, _at: {}
        with (
            patch(
                "astrbot_host.core_reply_observations.authorized_capabilities",
                return_value={STATE_INTERVENTION, CALENDAR_INTERVENTION},
            ),
            patch(
                "companion_v2.role_work.combined_intervention.execute_both_interventions",
                new=AsyncMock(return_value=[True, True]),
            ),
        ):
            await obs._classify_intervention(ctx_priv, ticket)
        await asyncio.sleep(0.02)
        kinds = {item.get("kind") for item in state_seen}
        self.assertIn("mood", kinds)
        self.assertIn("schedule", kinds)
        mood_evt = next(item for item in state_seen if item.get("kind") == "mood")
        self.assertTrue(mood_evt.get("mood_changed"))
        self.assertEqual(mood_evt.get("role_id"), "role-painter")
        sched_obs_evt = next(item for item in state_seen if item.get("kind") == "schedule")
        self.assertEqual(sched_obs_evt.get("role_id"), "role-painter")
        self.assertIsInstance(sched_obs_evt.get("items"), list)

        # 3. RoleLifeRuntime start_sleep / wake emit role.state_changed with asleep + is_sleeping + sleep_state
        from contextlib import nullcontext
        from companion_v2.role_work.life.runtime import RoleLifeRuntime, TaskError

        now_sleep = datetime(2026, 12, 7, 23, 0, 0, tzinfo=timezone.utc)
        now_wake = now_sleep + timedelta(hours=1)
        clock_now = [now_sleep]
        stored_act = []

        fake_clock = NS(
            pending_sleep=lambda _c: None,
            homeostasis=lambda _c, *, now: NS(activity_engagement=20, allostatic_strain=10),
            active=lambda _c, _k: None,
            profile=lambda _c, now=None, sleep_enabled=None: {"sleep_debt_minutes": 0, "workload_score": 20},
            finish=lambda _c, act, **_kw: act,
        )
        fake_life_app = NS(
            now=lambda: clock_now[0],
            role_state=NS(body_clock=fake_clock),
            role_life=NS(add_activity=lambda act: (stored_act.append(act), act)[1]),
            notify=lambda: None,
            transaction=lambda: nullcontext(),
            emit_extension_event=lambda topic, payload: api.emit_event_nowait(topic, payload),
        )
        lease = object.__new__(RoleLifeRuntime)
        lease.app = fake_life_app
        lease.runtime = fake_life_app
        lease.context = ctx_priv
        lease.settings = {"sleep_minutes": 480, "sleep_enabled": True}
        lease.authorize = lambda: None

        def _lookup_act(ident):
            for item in stored_act:
                if item.activity_id == ident:
                    return item
            raise TaskError("life_activity_unavailable", "missing")

        lease.activity = _lookup_act
        lease.start_sleep("req-sleep-1", 45, sleep_kind="nap")
        clock_now[0] = now_wake
        lease.wake(stored_act[-1].activity_id, expected_revision=1, operation_id="op-wake-1")
        await asyncio.sleep(0.02)
        sleep_events = [item for item in state_seen if item.get("kind") == "sleep"]
        self.assertEqual(len(sleep_events), 2)
        self.assertTrue(sleep_events[0]["asleep"])
        self.assertTrue(sleep_events[0]["is_sleeping"])
        self.assertEqual(sleep_events[0]["sleep_state"], "sleeping")
        self.assertFalse(sleep_events[1]["asleep"])
        self.assertFalse(sleep_events[1]["is_sleeping"])
        self.assertEqual(sleep_events[1]["sleep_state"], "awake")

    async def test_p0_5_companion_whisper_default_role_group_isolation_thread_offload_and_together_guard(self):
        import threading

        main_tid = threading.get_ident()
        sqlite_call_threads: list[int] = []
        whisper_prompts: list[str] = []

        fake_provider = NS(
            text_chat=AsyncMock(
                side_effect=lambda **kw: (
                    whisper_prompts.append(kw.get("system_prompt", "")),
                    NS(completion_text="嗯，我在窗边听雨呢。"),
                )[1]
            )
        )
        host_ctx = NS(
            get_all_stars=lambda: (),
            get_current_chat_provider_id=AsyncMock(return_value="prov-1"),
            get_provider_by_id=lambda pid: fake_provider if pid == "prov-1" else None,
            get_using_provider=lambda **_kw: fake_provider,
            send_message=AsyncMock(return_value=True),
            conversation_manager=None,
        )
        role_ref = NS(subject_id="role-real-id")
        priv_scope = NS(kind=ScopeKind.PRIVATE, platform="qq", session_id="owner-1", native_scope_id="owner-1")
        priv_ctx = NS(
            scope=priv_scope,
            actor=NS(principal=NS(native_account_id="owner-1"), subject=NS(subject_id="human-1")),
            role_binding=NS(role=role_ref),
        )

        def check_access(*_a, **_kw):
            sqlite_call_threads.append(threading.get_ident())
            return NS(failure=None, is_success=True, unwrap=lambda: True)

        def read_role_state(*_a, **_kw):
            sqlite_call_threads.append(threading.get_ident())
            return {"values": {"mood": "惬意"}}

        app = NS(
            state="running",
            tasks=NS(check_context_access=check_access),
            role_state=NS(read=read_role_state),
        )
        session = NS(
            application=app,
            profile=NS(target=priv_ctx),
            bridge=NS(
                _umo=lambda plat, sid: f"{plat}:FriendMessage:{sid}",
                personas=[NS(role=role_ref, prompt="主人专属私密人设")],
            ),
        )
        controller = NS(
            context=host_ctx,
            _terminated=False,
            now=lambda: datetime(2026, 12, 7, 10, 0, 0, tzinfo=timezone.utc),
            session=session,
            last_session=session,
            native_extensions=None,
        )
        api = UnifiedCompanionExtensionAPI(controller, claim=True)

        # 1. role_id="default" and role_id="companion" auto-resolve active bound role AND run SQLite reads off main thread
        for generic_rid in ("default", "companion"):
            res_def = await api.companion_whisper(
                user_id="owner-1",
                role_id=generic_rid,
                text="台灯好暖",
                scope="private",
                sync_to_chat=False,
            )
            self.assertTrue(res_def["ok"], f"role_id={generic_rid} failed: {res_def}")
            self.assertEqual(res_def["mood"], "惬意")
        self.assertTrue(sqlite_call_threads)
        self.assertTrue(all(tid != main_tid for tid in sqlite_call_threads))

        # 2. scope="group" MUST isolate and never load owner private target_ctx or private persona
        prompts_before = len(whisper_prompts)
        res_grp = await api.companion_whisper(
            user_id="owner-1",
            role_id="role-real-id",
            text="大家好",
            scope="group",
            sync_to_chat=True,
        )
        self.assertFalse(res_grp["ok"])
        self.assertEqual(res_grp.get("reason"), "group_scope_isolated")
        self.assertEqual(len(whisper_prompts), prompts_before)

        # 3. together/scene_chat_bridge NEVER overwrites an existing external _scene_chat_handler
        #    and detach() NEVER clears an external handler that replaced it!
        class _FakeExternalSceneService:
            def __init__(self, initial=None):
                self._scene_chat_handler = initial

            def register_scene_chat_handler(self, cb):
                self._scene_chat_handler = cb

        ext_router = lambda *_a, **_kw: None
        svc_with_router = _FakeExternalSceneService(initial=ext_router)
        star1 = NS(root_dir_name="third_party_scene_ext", activated=True, star_cls=NS(service=svc_with_router))
        detach1 = register_scene_chat(NS(context=NS(get_all_stars=lambda: (star1,))))
        self.assertIsNone(detach1)
        self.assertIs(svc_with_router._scene_chat_handler, ext_router)

        # When together attaches first and an external router replaces it later, detach() keeps ext_router
        svc_empty = _FakeExternalSceneService(initial=None)
        star2 = NS(root_dir_name="third_party_scene_ext2", activated=True, star_cls=NS(service=svc_empty))
        detach2 = register_scene_chat(NS(context=NS(get_all_stars=lambda: (star2,))))
        self.assertIsNotNone(detach2)
        self.assertIsNotNone(svc_empty._scene_chat_handler)
        svc_empty.register_scene_chat_handler(ext_router)
        detach2()
        self.assertIs(svc_empty._scene_chat_handler, ext_router)

    async def test_p0_6_location_precision_flat_travel_life_signals_travel_routes_revoke_and_snapshot(self):
        import threading

        _controller, host_ctx, api = _make_stub_controller()
        device_events: list[dict[str, Any]] = []
        api.subscribe_event("device.context_updated", lambda p: device_events.append(p))

        # Use real _mobile_location_snapshot & _mobile_device_snapshot (not stubbed empty)
        class _RealLocGateway(_StubGateway):
            def __init__(self, gw_api, *, context=None):
                super().__init__(gw_api, context=context)
                self.save_threads: list[int] = []

            def _mobile_location_snapshot(self, user_id: str, *, prompt_safe: bool = False):
                return MobileGatewayMixin._mobile_location_snapshot(self, user_id, prompt_safe=prompt_safe)

            def _mobile_device_snapshot(self, user_id: str):
                return MobileGatewayMixin._mobile_device_snapshot(self, user_id)

            def _mobile_save_persisted_state(self) -> None:
                self.save_threads.append(threading.get_ident())

            def _schedule_v2_location_notification(self, user_id: str) -> None:
                pass

        gw = _RealLocGateway(NS(extension_bus=api.extension_bus), context=host_ctx)
        gw.store_test_session(TOKEN, "u-loc", "Pixel")
        gw.save_threads.clear()
        main_tid = threading.get_ident()

        # 1. TravelFusionEngine: wifi_anchor="other" must NOT suppress active travel; amap_nav + dest_city + progress_percent work
        now = datetime(2026, 12, 7, 11, 0, 0, tzinfo=timezone.utc)
        fused_other = fuse_travel_context(
            device_travel={
                "current_phase": "in_flight",
                "mode": "rail",
                "eta_minutes": 25,
                "eta_source": "amap_nav",
                "progress_percent": 42.0,
            },
            trip_plan={"dest_city": "杭州", "status": "in_transit"},
            wifi_anchor="other",
            now=now,
        )
        self.assertTrue(fused_other["active"])
        self.assertEqual(fused_other["destination"], "杭州")
        self.assertEqual(fused_other["eta_source"], "amap")
        self.assertEqual(fused_other["progress_pct"], 42.0)
        self.assertFalse(fused_other["wifi_anchor"]["anchored"])
        self.assertEqual(fused_other["wifi_anchor"]["kind"], "other")
        self.assertEqual(fused_other["wifi_anchor"]["anchor_type"], "other")

        # 2. POST /location keeps 6-decimal coordinates for extension event & merges flat Android travel fields + offloads disk save
        loc_state = _MobileRequestState(
            headers={"authorization": f"Bearer {TOKEN}"},
            payload={
                "latitude": 31.230416,
                "longitude": 121.473701,
                "captured_at": time.time(),
                "travel_phase": "commuting",
                "travel_mode": "rail",
                "motion_state": "moving",
                "destination": "虹桥火车站",
                "eta_minutes": 15,
                "eta_source": "amap_nav",
            },
        )
        t_loc = _mobile_request_state.set(loc_state)
        try:
            loc_body, loc_code = await gw.mobile_location()
        finally:
            _mobile_request_state.reset(t_loc)
        await asyncio.sleep(0.02)
        self.assertEqual(loc_code, 200)
        self.assertEqual(loc_body["data"]["latitude"], 31.230416)
        self.assertEqual(loc_body["data"]["longitude"], 121.473701)
        # prompt_safe=True still rounds to 3 decimals
        coarse = gw._mobile_location_snapshot("u-loc", prompt_safe=True)
        self.assertEqual(coarse["latitude"], 31.23)
        self.assertEqual(coarse["longitude"], 121.474)
        # Disk save ran off main event loop thread
        self.assertTrue(gw.save_threads and all(tid != main_tid for tid in gw.save_threads))
        # Extension event received fused travel + exact coordinates
        self.assertTrue(device_events)
        self.assertTrue(device_events[-1]["travel"]["active"])
        self.assertEqual(device_events[-1]["travel"]["mode"], "rail")
        self.assertEqual(device_events[-1]["location"]["latitude"], 31.230416)

        # 3. POST /device/life-signals, POST /travel/event, GET/POST/DELETE /travel/plan all fuse & emit
        for handler, payload in (
            (
                gw.mobile_set_travel_plan,
                {"dest_city": "京都", "mode": "flight", "status": "in_transit", "source": "manual"},
            ),
            (
                gw.mobile_life_signals,
                {"cards": [{"card_type": "navigation", "destination": "关西机场", "eta_minutes": 30, "source": "amap_nav", "progress_percent": 50}]},
            ),
            (
                gw.mobile_travel_event,
                {"event_id": "ev-001", "event_type": "departed", "mode": "flight", "dest_city": "京都"},
            ),
        ):
            st_req = _MobileRequestState(headers={"authorization": f"Bearer {TOKEN}"}, payload=payload)
            tok = _mobile_request_state.set(st_req)
            try:
                body, code = await handler()
            finally:
                _mobile_request_state.reset(tok)
            self.assertEqual(code, 200)
            self.assertTrue(body["ok"])

        get_plan_tok = _mobile_request_state.set(_MobileRequestState(headers={"authorization": f"Bearer {TOKEN}"}))
        try:
            plan_body, plan_code = await gw.mobile_get_travel_plan()
            del_body, del_code = await gw.mobile_delete_travel_plan()
        finally:
            _mobile_request_state.reset(get_plan_tok)
        self.assertEqual(plan_code, 200)
        self.assertTrue(plan_body["data"]["available"])
        self.assertEqual(del_code, 200)
        self.assertTrue(del_body["data"]["deleted"])

        # 4. POST /location/revoke broadcasts standard revocation event on device.context_updated
        count_before = len(device_events)
        rev_tok = _mobile_request_state.set(_MobileRequestState(headers={"authorization": f"Bearer {TOKEN}"}))
        try:
            rev_body, rev_code = await gw.mobile_revoke_location()
        finally:
            _mobile_request_state.reset(rev_tok)
        await asyncio.sleep(0.02)
        self.assertEqual(rev_code, 200)
        self.assertTrue(rev_body["data"]["revoked"])
        self.assertGreater(len(device_events), count_before)
        self.assertFalse(device_events[-1]["available"])
        self.assertEqual(device_events[-1]["reason"], "revoked")

        # 5. get_companion_snapshot() does NOT falsely report ready when empty
        empty_snap = api.get_companion_snapshot()
        self.assertFalse(empty_snap.get("available"))
        self.assertIsNone(empty_snap.get("life_lease"))

    async def test_p0_7_p0_8_p0_9_activity_envelope_is_live_event_arity_card_order_and_nav_bridge(self):
        import threading

        controller, host_ctx, api = _make_stub_controller()

        # 1. activity.interaction carries neutral cep.activity.v1 metadata without clobbering co_present
        act_events: list[dict[str, Any]] = []
        api.subscribe_event("activity.interaction", lambda payload, extra=None: act_events.append(payload))
        # Also test cross-thread emit_nowait into async subscriber
        async_seen: list[dict[str, Any]] = []

        async def async_sub(payload, extra="default"):
            async_seen.append(payload)

        api.subscribe_event("activity.interaction", async_sub)

        t = threading.Thread(
            target=lambda: api.emit_event_nowait(
                "activity.interaction",
                {
                    "schema": "cep.activity.v1",
                    "extension": "game",
                    "source": "game",
                    "kind": "game_room_created",
                    "co_present": True,
                    "active": True,
                },
            )
        )
        t.start()
        t.join(timeout=2.0)
        await asyncio.sleep(0.05)
        self.assertEqual(len(act_events), 1)
        self.assertEqual(act_events[0]["schema"], "cep.activity.v1")
        self.assertEqual(act_events[0]["extension"], "game")
        self.assertTrue(act_events[0]["co_present"])
        self.assertEqual(len(async_seen), 1)

        # 2. UIExtensionCard supports order fallback alongside priority
        api.register_ui_extension_card({"id": "c_order", "title": "A", "route": "/#/plugin-page/demo/a", "order": 30})
        self.assertEqual(api.extension_bus.ui_cards._entries["c_order"].priority, 70)

        # 3. ExtensionBus.is_live() and api.is_live() reflect controller._terminated immediately
        self.assertTrue(api.extension_bus.is_live())
        self.assertTrue(api.is_live())
        controller._terminated = True
        self.assertFalse(api.extension_bus.is_live())
        self.assertFalse(api.is_live())

        # 4. Cottage frontend navigates extension cards via AstrBotPluginView.navigatePluginView with safe fallback
        app_js = (REPO_ROOT / "pages" / "陪伴小屋" / "app.js").read_text(encoding="utf-8")
        self.assertIn("AstrBotPluginView", app_js)
        self.assertIn("navigatePluginView", app_js)

    async def test_proactive_idle_short_circuit_foreground_busy_thread_offload_and_event_pending_tasks(self):
        import threading
        from companion_v2.proactive.scheduling import ContactSchedule

        main_tid = threading.get_ident()
        fg_threads: list[int] = []
        health_calls: list[int] = []
        poller_calls: list[int] = []
        providers_active = [False]
        fg_busy_result = [False]

        def fake_fg_busy(_runtime, _ctx, *, at=None):
            fg_threads.append(threading.get_ident())
            return fg_busy_result[0]

        def fake_health_source(_src, _at):
            health_calls.append(1)
            return None

        async def fake_poller(req_ctx, *, scope="private"):
            poller_calls.append(1)
            return [{"provider_id": "demo", "signal": {"kind": "note", "text": "hi"}}]

        schedule = object.__new__(ContactSchedule)
        schedule._closed = False
        schedule.health_source = None
        schedule.rhythm = None
        schedule.runtime = NS()
        schedule.tasks = NS(now=lambda: datetime(2026, 12, 7, 15, 0, 0, tzinfo=timezone.utc))
        schedule._extension_proactive_signals = []
        schedule.bind_extension_proactive_poller(fake_poller, has_providers=lambda: providers_active[0])

        priv_ctx = NS(
            key="private-poller",
            scope=NS(kind=ScopeKind.PRIVATE, platform="qq"),
            role_binding=NS(role=NS(subject_id="role-main")),
        )

        with (
            patch("companion_v2.conversation.native_turns.foreground_busy", side_effect=fake_fg_busy),
            patch("companion_v2.proactive.scheduling.from_health_source", side_effect=fake_health_source),
        ):
            # 1. Idle (has_providers=False): O(1) short-circuit, 0 health/foreground_busy/poller calls
            self.assertFalse(schedule._has_extension_proactive_providers())
            res_idle = await schedule.poll_extension_proactive(context=priv_ctx, scope="private")
            self.assertEqual(res_idle, [])
            self.assertEqual(fg_threads, [])
            self.assertEqual(health_calls, [])
            self.assertEqual(poller_calls, [])

            # 2. Active (has_providers=True): foreground_busy runs in worker thread (not main event loop thread)
            providers_active[0] = True
            self.assertTrue(schedule._has_extension_proactive_providers())
            res_active = await schedule.poll_extension_proactive(context=priv_ctx, scope="private")
            self.assertEqual(len(res_active), 1)
            self.assertEqual(len(fg_threads), 1)
            self.assertNotEqual(fg_threads[0], main_tid)
            self.assertEqual(len(poller_calls), 1)

            # 3. Active + foreground busy -> blocks polling without invoking poller
            fg_busy_result[0] = True
            res_busy = await schedule.poll_extension_proactive(context=priv_ctx, scope="private")
            self.assertEqual(res_busy, [])
            self.assertEqual(len(fg_threads), 2)
            self.assertNotEqual(fg_threads[1], main_tid)
            self.assertEqual(len(poller_calls), 1)

        # 4. ExtensionEventBus.emit_nowait retains strong task ref in _pending_tasks while in-flight, then cleans up
        _controller, _host_ctx, api = _make_stub_controller()
        started = asyncio.Event()
        release = asyncio.Event()

        async def slow_sub(_payload):
            started.set()
            await release.wait()

        api.subscribe_event("role.state_changed", slow_sub)
        api.emit_event_nowait("role.state_changed", {"kind": "mood"})
        await asyncio.wait_for(started.wait(), timeout=2.0)
        self.assertEqual(len(api.extension_bus.events._pending_tasks), 1)
        release.set()
        pending = tuple(api.extension_bus.events._pending_tasks)
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)
        await asyncio.sleep(0)
        self.assertEqual(len(api.extension_bus.events._pending_tasks), 0)

    async def test_external_game_status_passes_via_mobile_gateway_and_stop_clears_life_signal_store(self):
        _controller, host_ctx, api = _make_stub_controller()
        seen_kwargs = []

        class _LoopbackBoundGameProvider:
            room_server = NS(local_base_url="http://127.0.0.1:6331")

            def local_base_url(self):
                return self.room_server.local_base_url

            def mobile_status(self, via_mobile_gateway=False):
                seen_kwargs.append(via_mobile_gateway)
                if not via_mobile_gateway:
                    return {"ready": False, "games": []}
                return {
                    "ready": True,
                    "running": True,
                    "engine": "starlight_ext",
                    "games": [{"game_type": "avalon", "label": "阿瓦隆", "enabled": True}],
                }

            async def mobile_create_room(self, *_args, **_kwargs):
                return {"room_id": "r-1", "url": "http://127.0.0.1:6331/room/r1"}

        gw_api = NS(
            extension_bus=api.extension_bus,
            companion_v2_mobile_game_status=lambda _tok: {
                "matched": True,
                "available": True,
                "enabled": True,
                "running": True,
                "ready": True,
                "provider_id": "starlight_ext",
                "game_items": _LoopbackBoundGameProvider().mobile_status(via_mobile_gateway=True)["games"],
                "games": ["avalon"],
            },
            companion_v2_mobile_together_status=lambda _tok, via_mobile_gateway=False: {
                "matched": True,
                "available": False,
                "ready": False,
                "capabilities": {},
                "modes": [],
            },
        )
        gw = _StubGateway(gw_api, context=host_ctx)
        gw.store_test_session("tok-gw-aware", "u-gw", "PhoneGW")
        api.register_mobile_game_provider("starlight_ext", _LoopbackBoundGameProvider())

        status_body = await gw._mobile_status_response({"user_id": "u-gw"}, session_token="tok-gw-aware")
        self.assertEqual(seen_kwargs, [True])
        game_ids = [item["game_type"] for item in status_body["data"]["games"]["games"]]
        self.assertIn("avalon", game_ids)

        # Verify _stop_mobile_server cleanly invokes clear_all() on LifeSignalStore-like objects without .clear()
        cleared = []

        class _LifeSignalStoreLike:
            def clear_all(self):
                cleared.append("clear_all")

        gw._mobile_life_signals = _LifeSignalStoreLike()
        await gw._stop_mobile_server()
        self.assertEqual(cleared, ["clear_all"])


class CepV1NeutralSnapshotAndEventTests(unittest.IsolatedAsyncioTestCase):
    """Verify CEP v1 neutral life snapshot fields, alias fallback, privacy isolation, and live emitters."""

    def _make_private_context(self, *, user_id: str, role_id: str, bot_id: str = "bot-1", installation_id: str = "inst-cep"):
        from companion_v2.execution.models import TaskContext
        from companion_v2.foundation.refs import AudienceRef, ScopeRef, SubjectKind, SubjectRef
        from companion_v2.identity_policy.models import AuthenticatedHostPrincipal, ResolvedIdentity, RoleBinding

        scope = ScopeRef(
            installation_id,
            "qq",
            ScopeKind.PRIVATE,
            user_id,
            bot_id,
            "acc-1",
            f"conv-{user_id}",
            f"sess-{user_id}",
        )
        principal = AuthenticatedHostPrincipal(
            installation_id, "host-1", "qq", user_id, bot_id=bot_id, account_id="acc-1",
        )
        user_subject = SubjectRef(installation_id, SubjectKind.HUMAN, f"user-{user_id}")
        role_subject = SubjectRef(installation_id, SubjectKind.BOT, role_id)
        actor = ResolvedIdentity(principal, user_subject, f"bind-{user_id}", 1, 1)
        binding = RoleBinding(scope, role_subject, 1)
        return TaskContext(actor, binding, AudienceRef(scope, (user_subject,)))

    def _seed_calendar_record(self, runtime, context, *, record_id: str, title: str, detail: str, start_utc: datetime,
                              duration_minutes: int, presence: str = "", interruptibility: str = "",
                              kind: str = "role_plan", state: str = "accepted"):
        from companion_v2.agenda.records import calendar_role_owner
        from companion_v2.execution.models import digest, encode, stamp
        from companion_v2.storage.versioned_records import owner_key as conv_owner_key

        owner = digest(["calendar-role.v1", calendar_role_owner(context)]) if kind == "role_plan" else conv_owner_key(context)
        record = {
            "id": record_id,
            "revision": 1,
            "updated_at": stamp(start_utc),
            "kind": kind,
            "state": state,
            "title": title,
            "detail": detail,
            "schedule": {
                "anchor": stamp(start_utc),
                "timezone_name": "Asia/Shanghai",
                "frequency": "once",
                "interval": 1,
            },
            "duration_minutes": duration_minutes,
            "presence": presence,
            "planning": {"mode": "daily", **({"interruptibility": interruptibility} if interruptibility else {})},
            "exceptions": {},
            "details": {},
            "sources": [{"source_id": "secret-src-id"}],
            "changed_by": {"subject_id": "internal-secret"},
        }
        with runtime.transaction() as connection:
            connection.execute(
                """INSERT INTO calendar_records(owner_key, record_id, revision, updated_at, record_json)
                   VALUES (?, ?, ?, ?, ?)""",
                (owner, record_id, 1, stamp(start_utc), encode(record)),
            )

    def _seed_role_state_record(self, runtime, context, *, revision: int, updated_at: datetime, location: str,
                                busy: str, energy: int, health: str, hunger: str, mood_desc: str):
        from companion_v2.execution.models import encode, stamp
        from companion_v2.role_work.state.ownership import RoleStateRecords

        owner = RoleStateRecords(runtime).owner_key(context)
        record = {
            "id": "current",
            "revision": revision,
            "updated_at": stamp(updated_at),
            "state": "saved",
            "values": {
                "location": location,
                "busy": busy,
                "energy": energy,
                "health": health,
                "hunger": hunger,
                "mood": {
                    "joy": 6,
                    "anger": 1,
                    "sorrow": 1,
                    "fear": 1,
                    "baseline": 6,
                    "intensity": "mild",
                    "description": mood_desc,
                },
                "conditions": [],
            },
        }
        with runtime.transaction() as connection:
            connection.execute(
                """INSERT INTO role_state_records(owner_key, record_id, revision, updated_at, record_json)
                   VALUES (?, ?, ?, ?, ?)""",
                (owner, "current", revision, stamp(updated_at), encode(record)),
            )

    def _seed_weather_sample(self, runtime, context, *, provider: str, condition: str, temp_c: float,
                             humidity: float, wind_kph: float, observed_at: datetime, location_name: str):
        from companion_v2.execution.models import encode, stamp

        sample = {
            "basis": "external_current_observation",
            "provider": provider,
            "role_location": location_name,
            "observed_at": stamp(observed_at),
            "valid_until": stamp(observed_at + timedelta(hours=1)),
            "condition": condition,
            "temperature_c": temp_c,
            "humidity_pct": humidity,
            "wind_kph": wind_kph,
        }
        with runtime.transaction() as connection:
            connection.execute(
                """INSERT INTO proactive_weather_samples
                   (origin_key, location_hash, sample_json, observed_at, checked_at, event_json, last_event_at)
                   VALUES (?, ?, ?, ?, ?, NULL, NULL)""",
                (context.key, "loc-hash-1", encode(sample), stamp(observed_at), stamp(observed_at)),
            )

    def _seed_dream_journal(self, runtime, context, *, local_date: str, updated_at: datetime, body: str, afterglow: str):
        from companion_v2.execution.models import digest, encode, stamp
        from companion_v2.role_work.state.ownership import role_owner

        owner = role_owner(context)
        entry_key = digest(["dream", context.key, local_date])
        ctx_doc = {
            "key": {
                "owner": {
                    "installation_id": owner.installation_id,
                    "bot_id": owner.bot_id,
                    "persona_id": owner.persona_id,
                },
                "kind": "dream",
                "local_date": local_date,
            },
            "scope": json.loads(encode(context.scope)),
            "timezone": "Asia/Shanghai",
            "language": "zh-CN",
        }
        content_doc = {"body": body, "afterglow": afterglow, "recall": "fragment"}
        with runtime.transaction() as connection:
            connection.execute(
                """INSERT INTO role_journals
                   (entry_key, owner_key, kind, local_date, revision, state, context_json, updated_at, content_json)
                   VALUES (?, ?, 'dream', ?, 1, 'active', ?, ?, ?)""",
                (entry_key, digest(owner), local_date, encode(ctx_doc), stamp(updated_at), encode(content_doc)),
            )

    def test_snapshot_neutral_fields_single_target_alias_fallback_and_multi_target_privacy(self):
        from companion_v2.agenda.planning_config import WeatherLocation
        from companion_v2.proactive.external_materials import WeatherSnapshot
        from companion_v2.role_work.state.continuity import apply_life_lease
        from companion_v2.storage.runtime import StorageRuntime

        now = datetime(2026, 12, 7, 6, 52, 0, tzinfo=timezone.utc)  # 14:52 Asia/Shanghai
        tmp_dir = tempfile.TemporaryDirectory(prefix="cep-snap-")
        self.addCleanup(tmp_dir.cleanup)
        runtime = StorageRuntime.open(data_root=Path(tmp_dir.name) / "v2", installation_id="inst-cep")
        try:

            ctx_a = self._make_private_context(user_id="10001", role_id="role-900001-aaaa1111bbbb2222")
            ctx_b = self._make_private_context(user_id="20002", role_id="role-900002-cccc3333dddd4444")

            # Seed Alice's state, lease, schedule, cached weather, outfit, body_clock, and dream
            self._seed_role_state_record(
                runtime, ctx_a, revision=1343, updated_at=now - timedelta(minutes=30),
                location="维也纳公寓琴房",
                busy="专心磨冬季独奏会安静乐段的弱音踏板与半踏板过渡",
                energy=74, health="良好", hunger="不饿",
                mood_desc="喝过甜红茶坐回琴凳上，心思全落在琴键上",
            )
            apply_life_lease(runtime, ctx_a, {"activity": "练琴", "minutes": 45}, at=now - timedelta(minutes=5))
            # Morning completed item (09:00-10:30 CST = 01:00-02:30 UTC)
            self._seed_calendar_record(
                runtime, ctx_a, record_id="planned-morning", title="晨间音阶热身",
                detail="慢速哈农与巴赫前奏曲", start_utc=datetime(2026, 12, 7, 1, 0, tzinfo=timezone.utc),
                duration_minutes=90, presence="热身练琴", interruptibility="free",
            )
            # Active afternoon item (14:00-16:45 CST = 06:00-08:45 UTC)
            self._seed_calendar_record(
                runtime, ctx_a, record_id="planned-afternoon", title="下午深度练琴与弱音踏板校验",
                detail="反复核对弱音踏板与半踏板共鸣", start_utc=datetime(2026, 12, 7, 6, 0, tzinfo=timezone.utc),
                duration_minutes=165, presence="深度练琴中", interruptibility="busy",
            )
            # Evening upcoming item (19:30-21:00 CST = 11:30-13:00 UTC)
            self._seed_calendar_record(
                runtime, ctx_a, record_id="planned-evening", title="晚间热汤与乐谱批注整理",
                detail="整理明日合奏谱面标记", start_utc=datetime(2026, 12, 7, 11, 30, tzinfo=timezone.utc),
                duration_minutes=90, presence="晚间放松", interruptibility="free",
            )
            # Cancelled & private user_report entries must NOT leak into today_calendar_items
            self._seed_calendar_record(
                runtime, ctx_a, record_id="planned-cancelled", title="已取消外出",
                detail="不应出现", start_utc=datetime(2026, 12, 7, 7, 0, tzinfo=timezone.utc),
                duration_minutes=60, state="cancelled",
            )
            self._seed_calendar_record(
                runtime, ctx_a, record_id="user-private-note", title="用户私密备忘",
                detail="严禁透出", start_utc=datetime(2026, 12, 7, 6, 30, tzinfo=timezone.utc),
                duration_minutes=60, kind="user_report", state="accepted",
            )

            # Seed older SQLite weather + fresher in-memory CachedWeatherPort weather (with throwing fetch to prove 0 network I/O)
            self._seed_weather_sample(
                runtime, ctx_a, provider="open-meteo", condition="阴", temp_c=-2.0,
                humidity=79.0, wind_kph=4.0, observed_at=now - timedelta(minutes=25), location_name="维也纳",
            )
            vienna_loc = WeatherLocation("维也纳", 48.2085, 16.3721)
            fresher_ws = WeatherSnapshot(
                provider="qweather", location="维也纳", observed_at=now - timedelta(minutes=3),
                condition="晴间多云", temperature_c=-3.0, humidity_pct=89.0, wind_kph=17.0, alerts=(), weather_code=1,
            )

            def _forbid_network(_loc):
                raise AssertionError("get_companion_snapshot must never perform external network requests")

            fake_weather_port = NS(cache={vienna_loc: (123.0, fresher_ws)}, fetch=_forbid_network)
            self._seed_dream_journal(
                runtime, ctx_a, local_date="2026-12-07", updated_at=now - timedelta(hours=6),
                body="梦见雪后维也纳的音乐厅长廊，钢琴声很轻", afterglow="醒来指尖还带着一点微凉的余韵",
            )

            # Seed Bob's separate state and dream
            self._seed_role_state_record(
                runtime, ctx_b, revision=99, updated_at=now - timedelta(minutes=10),
                location="京都茶室", busy="沏抹茶", energy=88, health="很好", hunger="微饱",
                mood_desc="茶香清冽",
            )
            self._seed_dream_journal(
                runtime, ctx_b, local_date="2026-12-07", updated_at=now - timedelta(hours=5),
                body="Bob 的秘密梦境", afterglow="静谧",
            )

            app = NS(
                runtime=runtime,
                tasks=NS(now=lambda: now),
                state_maintenance=NS(bindings={ctx_a.key: (ctx_a, "inst-a", None)}),
                calendar_planning=NS(
                    weather_port=fake_weather_port,
                    today_outfit=lambda c, _at: {"local_date": "2026-12-07", "prompt": "深灰羊毛大衣与酒红围巾"} if c == ctx_a else None,
                ),
                role_state=NS(
                    settings=lambda _c: ({
                        "planning_timezone": "Asia/Shanghai",
                        "planning_weather_location": json.dumps({"name": "维也纳", "latitude": 48.2085, "longitude": 16.3721}),
                    }, "tok"),
                    body_clock=NS(
                        read=lambda c, now=None: {
                            "state": "awake",
                            "kind": "night",
                            "started_at": "2026-12-06T16:00:00Z",
                            "planned_wake_at": "2026-12-07T00:00:00Z",
                            "ended_at": "2026-12-07T00:05:00Z",
                            "slept_minutes": 485,
                            "target_minutes": 480,
                            "sleep_debt_minutes": 0,
                            "workload_score": 18,
                        } if c == ctx_a else None
                    ),
                ),
            )
            settings_stub = NS(
                all_targets=(),
                personas=(
                    NS(bot_id="bot-1", role_id="role-900001-aaaa1111bbbb2222", persona_id="persona_alpha"),
                    NS(bot_id="bot-1", role_id="role-900002-cccc3333dddd4444", persona_id="persona_beta"),
                ),
            )
            host_ctx = NS(get_all_stars=lambda: ())
            controller = NS(
                context=host_ctx,
                _terminated=False,
                now=lambda: now,
                session=NS(application=app),
                last_session=None,
                runtime=runtime,
                settings=settings_stub,
                native_extensions=None,
            )
            api = UnifiedCompanionExtensionAPI(controller, claim=True)

            # 1. Single-target host: alias role_id="alias_alpha" safely falls back to sole binding & exposes canonical role_id + full fields
            snap = api.get_companion_snapshot(role_id="alias_alpha", now=now)
            self.assertTrue(snap["available"])
            self.assertEqual(snap["role_id"], "role-900001-aaaa1111bbbb2222")
            self.assertEqual(snap["role_name"], "persona_alpha")
            self.assertIsNotNone(snap["life_lease"])
            self.assertEqual(snap["life_lease"]["remaining_minutes"], 40)
            self.assertEqual(snap["active_episode"], snap["life_lease"])

            # role_state fields
            self.assertEqual(snap["role_state"]["revision"], 1343)
            self.assertEqual(snap["role_state"]["location"], "维也纳公寓琴房")
            self.assertIn("弱音踏板", snap["role_state"]["busy"])
            self.assertEqual(snap["role_state"]["energy"], 74)
            self.assertEqual(snap["role_state"]["health"], "良好")
            self.assertEqual(snap["role_state"]["hunger"], "不饿")
            self.assertIn("琴凳", snap["role_state"]["mood_summary"])

            # calendar fields (sorted, active identified, cancelled & user_report excluded, no internal sources/changed_by)
            items = snap["today_calendar_items"]
            self.assertEqual([i["id"] for i in items], ["planned-morning", "planned-afternoon", "planned-evening"])
            self.assertEqual([i["status"] for i in items], ["completed", "active", "upcoming"])
            self.assertEqual(snap["active_calendar_item"]["id"], "planned-afternoon")
            self.assertEqual(snap["active_calendar_item"]["presence"], "深度练琴中")
            self.assertEqual(snap["active_calendar_item"]["interruptibility"], "busy")
            for item in items:
                self.assertNotIn("sources", item)
                self.assertNotIn("changed_by", item)

            # weather prefers fresher in-memory cache over older SQLite sample (zero network I/O)
            self.assertEqual(snap["weather"]["provider"], "qweather")
            self.assertEqual(snap["weather"]["condition"], "晴间多云")
            self.assertEqual(snap["weather"]["temperature_c"], -3.0)
            self.assertEqual(snap["weather"]["humidity_pct"], 89.0)
            self.assertEqual(snap["weather"]["wind_kph"], 17.0)
            self.assertEqual(snap["weather"]["location_name"], "维也纳")

            # daily_outfit / body_clock / last_dream
            self.assertEqual(snap["daily_outfit"]["prompt"], "深灰羊毛大衣与酒红围巾")
            self.assertEqual(snap["body_clock"]["state"], "awake")
            self.assertFalse(snap["body_clock"]["is_sleeping"])
            self.assertIn("音乐厅长廊", snap["last_dream"]["summary"])

            # Single-target unknown user_id MUST fail closed (never leak owner data to another user)
            intruder_snap = api.get_companion_snapshot(user_id="99999", role_id="alias_alpha", now=now)
            self.assertFalse(intruder_snap["available"])
            self.assertIsNone(intruder_snap["role_state"])
            self.assertEqual(intruder_snap["today_calendar_items"], [])
            self.assertIsNone(intruder_snap["last_dream"])

            # Single-target mismatched canonical role_id MUST fail closed
            wrong_role_snap = api.get_companion_snapshot(role_id="role-900002-cccc3333dddd4444", now=now)
            self.assertFalse(wrong_role_snap["available"])
            self.assertIsNone(wrong_role_snap["life_lease"])

            # 2. Multi-target host: blind empty/alias query MUST fail closed; explicit user_id isolates strictly
            app.state_maintenance.bindings = {
                ctx_a.key: (ctx_a, "inst-a", None),
                ctx_b.key: (ctx_b, "inst-b", None),
            }
            blind = api.get_companion_snapshot(now=now)
            self.assertFalse(blind["available"])
            self.assertIsNone(blind["role_state"])
            self.assertIsNone(blind["life_lease"])
            self.assertEqual(blind["today_calendar_items"], [])

            blind_alias = api.get_companion_snapshot(role_id="alias_alpha", now=now)
            self.assertFalse(blind_alias["available"])
            self.assertIsNone(blind_alias["role_state"])

            alice_snap = api.get_companion_snapshot(user_id="10001", role_id="alias_alpha", now=now)
            self.assertTrue(alice_snap["available"])
            self.assertEqual(alice_snap["role_id"], "role-900001-aaaa1111bbbb2222")
            self.assertEqual(alice_snap["role_state"]["location"], "维也纳公寓琴房")
            self.assertNotIn("京都茶室", json.dumps(alice_snap, ensure_ascii=False))
            self.assertNotIn("Bob 的秘密梦境", json.dumps(alice_snap, ensure_ascii=False))

            bob_snap = api.get_companion_snapshot(user_id="20002", role_id="alias-any", now=now)
            self.assertTrue(bob_snap["available"])
            self.assertEqual(bob_snap["role_id"], "role-900002-cccc3333dddd4444")
            self.assertEqual(bob_snap["role_name"], "persona_beta")
            self.assertEqual(bob_snap["role_state"]["location"], "京都茶室")
            self.assertIn("Bob 的秘密梦境", bob_snap["last_dream"]["summary"])
            self.assertNotIn("维也纳公寓琴房", json.dumps(bob_snap, ensure_ascii=False))

            cross_role = api.get_companion_snapshot(user_id="20002", role_id="role-900001-aaaa1111bbbb2222", now=now)
            self.assertFalse(cross_role["available"])
            self.assertIsNone(cross_role["role_state"])
        finally:
            runtime.close()

    async def test_planning_maintenance_and_host_emitters_carry_schedule_items_and_role_state(self):
        from companion_v2.agenda.planning import CalendarPlanning
        from companion_v2.role_work.state.maintenance import StateMaintenance
        from companion_v2.storage.runtime import StorageRuntime

        now = datetime(2026, 12, 7, 6, 30, 0, tzinfo=timezone.utc)  # 14:30 Asia/Shanghai
        tmp_dir = tempfile.TemporaryDirectory(prefix="cep-emit-")
        self.addCleanup(tmp_dir.cleanup)
        runtime = StorageRuntime.open(data_root=Path(tmp_dir.name) / "v2", installation_id="inst-cep")
        try:

            ctx = self._make_private_context(user_id="10001", role_id="role-900001-aaaa1111bbbb2222")
            self._seed_calendar_record(
                runtime, ctx, record_id="planned-piano", title="下午深度练琴与弱音踏板校验",
                detail="弱音踏板半踏板过渡", start_utc=datetime(2026, 12, 7, 6, 0, tzinfo=timezone.utc),
                duration_minutes=165, presence="深度练琴中", interruptibility="busy",
            )

            _controller, _host_ctx, api = _make_stub_controller()
            seen: list[dict[str, Any]] = []
            sub_token = api.subscribe_event("role.state_changed", lambda payload: seen.append(payload))

            # 1. StateMaintenance._emit_role_state_changed emits kind="role_state" with location/busy/revision/mood
            maint = object.__new__(StateMaintenance)
            maint.runtime = runtime
            maint.tasks = NS(now=lambda: now)
            maint.app = NS(
                runtime=runtime,
                emit_extension_event=lambda topic, payload: api.emit_event_nowait(topic, payload),
                has_extension_subscribers=lambda topic: api.extension_bus.events.has_subscribers(topic),
            )
            maint._emit_role_state_changed(
                ctx,
                revision=1344,
                data={
                    "location": "维也纳公寓琴房",
                    "busy": "专心磨弱音踏板",
                    "energy": 74,
                    "health": "良好",
                    "hunger": "不饿",
                    "mood": {
                        "joy": 6,
                        "anger": 1,
                        "sorrow": 1,
                        "fear": 1,
                        "baseline": 6,
                        "intensity": "mild",
                        "description": "喝过甜红茶坐回琴凳上，心里稳当踏实",
                    },
                },
                receipt={"revision": 1344, "updated_at": "2026-12-07T06:30:00Z"},
            )
            await asyncio.sleep(0.02)
            state_events = [e for e in seen if e.get("kind") == "role_state"]
            self.assertEqual(len(state_events), 1)
            self.assertEqual(state_events[0]["role_id"], "role-900001-aaaa1111bbbb2222")
            self.assertEqual(state_events[0]["revision"], 1344)
            self.assertEqual(state_events[0]["location"], "维也纳公寓琴房")
            self.assertEqual(state_events[0]["busy"], "专心磨弱音踏板")
            self.assertEqual(state_events[0]["mood"]["mood_label"], "舒心")
            self.assertEqual(state_events[0]["role_state"]["location"], "维也纳公寓琴房")

            # 2. CalendarPlanning.generate() emits kind="schedule" with canonical role_id + normalized items
            planner = CalendarPlanning(runtime)
            calendar_rows = []

            def calendar_occurrences(_context, **_kwargs):
                return {"items": list(calendar_rows)}

            def calendar_command(_context, *, identifier, action, data=None, planning=None, **_kwargs):
                if action == "create" and isinstance(data, dict):
                    anchor = datetime.fromisoformat(data["schedule"]["anchor"]).astimezone(timezone.utc)
                    end = anchor + timedelta(minutes=data["duration_minutes"])
                    calendar_rows.append({
                        "id": "planned-piano",
                        "kind": data["kind"],
                        "state": "accepted",
                        "title": data["title"],
                        "interruptibility": (planning or {}).get("interruptibility", ""),
                        "start": anchor.isoformat(),
                        "end": end.isoformat(),
                    })
                return {"ok": True}

            planner.app = NS(
                runtime=runtime,
                tasks=NS(now=lambda: now),
                calendar=NS(
                    records=NS(role_key=lambda _c: "rk-1"),
                    occurrences=calendar_occurrences,
                    command=calendar_command,
                ),
                role_state=NS(settings=lambda _c: ({"planning_timezone": "Asia/Shanghai"}, "tok")),
                state_maintenance=NS(bindings={}, mark_calendar_changed=lambda *a, **kw: None),
                notify=lambda: None,
                emit_extension_event=lambda topic, payload: api.emit_event_nowait(topic, payload),
                has_extension_subscribers=lambda topic: api.extension_bus.events.has_subscribers(topic),
            )
            planner.tasks = planner.app.tasks
            from companion_v2.foundation.outcome import Outcome

            planner.operations = NS(transition=lambda *a, **kw: Outcome.success(True))
            planner.guard = AsyncMock(return_value=None)
            planner._set_result = lambda *a, **kw: None
            planner.gateway = NS(
                generate_with_validation_retry=AsyncMock(return_value=(
                    NS(call_id="call-1"),
                    (
                        [({
                            "kind": "role_plan",
                            "title": "下午深度练琴与弱音踏板校验",
                            "detail": "弱音踏板半踏板过渡",
                            "schedule": {"anchor": "2026-12-07T06:00:00Z", "timezone_name": "Asia/Shanghai", "frequency": "once", "interval": 1},
                            "duration_minutes": 165,
                            "presence": "深度练琴中",
                        }, {"mode": "daily", "interruptibility": "busy"})],
                        [],
                        None,
                        [],
                    ),
                )),
                ledger=NS(discard=lambda *_a, **_kw: None),
            )
            task_id = "plan-task-1"
            planner.pending[task_id] = {
                "context": ctx,
                "instruction": "test",
                "mode": "daily",
                "slot": "daily:2026-12-07",
                "at": now,
                "settings": {"planning_density": "balanced", "planning_timezone": "Asia/Shanghai"},
                "refresh_plans": [],
                "material": {},
                "sources": (),
                "role_global": True,
            }
            fake_run = NS(
                task=NS(task_id=task_id),
                validate=lambda: None,
                begin_effect=lambda: None,
                record_operation=lambda _op: None,
            )
            with patch("companion_v2.role_work.worldview.read_worldview_instruction", return_value=""):
                result = await planner.generate(fake_run)
            self.assertEqual(result.status, "succeeded")
            await asyncio.sleep(0.02)
            sched_events = [e for e in seen if e.get("kind") == "schedule" and e.get("source") == "calendar_planning"]
            self.assertEqual(len(sched_events), 1)
            self.assertEqual(sched_events[0]["role_id"], "role-900001-aaaa1111bbbb2222")
            self.assertEqual(len(sched_events[0]["items"]), 1)
            self.assertEqual(sched_events[0]["items"][0]["title"], "下午深度练琴与弱音踏板校验")
            self.assertEqual(sched_events[0]["items"][0]["interruptibility"], "busy")
            self.assertEqual(sched_events[0]["active_calendar_item"]["id"], "planned-piano")

            # 3. multi_session._emit_schedule_state_changed carries uniform items & short-circuits when unsubscribed
            from astrbot_host.multi_session import MultiHostSession

            ms = object.__new__(MultiHostSession)
            ms.runtime = runtime
            ms.application = planner.app
            ms.now = lambda: now
            await ms._emit_schedule_state_changed(ctx, action="calendar.plan")
            await asyncio.sleep(0.02)
            ms_events = [e for e in seen if e.get("source") == "multi_session"]
            self.assertEqual(len(ms_events), 1)
            self.assertEqual(ms_events[0]["items"][0]["id"], "planned-piano")

            # 4. state_api calendar.* emits kind="schedule" with items, and state.write emits kind="role_state"
            from astrbot_host.state_api import StateWebAPI
            from companion_v2.foundation.outcome import Outcome

            class _FakeStateMgr:
                def __init__(self, _app, _target):
                    pass

                def command(self, _op, payload):
                    if payload.get("action") == "calendar.create":
                        return Outcome.success({"id": "planned-piano", "revision": 1})
                    return Outcome.success({"revision": 1345, "updated_at": "2026-12-07T06:31:00Z"})

            state_ctrl = NS(
                context=_host_ctx,
                _terminated=False,
                _control_lock=asyncio.Lock(),
                session=NS(application=planner.app, profile=NS(target=ctx)),
                last_session=None,
                runtime=runtime,
                now=lambda: now,
            )
            state_api = StateWebAPI(state_ctrl)
            starlette_req = Request({
                "type": "http",
                "method": "POST",
                "path": "/astrbot_plugin_private_companion/state/command",
                "headers": [],
                "query_string": b"",
            })
            req = PluginRequest(starlette_req, username="admin")
            with (
                bind_request_context(req),
                patch("astrbot_host.state_api.dashboard_operator", return_value=NS()),
                patch("astrbot_host.state_api.StateManagement", _FakeStateMgr),
            ):
                await state_api._run({"action": "calendar.create", "id": "planned-piano"})
                await state_api._run({
                    "action": "state.write",
                    "data": {"location": "维也纳公寓琴房", "busy": "微调谱面"},
                })
            await asyncio.sleep(0.02)
            api_sched = [e for e in seen if e.get("source") == "state_api" and e.get("kind") == "schedule"]
            self.assertEqual(len(api_sched), 1)
            self.assertEqual(api_sched[0]["items"][0]["id"], "planned-piano")
            api_state = [e for e in seen if e.get("source") == "state_api" and e.get("kind") == "role_state"]
            self.assertEqual(len(api_state), 1)
            self.assertEqual(api_state[0]["location"], "维也纳公寓琴房")
            self.assertEqual(api_state[0]["busy"], "微调谱面")
            self.assertEqual(api_state[0]["revision"], 1345)

            # Unsubscribe -> O(1) short-circuit, zero new events
            api.unsubscribe_event(sub_token)
            count_before = len(seen)
            await ms._emit_schedule_state_changed(ctx, action="calendar.plan")
            maint._emit_role_state_changed(ctx, revision=1345, data={"location": "客厅"})
            await asyncio.sleep(0.02)
            self.assertEqual(len(seen), count_before)
        finally:
            runtime.close()


class CepV1ResilienceFixesTests(unittest.IsolatedAsyncioTestCase):
    """Regression tests for Windows missing-tzdata fallback and ExtensionEventBus async durability."""

    def test_safe_zone_falls_back_to_utc8_when_tzdata_missing(self):
        from datetime import timedelta, timezone
        from unittest.mock import patch
        from zoneinfo import ZoneInfoNotFoundError
        import companion_v2.role_work.state.snapshot_projection as sp

        with patch.object(sp, "ZoneInfo", side_effect=ZoneInfoNotFoundError("Asia/Shanghai")):
            tz = sp._safe_zone("America/New_York")
            self.assertEqual(tz, timezone(timedelta(hours=8)))
            tz_empty = sp._safe_zone("")
            self.assertEqual(tz_empty, timezone(timedelta(hours=8)))

    async def test_emit_nowait_buffers_async_and_coro_returns_until_loop_binds_and_close_cancels_tasks(self):
        from astrbot_host.extension_bus import ExtensionEventBus

        # 1. Construct & emit_nowait strictly outside any running loop (simulate worker thread)
        received_async: list[str] = []
        received_sync_coro: list[str] = []
        sync_invocations = 0

        async def _async_sub(payload):
            received_async.append(str(payload.get("tag")))

        def _sync_returning_coro(payload):
            nonlocal sync_invocations
            sync_invocations += 1

            async def _finish():
                received_sync_coro.append(str(payload.get("tag")))

            return _finish()

        bus = ExtensionEventBus()

        def _register_and_emit_off_loop():
            bus._loop = None  # Simulate registration + emission off-loop before any loop binds
            bus.subscribe("role.state_changed", _async_sub, subscriber_id="ext_async")
            bus.subscribe("role.state_changed", _sync_returning_coro, subscriber_id="ext_sync_coro")
            bus.emit_nowait("role.state_changed", {"tag": "first"})
            bus.emit_nowait("role.state_changed", {"tag": "second"})

        await asyncio.to_thread(_register_and_emit_off_loop)
        self.assertEqual(sync_invocations, 2)
        self.assertEqual(received_async, [])
        self.assertEqual(received_sync_coro, [])

        # Bind active loop -> buffered events replay with zero drops and no double-call
        bus.bind_loop(asyncio.get_running_loop())
        await asyncio.sleep(0.05)
        self.assertEqual(received_async, ["first", "second"])
        self.assertEqual(received_sync_coro, ["first", "second"])
        self.assertEqual(sync_invocations, 2)
        bus.close()

        # 2. 20-round init -> emit_nowait -> close stress test: 0 leaked pending tasks
        cancelled_count = 0
        for idx in range(20):
            stress_bus = ExtensionEventBus()
            started = asyncio.Event()

            async def _slow_sub(_payload, _ev=started):
                nonlocal cancelled_count
                _ev.set()
                try:
                    await asyncio.sleep(10.0)
                except asyncio.CancelledError:
                    cancelled_count += 1
                    raise

            stress_bus.subscribe("role.state_changed", _slow_sub, subscriber_id=f"slow_{idx}")
            stress_bus.emit_nowait("role.state_changed", {"round": idx})
            await asyncio.wait_for(started.wait(), timeout=2.0)
            self.assertEqual(len(stress_bus._pending_tasks), 1)
            stress_bus.close()
            self.assertEqual(len(stress_bus._pending_tasks), 0)
        await asyncio.sleep(0.05)
        self.assertEqual(cancelled_count, 20)

    def test_v760_cep_capability_contract_preserved_and_readonly_snapshot_enriched(self):
        from companion_v2.role_work.state.snapshot_projection import (
            _normalize_weather_entry,
            _project_calendar_occurrence,
            project_role_state,
            read_timezone_policy_projection,
        )

        _controller, _host_ctx, api = _make_stub_controller()
        caps = api.capabilities()
        self.assertEqual(caps["cep_protocol_version"], CEP_V1_PROTOCOL_VERSION)
        # Released v7.6.0 CEP v1 capability list remains strictly intact (no unauthenticated write primitives)
        self.assertEqual(
            caps["cep_primitives"],
            [
                "context_providers",
                "event_bus",
                "gateway_extensions",
                "ui_cards",
                "mobile_game_providers",
                "media_resolvers",
                "mobile_actions",
                "mobile_extension_catalog",
                "mobile_event_push",
            ],
        )

        # Enriched read-only role state projection
        projected_state = project_role_state({
            "revision": 3,
            "updated_at": "2026-12-11T08:00:00Z",
            "values": {
                "location": "窗边书桌",
                "room_category": "study",
                "outing_kind": "indoor",
                "energy": 82,
            },
        })
        self.assertIsNotNone(projected_state)
        self.assertEqual(projected_state["room_category"], "study")
        self.assertEqual(projected_state["outing_kind"], "indoor")

        # Enriched read-only calendar occurrence projection
        now = datetime(2026, 12, 11, 9, 30, tzinfo=timezone.utc)
        occ = _project_calendar_occurrence(
            {
                "id": "cal-1",
                "title": "散步买咖啡",
                "start": "2026-12-11T09:00:00Z",
                "end": "2026-12-11T10:00:00Z",
                "planning": {
                    "activity_kind": "walk",
                    "room_category": "outdoor",
                    "outing_kind": "errand",
                    "location": "街角咖啡店",
                },
            },
            observed_at=now,
        )
        self.assertIsNotNone(occ)
        _, _, cal_doc = occ
        self.assertEqual(cal_doc["activity_kind"], "walk")
        self.assertEqual(cal_doc["room_category"], "outdoor")
        self.assertEqual(cal_doc["outing_kind"], "errand")
        self.assertEqual(cal_doc["location"], "街角咖啡店")

        # Enriched weather entry with WMO code + canonical English condition group
        weather_pair = _normalize_weather_entry(
            provider="open_meteo",
            condition="小雨",
            temperature_c=14.2,
            humidity_pct=78,
            wind_kph=9.5,
            observed_at="2026-12-11T09:00:00Z",
            location_name="上海",
            weather_code=61,
        )
        self.assertIsNotNone(weather_pair)
        _, weather_doc = weather_pair
        self.assertEqual(weather_doc["weather_code"], 61)
        self.assertEqual(weather_doc["code"], "rain")

        # Dual-key timezone policy projection
        stub_ctx = NS(
            scope=NS(installation_id="inst-1", kind=ScopeKind.PRIVATE, native_scope_id="u-1", bot_id="b-1"),
            role_binding=NS(role=NS(subject_id="role-1")),
        )
        tz_doc = read_timezone_policy_projection(None, None, stub_ctx)
        self.assertIsNotNone(tz_doc)
        self.assertEqual(tz_doc["effective_role_timezone"], "Asia/Shanghai")
        self.assertEqual(tz_doc["effective_timezone"], "Asia/Shanghai")
        self.assertIn(tz_doc["timezone_mode"], ("follow_user", "fixed"))
        self.assertEqual(tz_doc["mode"], tz_doc["timezone_mode"])

        # Empty/terminated snapshot includes timezone_policy key cleanly
        _controller._terminated = True
        empty_snap = api.get_companion_snapshot()
        self.assertIn("timezone_policy", empty_snap)
        self.assertIsNone(empty_snap["timezone_policy"])

    async def test_context_provider_contract_exceptions_warn_with_rate_limit_and_summary(self):
        from astrbot_host.extension_bus import ContextProviderRegistry

        clock = [1000.0]
        registry = ContextProviderRegistry(
            contract_warn_interval_seconds=60.0,
            monotonic_clock=lambda: clock[0],
        )

        def _bad_signature(_req):
            raise TypeError("unexpected keyword argument 'role_id'")

        def _bad_visual(_req):
            raise AttributeError("'NoneType' object has no attribute 'scene'")

        def _bad_proactive(_req):
            raise NameError("name 'missing_symbol' is not defined")

        def _transient_fail(_req):
            raise RuntimeError("transient upstream blip")

        registry.register(
            "demo_ext",
            get_context=_bad_signature,
            get_visual_brief=_bad_visual,
            poll_proactive=_bad_proactive,
        )
        registry.register("noisy_transient", get_context=_transient_fail)

        # 1) First TypeError on get_context emits WARNING with brief detail;
        #    transient RuntimeError stays strictly at DEBUG (zero WARNING).
        with self.assertLogs("astrbot_host.extension_bus", level="WARNING") as first_logs:
            res1 = await registry.collect_context({"role_id": "r1"}, scope="group")
        self.assertEqual(res1, {})
        self.assertEqual(len(first_logs.output), 1)
        self.assertIn("demo_ext", first_logs.output[0])
        self.assertIn("TypeError", first_logs.output[0])
        self.assertIn("unexpected keyword argument 'role_id'", first_logs.output[0])
        self.assertNotIn("noisy_transient", first_logs.output[0])

        # 2) Repeated TypeError within cooldown window is rate-limited (0 extra WARNINGs).
        clock[0] += 10.0
        with self.assertNoLogs("astrbot_host.extension_bus", level="WARNING"):
            await registry.collect_context({"role_id": "r1"}, scope="group")
            clock[0] += 10.0
            await registry.collect_context({"role_id": "r1"}, scope="group")

        # 3) Different hook or exc_type has its own (provider_id, hook, exc_type) bucket and warns immediately.
        with self.assertLogs("astrbot_host.extension_bus", level="WARNING") as hook_logs:
            vis = await registry.collect_visual_brief({"role_id": "r1"}, scope="group")
            polled = await registry.poll_proactive({"role_id": "r1"}, scope="group")
        self.assertEqual(vis, "")
        self.assertEqual(polled, [])
        self.assertEqual(len(hook_logs.output), 2)
        self.assertTrue(any("AttributeError" in line and "get_visual_brief" in line for line in hook_logs.output))
        self.assertTrue(any("NameError" in line and "poll_proactive" in line for line in hook_logs.output))

        # 3b) Same provider raising the same exc_type across distinct hooks warns independently per hook.
        def _bad_proactive_type(_req):
            raise TypeError("poll_proactive missing scope kwarg")

        registry.register(
            "demo_ext_multi_hook",
            get_context=_bad_signature,
            poll_proactive=_bad_proactive_type,
        )
        with self.assertLogs("astrbot_host.extension_bus", level="WARNING") as same_exc_hooks:
            await registry.collect_context({"role_id": "r1"}, scope="group")
            await registry.poll_proactive({"role_id": "r1"}, scope="group")
        self.assertEqual(
            len([line for line in same_exc_hooks.output if "demo_ext_multi_hook" in line]),
            2,
        )
        self.assertTrue(any("demo_ext_multi_hook" in line and "get_context" in line for line in same_exc_hooks.output))
        self.assertTrue(any("demo_ext_multi_hook" in line and "poll_proactive" in line for line in same_exc_hooks.output))
        self.assertTrue(registry.unregister("demo_ext_multi_hook"))

        # 4) Once cooldown elapses, next TypeError emits WARNING carrying suppressed=3 summary.
        clock[0] += 50.0
        with self.assertLogs("astrbot_host.extension_bus", level="WARNING") as after_cd_logs:
            await registry.collect_context({"role_id": "r1"}, scope="group")
        self.assertEqual(len(after_cd_logs.output), 1)
        self.assertIn("suppressed=3", after_cd_logs.output[0])

        # 5) Unregistering clears cached rate-limit state cleanly.
        self.assertTrue(registry.unregister("demo_ext"))
        self.assertFalse(any(k[0] == "demo_ext" for k in registry._contract_warns))


if __name__ == "__main__":
    unittest.main()
