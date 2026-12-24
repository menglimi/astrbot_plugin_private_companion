"""Regression tests for mobile game activity lifecycle sync (start/update/end + labels + leave/reconcile)."""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

from aiohttp import web

from tests import test_mobile_together as together_support
from tests import test_astrbot_staging_host as host_support  # noqa: F401
from astrbot_host.activity_events import publish_activity
from astrbot_host.extension_bus import CompanionExtensionBus
from astrbot_host.integration_registry import UnifiedCompanionExtensionAPI
from astrbot_host.mobile_game import MobileGameBridge, shared_mobile_game_bridge
from astrbot_host.mobile_together import MobileTogetherBridge, shared_mobile_together_bridge
from astrbot_host.native_extensions.service import NativeService
from astrbot_host.native_extensions.reality.mobile_gateway import (
    MobileGatewayMixin,
    _MobileRequestState,
    _mobile_request_state,
)


GAME_PROVIDER_ID = "starlight_game"
TOKEN = "valid-session-token-123456"
OTHER_TOKEN = "other-session-token-123456"


class _FakeProxyRequest:
    def __init__(self, method: str, raw_path: str, *, body: bytes | None = None, headers: dict[str, str] | None = None):
        self.method = method
        self.raw_path = raw_path
        self.path = raw_path.partition("?")[0]
        self.headers = headers or {}
        self._body = body
        self.can_read_body = body is not None

    async def read(self) -> bytes:
        return self._body or b""


class _TestGateway(MobileGatewayMixin):
    def __init__(self, api, context=None):
        self.api = api
        self.context = context
        self._mobile_gateway_init()
        self._auth_map: dict[str, dict[str, str]] = {}

    def v2_host_api(self):
        return self.api

    def _cfg_str(self, _key, default=""):
        return default

    def _cfg_int(self, _key, default=0, minimum=0, maximum=None):
        return default

    def _cfg_bool(self, _key, default=False):
        return default

    def _mobile_authorize(self, *, allow_query_token: bool = False):
        token = self._mobile_token_from_request(allow_query=allow_query_token)
        return self._auth_map.get(token)

    def _mobile_external_origin(self) -> str:
        return "https://companion.example.test:6322"


class PublishActivityTests(unittest.TestCase):
    def test_publish_activity_emits_game_label_and_sanitized_end_result(self):
        host_ctx = SimpleNamespace()
        bus = CompanionExtensionBus(host_ctx)
        events: list[dict] = []
        bus.events.subscribe("activity.interaction", lambda payload: events.append(dict(payload)))

        ok_start = publish_activity(
            host_ctx,
            source="game",
            window_id="win-1",
            role_id="role-1",
            user_id="12345",
            session_id="room-snake-1",
            room_id="room-snake-1",
            phase="start",
            revision=0,
            game_type="neon_snake",
            activity_label="  光轮贪吃蛇\n",
        )
        self.assertTrue(ok_start)
        self.assertEqual(len(events), 1)
        start_ev = events[0]
        self.assertEqual(start_ev["schema"], "cep.activity.v1")
        self.assertEqual(start_ev["source"], "game")
        self.assertEqual(start_ev["kind"], "game_room_created")
        self.assertEqual(start_ev["phase"], "start")
        self.assertEqual(start_ev["revision"], 0)
        self.assertEqual(start_ev["game_type"], "neon_snake")
        self.assertEqual(start_ev["activity_label"], "光轮贪吃蛇")
        self.assertEqual(start_ev["game_label"], "光轮贪吃蛇")
        self.assertTrue(start_ev["co_present"])
        self.assertTrue(start_ev["active"])
        self.assertNotIn("result", start_ev)

        ok_end = publish_activity(
            host_ctx,
            source="game",
            window_id="win-1",
            role_id="role-1",
            user_id="12345",
            session_id="room-snake-1",
            room_id="room-snake-1",
            phase="end",
            revision=1,
            game_type="neon_snake",
            activity_label="光轮贪吃蛇",
            result={"outcome": "human_win", "moves": 42, "secret_moves": ["a1", "b2"]},
        )
        self.assertTrue(ok_end)
        self.assertEqual(len(events), 2)
        end_ev = events[1]
        self.assertEqual(end_ev["kind"], "game_room_ended")
        self.assertEqual(end_ev["phase"], "end")
        self.assertEqual(end_ev["revision"], 1)
        self.assertFalse(end_ev["co_present"])
        self.assertFalse(end_ev["active"])
        self.assertEqual(end_ev["activity_label"], "光轮贪吃蛇")
        self.assertEqual(end_ev["result"], {"outcome": "user", "moves": 42})

        # Invalid phase or missing identity returns False cleanly
        self.assertFalse(
            publish_activity(
                host_ctx,
                source="game",
                window_id="win-1",
                role_id="role-1",
                user_id="12345",
                session_id="room-snake-1",
                phase="invalid",
                revision=0,
            )
        )
        self.assertFalse(
            publish_activity(
                host_ctx,
                source="game",
                window_id="",
                role_id="role-1",
                user_id="12345",
                session_id="room-snake-1",
                phase="start",
                revision=0,
            )
        )

    def test_publish_activity_preserves_together_source_compatibility(self):
        host_ctx = SimpleNamespace()
        bus = CompanionExtensionBus(host_ctx)
        events: list[dict] = []
        bus.events.subscribe("activity.interaction", lambda payload: events.append(dict(payload)))

        ok = publish_activity(
            host_ctx,
            source="together",
            window_id="win-1",
            role_id="role-1",
            user_id="12345",
            session_id="tg-1",
            phase="start",
            revision=0,
            mode="watch",
            activity="watch_party",
        )
        self.assertTrue(ok)
        self.assertEqual(events[0]["source"], "together")
        self.assertEqual(events[0]["kind"], "together_room_created")
        self.assertEqual(events[0]["mode"], "watch")
        self.assertEqual(events[0]["activity"], "watch_party")
        self.assertNotIn("game_label", events[0])


class MobileGameActivitySyncTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        together_support.MobileTogetherBridgeTests.setUp(self)
        self.events: list[dict] = []
        self.alive_rooms: set[str] = set()
        self.room_statuses: dict[str, dict] = {}
        self.raw_status = {
            "available": True,
            "enabled": True,
            "running": True,
            "ready": True,
            "blockers": [],
            "games": [
                {"game_type": "neon_snake", "label": "光轮贪吃蛇", "title": "光轮贪吃蛇", "enabled": True},
                {"game_type": "gomoku", "label": "五子棋", "title": "五子棋", "enabled": True},
            ],
        }
        self.local_url = "http://127.0.0.1:6332"
        self.ext_api = SimpleNamespace(
            mobile_status=lambda *, via_mobile_gateway=False: dict(self.raw_status),
            mobile_create_room=AsyncMock(return_value={
                "url": "http://127.0.0.1:6332/room/tok-snake-1?visitor_token=v-1",
                "room_id": "room-snake-1",
                "game_type": "neon_snake",
                "game_title": "光轮贪吃蛇",
                "reused_room": False,
                "switched_game": False,
            }),
            mobile_rematch_room=AsyncMock(return_value={
                "rematched": True,
                "previous_room_id": "room-snake-1",
                "room_id": "room-snake-1",
                "game_type": "neon_snake",
                "game_title": "光轮贪吃蛇",
                "url": "http://127.0.0.1:6332/room/tok-snake-2?visitor_token=v-2",
            }),
            mobile_close_room=AsyncMock(return_value={"ok": True, "closed": True}),
            active_mobile_room_ids=lambda: set(self.alive_rooms),
            mobile_room_status=lambda room_id: self.room_statuses.get(room_id, {"alive": room_id in self.alive_rooms}),
            local_base_url=lambda: self.local_url,
        )
        self.api = UnifiedCompanionExtensionAPI(self.controller, claim=True)
        self.bus = self.api._extension_bus
        self.bus.events.subscribe("activity.interaction", lambda payload: self.events.append(dict(payload)))
        self.provider_token = self.api.register_mobile_game_provider(GAME_PROVIDER_ID, self.ext_api)
        self.bridge: MobileGameBridge = self.api._mobile_game
        self.gateway = _TestGateway(self.api, context=self.controller.context)
        self.gateway._auth_map[TOKEN] = {"user_id": "12345"}
        self.gateway._auth_map[OTHER_TOKEN] = {"user_id": "99999"}

    def tearDown(self):
        self.bridge._cancel_reconciler()
        together_support.MobileTogetherBridgeTests.tearDown(self)

    async def _drain_bus(self) -> None:
        await asyncio.sleep(0)
        await asyncio.sleep(0)

    async def test_create_start_and_notify_finished_end_idempotent(self):
        self.alive_rooms.add("room-snake-1")
        created = await self.api.companion_v2_mobile_game_create(
            TOKEN, "req-snake-1", "neon_snake", via_mobile_gateway=True
        )
        await self._drain_bus()
        self.assertEqual(created["result"]["game_label"], "光轮贪吃蛇")
        self.assertEqual(len(self.events), 1)
        start_ev = self.events[0]
        self.assertEqual(start_ev["source"], "game")
        self.assertEqual(start_ev["phase"], "start")
        self.assertEqual(start_ev["revision"], 0)
        self.assertEqual(start_ev["game_type"], "neon_snake")
        self.assertEqual(start_ev["activity_label"], "光轮贪吃蛇")
        self.assertEqual(start_ev["game_label"], "光轮贪吃蛇")
        self.assertEqual(start_ev["room_id"], "room-snake-1")
        self.assertEqual(start_ev["session_id"], "room-snake-1")
        self.assertTrue(start_ev["co_present"])

        # Idempotent create with same request_id must NOT re-emit start
        await self.api.companion_v2_mobile_game_create(
            TOKEN, "req-snake-1", "neon_snake", via_mobile_gateway=True
        )
        await self._drain_bus()
        self.assertEqual(len(self.events), 1)

        # Wrong user_id must not end another user's active match
        denied = self.api.notify_mobile_game_event(
            "finished", {"room_id": "room-snake-1", "user_id": "mobile:99999"}
        )
        await self._drain_bus()
        self.assertFalse(denied["ended"])
        self.assertEqual(len(self.events), 1)

        # Provider notifies game finished -> revision=1, phase="end"
        res1 = self.api.notify_mobile_game_event(
            "finished",
            {
                "room_id": "room-snake-1",
                "user_id": "mobile:12345",
                "game_type": "neon_snake",
                "game_title": "光轮贪吃蛇",
                "result": {"outcome": "human_win", "moves": 25},
            },
        )
        await self._drain_bus()
        self.assertTrue(res1["ok"])
        self.assertTrue(res1["ended"])
        self.assertEqual(res1["revision"], 1)
        self.assertEqual(len(self.events), 2)
        end_ev = self.events[1]
        self.assertEqual(end_ev["phase"], "end")
        self.assertEqual(end_ev["revision"], 1)
        self.assertEqual(end_ev["session_id"], start_ev["session_id"])
        self.assertEqual(end_ev["activity_label"], "光轮贪吃蛇")
        self.assertFalse(end_ev["co_present"])
        self.assertFalse(end_ev["active"])
        self.assertEqual(end_ev["result"]["outcome"], "user")
        self.assertEqual(end_ev["result"]["moves"], 25)

        # Second notification (e.g. room_destroyed after game_finished) is strictly idempotent
        res2 = self.api.notify_mobile_game_event("ended", room_id="room-snake-1", reason="room_destroyed")
        await self._drain_bus()
        self.assertTrue(res2["ok"])
        self.assertFalse(res2["ended"])
        self.assertFalse(res2["handled"])
        self.assertEqual(len(self.events), 2)

    async def test_older_provider_without_game_title_falls_back_to_cached_catalog_label(self):
        status = self.bridge.status(TOKEN)
        self.assertTrue(status["ready"])
        self.ext_api.mobile_create_room.return_value = {
            "url": "http://127.0.0.1:6332/room/tok-old?visitor_token=v-1",
            "room_id": "room-old-1",
            "game_type": "neon_snake",
            "reused_room": False,
            "switched_game": False,
        }
        await self.bridge.create(TOKEN, "req-old-1", "neon_snake", via_mobile_gateway=True)
        await self._drain_bus()
        self.assertEqual(len(self.events), 1)
        self.assertEqual(self.events[0]["activity_label"], "光轮贪吃蛇")

    async def test_game_switched_update_then_end_increments_revision_strictly(self):
        self.alive_rooms.add("room-snake-1")
        await self.api.companion_v2_mobile_game_create(
            TOKEN, "req-switch-1", "neon_snake", via_mobile_gateway=True
        )
        await self._drain_bus()
        self.assertEqual(self.events[-1]["revision"], 0)
        self.assertEqual(self.events[-1]["activity_label"], "光轮贪吃蛇")

        upd = self.api.notify_mobile_game_event(
            "updated",
            {
                "room_id": "room-snake-1",
                "game_type": "gomoku",
                "game_title": "五子棋",
            },
        )
        await self._drain_bus()
        self.assertTrue(upd["ok"])
        self.assertTrue(upd["updated"])
        self.assertEqual(upd["revision"], 1)
        self.assertEqual(len(self.events), 2)
        self.assertEqual(self.events[1]["phase"], "update")
        self.assertEqual(self.events[1]["revision"], 1)
        self.assertEqual(self.events[1]["game_type"], "gomoku")
        self.assertEqual(self.events[1]["activity_label"], "五子棋")
        self.assertTrue(self.events[1]["co_present"])

        end = self.api.notify_mobile_game_event(
            "finished",
            {"room_id": "room-snake-1", "result": {"outcome": "bot_win"}},
        )
        await self._drain_bus()
        self.assertTrue(end["ended"])
        self.assertEqual(end["revision"], 2)
        self.assertEqual(len(self.events), 3)
        self.assertEqual(self.events[2]["phase"], "end")
        self.assertEqual(self.events[2]["revision"], 2)
        self.assertEqual(self.events[2]["game_type"], "gomoku")
        self.assertEqual(self.events[2]["activity_label"], "五子棋")
        self.assertEqual(self.events[2]["result"]["outcome"], "role")

    async def test_rematch_ends_prior_session_and_starts_fresh_session(self):
        self.alive_rooms.add("room-snake-1")
        await self.api.companion_v2_mobile_game_create(
            TOKEN, "req-rematch-1", "neon_snake", via_mobile_gateway=True
        )
        await self._drain_bus()
        first_sid = self.events[0]["session_id"]

        await self.api.companion_v2_mobile_game_rematch(
            TOKEN, "room-snake-1", force=True, via_mobile_gateway=True
        )
        await self._drain_bus()
        self.assertEqual(len(self.events), 3)
        self.assertEqual(self.events[1]["phase"], "end")
        self.assertEqual(self.events[1]["revision"], 1)
        self.assertEqual(self.events[1]["session_id"], first_sid)
        self.assertEqual(self.events[2]["phase"], "start")
        self.assertEqual(self.events[2]["revision"], 0)
        self.assertNotEqual(self.events[2]["session_id"], first_sid)
        self.assertEqual(self.events[2]["activity_label"], "光轮贪吃蛇")

    async def test_proxy_leave_triggers_end_and_respects_pagehide_beacon(self):
        self.alive_rooms.add("room-snake-1")
        await self.api.companion_v2_mobile_game_create(
            TOKEN, "req-proxy-1", "neon_snake", via_mobile_gateway=True
        )
        await self._drain_bus()
        self.assertEqual(len(self.events), 1)

        with patch.object(
            self.gateway,
            "_mobile_room_proxy",
            new=AsyncMock(return_value=web.Response(status=200, text='{"ok": true}')),
        ):
            # 1. pagehide beacon without release=true does NOT prematurely end an active room
            beacon_req = _FakeProxyRequest(
                "POST",
                "/api/room/tok-snake-1/leave",
                body=json.dumps({"visitor_token": "v-1", "beacon": True, "reason": "pagehide"}).encode("utf-8"),
            )
            resp_beacon = await self.gateway._mobile_game_room_proxy(beacon_req)
            await self._drain_bus()
            self.assertEqual(resp_beacon.status, 200)
            self.assertEqual(len(self.events), 1)

            # 2. Explicit non-beacon leave immediately emits phase="end", revision=1
            leave_req = _FakeProxyRequest(
                "POST",
                "/api/room/tok-snake-1/leave",
                body=json.dumps({"visitor_token": "v-1", "release": True}).encode("utf-8"),
            )
            resp_leave = await self.gateway._mobile_game_room_proxy(leave_req)
            await self._drain_bus()
            self.assertEqual(resp_leave.status, 200)

        self.assertEqual(len(self.events), 2)
        self.assertEqual(self.events[1]["phase"], "end")
        self.assertEqual(self.events[1]["revision"], 1)
        self.assertEqual(self.events[1]["room_id"], "room-snake-1")
        self.assertEqual(self.events[1]["activity_label"], "光轮贪吃蛇")

    async def test_gateway_post_leave_route_closes_provider_and_emits_end(self):
        self.alive_rooms.add("room-snake-1")
        create_state = _MobileRequestState(
            headers={"authorization": f"Bearer {TOKEN}"},
            payload={"game_type": "neon_snake", "request_id": "req-gw-1"},
        )
        tok = _mobile_request_state.set(create_state)
        try:
            c_body, c_status = await self.gateway.mobile_create_game_room()
        finally:
            _mobile_request_state.reset(tok)
        await self._drain_bus()
        self.assertEqual(c_status, 200)
        self.assertEqual(c_body["data"]["room_id"], "room-snake-1")
        self.assertEqual(len(self.events), 1)
        self.assertEqual(self.events[0]["phase"], "start")
        self.assertEqual(self.events[0]["activity_label"], "光轮贪吃蛇")

        # Cross-user leave attempt must be rejected without ending owner's room
        other_state = _MobileRequestState(
            headers={"authorization": f"Bearer {OTHER_TOKEN}"},
            path_params={"room_id": "room-snake-1"},
            payload={},
        )
        tok_other = _mobile_request_state.set(other_state)
        try:
            o_body, o_status = await self.gateway.mobile_leave_game_room()
        finally:
            _mobile_request_state.reset(tok_other)
        await self._drain_bus()
        self.assertEqual(o_status, 403)
        self.assertEqual(o_body["code"], "mobile_game_not_authorized")
        self.assertEqual(len(self.events), 1)

        # Owner calls POST /game/room/{room_id}/leave -> calls mobile_close_room AND emits end(rev=1)
        leave_state = _MobileRequestState(
            headers={"authorization": f"Bearer {TOKEN}"},
            path_params={"room_id": "room-snake-1"},
            payload={"reason": "user_returned_to_lobby"},
        )
        tok_leave = _mobile_request_state.set(leave_state)
        try:
            l_body, l_status = await self.gateway.mobile_leave_game_room()
        finally:
            _mobile_request_state.reset(tok_leave)
        await self._drain_bus()
        self.assertEqual(l_status, 200)
        self.assertTrue(l_body["ok"])
        self.assertTrue(l_body["data"]["provider_notified"])
        self.assertTrue(l_body["data"]["activity_ended"])
        self.assertEqual(l_body["data"]["revision"], 1)
        self.ext_api.mobile_close_room.assert_awaited_once()
        self.assertEqual(len(self.events), 2)
        self.assertEqual(self.events[1]["phase"], "end")
        self.assertEqual(self.events[1]["revision"], 1)
        self.assertEqual(self.events[1]["result"]["reason"], "user_returned_to_lobby")

    async def test_liveness_reconciler_sweeps_dead_and_finished_rooms(self):
        self.alive_rooms.add("room-snake-1")
        self.room_statuses["room-snake-1"] = {"alive": True, "status": "active", "game_type": "neon_snake"}
        await self.api.companion_v2_mobile_game_create(
            TOKEN, "req-rec-1", "neon_snake", via_mobile_gateway=True
        )
        await self._drain_bus()
        self.assertEqual(self.bridge.reconcile_active_matches(), [])
        await self._drain_bus()
        self.assertEqual(len(self.events), 1)

        self.alive_rooms.discard("room-snake-1")
        swept = self.bridge.reconcile_active_matches()
        await self._drain_bus()
        self.assertEqual(len(swept), 1)
        self.assertTrue(swept[0]["ended"])
        self.assertEqual(len(self.events), 2)
        self.assertEqual(self.events[1]["phase"], "end")
        self.assertEqual(self.events[1]["revision"], 1)
        self.assertEqual(self.events[1]["result"]["reason"], "reconciled_gone")

    async def test_periodic_reconciler_loop_sweeps_finished_status_and_stops(self):
        self.bridge._reconcile_interval_seconds = 0.05
        self.alive_rooms.add("room-snake-1")
        self.room_statuses["room-snake-1"] = {"alive": True, "status": "active", "game_type": "neon_snake"}
        await self.api.companion_v2_mobile_game_create(
            TOKEN, "req-loop-1", "neon_snake", via_mobile_gateway=True
        )
        await self._drain_bus()
        self.assertEqual(len(self.events), 1)

        self.room_statuses["room-snake-1"] = {
            "alive": True,
            "status": "finished",
            "result": {"outcome": "draw"},
        }
        await asyncio.sleep(0.15)
        await self._drain_bus()
        self.assertEqual(len(self.events), 2)
        self.assertEqual(self.events[1]["phase"], "end")
        self.assertEqual(self.events[1]["revision"], 1)
        self.assertEqual(self.events[1]["result"]["outcome"], "draw")
        await asyncio.sleep(0.02)
        self.assertIsNone(self.bridge._reconciler_task)

    async def test_provider_unregister_and_shutdown_flush_active_matches(self):
        self.alive_rooms.add("room-snake-1")
        await self.api.companion_v2_mobile_game_create(
            TOKEN, "req-unreg-1", "neon_snake", via_mobile_gateway=True
        )
        await self._drain_bus()
        self.assertEqual(len(self.events), 1)

        # Unregister provider -> flushes tracked match with phase="end"
        self.assertTrue(self.api.unregister_mobile_game_provider(self.provider_token))
        await self._drain_bus()
        self.assertEqual(len(self.events), 2)
        self.assertEqual(self.events[1]["phase"], "end")
        self.assertEqual(self.events[1]["revision"], 1)
        self.assertEqual(self.events[1]["result"]["reason"], "provider_unregistered")

        # Re-register, create a second match, then close_extensions() (plugin shutdown)
        self.provider_token = self.api.register_mobile_game_provider(GAME_PROVIDER_ID, self.ext_api)
        self.ext_api.mobile_create_room.return_value = {
            "url": "http://127.0.0.1:6332/room/tok-snake-3?visitor_token=v-3",
            "room_id": "room-snake-3",
            "game_type": "neon_snake",
            "game_title": "光轮贪吃蛇",
            "reused_room": False,
            "switched_game": False,
        }
        self.alive_rooms.add("room-snake-3")
        await self.api.companion_v2_mobile_game_create(
            TOKEN, "req-shutdown-1", "neon_snake", via_mobile_gateway=True
        )
        await self._drain_bus()
        self.assertEqual(len(self.events), 3)

        # Plugin shutdown MUST deliver phase="end" synchronously BEFORE closing the event bus!
        self.api.close_extensions()
        self.assertEqual(len(self.events), 4)
        self.assertEqual(self.events[3]["phase"], "end")
        self.assertEqual(self.events[3]["revision"], 1)
        self.assertEqual(self.events[3]["room_id"], "room-snake-3")
        self.assertEqual(self.events[3]["result"]["reason"], "host_shutdown")

    async def test_close_room_succeeds_even_if_provider_has_no_mobile_close_room(self):
        self.ext_api.mobile_close_room = None
        self.alive_rooms.add("room-snake-1")
        await self.api.companion_v2_mobile_game_create(
            TOKEN, "req-noclose-1", "neon_snake", via_mobile_gateway=True
        )
        await self._drain_bus()
        res = await self.bridge.close_room(room_id="room-snake-1", reason="manual_close")
        await self._drain_bus()
        self.assertTrue(res["closed"])
        self.assertFalse(res["provider_notified"])
        self.assertTrue(res["activity_ended"])
        self.assertEqual(res["revision"], 1)
        self.assertEqual(len(self.events), 2)
        self.assertEqual(self.events[1]["phase"], "end")


