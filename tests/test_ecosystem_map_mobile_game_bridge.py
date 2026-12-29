"""Focused tests for ecosystem map & mobile game bridge fixes (snapshot mood/appearance, proxy, mobile game identity, legacy cleanup)."""

from __future__ import annotations

import ast
from datetime import datetime, timezone
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, patch
from urllib.parse import urljoin
import zlib

from aiohttp import web

from tests import test_astrbot_staging_host as host_support  # noqa: F401
from tests import test_mobile_together as together_support
from astrbot_host.extension_bus import CompanionExtensionBus
from astrbot_host.integration_registry import UnifiedCompanionExtensionAPI
from astrbot_host.mobile_game import MobileGameBridge, _extract_access_token
from astrbot_host.native_extensions.reality import mobile_gateway
from astrbot_host.native_extensions.reality.mobile_gateway import (
    MOBILE_PROXY_SOCK_READ_TIMEOUT_SECONDS,
    MobileGatewayMixin,
    _MobileRequestState,
    _mobile_request_state,
)
from companion_v2.foundation.refs import ScopeKind
from companion_v2.role_work.state.snapshot_projection import read_appearance_hint_projection


REPO_ROOT = Path(__file__).resolve().parents[1]
TOKEN = "valid-session-token-123456"


class _FakeProxyRequest:
    def __init__(self, method: str, raw_path: str, *, headers=None, body: bytes = b""):
        self.method = method
        self.raw_path = raw_path
        self.path = raw_path.partition("?")[0]
        self.headers = dict(headers or {})
        self._body = body
        self.can_read_body = bool(body)
        self.transport = None

    async def read(self) -> bytes:
        return self._body


class _MinimalGateway(MobileGatewayMixin):
    def __init__(self, *, data_dir: Path | None = None, pairing_token: str = ""):
        self.data_dir = data_dir
        self._pairing_tok = pairing_token
        self._upstreams = {
            "together": "http://127.0.0.1:6321",
            "game": "http://127.0.0.1:6332",
            "ext_game": "http://127.0.0.1:6332",
        }
        self._ended_tokens: list[tuple[str, str]] = []
        self._mobile_gateway_init()

    def _cfg_str(self, _key: str, default: str = "") -> str:
        return default

    def _cfg_bool(self, _key: str, default: bool = False) -> bool:
        return True if _key == "mobile.proxy_rooms" else default

    def _mobile_pairing_token(self) -> str:
        return self._pairing_tok

    def _mobile_external_origin(self) -> str:
        return "https://companion.example.test:6322"

    def _mobile_room_upstream(self, service: str) -> str:
        return self._upstreams.get(service, "")

    def _mobile_game_end_by_token(self, access_token: str, *, reason: str = "proxy_leave") -> bool:
        self._ended_tokens.append((access_token, reason))
        return True


