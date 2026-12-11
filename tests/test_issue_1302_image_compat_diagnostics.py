"""Offline tests for symmetric proxy forwarding and extra OpenAI-compatible gateway shapes (Refs #1302)."""

from __future__ import annotations

import base64
import json
import unittest
from unittest import mock

from astrbot_host.native_extensions.image_native import output_routing
from astrbot_host.native_extensions.image_native.output_routing import (
    OnlineImageBackend,
    _decode_openai_image_b64,
    _extract_openai_compatible_entries,
    _parse_json_or_sse_payload,
)
from astrbot_host.native_extensions.image_native.types import (
    ImageInvocation,
    NativeImageError,
)
from tests.test_r1_image_protocol import (
    DOWNLOADED_BYTES,
    PNG_BYTES,
    _Content,
    _RecordingForm,
    download_reply,
    endpoint,
    reference,
)


class _HeaderFakeResponse:
    def __init__(self, payload: bytes = b"", status: int = 200, headers=None):
        self.status = status
        self.payload = payload
        self.headers = dict(headers or {})
        self.content = _Content(payload)

    async def read(self):
        return self.payload


class _RequestCall:
    def __init__(self, response):
        self.response = response

    async def __aenter__(self):
        return self.response

    async def __aexit__(self, *exc_info):
        return False


class _RecordingHTTP:
    def __init__(self):
        self.calls = []
        self.replies = {}

    def reply(self, method: str, fn):
        self.replies[method.upper()] = fn

    def session(self, *, timeout=None, trust_env=None):
        return _RecordingSession(self)

    def _respond(self, method: str, url: str, kwargs: dict):
        self.calls.append({"method": method.upper(), "url": url, "kwargs": kwargs})
        fn = self.replies.get(method.upper())
        if fn is None:
            raise AssertionError(f"unexpected {method} {url}")
        return fn(url, kwargs)


class _RecordingSession:
    def __init__(self, http: _RecordingHTTP):
        self.http = http

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc_info):
        return False

    def post(self, url, **kwargs):
        return _RequestCall(self.http._respond("POST", url, kwargs))

    def get(self, url, **kwargs):
        return _RequestCall(self.http._respond("GET", url, kwargs))

    def delete(self, url, **kwargs):
        return _RequestCall(self.http._respond("DELETE", url, kwargs))


def _invocation(prompt="draw a bright landscape", operation="generate"):
    return ImageInvocation("scope-1", "req-1", "inv-1", "origin-1", operation, prompt)


class UnpaddedB64AndSsePayloadTests(unittest.TestCase):
    def test_decodes_unpadded_base64_and_rejects_empty_or_corrupt(self):
        sample = b"hello-img"
        unpadded = base64.b64encode(sample).decode("ascii").rstrip("=")
        self.assertEqual(_decode_openai_image_b64(unpadded), sample)

        for bad in ("", "   ", "not!valid!base64", "data:image/png;utf8,abc", 12345):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                _decode_openai_image_b64(bad)

    def test_parse_json_or_sse_payload_handles_json_and_sse_frames(self):
        self.assertEqual(_parse_json_or_sse_payload(b'{"data": []}'), {"data": []})
        sse = (
            b'event: progress\ndata: {"status": "running"}\n\n'
            b'data: {"data": [{"b64": "YWJj"}]}\n\n'
            b"data: [DONE]\n"
        )
        self.assertEqual(_parse_json_or_sse_payload(sse), {"data": [{"b64": "YWJj"}]})
        with self.assertRaises(ValueError):
            _parse_json_or_sse_payload(b"<html>502</html>")


class StatelessResponseExtractorTests(unittest.TestCase):
    def test_extracts_standard_and_extra_gateway_shapes(self):
        b64 = base64.b64encode(PNG_BYTES).decode("ascii")
        cases = [
            ({"data": [{"b64_json": b64}]}, [{"b64_json": b64}]),
            ({"data": [{"url": "https://cdn.example.test/a.png"}]}, [{"url": "https://cdn.example.test/a.png"}]),
            ({"data": [{"b64": b64}]}, [{"b64_json": b64}]),
            ({"data": [{"image_base64": b64}]}, [{"b64_json": b64}]),
            ({"data": [{"base64": b64}]}, [{"b64_json": b64}]),
            ({"data": [{"url": f"data:image/png;base64,{b64}"}]}, [{"b64_json": f"data:image/png;base64,{b64}"}]),
            ({"data": [{"image_url": {"url": "https://cdn.example.test/nested.png"}}]}, [{"url": "https://cdn.example.test/nested.png"}]),
            ({"images": [{"b64": b64}]}, [{"b64_json": b64}]),
            ({"images": ["https://cdn.example.test/b.png"]}, [{"url": "https://cdn.example.test/b.png"}]),
            ({"output": {"data": [{"image_base64": b64}]}}, [{"b64_json": b64}]),
            ({"output": {"images": [{"url": "https://cdn.example.test/c.png"}]}}, [{"url": "https://cdn.example.test/c.png"}]),
            ({"output": [{"type": "image_generation_call", "result": b64}]}, [{"b64_json": b64}]),
            ({"results": [{"image_base64": b64}]}, [{"b64_json": b64}]),
        ]
        for payload, expected in cases:
            with self.subTest(keys=list(payload.keys())):
                self.assertEqual(_extract_openai_compatible_entries(payload), expected)


class SymmetricProxyAndExtraShapesBackendTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.http = _RecordingHTTP()
        p1 = mock.patch.object(output_routing.aiohttp, "ClientSession", self.http.session)
        p2 = mock.patch.object(output_routing.aiohttp, "FormData", _RecordingForm)
        p1.start()
        p2.start()
        self.addCleanup(p2.stop)
        self.addCleanup(p1.stop)

    async def _run(self, config, *, network=None, operation="generate", references=()):
        backend = OnlineImageBackend(config, network=network)
        return await backend.execute(_invocation(operation=operation), tuple(references), lambda: None)

    async def test_images_container_with_wrapped_data_uri_decodes_cleanly(self):
        raw_b64 = base64.b64encode(PNG_BYTES).decode("ascii")
        wrapped = "data:image/png;base64," + raw_b64[:12] + "\n" + raw_b64[12:]
        self.http.reply(
            "POST",
            lambda _u, _kw: _HeaderFakeResponse(
                json.dumps({"images": [{"image_base64": wrapped}]}).encode("utf-8"),
                headers={"Content-Type": "application/json; charset=utf-8"},
            ),
        )
        result = await self._run(endpoint(base_url="https://relay.example.test/v1"))
        self.assertEqual(result.images, (PNG_BYTES,))

    async def test_sse_final_frame_payload_decodes_cleanly(self):
        raw_b64 = base64.b64encode(PNG_BYTES).decode("ascii")
        sse = (
            "event: progress\ndata: {\"status\":\"running\"}\n\n"
            f"data: {json.dumps({'data': [{'b64': raw_b64}]})}\n\n"
            "data: [DONE]\n"
        ).encode("utf-8")
        self.http.reply(
            "POST",
            lambda _u, _kw: _HeaderFakeResponse(sse, headers={"Content-Type": "text/event-stream"}),
        )
        result = await self._run(endpoint(base_url="https://relay.example.test/v1"))
        self.assertEqual(result.images, (PNG_BYTES,))

    async def test_proxy_options_apply_symmetrically_to_post_and_download(self):
        self.http.reply(
            "POST",
            lambda _u, _kw: _HeaderFakeResponse(
                json.dumps({"data": [{"url": "https://cdn.example.test/out.png"}]}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
            ),
        )
        self.http.reply("GET", lambda _u, _kw: download_reply(DOWNLOADED_BYTES))
        proxy = "http://127.0.0.1:7897"
        result = await self._run(
            endpoint(base_url="https://relay.example.test/v1"),
            network={"download_proxy": proxy, "use_environment_proxy": False},
        )
        self.assertEqual(result.images, (DOWNLOADED_BYTES,))
        self.assertEqual(len(self.http.calls), 2)
        self.assertEqual(self.http.calls[0]["method"], "POST")
        self.assertEqual(self.http.calls[0]["kwargs"].get("proxy"), proxy)
        self.assertEqual(self.http.calls[1]["method"], "GET")
        self.assertEqual(self.http.calls[1]["kwargs"].get("proxy"), proxy)

    async def test_proxy_options_apply_to_xai_upload_and_release(self):
        raw_b64 = base64.b64encode(PNG_BYTES).decode("ascii")

        def handle_post(url, _kw):
            if url.endswith("/files"):
                return _HeaderFakeResponse(json.dumps({"id": "file_abc123"}).encode("utf-8"))
            return _HeaderFakeResponse(json.dumps({"data": [{"b64_json": raw_b64}]}).encode("utf-8"))

        self.http.reply("POST", handle_post)
        self.http.reply("DELETE", lambda _u, _kw: _HeaderFakeResponse(b"{}"))
        cfg = endpoint(
            id="xai-1",
            platform="xai",
            model="grok-imagine-image",
            base_url="https://api.x.ai/v1",
            max_reference_images=5,
        )
        proxy = "http://127.0.0.1:7897"
        result = await self._run(
            cfg,
            network={"download_proxy": proxy, "use_environment_proxy": False},
            operation="edit",
            references=[reference()],
        )
        self.assertEqual(result.images, (PNG_BYTES,))
        methods = [c["method"] for c in self.http.calls]
        self.assertEqual(methods, ["POST", "POST", "DELETE"])
        for call in self.http.calls:
            self.assertEqual(call["kwargs"].get("proxy"), proxy)

    async def test_preserves_upstream_unconfirmed_reason_classification(self):
        cases = [
            ({"data": [123]}, "image_entry_invalid"),
            ({"data": [{"revised_prompt": "only"}]}, "image_entry_missing_data"),
            ({"status": "ok"}, "image_entries_missing"),
        ]
        for body, expected_reason in cases:
            with self.subTest(reason=expected_reason):
                self.http.reply(
                    "POST",
                    lambda _u, _kw, b=body: _HeaderFakeResponse(
                        json.dumps(b).encode("utf-8"),
                        headers={"Content-Type": "application/json"},
                    ),
                )
                with self.assertRaises(NativeImageError) as raised:
                    await self._run(endpoint(base_url="https://relay.example.test/v1"))
                self.assertEqual(raised.exception.diagnostics[0]["reason"], expected_reason)


if __name__ == "__main__":
    unittest.main()
