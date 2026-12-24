"""Paired phone game calls strictly delegate through CEP."""

from __future__ import annotations

import asyncio
from copy import deepcopy
import json
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

from tests import test_mobile_together as together_support
# Establish the temporary SDK import root before importing the actual gateway.
from tests import test_astrbot_staging_host as host_support  # noqa: F401
from astrbot_host.core_reply_tools import is_lean_preserved_host_tool
from astrbot_host.extension_bus import CompanionExtensionBus
from astrbot_host.mobile_game import (
    MobileGameBridge,
    discover_mobile_game_provider,
    external_game_local_base_url,
)
from astrbot_host.native_extensions.reality import mobile_gateway
from astrbot_host.native_extensions.reality.mobile_gateway import MobileGatewayMixin
from companion_v2.execution.models import TaskError

GAME_PROVIDER_ID = "starlight_game"


TOKEN = "valid-session-token-123456"


class CEPGameProviderBridgeTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        together_support.MobileTogetherBridgeTests.setUp(self)
        self.raw_status = {
            "available": True,
            "enabled": True,
            "running": False,
            "ready": True,
            "blockers": [],
            "games": [
                {
                    "game_type": "gomoku",
                    "label": "五子棋",
                    "title": "五子棋对弈",
                    "description": "15x15 对弈",
                    "enabled": True,
                    "mode": "board",
                    "engine": "starlight",
                    "category": "board",
                    "tags": ["棋类", "双人"],
                    "min_players": 2,
                    "max_players": 2,
                    "supports_lite_ui": True,
                    "secret": "x",
                },
                {"game_type": "hanabi", "label": "花火", "description": "合作烟花", "enabled": True},
                {"game_type": "disabled_one", "label": "已关闭", "enabled": False},
                {"game_type": "../bad", "label": "非法", "enabled": True},
            ],
        }
        self.local_url = "http://127.0.0.1:6331"
        self.ext_api = SimpleNamespace(
            mobile_status=lambda *, via_mobile_gateway=False: dict(self.raw_status),
            mobile_create_room=AsyncMock(return_value={
                "url": "http://127.0.0.1:6331/room/tok-1?visitor_token=v-1",
                "room_id": "room-1",
                "game_type": "gomoku",
                "reused_room": False,
                "switched_game": False,
                "internal": "must-not-leak",
            }),
            mobile_rematch_room=AsyncMock(return_value={
                "rematched": True,
                "previous_room_id": "room-1",
                "room_id": "room-1",
                "game_type": "gomoku",
                "url": "http://127.0.0.1:6331/room/tok-1?visitor_token=v-1",
            }),
            local_base_url=lambda: self.local_url,
        )
        self.game_bus = CompanionExtensionBus(self.controller.context)
        self.provider_token = self.game_bus.register_mobile_game_provider(
            GAME_PROVIDER_ID, self.ext_api
        )
        self.bridge = MobileGameBridge(self.controller)

    def test_discovery_uses_active_cep_registry_provider(self):
        self.assertEqual(
            discover_mobile_game_provider(self.controller.context),
            (GAME_PROVIDER_ID, self.ext_api),
        )
        self.game_bus.unregister_mobile_game_provider(self.provider_token)
        self.assertIsNone(discover_mobile_game_provider(self.controller.context))

    def test_local_base_url_enforces_loopback_origin(self):
        self.assertEqual(external_game_local_base_url(self.controller.context), "http://127.0.0.1:6331")
        for unsafe in (
            "http://example.com:6331",
            "http://127.0.0.1:80",
            "file:///etc/passwd",
            "http://127.0.0.1:6331?x=1",
            "",
        ):
            self.local_url = unsafe
            self.assertEqual(external_game_local_base_url(self.controller.context), "")

    def test_status_requires_bound_private_target_and_sanitizes_catalog(self):
        result = self.bridge.status(TOKEN)
        self.assertTrue(result["matched"])
        self.assertTrue(result["ready"])
        self.assertEqual(result["engine"], "external_game_companion")
        self.assertEqual(result["provider_id"], GAME_PROVIDER_ID)
        self.assertEqual(result["games"], ["gomoku", "hanabi"])
        self.assertEqual(result["game_items"][0]["title"], "五子棋对弈")
        self.assertEqual(result["game_items"][0]["engine"], "starlight")
        self.assertEqual(result["game_items"][0]["category"], "board")
        self.assertEqual(result["game_items"][0]["tags"], ["棋类", "双人"])
        self.assertTrue(result["game_items"][0]["supports_lite_ui"])
        self.assertNotIn("must-not-leak", json.dumps(result))
        self.assertNotIn("secret", json.dumps(result))

        unmatched = self.bridge.status("other-session-token-123456")
        self.assertFalse(unmatched["matched"])
        self.assertEqual(unmatched["games"], [])

        self.game_bus.unregister_mobile_game_provider(self.provider_token)
        missing = self.bridge.status(TOKEN)
        self.assertTrue(missing["matched"])
        self.assertFalse(missing["available"])
        self.assertFalse(missing["ready"])
        self.assertEqual(missing["reason"], "external_game_plugin_missing")

    async def test_registered_provider_accepts_older_catalog_fields_and_async_status(self):
        long_game_id = "long_game_" + "a" * 55
        self.ext_api.mobile_status = AsyncMock(return_value={
            "ready": True,
            "games": [{"id": long_game_id, "name": "合作游戏"}, {"type": "disabled", "enabled": False}],
        })
        status = await self.bridge.status(TOKEN)
        self.assertTrue(status["ready"])
        self.assertEqual(status["games"], [long_game_id])
        self.assertEqual(status["game_items"][0]["label"], "合作游戏")

        self.ext_api.local_base_url = None
        self.ext_api.room_server = SimpleNamespace(local_base_url=self.local_url)
        self.assertEqual(external_game_local_base_url(self.controller.context), self.local_url)

        self.ext_api.mobile_create_room.return_value = {
            "game_id": "old-room-id", "url": self.local_url + "/room/tok", "game_type": long_game_id,
        }
        receipt = await self.bridge.create(TOKEN, "req-game-long", long_game_id, via_mobile_gateway=True)
        self.assertEqual(receipt["result"]["room_id"], "old-room-id")

    async def test_create_supports_idempotency_conflict_and_legacy_prefix(self):
        first = await self.bridge.create(TOKEN, "req-game-1", "native_v2:gomoku", via_mobile_gateway=True)
        second = await self.bridge.create(TOKEN, "req-game-1", "gomoku", via_mobile_gateway=True)
        self.assertEqual(first["state"], "succeeded")
        self.assertEqual(first["result"]["engine"], "external_game_companion")
        self.assertEqual(first["result"]["room_id"], "room-1")
        self.assertNotIn("internal", json.dumps(first))
        self.assertEqual(second["result"]["url"], first["result"]["url"])
        self.ext_api.mobile_create_room.assert_awaited_once()
        self.assertTrue(self.ext_api.mobile_create_room.await_args.kwargs["via_mobile_gateway"])
        self.assertEqual(self.ext_api.mobile_create_room.await_args.kwargs["request_id"], "req-game-1")

        with self.assertRaises(TaskError) as raised:
            await self.bridge.create(TOKEN, "req-game-1", "hanabi", via_mobile_gateway=True)
        self.assertEqual(raised.exception.code, "mobile_request_id_conflict")

    async def test_create_rejects_missing_provider_bad_input_and_non_loopback_gateway_url(self):
        for bad_req in ("", "has spaces", None):
            with self.assertRaises(TaskError) as raised:
                await self.bridge.create(TOKEN, bad_req, "gomoku")
            self.assertEqual(raised.exception.code, "mobile_request_id_required")

        with self.assertRaises(TaskError) as raised:
            await self.bridge.create(TOKEN, "req-bad-kind", "../etc")
        self.assertEqual(raised.exception.code, "mobile_game_invalid")

        self.ext_api.mobile_create_room.return_value["url"] = "http://evil.example/room/tok-1"
        with self.assertRaises(TaskError) as raised:
            await self.bridge.create(TOKEN, "req-ssrf", "gomoku", via_mobile_gateway=True)
        self.assertEqual(raised.exception.code, "mobile_game_result_invalid")

        self.game_bus.unregister_mobile_game_provider(self.provider_token)
        with self.assertRaises(TaskError) as raised:
            await self.bridge.create(TOKEN, "req-missing", "gomoku")
        self.assertEqual(raised.exception.code, "external_game_plugin_missing")

    async def test_create_rechecks_context_and_provider_identity_after_await(self):
        replacement = deepcopy(self.context)
        replacement.role_binding.role.subject_id = "role-b"

        async def swap_context(*_args, **_kwargs):
            self.session.profile.target = replacement
            return {"url": "http://127.0.0.1:6331/room/tok-1", "room_id": "room-1", "game_type": "gomoku"}

        self.ext_api.mobile_create_room.side_effect = swap_context
        with self.assertRaises(TaskError) as raised:
            await self.bridge.create(TOKEN, "req-ctx", "gomoku", via_mobile_gateway=True)
        self.assertEqual(raised.exception.code, "mobile_v2_context_changed")

        self.session.profile.target = self.context

        async def swap_provider(*_args, **_kwargs):
            replacement_provider = deepcopy(self.ext_api)
            self.game_bus.unregister_mobile_game_provider(self.provider_token)
            self.provider_token = self.game_bus.register_mobile_game_provider(
                GAME_PROVIDER_ID, replacement_provider
            )
            return {"url": "http://127.0.0.1:6331/room/tok-1", "room_id": "room-1", "game_type": "gomoku"}

        self.ext_api.mobile_create_room.side_effect = swap_provider
        with self.assertRaises(TaskError) as raised:
            await self.bridge.create(TOKEN, "req-prov", "gomoku", via_mobile_gateway=True)
        self.assertEqual(raised.exception.code, "mobile_v2_provider_changed")

    async def test_rematch_delegates_and_maps_lookup_error(self):
        result = await self.bridge.rematch(TOKEN, "room-1", force=True, via_mobile_gateway=True)
        self.assertEqual(result["state"], "succeeded")
        self.assertTrue(result["result"]["rematched"])
        self.assertEqual(result["result"]["engine"], "external_game_companion")
        self.ext_api.mobile_rematch_room.assert_awaited_once()

        self.ext_api.mobile_rematch_room.side_effect = LookupError("missing")
        with self.assertRaises(TaskError) as raised:
            await self.bridge.rematch(TOKEN, "room-other", via_mobile_gateway=True)
        self.assertEqual(raised.exception.code, "game_not_found_in_scope")

    def test_lean_group_mode_preserves_game_companion_tools(self):
        for name in ("game_companion_create_room", "game_companion_join_remote", "game_companion_recall_match"):
            self.assertTrue(is_lean_preserved_host_tool(name))


