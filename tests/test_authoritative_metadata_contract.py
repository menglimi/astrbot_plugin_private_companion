"""Unit tests for authoritative metadata contracts across games, weather, and gateway APIs.

Covers:
1. Authoritative game catalog ``category`` (board|strategy|deduction|party) & ``icon``,
   plus substring anti-hijack (``bingo`` and ``dragon_quest`` are never misclassified as board).
2. Authoritative settlement ``outcome`` (win|loss|draw) across native & legacy rooms.
3. Standard WMO ``weather_code`` (0..99) + ``adverse_level`` (0..3) passthrough with zero text guessing.
4. Machine-readable ``error_code`` on mobile gateway & MiHome API error responses,
   plus structured ``last_error_scope`` without Chinese error-string lexicons and
   ``requires_extensions`` metadata on extension-coupled settings.
"""

from __future__ import annotations

from datetime import datetime, timezone
import importlib.util
import json
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace
import unittest

if importlib.util.find_spec("mijiaAPI") is None and "mijiaAPI" not in sys.modules:
    _mijia = ModuleType("mijiaAPI")
    for _cls_name in (
        "mijiaAPI",
        "mijiaDevice",
        "LoginError",
        "DeviceNotFoundError",
        "DeviceSetError",
        "DeviceGetError",
        "DeviceActionError",
        "APIError",
    ):
        _base = Exception if _cls_name.endswith("Error") else object
        setattr(_mijia, _cls_name, type(_cls_name, (_base,), {}))
    _mijia_devices = ModuleType("mijiaAPI.devices")
    _mijia_devices.DevAction = type("DevAction", (), {})
    _mijia_devices.DevProp = type("DevProp", (), {})
    sys.modules["mijiaAPI"] = _mijia
    sys.modules["mijiaAPI.devices"] = _mijia_devices

from tests import test_astrbot_staging_host as _host_support  # noqa: F401
from astrbot_host.native_extensions.game.common import GAME_CATALOG
from astrbot_host.native_extensions.reality import mihome_web_api
from astrbot_host.native_extensions.reality.mihome_client import MiHomeAuthError, MiHomeClientError
from astrbot_host.native_extensions.reality.mobile_gateway import (
    MOBILE_SETTINGS_METADATA,
    MobileGatewayMixin,
    _mobile_normalize_weather_payload,
)
from astrbot_host.weather import normalize_open_meteo
from companion_v2.agenda.planning_config import WeatherLocation
from companion_v2.agenda.weather_material import planning_weather_material
from companion_v2.agenda.weather_tools import WeatherTools
from companion_v2.foundation.weather_codes import (
    normalize_weather_metadata,
    wmo_adverse_level,
    wmo_condition_group,
)
from companion_v2.games.metadata import (
    VALID_GAME_CATEGORIES,
    VALID_GAME_OUTCOMES,
    normalize_game_outcome,
    resolve_game_metadata,
)
from companion_v2.games.models import GameRoom
from companion_v2.games.native.context import structured_game_result


ROOT = Path(__file__).resolve().parents[1]


class _FakeGateway(MobileGatewayMixin):
    def __init__(self, api):
        self._api = api
        self._mobile_gateway_init()

    def v2_host_api(self):
        return self._api

    def _cfg_bool(self, key: str, default: bool = False) -> bool:
        return default

    def _cfg_str(self, key: str, default: str = "") -> str:
        return default

    def _cfg_int(self, key: str, default: int = 0, *_bounds: int) -> int:
        return default

    def _mobile_reality_status(self):
        return {"available": True}

    def _mobile_location_snapshot(self, user_id: str, **_kwargs):
        return {"available": False, "user_id": user_id}

    _mobile_device_snapshot = _mobile_activity_snapshot = _mobile_telemetry_snapshot = _mobile_screen_status = _mobile_location_snapshot


