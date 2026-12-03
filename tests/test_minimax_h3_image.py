"""Offline H3 contracts through the native image.generate tool."""

import asyncio
import base64
import json
from pathlib import Path

from astrbot_host.native_extensions.image_native.adapter import NativeImageProvider
from astrbot_host.native_extensions.image_native.output_routing import OutputRoutingBackend
from astrbot_host.native_extensions.image_native.owner import NativeImageOwner
from companion_v2.execution.models import digest
from tests.test_conversation_images import image_bytes
from tests.test_r1_image_round1fix import request
from tests.test_r2_image_error_semantics import FakeHttpCase, FakeResponse, endpoint, route_settings


class MiniMaxH3Tests(FakeHttpCase):
    def setUp(self):
        super().setUp()
        self.setUpTemporary()
        self.root = Path(self.temporary.name)

    def provider(self, name, *, platform="minimax", model="MiniMax-H3-Image", **options):
        primary = endpoint(platform=platform, model=model, **options)
        config = route_settings([primary, endpoint("backup")], {"generate": ["online:primary", "online:backup"]})
        backend = OutputRoutingBackend(config, self.root)
        provider = NativeImageProvider(NativeImageOwner(self.root / name, backend))
        self.addAsyncCleanup(provider.close)
        return provider

    async def generate(self, provider, **arguments):
        document = request(provider)
        document["arguments"].update(arguments)
        document["arguments_hash"] = digest(document["arguments"])
        return await provider.execute(document, before_dispatch=lambda: None)

    async def test_generate_and_store_image_in_both_regions(self):
        data = image_bytes("green")
        cases = [
            ("MiniMax-H3-Image", "https://api.minimax.io", "https://api.minimax.io/v1/images/generations",
             {"b64_json": base64.b64encode(data).decode()}, 300, {}),
            ("MiniMax-H3-Image-Highspeed", "https://api.minimax.cn/v1/image_generation?group=1",
             "https://api.minimax.cn/v1/images/generations?group=1", {"url": "https://images.example.test/one"},
             900, {"aspect_ratio": "16:9"}),
        ]
        for model, base, url, entry, timeout, args in cases:
            with self.subTest(model=model):
                provider = self.provider(model, model=model, platform="auto", base_url=base, timeout_seconds=timeout)
                if "url" in entry:
                    self.http.reply(entry["url"], FakeResponse(data))
                entries = [dict(entry, size="1024x1024", revised_prompt="A painted cup")]
                if "url" in entry:
                    entries.insert(0, {"error": {"code": "1000", "message": "generation failed"}})
                payload = {"data": entries, "output_format": "png", "usage": {"generated_images": 1}}
                self.http.reply(url, FakeResponse(json.dumps(payload).encode()))
                result = await self.generate(provider, **args)
                self.assertEqual(result["state"], "succeeded")
                self.assertTrue(result["artifacts"])
                call = self.http.posts()[-1]
                self.assertEqual(call["url"], url)
                size = {"aspect_ratio": "16:9", "area": "1K"} if args else {"size": "1024x1024"}
                self.assertEqual(call["kwargs"]["json"], {
                    "model": model, "prompt": "A blue cup on a white table.", "n": 1, "response_format": "b64_json", **size,
                })
                self.assertFalse(call["kwargs"]["allow_redirects"])
                self.assertEqual(self.http.sessions[-1]["timeout"].total, max(600, timeout))
                self.assertEqual(provider.task_timeout_seconds(), max(600, timeout))
        self.assertEqual(len(self.http.posts()), 2)

    async def test_errors_never_resubmit_to_the_next_endpoint(self):
        url = "https://api.minimax.io/v1/images/generations"
        item_error = {"code": "1027", "message": "output image failed content safety check"}
        cases = [
            ("item", 200, {"data": [{"error": item_error}]}, "failed"),
            ("refused", 422, {"type": "error", "error": {"type": "unprocessable_entity_error",
                                                       "message": "input content failed safety check (1026)"}}, "failed"),
            ("throttled", 429, {"type": "error", "error": {"type": "rate_limit_error", "message": "rate limited"}}, "failed"),
            ("ambiguous", 500, {"type": "error", "error": {"type": "server_error", "message": "generation failed"}}, "unknown"),
            ("disconnected", 0, {}, "unknown"),
        ]
        for name, status, payload, expected in cases:
            with self.subTest(name=name):
                self.http.calls.clear()
                self.http.reply(url, FakeResponse(json.dumps(payload).encode(), status) if status else asyncio.TimeoutError())
                provider = self.provider(name, base_url=url)
                result = await self.generate(provider)
                self.assertEqual(result["state"], expected)
                self.assertEqual([call["url"] for call in self.http.posts()], [url])
