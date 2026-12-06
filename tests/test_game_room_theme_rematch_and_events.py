"""Backend tests for game room rematch across all games, structured results, partner metadata, and fast startup."""

from __future__ import annotations

import ast
import asyncio
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import time
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, Mock, patch

from aiohttp.test_utils import AioHTTPTestCase

from tests import test_mobile_together as together_support
from tests import test_astrbot_staging_host as _host_support  # noqa: F401
from astrbot_host.mobile_game import GAME_KINDS, MobileGameBridge
from astrbot_host.native_extensions.game.activity_methods import GameActivityMethods
from astrbot_host.native_extensions.game.rooms_methods import GameRoomsMethods
from astrbot_host.native_extensions.game.server import GameRoomServer
from astrbot_host.native_extensions.reality import mobile_gateway
from astrbot_host.native_extensions.reality.mobile_gateway import MobileGatewayMixin
from companion_v2.games.models import GameRoom
from companion_v2.games.native import provider as game_provider
from companion_v2.games.room_manager import RoomManager
from companion_v2.games.tictactoe import TicTacToeGame
from companion_v2.product import PRODUCT_VERSION
from tests.test_game_native_web import request as game_request
from tests.test_game_native_xiangqi import FakeEngine


def _all_enabled_plugin(**overrides):
    defaults = {
        "native_v2_tictactoe_enabled": True,
        "native_v2_gomoku_enabled": True,
        "native_v2_pig_dice_enabled": True,
        "native_v2_blackjack_enabled": True,
        "native_v2_xiangqi_enabled": True,
        "native_v2_turtle_soup_enabled": True,
        "native_v2_turtle_soup_content_level": "all_ages",
        "native_v2_turtle_soup_max_hints": 3,
        "native_v2_draw_guess_enabled": True,
        "native_v2_draw_guess_max_guesses": 5,
        "native_v2_draw_guess_duration_seconds": 120,
        "xiangqi_engine": FakeEngine(),
    }
    defaults.update(overrides)
    return NS(**defaults)