class AuthoritativeGameMetadataTests(unittest.TestCase):
    def test_builtin_catalog_emits_valid_categories_and_icons(self):
        self.assertGreaterEqual(len(GAME_CATALOG), 7)
        for item in GAME_CATALOG:
            self.assertIn(item["category"], VALID_GAME_CATEGORIES)
            self.assertTrue(item["icon"])

    def test_substring_anti_hijack_for_bingo_and_dragon_quest(self):
        for game_type in ("bingo", "dragon_quest", "gossip_party", "cargo_rush"):
            meta = resolve_game_metadata(game_type)
            self.assertNotEqual(meta["category"], "board", f"{game_type} must never be hijacked into board")
            self.assertEqual(meta["category"], "party")
        explicit = resolve_game_metadata("bingo", explicit_category="party", explicit_icon="🎰")
        self.assertEqual((explicit["category"], explicit["icon"]), ("party", "🎰"))

    def test_native_and_legacy_settlement_emit_authoritative_win_loss_draw(self):
        for raw_outcome, expected_outcome, expected_winner in (
            ("player", "win", "user"),
            ("bot", "loss", "companion"),
            ("draw", "draw", "draw"),
        ):
            payload = structured_game_result({
                "game_id": "g-1",
                "game_type": "gomoku",
                "status": "finished",
                "outcome": raw_outcome,
                "ended_at": 1733550000.0,
            })
            self.assertIsNotNone(payload)
            self.assertEqual(payload["outcome"], expected_outcome)
            self.assertIn(payload["outcome"], VALID_GAME_OUTCOMES)
            self.assertEqual(payload["winner"], expected_winner)
            self.assertEqual(payload["category"], "board")
            self.assertTrue(payload["icon"])

        room = GameRoom(
            room_id="r-1",
            access_token="tok-1",
            game_type="turtle_soup",
            source="private",
            session_id="sess-1",
            platform="qq",
            group_id="",
            creator_qq="10001",
            creator_name="Tester",
            admin_room=False,
            difficulty="normal",
            status="finished",
            last_result="human_win",
        )
        legacy = room.structured_result()
        self.assertIsNotNone(legacy)
        self.assertEqual(legacy["outcome"], "win")
        self.assertEqual(legacy["category"], "deduction")
        self.assertTrue(legacy["icon"])
        self.assertEqual(normalize_game_outcome("bot_win"), "loss")
        self.assertIsNone(normalize_game_outcome("你赢了这一局"))


class AuthoritativeWmoWeatherContractTests(unittest.TestCase):
    def test_wmo_codes_map_deterministically_without_text_guessing(self):
        self.assertEqual(wmo_adverse_level(0), 0)
        self.assertEqual(wmo_adverse_level(3), 0)
        self.assertEqual(wmo_adverse_level(45), 1)
        self.assertEqual(wmo_adverse_level(61), 1)
        self.assertEqual(wmo_adverse_level(63), 2)
        self.assertEqual(wmo_adverse_level(65), 3)
        self.assertEqual(wmo_adverse_level(95), 3)
        self.assertEqual(wmo_condition_group(0), "clear")
        self.assertEqual(wmo_condition_group(63), "rain")
        self.assertEqual(wmo_condition_group(75), "snow")
        self.assertEqual(wmo_condition_group(99), "storm")

        # Contradictory Chinese display text must NEVER override WMO integer code.
        normalized = _mobile_normalize_weather_payload({
            "weather_code": 0,
            "condition": "无雪无暴雨晴天",
        })
        self.assertEqual(normalized["weather_code"], 0)
        self.assertEqual(normalized["adverse_level"], 0)
        self.assertEqual(normalized["condition_group"], "clear")

        # Missing weather_code must NOT parse Chinese condition text.
        text_only = normalize_weather_metadata({"condition": "特大暴雨暴雪雷暴"})
        self.assertEqual(text_only["adverse_level"], 0)
        self.assertEqual(text_only["condition_group"], "unknown")

    def test_open_meteo_and_planning_material_carry_adverse_level(self):
        loc = WeatherLocation("上海", 31.23, 121.47)
        now = datetime(2026, 9, 21, 9, 30, tzinfo=timezone.utc)
        snapshot = normalize_open_meteo(
            {
                "utc_offset_seconds": 0,
                "current": {
                    "time": "2026-09-21T09:15",
                    "weather_code": 95,
                    "temperature_2m": 24.0,
                    "relative_humidity_2m": 85,
                    "wind_speed_10m": 32,
                },
            },
            loc,
        )
        self.assertEqual(snapshot.weather_code, 95)
        self.assertEqual(snapshot.adverse_level, 3)
        material = planning_weather_material(snapshot, loc, now)
        self.assertIsNotNone(material)
        self.assertEqual(material["weather_code"], 95)
        self.assertEqual(material["adverse_level"], 3)
        self.assertTrue(WeatherTools._valid_material(material))


