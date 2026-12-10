"""Regression tests for ComfyUI idle VRAM auto-release and config validation (Fixes #1024)."""

from __future__ import annotations

import asyncio
import json
import logging
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, patch

from aiohttp import web

from astrbot_host.native_extensions.builtins import BundledNativeLease
from astrbot_host.native_extensions.image_native.adapter import PLUGIN_ID
from astrbot_host.native_extensions.image_native.backends import GuardedClient, NativeTransportBackend
from astrbot_host.native_extensions.image_native.comfyui_service import (
    COMFYUI_IDLE_FREE_PAYLOAD,
    ComfyUIIdleUnloader,
    ComfyUIService,
)
from astrbot_host.native_extensions.image_native.extension import ImageExtensionAPI
from astrbot_host.native_extensions.image_native.image_native_client import NativeClient
from astrbot_host.native_extensions.image_native.output_configuration import (
    COMFYUI_IDLE_UNLOAD_DEFAULT,
    COMFYUI_IDLE_UNLOAD_MAX,
    COMFYUI_IDLE_UNLOAD_MIN,
    normalize_comfyui_idle_unload_seconds,
)
from astrbot_host.native_extensions.image_native.output_routing import OutputRoutingBackend
from astrbot_host.native_extensions.image_native.types import ImageInvocation, NativeImageError
from companion_v2.capabilities.models import FurnitureDescriptor
from companion_v2.product import PRODUCT_VERSION


def _minimal_comfy_config(*, base_url: str = "http://127.0.0.1:8188", idle_unload_seconds: int = 0) -> dict:
    workflow = {
        "1": {"class_type": "CLIPTextEncode", "inputs": {"text": ""}},
        "2": {"class_type": "SaveImage", "inputs": {"images": ["1", 0]}},
    }
    mapping = {
        "fields": {
            "positive_prompt": {"node_id": "1", "input_name": "text", "kind": "prompt", "mode": "replace"},
        },
        "output_node": "2",
    }
    return {
        "base_url": base_url,
        "timeout_seconds": 120,
        "idle_unload_seconds": idle_unload_seconds,
        "workflows": {"generate": {"workflow": workflow, "mapping": mapping}},
    }


class ComfyUIIdleConfigValidationTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.api = ImageExtensionAPI(
            data_root=root,
            config_path=root / "image-config.json",
            version=PRODUCT_VERSION,
        )
        self.addCleanup(self.api.close)

    def test_idle_unload_default_valid_range_and_out_of_bounds_rejection(self):
        current = self.api.output_configuration()
        self.assertEqual(current["settings"]["comfyui"]["idle_unload_seconds"], COMFYUI_IDLE_UNLOAD_DEFAULT)
        self.assertEqual(current["limits"]["comfyui_idle_unload_min"], COMFYUI_IDLE_UNLOAD_MIN)
        self.assertEqual(current["limits"]["comfyui_idle_unload_max"], COMFYUI_IDLE_UNLOAD_MAX)

        # Valid boundary values round-trip cleanly and preserve revision contract.
        rev = current["revision"]
        for valid in (60, 300, 3600, 0):
            saved = self.api.save_output_configuration(rev, {
                "comfyui": {"base_url": "http://127.0.0.1:8188", "timeout_seconds": 120,
                            "idle_unload_seconds": valid,
                            "workflows": _minimal_comfy_config()["workflows"]},
            })
            self.assertEqual(saved["settings"]["comfyui"]["idle_unload_seconds"], valid)
            reprojected = self.api.save_output_configuration(saved["revision"], saved["settings"])
            self.assertEqual(reprojected["revision"], saved["revision"])
            rev = reprojected["revision"]

        # Out-of-bounds or invalid types are strictly rejected with explicit error code.
        for invalid in (-1, 1, 10, 59, 3601, 9999, True, False, "300", 60.5):
            with self.subTest(invalid=invalid), self.assertRaises(NativeImageError) as ctx:
                self.api.save_output_configuration(rev, {
                    "comfyui": {"base_url": "http://127.0.0.1:8188", "timeout_seconds": 120,
                                "idle_unload_seconds": invalid,
                                "workflows": _minimal_comfy_config()["workflows"]},
                })
            self.assertEqual(ctx.exception.code, "comfyui_idle_unload_invalid")

        # sd_webui must reject comfyui-only idle_unload_seconds.
        with self.assertRaises(NativeImageError) as ctx:
            self.api.save_output_configuration(rev, {
                "sd_webui": {"base_url": "http://127.0.0.1:7860", "timeout_seconds": 120,
                             "idle_unload_seconds": 300},
            })
        self.assertEqual(ctx.exception.code, "invalid_configuration")

        # Direct NativeTransportBackend validation rejects out-of-bounds values too.
        with self.assertRaises(NativeImageError) as ctx:
            NativeTransportBackend(
                "comfyui",
                _minimal_comfy_config(idle_unload_seconds=10),
                Path(self.temp.name) / "validate",
            )
        self.assertEqual(ctx.exception.code, "native_configuration_invalid")
        self.assertEqual(normalize_comfyui_idle_unload_seconds(10, strict=False), 0)
        self.assertEqual(normalize_comfyui_idle_unload_seconds(9999, strict=False), 0)

    def test_idle_unload_does_not_invalidate_a_saved_comfyui_task(self):
        directory = Path(self.temp.name)
        legacy = _minimal_comfy_config()
        legacy.pop("idle_unload_seconds")
        previous = NativeTransportBackend("comfyui", legacy, directory)
        disabled = NativeTransportBackend("comfyui", _minimal_comfy_config(), directory)
        enabled = NativeTransportBackend("comfyui", _minimal_comfy_config(idle_unload_seconds=120), directory)
        relocated = NativeTransportBackend("comfyui", _minimal_comfy_config(base_url="http://127.0.0.1:8189"), directory)
        self.assertEqual(previous.revision, disabled.revision)
        self.assertEqual(previous.revision, enabled.revision)
        self.assertNotEqual(previous.revision, relocated.revision)

    def test_conf_schema_declares_native_v2_comfyui_idle_unload_seconds(self):
        schema_path = Path(__file__).resolve().parents[1] / "_conf_schema.json"
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        field = schema["native_v2"]["items"]["output"]["items"]["comfyui"]["items"]["idle_unload_seconds"]
        self.assertEqual(field["type"], "int")
        self.assertEqual(field["default"], 0)
        self.assertEqual(field["description"], "ComfyUI 空闲自动释放显存等待秒数")
        self.assertIn("60–3600", field["hint"])
        self.assertTrue(schema["native_v2"]["invisible"])


