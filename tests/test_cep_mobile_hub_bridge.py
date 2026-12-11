"""Tests for CEP v1 media resolver registry, capability discovery, and namespaced mobile WS push."""

from __future__ import annotations

import asyncio
import threading
from types import SimpleNamespace as NS
import unittest

from astrbot_host.extension_bus import CompanionExtensionBus
from astrbot_host.integration_registry import UnifiedCompanionExtensionAPI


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
        self.assertEqual(caps["cep_protocol_version"], "cep.v1")
        self.assertIn("media_resolvers", caps["cep_primitives"])
        self.assertIn("mobile_event_push", caps["cep_primitives"])

        # Unregistered namespace cannot push events (spoofing guard)
        self.assertEqual(api.push_mobile_event("200", "video", "ready", {"k": 1}), 0)
        self.assertEqual(pushed, [])

        # Registered namespace pushes strictly under ext.<ns>.<event>
        tok = api.register_gateway_extension("video", prefix="/video", http_handler=lambda *a: None)
        self.assertEqual(api.push_mobile_event("200", "video", "media_suggested", {"title": "Cat"}), 1)
        self.assertEqual(pushed, [("200", "ext.video.media_suggested", {"title": "Cat"})])

        api.unregister_gateway_extension(tok)
        self.assertEqual(api.push_mobile_event("200", "video", "media_suggested", {"title": "Cat"}), 0)


if __name__ == "__main__":
    unittest.main()