class SplitFacadeMobileGameBridgeTests(unittest.IsolatedAsyncioTestCase):
    """Regression coverage against split-brain MobileGameBridge / MobileTogetherBridge across facades."""

    def setUp(self):
        together_support.MobileTogetherBridgeTests.setUp(self)
        self.events: list[dict] = []
        self.spatial_activity: dict | None = None
        self.alive_rooms: set[str] = set()
        self.ext_api = SimpleNamespace(
            mobile_status=lambda *, via_mobile_gateway=False: {
                "available": True,
                "enabled": True,
                "running": True,
                "ready": True,
                "blockers": [],
                "games": [
                    {"game_type": "neon_snake", "label": "光轮贪吃蛇", "title": "光轮贪吃蛇", "enabled": True},
                    {"game_type": "gomoku", "label": "五子棋", "title": "五子棋", "enabled": True},
                ],
            },
            mobile_create_room=AsyncMock(return_value={
                "url": "http://127.0.0.1:6332/room/tok-split-1?visitor_token=v-1",
                "room_id": "room-split-1",
                "game_type": "neon_snake",
                "game_title": "光轮贪吃蛇",
                "reused_room": False,
                "switched_game": False,
            }),
            mobile_close_room=AsyncMock(return_value={"ok": True, "closed": True}),
            active_mobile_room_ids=lambda: set(self.alive_rooms),
            local_base_url=lambda: "http://127.0.0.1:6332",
        )

    def tearDown(self):
        bridge = getattr(self.controller, "_shared_mobile_game_bridge", None)
        if bridge is not None:
            bridge._cancel_reconciler()
        together_support.MobileTogetherBridgeTests.tearDown(self)

    def _on_activity(self, payload: dict) -> None:
        item = dict(payload)
        self.events.append(item)
        if item.get("phase") == "end" or item.get("active") is False:
            self.spatial_activity = None
        else:
            self.spatial_activity = item

    async def _drain_bus(self) -> None:
        await asyncio.sleep(0)
        await asyncio.sleep(0)

    async def test_v2_host_api_created_before_claim_facade_shares_bridge_and_ends_match(self):
        # Instance B path: NativeService.v2_host_api() constructed BEFORE main.py claim=True
        service = NativeService()
        service.controller = self.controller
        host_api = service.v2_host_api()

        # Instance A path: public facade constructed with claim=True (main.py:418)
        public_api = UnifiedCompanionExtensionAPI(self.controller, claim=True)
        secondary_api = UnifiedCompanionExtensionAPI(self.controller, claim=False)

        self.assertIsNot(host_api, public_api)
        self.assertIs(host_api._mobile_game, public_api._mobile_game)
        self.assertIs(secondary_api._mobile_game, public_api._mobile_game)
        self.assertIs(host_api._mobile_together, public_api._mobile_together)
        self.assertIs(secondary_api._mobile_together, public_api._mobile_together)

        public_api._extension_bus.events.subscribe("activity.interaction", self._on_activity)
        provider_token = public_api.register_mobile_game_provider(GAME_PROVIDER_ID, self.ext_api)

        # 1. Create via Instance B (v2_host_api) -> notify game_switched & game_finished via Instance A
        self.alive_rooms.add("room-split-1")
        created = await host_api.companion_v2_mobile_game_create(
            TOKEN, "req-split-1", "neon_snake", via_mobile_gateway=True
        )
        await self._drain_bus()
        self.assertEqual(created["result"]["room_id"], "room-split-1")
        self.assertIsNotNone(self.spatial_activity)
        self.assertEqual(self.spatial_activity["phase"], "start")
        self.assertEqual(self.spatial_activity["activity_label"], "光轮贪吃蛇")

        switched = public_api.notify_mobile_game_event(
            "game_switched",
            {"room_id": "room-split-1", "game_type": "gomoku", "game_title": "五子棋"},
        )
        await self._drain_bus()
        self.assertTrue(switched["ok"])
        self.assertTrue(switched["updated"])
        self.assertEqual(switched["revision"], 1)
        self.assertIsNotNone(self.spatial_activity)
        self.assertEqual(self.spatial_activity["game_type"], "gomoku")
        self.assertEqual(self.spatial_activity["activity_label"], "五子棋")

        finished = public_api.notify_mobile_game_event(
            "game_finished",
            {
                "room_id": "room-split-1",
                "user_id": "mobile:12345",
                "result": {"outcome": "human_win", "moves": 19},
            },
        )
        await self._drain_bus()
        self.assertTrue(finished["ok"])
        self.assertTrue(finished["ended"])
        self.assertEqual(finished["revision"], 2)
        self.assertIsNone(self.spatial_activity)
        self.assertEqual(self.events[-1]["phase"], "end")
        self.assertEqual(self.events[-1]["revision"], 2)
        self.assertFalse(self.events[-1]["active"])
        self.assertFalse(self.events[-1]["co_present"])

        # 2. Create second match via Instance B -> notify room_destroyed via Instance A
        self.ext_api.mobile_create_room.return_value = {
            "url": "http://127.0.0.1:6332/room/tok-split-2?visitor_token=v-2",
            "room_id": "room-split-2",
            "game_type": "neon_snake",
            "game_title": "光轮贪吃蛇",
            "reused_room": False,
            "switched_game": False,
        }
        self.alive_rooms.add("room-split-2")
        await host_api.companion_v2_mobile_game_create(
            TOKEN, "req-split-2", "neon_snake", via_mobile_gateway=True
        )
        await self._drain_bus()
        self.assertIsNotNone(self.spatial_activity)

        destroyed = public_api.notify_mobile_game_event(
            "room_destroyed",
            {"room_id": "room-split-2", "reason": "direct_leave"},
        )
        await self._drain_bus()
        self.assertTrue(destroyed["ok"])
        self.assertTrue(destroyed["ended"])
        self.assertEqual(destroyed["revision"], 1)
        self.assertIsNone(self.spatial_activity)
        self.assertEqual(self.events[-1]["phase"], "end")
        self.assertEqual(self.events[-1]["result"]["reason"], "direct_leave")

        # 3. Provider unregister & close_extensions on Instance A flush matches created via Instance B
        self.ext_api.mobile_create_room.return_value = {
            "url": "http://127.0.0.1:6332/room/tok-split-3?visitor_token=v-3",
            "room_id": "room-split-3",
            "game_type": "neon_snake",
            "game_title": "光轮贪吃蛇",
            "reused_room": False,
            "switched_game": False,
        }
        await host_api.companion_v2_mobile_game_create(
            TOKEN, "req-split-3", "neon_snake", via_mobile_gateway=True
        )
        await self._drain_bus()
        self.assertIsNotNone(self.spatial_activity)

        self.assertTrue(public_api.unregister_mobile_game_provider(provider_token))
        await self._drain_bus()
        self.assertIsNone(self.spatial_activity)
        self.assertEqual(self.events[-1]["result"]["reason"], "provider_unregistered")

        provider_token = public_api.register_mobile_game_provider(GAME_PROVIDER_ID, self.ext_api)
        self.ext_api.mobile_create_room.return_value = {
            "url": "http://127.0.0.1:6332/room/tok-split-4?visitor_token=v-4",
            "room_id": "room-split-4",
            "game_type": "neon_snake",
            "game_title": "光轮贪吃蛇",
            "reused_room": False,
            "switched_game": False,
        }
        await host_api.companion_v2_mobile_game_create(
            TOKEN, "req-split-4", "neon_snake", via_mobile_gateway=True
        )
        await self._drain_bus()
        self.assertIsNotNone(self.spatial_activity)

        public_api.close_extensions()
        self.assertIsNone(self.spatial_activity)
        self.assertEqual(self.events[-1]["phase"], "end")
        self.assertEqual(self.events[-1]["room_id"], "room-split-4")
        self.assertEqual(self.events[-1]["result"]["reason"], "host_shutdown")

    async def test_production_order_v2_host_api_reuses_canonical_facade_and_bridges(self):
        # Production startup order: main.py creates claim=True first, then NativeService calls v2_host_api()
        public_api = UnifiedCompanionExtensionAPI(self.controller, claim=True)
        service = NativeService()
        service.controller = self.controller
        host_api = service.v2_host_api()
        secondary_api = UnifiedCompanionExtensionAPI(self.controller, claim=False)

        self.assertIs(host_api, public_api)
        self.assertIs(host_api._mobile_game, public_api._mobile_game)
        self.assertIs(secondary_api._mobile_game, public_api._mobile_game)
        self.assertIs(host_api._mobile_together, public_api._mobile_together)
        self.assertIs(secondary_api._mobile_together, public_api._mobile_together)

        public_api._extension_bus.events.subscribe("activity.interaction", self._on_activity)
        public_api.register_mobile_game_provider(GAME_PROVIDER_ID, self.ext_api)

        self.alive_rooms.add("room-split-1")
        await host_api.companion_v2_mobile_game_create(
            TOKEN, "req-prod-1", "neon_snake", via_mobile_gateway=True
        )
        await self._drain_bus()
        self.assertIsNotNone(self.spatial_activity)

        ended = public_api.notify_mobile_game_event("room_destroyed", {"room_id": "room-split-1"})
        await self._drain_bus()
        self.assertTrue(ended["ok"])
        self.assertTrue(ended["ended"])
        self.assertEqual(ended["revision"], 1)
        self.assertIsNone(self.spatial_activity)

    def test_shared_bridges_isolate_distinct_controllers_and_support_slotted_controllers(self):
        other_controller = SimpleNamespace(context=self.controller.context, _terminated=False)
        api_a = UnifiedCompanionExtensionAPI(self.controller, claim=True)
        api_b = UnifiedCompanionExtensionAPI(other_controller, claim=False)
        self.assertIsNot(api_a._mobile_game, api_b._mobile_game)
        self.assertIsNot(api_a._mobile_together, api_b._mobile_together)

        class _SlottedController:
            __slots__ = ("context", "__weakref__")

            def __init__(self, ctx):
                self.context = ctx

        slotted = _SlottedController(self.controller.context)
        g1 = shared_mobile_game_bridge(slotted)
        g2 = shared_mobile_game_bridge(slotted)
        t1 = shared_mobile_together_bridge(slotted)
        t2 = shared_mobile_together_bridge(slotted)
        self.assertIsInstance(g1, MobileGameBridge)
        self.assertIs(g1, g2)
        self.assertIsInstance(t1, MobileTogetherBridge)
        self.assertIs(t1, t2)


if __name__ == "__main__":
    unittest.main()
