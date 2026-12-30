"""Regression tests for Mobile Gateway V2 `_mobile_build_presence` Android parity."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import json
from pathlib import Path
import tempfile
import threading
import time
from types import SimpleNamespace as NS
import unittest

from astrbot_host.extension_bus import CompanionExtensionBus
from tests.test_mobile_gateway_v2_auth_and_persistence import _MobileV2Harness


@dataclass(frozen=True)
class _WeatherLoc:
    name: str


class MobilePresenceParityTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="companion-mobile-presence-")
        self.addCleanup(self._tmp.cleanup)
        self.data_dir = Path(self._tmp.name)

    async def test_sync_map_status_runs_off_the_event_loop(self):
        gw = _MobileV2Harness(self.data_dir)
        bus = CompanionExtensionBus()
        gw._host_api.extension_bus = bus
        caller = threading.get_ident()
        bus.gateway_extensions.register(
            "map", prefix="/map", http_handler=lambda *_: ({}, 200),
            status_fn=lambda: {"available": threading.get_ident() != caller},
        )
        data = await gw._mobile_build_presence("200")
        self.assertTrue(data["map_available"])

    async def test_presence_graceful_empty_fallback_preserves_all_contract_keys(self):
        gw = _MobileV2Harness(self.data_dir)
        gw._user = lambda uid, create=False: {"user_id": uid, "mobile_bot_name": "小禾"}
        data = await gw._mobile_build_presence("200")

        self.assertEqual(data["role_name"], "小禾")
        self.assertEqual(data["source"], "defaults")
        self.assertEqual(data["mood"], "calm_warm")
        self.assertEqual(data["local_city"], "")
        self.assertIsNone(data["room"])
        self.assertEqual(data["activity"], "")
        self.assertEqual(data["short_quote"], "")
        self.assertIsNone(data["current_schedule"])
        self.assertEqual(data["schedule_title"], "")
        self.assertEqual(data["schedule_time_range"], "")
        self.assertIsNone(data["schedule_completed_count"])
        self.assertIsNone(data["schedule_total_count"])
        self.assertEqual(data["cottage_theme"], "")
        self.assertEqual(data["weather"]["condition"], "unknown")
        self.assertEqual(data["weather"]["icon"], "unknown")
        self.assertIsNone(data["weather"]["temperature_c"])
        self.assertFalse(data["map_available"])
        self.assertFalse(data["room_available"])
        self.assertIn("local_time_iso", data)
        self.assertIn("local_time_display", data)
        self.assertIn("updated_at", data)

    async def test_presence_populates_v2_schedule_theme_weather_role_state_and_external_map(self):
        gw = _MobileV2Harness(self.data_dir)
        # Write dashboard_display_preferences.json for read_cottage_ui_theme(controller)
        cottage_root = self.data_dir / "plugin_root"
        cottage_root.mkdir(parents=True, exist_ok=True)
        (cottage_root / "dashboard_display_preferences.json").write_text(
            json.dumps({"version": 1, "users": {"astrbot": {"appearance": {"theme": "dawn"}}}}),
            encoding="utf-8",
        )
        gw.controller = NS(data_root=cottage_root)
        gw.native_extension = lambda name: NS() if name == "together" else None

        # Fixed clock: 2026-05-01 14:30 Asia/Shanghai == 06:30 UTC
        fixed_utc = datetime(2026, 5, 1, 6, 30, tzinfo=timezone.utc)
        context = NS(
            key="ctx-200",
            scope=NS(kind=NS(value="private"), native_scope_id="200", bot_id="bot-a", installation_id="inst"),
            role_binding=NS(role=NS(subject_id="role-a")),
        )
        weather_snap = NS(
            provider="open_meteo",
            condition="多云",
            temperature_c=23.4,
            humidity_pct=58.0,
            wind_kph=9.2,
            observed_at="2026-05-01T06:00:00+00:00",
            location="上海",
            weather_code=2,
            condition_group="partly_cloudy",
        )
        loc_key = _WeatherLoc("上海")
        role_state_svc = NS(
            read=lambda _ctx, **_kw: {
                "state": "active",
                "revision": 3,
                "updated_at": "2026-05-01T06:15:00+00:00",
                "values": {
                    "location": "靠窗书桌",
                    "room_category": "study",
                    "busy": "整理读书笔记",
                    "mood": {"joy": 8, "anger": 1, "sorrow": 1, "fear": 1, "baseline": 6, "description": "午后阳光很软，正泡着乌龙茶"},
                },
            },
            settings=lambda _ctx: ({"planning_timezone": "Asia/Shanghai", "planning_weather_location": "上海"}, "tok"),
        )
        calendar_svc = NS(
            occurrences=lambda _ctx, **_kw: {
                "items": [
                    {
                        "id": "cal-1",
                        "kind": "role_plan",
                        "state": "accepted",
                        "title": "晨间散步",
                        "start": "2026-05-01T00:00:00+00:00",
                        "end": "2026-05-01T01:00:00+00:00",
                        "room_category": "outdoor",
                    },
                    {
                        "id": "cal-2",
                        "kind": "role_plan",
                        "state": "accepted",
                        "title": "画水彩明信片",
                        "detail": "画一张寄给远方的海边明信片",
                        "start": "2026-05-01T06:00:00+00:00",
                        "end": "2026-05-01T07:30:00+00:00",
                        "room_category": "study",
                    },
                    {
                        "id": "cal-3",
                        "kind": "role_plan",
                        "state": "accepted",
                        "title": "傍晚做晚饭",
                        "start": "2026-05-01T10:00:00+00:00",
                        "end": "2026-05-01T11:00:00+00:00",
                        "room_category": "kitchen",
                    },
                ]
            }
        )
        application = NS(
            runtime=None,
            tasks=NS(now=lambda: fixed_utc),
            role_state=role_state_svc,
            calendar=calendar_svc,
            calendar_planning=NS(weather_port=NS(cache={loc_key: (0.0, weather_snap)})),
        )
        gw._host_api.mobile_target_context = lambda uid: (NS(), application, context)

        # Register neutral map gateway extension + external state on bus
        bus = CompanionExtensionBus()
        bus.gateway_extensions.register(
            "map",
            prefix="/map",
            http_handler=lambda *_a, **_kw: ({"ok": True}, 200),
            status_fn=lambda _ctx: {
                "available": True,
                "world_mode": "real",
                "world_name": "上海",
                "place_name": "法租界小院",
                "companion_coords": {"latitude": 31.21, "longitude": 121.45},
            },
        )
        gw._host_api.extension_bus = bus

        # Populate user mobile location for distance_km + user_city + user_home_city
        gw._mobile_locations["200"] = {
            "latitude": 31.23,
            "longitude": 121.47,
            "received_at": time.time(),
            "amap": {"city": "上海市"},
            "home_base": {"city": "杭州市"},
            "stay_mode": "traveling_away",
        }

        data = await gw._mobile_build_presence("200")

        self.assertEqual(data["source"], "v2_state")
        self.assertEqual(data["cottage_theme"], "dawn")
        self.assertEqual(data["mood"], "happy")
        self.assertEqual(data["mood_label"], "开心")
        self.assertEqual(data["mood_emoji"], "😊")
        self.assertEqual(data["local_city"], "上海")
        self.assertEqual(data["room"], "靠窗书桌")
        self.assertEqual(data["activity"], "整理读书笔记")
        self.assertIn("乌龙茶", data["short_quote"])
        self.assertEqual(data["weather"]["condition"], "partly_cloudy")
        self.assertEqual(data["weather"]["label"], "多云")
        self.assertEqual(data["weather"]["icon"], "partly_cloudy")
        self.assertEqual(data["weather"]["temperature_c"], 23.4)
        self.assertEqual(data["weather"]["weather_code"], 2)
        self.assertEqual(data["weather"]["adverse_level"], 0)
        self.assertEqual(data["current_schedule"], {
            "title": "画水彩明信片",
            "time_range": "14:00–15:30",
            "start_time": "14:00",
            "end_time": "15:30",
            "room": "书房",
            "status": "ongoing",
            "completed_count": 1,
            "total_count": 3,
        })
        self.assertEqual(data["schedule_title"], "画水彩明信片")
        self.assertEqual(data["schedule_time_range"], "14:00–15:30")
        self.assertEqual(data["schedule_completed_count"], 1)
        self.assertEqual(data["schedule_total_count"], 3)
        self.assertTrue(data["map_available"])
        self.assertEqual(data["world_mode"], "real")
        self.assertEqual(data["place_name"], "法租界小院")
        self.assertEqual(data["companion_coords"], {"latitude": 31.21, "longitude": 121.45})
        self.assertIsNotNone(data["distance_km"])
        self.assertGreater(data["distance_km"], 1.0)
        self.assertEqual(data["user_city"], "上海市")
        self.assertEqual(data["user_home_city"], "杭州市")
        self.assertTrue(data["room_available"])
        self.assertEqual(data["avatar_url"], "")
        self.assertEqual(data["avatar_version"], "")

    async def test_presence_picks_upcoming_schedule_when_none_currently_active(self):
        gw = _MobileV2Harness(self.data_dir)
        fixed_utc = datetime(2026, 5, 1, 2, 0, tzinfo=timezone.utc)  # 10:00 Asia/Shanghai
        context = NS(
            key="ctx-200",
            scope=NS(kind=NS(value="private"), native_scope_id="200", bot_id="bot-a", installation_id="inst"),
            role_binding=NS(role=NS(subject_id="role-a")),
        )
        calendar_svc = NS(
            occurrences=lambda _ctx, **_kw: {
                "items": [
                    {
                        "id": "cal-done",
                        "kind": "role_plan",
                        "state": "accepted",
                        "title": "早餐",
                        "start": "2026-05-01T00:00:00+00:00",
                        "end": "2026-05-01T00:30:00+00:00",
                        "room_category": "kitchen",
                    },
                    {
                        "id": "cal-next",
                        "kind": "role_plan",
                        "state": "accepted",
                        "title": "去花店买向日葵",
                        "start": "2026-05-01T03:00:00+00:00",
                        "end": "2026-05-01T04:00:00+00:00",
                        "room_category": "outdoor",
                    },
                ]
            }
        )
        application = NS(
            runtime=None,
            tasks=NS(now=lambda: fixed_utc),
            role_state=NS(settings=lambda _ctx: ({"planning_timezone": "Asia/Shanghai"}, "tok")),
            calendar=calendar_svc,
        )
        gw._host_api.mobile_target_context = lambda uid: (NS(), application, context)

        data = await gw._mobile_build_presence("200")
        self.assertIsNotNone(data["current_schedule"])
        self.assertEqual(data["current_schedule"]["title"], "去花店买向日葵")
        self.assertEqual(data["current_schedule"]["status"], "upcoming")
        self.assertEqual(data["current_schedule"]["time_range"], "11:00–12:00")
        self.assertEqual(data["current_schedule"]["room"], "户外")
        self.assertEqual(data["schedule_completed_count"], 1)
        self.assertEqual(data["schedule_total_count"], 2)

    async def test_presence_merges_external_state_without_overriding_v2_activity(self):
        gw = _MobileV2Harness(self.data_dir)
        context = NS(
            key="ctx-200",
            scope=NS(kind=NS(value="private"), native_scope_id="200", bot_id="bot-a", installation_id="inst"),
            role_binding=NS(role=NS(subject_id="role-a")),
        )
        application = NS(
            runtime=None,
            role_state=NS(
                current_mood=lambda _ctx: {"mood": "warm", "label": "微暖", "emoji": "🌤️"},
                read=lambda _ctx, **_kw: {
                    "state": "active",
                    "revision": 1,
                    "values": {"busy": "正在弹钢琴"},
                },
            ),
        )
        gw._host_api.mobile_target_context = lambda uid: (NS(), application, context)
        bus = CompanionExtensionBus()
        bus.put_external_state(
            "map",
            "presence",
            user_id="200",
            scope="private",
            payload={
                "summary": "窗外正下着细雨",
                "room_category": "studio",
                "facts": {
                    "local_city": "京都",
                    "room": "琴房",
                    "activity": "外部活动不应覆盖V2",
                    "world_mode": "virtual",
                    "world_name": "古都庭院",
                },
            },
            ttl_seconds=300,
        )
        gw._host_api.extension_bus = bus

        data = await gw._mobile_build_presence("200")
        self.assertEqual(data["mood"], "warm")
        self.assertEqual(data["mood_label"], "微暖")
        self.assertEqual(data["mood_emoji"], "🌤️")
        self.assertEqual(data["activity"], "正在弹钢琴")
        self.assertEqual(data["local_city"], "京都")
        self.assertEqual(data["room"], "琴房")
        self.assertEqual(data["short_quote"], "窗外正下着细雨")
        self.assertTrue(data["map_available"])
        self.assertEqual(data["world_mode"], "virtual")
        self.assertEqual(data["world_name"], "古都庭院")


if __name__ == "__main__":
    unittest.main()