class CompanionV2GamesAstBoundaryTests(unittest.TestCase):
    def test_companion_v2_games_has_zero_astrbot_imports(self):
        root = Path(__file__).resolve().parents[1] / "companion_v2" / "games"
        forbidden = {"astrbot", "astrbot_host"}
        for path in sorted(root.rglob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        top = alias.name.split(".", 1)[0]
                        self.assertNotIn(top, forbidden, f"{path} imports {alias.name}")
                elif isinstance(node, ast.ImportFrom) and node.module:
                    top = node.module.split(".", 1)[0]
                    self.assertNotIn(top, forbidden, f"{path} imports from {node.module}")


class NativeRematchAndStructuredResultTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.plugin = _all_enabled_plugin(
            native_partner_metadata=lambda _ctx, ticket="": {
                "name": "青禾",
                "avatar_url": f"/api/native/{ticket}/avatar" if ticket else "",
            },
        )
        self.provider = game_provider.NativeGameProvider(self.plugin, self.root, version=PRODUCT_VERSION)

    async def test_structured_result_payload_for_win_loss_draw_and_active_none(self):
        created = await self.provider.execute(
            game_request(self.provider, game_provider.GOMOKU_CREATE, {"difficulty": "normal"}, "res-gomoku"),
            before_dispatch=lambda: True,
        )
        game_id = created["result"]["game"]["game_id"]
        ticket = self.provider.issue_web_ticket(game_id)

        active_state = await self.provider.web_state(ticket)
        self.assertIsNone(active_state["result"])
        self.assertIsNone(active_state["game"]["result"])
        self.assertEqual(active_state["partner"]["name"], "青禾")
        self.assertEqual(active_state["partner"]["avatar_url"], f"/api/native/{ticket}/avatar")

        # Complete five-in-a-row for user via free placement -> structured winner="user"
        for col in range(5):
            finished = await self.provider.web_action(ticket, {
                "action": "interact",
                "source": {"kind": "tray", "color": 1},
                "target": {"row": 5, "column": col, "x": 0.5, "y": 0.5},
                "interaction": "click",
            })
        res = finished["result"]
        self.assertIsNotNone(res)
        self.assertEqual(res["type"], "companion_game_finished")
        self.assertEqual(res["game_id"], game_id)
        self.assertEqual(res["room_id"], game_id)
        self.assertEqual(res["game_type"], "gomoku")
        self.assertEqual(res["winner"], "user")
        self.assertIn("五子棋", res["summary"])
        self.assertIsInstance(res["finished_at"], float)

        # Reloading from disk preserves deterministic finished_at
        reloaded = game_provider.NativeGameProvider(self.plugin, self.root, version=PRODUCT_VERSION)
        again_ticket = reloaded._issue_web_ticket(next(iter(reloaded.store.data["scopes"])), game_id)
        reloaded_state = await reloaded.web_state(again_ticket)
        self.assertEqual(reloaded_state["result"]["finished_at"], res["finished_at"])

        # Loss (bot wins) in turtle_soup via give_up -> winner="companion"
        soup = await self.provider.create_mobile_game("owner-loss", "turtle_soup")
        soup_end = await self.provider.web_action(soup["ticket"], {"action": "give_up"})
        self.assertEqual(soup_end["result"]["winner"], "companion")
        self.assertEqual(soup_end["result"]["type"], "companion_game_finished")

        # Draw in tictactoe -> winner="draw"
        ttt = await self.provider.create_mobile_game("owner-draw", "tictactoe")
        draw_moves = [
            (0, 0, 1), (0, 1, 2), (0, 2, 1),
            (1, 1, 2), (1, 0, 1), (1, 2, 2),
            (2, 1, 1), (2, 0, 2), (2, 2, 1),
        ]
        last = None
        for r, c, color in draw_moves:
            last = await self.provider.web_action(ttt["ticket"], {
                "action": "interact",
                "source": {"kind": "tray", "color": color},
                "target": {"row": r, "column": c, "x": 0.5, "y": 0.5},
                "interaction": "click",
            })
        self.assertEqual(last["game"]["status"], "finished")
        self.assertEqual(last["result"]["winner"], "draw")
        self.assertEqual(last["result"]["type"], "companion_game_finished")

    async def test_rematch_resets_state_cleanly_across_all_seven_games_and_notifies_callback(self):
        rematch_notifications = []
        self.provider.attach_web_rematch_callback(
            lambda ctx, old_id, new_view: rematch_notifications.append((ctx, old_id, new_view["game_id"], new_view["game_type"]))
        )
        fake_ctx = NS(scope=NS(session_id="sess-rematch"))

        for kind in ("gomoku", "xiangqi", "tictactoe", "pig_dice", "blackjack", "turtle_soup", "draw_guess"):
            with self.subTest(game_type=kind):
                created = await self.provider.create_mobile_game(f"rematch-{kind}", kind)
                old_id = created["game"]["game_id"]
                ticket = created["ticket"]
                scope = self.provider._web_session(ticket)["scope"]
                self.provider.bind_game_context(old_id, fake_ctx, scope=scope)

                # Active room rejects rematch without force
                if created["game"]["status"] == "active":
                    with self.assertRaisesRegex(game_provider.NativeGameError, "game_still_active"):
                        await self.provider.web_rematch(ticket)
                    await self.provider.web_action(ticket, {"action": "close"})

                rematched = await self.provider.web_rematch(ticket)
                self.assertTrue(rematched["rematched"])
                self.assertEqual(rematched["previous_game_id"], old_id)
                self.assertNotEqual(rematched["game"]["game_id"], old_id)
                self.assertEqual(rematched["game"]["game_type"], kind)
                self.assertTrue(rematched["room_url"].startswith("/native/"))
                if kind != "blackjack":
                    self.assertEqual(rematched["game"]["status"], "active")
                    self.assertIsNone(rematched["result"])

                # Both new ticket AND existing ticket point cleanly to the rematched game
                new_state = await self.provider.web_state(rematched["ticket"])
                old_ticket_state = await self.provider.web_state(ticket)
                self.assertEqual(new_state["game"]["game_id"], rematched["game"]["game_id"])
                self.assertEqual(old_ticket_state["game"]["game_id"], rematched["game"]["game_id"])
                # Bound context carries over to the new game_id
                self.assertIs(self.provider._game_contexts.get(rematched["game"]["game_id"]), fake_ctx)

        self.assertEqual(len(rematch_notifications), 7)

    async def test_gomoku_white_rematch_preserves_side_and_bot_opening_move(self):
        created = await self.provider.execute(
            game_request(self.provider, game_provider.GOMOKU_CREATE, {"difficulty": "normal", "human_side": "white"}, "white-1"),
            before_dispatch=lambda: True,
        )
        old_id = created["result"]["game"]["game_id"]
        ticket = self.provider.issue_web_ticket(old_id)
        await self.provider.web_action(ticket, {"action": "close"})
        rematched = await self.provider.web_action(ticket, {"action": "rematch"})
        self.assertEqual(rematched["game"]["state"]["human_color"], 2)
        self.assertEqual(len(rematched["game"]["moves"]), 1)
        self.assertEqual(rematched["game"]["moves"][0][2], 1)

    async def test_turtle_soup_slow_llm_falls_back_fast_without_hanging(self):
        async def hanging_generator(**_kwargs):
            await asyncio.sleep(30)
            return None

        plugin = _all_enabled_plugin(
            generate_native_turtle_soup_puzzle=hanging_generator,
            native_v2_turtle_soup_generate_timeout=0.05,
        )
        provider = game_provider.NativeGameProvider(plugin, self.root / "fast-soup", version=PRODUCT_VERSION)
        started = time.monotonic()
        created = await provider.create_mobile_game("fast-owner", "turtle_soup")
        elapsed = time.monotonic() - started
        self.assertLess(elapsed, 1.0)
        self.assertEqual(created["game"]["status"], "active")
        self.assertTrue(created["game"]["state"]["puzzle"]["surface"])

    async def test_activity_turtle_soup_generator_respects_tight_budget(self):
        class SlowHarness(GameActivityMethods):
            def __init__(self):
                self.context = NS(get_using_provider=lambda *_a: NS(text_chat=self._slow_chat))

            async def _slow_chat(self, **_kwargs):
                await asyncio.sleep(5)
                return NS(completion_text="{}")

        harness = SlowHarness()
        started = time.monotonic()
        puzzle = await harness.generate_native_turtle_soup_puzzle(timeout_seconds=1.0)
        elapsed = time.monotonic() - started
        self.assertIsNone(puzzle)
        self.assertLess(elapsed, 2.2)

    async def test_partner_metadata_sanitization_and_rejection_of_generic_label(self):
        runtime = GameRoomsMethods()
        runtime.controller = NS(
            now=lambda: None,
            session=NS(
                application=NS(runtime=None),
                bridge=NS(personas=[NS(role="role-1", persona_id="云溪（这是一段超过二十四个字符上限用于验证自动截断的补充备注）\r\n")]),
            ),
            native_extensions=NS(
                active_service=lambda name: NS(resolve_avatar_path=AsyncMock()) if name == "together" else None
            ),
        )
        ctx = NS(
            actor=NS(principal=NS(native_account_id="u-1")),
            role_binding=NS(role="role-1"),
            scope=NS(account_id="123456"),
        )
        meta = runtime.native_partner_metadata(ctx, ticket="ticket-abc")
        self.assertEqual(meta["name"], "云溪")
        self.assertEqual(meta["avatar_url"], "/api/native/ticket-abc/avatar")
        self.assertEqual(runtime._clean_partner_label("云溪\r\n  测试"), "云溪 测试")
        self.assertEqual(runtime._clean_partner_label("陪伴者"), "")

    async def test_legacy_game_room_public_snapshot_exposes_structured_result(self):
        room = GameRoom(
            room_id="room-legacy-1",
            access_token="tok-legacy-1234567890123456789012",
            source="private",
            session_id="s-1",
            platform="onebot",
            group_id="",
            creator_qq="10001",
            creator_name="Player",
            admin_room=False,
            game_type="tictactoe",
            difficulty="normal",
        )
        room.game = TicTacToeGame()
        self.assertIsNone(room.public_snapshot()["result"])
        room.status = "finished"
        room.last_result = "human_win"
        room.last_finished_at = 1733100123.0
        result = room.public_snapshot()["result"]
        self.assertEqual(result["type"], "companion_game_finished")
        self.assertEqual(result["winner"], "user")
        self.assertEqual(result["room_id"], "room-legacy-1")
        self.assertEqual(result["finished_at"], 1733100123.0)


class GameRoomServerRematchAndEmbedHttpTests(AioHTTPTestCase):
    async def get_application(self):
        self._temp = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp.cleanup)
        self.plugin = _all_enabled_plugin(
            native_partner_metadata=lambda _ctx, ticket="": {"name": "青禾", "avatar_url": ""},
            resolve_native_avatar_path=AsyncMock(return_value=None),
        )
        self.provider = game_provider.NativeGameProvider(self.plugin, Path(self._temp.name), version=PRODUCT_VERSION)
        self.plugin._native_provider = self.provider
        self.manager = RoomManager()
        web_root = Path(__file__).resolve().parents[1] / "astrbot_host" / "native_extensions" / "game" / "web"
        self.server_obj = GameRoomServer(self.plugin, self.manager, host="127.0.0.1", port=6331, web_root=web_root)
        return self.server_obj._build_app()

    async def test_http_embed_frame_headers_and_native_rematch_route(self):
        created = await self.provider.create_mobile_game("http-user", "tictactoe")
        ticket = created["ticket"]

        normal = await self.client.request("GET", f"/native/{ticket}")
        self.assertEqual(normal.status, 200)
        self.assertEqual(normal.headers.get("X-Frame-Options"), "DENY")
        self.assertIn("frame-ancestors 'none'", normal.headers.get("Content-Security-Policy", ""))

        embedded = await self.client.request("GET", f"/native/{ticket}?theme=light&embed=1&partner=Test")
        self.assertEqual(embedded.status, 200)
        self.assertEqual(embedded.headers.get("X-Frame-Options"), "SAMEORIGIN")
        self.assertIn("frame-ancestors 'self'", embedded.headers.get("Content-Security-Policy", ""))

        origin = f"http://{self.server.host}:{self.server.port}"
        close_resp = await self.client.request(
            "POST",
            f"/api/native/{ticket}/action",
            headers={"Origin": origin},
            json={"action": "close"},
        )
        self.assertEqual(close_resp.status, 200)

        rematch_resp = await self.client.request(
            "POST",
            f"/api/native/{ticket}/rematch",
            headers={"Origin": origin},
        )
        self.assertEqual(rematch_resp.status, 200)
        body = await rematch_resp.json()
        self.assertEqual(body["status"], "ok")
        self.assertTrue(body["data"]["rematched"])
        self.assertEqual(body["data"]["partner"]["name"], "青禾")
        self.assertNotEqual(body["data"]["game"]["game_id"], created["game"]["game_id"])

    async def test_http_native_avatar_rejects_invalid_and_expired_tickets_and_serves_valid_ticket(self):
        avatar_file = Path(self._temp.name) / "companion.png"
        avatar_bytes = b"\x89PNG\r\n\x1a\nfake-avatar-bytes"
        avatar_file.write_bytes(avatar_bytes)
        self.plugin.resolve_native_avatar_path = AsyncMock(return_value=avatar_file)

        # 1. Malformed token -> 404, never invokes avatar resolver
        bad_format = await self.client.request("GET", "/api/native/too-short/avatar")
        self.assertEqual(bad_format.status, 404)
        self.plugin.resolve_native_avatar_path.assert_not_awaited()

        # 2. Well-formed nonexistent fake ticket -> 410 (never 200), never invokes resolver
        fake_ticket = "FakeUnauthenticatedTicket1234567890"
        fake_resp = await self.client.request("GET", f"/api/native/{fake_ticket}/avatar")
        self.assertIn(fake_resp.status, (404, 410))
        self.assertNotEqual(fake_resp.status, 200)
        self.plugin.resolve_native_avatar_path.assert_not_awaited()

        # 3. Valid live ticket -> 200 with avatar bytes
        created = await self.provider.create_mobile_game("avatar-user", "tictactoe")
        ticket = created["ticket"]
        ok_resp = await self.client.request("GET", f"/api/native/{ticket}/avatar")
        self.assertEqual(ok_resp.status, 200)
        self.assertEqual(await ok_resp.read(), avatar_bytes)
        self.plugin.resolve_native_avatar_path.assert_awaited_once()

        # 4. Expired ticket -> 410 (never 200), never invokes resolver again
        self.plugin.resolve_native_avatar_path.reset_mock()
        with self.provider.store.lock:
            key = self.provider._web_ticket_key(ticket)
            self.provider._web_sessions[key]["expires_at"] = time.time() - 5.0
        expired_resp = await self.client.request("GET", f"/api/native/{ticket}/avatar")
        self.assertEqual(expired_resp.status, 410)
        self.plugin.resolve_native_avatar_path.assert_not_awaited()

        # 5. Cross-context isolation & SVG sandbox CSP: query params cannot pivot to another user's context
        svg_a = Path(self._temp.name) / "avatar-a.svg"
        svg_a.write_text("<svg xmlns='http://www.w3.org/2000/svg'/>", encoding="utf-8")
        png_b = Path(self._temp.name) / "avatar-b.png"
        png_b.write_bytes(b"\x89PNG\r\n\x1a\navatar-b")
        game_a = await self.provider.create_mobile_game("user-a", "tictactoe")
        game_b = await self.provider.create_mobile_game("user-b", "tictactoe")
        ctx_a = NS(scope=NS(account_id="bot-a"))
        ctx_b = NS(scope=NS(account_id="bot-b"))
        self.provider.bind_game_context(game_a["game"]["game_id"], ctx_a)
        self.provider.bind_game_context(game_b["game"]["game_id"], ctx_b)

        async def scoped_avatar(ctx):
            aid = getattr(getattr(ctx, "scope", None), "account_id", "")
            return svg_a if aid == "bot-a" else (png_b if aid == "bot-b" else None)

        self.plugin.resolve_native_avatar_path = AsyncMock(side_effect=scoped_avatar)
        resp_a = await self.client.request(
            "GET", f"/api/native/{game_a['ticket']}/avatar?account_id=bot-b&bot_id=bot-b"
        )
        self.assertEqual(resp_a.status, 200)
        self.assertIn(b"<svg", await resp_a.read())
        self.assertIn("sandbox", resp_a.headers.get("Content-Security-Policy", ""))
        self.assertIn("default-src 'none'", resp_a.headers.get("Content-Security-Policy", ""))
        self.plugin.resolve_native_avatar_path.assert_awaited_once_with(ctx_a)

        resp_b = await self.client.request("GET", f"/api/native/{game_b['ticket']}/avatar")
        self.assertEqual(resp_b.status, 200)
        self.assertEqual(await resp_b.read(), b"\x89PNG\r\n\x1a\navatar-b")


class MobileGatewayRematchAndTimeoutTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        together_support.MobileTogetherBridgeTests.setUp(self)
        from companion_v2.execution.models import TaskContext
        from companion_v2.foundation.refs import AudienceRef, ScopeKind, ScopeRef, SubjectKind, SubjectRef
        from companion_v2.identity_policy.models import AuthenticatedHostPrincipal, ResolvedIdentity, RoleBinding
        scope = ScopeRef("mobile-test", "onebot", ScopeKind.PRIVATE, "12345", "bot-a", "account-a", "conv-a", "12345")
        actor = ResolvedIdentity(
            AuthenticatedHostPrincipal("mobile-test", "astrbot", "onebot", "12345", "bot-a", "account-a"),
            SubjectRef("mobile-test", SubjectKind.HUMAN, "12345"),
            "binding-12345",
            1,
            1,
        )
        self.context = TaskContext(
            actor,
            RoleBinding(scope, SubjectRef("mobile-test", SubjectKind.BOT, "role-a"), 1),
            AudienceRef(scope, (actor.subject,)),
        )
        self.session.profile.target = self.context
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.allowed = {f"game.{kind}.create" for kind in GAME_KINDS}
        self.declarations = []
        for kind in GAME_KINDS:
            action = "game." + kind + ".create"
            descriptor = NS(
                tool=NS(action=action, parameters_json=json.dumps({"type": "object", "properties": {}})),
                timeout_seconds=5,
            )
            self.declarations.append(NS(host_tool_id="native:" + action, descriptor=descriptor))
        self.provider = game_provider.NativeGameProvider(
            _all_enabled_plugin(), Path(self.temp.name), version=PRODUCT_VERSION
        )
        self.service = NS(
            server_enabled=True,
            room_server=NS(running=True, local_base_url="http://127.0.0.1:6331", start=AsyncMock()),
            _native_provider=self.provider,
            _ensure_mobile_room_access=AsyncMock(return_value="http://127.0.0.1:6331"),
            **{f"native_v2_{kind}_enabled": True for kind in GAME_KINDS},
        )

        outer = self

        class Registry(type(self.registry)):
            def active_service(inner, extension_id):
                return outer.service if extension_id == "game" else None

        self.registry = Registry()
        self.controller.native_extensions = self.registry
        self.bridge = MobileGameBridge(self.controller)

    async def test_mobile_game_bridge_rematch_enforces_scope_and_returns_new_room(self):
        token = "valid-session-token-123456"
        from companion_v2.execution.models import encode
        req = game_request(self.provider, game_provider.CREATE, {"difficulty": "normal"}, "mobile-rematch-1")
        req["context"] = json.loads(encode(self.context))
        created = await self.provider.execute(req, before_dispatch=lambda: True)
        old_id = created["result"]["game"]["game_id"]
        ticket = self.provider.issue_web_ticket(old_id)
        await self.provider.web_action(ticket, {"action": "close"})

        rematched = await self.bridge.rematch(token, old_id, via_mobile_gateway=True)
        self.assertEqual(rematched["state"], "succeeded")
        self.assertTrue(rematched["result"]["rematched"])
        self.assertEqual(rematched["result"]["previous_room_id"], old_id)
        self.assertNotEqual(rematched["result"]["room_id"], old_id)
        self.assertIn("/native/", rematched["result"]["url"])

        from companion_v2.execution.models import TaskError
        active_id = rematched["result"]["room_id"]
        self.bridge._recheck = Mock(side_effect=[None, TaskError("authorization_revoked", "withdrawn")])
        with self.assertRaises(TaskError) as denied:
            await self.bridge.rematch(token, active_id, force=True, via_mobile_gateway=True)
        self.assertEqual(denied.exception.code, "authorization_revoked")
        with self.provider.store.lock:
            saved_rooms = next(rooms for rooms in self.provider.store.data["scopes"].values() if active_id in rooms)
            self.assertEqual(saved_rooms[active_id]["status"], "active")
            self.assertEqual(set(saved_rooms), {old_id, active_id})

        # Another scope's room cannot be rematched by this user
        other = await self.provider.create_mobile_game("other-user", "tictactoe")
        with self.assertRaises(Exception) as raised:
            await self.bridge.rematch(token, other["game"]["game_id"], force=True, via_mobile_gateway=True)
        self.assertEqual(getattr(raised.exception, "code", ""), "game_not_found_in_scope")

    async def test_mobile_gateway_create_timeout_and_rematch_route_error_clarity(self):
        class MiniGateway(MobileGatewayMixin):
            def __init__(self, api):
                self._api = api
                self._mobile_gateway_init()

            def _mobile_authorize(self, **_kwargs):
                return {"user_id": "u-1"}

            def _mobile_token_from_request(self):
                return "valid-session-token-123456"

            async def _mobile_request_payload(self):
                return {"game_type": "turtle_soup", "request_id": "req-1"}

            def native_extension(self, name):
                return NS() if name == "game" else None

            def v2_host_api(self):
                return self._api

            def _mobile_room_url_via_gateway(self, url):
                return url

        async def slow_create(*_a, **_kw):
            await asyncio.sleep(5)
            return {"state": "succeeded", "result": {"url": "http://127.0.0.1:6331/native/x"}}

        gw = MiniGateway(NS(
            companion_v2_mobile_game_create=slow_create,
            companion_v2_mobile_game_rematch=AsyncMock(return_value={
                "state": "succeeded",
                "result": {"rematched": True, "room_id": "game-new", "url": "http://127.0.0.1:6331/native/newtok"},
            }),
        ))
        with patch.object(mobile_gateway, "MOBILE_GAME_CREATE_TIMEOUT_SECONDS", 0.05):
            body, status = await gw.mobile_create_game_room()
        self.assertEqual(status, 504)
        self.assertEqual(body["code"], "mobile_game_timeout")
        self.assertIn("超时", body["message"])

        rematch_body, rematch_status = await gw.mobile_rematch_game_room("game-old")
        self.assertEqual(rematch_status, 200)
        self.assertTrue(rematch_body["ok"])
        self.assertEqual(rematch_body["data"]["room_id"], "game-new")

        # Failed xiangqi creation (missing Pikafish) returns crisp actionable error, never uncertain/request_id jargon
        failed_gw = MiniGateway(NS(
            companion_v2_mobile_game_create=AsyncMock(return_value={
                "matched": True,
                "state": "failed",
                "effect": "not_committed",
                "code": "game_xiangqi_engine_unavailable",
            }),
        ))
        fail_body, fail_status = await failed_gw.mobile_create_game_room()
        self.assertEqual(fail_status, 409)
        self.assertFalse(fail_body["uncertain"])
        self.assertEqual(fail_body["code"], "game_xiangqi_engine_unavailable")
        self.assertIn("Pikafish", fail_body["message"])
        self.assertNotIn("request_id", fail_body["message"])

        # Unknown state also avoids raw request_id jargon while marking uncertain=True
        unknown_gw = MiniGateway(NS(
            companion_v2_mobile_game_create=AsyncMock(return_value={
                "matched": True,
                "state": "unknown",
                "effect": "unknown",
                "code": "",
            }),
        ))
        unk_body, unk_status = await unknown_gw.mobile_create_game_room()
        self.assertEqual(unk_status, 409)
        self.assertTrue(unk_body["uncertain"])
        self.assertNotIn("request_id", unk_body["message"])

    async def test_sequential_gomoku_then_xiangqi_create_and_operation_error_code(self):
        from companion_v2.execution.models import encode
        # 1. Finish a gomoku round
        g_req = game_request(self.provider, game_provider.GOMOKU_CREATE, {"difficulty": "normal"}, "seq-gomoku-1")
        g_req["context"] = json.loads(encode(self.context))
        g_created = await self.provider.execute(g_req, before_dispatch=lambda: True)
        self.assertEqual(g_created["state"], "succeeded")
        g_ticket = self.provider.issue_web_ticket(g_created["result"]["game"]["game_id"])
        await self.provider.web_action(g_ticket, {"action": "close"})

        # 2. Immediately create xiangqi cleanly with FakeEngine -> succeeds with zero uncertain state
        x_req = game_request(
            self.provider,
            game_provider.XIANGQI_CREATE,
            {"difficulty": "normal", "human_side": "red"},
            "seq-xiangqi-1",
        )
        x_req["context"] = json.loads(encode(self.context))
        x_created = await self.provider.execute(x_req, before_dispatch=lambda: True)
        self.assertEqual(x_created["state"], "succeeded")
        self.assertEqual(x_created["result"]["game"]["game_type"], "xiangqi")

        # 3. Missing Pikafish records exact failure code readable via operation_error_code()
        no_engine_provider = game_provider.NativeGameProvider(
            _all_enabled_plugin(xiangqi_engine=None), Path(self.temp.name) / "no_engine", version=PRODUCT_VERSION
        )
        fail_req = game_request(
            no_engine_provider,
            game_provider.XIANGQI_CREATE,
            {"difficulty": "normal", "human_side": "red"},
            "seq-xiangqi-fail",
        )
        fail_req["context"] = json.loads(encode(self.context))
        failed = await no_engine_provider.execute(fail_req, before_dispatch=lambda: True)
        self.assertEqual(failed["state"], "failed")
        self.assertEqual(failed["effect"], "not_committed")
        self.assertEqual(
            no_engine_provider.operation_error_code(fail_req, failed["operation_id"]),
            "game_xiangqi_engine_unavailable",
        )

    async def test_bundled_game_upgrades_cleanly_over_base_version_descriptor(self):
        from dataclasses import replace
        from datetime import datetime, timezone
        from tempfile import TemporaryDirectory
        from astrbot_host.native_extensions import NativeExtensionRegistry
        from astrbot_host.native_extensions.builtins import create_bundled_extensions, MANAGED_EXTENSIONS
        from companion_v2.capabilities import CapabilityRepository
        from companion_v2.storage.runtime import StorageRuntime

        now = datetime(2026, 12, 2, 4, 0, tzinfo=timezone.utc)
        with TemporaryDirectory(prefix="game-upgrade-descriptor-") as tmp_dir:
            root = Path(tmp_dir)
            rt = StorageRuntime.open(data_root=root / "v2", installation_id="game-upgrade")
            try:
                ctx = NS(get_all_stars=lambda: ())
                ctrl = NS(context=ctx, native_extensions=None, session=None, now=lambda: now)
                leases, issues = create_bundled_extensions(root / "v2", context=ctx, controller=ctrl)
                self.assertEqual(issues, ())
                registry = NativeExtensionRegistry(ctx, bundled_extensions=leases, managed_extensions=MANAGED_EXTENSIONS)
                try:
                    # Verify every non-image bundled module embeds its exact artifact_hash prefix
                    for lease in leases:
                        pkg = lease.manifest.package
                        self.assertTrue(pkg.package_version.startswith(PRODUCT_VERSION + "+"), pkg.package_version)
                        if pkg.extension_id != "image":
                            self.assertTrue(pkg.package_version.endswith("." + pkg.artifact_hash[:12]), pkg.package_version)

                    game_pkg = registry._lease("game").manifest.package
                    repo = CapabilityRepository(rt)
                    legacy_same_release = replace(
                        game_pkg,
                        package_version=PRODUCT_VERSION,
                        artifact_hash="8ce33b6f1132ba607cadc08c1468c0ecef3c369771e04fca4022466aa6a7bbe1",
                    )
                    repo.register_descriptor(legacy_same_release, registered_at=now).unwrap()
                    repo.acquire(
                        extension_id="game",
                        package_id=legacy_same_release.package_id,
                        package_version=legacy_same_release.package_version,
                        expected_revision=0,
                        observed_at=now,
                    ).unwrap()

                    app = NS(runtime=rt, state="running", external=None)
                    registry.attach(app)
                    registry.register_catalog(observed_at=now).unwrap()
                    self.assertEqual(registry.issues, ())
                    self.assertNotIn("game", registry._blocked_extension_ids)

                    installed = repo.installation(extension_id="game").unwrap()
                    self.assertEqual(installed.package_version, game_pkg.package_version)
                    self.assertEqual(installed.artifact_hash, game_pkg.artifact_hash)
                finally:
                    await registry.aclose()
            finally:
                rt.close()

    async def test_mobile_create_game_room_reports_blocked_and_starting_diagnostics(self):
        class UnavailableGateway(MobileGatewayMixin):
            def __init__(self, registry):
                self.controller = NS(native_extensions=registry)

            def _mobile_authorize(self):
                return {"user_id": "u-1"}

            def native_extension(self, name):
                return None

            @staticmethod
            def _mobile_json_error(message, status_code):
                return ({"ok": False, "error": message, "message": message}, status_code)

        blocked_reg = NS(
            issues=(("astrbot_plugin_private_companion.game", "capability_descriptor_conflict"),),
            _blocked_extension_ids=frozenset({"game"}),
            status=lambda _ext: {"state": "inactive"},
        )
        body, status = await UnavailableGateway(blocked_reg).mobile_create_game_room()
        self.assertEqual(status, 503)
        self.assertEqual(body["code"], "capability_descriptor_conflict")
        self.assertIn("版本校验冲突", body["message"])

        starting_reg = NS(
            issues=(),
            _blocked_extension_ids=frozenset(),
            status=lambda _ext: {"state": "starting"},
        )
        body2, status2 = await UnavailableGateway(starting_reg).mobile_rematch_game_room("room-1")
        self.assertEqual(status2, 503)
        self.assertEqual(body2["code"], "game_starting")
        self.assertIn("正在启动", body2["message"])

    def test_pikafish_archive_binary_member_supports_2026_root_and_legacy_paths(self):
        from companion_v2.games.pikafish import PikafishService

        with tempfile.TemporaryDirectory() as tmp:
            svc = PikafishService(data_dir=Path(tmp))
            with patch("companion_v2.games.pikafish.platform.system", return_value="Windows"), \
                 patch("companion_v2.games.pikafish.platform.machine", return_value="AMD64"):
                # 2026-09-06 archive layout at archive root
                picked_new = svc._archive_binary_member([
                    "Pikafish-Windows-x86-64-universal.exe",
                    "pikafish.nnue",
                    "Copying.txt",
                ])
                self.assertEqual(picked_new, "Pikafish-Windows-x86-64-universal.exe")
                # Legacy Windows/ subdirectory layout remains backward-compatible
                picked_legacy = svc._archive_binary_member([
                    "Windows/pikafish-avx2.exe",
                    "Windows/pikafish-sse41-popcnt.exe",
                    "pikafish.nnue",
                ])
                self.assertEqual(picked_legacy, "Windows/pikafish-avx2.exe")
                # Universal preferred over avx2 when both exist
                picked_both = svc._archive_binary_member([
                    "Windows/pikafish-avx2.exe",
                    "Pikafish-Windows-x86-64-universal.exe",
                    "pikafish.nnue",
                ])
                self.assertEqual(picked_both, "Pikafish-Windows-x86-64-universal.exe")


if __name__ == "__main__":
    unittest.main()
