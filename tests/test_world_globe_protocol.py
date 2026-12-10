"""Tests for neutral CEP v1 Hook 5 world_globe furniture descriptor, Star page discovery, and /page/world-globe."""

from __future__ import annotations

import asyncio
from pathlib import Path
import tempfile
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

from tests import astrbot_data_root  # noqa: F401 - isolate SDK before host imports

from astrbot_host.extension_bus import (
    DEFAULT_WORLD_GLOBE_STATION_ID,
    WORLD_GLOBE_TELEMETRY_SCHEMA,
    shared_extension_bus,
)
from astrbot_host.integration_registry import IntegrationRegistry, UnifiedCompanionExtensionAPI
from astrbot_host.page_api import PageWebAPI


REPO_ROOT = Path(__file__).resolve().parents[1]


def _make_controller(ctx):
    reg = IntegrationRegistry(ctx)
    ctrl = NS(
        context=ctx,
        integration=reg,
        session=None,
        last_session=None,
        runtime=None,
        _terminated=False,
        native_extensions=None,
        status=lambda: {},
    )
    return ctrl, reg


class WorldGlobeContractBTests(unittest.IsolatedAsyncioTestCase):
    async def test_zero_world_providers_returns_offline_o1_payload_and_empty_manifest_list(self):
        ctx = NS(get_all_stars=lambda: ())
        ctrl, reg = _make_controller(ctx)
        bus = shared_extension_bus(ctx, claim=True)
        try:
            snap = reg.snapshot(host_status={}, application=None, native_extensions=None, terminated=False)
            self.assertEqual(snap["world_providers"], [])
            self.assertEqual(snap["summary"]["world_provider_count"], 0)

            facade = UnifiedCompanionExtensionAPI(ctrl, claim=False)
            catalog = facade.room_furniture_catalog()
            self.assertIsNone(next((i for i in catalog["items"] if i.get("capability_id") == "world_globe"), None))

            api = PageWebAPI(ctrl)
            with patch("astrbot_host.page_api.request", NS(username="admin", query={})):
                resp = await api.world_globe()
            self.assertEqual(resp["status"], "ok")
            data = resp["data"]
            self.assertEqual(data["schema"], WORLD_GLOBE_TELEMETRY_SCHEMA)
            self.assertFalse(data["connected"])
            self.assertIsNone(data["provider"])
            self.assertIsNone(data["telemetry"])
        finally:
            bus.close()

    async def test_hook5_world_globe_registration_star_discovery_cache_group_privacy_and_timeout(self):
        with tempfile.TemporaryDirectory(prefix="pc-globe-star-") as tmpdir:
            plugins_root = Path(tmpdir)
            plugin_id = "ext_atlas_demo"
            page_dir = plugins_root / plugin_id / "pages" / "世界漫游"
            page_dir.mkdir(parents=True, exist_ok=True)
            (page_dir / "index.html").write_text("<!doctype html><title>Atlas</title>", encoding="utf-8")

            plugin_instance = object()
            # Simulate AstrBot 4.30 plugin omitting non-ASCII pages from metadata.yaml (star.pages == [])
            star = NS(
                root_dir_name=plugin_id,
                name=plugin_id,
                version="1.2.0",
                activated=True,
                star_cls=plugin_instance,
                pages=[],
            )
            discovered = IntegrationRegistry._discover_star_pages(star, plugin_id, plugins_root=plugins_root)
            self.assertEqual(discovered, ["世界漫游"])

            ctx = NS(get_all_stars=lambda: (star,))
            ctrl, reg = _make_controller(ctx)
            facade = UnifiedCompanionExtensionAPI(ctrl, claim=True)
            bus = facade.extension_bus
            try:
                calls = []

                def _telemetry(req):
                    calls.append(dict(req))
                    return {
                        "provider_id": "atlas_globe",
                        "updated_at": "2026-12-07T11:15:00Z",
                        "primary": {
                            "label": "星港公寓",
                            "sub_label": "音乐室",
                            "space_category": "music",
                            "action_route": "view=scene&tab=space",
                            "region": "海港城",
                            "lat": 35.0,
                            "lon": 120.0,
                            "tz": "UTC",
                            "local_time": "12:15",
                            "solar_phase": "day",
                            "weather": {"code": "cloudy", "label": "多云", "temp_c": 18.4},
                            "status_label": "窗边听雨",
                        },
                        "companion_peer": {
                            "label": "林畔城",
                            "lat": 38.0,
                            "lon": 132.0,
                            "tz": "Asia/Shanghai",
                            "local_time": "20:15",
                            "co_present": False,
                            "distance_km": 1280.5,
                            "tz_diff_hours": -8,
                        },
                        "arc": {"distance_km": 1280.5, "same_city": False},
                        "waypoints": [
                            {"lat": 35.1 + i * 0.1, "lon": 120.2, "label": f"足迹{i}"} for i in range(8)
                        ] + [{"lat": 999.0, "lon": 0.0, "label": "非法坐标"}],
                    }

                tok = facade.register_ui_extension_card({
                    "id": "atlas_globe",
                    "plugin_id": plugin_id,
                    "plugin": plugin_instance,
                    "title": "星图地球仪",
                    "subtitle": "3D 昼夜与双城航线",
                    "route": "",
                    "icon": "globe",
                    "supports_theme_sync": True,
                    "priority": 75,
                    "furniture": {
                        "kind": "world_globe",
                        "model": "globe",
                        "label": "星图地球仪",
                        "accent": "#4e8da8",
                        "action_label": "前往漫游",
                        "supports_theme_sync": True,
                    },
                    "get_telemetry": _telemetry,
                })
                self.assertTrue(tok.startswith("ui:atlas_globe:"))

                orig_discover = IntegrationRegistry._discover_star_pages
                with patch.object(
                    IntegrationRegistry,
                    "_discover_star_pages",
                    staticmethod(lambda s, pid, **_kw: orig_discover(s, pid, plugins_root=plugins_root)),
                ):
                    snap = reg.snapshot(host_status={}, application=None, native_extensions=None, terminated=False)
                    self.assertEqual(len(snap["world_providers"]), 1)
                    wp = snap["world_providers"][0]
                    self.assertEqual(wp["provider_id"], "atlas_globe")
                    self.assertEqual(wp["plugin_id"], plugin_id)
                    self.assertEqual(wp["pages"], ["世界漫游"])
                    self.assertIn(f"/#/plugin-view/{plugin_id}/", wp["route"])
                    self.assertEqual(wp["furniture"]["station_id"], DEFAULT_WORLD_GLOBE_STATION_ID)

                    catalog = facade.room_furniture_catalog()
                    globe_item = next((i for i in catalog["items"] if i.get("capability_id") == "world_globe"), None)
                    self.assertIsNotNone(globe_item)
                    self.assertEqual(globe_item["model"], "globe")
                    self.assertEqual(globe_item["pages"], ["世界漫游"])

                    api = PageWebAPI(ctrl)
                    # Private scope call 1 -> invokes callback & caches
                    with patch("astrbot_host.page_api.request", NS(username="admin", query={"role_id": "role-1"})):
                        r1 = await api.world_globe()
                    self.assertEqual(r1["status"], "ok")
                    d1 = r1["data"]
                    self.assertTrue(d1["connected"])
                    self.assertIn(f"/#/plugin-view/{plugin_id}/", d1["provider"]["route"])
                    self.assertEqual(d1["telemetry"]["primary"]["label"], "星港公寓")
                    self.assertEqual(d1["telemetry"]["primary"]["sub_label"], "音乐室")
                    self.assertEqual(d1["telemetry"]["primary"]["space_category"], "music")
                    self.assertEqual(d1["telemetry"]["primary"]["action_route"], "view=scene&tab=space")
                    self.assertEqual(d1["telemetry"]["companion_peer"]["label"], "林畔城")
                    self.assertEqual(d1["telemetry"]["arc"]["distance_km"], 1280.5)
                    self.assertEqual(len(d1["telemetry"]["waypoints"]), 6)
                    self.assertEqual(len(calls), 1)

                    # Private scope call 2 within 10s TTL -> served from cache without calling provider again
                    with patch("astrbot_host.page_api.request", NS(username="admin", query={"role_id": "role-1"})):
                        r2 = await api.world_globe()
                    self.assertEqual(r2["status"], "ok")
                    self.assertEqual(len(calls), 1)

                    # Group scope strictly strips peer, arc, waypoints, exact coordinates, sub_label, space_category & action_route!
                    with patch("astrbot_host.page_api.request", NS(username="admin", query={"scope": "group"})):
                        rg = await api.world_globe()
                    self.assertEqual(rg["status"], "ok")
                    gt = rg["data"]["telemetry"]
                    self.assertIsNone(gt["companion_peer"])
                    self.assertIsNone(gt["arc"])
                    self.assertEqual(gt["waypoints"], [])
                    self.assertIsNone(gt["primary"]["lat"])
                    self.assertIsNone(gt["primary"]["lon"])
                    self.assertEqual(gt["primary"]["label"], "星港公寓")
                    self.assertNotIn("sub_label", gt["primary"])
                    self.assertNotIn("space_category", gt["primary"])
                    self.assertNotIn("action_route", gt["primary"])

                    # Extension-cards endpoint enriches empty route from AstrBot 4.30 directory scan
                    with patch("astrbot_host.page_api.request", NS(username="admin", query={})):
                        rc = await api.extension_cards()
                    self.assertEqual(rc["status"], "ok")
                    self.assertEqual(len(rc["data"]["cards"]), 1)
                    self.assertIn(f"/#/plugin-view/{plugin_id}/", rc["data"]["cards"][0]["route"])
                    self.assertEqual(rc["data"]["cards"][0]["furniture"]["model"], "globe")

                    # Unregister clears cache & drops back to offline cleanly
                    self.assertTrue(facade.unregister_ui_extension_card(tok))
                    with patch("astrbot_host.page_api.request", NS(username="admin", query={})):
                        r_off = await api.world_globe()
                    self.assertFalse(r_off["data"]["connected"])
                    self.assertIsNone(r_off["data"]["telemetry"])
            finally:
                bus.close()

    async def test_world_globe_timeout_and_crash_degrade_safely_and_reject_invalid_requests(self):
        ctx = NS(get_all_stars=lambda: ())
        ctrl, _ = _make_controller(ctx)
        facade = UnifiedCompanionExtensionAPI(ctrl, claim=True)
        bus = facade.extension_bus
        try:
            async def _slow_telemetry():
                await asyncio.sleep(2.0)
                return {"primary": {"label": "too-late", "lat": 0, "lon": 0}}

            facade.register_ui_extension_card({
                "id": "slow_world",
                "title": "慢速世界",
                "route": "/#/plugin-view/slow_world/main",
                "furniture": {"kind": "world_globe", "model": "globe"},
                "get_telemetry": _slow_telemetry,
            })
            res = await bus.collect_world_globe(timeout_seconds=0.05)
            self.assertTrue(res["connected"])
            self.assertIsNone(res["telemetry"])

            # Invalid query / api_key auth rejected cleanly
            api = PageWebAPI(ctrl)
            with patch("astrbot_host.page_api.request", NS(username="api_key:bad", query={})):
                r_auth = await api.world_globe()
            self.assertEqual(r_auth["status"], "error")
            with patch("astrbot_host.page_api.request", NS(username="admin", query={"evil": "1"})):
                r_bad = await api.world_globe()
            self.assertEqual(r_bad["status"], "error")
            with patch("astrbot_host.page_api.request", NS(username="admin", query={"scope": "invalid"})):
                r_scope = await api.world_globe()
            self.assertEqual(r_scope["status"], "error")
        finally:
            bus.close()

    def test_neutral_sub_label_space_category_and_action_route_xss_validation(self):
        from astrbot_host.extension_bus import sanitize_world_globe_telemetry

        safe = sanitize_world_globe_telemetry({
            "primary": {
                "label": "星港公寓",
                "sub_label": "音乐室" * 20,  # truncated to <=32 chars
                "space_category": "music",
                "action_route": "?view=detail&focus=1",
                "lat": 35.0,
                "lon": 120.0,
            },
        }, scope="private")
        self.assertIsNotNone(safe)
        self.assertLessEqual(len(safe["primary"]["sub_label"]), 32)
        self.assertEqual(safe["primary"]["space_category"], "music")
        self.assertEqual(safe["primary"]["action_route"], "view=detail&focus=1")

        # Unknown space_category and XSS/traversal action_route payloads must be stripped safely
        for bad_route in (
            "<script>alert(1)</script>",
            "javascript:alert(1)",
            "view=../etc/passwd",
            "url=//evil.example/x",
            "a=1&b=2&c=3&d=4&e=5",
        ):
            cleaned = sanitize_world_globe_telemetry({
                "primary": {
                    "label": "海港城",
                    "space_category": "nonexistent_category",
                    "action_route": bad_route,
                    "lat": 35.0,
                    "lon": 120.0,
                },
            }, scope="private")
            self.assertNotIn("space_category", cleaned["primary"])
            self.assertNotIn("action_route", cleaned["primary"], f"unsafe route leaked: {bad_route}")

    def test_zero_third_party_hardcoding_across_globe_backend_and_frontend_files(self):
        forbidden = (
            "map_companion",
            "陪伴地图",
            "mobile_gateway_v2",
            "active_geo",
            "hotdeploy",
        )
        targets = (
            REPO_ROOT / "astrbot_host" / "extension_bus.py",
            REPO_ROOT / "astrbot_host" / "integration_registry.py",
            REPO_ROOT / "astrbot_host" / "page_api.py",
            REPO_ROOT / "pages" / "陪伴小屋" / "app.js",
            REPO_ROOT / "pages" / "陪伴小屋" / "product-page.js",
            REPO_ROOT / "pages" / "陪伴小屋" / "home.css",
            REPO_ROOT / "pages" / "陪伴小屋" / "assets" / "voxel-source" / "panels" / "home-room-3d.source.js",
        )
        for path in targets:
            text = path.read_text(encoding="utf-8").lower()
            for token in forbidden:
                self.assertNotIn(token, text, f"Forbidden literal '{token}' found in {path.name}")


if __name__ == "__main__":
    unittest.main()