class CompanionSnapshotMoodAndAppearanceTests(unittest.TestCase):
    def test_snapshot_exposes_live_mood_axes_summary_and_redacted_appearance_hint(self):
        now = datetime(2026, 12, 26, 12, 0, 0, tzinfo=timezone.utc)
        target_ctx = NS(
            key="priv-ctx-1",
            scope=NS(kind=ScopeKind.PRIVATE, platform="aiocqhttp", bot_id="bot-1", native_scope_id="10001"),
            actor=NS(principal=NS(native_account_id="10001")),
            role_binding=NS(role=NS(subject_id="role-demo-1")),
        )

        class _FakeProfileCtx:
            def capture(self, _ctx, _at):
                return {
                    "role_id": "role-demo-1",
                    "revision": 2,
                    "fields": {
                        "appearance_points": "黑长直、琥珀色眼眸",
                        "hair": "黑色长直发",
                        "eyes": "深邃眸色",
                        "clothing": "简约针织衫配长风衣",
                        "image_identity_hint": "PRIVATE_WATERMARK_MUST_NOT_LEAK",
                        "persona_inner_voice_prompt": "SECRET_SYSTEM_PROMPT_MUST_NOT_LEAK",
                        "avatar_data_url": "data:image/jpeg;base64,SECRET",
                    },
                }

        class _FakeRoleState:
            def read(self, _ctx, *, at=None, injection=False):
                return {
                    "revision": 5,
                    "updated_at": now.isoformat(),
                    "values": {
                        "location": "书房",
                        "energy": 78,
                        "mood": {
                            "baseline": 6,
                            "joy": 8,
                            "anger": 1,
                            "sorrow": 2,
                            "fear": 1,
                            "intensity": "moderate",
                            "description": "刚练完琴，心情轻松愉悦",
                        },
                    },
                }

        app = NS(
            tasks=NS(now=lambda: now),
            role_state=_FakeRoleState(),
            messages=NS(role_profile_context=_FakeProfileCtx()),
            calendar=None,
            calendar_planning=None,
            references=None,
            daily_outfit=None,
        )
        session = NS(application=app, profile=NS(target=target_ctx))
        controller = NS(_terminated=False, session=session, last_session=session, runtime=None, context=NS())
        api = UnifiedCompanionExtensionAPI(controller)
        api._resolve_snapshot_target_context = lambda *_a, **_kw: (session, app, None, target_ctx)
        api._resolve_role_display_name = lambda *_a, **_kw: "林小满"

        with patch("astrbot_host.integration_registry.read_cottage_ui_theme", return_value="courtyard"):
            snap = api.get_companion_snapshot(user_id="10001", now=now)

        self.assertTrue(snap["available"])
        self.assertIsInstance(snap["mood"], dict)
        self.assertEqual(snap["mood"]["mood"], "happy")
        self.assertEqual(snap["mood"]["mood_label"], "开心")
        self.assertEqual(snap["mood_summary"], "刚练完琴，心情轻松愉悦")
        self.assertEqual(snap["role_state"]["mood_summary"], "刚练完琴，心情轻松愉悦")
        self.assertEqual(
            snap["mood_axes"],
            {"joy": 8, "anger": 1, "sadness": 2, "sorrow": 2, "fear": 1},
        )
        self.assertIn("黑长直", snap["appearance_hint"])
        self.assertIn("简约针织衫配长风衣", snap["appearance_hint"])
        self.assertNotIn("PRIVATE_WATERMARK_MUST_NOT_LEAK", snap["appearance_hint"])
        self.assertNotIn("SECRET_SYSTEM_PROMPT_MUST_NOT_LEAK", snap["appearance_hint"])
        self.assertNotIn("data:image/jpeg", snap["appearance_hint"])

    def test_appearance_hint_appends_daily_outfit_and_stays_pure_domain(self):
        ctx = NS(scope=NS(kind=ScopeKind.PRIVATE))
        hint = read_appearance_hint_projection(
            None,
            None,
            ctx,
            daily_outfit={"name": "米色羊绒毛衣与格纹裙"},
        )
        self.assertEqual(hint, "今日穿搭：米色羊绒毛衣与格纹裙")

        # Non-private contexts never leak appearance hints.
        group_ctx = NS(scope=NS(kind=ScopeKind.GROUP))
        self.assertIsNone(read_appearance_hint_projection(None, None, group_ctx, daily_outfit={"name": "x"}))

        # Verify pure-domain hexagonal boundary on snapshot_projection.py.
        src = (REPO_ROOT / "companion_v2" / "role_work" / "state" / "snapshot_projection.py").read_text(encoding="utf-8")
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                mod = (getattr(node, "module", "") or "").lower()
                self.assertFalse(mod.startswith(("astrbot", "astrbot_host")))


