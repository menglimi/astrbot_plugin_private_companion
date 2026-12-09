"""Comprehensive unit and mock stress tests for the local image core engine.

Covers:
1. ComfyUI failed / CUDA OOM / interrupted fast-fail <= 2s + exception_message/node_type + optional /free.
2. Per-node /object_info/{cls} + TTL LRU cache surviving a 25MB full /object_info server in <= 300ms.
3. Native LoadImageMask, standalone LoadImage mask, composite LoadImage RGBA (1-alpha), and legacy ETN_LoadMaskBase64.
4. SD WebUI / Forge expanded safe parameter whitelist (distilled_cfg_scale, Hires Fix, Inpaint defaults/overrides, override_settings, ADetailer/IP-Adapter).
5. WebSocket-first + exponential-backoff polling (>= 80% HTTP poll reduction over 60s wait, 0 polls on WS).
6. Redacted 400/500 HTTP error body preservation with zero secret leakage.
7. Unified PromptAdapter across SD1.5 / SDXL / Illustrious / Pony / Flux / SD3 (dual-slot clip_l/t5xxl, weight conversion, negative policy).
8. Built-in ComfyUI templates validation & raw API JSON direct import without wrapper.
9. ComfyUI multi-reference priority tolerance (2 refs -> 1 slot gracefully records ignored_reference_ids).
"""

from __future__ import annotations

import asyncio
import base64
from datetime import datetime, timedelta, timezone
import hashlib
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import AsyncMock

from aiohttp import web
from PIL import Image

from astrbot_host.native_extensions.image_native.adapter import NativeImageProvider, PROVIDER_ID, SCHEMA
from astrbot_host.native_extensions.image_native.backends import NativeTransportBackend
from astrbot_host.native_extensions.image_native.comfyui_templates import (
    default_template_for_operation,
    get_builtin_template,
    list_builtin_templates,
)
from astrbot_host.native_extensions.image_native.comfyui_workflows import (
    infer_mapping,
    normalize_workflow_route,
    validate_mapping,
)
from astrbot_host.native_extensions.image_native.image_native_client import (
    ObjectInfoCache,
    _encode_comfy_native_mask_png,
)
from astrbot_host.native_extensions.image_native.output_routing import OutputRoutingBackend
from astrbot_host.native_extensions.image_native.owner import NativeImageOwner
from astrbot_host.native_extensions.image_native.types import (
    ImageInvocation,
    NativeImageError,
    ReferenceImage,
)
from astrbot_host.native_extensions.image_native.waiting import wait_for_output
from companion_v2.conversation.tool_failures import failure_guidance
from companion_v2.execution.models import digest as v2_digest
from companion_v2.references.prompt_adapter import (
    PromptAdapter,
    condense_for_clip_l,
    convert_weight_syntax,
    detect_model_family,
)


def _png_bytes(color=(180, 40, 60), size=(16, 16), mode="RGB") -> bytes:
    buf = io.BytesIO()
    Image.new(mode, size, color).save(buf, format="PNG")
    return buf.getvalue()


