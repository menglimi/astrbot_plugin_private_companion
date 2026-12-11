"""Tests for CEP v1 media resolvers, mobile actions, catalogs, and WebSocket events."""

from __future__ import annotations

import asyncio
import json
import threading
from types import SimpleNamespace as NS
import unittest

import aiohttp

from astrbot_host.extension_bus import CEP_PROTOCOL_VERSION, CompanionExtensionBus
from astrbot_host.integration_registry import UnifiedCompanionExtensionAPI
from astrbot_host.native_extensions.reality.mobile_gateway import (
    MOBILE_MAX_BODY_BYTES,
    MobileGatewayMixin,
)
from astrbot_host.native_extensions.together.media_methods import TogetherMediaMethods


TEST_SESSION = "cep-mobile-test-session"
AUTH_HEADERS = {"Authorization": f"Bearer {TEST_SESSION}"}


class _HarnessGateway(MobileGatewayMixin):
    def __init__(self, bus):
        self._bus = bus
        self.session_active = True
        self._mobile_gateway_init()

    def _mobile_extension_bus(self):
        return self._bus

    def _mobile_authorize(self, *, token=None, **kwargs):
        if token is None:
            token = self._mobile_token_from_request()
        if self.session_active and token == TEST_SESSION:
            return {"user_id": "200", "device_id": "dev-ios-1", "platform": "ios"}
        return None

    def _mobile_enabled(self):
        return True

    def _mobile_pairing_token(self):
        return "cep-mobile-test-pairing-token"

    def _mobile_host(self):
        return "127.0.0.1"

    def _mobile_port(self):
        return 0

    def _mobile_proxy_rooms_enabled(self):
        return False

    def _mobile_load_persisted_state(self):
        pass

    def _mobile_save_persisted_state(self):
        pass