class ComfyUIIdleUnloaderBehaviorTests(unittest.IsolatedAsyncioTestCase):
    async def test_disabled_zero_seconds_triggers_nothing(self):
        queue_calls = 0
        free_calls = 0

        async def probe():
            nonlocal queue_calls
            queue_calls += 1
            return {"queue_running": [], "queue_pending": []}

        async def free(_payload):
            nonlocal free_calls
            free_calls += 1
            return True

        unloader = ComfyUIIdleUnloader(
            "http://127.0.0.1:8188",
            0,
            sleep_fn=AsyncMock(),
            probe_queue_fn=probe,
            free_vram_fn=free,
        )
        try:
            self.assertFalse(unloader.enabled)
            self.assertFalse(unloader.schedule())
            self.assertEqual(unloader.active_tasks, ())
            await asyncio.sleep(0)
            self.assertEqual(queue_calls, 0)
            self.assertEqual(free_calls, 0)
        finally:
            await unloader.close()

    async def test_three_consecutive_generations_debounce_into_single_queue_check_and_free(self):
        sleep_gates: list[tuple[float, asyncio.Event]] = []
        queue_calls = 0
        free_payloads: list[dict] = []

        async def controlled_sleep(delay: float):
            gate = asyncio.Event()
            sleep_gates.append((delay, gate))
            await gate.wait()

        async def probe():
            nonlocal queue_calls
            queue_calls += 1
            return {"queue_running": [], "queue_pending": []}

        async def free(payload):
            free_payloads.append(dict(payload))
            return True

        unloader = ComfyUIIdleUnloader(
            "http://127.0.0.1:8188",
            300,
            sleep_fn=controlled_sleep,
            probe_queue_fn=probe,
            free_vram_fn=free,
        )
        try:
            # Simulate 3 back-to-back generations completing before the timer expires.
            for _ in range(3):
                self.assertTrue(unloader.schedule())
                await asyncio.sleep(0)

            self.assertEqual(len(sleep_gates), 3)
            self.assertTrue(all(delay == 300 for delay, _ in sleep_gates))
            self.assertEqual(len(unloader.active_tasks), 1)
            self.assertEqual(queue_calls, 0)
            self.assertEqual(free_payloads, [])

            # Release the 3rd (latest) timer only.
            sleep_gates[-1][1].set()
            await asyncio.sleep(0)
            await asyncio.sleep(0)

            self.assertEqual(queue_calls, 1)
            self.assertEqual(free_payloads, [COMFYUI_IDLE_FREE_PAYLOAD])
            self.assertEqual(unloader.active_tasks, ())
        finally:
            await unloader.close()

    async def test_idle_empty_queue_calls_real_http_queue_and_free_once(self):
        seen_requests: list[tuple[str, str, str, dict | None]] = []

        async def handle_queue(request: web.Request):
            seen_requests.append(("GET", "/queue", request.headers.get("Authorization", ""), None))
            return web.json_response({"queue_running": [], "queue_pending": []})

        async def handle_free(request: web.Request):
            body = await request.json()
            seen_requests.append(("POST", "/free", request.headers.get("Authorization", ""), body))
            # Real ComfyUI POST /free responds 200 OK with empty body.
            return web.Response(status=200, body=b"")

        app = web.Application()
        app.router.add_get("/queue", handle_queue)
        app.router.add_post("/free", handle_free)
        runner = web.AppRunner(app)
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", 0)
        await site.start()
        port = site._server.sockets[0].getsockname()[1]
        self.addAsyncCleanup(runner.cleanup)

        delays: list[float] = []

        async def instant_sleep(delay: float):
            delays.append(delay)
            await asyncio.sleep(0)

        unloader = ComfyUIIdleUnloader(
            f"http://127.0.0.1:{port}",
            180,
            api_key="test-comfy-token",
            sleep_fn=instant_sleep,
        )
        try:
            with self.assertLogs(
                "astrbot_host.native_extensions.image_native.comfyui_service",
                level=logging.INFO,
            ) as logs:
                self.assertTrue(unloader.schedule())
                while unloader.active_tasks:
                    await asyncio.sleep(0.01)

            self.assertEqual(delays, [180])
            self.assertEqual(seen_requests, [
                ("GET", "/queue", "Bearer test-comfy-token", None),
                ("POST", "/free", "Bearer test-comfy-token", {"unload_models": True, "free_memory": True}),
            ])
            joined_logs = "\n".join(logs.output)
            self.assertIn("POST /free", joined_logs)
            self.assertNotIn("test-comfy-token", joined_logs)
        finally:
            await unloader.close()

    async def test_non_empty_queue_defers_and_frees_only_once_idle(self):
        queue_states = iter([
            {"queue_running": [["job-running"]], "queue_pending": []},
            {"queue_running": [], "queue_pending": [["job-pending"]]},
            {"queue_running": [], "queue_pending": []},
        ])
        probe_count = 0
        free_count = 0

        async def probe():
            nonlocal probe_count
            probe_count += 1
            return next(queue_states)

        async def free(_payload):
            nonlocal free_count
            free_count += 1
            return True

        delays: list[float] = []

        async def fast_sleep(delay: float):
            delays.append(delay)
            await asyncio.sleep(0)

        unloader = ComfyUIIdleUnloader(
            "http://127.0.0.1:8188",
            120,
            sleep_fn=fast_sleep,
            probe_queue_fn=probe,
            free_vram_fn=free,
        )
        try:
            unloader.schedule()
            while unloader.active_tasks:
                await asyncio.sleep(0.005)
            self.assertEqual(delays, [120, 120, 120])
            self.assertEqual(probe_count, 3)
            self.assertEqual(free_count, 1)
        finally:
            await unloader.close()

    async def test_permanently_busy_queue_hits_deferral_cap_without_freeing(self):
        probe_count = 0
        free_count = 0

        async def always_busy():
            nonlocal probe_count
            probe_count += 1
            return {"queue_running": [["external-batch"]], "queue_pending": []}

        async def free(_payload):
            nonlocal free_count
            free_count += 1
            return True

        async def fast_sleep(_delay: float):
            await asyncio.sleep(0)

        unloader = ComfyUIIdleUnloader(
            "http://127.0.0.1:8188",
            60,
            max_deferrals=2,
            sleep_fn=fast_sleep,
            probe_queue_fn=always_busy,
            free_vram_fn=free,
        )
        try:
            unloader.schedule()
            while unloader.active_tasks:
                await asyncio.sleep(0.005)
            # Initial check + 2 deferrals => 3 probes total, 0 /free calls, cleanly stopped.
            self.assertEqual(probe_count, 3)
            self.assertEqual(free_count, 0)
            self.assertEqual(unloader.active_tasks, ())
        finally:
            await unloader.close()

    async def test_offline_or_malformed_queue_stays_gentle_and_never_frees(self):
        free_count = 0

        async def free(_payload):
            nonlocal free_count
            free_count += 1
            return True

        async def fast_sleep(_delay: float):
            await asyncio.sleep(0)

        async def offline():
            raise OSError("connection refused")

        unloader_offline = ComfyUIIdleUnloader(
            "http://127.0.0.1:8188",
            60,
            sleep_fn=fast_sleep,
            probe_queue_fn=offline,
            free_vram_fn=free,
        )
        unloader_offline.schedule()
        while unloader_offline.active_tasks:
            await asyncio.sleep(0.005)
        await unloader_offline.close()

        async def malformed():
            return {"unexpected": True}

        unloader_bad = ComfyUIIdleUnloader(
            "http://127.0.0.1:8188",
            60,
            sleep_fn=fast_sleep,
            probe_queue_fn=malformed,
            free_vram_fn=free,
        )
        unloader_bad.schedule()
        while unloader_bad.active_tasks:
            await asyncio.sleep(0.005)
        await unloader_bad.close()

        self.assertEqual(free_count, 0)

    async def test_shutdown_and_plugin_terminate_cancel_timers_with_zero_orphan_tasks(self):
        started = asyncio.Event()
        release = asyncio.Event()
        probe_count = 0
        free_count = 0

        async def blocking_sleep(_delay: float):
            started.set()
            await release.wait()

        async def probe():
            nonlocal probe_count
            probe_count += 1
            return {"queue_running": [], "queue_pending": []}

        async def free(_payload):
            nonlocal free_count
            free_count += 1
            return True

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            api = ImageExtensionAPI(data_root=root, config_path=root / "image.json", version=PRODUCT_VERSION)
            current = api.output_configuration()
            api.save_output_configuration(current["revision"], {
                "enabled": True,
                "backend": "comfyui",
                "comfyui": _minimal_comfy_config(idle_unload_seconds=300),
            })
            lease = BundledNativeLease(
                PLUGIN_ID,
                api.companion_v2_native(),
                api=api,
                furniture=FurnitureDescriptor("image", "image", "画面工作室", "image"),
            )
            backend = api.companion_v2_native().owner.backend
            unloader = backend._comfyui_idle_unloader(backend.config["comfyui"])
            self.assertIsNotNone(unloader)
            unloader._sleep = blocking_sleep
            unloader._probe_queue_fn = probe
            unloader._free_vram_fn = free

            self.assertTrue(unloader.schedule())
            await started.wait()
            spawned = unloader.active_tasks
            self.assertEqual(len(spawned), 1)

            # Simulate plugin terminate() through BundledNativeLease.aclose()
            await lease.aclose()
            self.assertTrue(all(task.done() for task in spawned))
            self.assertEqual(unloader.active_tasks, ())
            self.assertFalse(unloader.schedule())
            self.assertEqual(probe_count, 0)
            self.assertEqual(free_count, 0)

    async def test_output_routing_backend_debounces_across_three_comfyui_runs_and_handles_failure(self):
        sleep_gates: list[asyncio.Event] = []
        probe_count = 0
        free_payloads: list[dict] = []

        async def gated_sleep(_delay: float):
            gate = asyncio.Event()
            sleep_gates.append(gate)
            await gate.wait()

        async def probe():
            nonlocal probe_count
            probe_count += 1
            return {"queue_running": [], "queue_pending": []}

        async def free(payload):
            free_payloads.append(dict(payload))
            return True

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            comfy_cfg = _minimal_comfy_config(idle_unload_seconds=240)
            backend = OutputRoutingBackend(
                {"enabled": True, "backend": "comfyui", "comfyui": comfy_cfg},
                root,
            )
            unloader = backend._comfyui_idle_unloader(backend.config["comfyui"])
            unloader._sleep = gated_sleep
            unloader._probe_queue_fn = probe
            unloader._free_vram_fn = free

            definitions = {
                "CLIPTextEncode": {"input": {"required": {"text": ["STRING"]}}},
                "SaveImage": {"output_node": True},
            }
            with (
                patch.object(GuardedClient, "request", AsyncMock(return_value=definitions)),
                patch.object(GuardedClient, "submit_comfy", AsyncMock(side_effect=["t1", "t2", "t3"])),
                patch.object(
                    ComfyUIService,
                    "get_result",
                    AsyncMock(side_effect=[
                        {"status": "completed", "outputs": [{"kind": "images", "url": "http://127.0.0.1:8188/view?filename=1.png"}]},
                        {"status": "failed", "error": "oom", "outputs": []},
                        {"status": "completed", "outputs": [{"kind": "images", "url": "http://127.0.0.1:8188/view?filename=3.png"}]},
                    ]),
                ),
                patch.object(ComfyUIService, "_download_bytes", AsyncMock(return_value=b"\x89PNG\r\n\x1a\npayload")),
            ):
                for idx in range(3):
                    req = ImageInvocation("scope", f"op-{idx}", f"op-{idx}", "origin", "generate", "sunny park")
                    dispatched = await backend.execute(req, (), AsyncMock())
                    if idx == 1:
                        with self.assertRaises(NativeImageError) as exc_ctx:
                            await backend.recover(dispatched.locator, AsyncMock())
                        self.assertEqual(exc_ctx.exception.code, "comfyui_oom")
                        self.assertFalse(exc_ctx.exception.unconfirmed)
                    else:
                        await backend.recover(dispatched.locator, AsyncMock())
                    await asyncio.sleep(0)

            # Even across success + failure + success, only 1 active debounced timer survives.
            self.assertEqual(len(unloader.active_tasks), 1)
            self.assertEqual(probe_count, 0)
            self.assertEqual(free_payloads, [])

            # Firing the latest timer executes exactly 1 /queue check and 1 /free call.
            sleep_gates[-1].set()
            await asyncio.sleep(0)
            await asyncio.sleep(0)
            self.assertEqual(probe_count, 1)
            self.assertEqual(free_payloads, [COMFYUI_IDLE_FREE_PAYLOAD])
            await backend.close()
            self.assertEqual(unloader.active_tasks, ())

    async def test_native_client_close_cancels_owned_idle_unloader(self):
        started = asyncio.Event()
        never = asyncio.Event()

        async def blocking_sleep(_delay: float):
            started.set()
            await never.wait()

        with TemporaryDirectory() as tmp:
            client = NativeClient(
                "comfyui",
                {"base_url": "http://127.0.0.1:8188", "idle_unload_seconds": 120},
                Path(tmp),
            )
            client.comfy._idle_unloader._sleep = blocking_sleep
            self.assertTrue(client.schedule_comfy_idle_unload())
            await started.wait()
            spawned = client.comfy._idle_unloader.active_tasks
            self.assertEqual(len(spawned), 1)
            await client.close()
            self.assertTrue(all(t.done() for t in spawned))
            self.assertEqual(client.comfy._idle_unloader.active_tasks, ())


if __name__ == "__main__":
    unittest.main()