class Gateway(MobileGatewayMixin):
    def __init__(self, api, context=None):
        self.api = api
        self.context = context
        self._mobile_gateway_init()

    def v2_host_api(self):
        return self.api

    def _cfg_str(self, _key, default=""):
        return default

    def _cfg_int(self, _key, default=0, minimum=0, maximum=None):
        return default

    def native_extension(self, extension_id):
        raise AssertionError("game status/upstream must not depend on removed native game service")

    def _mobile_reality_status(self):
        return {"available": True}

    def _mobile_location_snapshot(self, user_id):
        return {"user_id": user_id}

    _mobile_device_snapshot = _mobile_activity_snapshot = _mobile_telemetry_snapshot = _mobile_screen_status = _mobile_location_snapshot

    def _mobile_telemetry_enabled(self):
        return True

    _mobile_activity_enabled = _mobile_screen_upload_enabled = _mobile_telemetry_enabled


class MobileGatewayStatusTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.game_status = {
            "matched": True,
            "available": True,
            "enabled": True,
            "running": False,
            "ready": True,
            "engine": "external_game_companion",
            "provider_id": GAME_PROVIDER_ID,
            "games": ["gomoku", "hanabi"],
            "game_items": [
                {"game_type": "gomoku", "label": "五子棋", "description": "15x15 对弈", "enabled": True, "mode": "external_game_companion"},
                {"game_type": "hanabi", "label": "花火", "description": "合作烟花", "enabled": True, "mode": "external_game_companion"},
            ],
        }
        self.together_status = {
            "matched": True,
            "available": True,
            "ready": True,
            "running": False,
            "capabilities": {"create": True, "invite": False, "join": True},
            "modes": ["watch", "work"],
        }
        self.game_tokens = []
        self.together_tokens = []

        def game_status(token):
            self.game_tokens.append(token)
            return self.game_status

        def together_status(token, *, via_mobile_gateway=False):
            self.together_tokens.append((token, via_mobile_gateway))
            return self.together_status

        self.gateway = Gateway(SimpleNamespace(
            companion_v2_mobile_game_status=game_status,
            companion_v2_mobile_together_status=together_status,
        ))

    async def test_status_exposes_external_games_for_matched_phone(self):
        body = await self.gateway._mobile_status_response({"user_id": "12345"}, session_token=TOKEN)
        self.assertEqual(self.game_tokens, [TOKEN])
        self.assertEqual(self.together_tokens, [(TOKEN, True)])
        data = body["data"]
        self.assertEqual([g["game_type"] for g in data["games"]["games"]], ["gomoku", "hanabi"])
        self.assertTrue(data["capabilities"]["games"])
        self.assertNotIn("session_token", json.dumps(body))

    async def test_unmatched_or_missing_token_has_no_game_capabilities(self):
        self.game_status = {"matched": False, "ready": True, "games": ["gomoku"]}
        body = await self.gateway._mobile_status_response({"user_id": "99999"}, session_token=TOKEN)
        self.assertEqual(body["data"]["games"]["games"], [])
        self.assertFalse(body["data"]["capabilities"]["games"])

        body_no_tok = await self.gateway._mobile_status_response({"user_id": "12345"})
        self.assertEqual(body_no_tok["data"]["games"]["games"], [])
        self.assertFalse(body_no_tok["data"]["capabilities"]["games"])

    async def test_missing_external_plugin_returns_install_hint_blocker(self):
        self.game_status = {
            "matched": True,
            "available": False,
            "ready": False,
            "games": [],
            "game_items": [],
            "reason": "external_game_plugin_missing",
            "blockers": ["请通过 CEP 注册并启用移动游戏 Provider"],
        }
        body = await self.gateway._mobile_status_response({"user_id": "12345"}, session_token=TOKEN)
        self.assertFalse(body["data"]["capabilities"]["games"])
        self.assertIn("移动游戏 Provider", body["data"]["games"]["blockers"][0])

    def test_room_upstream_resolves_external_loopback_and_clears_when_stopped(self):
        running_url = "http://127.0.0.1:6335"
        host_context = SimpleNamespace()
        bus = CompanionExtensionBus(host_context)
        provider = SimpleNamespace(
            mobile_status=lambda: {"ready": False, "games": []},
            mobile_create_room=AsyncMock(),
            local_base_url=lambda: running_url,
        )
        bus.register_mobile_game_provider(GAME_PROVIDER_ID, provider)
        self.gateway.context = host_context
        self.assertEqual(self.gateway._mobile_room_upstream("game"), "http://127.0.0.1:6335")
        running_url = ""
        self.assertEqual(self.gateway._mobile_room_upstream("game"), "")
        self.assertNotIn("game", self.gateway._mobile_room_upstream_cache)

    async def test_status_discovery_times_out_independently(self):
        async def slow_game(token):
            await asyncio.sleep(0.1)
            return self.game_status

        async def slow_together(token, *, via_mobile_gateway=False):
            await asyncio.sleep(0.1)
            return self.together_status

        self.gateway.api = SimpleNamespace(
            companion_v2_mobile_game_status=slow_game,
            companion_v2_mobile_together_status=slow_together,
        )
        with patch.object(mobile_gateway, "MOBILE_STATUS_DISCOVERY_TIMEOUT_SECONDS", 0.01):
            body = await self.gateway._mobile_status_response({"user_id": "12345"}, session_token=TOKEN)
        self.assertEqual(body["data"]["games"]["games"], [])
        self.assertIn("暂时无法确认", body["data"]["games"]["blockers"][0])


if __name__ == "__main__":
    unittest.main()