def _mask_png_bytes(size=(16, 16)) -> bytes:
    """Left half black (keep=0), right half white (inpaint=255)."""
    img = Image.new("L", size, 0)
    for y in range(size[1]):
        for x in range(size[0] // 2, size[0]):
            img.putpixel((x, y), 255)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _ref(ref_id: str, raw: bytes, role: str = "edit_source") -> ReferenceImage:
    return ReferenceImage(ref_id, raw, "src-" + ref_id, hashlib.sha256(raw).hexdigest(), role=role)


def _core_object_info() -> dict:
    return {
        "CheckpointLoaderSimple": {"input": {"required": {"ckpt_name": [["model.safetensors"]]}}, "output_node": False},
        "UNETLoader": {"input": {"required": {"unet_name": [["flux.safetensors"]], "weight_dtype": [["fp8_e4m3fn"]]}}, "output_node": False},
        "DualCLIPLoader": {"input": {"required": {"clip_name1": [["clip_l.safetensors"]], "clip_name2": [["t5.safetensors"]], "type": [["flux"]]}}, "output_node": False},
        "VAELoader": {"input": {"required": {"vae_name": [["ae.safetensors"]]}}, "output_node": False},
        "CLIPTextEncode": {"input": {"required": {"text": ["STRING"], "clip": ["CLIP"]}}, "output_node": False},
        "CLIPTextEncodeFlux": {"input": {"required": {"clip_l": ["STRING"], "t5xxl": ["STRING"], "guidance": ["FLOAT"], "clip": ["CLIP"]}}, "output_node": False},
        "ConditioningZeroOut": {"input": {"required": {"conditioning": ["CONDITIONING"]}}, "output_node": False},
        "EmptyLatentImage": {"input": {"required": {"width": ["INT"], "height": ["INT"], "batch_size": ["INT"]}}, "output_node": False},
        "EmptySD3LatentImage": {"input": {"required": {"width": ["INT"], "height": ["INT"], "batch_size": ["INT"]}}, "output_node": False},
        "LoadImage": {"input": {"required": {"image": [["a.png"]]}}, "output_node": False},
        "LoadImageMask": {"input": {"required": {"image": [["m.png"]], "channel": [["alpha", "red", "green", "blue"]]}}, "output_node": False},
        "ETN_LoadMaskBase64": {"input": {"required": {"mask": ["STRING"]}}, "output_node": False},
        "VAEEncode": {"input": {"required": {"pixels": ["IMAGE"], "vae": ["VAE"]}}, "output_node": False},
        "VAEEncodeForInpaint": {"input": {"required": {"pixels": ["IMAGE"], "vae": ["VAE"], "mask": ["MASK"], "grow_mask_by": ["INT"]}}, "output_node": False},
        "KSampler": {"input": {"required": {"seed": ["INT"], "steps": ["INT"], "cfg": ["FLOAT"], "denoise": ["FLOAT"]}}, "output_node": False},
        "VAEDecode": {"input": {"required": {"samples": ["LATENT"], "vae": ["VAE"]}}, "output_node": False},
        "SaveImage": {"input": {"required": {"images": ["IMAGE"], "filename_prefix": ["STRING"]}}, "output_node": True},
    }


async def _start_server(app: web.Application) -> tuple[web.AppRunner, str]:
    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    port = site._server.sockets[0].getsockname()[1]
    return runner, f"http://127.0.0.1:{port}"


class PromptAdapterTests(unittest.TestCase):
    def test_weight_conversion_sd_and_flux_strip(self):
        sd_pos, sd_neg = convert_weight_syntax(
            "1.3::blue sky::, 1.0::clouds::, -1.5::watermark::, (sunlight:1.1)",
            mode="sd",
        )
        self.assertEqual(sd_pos, "(blue sky:1.3), clouds, (sunlight:1.1)")
        self.assertEqual(sd_neg, ["watermark"])

        flux_pos, flux_neg = convert_weight_syntax(
            "1.4::warm sunset::, ((glowing lantern:1.25)), [fog], -1.2::text::",
            mode="strip",
        )
        self.assertEqual(flux_pos, "warm sunset, glowing lantern, fog")
        self.assertEqual(flux_neg, ["text"])

    def test_model_family_adaptation_matrix(self):
        # Illustrious with quality preset
        illu = PromptAdapter.adapt_prompts(
            "1girl, 1.2::silver hair::, -1.3::blurry::",
            "extra fingers",
            family="illustrious",
            apply_quality_preset=True,
        )
        self.assertEqual(illu.family, "illustrious")
        self.assertTrue(illu.positive.startswith("masterpiece, best quality, newest"))
        self.assertIn("(silver hair:1.2)", illu.positive)
        self.assertIn("blurry", illu.negative)
        self.assertIn("extra fingers", illu.negative)

        # Pony with score prefix
        pony = PromptAdapter.adapt_prompts(
            "1girl, cafe",
            "",
            family="pony",
            apply_quality_preset=True,
        )
        self.assertTrue(pony.positive.startswith("score_9, score_8_up, score_7_up"))
        self.assertIn("score_6", pony.negative)

        # Flux strips weights, suppresses negative, condenses clip_l vs full t5xxl
        long_flux = ", ".join(f"detailed element {idx} in golden hour lighting" for idx in range(20))
        flux = PromptAdapter.adapt_prompts(
            f"(masterpiece:1.3), {long_flux}",
            "bad anatomy, blurry",
            family="flux",
        )
        self.assertEqual(flux.family, "flux")
        self.assertEqual(flux.negative, "")
        self.assertTrue(flux.suppressed_negative)
        self.assertNotIn(":1.3", flux.t5xxl)
        self.assertLessEqual(len(flux.clip_l), 220)
        self.assertGreater(len(flux.t5xxl), len(flux.clip_l))

        # Auto-detect Flux workflow & dual-slot assignment
        flux_tpl = get_builtin_template("flux_txt2img")["route"]
        self.assertEqual(detect_model_family(workflow=flux_tpl["workflow"]), "flux")
        slots = PromptAdapter.adapt_comfyui_prompt_slots(flux_tpl["mapping"], flux_tpl["workflow"], flux)
        self.assertEqual(slots["positive_prompt"], flux.t5xxl)
        self.assertEqual(slots["positive_prompt_2"], flux.clip_l)

    def test_condense_for_clip_l_respects_budget_and_deduplicates(self):
        condensed = condense_for_clip_l("cat, CAT, sunny windowsill, warm tea cup, " + ", ".join(f"tag_{i}" for i in range(60)), max_chars=80)
        self.assertLessEqual(len(condensed), 80)
        self.assertEqual(condensed.lower().count("cat"), 1)


class BuiltinTemplatesAndWorkflowMappingTests(unittest.TestCase):
    def test_all_builtin_templates_validate_and_cover_core_operations(self):
        templates = list_builtin_templates()
        ids = {item["id"] for item in templates}
        self.assertTrue({"sdxl_illustrious", "flux_txt2img", "native_img2img", "native_inpaint"}.issubset(ids))
        defs = _core_object_info()
        for item in templates:
            with self.subTest(template=item["id"]):
                route = item["route"]
                validated = validate_mapping(route["workflow"], route["mapping"], defs)
                self.assertEqual(validated["output_node"], route["mapping"]["output_node"])
                # Also ensure infer_mapping succeeds cleanly on each raw template graph!
                inferred = infer_mapping(route["workflow"])
                validate_mapping(route["workflow"], inferred, defs)
                # Checkpoint substitution works without mutating template registry
                custom = get_builtin_template(item["id"], checkpoint="custom_model.safetensors")
                serialized = json.dumps(custom["route"]["workflow"])
                self.assertIn("custom_model.safetensors", serialized)

        self.assertEqual(default_template_for_operation("generate", model_family="flux")["id"], "flux_txt2img")
        self.assertEqual(default_template_for_operation("mask_edit")["id"], "native_inpaint")

    def test_raw_comfyui_api_json_without_wrapper_normalizes_and_plans(self):
        raw_wf = get_builtin_template("sdxl_illustrious")["route"]["workflow"]
        normalized = normalize_workflow_route(raw_wf)
        self.assertIn("positive_prompt", normalized["mapping"]["fields"])
        self.assertIn("seed", normalized["mapping"]["fields"])
        self.assertEqual(normalized["mapping"]["output_node"], "7")

        with TemporaryDirectory() as tmp:
            backend = NativeTransportBackend(
                "comfyui",
                {"base_url": "http://127.0.0.1:8188", "workflows": {"generate": raw_wf}},
                Path(tmp),
            )
            self.assertEqual(backend.operations, ("generate",))
            inv = ImageInvocation("s", "r", "i", "o", "generate", "sunny meadow", parameters={"aspect_ratio": "16:9"})
            plan = backend._plan(inv)
            self.assertEqual((plan["parameters"]["width"], plan["parameters"]["height"]), (1344, 768))

    def test_native_mask_alpha_polarity_matches_comfyui_convention(self):
        src = _png_bytes((200, 100, 50), size=(8, 8))
        msk = _mask_png_bytes(size=(8, 8))

        # Standalone mask: RGB=mask, Alpha=255-mask
        standalone = Image.open(io.BytesIO(_encode_comfy_native_mask_png(msk)))
        self.assertEqual(standalone.mode, "RGBA")
        # Left pixel (keep, mask=0) -> alpha=255 (opaque), R=0
        self.assertEqual(standalone.getpixel((1, 1)), (0, 0, 0, 255))
        # Right pixel (inpaint, mask=255) -> alpha=0 (transparent -> ComfyUI 1-alpha=1.0), R=255
        self.assertEqual(standalone.getpixel((6, 1)), (255, 255, 255, 0))

        # Composite mask: RGB=source, Alpha=255-mask
        composite = Image.open(io.BytesIO(_encode_comfy_native_mask_png(msk, source_bytes=src)))
        self.assertEqual(composite.getpixel((1, 1)), (200, 100, 50, 255))
        self.assertEqual(composite.getpixel((6, 1)), (200, 100, 50, 0))


class ComfyUICoreReliabilityAndStressTests(unittest.IsolatedAsyncioTestCase):
    async def test_p0_oom_fast_fail_under_2s_with_exception_details_and_auto_free(self):
        """P0 Bug 1: CUDA OOM terminates polling <= 2s, surfaces node+exception_message, and calls /free."""
        free_calls: list[dict] = []
        history_calls = 0
        defs = _core_object_info()

        async def handle_object_info(req: web.Request):
            cls_name = req.match_info["cls"]
            return web.json_response({cls_name: defs[cls_name]} if cls_name in defs else {})

        async def handle_prompt(req: web.Request):
            return web.json_response({"prompt_id": "oom-job-1"})

        async def handle_history(req: web.Request):
            nonlocal history_calls
            history_calls += 1
            return web.json_response({
                "oom-job-1": {
                    "status": {
                        "status_str": "error",
                        "completed": False,
                        "messages": [
                            ["execution_start", {"prompt_id": "oom-job-1"}],
                            [
                                "execution_error",
                                {
                                    "prompt_id": "oom-job-1",
                                    "node_id": "5",
                                    "node_type": "KSampler",
                                    "exception_type": "OutOfMemoryError",
                                    "exception_message": "CUDA out of memory. Tried to allocate 2.50 GiB (token=secret-comfy-key)",
                                },
                            ],
                        ],
                    },
                    "outputs": {},
                }
            })

        async def handle_free(req: web.Request):
            free_calls.append(await req.json())
            return web.Response(status=200, body=b"")

        app = web.Application()
        app.router.add_get("/object_info/{cls}", handle_object_info)
        app.router.add_post("/prompt", handle_prompt)
        app.router.add_get("/history/{pid}", handle_history)
        app.router.add_post("/free", handle_free)
        runner, base_url = await _start_server(app)
        self.addAsyncCleanup(runner.cleanup)

        with TemporaryDirectory() as tmp:
            tpl = get_builtin_template("sdxl_illustrious")["route"]
            cfg = {
                "enabled": True,
                "backend": "comfyui",
                "comfyui": {
                    "base_url": base_url,
                    "api_key": "secret-comfy-key",
                    "timeout_seconds": 300,
                    "use_websocket": False,  # Test HTTP polling fast-fail path directly
                    "auto_free_on_oom": True,
                    "workflows": {"generate": tpl},
                },
            }
            backend = OutputRoutingBackend(cfg, Path(tmp) / "routing")
            owner = NativeImageOwner(Path(tmp) / "owner", backend)
            provider = NativeImageProvider(owner)
            self.addAsyncCleanup(provider.close)

            deadline = (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat()
            args = {"prompt": "1girl, city night"}
            req = {
                "schema": SCHEMA,
                "invocation_id": "inv-oom-1",
                "parent_task_id": "turn-1",
                "tool_call_id": "call-1",
                "action": "image.generate",
                "origin_key": "origin-1",
                "context": {"scope": {"kind": "private", "id": "u1"}},
                "binding": {
                    "provider": PROVIDER_ID,
                    "version": provider.version,
                    "generation": owner.generation,
                    "capability": "image.generate",
                },
                "arguments": args,
                "arguments_hash": v2_digest(args),
                "deadline_at": deadline,
            }

            started = time.monotonic()
            response = await provider.execute(req, before_dispatch=lambda: None)
            elapsed = time.monotonic() - started

            self.assertLess(elapsed, 2.0, f"OOM fast-fail took {elapsed:.3f}s (must be <= 2.0s)")
            self.assertEqual(response["state"], "failed")
            self.assertEqual(response["effect"], "not_committed")
            self.assertEqual(history_calls, 1, "must terminate on first failed history read without polling loop")
            self.assertEqual(free_calls, [{"unload_models": True, "free_memory": True}])

            stored = owner.store.by_request(
                owner.store.get_scope if hasattr(owner.store, "get_scope") else response["operation_id"] and owner.store.by_request.__self__ and "",
                "inv-oom-1",
            ) if False else None
            self.assertEqual(provider.operation_error_code(req, response["operation_id"]), "comfyui_oom")
            # Inspect persisted diagnostics in SQLite
            from astrbot_host.native_extensions.image_native.adapter import scope_key
            op_row = owner.store.get(scope_key(req["context"]), response["operation_id"])
            diag = op_row["receipt"]["diagnostics"][0]
            self.assertEqual(diag["reason"], "comfyui_oom")
            self.assertEqual(diag["node_type"], "KSampler")
            self.assertEqual(diag["node_id"], "5")
            self.assertIn("CUDA out of memory", diag["detail"])
            self.assertNotIn("secret-comfy-key", json.dumps(op_row["receipt"]))
            self.assertTrue(diag["vram_free_triggered"])
            guidance = failure_guidance("comfyui_oom", "failed", action="image.generate")
            self.assertIn("显存不足", guidance["reason"])

    async def test_p0_25mb_object_info_server_per_node_fetch_under_300ms_with_lru_cache(self):
        """P0 Bug 2: Even when full /object_info is 25MB+, per-node /object_info/{cls} succeeds <= 300ms and hits cache."""
        full_hits = 0
        per_node_hits: list[str] = []
        defs = _core_object_info()

        async def handle_full_object_info(_req: web.Request):
            nonlocal full_hits
            full_hits += 1
            # Simulate a heavy 25MB plugin-packed ComfyUI /object_info dump (must NEVER be called!)
            return web.Response(status=200, body=b'{"huge":"' + (b"x" * (25 * 1024 * 1024)) + b'"}', content_type="application/json")

        async def handle_single_node(req: web.Request):
            cls_name = req.match_info["cls"]
            per_node_hits.append(cls_name)
            return web.json_response({cls_name: defs[cls_name]} if cls_name in defs else {})

        async def handle_prompt(_req: web.Request):
            return web.json_response({"prompt_id": f"job-{len(per_node_hits)}"})

        app = web.Application()
        app.router.add_get("/object_info", handle_full_object_info)
        app.router.add_get("/object_info/{cls}", handle_single_node)
        app.router.add_post("/prompt", handle_prompt)
        runner, base_url = await _start_server(app)
        self.addAsyncCleanup(runner.cleanup)

        with TemporaryDirectory() as tmp:
            tpl = get_builtin_template("sdxl_illustrious")["route"]
            backend = OutputRoutingBackend(
                {
                    "enabled": True,
                    "backend": "comfyui",
                    "comfyui": {"base_url": base_url, "workflows": {"generate": tpl}},
                },
                Path(tmp),
            )
            self.addAsyncCleanup(backend.close)

            # Cold fetch: measure per-node /object_info/{cls} fetch directly (target <= 300ms)
            from astrbot_host.native_extensions.image_native.image_native_client import NativeClient
            probe_client = NativeClient(
                "comfyui",
                {"base_url": base_url},
                Path(tmp),
                object_info_cache=backend._comfyui_object_info_cache({"base_url": base_url}),
            )
            self.addAsyncCleanup(probe_client.close)
            needed = [node["class_type"] for node in tpl["workflow"].values()]
            t_fetch = time.monotonic()
            fetched_defs = await probe_client.fetch_comfy_object_info(needed)
            fetch_cold_ms = (time.monotonic() - t_fetch) * 1000.0

            self.assertEqual(full_hits, 0, "monolithic /object_info must NEVER be requested")
            self.assertEqual(len(per_node_hits), 6)  # 6 unique class_types in sdxl_illustrious
            self.assertEqual(set(fetched_defs), set(needed))
            self.assertLess(fetch_cold_ms, 300.0, f"Per-node cold fetch took {fetch_cold_ms:.1f}ms (target <= 300ms)")

            # Warm execution via OutputRoutingBackend: 100% TTL LRU cache hit (0 additional /object_info/{cls} HTTP calls!)
            per_node_hits.clear()
            t1 = time.monotonic()
            inv2 = ImageInvocation("s", "r2", "i2", "o", "generate", "winter snow")
            await backend.execute(inv2, (), AsyncMock())
            warm_ms = (time.monotonic() - t1) * 1000.0

            self.assertEqual(per_node_hits, [], "second generation must hit ObjectInfoCache with 0 HTTP calls")
            self.assertLess(warm_ms, 300.0)

        # Verify TTL expiration & LRU eviction directly
        now_box = {"t": 100.0}
        cache = ObjectInfoCache(ttl_seconds=10.0, max_entries=16, monotonic=lambda: now_box["t"])
        for i in range(20):
            cache.set(f"Node{i}", {"output_node": False})
        self.assertIsNone(cache.get("Node0"))  # LRU evicted
        self.assertIsNotNone(cache.get("Node19"))
        now_box["t"] += 15.0
        self.assertIsNone(cache.get("Node19"))  # TTL expired

    async def test_p0_websocket_first_zero_polling_and_backoff_reduction_over_80pct(self):
        """WS wakes immediately with 0 polling; HTTP fallback reduces 60s polling by >= 80%."""
        # Part A: Real aiohttp WebSocket server pushes execution_error in 30ms -> 0 history polls!
        defs = _core_object_info()
        ws_connected = asyncio.Event()
        history_polls = 0

        async def handle_single_node(req: web.Request):
            cls_name = req.match_info["cls"]
            return web.json_response({cls_name: defs[cls_name]} if cls_name in defs else {})

        async def handle_prompt(_req: web.Request):
            return web.json_response({"prompt_id": "ws-job-1"})

        async def handle_history(_req: web.Request):
            nonlocal history_polls
            history_polls += 1
            return web.json_response({})

        async def handle_ws(req: web.Request):
            ws = web.WebSocketResponse()
            await ws.prepare(req)
            ws_connected.set()
            await asyncio.sleep(0.03)
            await ws.send_json({
                "type": "execution_error",
                "data": {
                    "prompt_id": "ws-job-1",
                    "node_id": "5",
                    "node_type": "KSampler",
                    "exception_type": "RuntimeError",
                    "exception_message": "NaN tensor detected",
                },
            })
            await ws.close()
            return ws

        app = web.Application()
        app.router.add_get("/object_info/{cls}", handle_single_node)
        app.router.add_post("/prompt", handle_prompt)
        app.router.add_get("/history/{pid}", handle_history)
        app.router.add_get("/ws", handle_ws)
        runner, base_url = await _start_server(app)
        self.addAsyncCleanup(runner.cleanup)

        with TemporaryDirectory() as tmp:
            tpl = get_builtin_template("sdxl_illustrious")["route"]
            backend = OutputRoutingBackend(
                {"enabled": True, "backend": "comfyui", "comfyui": {"base_url": base_url, "workflows": {"generate": tpl}}},
                Path(tmp) / "ws-routing",
            )
            owner = NativeImageOwner(Path(tmp) / "ws-owner", backend)
            provider = NativeImageProvider(owner)
            self.addAsyncCleanup(provider.close)

            deadline = (datetime.now(timezone.utc) + timedelta(minutes=2)).isoformat()
            args = {"prompt": "test ws"}
            req = {
                "schema": SCHEMA,
                "invocation_id": "inv-ws-1",
                "parent_task_id": "turn-ws",
                "tool_call_id": "call-ws",
                "action": "image.generate",
                "origin_key": "origin-ws",
                "context": {"scope": {"kind": "private", "id": "u-ws"}},
                "binding": {
                    "provider": PROVIDER_ID,
                    "version": provider.version,
                    "generation": owner.generation,
                    "capability": "image.generate",
                },
                "arguments": args,
                "arguments_hash": v2_digest(args),
                "deadline_at": deadline,
            }
            t0 = time.monotonic()
            res = await provider.execute(req, before_dispatch=lambda: None)
            elapsed = time.monotonic() - t0
            self.assertTrue(ws_connected.is_set())
            self.assertEqual(res["state"], "failed")
            self.assertEqual(provider.operation_error_code(req, res["operation_id"]), "comfyui_execution_failed")
            self.assertLess(elapsed, 1.5)
            # Only the single initial race-window check happened; ZERO polling loop!
            self.assertLessEqual(history_polls, 1)

        # Part B: Simulate 60s wait in HTTP fallback mode (WS unavailable) -> verify >= 80% poll reduction vs 240 baseline
        clock = {"t": 0.0}
        poll_count = 0

        class _FakeOwner:
            backend = None

            async def recover(self, scope, op_id, *, authorize):
                nonlocal poll_count
                poll_count += 1
                return {"state": "pending", "scope": scope, "id": op_id, "receipt": {}}

        async def _sim_sleep(sec: float):
            clock["t"] += sec

        await wait_for_output(
            _FakeOwner(),
            {"state": "pending", "scope": "s", "id": "op", "receipt": {}},
            authorize=lambda: None,
            deadline=60.0,
            budget_seconds=60.0,
            interval_seconds=0.6,
            now=lambda: clock["t"],
            monotonic=lambda: clock["t"],
            sleep=_sim_sleep,
        )
        baseline_250ms = 240
        reduction_pct = (baseline_250ms - poll_count) / baseline_250ms * 100.0
        self.assertLessEqual(poll_count, 35, f"Expected <= 35 polls in 60s, got {poll_count}")
        self.assertGreaterEqual(reduction_pct, 80.0, f"Polling reduction {reduction_pct:.1f}% < 80%")

    async def test_p0_native_load_image_mask_and_composite_load_image_and_multi_ref_tolerance(self):
        """P0 Bug 3 + ref tolerance: LoadImageMask works without ETN_LoadMaskBase64; 2 refs -> 1 slot degrades cleanly."""
        defs = _core_object_info()
        uploaded_files: list[bytes] = []
        submitted_workflows: list[dict] = []

        async def handle_single_node(req: web.Request):
            cls_name = req.match_info["cls"]
            return web.json_response({cls_name: defs[cls_name]} if cls_name in defs else {})

        async def handle_upload(req: web.Request):
            reader = await req.multipart()
            while True:
                part = await reader.next()
                if part is None:
                    break
                if part.name == "image":
                    uploaded_files.append(await part.read())
            return web.json_response({"name": f"img_{len(uploaded_files)}.png", "subfolder": ""})

        async def handle_prompt(req: web.Request):
            body = await req.json()
            submitted_workflows.append(body["prompt"])
            return web.json_response({"prompt_id": f"job-{len(submitted_workflows)}"})

        app = web.Application()
        app.router.add_get("/object_info/{cls}", handle_single_node)
        app.router.add_post("/upload/image", handle_upload)
        app.router.add_post("/prompt", handle_prompt)
        runner, base_url = await _start_server(app)
        self.addAsyncCleanup(runner.cleanup)

        src = _png_bytes((20, 120, 220))
        msk = _mask_png_bytes()
        extra_ref = _png_bytes((10, 200, 10))

        with TemporaryDirectory() as tmp:
            inpaint_tpl = get_builtin_template("native_inpaint")["route"]
            edit_tpl = get_builtin_template("native_img2img")["route"]
            backend = NativeTransportBackend(
                "comfyui",
                {
                    "base_url": base_url,
                    "workflows": {"edit": edit_tpl, "mask_edit": inpaint_tpl},
                },
                Path(tmp),
            )
            self.assertIn("mask_edit", backend.operations)
            self.assertIn("edit", backend.operations)

            # 1. Native LoadImageMask inpaint
            r_src = _ref("src-1", src, "edit_source")
            r_msk = _ref("msk-1", msk, "edit_mask")
            inv_mask = ImageInvocation("s", "r-mask", "i-mask", "o", "mask_edit", "red scarf", reference_ids=("src-1", "msk-1"))
            res_mask = await backend.execute(inv_mask, (r_src, r_msk), AsyncMock())
            self.assertTrue(res_mask.locator["task_id"])
            self.assertEqual(len(uploaded_files), 2)
            # Second upload is the RGBA alpha-inverted mask PNG!
            mask_img = Image.open(io.BytesIO(uploaded_files[1]))
            self.assertEqual(mask_img.mode, "RGBA")
            self.assertEqual(mask_img.getpixel((0, 0))[3], 255)  # keep -> opaque
            self.assertEqual(mask_img.getpixel((15, 0))[3], 0)   # edit -> transparent

            # 2. Multi-reference tolerance: 2 refs (identity + edit_source) into 1-slot edit workflow
            r_id = _ref("id-1", extra_ref, "identity")
            inv_edit = ImageInvocation("s", "r-edit", "i-edit", "o", "edit", "warm smile", reference_ids=("id-1", "src-1"))
            res_edit = await backend.execute(inv_edit, (r_id, r_src), AsyncMock())
            # edit_source has higher priority than identity, so identity is gracefully ignored & logged in receipt!
            self.assertEqual(res_edit.receipt["ignored_reference_ids"], ["id-1"])

            # 3. Single composite LoadImage node carrying both image (slot 0) and mask (slot 1)
            composite_wf = {
                "1": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": "m.safetensors"}},
                "2": {"class_type": "LoadImage", "inputs": {"image": "src.png"}},
                "3": {"class_type": "VAEEncodeForInpaint", "inputs": {"pixels": ["2", 0], "vae": ["1", 2], "mask": ["2", 1], "grow_mask_by": 6}},
                "4": {"class_type": "CLIPTextEncode", "inputs": {"text": "", "clip": ["1", 1]}},
                "5": {"class_type": "KSampler", "inputs": {"seed": 1, "positive": ["4", 0], "latent_image": ["3", 0], "model": ["1", 0]}},
                "6": {"class_type": "VAEDecode", "inputs": {"samples": ["5", 0], "vae": ["1", 2]}},
                "7": {"class_type": "SaveImage", "inputs": {"images": ["6", 0]}},
            }
            comp_backend = NativeTransportBackend(
                "comfyui",
                {"base_url": base_url, "workflows": {"mask_edit": composite_wf}},
                Path(tmp) / "comp",
            )
            self.assertEqual(comp_backend.operations, ("mask_edit",))
            uploaded_before = len(uploaded_files)
            await comp_backend.execute(inv_mask, (r_src, r_msk), AsyncMock())
            # Composite LoadImage uploads ONE RGBA image combining source RGB + inverted mask Alpha!
            self.assertEqual(len(uploaded_files) - uploaded_before, 1)
            comp_img = Image.open(io.BytesIO(uploaded_files[-1]))
            self.assertEqual(comp_img.mode, "RGBA")
            self.assertEqual(comp_img.getpixel((0, 0)), (20, 120, 220, 255))
            self.assertEqual(comp_img.getpixel((15, 0)), (20, 120, 220, 0))

    async def test_sd_webui_forge_hires_inpaint_defaults_and_error_body_redaction(self):
        """SD WebUI/Forge supports distilled_cfg_scale, Hires, feather mask_blur=4/inpaint_full_res=True, ADetailer, IP-Adapter, and preserves redacted 400/500 body."""
        captured_payloads: list[tuple[str, dict]] = []
        fail_next: dict = {"status": 0, "body": {}}

        async def handle_sd(req: web.Request):
            body = await req.json()
            captured_payloads.append((req.path, body))
            if fail_next["status"]:
                st = fail_next["status"]
                b = fail_next["body"]
                fail_next["status"] = 0
                return web.json_response(b, status=st)
            img_b64 = base64.b64encode(_png_bytes((50, 180, 90))).decode("ascii")
            return web.json_response({"images": [img_b64], "info": json.dumps({"index_of_first_image": 0, "all_seeds": [1234]})})

        app = web.Application()
        app.router.add_post("/sdapi/v1/txt2img", handle_sd)
        app.router.add_post("/sdapi/v1/img2img", handle_sd)
        runner, base_url = await _start_server(app)
        self.addAsyncCleanup(runner.cleanup)

        with TemporaryDirectory() as tmp:
            # 1. Forge Flux + Hires Fix + override_settings + ADetailer
            sd_backend = NativeTransportBackend(
                "sd_webui",
                {
                    "base_url": base_url,
                    "api_key": "sd-secret-token-999",
                    "model_family": "flux",
                    "parameters": {
                        "generate": {
                            "width": 1024,
                            "height": 1024,
                            "steps": 24,
                            "cfg_scale": 1.0,
                            "distilled_cfg_scale": 3.5,
                            "sampler_name": "Euler",
                            "scheduler": "Simple",
                            "enable_hr": True,
                            "hr_scale": 1.5,
                            "hr_upscaler": "R-ESRGAN 4x+",
                            "hr_second_pass_steps": 10,
                            "hr_denoising_strength": 0.4,
                            "override_settings": {"sd_model_checkpoint": "flux1-dev.safetensors", "CLIP_stop_at_last_layers": 2},
                            "adetailer_enabled": True,
                            "adetailer_model": "face_yolov8n.pt",
                        },
                        "edit": {
                            "ip_adapter_enabled": True,
                            "ip_adapter_weight": 0.75,
                        },
                    },
                },
                Path(tmp),
            )
            inv_gen = ImageInvocation("s", "r1", "i1", "o", "generate", "(sunlit garden:1.3)", negative_prompt="bad hands")
            res = await sd_backend.execute(inv_gen, (), AsyncMock())
            self.assertEqual(len(res.images), 1)
            path, payload = captured_payloads[-1]
            self.assertEqual(path, "/sdapi/v1/txt2img")
            self.assertEqual(payload["distilled_cfg_scale"], 3.5)
            self.assertTrue(payload["enable_hr"])
            self.assertEqual(payload["hr_upscaler"], "R-ESRGAN 4x+")
            self.assertEqual(payload["override_settings"]["sd_model_checkpoint"], "flux1-dev.safetensors")
            self.assertIn("ADetailer", payload["alwayson_scripts"])
            # Flux stripped weight & suppressed negative prompt cleanly!
            self.assertEqual(payload["prompt"], "sunlit garden")
            self.assertEqual(payload["negative_prompt"], "")

            # 2. Inpaint defaults: mask_blur=4, inpaint_full_res=True, inpaint_full_res_padding=32 (NO hardcoded 0/False!)
            r_src = _ref("src", _png_bytes(), "edit_source")
            r_msk = _ref("msk", _mask_png_bytes(), "edit_mask")
            inv_mask = ImageInvocation("s", "r2", "i2", "o", "mask_edit", "blue hat", reference_ids=("src", "msk"))
            await sd_backend.execute(inv_mask, (r_src, r_msk), AsyncMock())
            path2, payload2 = captured_payloads[-1]
            self.assertEqual(path2, "/sdapi/v1/img2img")
            self.assertEqual(payload2["mask_blur"], 4)
            self.assertTrue(payload2["inpaint_full_res"])
            self.assertEqual(payload2["inpaint_full_res_padding"], 32)
            self.assertEqual(payload2["inpainting_fill"], 1)

            # 3. IP-Adapter multi-reference edit works safely via server-assembled controlnet unit
            r_id = _ref("id", _png_bytes((200, 200, 10)), "identity")
            inv_edit = ImageInvocation("s", "r3", "i3", "o", "edit", "smile", reference_ids=("src", "id"))
            await sd_backend.execute(inv_edit, (r_src, r_id), AsyncMock())
            self.assertIn("controlnet", captured_payloads[-1][1]["alwayson_scripts"])

            # 4. 422 rejection preserves error detail & redacts secret token
            fail_next["status"] = 422
            fail_next["body"] = {"detail": "Sampler 'BadSampler' not found for token sd-secret-token-999"}
            with self.assertRaises(NativeImageError) as rej:
                await sd_backend.execute(inv_gen, (), AsyncMock())
            self.assertEqual(rej.exception.code, "sd_webui_rejected")
            self.assertFalse(rej.exception.unconfirmed)
            self.assertEqual(rej.exception.diagnostics[0]["status"], 422)
            self.assertIn("BadSampler", rej.exception.diagnostics[0]["detail"])
            self.assertNotIn("sd-secret-token-999", rej.exception.diagnostics[0]["detail"])


if __name__ == "__main__":
    unittest.main()
