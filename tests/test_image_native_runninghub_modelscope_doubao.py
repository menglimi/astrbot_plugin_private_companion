"""Tests for ComfyUI /view SSRF-safe redirects, ModelScope async polling, and Doubao Seedream Ark JSON."""
from __future__ import annotations

import base64
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest import mock

import aiohttp

from astrbot_host.native_extensions.image_native import comfyui_service, output_routing
from astrbot_host.native_extensions.image_native.comfyui_service import (
    ComfyDownloadError,
    ComfyUIService,
    validate_comfyui_redirect,
)
from astrbot_host.native_extensions.image_native.extension import ImageExtensionAPI
from astrbot_host.native_extensions.image_native.image_native_client import NativeClient
from astrbot_host.native_extensions.image_native.image_preparation_task import PreparationError
from astrbot_host.native_extensions.image_native.output_routing import (
    OnlineImageBackend,
    Rejected,
    effective_platform,
    modelscope_task_url,
    operation_url,
)
from astrbot_host.native_extensions.image_native.types import ImageInvocation, NativeImageError, ReferenceImage
from companion_v2.product import PRODUCT_VERSION


PNG_BYTES = b"\x89PNG\r\n\x1a\n-synthetic-png-bytes"
JPEG_BYTES = b"\xff\xd8\xff\xe0-synthetic-jpeg-bytes"
WEBP_BYTES = b"RIFF\x10\x00\x00\x00WEBP-synthetic-webp-bytes"


class _Content:
    def __init__(self, payload: bytes):
        self.payload = payload

    async def iter_chunked(self, size: int):
        for index in range(0, len(self.payload), size):
            yield self.payload[index:index + size]


class _FakeResponse:
    def __init__(self, payload: bytes = b"", status: int = 200, headers: dict | None = None):
        self.status = status
        self.payload = payload
        self.headers = dict(headers or {})
        self.content = _Content(payload)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc_info):
        return False


class _RecordingSession:
    def __init__(self, router, *, headers=None, timeout=None, trust_env=None, cookie_jar=None):
        self.router = router
        self.headers = dict(headers or {})
        self.timeout = timeout
        self.trust_env = trust_env
        self.cookie_jar = cookie_jar
        self.closed = False

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc_info):
        await self.close()
        return False

    async def close(self):
        self.closed = True

    def get(self, url, **kwargs):
        return self.router.handle("GET", url, self, kwargs)

    def post(self, url, **kwargs):
        return self.router.handle("POST", url, self, kwargs)


class _SessionRouter:
    def __init__(self, responder):
        self.responder = responder
        self.sessions: list[_RecordingSession] = []
        self.calls: list[dict] = []

    def create(self, *, headers=None, timeout=None, trust_env=None, cookie_jar=None):
        session = _RecordingSession(
            self,
            headers=headers,
            timeout=timeout,
            trust_env=trust_env,
            cookie_jar=cookie_jar,
        )
        self.sessions.append(session)
        return session

    def handle(self, method: str, url: str, session: _RecordingSession, kwargs: dict):
        merged_headers = dict(session.headers)
        if kwargs.get("headers"):
            merged_headers.update(kwargs["headers"])
        record = {
            "method": method,
            "url": url,
            "session_headers": dict(session.headers),
            "effective_headers": merged_headers,
            "cookie_jar": session.cookie_jar,
            "kwargs": kwargs,
        }
        self.calls.append(record)
        return self.responder(method, url, record)


class _ForbiddenFormData:
    def __init__(self, *args, **kwargs):
        raise AssertionError("Doubao Seedream must send JSON, never multipart FormData")


class ComfyUIRedirectAndSSRFTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    async def test_runninghub_302_cdn_redirect_succeeds_and_strips_auth_cross_origin(self):
        routes = {
            "https://api.runninghub.example.test/view?filename=a.png&subfolder=&type=output": _FakeResponse(
                status=302,
                headers={"Location": "https://cdn-1.example.test/hop1/a.png"},
            ),
            "https://cdn-1.example.test/hop1/a.png": _FakeResponse(
                status=307,
                headers={"Location": "https://oss.example.test/bucket/a.png?sig=abc"},
            ),
            "https://oss.example.test/bucket/a.png?sig=abc": _FakeResponse(PNG_BYTES, status=200),
        }
        router = _SessionRouter(lambda _m, url, _rec: routes[url])
        service = ComfyUIService(
            {"base_url": "https://api.runninghub.example.test", "api_key": "rh-secret-key"},
            self.root,
        )
        with mock.patch.object(aiohttp, "ClientSession", router.create):
            try:
                saved = await service.download(
                    "https://api.runninghub.example.test/view?filename=a.png&subfolder=&type=output"
                )
            finally:
                await service.close()

        self.assertTrue(Path(saved).exists())
        self.assertEqual(Path(saved).read_bytes(), PNG_BYTES)
        self.assertEqual(len(router.calls), 3)
        # Hop 0 is same-origin: carries Authorization header.
        self.assertEqual(router.calls[0]["effective_headers"].get("Authorization"), "Bearer rh-secret-key")
        # Hops 1 & 2 crossed origin: Authorization must be stripped and DummyCookieJar used.
        for call in router.calls[1:]:
            self.assertNotIn("Authorization", call["effective_headers"])
            self.assertIsInstance(call["cookie_jar"], aiohttp.DummyCookieJar)

    async def test_native_client_download_comfy_follows_302_and_strips_auth(self):
        routes = {
            "https://api.runninghub.example.test/view?filename=out.png": _FakeResponse(
                status=302,
                headers={"Location": "https://oss.example.test/signed/out.png"},
            ),
            "https://oss.example.test/signed/out.png": _FakeResponse(PNG_BYTES, status=200),
        }
        router = _SessionRouter(lambda _m, url, _rec: routes[url])
        client = NativeClient(
            "comfyui",
            {"base_url": "https://api.runninghub.example.test", "api_key": "rh-secret-key"},
            self.root,
        )
        with mock.patch.object(aiohttp, "ClientSession", router.create):
            try:
                raw = await client.download_comfy("https://api.runninghub.example.test/view?filename=out.png")
            finally:
                await client.close()

        self.assertEqual(raw, PNG_BYTES)
        self.assertEqual(router.calls[0]["effective_headers"].get("Authorization"), "Bearer rh-secret-key")
        self.assertNotIn("Authorization", router.calls[1]["effective_headers"])

    async def test_cross_origin_redirect_never_reattaches_auth_if_bounced_back(self):
        routes = {
            "https://api.runninghub.example.test/view?filename=a.png": _FakeResponse(
                status=302,
                headers={"Location": "https://cdn.example.test/bounce"},
            ),
            "https://cdn.example.test/bounce": _FakeResponse(
                status=302,
                headers={"Location": "https://api.runninghub.example.test/public/a.png"},
            ),
            "https://api.runninghub.example.test/public/a.png": _FakeResponse(PNG_BYTES, status=200),
        }
        router = _SessionRouter(lambda _m, url, _rec: routes[url])
        service = ComfyUIService(
            {"base_url": "https://api.runninghub.example.test", "api_key": "rh-secret-key"},
            self.root,
        )
        with mock.patch.object(aiohttp, "ClientSession", router.create):
            try:
                await service.download("https://api.runninghub.example.test/view?filename=a.png")
            finally:
                await service.close()

        self.assertEqual(router.calls[0]["effective_headers"].get("Authorization"), "Bearer rh-secret-key")
        self.assertNotIn("Authorization", router.calls[1]["effective_headers"])
        self.assertNotIn("Authorization", router.calls[2]["effective_headers"])

    async def test_same_origin_relative_redirect_keeps_auth(self):
        routes = {
            "https://api.runninghub.example.test/view?filename=a.png": _FakeResponse(
                status=302,
                headers={"Location": "/files/a.png"},
            ),
            "https://api.runninghub.example.test/files/a.png": _FakeResponse(PNG_BYTES, status=200),
        }
        router = _SessionRouter(lambda _m, url, _rec: routes[url])
        service = ComfyUIService(
            {"base_url": "https://api.runninghub.example.test", "api_key": "rh-secret-key"},
            self.root,
        )
        with mock.patch.object(aiohttp, "ClientSession", router.create):
            try:
                await service.download("https://api.runninghub.example.test/view?filename=a.png")
            finally:
                await service.close()

        self.assertEqual(router.calls[0]["effective_headers"].get("Authorization"), "Bearer rh-secret-key")
        self.assertEqual(router.calls[1]["effective_headers"].get("Authorization"), "Bearer rh-secret-key")

    async def test_redirect_exceeding_max_3_hops_is_rejected(self):
        routes = {
            "https://api.runninghub.example.test/view?filename=a.png": _FakeResponse(
                status=302, headers={"Location": "https://cdn.example.test/1"}
            ),
            "https://cdn.example.test/1": _FakeResponse(
                status=302, headers={"Location": "https://cdn.example.test/2"}
            ),
            "https://cdn.example.test/2": _FakeResponse(
                status=302, headers={"Location": "https://cdn.example.test/3"}
            ),
            "https://cdn.example.test/3": _FakeResponse(
                status=302, headers={"Location": "https://cdn.example.test/4"}
            ),
        }
        router = _SessionRouter(lambda _m, url, _rec: routes[url])
        service = ComfyUIService({"base_url": "https://api.runninghub.example.test"}, self.root)
        with mock.patch.object(aiohttp, "ClientSession", router.create):
            try:
                with self.assertRaises(ComfyDownloadError) as caught:
                    await service.download("https://api.runninghub.example.test/view?filename=a.png")
            finally:
                await service.close()

        self.assertEqual(caught.exception.code, "output_redirect_limit")
        self.assertEqual(len(router.calls), 4)

    async def test_ssrf_blocks_metadata_and_private_targets_on_public_comfyui(self):
        blocked_targets = (
            "https://169.254.169.254/latest/meta-data/",
            "http://169.254.169.254/latest/meta-data/",
            "https://[::ffff:169.254.169.254]/latest/meta-data/",
            "https://100.100.100.200/latest/meta-data/",
            "https://metadata.google.internal/computeMetadata/v1/",
            "https://[fd00:ec2::254]/latest/meta-data/",
            "https://127.0.0.1:6185/api/config",
            "https://localhost:6185/api/config",
            "https://[::1]:6185/api/config",
            "https://[::ffff:127.0.0.1]/secret",
            "https://10.0.0.5/internal.png",
            "https://172.16.0.10/internal.png",
            "https://192.168.1.10/internal.png",
            "http://cdn.example.test/downgrade.png",
            "file:///etc/passwd",
            "https://user:pass@cdn.example.test/a.png",
        )
        for target in blocked_targets:
            with self.subTest(target=target):
                router = _SessionRouter(
                    lambda _m, _u, _rec, loc=target: _FakeResponse(status=302, headers={"Location": loc})
                )
                client = NativeClient("comfyui", {"base_url": "https://api.runninghub.example.test"}, self.root)
                with mock.patch.object(aiohttp, "ClientSession", router.create):
                    try:
                        with self.assertRaises(PreparationError) as caught:
                            await client.download_comfy("https://api.runninghub.example.test/view?filename=a.png")
                    finally:
                        await client.close()
                self.assertEqual(caught.exception.code, "output_redirect_blocked")
                self.assertEqual(len(router.calls), 1)

    def test_local_and_lan_comfyui_redirect_policy_blocks_metadata_and_lan_loopback_pivot(self):
        # Local loopback ComfyUI can redirect to loopback or LAN storage, but NEVER metadata.
        next_url, cross = validate_comfyui_redirect(
            "http://127.0.0.1:8188/view?filename=a.png",
            "http://127.0.0.1:9000/bucket/a.png",
            "http://127.0.0.1:8188",
        )
        self.assertEqual(next_url, "http://127.0.0.1:9000/bucket/a.png")
        self.assertTrue(cross)

        for metadata in (
            "http://169.254.169.254/latest/meta-data/",
            "http://[::ffff:169.254.169.254]/",
            "http://100.100.100.200/latest/meta-data/",
            "http://metadata.google.internal/",
        ):
            with self.assertRaises(ValueError):
                validate_comfyui_redirect(
                    "http://127.0.0.1:8188/view?filename=a.png",
                    metadata,
                    "http://127.0.0.1:8188",
                )

        # LAN ComfyUI can redirect to LAN MinIO or public HTTPS CDN, but cannot pivot to host loopback.
        lan_next, lan_cross = validate_comfyui_redirect(
            "http://192.168.1.50:8188/view?filename=a.png",
            "http://192.168.1.50:9000/bucket/a.png",
            "http://192.168.1.50:8188",
        )
        self.assertEqual(lan_next, "http://192.168.1.50:9000/bucket/a.png")
        self.assertTrue(lan_cross)

        with self.assertRaises(ValueError):
            validate_comfyui_redirect(
                "http://192.168.1.50:8188/view?filename=a.png",
                "http://127.0.0.1:6185/api/secret",
                "http://192.168.1.50:8188",
            )

    async def test_download_http_error_distinguishes_generation_succeeded_vs_download_failed(self):
        router = _SessionRouter(lambda _m, _u, _rec: _FakeResponse(b"not found", status=404))
        service = ComfyUIService({"base_url": "https://api.runninghub.example.test"}, self.root)
        with mock.patch.object(aiohttp, "ClientSession", router.create):
            try:
                with self.assertRaises(ComfyDownloadError) as caught:
                    await service.download("https://api.runninghub.example.test/view?filename=a.png")
            finally:
                await service.close()
        self.assertEqual(caught.exception.code, "output_http_error")
        self.assertIn("图片已生成但下载失败", str(caught.exception))
        self.assertIn("404", str(caught.exception))


