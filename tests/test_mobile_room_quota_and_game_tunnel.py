"""Tests for detached room quota eviction on mode switch and skipping cloudflared in mobile game gateway."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace as NS
import unittest

from astrbot_host.mobile_game import _MOBILE_GATEWAY_GAME_CTX, is_mobile_gateway_game_context
from astrbot_host.native_extensions.game.rooms_methods import GameRoomsMethods
from astrbot_host.native_extensions.together.rooms_methods import TogetherRoomsMethods


class _FakeTogetherHost(TogetherRoomsMethods):
    def __init__(self, *, max_per_user: int = 1):
        self.max_rooms_per_user = max_per_user
        self.max_total_rooms = 8
        self.rooms = {}
        self.detached_rooms = {}
        self.closed_ids: list[str] = []

    def _active_unique_rooms(self):
        return list(self.rooms.values())

    async def close_room(self, room):
        self.closed_ids.append(room.room_id)
        self.rooms.pop(room.room_id, None)
        if room.resume_token:
            self.detached_rooms.pop(room.resume_token, None)


class _FakeRoomServer:
    def __init__(self):
        self.running = False
        self.start_calls = 0
        self.local_base_url = "http://127.0.0.1:6331"

    async def start(self):
        self.start_calls += 1
        self.running = True


class _FakeGameHost(GameRoomsMethods):
    def __init__(self):
        self.server_enabled = True
        self.room_server = _FakeRoomServer()
        self._native_provider = NS(issue_web_ticket=lambda gid: f"tkt-{gid}")
        self.tunnel_calls = 0

    async def _ensure_mobile_room_access(self):
        self.tunnel_calls += 1
        return "https://tunnel.example.test"


class MobileRoomQuotaAndGameTunnelTests(unittest.IsolatedAsyncioTestCase):
    async def test_evicts_oldest_detached_room_when_at_user_quota(self):
        host = _FakeTogetherHost(max_per_user=1)
        old_room = NS(room_id="room-old-11111", mode="call", user_id="u1", resume_token="res-old", created_at=100.0)
        host.rooms[old_room.room_id] = old_room
        host.detached_rooms["res-old"] = old_room

        await host._evict_detached_room_if_at_quota("u1")
        self.assertEqual(host.closed_ids, ["room-old-11111"])
        self.assertEqual(host.rooms, {})
        self.assertEqual(host.detached_rooms, {})

    async def test_does_not_evict_connected_non_detached_room(self):
        host = _FakeTogetherHost(max_per_user=1)
        live_room = NS(room_id="room-live-22222", mode="watch", user_id="u1", resume_token="", created_at=100.0)
        host.rooms[live_room.room_id] = live_room

        await host._evict_detached_room_if_at_quota("u1")
        self.assertEqual(host.closed_ids, [])
        self.assertIn("room-live-22222", host.rooms)

    async def test_mobile_gateway_game_context_skips_public_tunnel(self):
        host = _FakeGameHost()
        self.assertFalse(is_mobile_gateway_game_context())

        # Inside mobile gateway context: uses local room server without calling _ensure_mobile_room_access
        tok = _MOBILE_GATEWAY_GAME_CTX.set(True)
        try:
            self.assertTrue(is_mobile_gateway_game_context())
            access = await host.native_game_room_access("game-42", before_dispatch=lambda: None)
        finally:
            _MOBILE_GATEWAY_GAME_CTX.reset(tok)

        self.assertEqual(access["state"], "ready")
        self.assertEqual(access["url"], "http://127.0.0.1:6331/native/tkt-game-42")
        self.assertEqual(host.tunnel_calls, 0)
        self.assertEqual(host.room_server.start_calls, 1)

        # Outside mobile gateway context: still calls _ensure_mobile_room_access
        access2 = await host.native_game_room_access("game-43", before_dispatch=lambda: None)
        self.assertEqual(access2["url"], "https://tunnel.example.test/native/tkt-game-43")
        self.assertEqual(host.tunnel_calls, 1)


if __name__ == "__main__":
    unittest.main()
