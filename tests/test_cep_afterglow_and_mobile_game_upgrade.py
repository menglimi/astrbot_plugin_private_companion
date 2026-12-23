"""Unit tests for CEP afterglow.record capability and Mobile Game Bridge upgrades."""

from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock

from tests import test_mobile_together as together_support
from tests import test_astrbot_staging_host as host_support  # noqa: F401
from astrbot_host.extension_access import WINDOW_CAPABILITIES
from astrbot_host.extension_bus import CompanionExtensionBus
from astrbot_host.mobile_game import MobileGameBridge, _MAX_GAMES, _sanitize_game_items
from astrbot_host.native_extensions.reality.mobile_gateway import MobileGatewayMixin


def test_window_capabilities_includes_afterglow_record():
    assert "afterglow.record" in WINDOW_CAPABILITIES


def test_sanitize_game_items_preserves_emoji_metadata_and_raises_cap_to_192():
    assert _MAX_GAMES == 192
    raw_games = [
        {
            "game_type": "gomoku",
            "label": "五子棋",
            "category": "board",
            "sub_category": "classic_board",
            "icon_emoji": "⚫",
            "supports_solo": False,
            "supports_coop": False,
            "supports_side_choice": True,
            "ai_fill": False,
            "enabled": True,
        },
        {
            "game_type": "werewolf",
            "label": "月影狼人杀",
            "category": "party",
            "sub_category": "social_deduction",
            "icon": "gamepad-2",
            "icon_emoji": "🐺",
            "supports_solo": True,
            "supports_coop": False,
            "supports_side_choice": False,
            "ai_fill": True,
            "min_players": 6,
            "max_players": 9,
            "enabled": True,
        },
        {
            "game_type": "hanabi",
            "label": "烟花协奏",
            "category": "deduction_coop",
            "supports_coop": True,
            "enabled": True,
        },
    ]
    # Add 155 synthetic v20+ games to confirm >128 games survive up to 192!
    for idx in range(155):
        raw_games.append({
            "game_type": f"game_v20_{idx}",
            "label": f"游戏{idx}",
            "icon_emoji": "🎲",
            "enabled": True,
        })

    items = _sanitize_game_items(raw_games)
    assert len(items) == 158
    by_id = {item["game_type"]: item for item in items}

    gomoku = by_id["gomoku"]
    assert gomoku["icon_emoji"] == "⚫"
    assert gomoku["icon"] == ""
    assert gomoku["icon"] != "gamepad-2"
    assert gomoku["sub_category"] == "classic_board"
    assert gomoku["supports_side_choice"] is True
    assert gomoku["supports_solo"] is False
    assert gomoku["ai_fill"] is False

    werewolf = by_id["werewolf"]
    assert werewolf["icon_emoji"] == "🐺"
    assert werewolf["icon"] == ""  # gamepad-2 cleared when icon_emoji is present!
    assert werewolf["supports_solo"] is True
    assert werewolf["ai_fill"] is True

    hanabi = by_id["hanabi"]
    assert hanabi["icon"] == ""  # NEVER forced to gamepad-2!
    assert hanabi["supports_coop"] is True

    # Gateway normalizer preserves all new fields without injecting gamepad-2!
    gw_gomoku = MobileGatewayMixin._normalize_external_game_entry(gomoku)
    assert gw_gomoku is not None
    assert gw_gomoku["icon_emoji"] == "⚫"
    assert gw_gomoku["icon"] == ""
    assert gw_gomoku["sub_category"] == "classic_board"
    assert gw_gomoku["supports_side_choice"] is True

    gw_str = MobileGatewayMixin._normalize_external_game_entry("chess")
    assert gw_str is not None
    assert gw_str["icon"] == ""
    assert gw_str["icon_emoji"] == ""


class MobileGameSideDifficultyForwardingTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        together_support.MobileTogetherBridgeTests.setUp(self)
        self.received_create: dict = {}
        self.received_rematch: dict = {}

        async def create_room(user_id, game_type, *, via_mobile_gateway=False, request_id="", side="", difficulty=""):
            self.received_create = {
                "user_id": user_id,
                "game_type": game_type,
                "via_mobile_gateway": via_mobile_gateway,
                "request_id": request_id,
                "side": side,
                "difficulty": difficulty,
            }
            return {
                "url": "http://127.0.0.1:6332/room/tok-s1",
                "room_id": "room-s1",
                "game_type": game_type,
            }

        async def rematch_room(user_id, room_id, *, force=False, via_mobile_gateway=False, side="", difficulty=""):
            self.received_rematch = {
                "user_id": user_id,
                "room_id": room_id,
                "force": force,
                "via_mobile_gateway": via_mobile_gateway,
                "side": side,
                "difficulty": difficulty,
            }
            return {
                "url": "http://127.0.0.1:6332/room/tok-s2",
                "room_id": "room-s2",
                "game_type": "xiangqi",
            }

        self.provider = SimpleNamespace(
            mobile_status=lambda *, via_mobile_gateway=False: {"ready": True, "games": []},
            mobile_create_room=create_room,
            mobile_rematch_room=rematch_room,
            local_base_url=lambda: "http://127.0.0.1:6332",
        )
        self.bus = CompanionExtensionBus(self.controller.context)
        self.token = self.bus.register_mobile_game_provider("starlight_game", self.provider)
        self.bridge = MobileGameBridge(self.controller)

    async def test_create_and_rematch_forward_side_and_difficulty_and_stay_compat_with_legacy_provider(self):
        res = await self.bridge.create(
            "valid-session-token-123456",
            "req-side-1",
            "xiangqi",
            via_mobile_gateway=True,
            side="human_red",
            difficulty="hard",
        )
        self.assertEqual(res["state"], "succeeded")
        self.assertEqual(self.received_create["side"], "human_red")
        self.assertEqual(self.received_create["difficulty"], "hard")

        rem = await self.bridge.rematch(
            "valid-session-token-123456",
            "room-s1",
            force=True,
            via_mobile_gateway=True,
            side="human_black",
            difficulty="normal",
        )
        self.assertEqual(rem["state"], "succeeded")
        self.assertEqual(self.received_rematch["side"], "human_black")
        self.assertEqual(self.received_rematch["difficulty"], "normal")

        # Legacy provider that doesn't declare `side` or `difficulty` still works cleanly via _supported_kwargs!
        legacy_calls: list = []

        async def legacy_create(user_id, game_type, *, via_mobile_gateway=False, request_id=""):
            legacy_calls.append((user_id, game_type, request_id))
            return {"url": "http://127.0.0.1:6332/room/tok-leg", "room_id": "room-leg", "game_type": game_type}

        self.bus.unregister_mobile_game_provider(self.token)
        legacy_provider = SimpleNamespace(
            mobile_status=lambda: {"ready": True, "games": []},
            mobile_create_room=legacy_create,
            local_base_url=lambda: "http://127.0.0.1:6332",
        )
        self.token = self.bus.register_mobile_game_provider("legacy_game", legacy_provider)
        res_legacy = await self.bridge.create(
            "valid-session-token-123456",
            "req-legacy-1",
            "gomoku",
            via_mobile_gateway=True,
            side="random",
            difficulty="easy",
        )
        self.assertEqual(res_legacy["state"], "succeeded")
        self.assertEqual(len(legacy_calls), 1)