class ModelScopeProtocolTests(unittest.IsolatedAsyncioTestCase):
    def endpoint(self, **overrides):
        value = {
            "id": "ms-1",
            "name": "魔搭",
            "enabled": True,
            "platform": "modelscope",
            "model": "Qwen/Qwen-Image",
            "width": 1024,
            "height": 1024,
            "size_label": "1024x1024",
            "quality": "",
            "response_format": "",
            "max_reference_images": 4,
            "base_url": "https://api-inference.modelscope.cn/v1",
            "api_key": "ms-token",
            "timeout_seconds": 30,
            "poll_interval_seconds": 2,
            "ratio": "",
            "custom_headers": {},
        }
        value.update(overrides)
        return value

    def test_modelscope_url_and_platform_detection(self):
        self.assertEqual(
            modelscope_task_url("https://api-inference.modelscope.cn/v1/images/generations", "task-42"),
            "https://api-inference.modelscope.cn/v1/tasks/task-42",
        )
        self.assertEqual(
            effective_platform({"platform": "openai", "base_url": "https://api-inference.modelscope.cn/v1"}),
            "modelscope",
        )
        self.assertEqual(
            effective_platform({"platform": "auto", "base_url": "https://api-inference.modelscope.cn/v1"}),
            "modelscope",
        )

    async def test_modelscope_poll_headers_use_image_generation_and_omit_async_header(self):
        polls = [
            {"task_status": "PENDING"},
            {"task_status": "SUCCEED", "output_images": ["https://oss.example.test/ms.png"]},
        ]

        def responder(method, url, _rec):
            if method == "POST":
                return _FakeResponse(json.dumps({"task_id": "ms-task-9"}).encode())
            if url.endswith("/tasks/ms-task-9"):
                return _FakeResponse(json.dumps(polls.pop(0)).encode())
            return _FakeResponse(PNG_BYTES)

        router = _SessionRouter(responder)
        sleep = mock.AsyncMock()
        with mock.patch.object(output_routing.aiohttp, "ClientSession", router.create), \
             mock.patch.object(output_routing.asyncio, "sleep", new=sleep):
            backend = OnlineImageBackend(self.endpoint())
            invocation = ImageInvocation("s", "r", "i", "o", "generate", "sunrise", negative_prompt="blurry")
            result = await backend.execute(invocation, (), mock.AsyncMock())

        self.assertEqual(result.images, (PNG_BYTES,))
        self.assertEqual(result.receipt["task_id"], "ms-task-9")
        self.assertEqual(result.receipt["task_status"], "SUCCEED")
        post_call = router.calls[0]
        self.assertEqual(post_call["url"], "https://api-inference.modelscope.cn/v1/images/generations")
        self.assertEqual(post_call["effective_headers"]["X-ModelScope-Async-Mode"], "true")
        self.assertEqual(post_call["kwargs"]["json"]["negative_prompt"], "blurry")
        poll_call = router.calls[1]
        self.assertEqual(poll_call["url"], "https://api-inference.modelscope.cn/v1/tasks/ms-task-9")
        self.assertEqual(poll_call["effective_headers"]["X-ModelScope-Task-Type"], "image_generation")
        self.assertNotIn("X-ModelScope-Async-Mode", poll_call["effective_headers"])
        sleep.assert_awaited_once_with(2)

    async def test_modelscope_sync_output_images_reply_works_without_polling(self):
        def responder(method, url, _rec):
            if method == "POST":
                return _FakeResponse(json.dumps({"output_images": ["https://oss.example.test/sync.png"]}).encode())
            return _FakeResponse(PNG_BYTES)

        router = _SessionRouter(responder)
        with mock.patch.object(output_routing.aiohttp, "ClientSession", router.create):
            backend = OnlineImageBackend(self.endpoint())
            result = await backend.execute(
                ImageInvocation("s", "r", "i", "o", "generate", "a mountain"), (), mock.AsyncMock()
            )
        self.assertEqual(result.images, (PNG_BYTES,))
        self.assertEqual(len(router.calls), 2)

    async def test_modelscope_rejects_edit_operation(self):
        backend = OnlineImageBackend(self.endpoint())
        self.assertEqual(backend.operations, ("generate",))
        with self.assertRaises(NativeImageError) as caught:
            await backend.execute(
                ImageInvocation("s", "r", "i", "o", "edit", "edit cat"),
                (ReferenceImage("r1", PNG_BYTES, "src", "0" * 64),),
                mock.AsyncMock(),
            )
        self.assertEqual(caught.exception.code, "unsupported_image_operation")
        self.assertFalse(caught.exception.unconfirmed)

    def test_output_configuration_persists_valid_poll_interval_and_rejects_invalid(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            api = ImageExtensionAPI(data_root=root, config_path=root / "img.json", version=PRODUCT_VERSION)
            try:
                current = api.output_configuration()
                saved = api.save_output_configuration(
                    current["revision"],
                    {
                        "enabled": True,
                        "backend": "online_api",
                        "endpoints": [{
                            "id": "ms-1",
                            "name": "魔搭",
                            "enabled": True,
                            "platform": "modelscope",
                            "model": "Qwen/Qwen-Image",
                            "width": 1024,
                            "height": 1024,
                            "base_url": "https://api-inference.modelscope.cn/v1",
                            "timeout_seconds": 60,
                            "poll_interval_seconds": 3,
                        }],
                    },
                )
                self.assertEqual(saved["settings"]["endpoints"][0]["poll_interval_seconds"], 3)
                with self.assertRaises(NativeImageError) as caught:
                    api.save_output_configuration(
                        saved["revision"],
                        {
                            "endpoints": [{
                                **saved["settings"]["endpoints"][0],
                                "poll_interval_seconds": True,
                            }],
                        },
                    )
                self.assertEqual(caught.exception.code, "invalid_configuration")
            finally:
                api.close()


class DoubaoSeedreamArkTests(unittest.IsolatedAsyncioTestCase):
    def endpoint(self, **overrides):
        value = {
            "id": "doubao-1",
            "name": "豆包 Seedream",
            "enabled": True,
            "platform": "doubao",
            "model": "doubao-seedream-4-0-250828",
            "width": 2048,
            "height": 2048,
            "size_label": "2K",
            "quality": "",
            "response_format": "b64_json",
            "max_reference_images": 4,
            "base_url": "https://ark.cn-beijing.volces.com/api/v3",
            "api_key": "ark-key",
            "timeout_seconds": 60,
            "ratio": "",
            "custom_headers": {},
        }
        value.update(overrides)
        return value

    def test_doubao_operation_url_always_targets_images_generations(self):
        for base in (
            "https://ark.cn-beijing.volces.com/api/v3",
            "https://ark.cn-beijing.volces.com/api/v3/images/edits",
            "https://ark.cn-beijing.volces.com/api/v3/images/generations",
        ):
            self.assertEqual(
                operation_url(base, "edit", "doubao"),
                "https://ark.cn-beijing.volces.com/api/v3/images/generations",
            )
            self.assertEqual(
                operation_url(base, "generate", "doubao"),
                "https://ark.cn-beijing.volces.com/api/v3/images/generations",
            )
        self.assertEqual(
            effective_platform({"platform": "openai", "base_url": "https://ark.cn-beijing.volces.com/api/v3"}),
            "doubao",
        )
        self.assertEqual(
            effective_platform({"platform": "auto", "base_url": "https://ark.cn-beijing.volces.com/api/v3"}),
            "doubao",
        )

    async def test_doubao_edit_sends_ark_json_with_data_url_image_array_never_multipart(self):
        b64_out = base64.b64encode(PNG_BYTES).decode("ascii")
        router = _SessionRouter(
            lambda _m, _u, _rec: _FakeResponse(json.dumps({"data": [{"b64_json": b64_out}]}).encode())
        )
        refs = (
            ReferenceImage("r1", PNG_BYTES, "src1", "0" * 64, role="identity"),
            ReferenceImage("r2", JPEG_BYTES, "src2", "1" * 64, role="outfit"),
            ReferenceImage("r3", WEBP_BYTES, "src3", "2" * 64, role="scene"),
        )
        with mock.patch.object(output_routing.aiohttp, "ClientSession", router.create), \
             mock.patch.object(output_routing.aiohttp, "FormData", _ForbiddenFormData):
            backend = OnlineImageBackend(self.endpoint())
            self.assertEqual(backend.operations, ("generate", "edit"))
            invocation = ImageInvocation(
                "s", "r", "i", "o", "edit", "keep character and wear the outfit in this cafe",
                reference_ids=("r1", "r2", "r3"),
            )
            result = await backend.execute(invocation, refs, mock.AsyncMock())

        self.assertEqual(result.images, (PNG_BYTES,))
        self.assertEqual(len(router.calls), 1)
        call = router.calls[0]
        self.assertEqual(call["url"], "https://ark.cn-beijing.volces.com/api/v3/images/generations")
        self.assertIn("json", call["kwargs"])
        self.assertNotIn("data", call["kwargs"])
        body = call["kwargs"]["json"]
        self.assertEqual(body["model"], "doubao-seedream-4-0-250828")
        self.assertEqual(body["size"], "2K")
        self.assertEqual(body["response_format"], "b64_json")
        self.assertNotIn("n", body)
        self.assertEqual(
            body["image"],
            [
                "data:image/png;base64," + base64.b64encode(PNG_BYTES).decode("ascii"),
                "data:image/jpeg;base64," + base64.b64encode(JPEG_BYTES).decode("ascii"),
                "data:image/webp;base64," + base64.b64encode(WEBP_BYTES).decode("ascii"),
            ],
        )

    async def test_doubao_edit_enforces_reference_limit_before_io(self):
        router = _SessionRouter(lambda _m, _u, _rec: (_ for _ in ()).throw(AssertionError("should not call HTTP")))
        refs = (
            ReferenceImage("r1", PNG_BYTES, "src1", "0" * 64),
            ReferenceImage("r2", PNG_BYTES, "src2", "1" * 64),
        )
        with mock.patch.object(output_routing.aiohttp, "ClientSession", router.create):
            backend = OnlineImageBackend(self.endpoint(max_reference_images=1))
            with self.assertRaises(Rejected) as caught:
                await backend.execute(
                    ImageInvocation("s", "r", "i", "o", "edit", "edit", reference_ids=("r1", "r2")),
                    refs,
                    mock.AsyncMock(),
                )
        self.assertEqual(caught.exception.reason, "reference_limit")
        self.assertTrue(caught.exception.switchable)
        self.assertEqual(router.calls, [])

    async def test_doubao_generate_omits_image_field_and_honors_aspect_ratio(self):
        b64_out = base64.b64encode(PNG_BYTES).decode("ascii")
        router = _SessionRouter(
            lambda _m, _u, _rec: _FakeResponse(json.dumps({"data": [{"b64_json": b64_out}]}).encode())
        )
        with mock.patch.object(output_routing.aiohttp, "ClientSession", router.create):
            backend = OnlineImageBackend(self.endpoint())
            invocation = ImageInvocation(
                "s", "r", "i", "o", "generate", "night harbor", parameters={"aspect_ratio": "16:9"}
            )
            result = await backend.execute(invocation, (), mock.AsyncMock())

        self.assertEqual(result.images, (PNG_BYTES,))
        body = router.calls[0]["kwargs"]["json"]
        self.assertNotIn("image", body)
        self.assertNotIn("n", body)
        self.assertRegex(body["size"], r"^\d+x\d+$")


if __name__ == "__main__":
    unittest.main()
