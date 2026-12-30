"""Focused tests for :6322 mobile gateway security, proxy header stripping, WS routes, options sanitization & push_event."""

from __future__ import annotations

from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

from aiohttp import web

from astrbot_host.extension_bus import CompanionExtensionBus
from astrbot_host.integration_registry import UnifiedCompanionExtensionAPI
from astrbot_host.native_extensions.reality import mobile_gateway
from astrbot_host.native_extensions.reality.mobile_gateway import MobileGatewayMixin
from tests.test_mobile_gateway_ttl_and_contracts import _MobileV2Harness


class _FakeReq:
    def __init__(self, method: str, raw_path: str, *, headers=None, body: bytes = b""):
        self.method = method
        self.raw_path = raw_path
        self.path = raw_path.partition("?")[0]
        self.headers = dict(headers or {})
        self._body = body
        self.can_read_body = bool(body)
        self.transport = None
        self.query_string = raw_path.partition("?")[2]

    async def read(self) -> bytes:
        return self._body


class _MinimalProxyGateway(MobileGatewayMixin):
    def __init__(self, data_dir: Path):
        self.data_dir = data_dir
        self._upstreams = {
            "together": "http://127.0.0.1:6321",
            "game": "http://127.0.0.1:6332",
            "ext_game": "http://127.0.0.1:6332",
        }
        self._mobile_gateway_init()

    def _cfg_str(self, _key: str, default: str = "") -> str:
        return default

    def _cfg_bool(self, _key: str, default: bool = False) -> bool:
        return True if _key == "mobile.proxy_rooms" else default

    def _mobile_pairing_token(self) -> str:
        return "pair-token-abcdefghijklmnopqrstuvwxyz"

    def _mobile_external_origin(self) -> str:
        return "https://companion.example.test:6322"

    def _mobile_room_upstream(self, service: str) -> str:
        return self._upstreams.get(service, "")


class MobileGatewaySecurityAndAsyncTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.data_dir = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    async def test_proxy_strips_bearer_and_mobile_token_for_all_services(self) -> None:
        gw = _MinimalProxyGateway(self.data_dir)
        captured: list[tuple[str, dict[str, str]]] = []

        class _FakeResp:
            status = 200
            reason = "OK"
            headers = {"Content-Type": "application/javascript"}

            class _Content:
                async def iter_chunked(self, _n):
                    yield b"console.log('ok');"

            content = _Content()

            async def __aenter__(self):
                return self

            async def __aexit__(self, *_args):
                return False

        class _FakeSession:
            closed = False

            def request(self, method, target, *, headers=None, **_kwargs):
                captured.append((target, dict(headers or {})))
                return _FakeResp()

        gw._mobile_proxy_session = _FakeSession()

        for service, path in (
            ("ext_game", "/game-proxy/s/assets/app.js?v=abc123"),
            ("game", "/game-proxy/assets/app.js?v=abc123"),
            ("together", "/join/room-1"),
        ):
            req = _FakeReq(
                "GET",
                path,
                headers={
                    "Authorization": "Bearer super-secret-mobile-session-token",
                    "X-Companion-Mobile-Token": "super-secret-mobile-session-token",
                    "Cookie": "session=secret-cookie",
                    "Accept": "*/*",
                },
            )
            with patch.object(web.StreamResponse, "prepare", AsyncMock(return_value=None)):
                with patch.object(web.StreamResponse, "write", AsyncMock(return_value=None)):
                    with patch.object(web.StreamResponse, "write_eof", AsyncMock(return_value=None)):
                        await gw._mobile_room_proxy(req, service)

        self.assertEqual(len(captured), 3)
        for target, headers in captured:
            lowered = {k.lower(): v for k, v in headers.items()}
            self.assertNotIn("authorization", lowered, msg=f"Authorization leaked to {target}")
            self.assertNotIn("x-companion-mobile-token", lowered, msg=f"Token leaked to {target}")
            self.assertNotIn("cookie", lowered, msg=f"Cookie leaked to {target}")
            self.assertEqual(lowered.get("origin"), "http://127.0.0.1:6332" if "app.js" in target else "http://127.0.0.1:6321")

    async def test_explicit_ws_proxy_routes_without_referer(self) -> None:
        gw = _MinimalProxyGateway(self.data_dir)
        ws_targets: list[str] = []

        class _DummyWS:
            async def __aiter__(self):
                if False:
                    yield None

            async def close(self, **_kwargs):
                return None

        class _DummyClientSession:
            def __init__(self, **_kwargs):
                pass

            async def ws_connect(self, target, **_kwargs):
                ws_targets.append(target)
                return _DummyWS()

            async def close(self):
                return None

        req = _FakeReq("GET", "/game-proxy/ws?room=r1", headers={})
        with patch.object(mobile_gateway.aiohttp, "ClientSession", _DummyClientSession):
            with patch.object(web.WebSocketResponse, "prepare", AsyncMock(return_value=None)):
                with patch.object(web.WebSocketResponse, "close", AsyncMock(return_value=None)):
                    with patch.object(web.WebSocketResponse, "__aiter__", lambda self: _DummyWS().__aiter__()):
                        await gw._mobile_room_ws_proxy(req, forced_service="ext_game")
                        await gw._mobile_room_ws_proxy(req, forced_service="together")

        self.assertEqual(ws_targets[0], "http://127.0.0.1:6332/ws?room=r1")
        self.assertEqual(ws_targets[1], "http://127.0.0.1:6321/ws?room=r1")

    async def test_non_pinned_moment_still_emits_moment_created_when_publisher_exists(self) -> None:
        gw = _MobileV2Harness(self.data_dir)

        seen: list[dict] = []

        async def on_moment(ev):
            seen.append(dict(ev))
            return {"accepted": True}

        bus = CompanionExtensionBus()
        bus.events.subscribe("moment.created", on_moment, subscriber_id="listener")
        publisher = AsyncMock(return_value={"results": [], "merged": {"pinned": True, "pin_id": "pin-9"}})
        gw._host_api.extension_bus = bus
        gw._host_api.publish_mobile_moment = publisher
        orig_ctx = getattr(gw._host_api, "reality_mobile_context", None)

        def _ctx_with_role(uid):
            base = orig_ctx(uid) if callable(orig_ctx) else {}
            return {**dict(base or {}), "role_id": "role-demo"}

        gw._host_api.reality_mobile_context = _ctx_with_role
        paired, status = await gw.call(gw.mobile_pair, token=gw._mobile_pairing_token())
        self.assertEqual(status, 200)
        token = paired["data"]["session_token"]

        body, code = await gw.call(
            gw.mobile_moment,
            token=token,
            payload={"caption": "安静听雨", "pin_to_map": False},
        )
        self.assertEqual(code, 200)
        self.assertFalse(body["data"]["pinned_to_map"])
        publisher.assert_not_awaited()
        self.assertEqual(len(seen), 1)
        self.assertFalse(seen[0].get("pin_to_map"))
        self.assertEqual(seen[0]["caption"], "安静听雨")

    async def test_extension_auth_ctx_push_event_scopes_namespace(self) -> None:
        gw = _MobileV2Harness(self.data_dir)
        broadcasts: list[tuple[str, str, dict]] = []

        def fake_broadcast(uid, event_type, data, **_kwargs):
            broadcasts.append((uid, event_type, dict(data)))
            return 1

        gw._mobile_broadcast_event = fake_broadcast
        ctx = gw._mobile_build_extension_auth_ctx(
            "game_companion",
            auth={"user_id": "u1", "snapshot_context_key": ""},
            session_token="tok-1",
        )
        push = ctx["push_event"]
        self.assertEqual(push("ext.game_companion.card_updated", {"game_id": "would_you_rather"}), 1)
        self.assertEqual(push("turn_done", {"game_id": "number_bomb"}), 1)
        # Cross-namespace spoofing must be blocked!
        self.assertEqual(push("ext.map.photo_pinned", {"pin_id": "x"}), 0)
        self.assertEqual([b[1] for b in broadcasts], [
            "ext.game_companion.card_updated",
            "ext.game_companion.turn_done",
        ])

    async def test_ai_fill_and_options_forward_through_unified_api_for_create_and_rematch(self) -> None:
        gw = _MobileV2Harness(self.data_dir)
        paired, status = await gw.call(gw.mobile_pair, token=gw._mobile_pairing_token())
        self.assertEqual(status, 200)
        token = paired["data"]["session_token"]

        captured_calls: list[tuple[str, dict]] = []

        class _FakeMobileGame:
            def available(self):
                return True

            async def create(self, session_token, request_id, game_type, **kwargs):
                captured_calls.append(("create", dict(kwargs)))
                return {"state": "succeeded", "result": {"url": "/game-proxy/room/rm-1", "room_id": "rm-1", "round_number": 1}}

            async def rematch(self, session_token, room_id, **kwargs):
                captured_calls.append(("rematch", dict(kwargs)))
                return {"state": "succeeded", "result": {"url": "/game-proxy/room/rm-1", "room_id": "rm-1", "round_number": 2}}

        unified = UnifiedCompanionExtensionAPI.__new__(UnifiedCompanionExtensionAPI)
        unified._mobile_game = _FakeMobileGame()
        gw._host_api.companion_v2_mobile_game_create = unified.companion_v2_mobile_game_create
        gw._host_api.companion_v2_mobile_game_rematch = unified.companion_v2_mobile_game_rematch
        gw._host_api.companion_v2_external_game_available = lambda: True
        gw._external_game_available = lambda: True

        body1, code1 = await gw.call(
            gw.mobile_create_game_room,
            token=token,
            payload={
                "game_type": "doudizhu",
                "request_id": "req-ai-fill-1",
                "difficulty": "hard",
                "ai_fill": True,
                "options": {"mode": "ranked"},
            },
        )
        self.assertEqual(code1, 200, msg=str(body1))
        body2, code2 = await gw.call(
            gw.mobile_rematch_game_room,
            token=token,
            payload={
                "room_id": "rm-1",
                "force": True,
                "side": "human_first",
                "ai_fill": False,
                "options": {"timer": 30},
            },
        )
        self.assertEqual(code2, 200, msg=str(body2))
        self.assertEqual(captured_calls[0][0], "create")
        self.assertTrue(captured_calls[0][1]["ai_fill"])
        self.assertEqual(captured_calls[0][1]["options"], {"mode": "ranked"})
        self.assertEqual(captured_calls[1][0], "rematch")
        self.assertIs(captured_calls[1][1]["ai_fill"], False)
        self.assertEqual(captured_calls[1][1]["options"], {"timer": 30})
        self.assertTrue(captured_calls[1][1]["force"])

        # Verify fill_ai alias on create + options sanitization (drops nested dicts, dunders, NaN, caps to 16)
        huge_options = {f"k{i}": i for i in range(25)}
        huge_options["__proto__"] = "evil"
        huge_options["nested"] = {"deep": 1}
        huge_options["bad_float"] = float("nan")
        body3, code3 = await gw.call(
            gw.mobile_create_game_room,
            token=token,
            payload={
                "game_type": "doudizhu",
                "request_id": "req-ai-fill-2",
                "fill_ai": True,
                "options": huge_options,
            },
        )
        self.assertEqual(code3, 200, msg=str(body3))
        self.assertTrue(captured_calls[2][1]["ai_fill"])
        sanitized_opts = captured_calls[2][1]["options"]
        self.assertLessEqual(len(sanitized_opts), 16)
        self.assertNotIn("__proto__", sanitized_opts)
        self.assertNotIn("nested", sanitized_opts)
        self.assertNotIn("bad_float", sanitized_opts)


if __name__ == "__main__":
    unittest.main()
