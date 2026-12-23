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


class WindowAfterglowAuthorizationVersionTests(unittest.IsolatedAsyncioTestCase):
    """Verify CEP v2 record/recent_external_afterglow honor WindowGrants authorization_version."""

    def test_afterglow_record_and_recent_forward_authorization_version(self):
        import asyncio
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from astrbot_host.extension_access import WindowGrants
        from astrbot_host.multi_settings import PrivateTarget
        from companion_v2.execution.models import TaskContext
        from companion_v2.storage.runtime import StorageRuntime
        from tests.test_cep_v1_and_game_compat_and_v2_security import NOW, _make_api, _make_private_context

        plugin_id = "astrbot_plugin_map_companion"
        plugin_obj = object()
        with TemporaryDirectory() as tmpdir:
            runtime = StorageRuntime.open(data_root=Path(tmpdir), installation_id="inst-sec")
            try:
                target = PrivateTarget("solo", "qq-main", "solo", "bot-1", "solo-user")
                raw_ctx = _make_private_context("solo-user", account_id="solo", key_suffix="solo")
                ctx = TaskContext(raw_ctx.actor, raw_ctx.role_binding, raw_ctx.audience)
                app = SimpleNamespace(runtime=runtime, tasks=SimpleNamespace(now=lambda: NOW))
                app.private_account_link_active_binding = lambda member: {
                    "ok": True,
                    "target_id": "solo",
                    "scope_key": ctx.scope.key,
                    "role_id": ctx.role_binding.role.subject_id,
                    "owner_bot_id": "solo",
                    "role_binding_revision": ctx.role_binding.revision,
                    "session_id": f"qq-main:FriendMessage:{ctx.scope.session_id}",
                }
                controller, host, api = _make_api(
                    session=SimpleNamespace(application=app),
                    settings=SimpleNamespace(
                        primary_targets=(target,),
                        all_targets=(target,),
                        personas=(SimpleNamespace(role_id="role-alpha", bot_id="bot-1", persona_id="persona-a"),),
                    ),
                )
                controller._control_lock = asyncio.Lock()
                controller.authority = SimpleNamespace(
                    target=lambda key: target,
                    context=lambda key, _: ctx,
                )
                host.get_registered_star = lambda name: (
                    SimpleNamespace(name=plugin_id, activated=True, star_cls=plugin_obj)
                    if name == plugin_id
                    else None
                )
                try:
                    token = api.register_extension(
                        plugin_id,
                        plugin_id=plugin_id,
                        plugin=plugin_obj,
                        capabilities=("afterglow.record", "external_state.write"),
                    )
                    grants = WindowGrants(api)
                    selection = {"target_id": "solo", "role_id": "role-alpha", "bot_id": "bot-1"}
                    dash = grants.dashboard(selection)
                    ext_row = next(item for item in dash["extensions"] if item["extension_id"] == plugin_id)
                    grants.update(
                        selection,
                        extension_id=plugin_id,
                        capabilities=["afterglow.record", "external_state.write"],
                        context_key=dash["context_key"],
                        edit_token=ext_row["edit_token"],
                    )
                    resolved_target = api.get_extension_target(extension_id=plugin_id, extension_token=token)
                    self.assertTrue(resolved_target["ok"], resolved_target)
                    auth_base = {
                        "extension_id": plugin_id,
                        "extension_token": token,
                        "user_id": resolved_target["user_id"],
                        "account_id": resolved_target["account_id"],
                        "role_id": resolved_target["role_id"],
                        "window_id": resolved_target["window_id"],
                    }

                    # Omitted or stale authorization_version must fail with authorization_changed
                    missing_ver = api.record_external_afterglow(
                        "ag-missing-ver",
                        source_plugin=plugin_id,
                        kind="window_interaction",
                        summary="递了一杯热饮",
                        **auth_base,
                    )
                    self.assertFalse(missing_ver["ok"])
                    self.assertEqual(missing_ver["reason"], "authorization_changed")

                    stale_ver = api.record_external_afterglow(
                        "ag-stale-ver",
                        authorization_version="stale-version-000",
                        source_plugin=plugin_id,
                        kind="window_interaction",
                        summary="递了一杯热饮",
                        **auth_base,
                    )
                    self.assertFalse(stale_ver["ok"])
                    self.assertEqual(stale_ver["reason"], "authorization_changed")

                    # Matching authorization_version succeeds cleanly!
                    ok_res = api.record_external_afterglow(
                        "ag-live-001",
                        authorization_version=resolved_target["authorization_version"],
                        source_plugin=plugin_id,
                        kind="window_interaction",
                        summary="递了一杯热饮",
                        mood_cue="warm",
                        **auth_base,
                    )
                    self.assertTrue(ok_res["ok"], ok_res)

                    recent = api.recent_external_afterglows(
                        authorization_version=resolved_target["authorization_version"],
                        **auth_base,
                    )
                    self.assertEqual(len(recent), 1)
                    self.assertEqual(recent[0]["event_id"], "ag-live-001")

                    # Revoking afterglow.record produces capability_denied even with new authorization_version
                    dash2 = grants.dashboard(selection)
                    ext_row2 = next(item for item in dash2["extensions"] if item["extension_id"] == plugin_id)
                    grants.update(
                        selection,
                        extension_id=plugin_id,
                        capabilities=["external_state.write"],
                        context_key=dash2["context_key"],
                        edit_token=ext_row2["edit_token"],
                    )
                    resolved_target2 = api.get_extension_target(extension_id=plugin_id, extension_token=token)
                    denied_res = api.record_external_afterglow(
                        "ag-denied-001",
                        authorization_version=resolved_target2["authorization_version"],
                        source_plugin=plugin_id,
                        kind="window_interaction",
                        summary="递了一杯热饮",
                        **auth_base,
                    )
                    self.assertFalse(denied_res["ok"])
                    self.assertEqual(denied_res["reason"], "capability_denied")
                finally:
                    api.close_extensions()
            finally:
                runtime.close()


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