class MobileGatewayProxyAndCookiePersistenceTests(unittest.IsolatedAsyncioTestCase):
    def test_cookie_signing_secret_persists_across_restarts(self):
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp)
            gw1 = _MinimalGateway(data_dir=data_dir, pairing_token="")
            cookie = gw1._mobile_mint_extension_cookie("map", user_id="u-1", ttl_seconds=3600)
            self.assertTrue((data_dir / "mobile_gateway_cookie.key").is_file())
            self.assertIsNotNone(gw1._mobile_verify_extension_cookie("map", cookie))

            # Simulate fresh gateway restart on the same runtime directory.
            gw2 = _MinimalGateway(data_dir=data_dir, pairing_token="")
            verified = gw2._mobile_verify_extension_cookie("map", cookie)
            self.assertIsNotNone(verified)
            self.assertEqual(verified["user_id"], "u-1")
            self.assertEqual(gw1._mobile_cookie_secret(), gw2._mobile_cookie_secret())

    def test_game_room_url_isolates_prefix_and_relative_assets_resolve_cleanly(self):
        gw = _MinimalGateway()
        rewritten = gw._mobile_game_room_url_via_gateway("http://127.0.0.1:6332/room/tok-abc?visitor_token=v-9")
        self.assertEqual(
            rewritten,
            "https://companion.example.test:6322/game-proxy/s/room/tok-abc?visitor_token=v-9",
        )
        # Browser RFC 3986 resolution of ../../assets/app.js and ../../api/room/...
        self.assertEqual(
            urljoin(rewritten, "../../assets/app.js"),
            "https://companion.example.test:6322/game-proxy/assets/app.js",
        )
        self.assertEqual(
            urljoin(rewritten, "../../api/room/tok-abc/state"),
            "https://companion.example.test:6322/game-proxy/api/room/tok-abc/state",
        )
        self.assertEqual(_extract_access_token(rewritten), "tok-abc")

    async def test_game_assets_proxy_isolated_from_together_and_blocks_traversal(self):
        gw = _MinimalGateway()
        calls: list[tuple[str, str]] = []

        async def spy_proxy(req, service):
            calls.append((req.raw_path, service))
            return web.Response(status=200, text=service)

        with patch.object(gw, "_mobile_room_proxy", side_effect=spy_proxy):
            # Dedicated /game-proxy/assets/app.js ALWAYS hits ext_game even with ZERO Referer!
            await gw._mobile_game_assets_proxy(_FakeProxyRequest("GET", "/game-proxy/assets/app.js", headers={}))
            # Legacy /assets/app.js with /game-proxy/ Referer routes to ext_game.
            await gw._mobile_room_assets_proxy(
                _FakeProxyRequest("GET", "/assets/app.js", headers={"Referer": "https://x/game-proxy/s/room/tok1"})
            )
            # Legacy /assets/app.js with /join/ Referer routes to together.
            await gw._mobile_room_assets_proxy(
                _FakeProxyRequest("GET", "/assets/app.js", headers={"Referer": "https://x/join/t1"})
            )
        self.assertEqual(
            calls,
            [
                ("/game-proxy/assets/app.js", "ext_game"),
                ("/assets/app.js", "ext_game"),
                ("/assets/app.js", "together"),
            ],
        )

        # Prefix stripping validates path traversal strictly.
        self.assertEqual(
            gw._validate_mobile_proxy_path(_FakeProxyRequest("GET", "/game-proxy/assets/app.js"), "ext_game"),
            ("/assets/app.js", "", 0),
        )
        self.assertEqual(
            gw._validate_mobile_proxy_path(_FakeProxyRequest("GET", "/game-proxy/assets/img/sprites/hero.png"), "ext_game"),
            ("/assets/img/sprites/hero.png", "", 0),
        )
        self.assertEqual(
            gw._validate_mobile_proxy_path(_FakeProxyRequest("GET", "/game-proxy/s/assets/fonts/mono.woff2"), "ext_game"),
            ("/assets/fonts/mono.woff2", "", 0),
        )
        self.assertEqual(
            gw._validate_mobile_proxy_path(_FakeProxyRequest("GET", "/game-proxy/assets/img/../../etc/passwd"), "ext_game")[2],
            400,
        )
        self.assertEqual(
            gw._validate_mobile_proxy_path(_FakeProxyRequest("GET", "/game-proxy/s/room/tok1?embed=1"), "ext_game"),
            ("/room/tok1", "embed=1", 0),
        )
        self.assertEqual(
            gw._validate_mobile_proxy_path(_FakeProxyRequest("GET", "/game-proxy/s/api/room/tok1/leave"), "ext_game"),
            ("/api/room/tok1/leave", "", 0),
        )
        self.assertEqual(
            gw._validate_mobile_proxy_path(_FakeProxyRequest("GET", "/game-proxy/s/room/..%2fsecret"), "ext_game")[2],
            400,
        )
        self.assertEqual(
            gw._validate_mobile_proxy_path(_FakeProxyRequest("GET", "/game-proxy/health"), "ext_game")[2],
            403,
        )

    async def test_proxy_forwards_caching_compression_304_and_widened_sock_read(self):
        gw = _MinimalGateway()
        captured_timeouts = []
        captured_requests = []

        class _FakeUpstreamResp:
            def __init__(self, status: int, headers: dict[str, str], body: bytes = b""):
                self.status = status
                self.reason = "Not Modified" if status == 304 else "OK"
                self.headers = headers
                self.content_type = headers.get("Content-Type", "application/javascript")
                self._body = body

                class _Content:
                    async def iter_chunked(_self, _size):
                        if body:
                            yield body

                self.content = _Content()

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return False

        responses = iter([
            _FakeUpstreamResp(
                200,
                {
                    "Content-Type": "application/javascript",
                    "ETag": '"v-0201"',
                    "Last-Modified": "Sat, 26 Dec 2026 00:00:00 GMT",
                    "Content-Encoding": "gzip",
                    "Vary": "Accept-Encoding",
                    "Cache-Control": "public, max-age=86400",
                },
                body=b"\x1f\x8bcompressed",
            ),
            _FakeUpstreamResp(
                304,
                {
                    "ETag": '"v-0201"',
                    "Last-Modified": "Sat, 26 Dec 2026 00:00:00 GMT",
                    "Vary": "Accept-Encoding",
                },
                body=b"",
            ),
            _FakeUpstreamResp(
                200,
                {
                    "Content-Type": "application/javascript",
                    "ETag": '"v-0201"',
                    "Cache-Control": "public, max-age=86400",
                },
                body=b"",
            ),
        ])

        class _FakeSession:
            def __init__(self, *, timeout=None, **_kw):
                captured_timeouts.append(timeout)
                self.closed = False

            def request(self, method, target, **kwargs):
                captured_requests.append((method, target, kwargs))
                return next(responses)

            async def close(self):
                self.closed = True

        class _FakeStream:
            def __init__(self, status=200, reason="OK"):
                self.status = status
                self.reason = reason
                self.headers = {}
                self.written = []
                self.eof = False

            async def prepare(self, _req):
                return None

            async def write(self, chunk):
                self.written.append(chunk)

            async def write_eof(self):
                self.eof = True

        req_headers = {
            "If-None-Match": '"v-0201"',
            "If-Modified-Since": "Sat, 26 Dec 2026 00:00:00 GMT",
            "Accept-Encoding": "gzip, br",
        }
        with patch.object(mobile_gateway.aiohttp, "ClientSession", _FakeSession), \
             patch.object(mobile_gateway.web, "StreamResponse", _FakeStream):
            first = await gw._mobile_room_proxy(
                _FakeProxyRequest("GET", "/game-proxy/assets/app.js", headers=req_headers),
                "ext_game",
            )
            second = await gw._mobile_room_proxy(
                _FakeProxyRequest("GET", "/game-proxy/assets/app.js", headers=req_headers),
                "ext_game",
            )
            head_resp = await gw._mobile_room_proxy(
                _FakeProxyRequest("HEAD", "/game-proxy/assets/app.js", headers=req_headers),
                "ext_game",
            )

        self.assertGreaterEqual(MOBILE_PROXY_SOCK_READ_TIMEOUT_SECONDS, 330.0)
        self.assertEqual(captured_timeouts[0].sock_read, 330.0)
        self.assertEqual(captured_requests[0][1], "http://127.0.0.1:6332/assets/app.js")
        self.assertFalse(captured_requests[0][2]["auto_decompress"])
        self.assertEqual(captured_requests[0][2]["headers"]["If-None-Match"], '"v-0201"')
        self.assertEqual(captured_requests[0][2]["headers"]["If-Modified-Since"], "Sat, 26 Dec 2026 00:00:00 GMT")
        self.assertEqual(captured_requests[0][2]["headers"]["Accept-Encoding"], "gzip, br")

        self.assertEqual(first.status, 200)
        self.assertEqual(first.headers["ETag"], '"v-0201"')
        self.assertEqual(first.headers["Last-Modified"], "Sat, 26 Dec 2026 00:00:00 GMT")
        self.assertEqual(first.headers["Content-Encoding"], "gzip")
        self.assertEqual(first.headers["Vary"], "Accept-Encoding")
        self.assertEqual(first.written, [b"\x1f\x8bcompressed"])

        self.assertEqual(second.status, 304)
        self.assertEqual(second.headers["ETag"], '"v-0201"')
        self.assertIn(second.body, (None, b""))

        self.assertIsInstance(head_resp, web.Response)
        self.assertEqual(head_resp.status, 200)
        self.assertEqual(head_resp.headers["ETag"], '"v-0201"')
        self.assertEqual(head_resp.headers["Cache-Control"], "public, max-age=86400")
        self.assertIn(head_resp.body, (None, b""))

    async def test_game_proxy_410_gone_triggers_activity_end(self):
        gw = _MinimalGateway()
        with patch.object(
            gw,
            "_mobile_room_proxy",
            new=AsyncMock(return_value=web.Response(status=410, text='{"error":"gone"}')),
        ):
            req = _FakeProxyRequest(
                "POST",
                "/game-proxy/s/api/room/tok-closed-410/leave",
                body=json.dumps({"release": True}).encode("utf-8"),
            )
            resp = await gw._mobile_game_room_proxy(req)
        self.assertEqual(resp.status, 410)
        self.assertEqual(gw._ended_tokens, [("tok-closed-410", "proxy_leave_gone")])

    async def test_proxy_decompresses_gzip_502_error_body_cleanly_and_bounds_oversized_errors(self):
        import gzip

        gw = _MinimalGateway()
        plain_err = b'{"error":"bad_gateway","detail":"upstream crashed"}'
        gz_err = gzip.compress(plain_err)
        big_plain = b"A" * (mobile_gateway.MOBILE_MAX_BODY_BYTES + 4096)
        gz_big = gzip.compress(big_plain)

        class _FakeErrorResp:
            def __init__(self, status: int, headers: dict[str, str], body: bytes):
                self.status = status
                self.reason = "Bad Gateway"
                self.headers = headers
                self.content_type = headers.get("Content-Type", "application/json")
                self._body = body

            async def read(self) -> bytes:
                return self._body

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return False

        responses = iter([
            _FakeErrorResp(502, {"Content-Type": "application/json", "Content-Encoding": "gzip"}, gz_err),
            _FakeErrorResp(502, {"Content-Type": "text/plain", "Content-Encoding": "gzip"}, gz_big),
            _FakeErrorResp(502, {"Content-Type": "text/plain", "Content-Encoding": "zstd"}, b"zstd-bytes"),
        ])

        class _FakeSession:
            def __init__(self, **_kw):
                self.closed = False

            def request(self, method, target, **kwargs):
                return next(responses)

            async def close(self):
                self.closed = True

        with patch.object(mobile_gateway.aiohttp, "ClientSession", _FakeSession):
            resp1 = await gw._mobile_room_proxy(
                _FakeProxyRequest("GET", "/game-proxy/assets/app.js", headers={"Accept-Encoding": "gzip"}),
                "ext_game",
            )
            resp2 = await gw._mobile_room_proxy(
                _FakeProxyRequest("GET", "/game-proxy/assets/app.js", headers={"Accept-Encoding": "gzip"}),
                "ext_game",
            )
            resp3 = await gw._mobile_room_proxy(
                _FakeProxyRequest("GET", "/game-proxy/assets/app.js", headers={"Accept-Encoding": "zstd"}),
                "ext_game",
            )

        self.assertEqual(resp1.status, 502)
        self.assertNotIn("Content-Encoding", resp1.headers)
        self.assertEqual(resp1.body, plain_err)

        self.assertEqual(resp2.status, 502)
        self.assertNotIn("Content-Encoding", resp2.headers)
        self.assertEqual(len(resp2.body), mobile_gateway.MOBILE_MAX_BODY_BYTES)
        self.assertEqual(resp2.body, b"A" * mobile_gateway.MOBILE_MAX_BODY_BYTES)

        # Unknown small encoding preserves Content-Encoding unsliced rather than stripping it.
        self.assertEqual(resp3.status, 502)
        self.assertEqual(resp3.headers.get("Content-Encoding"), "zstd")
        self.assertEqual(resp3.body, b"zstd-bytes")

        # Verify nested /game-proxy/assets/{name:.+} route regex is wired.
        gw_src = (REPO_ROOT / "astrbot_host" / "native_extensions" / "reality" / "mobile_gateway.py").read_text(encoding="utf-8")
        self.assertIn("'/game-proxy/assets/{name:.+}'", gw_src)
        self.assertIn("'/game-proxy/s/assets/{name:.+}'", gw_src)

    async def test_proxy_204_omits_representation_headers_and_brotli_error_is_bounded(self):
        import sys
        import types

        gw = _MinimalGateway()

        class _Fake204Resp:
            status = 204
            reason = "No Content"
            headers = {
                "Content-Type": "application/json",
                "Content-Encoding": "gzip",
                "Cache-Control": "no-store",
            }
            content_type = "application/json"

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return False

        class _Fake204Session:
            def __init__(self, **_kw):
                self.closed = False

            def request(self, method, target, **kwargs):
                return _Fake204Resp()

            async def close(self):
                self.closed = True

        with patch.object(mobile_gateway.aiohttp, "ClientSession", _Fake204Session):
            resp_204 = await gw._mobile_room_proxy(
                _FakeProxyRequest("DELETE", "/game-proxy/s/api/room/tok-1"),
                "ext_game",
            )
        self.assertEqual(resp_204.status, 204)
        self.assertNotIn("Content-Type", resp_204.headers)
        self.assertNotIn("Content-Encoding", resp_204.headers)
        self.assertEqual(resp_204.headers.get("Cache-Control"), "no-store")
        self.assertIn(resp_204.body, (None, b""))

        # Verify brotli streaming Decompressor bounds output cleanly without calling unbounded decompress().
        seen_limits: list[int] = []

        class _FakeDecompressor:
            def process(self, chunk, output_buffer_limit=None):
                if output_buffer_limit is not None:
                    seen_limits.append(output_buffer_limit)
                    return b"B" * min(len(chunk) * 4, output_buffer_limit)
                return b"B" * (len(chunk) * 4)

        fake_brotli = types.SimpleNamespace(
            Decompressor=_FakeDecompressor,
            decompress=lambda _raw: (_ for _ in ()).throw(AssertionError("unbounded decompress must not be used")),
        )
        with patch.dict(sys.modules, {"brotli": fake_brotli}):
            decoded, enc = gw._decode_mobile_proxy_error_body(b"x" * 9000, "br", 512)
        self.assertIsNone(enc)
        self.assertEqual(len(decoded), 512)
        self.assertEqual(decoded, b"B" * 512)
        self.assertTrue(seen_limits and seen_limits[0] == 512)


class MobileGameBridgeIdentityForwardingTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        together_support.MobileTogetherBridgeTests.setUp(self)
        self.bus = CompanionExtensionBus(self.controller.context)
        self.bridge = MobileGameBridge(self.controller)
        self.context.scope.platform = "aiocqhttp"
        self.context.scope.bot_id = "bot-1"
        self.controller.settings = NS(
            bot_id=self.context.scope.bot_id,
            role_id=self.context.role_binding.role.subject_id,
            persona_id="demo_persona",
        )

    async def test_create_and_rematch_pass_bound_identity_and_fallback_on_legacy_providers(self):
        captured: dict[str, dict] = {}

        async def modern_create(
            user_id,
            game_type,
            *,
            via_mobile_gateway=False,
            request_id="",
            persona_id="",
            role_id="",
            origin_session_id="",
        ):
            captured["create"] = {
                "user_id": user_id,
                "game_type": game_type,
                "persona_id": persona_id,
                "role_id": role_id,
                "origin_session_id": origin_session_id,
            }
            return {"url": "http://127.0.0.1:6332/room/tok-id-1", "room_id": "room-id-1", "game_type": game_type}

        async def modern_rematch(
            user_id,
            room_id,
            *,
            force=False,
            via_mobile_gateway=False,
            persona_id="",
            role_id="",
            origin_session_id="",
        ):
            captured["rematch"] = {
                "user_id": user_id,
                "room_id": room_id,
                "persona_id": persona_id,
                "role_id": role_id,
                "origin_session_id": origin_session_id,
            }
            return {"url": "http://127.0.0.1:6332/room/tok-id-2", "room_id": "room-id-2", "game_type": "gomoku"}

        tok = self.bus.register_mobile_game_provider(
            "modern_game",
            NS(
                mobile_status=lambda **_k: {"ready": True, "games": []},
                mobile_create_room=modern_create,
                mobile_rematch_room=modern_rematch,
                local_base_url=lambda: "http://127.0.0.1:6332",
            ),
        )
        res = await self.bridge.create(TOKEN, "req-id-1", "gomoku", via_mobile_gateway=True)
        self.assertEqual(res["state"], "succeeded")
        self.assertEqual(captured["create"]["persona_id"], "demo_persona")
        self.assertEqual(captured["create"]["role_id"], self.context.role_binding.role.subject_id)
        self.assertEqual(
            captured["create"]["origin_session_id"],
            f"{self.context.scope.platform}:FriendMessage:{self.context.scope.native_scope_id}",
        )

        rem = await self.bridge.rematch(TOKEN, "room-id-1", force=True, via_mobile_gateway=True)
        self.assertEqual(rem["state"], "succeeded")
        self.assertEqual(captured["rematch"]["persona_id"], "demo_persona")
        self.assertEqual(captured["rematch"]["role_id"], self.context.role_binding.role.subject_id)
        self.assertEqual(
            captured["rematch"]["origin_session_id"],
            f"{self.context.scope.platform}:FriendMessage:{self.context.scope.native_scope_id}",
        )
        self.bus.unregister_mobile_game_provider(tok)

        # Wrapper accepting **kwargs that forwards to an older inner function raising TypeError must gracefully retry.
        fallback_calls = []

        async def _strict_inner(user_id, game_type, *, via_mobile_gateway=False, request_id=""):
            fallback_calls.append((user_id, game_type, via_mobile_gateway, request_id))
            return {"url": "http://127.0.0.1:6332/room/tok-fb", "room_id": "room-fb", "game_type": game_type}

        async def _kwargs_wrapper(user_id, game_type, **kwargs):
            return await _strict_inner(user_id, game_type, **kwargs)

        tok2 = self.bus.register_mobile_game_provider(
            "wrapped_legacy_game",
            NS(
                mobile_status=lambda **_k: {"ready": True, "games": []},
                mobile_create_room=_kwargs_wrapper,
                local_base_url=lambda: "http://127.0.0.1:6332",
            ),
        )
        res2 = await self.bridge.create(TOKEN, "req-id-fallback", "gomoku", via_mobile_gateway=True)
        self.assertEqual(res2["state"], "succeeded")
        self.assertEqual(len(fallback_calls), 1)
        self.bus.unregister_mobile_game_provider(tok2)

    async def test_internal_type_error_in_provider_never_retries_side_effecting_create_or_rematch(self):
        create_calls = 0

        async def buggy_create(
            user_id,
            game_type,
            *,
            via_mobile_gateway=False,
            request_id="",
            persona_id="",
            role_id="",
            origin_session_id="",
        ):
            nonlocal create_calls
            create_calls += 1
            broken: object = None
            return broken["url"]  # type: ignore[index] -> internal TypeError!

        rematch_calls = 0

        async def buggy_rematch(user_id, room_id, **kwargs):
            nonlocal rematch_calls
            rematch_calls += 1

            def _unrelated_helper(*, foo=1):
                return foo

            return _unrelated_helper(bar=2)  # unexpected kwarg NOT in optional_opts -> must NOT retry!

        tok = self.bus.register_mobile_game_provider(
            "buggy_game",
            NS(
                mobile_status=lambda **_k: {"ready": True, "games": []},
                mobile_create_room=buggy_create,
                mobile_rematch_room=buggy_rematch,
                local_base_url=lambda: "http://127.0.0.1:6332",
            ),
        )
        try:
            with self.assertRaises(TypeError):
                await self.bridge.create(TOKEN, "req-internal-err", "gomoku", via_mobile_gateway=True)
            self.assertEqual(create_calls, 1, "internal TypeError must NEVER trigger a second create call")

            with self.assertRaises(TypeError):
                await self.bridge.rematch(TOKEN, "room-internal-err", force=True, via_mobile_gateway=True)
            self.assertEqual(rematch_calls, 1, "unrelated unexpected kwarg TypeError must NEVER retry rematch")
        finally:
            self.bus.unregister_mobile_game_provider(tok)


class LegacyGameIngestionRetirementTests(unittest.TestCase):
    def test_dead_game_ingestion_is_decoupled_from_application_while_import_remains_safe(self):
        from companion_v2.memory.game_ingestion import CURSOR_PREFIX, MemoryGameIngestion
        from companion_v2.memory.service import MemoryService

        self.assertEqual(CURSOR_PREFIX, "memory.game-ingestion.v1:")
        self.assertTrue(callable(MemoryGameIngestion))
        self.assertTrue(callable(getattr(MemoryService, "attach_game", None)))

        app_src = (REPO_ROOT / "companion_v2" / "host" / "application.py").read_text(encoding="utf-8")
        self.assertNotIn("attach_game(", app_src)
        self.assertNotIn('"memory-game"', app_src)


if __name__ == "__main__":
    unittest.main()
