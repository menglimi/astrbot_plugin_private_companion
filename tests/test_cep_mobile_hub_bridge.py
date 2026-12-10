"""Tests for CEP v1 universal mobile hub: media resolvers, mobile RPC actions, catalog, and WS push."""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace as NS
import unittest

from aiohttp import web

from astrbot_host.extension_bus import CompanionExtensionBus
from astrbot_host.integration_registry import UnifiedCompanionExtensionAPI
from astrbot_host.native_extensions.reality.mobile_gateway import MobileGatewayMixin


class _FakeRequest:
    def __init__(self, *, namespace: str, action: str, body: bytes = b"{}", headers: dict[str, str] | None = None):
        self.match_info = {"namespace": namespace, "action": action}
        self._body = body
        self.headers = {"Authorization": "Bearer fake-session-token"} if headers is None else headers

    async def read(self) -> bytes:
        return self._body


class _HarnessGateway(MobileGatewayMixin):
    def __init__(self, bus: CompanionExtensionBus):
        self._bus = bus

    def _mobile_extension_bus(self):
        return self._bus

    def _mobile_authorize(self, *, allow_query_token: bool = False):
        return {"user_id": "200", "device_id": "dev-ios-1", "platform": "ios"}

    def _mobile_authorize_aiohttp_request(self, aio_request, *, allow_query_token: bool = False):
        auth_hdr = str(getattr(aio_request, "headers", {}).get("Authorization") or "")
        if auth_hdr == "Bearer fake-session-token":
            return {"user_id": "200", "device_id": "dev-ios-1", "platform": "ios"}
        return None

    def _mobile_token_key(self, token: str) -> str:
        return "sk-test"

    def _mobile_is_session_key_active(self, session_key: str) -> bool:
        return True

    def _mobile_has_active_session_for_user(self, user_id: str) -> bool:
        return True

    def _mobile_mint_extension_cookie(self, namespace: str, **kwargs) -> str:
        return f"cookie-{namespace}"

    def _mobile_verify_extension_cookie(self, namespace: str, cookie_value: str):
        return {"ok": True}