class CepMobileHubBridgeTests(unittest.IsolatedAsyncioTestCase):
    async def test_media_resolver_priority_fallback_and_unregister(self):
        bus = CompanionExtensionBus()
        calls: list[str] = []

        async def low_resolver(url: str):
            calls.append("low")
            return {"source_url": "https://cdn.example.test/low.mp4", "title": "Low"}

        async def high_resolver(url: str, *, context=None):
            calls.append(f"high:{(context or {}).get('session_id', '')}")
            return {
                "source_url": "https://cdn.example.test/1080p.m4s",
                "audio_source_url": "https://cdn.example.test/audio.m4s",
                "playback_mode": "dash",
                "title": "B站高清视频",
                "quality_label": "1080P",
            }

        tok_low = bus.register_media_resolver("fallback.video", resolve=low_resolver, priority=20)
        tok_high = bus.register_media_resolver(
            "video_watch.bili",
            resolve=high_resolver,
            can_handle=lambda u: "bilibili.com" in u or "b23.tv" in u,
            priority=80,
        )

        res = await bus.resolve_external_media("https://www.bilibili.com/video/BV1xx411c7mD", context={"session_id": "r1"})
        self.assertIsNotNone(res)
        self.assertEqual(res["provider_id"], "video_watch.bili")
        self.assertEqual(res["playback_mode"], "dash")
        self.assertEqual(calls, ["high:r1"])

        # Non-matching URL skips high_resolver and falls through to low_resolver
        calls.clear()
        res2 = await bus.resolve_external_media("https://media.example.test/clip.mp4")
        self.assertEqual(res2["provider_id"], "fallback.video")
        self.assertEqual(calls, ["low"])

        # Unregister restores clean empty state
        self.assertTrue(bus.unregister_media_resolver(tok_high))
        self.assertTrue(bus.unregister_media_resolver(tok_low))
        self.assertIsNone(await bus.resolve_external_media("https://www.bilibili.com/video/BV1xx411c7mD"))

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

    async def test_synchronous_media_resolver_does_not_block_event_loop(self):
        bus = CompanionExtensionBus()
        entered = threading.Event()
        release = threading.Event()

        def blocking_resolver(_url: str):
            entered.set()
            if not release.wait(timeout=2):
                raise TimeoutError("test resolver was not released")
            return {"source_url": "https://cdn.example.test/ok.mp4"}

        bus.register_media_resolver("sync.video", resolve=blocking_resolver)
        task = asyncio.create_task(bus.resolve_external_media("https://media.example.test/clip.mp4"))
        await asyncio.sleep(0)

        self.assertTrue(await asyncio.to_thread(entered.wait, timeout=1))
        self.assertFalse(task.done())
        release.set()
        result = await asyncio.wait_for(task, timeout=1)

        self.assertEqual(result["provider_id"], "sync.video")


    async def test_together_external_media_carries_room_identity_and_metadata(self):
        context = NS()
        bus = CompanionExtensionBus(context)
        received = []

        async def resolver(url, *, context):
            received.append((url, context))
            return {
                "source_url": "https://cdn.example.test/video.mp4",
                "source": "example",
                "category": "短片",
                "description": "示例视频",
                "tags": ["记录", ""],
            }

        media = TogetherMediaMethods()
        media.context = context
        bus.register_media_resolver("demo.video", resolve=resolver)
        result = await media._resolve_via_cep_media_resolver(
            "https://media.example.test/clip", room_id="r1", user_id="200",
        )

        self.assertEqual(received, [
            ("https://media.example.test/clip", {"session_id": "r1", "user_id": "200"}),
        ])
        self.assertEqual(
            (result.source, result.category, result.description, result.tags),
            ("example", "短片", "示例视频", ["记录"]),
        )

    async def _gateway_client(self, gateway):
        self.assertTrue(await gateway._start_mobile_server())
        self.addAsyncCleanup(gateway._stop_mobile_server)
        client = aiohttp.ClientSession(
            base_url=f"http://127.0.0.1:{gateway._mobile_server_bound_port}",
            timeout=aiohttp.ClientTimeout(total=5),
        )
        self.addAsyncCleanup(client.close)
        return client

    async def test_catalog_and_http_actions_use_gateway_authorization(self):
        bus = CompanionExtensionBus()
        gateway = _HarnessGateway(bus)
        client = await self._gateway_client(gateway)

        async def describe(payload, *, auth_ctx):
            if "title" not in payload:
                raise ValueError("需要标题")
            return {
                "title": payload["title"],
                "user_id": auth_ctx["user_id"],
                "device_id": auth_ctx["device_id"],
                "platform": auth_ctx["platform"],
            }

        token = bus.register_mobile_action("video", "preview", handler=describe, description="查看片段")
        bus.register_gateway_extension(
            "map", prefix="/map", http_handler=lambda *_: None,
            mobile_manifest={"display_name": "陪伴地图", "entry_path": "/map/", "ws_path": "//remote.test"},
        )
        bus.register_mobile_game_provider(
            "demo.game", NS(mobile_status=lambda: {}, mobile_create_room=lambda: {}), namespace="game",
        )

        async with client.get("/extensions") as response:
            self.assertEqual(response.status, 401)
        async with client.get("/extensions", headers=AUTH_HEADERS) as response:
            self.assertEqual(response.status, 200)
            catalog = (await response.json())["data"]
        self.assertEqual(catalog["actions"], {"video": [{"action": "preview", "description": "查看片段"}]})
        self.assertEqual(catalog["game_providers"], [{"provider_id": "demo.game", "namespace": "game"}])
        self.assertEqual(catalog["gateway_extensions"][0]["manifest"], {
            "display_name": "陪伴地图", "entry_path": "/map/",
        })

        route = "/ext/video/preview"
        async with client.post(route, params={"token": TEST_SESSION}, json={"title": "片段"}) as response:
            self.assertEqual(response.status, 401)
        async with client.post(route, headers=AUTH_HEADERS, json={"title": "片段"}) as response:
            self.assertEqual(response.status, 200)
            result = (await response.json())["data"]["result"]
        self.assertEqual(result, {
            "title": "片段", "user_id": "200", "device_id": "dev-ios-1", "platform": "ios",
        })

        async with client.post(route, headers=AUTH_HEADERS, json={}) as response:
            self.assertEqual(response.status, 400)
            self.assertEqual((await response.json())["code"], "invalid_argument")
        bus.unregister_mobile_action(token)
        async with client.post(route, headers=AUTH_HEADERS, json={"title": "片段"}) as response:
            self.assertEqual(response.status, 404)

    async def test_http_payload_limit_applies_to_chunked_and_fixed_bodies(self):
        bus = CompanionExtensionBus()
        gateway = _HarnessGateway(bus)
        client = await self._gateway_client(gateway)
        calls = []

        def echo(payload):
            calls.append(len(payload["text"]))
            return {}

        bus.register_mobile_action("demo", "echo", handler=echo)
        prefix, suffix = b'{"text":"', b'"}'
        size_at_limit = MOBILE_MAX_BODY_BYTES - len(prefix) - len(suffix)
        at_limit = prefix + b"x" * size_at_limit + suffix
        oversized = prefix + b"x" * (size_at_limit + 1) + suffix

        async def chunked():
            for offset in range(0, len(oversized), 8192):
                yield oversized[offset:offset + 8192]

        route = "/ext/demo/echo"
        async with client.post(route, headers=AUTH_HEADERS, data=at_limit) as response:
            self.assertEqual(response.status, 200)
        for invalid, status in ((oversized, 413), (chunked(), 413), (b"[]", 400), (b"{", 400)):
            async with client.post(route, headers=AUTH_HEADERS, data=invalid) as response:
                self.assertEqual(response.status, status)
        self.assertEqual(calls, [size_at_limit])

    async def test_blocking_action_times_out_while_gateway_remains_responsive(self):
        bus = CompanionExtensionBus()
        gateway = _HarnessGateway(bus)
        client = await self._gateway_client(gateway)
        entered = threading.Event()
        release = threading.Event()

        def blocking_action(payload):
            entered.set()
            release.wait(timeout=4)
            return {}

        bus.register_mobile_action("demo", "slow", handler=blocking_action, timeout_seconds=1)
        try:
            async def run_slow_action():
                async with client.post("/ext/demo/slow", headers=AUTH_HEADERS, json={}) as response:
                    return response.status, await response.json()

            task = asyncio.create_task(run_slow_action())
            self.assertTrue(await asyncio.to_thread(entered.wait, 1.5))
            async with client.get("/extensions", headers=AUTH_HEADERS) as response:
                self.assertEqual(response.status, 200)
            self.assertFalse(task.done())
            status, body = await task
            self.assertEqual((status, body["code"]), (504, "extension_action_timeout"))
        finally:
            release.set()

    async def test_websocket_action_push_and_session_revocation(self):
        controller = NS(context=NS(), _terminated=False)
        api = UnifiedCompanionExtensionAPI(controller, claim=True)
        gateway = _HarnessGateway(api.extension_bus)
        controller.native_extensions = NS(active_service=lambda name: gateway if name == "reality" else None)
        client = await self._gateway_client(gateway)
        calls = []

        def action(payload, *, auth_ctx):
            calls.append(payload)
            return {
                "platform": auth_ctx["platform"],
                "pushed": api.push_mobile_event(auth_ctx["user_id"], "video", "ready", {"title": "片段"}),
            }

        api.register_mobile_action("video", "preview", handler=action)
        request = {
            "type": "ext_action", "request_id": "req-1", "namespace": "video", "action": "preview",
            "data": {"title": "片段"},
        }
        async with client.ws_connect("/events/ws", params={"token": TEST_SESSION}) as socket:
            self.assertEqual((await socket.receive_json(timeout=2))["type"], "hello")
            await socket.send_json(request)
            messages = [await socket.receive_json(timeout=2) for _ in range(2)]
            indexed = {message["type"]: message for message in messages}
            self.assertEqual(indexed["ext.video.ready"]["data"], {"title": "片段"})
            result = indexed["ext_action_result"]
            self.assertEqual(result["request_id"], "req-1")
            self.assertEqual(result["data"], {"platform": "ios", "pushed": 1})

            gateway.session_active = False
            await socket.send_json(request)
            self.assertEqual((await socket.receive_json(timeout=2))["code"], "unauthorized")
        self.assertEqual(calls, [{"title": "片段"}])

    async def test_websocket_rejects_frames_larger_than_64_kib(self):
        bus = CompanionExtensionBus()
        gateway = _HarnessGateway(bus)
        client = await self._gateway_client(gateway)
        calls = []

        def record(payload):
            calls.append(payload)
            return {}

        bus.register_mobile_action("demo", "record", handler=record)
        async with client.ws_connect("/events/ws", headers=AUTH_HEADERS) as socket:
            self.assertEqual((await socket.receive_json(timeout=2))["type"], "hello")
            await socket.send_str(json.dumps({
                "type": "ext_action", "namespace": "demo", "action": "record",
                "data": {"text": "x" * 65536},
            }))
            message = await socket.receive(timeout=2)
            self.assertEqual((message.type, message.data), (aiohttp.WSMsgType.CLOSE, 1009))
        self.assertEqual(calls, [])

    def test_capabilities_and_namespaced_mobile_event_push_guard(self):
        pushed: list[tuple[str, str, dict]] = []
        reality = NS(_mobile_broadcast_event=lambda uid, ev, data: (pushed.append((uid, ev, data)) or 1))
        controller = NS(
            _terminated=False,
            context=NS(),
            native_extensions=NS(active_service=lambda name: reality if name == "reality" else None),
        )
        api = UnifiedCompanionExtensionAPI(controller, claim=True)
        caps = api.capabilities()
        self.assertEqual(caps["cep_protocol_version"], CEP_PROTOCOL_VERSION)
        self.assertIn("cep.v1", caps["supported_cep_versions"])
        for primitive in ("media_resolvers", "mobile_actions", "mobile_extension_catalog", "mobile_event_push"):
            self.assertIn(primitive, caps["cep_primitives"])

        # Unregistered namespace cannot push events (spoofing guard)
        self.assertEqual(api.push_mobile_event("200", "video", "ready", {"k": 1}), 0)
        self.assertEqual(pushed, [])

        # Registered namespace pushes strictly under ext.<ns>.<event>
        tok = api.register_gateway_extension("video", prefix="/video", http_handler=lambda *a: None)
        self.assertEqual(api.push_mobile_event("200", "video", "media_suggested", {"title": "Cat"}), 1)
        self.assertEqual(pushed, [("200", "ext.video.media_suggested", {"title": "Cat"})])

        api.unregister_gateway_extension(tok)
        self.assertEqual(api.push_mobile_event("200", "video", "media_suggested", {"title": "Cat"}), 0)

        media = api.register_media_resolver("demo.video", namespace="video", resolve=lambda url: None)
        self.assertEqual(api.push_mobile_event("200", "video", "ready", {}), 1)
        api.unregister_media_resolver(media)
        self.assertEqual(api.push_mobile_event("200", "video", "ready", {}), 0)


if __name__ == "__main__":
    unittest.main()