class AuthoritativeGatewayErrorAndSettingsTests(unittest.IsolatedAsyncioTestCase):
    async def test_gateway_status_and_error_responses_carry_authoritative_metadata(self):
        api = SimpleNamespace(
            companion_v2_mobile_game_status=lambda _token: {
                "matched": True,
                "available": True,
                "enabled": True,
                "running": True,
                "ready": True,
                "games": ["gomoku", "turtle_soup", "draw_guess", "blackjack"],
            },
            companion_v2_mobile_together_status=lambda _token, **_kw: {
                "matched": True,
                "available": True,
                "ready": True,
                "running": True,
                "capabilities": {"create": True, "invite": True, "join": True},
                "modes": ["call"],
            },
        )
        gw = _FakeGateway(api)
        status_resp = await gw._mobile_status_response({"user_id": "u1"}, session_token="tok")
        games = {g["game_type"]: g for g in status_resp["data"]["games"]["games"]}
        self.assertEqual(games["native_v2:gomoku"]["category"], "board")
        self.assertEqual(games["native_v2:turtle_soup"]["category"], "deduction")
        self.assertEqual(games["native_v2:draw_guess"]["category"], "party")
        self.assertEqual(games["native_v2:blackjack"]["category"], "strategy")
        for g in games.values():
            self.assertTrue(g["icon"])

        settings_meta = status_resp["data"]["settings_metadata"]
        self.assertEqual(len(settings_meta), len(MOBILE_SETTINGS_METADATA))
        map_entries = [m for m in settings_meta if "world_map" in m["requires_extensions"]]
        self.assertGreaterEqual(len(map_entries), 2)

        body, code = gw._mobile_json_error("未授权的移动端请求", 401)
        self.assertEqual(code, 401)
        self.assertEqual(body["error_code"], "mobile_unauthorized")

        unauth_body, unauth_status = await gw.mobile_status()
        self.assertEqual(unauth_status, 401)
        self.assertEqual(unauth_body["error_code"], "mobile_unauthorized")

    async def test_mihome_structured_error_scope_without_chinese_guessing(self):
        self.assertFalse(hasattr(mihome_web_api, "_LOGIN_ERROR_SCOPE_MARKERS"))
        self.assertEqual(
            mihome_web_api._classify_login_error_scope(
                "任意自定义文案",
                credential_present=True,
                error_scope="authorization",
            ),
            "authorization",
        )
        self.assertEqual(
            mihome_web_api._classify_login_error_scope(
                "任意自定义文案",
                credential_present=True,
                error_code="network_error",
            ),
            "cloud_connection",
        )
        self.assertEqual(
            mihome_web_api._classify_login_error_scope(
                "任意自定义文案",
                credential_present=True,
                credential_storage_error=True,
            ),
            "credential_storage",
        )

        @mihome_web_api._safe_handler
        async def fail_auth():
            raise MiHomeAuthError("login_expired", error_code="login_expired")

        @mihome_web_api._safe_handler
        async def fail_cloud():
            raise MiHomeClientError("cloud", error_code="mihome_cloud_timeout")

        auth_resp = await fail_auth()
        cloud_resp = await fail_cloud()
        auth_raw = getattr(auth_resp, "body", None) if not isinstance(auth_resp, tuple) else None
        cloud_raw = getattr(cloud_resp, "body", None) if not isinstance(cloud_resp, tuple) else None
        auth_payload = auth_resp[0] if isinstance(auth_resp, tuple) else json.loads(auth_raw if auth_raw is not None else auth_resp.data)
        cloud_payload = cloud_resp[0] if isinstance(cloud_resp, tuple) else json.loads(cloud_raw if cloud_raw is not None else cloud_resp.data)
        self.assertEqual(auth_payload["error_code"], "login_expired")
        self.assertEqual(cloud_payload["error_code"], "mihome_cloud_timeout")

    def test_reality_settings_schema_declares_requires_extensions(self):
        schema = json.loads(
            (ROOT / "astrbot_host" / "native_extensions" / "reality" / "settings-schema.json").read_text(
                encoding="utf-8"
            )
        )
        mobile_items = schema["mobile"]["items"]
        self.assertEqual(mobile_items["allow_prompt_coordinates"]["requires_extensions"], ["world_map"])
        self.assertEqual(mobile_items["amap_reverse_geocode_enabled"]["requires_extensions"], ["world_map"])

    def test_weather_projection_emits_wmo_weather_code_and_english_code(self):
        from companion_v2.agenda.planning_config import WeatherLocation
        from companion_v2.agenda.weather_material import planning_weather_material
        from companion_v2.agenda.weather_tools import WeatherTools
        from companion_v2.foundation.weather_codes import (
            normalize_weather_metadata,
            weather_projection_fields,
        )
        from companion_v2.proactive.external_materials import WeatherSnapshot

        proj = weather_projection_fields(63)
        self.assertEqual(proj, {"weather_code": 63, "code": "rain", "adverse_level": 2})

        norm = normalize_weather_metadata({"condition": "中雨", "weather_code": 63})
        self.assertEqual(norm["weather_code"], 63)
        self.assertEqual(norm["code"], "rain")
        self.assertEqual(norm["condition_group"], "rain")

        now = datetime(2026, 12, 8, 4, 0, tzinfo=timezone.utc)
        snap = WeatherSnapshot(
            provider="open-meteo",
            location="维也纳",
            observed_at=now,
            temperature_c=4.5,
            condition="小雪",
            humidity_pct=78.0,
            wind_kph=12.0,
            alerts=(),
            weather_code=71,
        )
        self.assertEqual(snap.code, "snow")
        self.assertEqual(snap.adverse_level, 1)
        loc = WeatherLocation(name="维也纳", latitude=48.2082, longitude=16.3738)
        mat = planning_weather_material(snap, loc, now)
        self.assertIsNotNone(mat)
        self.assertEqual(mat["weather_code"], 71)
        self.assertEqual(mat["code"], "snow")
        self.assertTrue(WeatherTools._valid_material(mat))


if __name__ == "__main__":
    unittest.main()
