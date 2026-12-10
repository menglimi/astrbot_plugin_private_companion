"""Paired phone game calls delegate strictly to CEP v1 external game providers."""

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
from astrbot_host.extension_bus import MobileGameProviderRegistry
from astrbot_host.mobile_game import (
    EXTERNAL_GAME_PLUGIN_ID,
    MobileGameBridge,
    discover_external_game_provider,
    external_game_local_base_url,
)
from astrbot_host.native_extensions.reality import mobile_gateway
from astrbot_host.native_extensions.reality.mobile_gateway import MobileGatewayMixin
from companion_v2.execution.models import TaskError


TOKEN = "valid-session-token-123456"


class ExternalGameBridgeTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        together_support.MobileTogetherBridgeTests.setUp(self)
        self.raw_status = {
            "available": True,
            "enabled": True,
            "running": False,
            "ready": True,
            "blockers": [],
            "games": [
                {"game_type": "gomoku", "label": "五子棋", "description": "15x15 对弈", "enabled": True, "secret": "x"},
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
        self.star = SimpleNamespace(
            root_dir_name=EXTERNAL_GAME_PLUGIN_ID,
            name="星光游戏伴侣",
            activated=True,
            star_cls=SimpleNamespace(extension_api=self.ext_api),
        )
        self.stars = [self.star]
        self.bus = SimpleNamespace(mobile_game_providers=MobileGameProviderRegistry())
        self.controller.context = SimpleNamespace(get_all_stars=lambda: list(self.stars))
        self.bridge = MobileGameBridge(self.controller, extension_bus_getter=lambda: self.bus)

    def test_discovery_prefers_cep_registry_and_falls_back_to_activated_duck_typing(self):
        self.assertEqual(discover_external_game_provider(self.controller.context, extension_bus=self.bus), ("external_plugin", self.ext_api))
        registered = SimpleNamespace(
            room_server=SimpleNamespace(local_base_url="http://127.0.0.1:6339"),
            mobile_status=lambda: {"ready": True, "games": []},
            mobile_create_room=AsyncMock(),
        )
        token = self.bus.mobile_game_providers.register("cep_games", registered)
        self.assertEqual(discover_external_game_provider(self.controller.context, extension_bus=self.bus), ("cep_games", registered))
        self.bus.mobile_game_providers.unregister(token)
        self.star.activated = False
        self.assertIsNone(discover_external_game_provider(self.controller.context, extension_bus=self.bus))

    def test_local_base_url_enforces_loopback_origin(self):
        self.assertEqual(external_game_local_base_url(self.controller.context), "http://127.0.0.1:6331")
        for unsafe in ("http://169.254.169.254:80", "http://example.com:6331", "file:///etc/passwd", "http://127.0.0.1:6331?x=1", ""):
            self.local_url = unsafe
            self.assertEqual(external_game_local_base_url(self.controller.context), "")

    def test_status_requires_bound_private_target_and_sanitizes_catalog(self):
        result = self.bridge.status(TOKEN)
        self.assertTrue(result["matched"])
        self.assertTrue(result["ready"])
        self.assertEqual(result["engine"], "external_plugin")
        self.assertEqual(result["games"], ["gomoku", "hanabi"])
        self.assertNotIn("must-not-leak", json.dumps(result))
        self.assertNotIn("secret", json.dumps(result))

        unmatched = self.bridge.status("other-session-token-123456")
        self.assertFalse(unmatched["matched"])
        self.assertEqual(unmatched["games"], [])

        self.stars = []
        missing = self.bridge.status(TOKEN)
        self.assertTrue(missing["matched"])
        self.assertFalse(missing["available"])
        self.assertFalse(missing["ready"])
        self.assertEqual(missing["reason"], "external_game_plugin_missing")

    async def test_create_supports_idempotency_conflict_and_strips_legacy_prefix(self):
        first = await self.bridge.create(TOKEN, "req-game-1", "native_v2:gomoku", via_mobile_gateway=True)
        second = await self.bridge.create(TOKEN, "req-game-1", "gomoku", via_mobile_gateway=True)
        self.assertEqual(first["state"], "succeeded")
        self.assertEqual(first["result"]["engine"], "external_plugin")
        self.assertEqual(first["result"]["room_id"], "room-1")
        self.assertNotIn("internal", json.dumps(first))
        self.assertEqual(second["result"]["url"], first["result"]["url"])
        self.ext_api.mobile_create_room.assert_awaited_once()

        with self.assertRaises(TaskError) as raised:
            await self.bridge.create(TOKEN, "req-game-1", "hanabi", via_mobile_gateway=True)
        self.assertEqual(raised.exception.code, "mobile_request_id_conflict")

    async def test_create_rejects_missing_plugin_bad_input_and_non_loopback_gateway_url(self):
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

        self.stars = []
        with self.assertRaises(TaskError) as raised:
            await self.bridge.create(TOKEN, "req-missing", "gomoku")
        self.assertEqual(raised.exception.code, "external_game_plugin_missing")

    async def test_create_rechecks_context_and_provider_identity_after_await(self):
        replacement = deepcopy(self.context)
        replacement.key = "context-new-persona"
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
            self.star.star_cls = SimpleNamespace(extension_api=deepcopy(self.ext_api))
            return {"url": "http://127.0.0.1:6331/room/tok-1", "room_id": "room-1", "game_type": "gomoku"}

        self.ext_api.mobile_create_room.side_effect = swap_provider
        with self.assertRaises(TaskError) as raised:
            await self.bridge.create(TOKEN, "req-prov", "gomoku", via_mobile_gateway=True)
        self.assertEqual(raised.exception.code, "mobile_v2_provider_changed")

    async def test_rematch_delegates_and_maps_lookup_error(self):
        res = await self.bridge.rematch(TOKEN, "room-1", force=True, via_mobile_gateway=True)
        self.assertEqual(res["state"], "succeeded")
        self.assertTrue(res["result"]["rematched"])
        self.assertEqual(res["result"]["engine"], "external_plugin")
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

    def native_extension(self, extension_id):
        raise AssertionError("game status/upstream must not depend on removed native game service")

    def _mobile_enabled(self):
        return True

    def _cfg_str(self, _key, default=""):
        return default

    def _cfg_bool(self, _key, default=False):
        return default

    def _mobile_session_user_for_v2(self, token):
        return "12345" if token == TOKEN else ""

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
            "available": True,
            "enabled": True,
            "running": False,
            "ready": True,
            "engine": "external_plugin",
            "games": [
                {"game_type": "gomoku", "label": "五子棋", "description": "15x15 对弈", "enabled": True},
                {"game_type": "hanabi", "label": "花火", "description": "合作烟花", "enabled": True},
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
        self.running_url = "http://127.0.0.1:6335"
        self.status_calls = []
        self.together_tokens = []

        def ext_status(*, via_mobile_gateway=False):
            self.status_calls.append(via_mobile_gateway)
            return dict(self.game_status)

        self.ext_provider = SimpleNamespace(
            mobile_status=ext_status,
            mobile_create_room=AsyncMock(return_value={"room_id": "r-1", "url": "http://127.0.0.1:6335/room/tok-1"}),
            local_base_url=lambda: self.running_url,
        )
        self.bus = SimpleNamespace(
            mobile_game_providers=MobileGameProviderRegistry(),
            gateway_extensions=SimpleNamespace(has_extensions=lambda: False),
        )
        self.provider_token = self.bus.mobile_game_providers.register("game_companion", self.ext_provider)

        def together_status(token, *, via_mobile_gateway=False):
            self.together_tokens.append((token, via_mobile_gateway))
            return self.together_status

        self.gateway = Gateway(SimpleNamespace(
            extension_bus=self.bus,
            companion_v2_mobile_together_status=together_status,
        ))

    async def test_status_exposes_external_games_via_cep_registry(self):
        body = await self.gateway._mobile_status_response({"user_id": "12345"}, session_token=TOKEN)
        self.assertEqual(self.status_calls, [True])
        self.assertEqual(self.together_tokens, [(TOKEN, True)])
        data = body["data"]
        self.assertEqual(data["games"]["providers"], ["game_companion"])
        self.assertEqual([g["game_type"] for g in data["games"]["games"]], ["gomoku", "hanabi"])
        self.assertTrue(data["capabilities"]["games"])
        self.assertNotIn("session_token", json.dumps(body))

    async def test_unmatched_or_missing_token_has_no_game_capabilities(self):
        body = await self.gateway._mobile_status_response({}, session_token="unknown-token-123456")
        self.assertEqual(body["data"]["games"]["games"], [])
        self.assertFalse(body["data"]["capabilities"]["games"])

        body_no_tok = await self.gateway._mobile_status_response({"user_id": "12345"})
        self.assertEqual(body_no_tok["data"]["games"]["games"], [])
        self.assertFalse(body_no_tok["data"]["capabilities"]["games"])

    async def test_missing_external_plugin_returns_install_hint_blocker(self):
        self.bus.mobile_game_providers.unregister(self.provider_token)
        body = await self.gateway._mobile_status_response({"user_id": "12345"}, session_token=TOKEN)
        self.assertFalse(body["data"]["capabilities"]["games"])
        self.assertIn("外部游戏扩展插件", body["data"]["games"]["blockers"][0])

    def test_room_upstream_resolves_ext_game_loopback_and_clears_when_stopped(self):
        self.assertEqual(self.gateway._mobile_room_upstream("ext_game"), "http://127.0.0.1:6335")
        self.assertEqual(self.gateway._mobile_room_upstream("game"), "")
        self.running_url = ""
        self.assertEqual(self.gateway._mobile_room_upstream("ext_game"), "")
        self.assertNotIn("ext_game", self.gateway._mobile_room_upstream_cache)

    async def test_status_discovery_times_out_independently(self):
        async def slow_game(*, via_mobile_gateway=False):
            await asyncio.sleep(0.1)
            return self.game_status

        async def slow_together(token, *, via_mobile_gateway=False):
            await asyncio.sleep(0.1)
            return self.together_status

        self.ext_provider.mobile_status = slow_game
        self.gateway.api.companion_v2_mobile_together_status = slow_together
        with patch.object(mobile_gateway, "MOBILE_STATUS_DISCOVERY_TIMEOUT_SECONDS", 0.01):
            body = await self.gateway._mobile_status_response({"user_id": "12345"}, session_token=TOKEN)
        self.assertEqual(body["data"]["games"]["games"], [])
        self.assertIn("暂时无法", body["data"]["games"]["blockers"][0])


if __name__ == "__main__":
    unittest.main()
