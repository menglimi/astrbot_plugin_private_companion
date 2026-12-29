"""Tests for local image probing, workflow import, templates, VRAM free, and Web API routes."""

from __future__ import annotations

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

from aiohttp import web
from astrbot.api.web import PluginMultiDict, PluginRequest, bind_request_context
from starlette.requests import Request

import astrbot_host.model_api as model_api
from astrbot_host.model_api import PREFIX
from astrbot_host.native_extensions.image_native.comfyui_templates import get_builtin_template
from astrbot_host.native_extensions.image_native.extension import ImageExtensionAPI
from astrbot_host.native_extensions.image_native.local_probe import (
    free_local_backend_vram,
    inspect_comfyui_workflow,
    local_templates_and_presets,
    probe_comfyui,
    probe_sd_webui,
)
from tests import test_astrbot_staging_host as support


class LocalProbeServerTests(unittest.IsolatedAsyncioTestCase):
    async def test_invalid_url_is_omitted_from_local_probe_diagnostics(self):
        url = "http://example:private-value@localhost:8188"
        for probe in (probe_comfyui, probe_sd_webui):
            result = await probe(url)
            self.assertFalse(result["ok"])
            self.assertEqual(result["base_url"], "")
            self.assertNotIn("private-value", json.dumps(result))

    async def test_probe_comfyui_returns_vram_queue_models_and_missing_nodes_without_full_object_info(self):
        full_hits = 0
        free_hits = 0
        node_catalog = {
            "CheckpointLoaderSimple": {
                "input": {"required": {"ckpt_name": [["illustriousXL_v10.safetensors", "ponyV6.safetensors"]]}}
            },
            "UNETLoader": {
                "input": {"required": {"unet_name": [["flux1-dev.safetensors"]]}}
            },
            "KSampler": {
                "input": {"required": {
                    "sampler_name": [["euler", "euler_ancestral", "dpmpp_2m"]],
                    "scheduler": [["normal", "karras", "simple"]],
                }}
            },
            "LoadImageMask": {"input": {"required": {"image": [["mask.png"]]}}},
            "CLIPTextEncode": {"input": {"required": {"text": ["STRING", {}]}}},
            "SaveImage": {"output_node": True, "input": {"required": {"images": ["IMAGE"]}}},
        }

        async def handle_stats(_req):
            return web.json_response({
                "system": {"comfyui_version": "0.3.26"},
                "devices": [{
                    "name": "NVIDIA GeForce RTX 4090",
                    "type": "cuda",
                    "vram_total": 24 * 1024 * 1024 * 1024,
                    "vram_free": 18 * 1024 * 1024 * 1024,
                }],
            })

        async def handle_queue(_req):
            return web.json_response({"queue_running": [["run-1"]], "queue_pending": [["p-1"], ["p-2"]]})

        async def handle_full_obj(_req):
            nonlocal full_hits
            full_hits += 1
            return web.Response(text="x" * (25 * 1024 * 1024), content_type="application/json")

        async def handle_node_obj(req):
            cls = req.match_info["cls"]
            if cls in node_catalog:
                return web.json_response({cls: node_catalog[cls]})
            return web.json_response({})

        async def handle_free(_req):
            nonlocal free_hits
            free_hits += 1
            return web.json_response({"ok": True})

        app = web.Application()
        app.router.add_get("/system_stats", handle_stats)
        app.router.add_get("/queue", handle_queue)
        app.router.add_get("/object_info", handle_full_obj)
        app.router.add_get("/object_info/{cls}", handle_node_obj)
        app.router.add_post("/free", handle_free)

        runner = web.AppRunner(app)
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", 0)
        await site.start()
        port = site._server.sockets[0].getsockname()[1]
        base_url = f"http://127.0.0.1:{port}"
        try:
            wf_with_missing = {
                "generate": {
                    "workflow": {
                        "1": {"class_type": "CLIPTextEncode", "inputs": {"text": ""}},
                        "2": {"class_type": "NonExistentCustomNodeX", "inputs": {"in": ["1", 0]}},
                        "3": {"class_type": "SaveImage", "inputs": {"images": ["2", 0]}},
                    },
                    "mapping": {"fields": {}, "output_node": "3"},
                }
            }
            result = await probe_comfyui(base_url, workflows=wf_with_missing)
            self.assertTrue(result["ok"], result)
            self.assertEqual(full_hits, 0, "probe must NEVER fetch full /object_info")
            self.assertEqual(result["version"], "0.3.26")
            self.assertEqual(result["queue"], {"running": 1, "pending": 2})
            self.assertEqual(len(result["devices"]), 1)
            self.assertEqual(result["devices"][0]["vram_total_mb"], 24576)
            self.assertEqual(result["devices"][0]["vram_free_mb"], 18432)
            self.assertEqual(result["devices"][0]["vram_used_pct"], 25.0)
            self.assertIn("illustriousXL_v10.safetensors", result["capabilities"]["checkpoints"])
            self.assertIn("flux1-dev.safetensors", result["capabilities"]["unets"])
            self.assertTrue(result["capabilities"]["has_native_mask"])
            self.assertEqual(result["missing_nodes"], ["NonExistentCustomNodeX"])
            self.assertTrue(any("NonExistentCustomNodeX" in tip for tip in result["advice"]))

            # Raw API workflow import with live node probing.
            flux_raw = get_builtin_template("flux_txt2img")["route"]["workflow"]
            imported = await inspect_comfyui_workflow(
                flux_raw, operation="generate", base_url=base_url, probe_nodes=True,
            )
            self.assertTrue(imported["ok"], imported)
            self.assertEqual(imported["model_family"], "flux")
            self.assertIn("positive_prompt", imported["route"]["mapping"]["fields"])
            self.assertIn("positive_prompt_2", imported["route"]["mapping"]["fields"])
            self.assertEqual(imported["route"]["mapping"]["output_node"], "9")
            self.assertEqual(full_hits, 0)

            # Free VRAM endpoint.
            freed = await free_local_backend_vram("comfyui", base_url)
            self.assertTrue(freed["ok"])
            self.assertEqual(free_hits, 1)
        finally:
            await runner.cleanup()

    async def test_probe_comfyui_auth_failure_redacts_api_key_and_gives_advice(self):
        async def handle_stats(_req):
            return web.Response(status=401, text="Unauthorized for secret-token-xyz")

        app = web.Application()
        app.router.add_get("/system_stats", handle_stats)
        runner = web.AppRunner(app)
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", 0)
        await site.start()
        port = site._server.sockets[0].getsockname()[1]
        try:
            result = await probe_comfyui(f"http://127.0.0.1:{port}", api_key="secret-token-xyz")
            self.assertFalse(result["ok"])
            self.assertEqual(result["status"], 401)
            self.assertNotIn("secret-token-xyz", json.dumps(result, ensure_ascii=False))
            self.assertTrue(any("401" in tip or "API Key" in tip for tip in result["advice"]))
        finally:
            await runner.cleanup()

    async def test_probe_sd_webui_forge_capabilities_and_404_api_flag_advice(self):
        unload_hits = 0

        async def handle_samplers(_req):
            return web.json_response([{"name": "Euler"}, {"name": "Euler a"}, {"name": "DPM++ 2M"}])

        async def handle_schedulers(_req):
            return web.json_response([{"name": "automatic", "label": "Automatic"}, {"name": "simple", "label": "Simple"}])

        async def handle_models(_req):
            return web.json_response([
                {"title": "flux1-dev-fp8.safetensors [abc]", "model_name": "flux1-dev-fp8"},
                {"title": "illustriousXL_v10.safetensors [def]", "model_name": "illustriousXL_v10"},
            ])

        async def handle_upscalers(_req):
            return web.json_response([{"name": "Latent"}, {"name": "R-ESRGAN 4x+ Anime6B"}])

        async def handle_memory(_req):
            return web.json_response({"cuda": {"system": {"total": 16 * 1024**3, "free": 10 * 1024**3}}})

        async def handle_options(_req):
            return web.json_response({
                "sd_model_checkpoint": "flux1-dev-fp8.safetensors [abc]",
                "forge_preset": "flux",
            })

        async def handle_adetailer(_req):
            return web.json_response({"ad_model": ["face_yolov8n.pt", "hand_yolov8n.pt"]})

        async def handle_controlnet(_req):
            return web.json_response({"version": 2})

        async def handle_unload(_req):
            nonlocal unload_hits
            unload_hits += 1
            return web.json_response({"ok": True})

        app = web.Application()
        app.router.add_get("/sdapi/v1/samplers", handle_samplers)
        app.router.add_get("/sdapi/v1/schedulers", handle_schedulers)
        app.router.add_get("/sdapi/v1/sd-models", handle_models)
        app.router.add_get("/sdapi/v1/upscalers", handle_upscalers)
        app.router.add_get("/sdapi/v1/memory", handle_memory)
        app.router.add_get("/sdapi/v1/options", handle_options)
        app.router.add_get("/adetailer/v1/ad_model", handle_adetailer)
        app.router.add_get("/controlnet/version", handle_controlnet)
        app.router.add_post("/sdapi/v1/unload-checkpoint", handle_unload)

        runner = web.AppRunner(app)
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", 0)
        await site.start()
        port = site._server.sockets[0].getsockname()[1]
        base_url = f"http://127.0.0.1:{port}"
        try:
            result = await probe_sd_webui(base_url)
            self.assertTrue(result["ok"], result)
            self.assertEqual(result["flavor"], "forge")
            self.assertEqual(result["active_model_family"], "flux")
            self.assertEqual(result["capabilities"]["samplers"], ["Euler", "Euler a", "DPM++ 2M"])
            self.assertEqual(result["capabilities"]["schedulers"], ["Automatic", "Simple"])
            self.assertEqual(result["capabilities"]["upscalers"], ["Latent", "R-ESRGAN 4x+ Anime6B"])
            self.assertTrue(result["capabilities"]["has_adetailer"])
            self.assertTrue(result["capabilities"]["has_controlnet"])
            self.assertEqual(result["devices"][0]["vram_total_mb"], 16384)

            freed = await free_local_backend_vram("sd_webui", base_url)
            self.assertTrue(freed["ok"])
            self.assertEqual(unload_hits, 1)
        finally:
            await runner.cleanup()

        # Server without --api returns 404 -> beginner advice explicitly mentions --api.
        app404 = web.Application()
        r404 = web.AppRunner(app404)
        await r404.setup()
        s404 = web.TCPSite(r404, "127.0.0.1", 0)
        await s404.start()
        port404 = s404._server.sockets[0].getsockname()[1]
        try:
            res404 = await probe_sd_webui(f"http://127.0.0.1:{port404}")
            self.assertFalse(res404["ok"])
            self.assertEqual(res404["status"], 404)
            self.assertTrue(any("--api" in tip for tip in res404["advice"]))
        finally:
            await r404.cleanup()

    async def test_inspect_comfyui_workflow_detects_web_ui_format_and_slot_mismatches(self):
        ui_format = {"nodes": [{"id": 1, "type": "KSampler"}], "links": []}
        res = await inspect_comfyui_workflow(ui_format, operation="generate")
        self.assertFalse(res["ok"])
        self.assertTrue(any("Save (API Format)" in tip for tip in res["advice"]))

        # Native inpaint template in generate slot warns about slot mismatch.
        inpaint = get_builtin_template("native_inpaint")["route"]["workflow"]
        mismatch = await inspect_comfyui_workflow(inpaint, operation="generate")
        self.assertTrue(mismatch["ok"])
        self.assertTrue(mismatch["slot_warnings"])

        # Same template in mask_edit slot has zero slot warnings.
        ok_mask = await inspect_comfyui_workflow(inpaint, operation="mask_edit")
        self.assertTrue(ok_mask["ok"])
        self.assertEqual(ok_mask["slot_warnings"], [])
        self.assertEqual(ok_mask["route"]["mapping"]["fields"]["edit_mask"]["kind"], "mask")

    def test_extension_never_forwards_saved_api_key_to_different_unsaved_url(self):
        with TemporaryDirectory(prefix="g7-ext-sec-") as td:
            root = Path(td)
            cfg_path = root / "image_cfg.json"
            cfg_path.write_text(json.dumps({
                "native_v2": {
                    "enabled": True,
                    "backend": "comfyui",
                    "output": {
                        "enabled": False,
                        "backend": "comfyui",
                        "endpoints": [],
                        "sd_webui": {},
                        "comfyui": {
                            "base_url": "http://127.0.0.1:8188",
                            "api_key": "saved-secret-key",
                            "timeout_seconds": 300,
                            "workflows": {"generate": get_builtin_template("flux_txt2img")["route"]},
                        },
                    },
                }
            }), encoding="utf-8")
            api = ImageExtensionAPI(data_root=root, config_path=cfg_path, version="test")
            try:
                url1, key1, _ = api._resolved_local_connection("comfyui", {"base_url": "http://127.0.0.1:8188"})
                self.assertEqual(url1, "http://127.0.0.1:8188")
                self.assertEqual(key1, "saved-secret-key")
                cleared = api._resolved_local_connection("comfyui", {"clear_api_key": True})
                self.assertEqual(cleared[1], "")
                self.assertEqual(api._resolved_local_connection("comfyui")[1], key1)

                url2, key2, _ = api._resolved_local_connection("comfyui", {"base_url": "http://192.168.1.99:8188"})
                self.assertEqual(url2, "http://192.168.1.99:8188")
                self.assertEqual(key2, "", "must NEVER forward saved API key to a different unsaved URL")

                url3, key3, _ = api._resolved_local_connection(
                    "comfyui", {"base_url": "http://127.0.0.1:8188", "api_key": ""}
                )
                self.assertEqual(url3, "http://127.0.0.1:8188")
                self.assertEqual(key3, "", "explicit empty api_key override must NOT resurrect saved API key")

                url4, key4, _ = api._resolved_local_connection(
                    "comfyui", {"base_url": "http://127.0.0.1:8188", "api_key": "   "}
                )
                self.assertEqual(url4, "http://127.0.0.1:8188")
                self.assertEqual(key4, "", "explicit whitespace api_key override must NOT resurrect saved API key")

                url5, key5, _ = api._resolved_local_connection(
                    "comfyui", {"base_url": "http://127.0.0.1:8188", "clear_api_key": True}
                )
                self.assertEqual(url5, "http://127.0.0.1:8188")
                self.assertEqual(key5, "", "explicit clear_api_key=True must NOT resurrect saved API key")

                url6, key6, _ = api._resolved_local_connection(
                    "comfyui", {"base_url": "http://127.0.0.1:8188", "api_key": "override-secret-key"}
                )
                self.assertEqual(url6, "http://127.0.0.1:8188")
                self.assertEqual(key6, "override-secret-key")

                current = api.output_configuration()
                draft = current["settings"]["comfyui"]
                draft["clear_api_key"] = True
                api.save_output_configuration(current["revision"], {"comfyui": draft})
                self.assertFalse(api.output_configuration()["settings"]["comfyui"]["api_key_set"])
                self.assertEqual(api._resolved_local_connection("comfyui")[1], "")
            finally:
                api.close()

    def test_local_templates_and_presets_catalog(self):
        catalog = local_templates_and_presets()
        tpl_ids = {t["id"] for t in catalog["templates"]}
        self.assertTrue({"sdxl_illustrious", "flux_txt2img", "native_img2img", "native_inpaint"}.issubset(tpl_ids))
        preset_ids = [p["id"] for p in catalog["presets"]]
        self.assertEqual(preset_ids, ["illustrious", "pony", "sdxl", "flux"])


class ModelWebAPILocalImageRoutesTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temporary = TemporaryDirectory(prefix="g7-model-api-")
        self.addCleanup(temporary.cleanup)
        self.native = support.WebContext()
        types = support.NativeAdapterTypes("4.27.2", support.FakeEvent, support.FakeProvider, NS, NS, support.FakeReverseApi)
        self.controller = support.AstrBotStagingController(
            self.native, support.host_config(), Path(temporary.name),
            native_types=types, now=lambda: support.NOW,
        )
        self.addAsyncCleanup(self.controller.terminate)
        self.controller.register_routes()
        self.routes = {route: handler for route, handler, _, _ in self.native.registered_web_apis}

    async def call(self, route: str, *, payload: bytes | None = None, username: str = "admin"):
        async def _body():
            return payload

        raw = Request({"type": "http", "method": "POST" if payload is not None else "GET",
                       "path": route, "headers": [], "query_string": b""})
        fake_req = NS(
            username=username,
            path=route,
            query=PluginMultiDict(()),
            body=_body if payload is not None else None,
        )
        with patch.object(model_api, "request", fake_req):
            with bind_request_context(PluginRequest(raw, username=username)):
                return await self.routes[route]()

    async def test_templates_import_probe_free_vram_and_schema_routes(self):
        (await self.controller.initialize_profile()).unwrap()
        fake_calls = []

        class StubImageAPI:
            async def probe_local_backend(self, backend, overrides=None):
                fake_calls.append(("probe", backend, overrides))
                return {"ok": True, "backend": backend, "version": "0.3.26", "devices": [], "capabilities": {}, "advice": []}

            async def import_comfyui_workflow(self, raw_workflow, *, operation="generate", probe_nodes=False, overrides=None):
                fake_calls.append(("import", operation, probe_nodes, overrides))
                return await inspect_comfyui_workflow(raw_workflow, operation=operation, probe_nodes=False)

            async def free_local_vram(self, backend, overrides=None):
                fake_calls.append(("free", backend, overrides))
                return {"ok": True, "backend": backend, "message": "freed"}

            def local_templates_and_presets(self):
                return local_templates_and_presets()

        async def _aclose():
            return None

        self.controller.native_extensions = NS(image_extension_api=lambda: StubImageAPI(), aclose=_aclose)

        # 1. GET /image/comfyui/templates
        tpl_resp = await self.call(PREFIX + "/image/comfyui/templates")
        self.assertEqual(tpl_resp["status"], "ok", tpl_resp)
        self.assertEqual(len(tpl_resp["data"]["presets"]), 4)
        self.assertGreaterEqual(len(tpl_resp["data"]["templates"]), 4)

        # 2. POST /image/local/probe
        probe_resp = await self.call(
            PREFIX + "/image/local/probe",
            payload=json.dumps({"backend": "comfyui", "base_url": "http://127.0.0.1:8188"}).encode(),
        )
        self.assertEqual(probe_resp["status"], "ok", probe_resp)
        self.assertTrue(probe_resp["data"]["ok"])

        # 3. POST /image/comfyui/import-workflow
        raw_sdxl = get_builtin_template("sdxl_illustrious")["route"]["workflow"]
        imp_resp = await self.call(
            PREFIX + "/image/comfyui/import-workflow",
            payload=json.dumps({"workflow": raw_sdxl, "operation": "generate", "probe_nodes": False}).encode(),
        )
        self.assertEqual(imp_resp["status"], "ok", imp_resp)
        self.assertTrue(imp_resp["data"]["ok"])
        self.assertEqual(imp_resp["data"]["model_family"], "illustrious")

        # 4. POST /image/local/free-vram
        free_resp = await self.call(
            PREFIX + "/image/local/free-vram",
            payload=json.dumps({"backend": "sd_webui"}).encode(),
        )
        self.assertEqual(free_resp["status"], "ok", free_resp)
        self.assertTrue(free_resp["data"]["ok"])

        for route, data in (
            ("local/probe", {"backend": "comfyui"}),
            ("local/free-vram", {"backend": "sd_webui"}),
            ("comfyui/import-workflow", {"workflow": raw_sdxl, "probe_nodes": True}),
        ):
            response = await self.call(PREFIX + "/image/" + route,
                                       payload=json.dumps({**data, "clear_api_key": True}).encode())
            self.assertEqual(response["status"], "ok", route)
            self.assertEqual(fake_calls[-1][-1], {"clear_api_key": True})
        for invalid in ({"clear_api_key": "false"}, {"clear_api_key": True, "api_key": "example"}):
            bad = await self.call(PREFIX + "/image/local/probe",
                                  payload=json.dumps({"backend": "comfyui", **invalid}).encode())
            self.assertEqual(bad["message"], "model_request_invalid")

        # 5. Auth check rejects api_key:* identity on probe
        denied = await self.call(
            PREFIX + "/image/local/probe",
            payload=json.dumps({"backend": "comfyui"}).encode(),
            username="api_key:external",
        )
        self.assertEqual(denied["status"], "error")
        self.assertEqual(denied["message"], "dashboard_identity_required")

        # 6. GET /image-schema exposes updated SD WebUI Forge/Hires/Inpaint/Extension fields & ComfyUI template help
        schema_resp = await self.call(PREFIX + "/image-schema")
        self.assertEqual(schema_resp["status"], "ok", schema_resp)
        sd_fields = schema_resp["data"]["image_provider_group"]["sd_webui"]["fields"]
        for key in ("scheduler", "distilled_cfg_scale", "enable_hr", "hr_upscaler", "mask_blur", "inpaint_full_res", "adetailer_enabled", "ip_adapter_enabled"):
            self.assertIn(key, sd_fields)
        comfy_help = schema_resp["data"]["image_provider_group"]["comfyui"]["fields"]["workflow"]["help"]
        self.assertIn("模板", comfy_help)


if __name__ == "__main__":
    unittest.main()