class CepMobileHubBridgeTests(unittest.IsolatedAsyncioTestCase):
    async def test_media_resolver_priority_fallback_and_unregister(self):
        bus = CompanionExtensionBus()
        calls: list[str] = []

        async def low_resolver(url: str):
            calls.append("low")
            return {"source_url": "https://cdn.example.test/low.mp4", "title": "Low"}

        async def high_resolver(url: str, *, context=None):
            calls.append(f"high:{(context or {}).get('session_id', '')}:{(context or {}).get('user_id', '')}")
            return {
                "source_url": "https://cdn.example.test/1080p.m4s",
                "audio_source_url": "https://cdn.example.test/audio.m4s",
                "playback_mode": "dash",
                "source": "bilibili",
                "title": "B站高清视频",
                "quality_label": "1080P",
            }

        tok_low = bus.register_media_resolver("fallback.video", resolve=low_resolver, priority=20)
        tok_high = bus.register_media_resolver(
            "video_watch.bili",
            namespace="video_watch",
            description="B站/抖音解析",
            resolve=high_resolver,
            can_handle=lambda u: "bilibili.com" in u or "b23.tv" in u,
            priority=80,
        )

        res = await bus.resolve_external_media(
            "https://b23.tv/demo123",
            context={"session_id": "r1", "user_id": "200"},
        )
        self.assertIsNotNone(res)
        self.assertEqual(res["provider_id"], "video_watch.bili")
        self.assertEqual(res["playback_mode"], "dash")
        self.assertEqual(res["source"], "bilibili")
        self.assertEqual(calls, ["high:r1:200"])

        # Non-matching URL skips high_resolver and falls through to low_resolver
        calls.clear()
        res2 = await bus.resolve_external_media("https://media.example.test/clip.mp4")
        self.assertEqual(res2["provider_id"], "fallback.video")
        self.assertEqual(calls, ["low"])

        # Unregister restores clean empty state
        self.assertTrue(bus.unregister_media_resolver(tok_high))
        self.assertTrue(bus.unregister_media_resolver(tok_low))
        self.assertIsNone(await bus.resolve_external_media("https://b23.tv/demo123"))

    async def test_media_resolver_exception_falls_back_safely(self):
        bus = CompanionExtensionBus()

        async def broken(_url: str):
            raise RuntimeError("boom")

        async def backup(_url: str):
            return {"source_url": "https://cdn.example.test/ok.mp4", "title": "OK"}

        bus.register_media_resolver("broken", resolve=broken, priority=90)
        bus.register_media_resolver("backup", resolve=backup, priority=10)
        res = await bus.resolve_external_media("https://b23.tv/abc")
        self.assertIsNotNone(res)
        self.assertEqual(res["provider_id"], "backup")

    async def test_mobile_action_rpc_catalog_and_gateway_dispatch(self):
        bus = CompanionExtensionBus()
        seen: list[tuple[dict, dict]] = []

        async def resolve_preview(payload: dict, *, auth_ctx: dict):
            seen.append((dict(payload), dict(auth_ctx)))
            if not payload.get("url"):
                raise ValueError("missing url")
            return {"title": "短链视频", "url": payload["url"], "caller_platform": auth_ctx.get("platform")}

        tok_act = bus.register_mobile_action(
            "video",
            "resolve_preview",
            handler=resolve_preview,
            description="解析视频摘要",
            timeout_seconds=5.0,
        )
        tok_gw = bus.register_gateway_extension(
            "map",
            prefix="/map",
            http_handler=lambda *a: None,
            mobile_manifest={
                "display_name": "陪伴地图",
                "icon": "map",
                "entry_path": "/map/",
                "capabilities": ["world", "indoor"],
            },
        )

        gw = _HarnessGateway(bus)

        # GET /extensions returns unified catalog
        cat_body, cat_status = await gw.mobile_extensions()
        self.assertEqual(cat_status, 200)
        self.assertTrue(cat_body["ok"])
        self.assertEqual(cat_body["data"]["actions"]["video"][0]["action"], "resolve_preview")
        self.assertEqual(cat_body["data"]["gateway_extensions"][0]["manifest"]["display_name"], "陪伴地图")

        # POST /ext/video/resolve_preview dispatches with authenticated auth_ctx
        req_ok = _FakeRequest(
            namespace="video",
            action="resolve_preview",
            body=json.dumps({"url": "https://b23.tv/xyz"}).encode("utf-8"),
        )
        resp_ok = await gw._mobile_aiohttp_ext_action(req_ok)
        self.assertIsInstance(resp_ok, web.Response)
        self.assertEqual(resp_ok.status, 200)
        parsed_ok = json.loads(resp_ok.text)
        self.assertTrue(parsed_ok["ok"])
        self.assertEqual(parsed_ok["data"]["result"]["caller_platform"], "ios")
        self.assertEqual(seen[0][1]["user_id"], "200")

        # Validation ValueError -> 400
        req_bad = _FakeRequest(namespace="video", action="resolve_preview", body=b"{}")
        resp_bad = await gw._mobile_aiohttp_ext_action(req_bad)
        self.assertEqual(resp_bad.status, 400)

        # Unauthorized -> 401
        req_unauth = _FakeRequest(namespace="video", action="resolve_preview", headers={})
        resp_unauth = await gw._mobile_aiohttp_ext_action(req_unauth)
        self.assertEqual(resp_unauth.status, 401)

        # Unregistered action -> 404
        self.assertTrue(bus.unregister_mobile_action(tok_act))
        resp_missing = await gw._mobile_aiohttp_ext_action(req_ok)
        self.assertEqual(resp_missing.status, 404)
        self.assertTrue(bus.unregister_gateway_extension(tok_gw))

    async def test_mobile_action_timeout_returns_504(self):
        bus = CompanionExtensionBus()

        async def slow_action(_payload: dict):
            await asyncio.sleep(2.0)
            return {"ok": True}

        bus.register_mobile_action("demo", "slow", handler=slow_action, timeout_seconds=1.0)
        gw = _HarnessGateway(bus)
        # Override entry timeout directly to keep unit test fast
        bus.mobile_actions._entries[("demo", "slow")].timeout_seconds = 0.05
        resp = await gw._mobile_aiohttp_ext_action(_FakeRequest(namespace="demo", action="slow"))
        self.assertEqual(resp.status, 504)

    def test_capabilities_and_namespaced_mobile_event_push_across_all_registries(self):
        pushed: list[tuple[str, str, dict]] = []
        reality = NS(_mobile_broadcast_event=lambda uid, ev, data: (pushed.append((uid, ev, data)) or 1))
        controller = NS(
            _terminated=False,
            context=NS(),
            native_extensions=NS(active_service=lambda name: reality if name == "reality" else None),
        )
        api = UnifiedCompanionExtensionAPI(controller, claim=True)
        caps = api.capabilities()
        self.assertEqual(caps["cep_protocol_version"], "cep.v1")
        for prim in ("media_resolvers", "mobile_actions", "mobile_extension_catalog", "mobile_event_push"):
            self.assertIn(prim, caps["cep_primitives"])

        # Unregistered namespace cannot push events (spoofing guard)
        self.assertEqual(api.push_mobile_event("200", "video", "ready", {"k": 1}), 0)
        self.assertEqual(pushed, [])

        # Server-less plugin registered only via mobile_action can push namespaced events
        tok_act = api.register_mobile_action("video", "ping", handler=lambda p: {"pong": True})
        self.assertEqual(api.push_mobile_event("200", "video", "media_suggested", {"title": "Cat"}), 1)
        self.assertEqual(pushed, [("200", "ext.video.media_suggested", {"title": "Cat"})])
        api.unregister_mobile_action(tok_act)
        self.assertEqual(api.push_mobile_event("200", "video", "media_suggested", {"title": "Cat"}), 0)

        # Plugin registered only via media_resolver can also push under its namespace
        pushed.clear()
        tok_mr = api.register_media_resolver("video_watch.bili", namespace="video_watch", resolve=lambda u: None)
        self.assertEqual(api.push_mobile_event("200", "video_watch", "parsed", {"ok": True}), 1)
        self.assertEqual(pushed, [("200", "ext.video_watch.parsed", {"ok": True})])
        api.unregister_media_resolver(tok_mr)
        self.assertEqual(api.push_mobile_event("200", "video_watch", "parsed", {"ok": True}), 0)


if __name__ == "__main__":
    unittest.main()
