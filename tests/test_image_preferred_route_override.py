"""Regression tests for per-call preferred_route override on image.generate / image.edit."""

from __future__ import annotations

import base64
from datetime import datetime, timedelta, timezone
import hashlib
import json
import logging
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, patch

from tests import astrbot_data_root  # noqa: F401
from astrbot.core.provider.entities import ProviderRequest
from astrbot_host.core_reply_image_prompt import (
    core_image_tool_contract,
    core_image_tools,
    inject_core_image_prompt,
    resolve_identity_reference_call,
)
from astrbot_host.core_reply_tools import CoreReplyFunctionTool, apply_kv_safe_tool_discovery
from astrbot_host.kv_prefix_drift_guard import fingerprint_tools
from astrbot_host.native_extensions import NativeExtensionRegistry
from astrbot_host.native_extensions.builtins import BundledNativeLease
from astrbot_host.native_extensions.image_native.adapter import (
    PLUGIN_ID,
    PROVIDER_ID,
    SCHEMA,
    NativeImageProvider,
)
from astrbot_host.native_extensions.image_native.backends import NativeTransportBackend
from astrbot_host.native_extensions.image_native.extension import ImageExtensionAPI
from astrbot_host.native_extensions.image_native.output_routing import (
    OutputRoutingBackend,
    resolve_preferred_route,
)
from astrbot_host.native_extensions.image_native.owner import NativeImageOwner
from astrbot_host.native_extensions.image_native.types import (
    MAX_PREFERRED_ROUTE_CHARS,
    BackendResult,
    ImageInvocation,
    NativeImageError,
    ReferenceImage,
    normalize_preferred_route,
)
from companion_v2.capabilities.models import FurnitureDescriptor
from companion_v2.capabilities.native import parse_manifest
from companion_v2.configuration.models import ConfigLayer, ConfigTarget
from companion_v2.conversation.media.output_settings import (
    DEFAULTS,
    GROUP as IMAGE_OUTPUT_GROUP,
    ImageOutputConfigurationOwner,
    apply_nai_prompts,
    apply_prompts,
    configuration_fields as image_output_fields,
)
from companion_v2.conversation.external_tools import ExternalToolInvocation
from companion_v2.conversation.tool_failures import retry_disposition_for
from companion_v2.execution.models import (
    TaskContext,
    digest as v2_digest,
    encode,
)
from companion_v2.foundation.refs import AudienceRef, ScopeKind, ScopeRef, SubjectKind, SubjectRef
from companion_v2.product import PRODUCT_VERSION
from companion_v2.storage.runtime import StorageRuntime
from tests.test_conversation_images import image_bytes


class _FakeHTTPResponse:
    def __init__(self, payload: dict, status: int = 200):
        self.status = status
        self.headers = {}
        raw = json.dumps(payload).encode("utf-8")

        async def _chunks(_size: int):
            yield raw

        self.content = NS(iter_chunked=_chunks)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    async def read(self):
        return b""


class _FakeHTTPSession:
    def __init__(self, captured: list[dict], *, png_bytes: bytes, status_by_host: dict[str, int] | None = None):
        self._captured = captured
        self._png_b64 = base64.b64encode(png_bytes).decode("ascii")
        self._status_by_host = status_by_host or {}

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    def post(self, url, **kwargs):
        record = {"url": url, "json": kwargs.get("json"), "form_fields": None}
        data = kwargs.get("data")
        if data is not None and hasattr(data, "_fields"):
            fields = {}
            for type_options, _headers, value in data._fields:
                name = type_options.get("name")
                if isinstance(value, str):
                    fields[name] = value
            record["form_fields"] = fields
        self._captured.append(record)
        for marker, status in self._status_by_host.items():
            if marker in url and status >= 300:
                return _FakeHTTPResponse({"error": {"message": f"endpoint refusal {status}"}}, status=status)
        return _FakeHTTPResponse({"data": [{"b64_json": self._png_b64}]})


class PreferredRouteNormalizationAndSchemaTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temporary = TemporaryDirectory(prefix="pref-route-schema-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.invocations: list[ImageInvocation] = []
        self.png = image_bytes("green")

        class _CaptureBackend:
            operations = ("generate", "edit", "mask_edit")
            config = {}

            def __init__(self, outer):
                self.outer = outer

            async def execute(self, invocation, references, before_dispatch):
                await before_dispatch()
                self.outer.invocations.append(invocation)
                return BackendResult(
                    (self.outer.png,),
                    receipt={"backend": "online_api", "endpoint_id": "primary-flare",
                             "model": "gpt-image-1", "route_id": "online:primary-flare"},
                )

            async def close(self):
                pass

        self.owner = NativeImageOwner(self.root / "store", _CaptureBackend(self))
        self.provider = NativeImageProvider(self.owner)
        self.addAsyncCleanup(self.provider.close)

    def _build_request(self, action: str, arguments: dict, *, invocation_id: str = "inv-1") -> dict:
        deadline = (datetime.now(timezone.utc) + timedelta(minutes=2)).isoformat()
        return {
            "schema": SCHEMA,
            "invocation_id": invocation_id,
            "parent_task_id": "turn-1",
            "tool_call_id": "call-1",
            "action": action,
            "origin_key": "origin-1",
            "context": {"scope": {"kind": "private", "id": "u1"}},
            "binding": {
                "provider": PROVIDER_ID,
                "version": self.provider.version,
                "generation": self.owner.generation,
                "capability": action,
            },
            "arguments": arguments,
            "arguments_hash": v2_digest(arguments),
            "deadline_at": deadline,
        }

    def test_resolve_preferred_route_matching_and_unambiguous_aliases(self):
        routes = ["online:primary-flare", "online:backup-ep", "nai", "comfyui", "sd_webui"]
        self.assertEqual(resolve_preferred_route("nai", routes), "nai")
        self.assertEqual(resolve_preferred_route("NAI", routes), "nai")
        self.assertEqual(resolve_preferred_route("novelai", routes), "nai")
        self.assertEqual(resolve_preferred_route("Novel-AI", routes), "nai")
        self.assertEqual(resolve_preferred_route("comfy-ui", routes), "comfyui")
        self.assertEqual(resolve_preferred_route("sd-webui", routes), "sd_webui")
        self.assertEqual(resolve_preferred_route("sdwebui", routes), "sd_webui")
        self.assertEqual(resolve_preferred_route("online:primary-flare", routes), "online:primary-flare")
        self.assertEqual(resolve_preferred_route("primary-flare", routes), "online:primary-flare")
        self.assertEqual(resolve_preferred_route("BACKUP-EP", routes), "online:backup-ep")
        self.assertIsNone(resolve_preferred_route("", routes))
        self.assertIsNone(resolve_preferred_route("   ", routes))
        self.assertIsNone(resolve_preferred_route("unknown-backend", routes))
        # Ambiguous case-insensitive short IDs must not guess.
        self.assertIsNone(resolve_preferred_route("ALPHA", ["online:Alpha", "online:alpha"]))
        self.assertEqual(resolve_preferred_route("Alpha", ["online:Alpha", "online:alpha"]), "online:Alpha")

    def test_validation_rules_and_tool_failure_disposition(self):
        self.assertEqual(normalize_preferred_route(""), "")
        self.assertEqual(normalize_preferred_route("   "), "")
        self.assertEqual(normalize_preferred_route("  nai  "), "nai")
        self.assertEqual(normalize_preferred_route("a" * MAX_PREFERRED_ROUTE_CHARS), "a" * MAX_PREFERRED_ROUTE_CHARS)
        for bad in (123, True, None, ["nai"], {"route": "nai"}, "a" * (MAX_PREFERRED_ROUTE_CHARS + 1), "nai\nfoo", "nai\x00"):
            with self.subTest(bad=bad), self.assertRaises(NativeImageError) as exc:
                normalize_preferred_route(bad)
            self.assertEqual(exc.exception.code, "invalid_preferred_route")
            self.assertFalse(exc.exception.unconfirmed)
        self.assertEqual(retry_disposition_for("invalid_preferred_route", "failed"), "input_invalid")

        inv_blank = ImageInvocation("s", "r1", "i1", "o", "generate", "cat", parameters={"preferred_route": "   "})
        self.assertNotIn("preferred_route", inv_blank.parameters)
        inv_set = ImageInvocation("s", "r2", "i2", "o", "edit", "cat", parameters={"preferred_route": " nai "})
        self.assertEqual(inv_set.parameters["preferred_route"], "nai")
        with self.assertRaises(NativeImageError) as mask_exc:
            ImageInvocation("s", "r3", "i3", "o", "mask_edit", "fix", parameters={"preferred_route": "nai"})
        self.assertEqual(mask_exc.exception.code, "unsupported_image_parameter")

    async def test_manifest_and_provider_forward_preferred_route_only_for_generate_and_edit(self):
        manifest = self.provider.manifest()
        parse_manifest(manifest, plugin_id=PLUGIN_ID, version=self.provider.version)
        tools = {tool["action"]: tool for tool in manifest["tools"]}
        for action in ("image.generate", "image.edit"):
            props = tools[action]["parameters"]["properties"]
            self.assertIn("preferred_route", props)
            self.assertEqual(props["preferred_route"]["type"], "string")
            self.assertNotIn("preferred_route", tools[action]["parameters"]["required"])
            self.assertIn("Danbooru", props["preferred_route"]["description"])
            self.assertIn("留空", props["preferred_route"]["description"])
        self.assertNotIn("preferred_route", tools["image.mask_edit"]["parameters"]["properties"])

        async def allow():
            return None

        res_blank = await self.provider.execute(
            self._build_request("image.generate", {"prompt": "cafe", "preferred_route": "   "}, invocation_id="inv-blank"),
            before_dispatch=allow,
        )
        self.assertEqual(res_blank["state"], "succeeded")
        self.assertEqual(dict(self.invocations[-1].parameters), {})
        self.assertEqual(res_blank["result"]["route_id"], "online:primary-flare")
        self.assertEqual(res_blank["result"]["backend"], "online_api")
        self.assertEqual(res_blank["result"]["model"], "gpt-image-1")

        res_nai = await self.provider.execute(
            self._build_request("image.generate", {"prompt": "1girl, cafe", "preferred_route": " nai "}, invocation_id="inv-nai"),
            before_dispatch=allow,
        )
        self.assertEqual(res_nai["state"], "succeeded")
        self.assertEqual(dict(self.invocations[-1].parameters), {"preferred_route": "nai"})

        dispatched = False

        async def track_dispatch():
            nonlocal dispatched
            dispatched = True

        for bad_val in (42, "x" * 65):
            with self.subTest(bad_val=bad_val), self.assertRaises(NativeImageError) as exc:
                await self.provider.execute(
                    self._build_request("image.generate", {"prompt": "cafe", "preferred_route": bad_val}, invocation_id=f"inv-bad-{bad_val}"),
                    before_dispatch=track_dispatch,
                )
            self.assertEqual(exc.exception.code, "invalid_preferred_route")
            self.assertFalse(exc.exception.unconfirmed)
        with self.assertRaises(NativeImageError) as mask_exc:
            await self.provider.execute(
                self._build_request("image.mask_edit", {"prompt": "fix", "source_index": 0, "mask_index": 1, "preferred_route": "nai"}, invocation_id="inv-mask"),
                before_dispatch=track_dispatch,
            )
        self.assertEqual(mask_exc.exception.code, "invalid_image_arguments")
        self.assertFalse(dispatched)

    def test_identity_reference_promotion_preserves_preferred_route(self):
        session = NS(
            state={
                "_image_reference_material": {
                    "references": [{"id": "base-id", "roles": ["identity"], "usage": {"base_identity": True}}],
                },
            },
            catalog=lambda: (
                NS(spec=NS(action="image.generate")),
                NS(spec=NS(action="image.edit")),
            ),
        )
        action, args = resolve_identity_reference_call(
            session,
            "image.generate",
            {"prompt": "1girl, smiling, cafe", "subject_mode": "character", "preferred_route": "nai"},
        )
        self.assertEqual(action, "image.edit")
        self.assertEqual(args["preferred_route"], "nai")
        self.assertEqual(args["reference_ids"], ["base-id"])


class PreferredRouteRoutingAndPromptIsolationTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temporary = TemporaryDirectory(prefix="pref-route-exec-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.nai_available = True
        self.nai_requests: list[dict] = []
        self.nai_result_override = None
        self.nai_model = "nai-diffusion-5-full"
        self.online_requests: list[dict] = []
        self.png_online = image_bytes("red")
        self.png_nai = image_bytes("blue")
        self.fences = 0

        async def _nai_generate(_owner, request):
            self.nai_requests.append(dict(request))
            if self.nai_result_override is not None:
                return self.nai_result_override
            out = self.root / f"nai-{len(self.nai_requests)}.png"
            out.write_bytes(self.png_nai)
            return {"handled": True, "image_path": str(out), "metadata": {"model": self.nai_model}}

        self.nai_api = NS(
            status=lambda: {
                "call_mode": "novelai",
                "reference_supported": True,
                "default_model": self.nai_model,
                "prompt_format": "nai tag模式",
                "operations": ["generate", "edit"],
            },
            capability_status=lambda _owner: {
                "available": self.nai_available,
                "operations": ["generate", "edit"] if self.nai_available else [],
                "reason": "ready" if self.nai_available else "disabled",
            },
            generate_for_companion=AsyncMock(side_effect=_nai_generate),
        )
        self.nai_metadata = NS(activated=True, star_cls=NS(extension_api=self.nai_api))
        self.context = NS(get_registered_star=lambda _name: self.nai_metadata)

    async def _dispatch(self):
        self.fences += 1

    def _router_config(self, *, generate_routes, edit_routes=None, extra_endpoints=()):
        endpoints = [
            {
                "id": "primary-flare",
                "name": "Flare",
                "enabled": True,
                "platform": "openai",
                "model": "gpt-image-flare",
                "width": 1024,
                "height": 1024,
                "base_url": "https://flare.example.test/v1",
                "timeout_seconds": 60,
                "max_reference_images": 4,
            },
            {
                "id": "backup-ep",
                "name": "Backup",
                "enabled": True,
                "platform": "openai",
                "model": "gpt-image-backup",
                "width": 1024,
                "height": 1024,
                "base_url": "https://backup.example.test/v1",
                "timeout_seconds": 60,
                "max_reference_images": 4,
            },
            {
                "id": "disabled-ep",
                "name": "Disabled",
                "enabled": False,
                "platform": "openai",
                "model": "gpt-image-off",
                "width": 1024,
                "height": 1024,
                "base_url": "https://disabled.example.test/v1",
                "timeout_seconds": 60,
                "max_reference_images": 4,
            },
            *extra_endpoints,
        ]
        return {
            "enabled": True,
            "backend": "auto",
            "endpoints": endpoints,
            "operation_routes": {
                "generate": list(generate_routes),
                "edit": list(edit_routes if edit_routes is not None else generate_routes),
            },
            "network": {},
            "sd_webui": {},
            "comfyui": {},
        }

    def _preferences(self, *, apply_style_prompt_to_nai: bool = False, prompt_format: str = "natural"):
        return {
            **DEFAULTS,
            "prompt_format": prompt_format,
            "style": "realistic",
            "style_prompt": "电影感自然光写实人像摄影，胶片颗粒质感",
            "apply_style_prompt_to_nai": apply_style_prompt_to_nai,
            "text2img_fixed_prompt": "clean composition, environmental storytelling",
            "edit_fixed_prompt": "preserve character identity",
            "negative_mode": "safe_default",
        }

    def _build_envelope(self, arguments: dict, action: str, prefs: dict) -> dict:
        std = apply_prompts(arguments, action, prefs)
        nai = apply_nai_prompts(arguments, action, prefs)
        return {
            "arguments": arguments,
            "image_prompt": {"positive": std["prompt"], "negative": std["negative_prompt"]},
            "nai_prompt": nai,
            "image_intent": {
                "subject_mode": arguments.get("subject_mode", "character"),
                "preserve_source_style": arguments.get("subject_mode") == "edit_preserve",
                "allow_fallback_references": arguments.get("subject_mode", "character") == "character",
            },
        }

    async def test_omitted_preferred_route_keeps_default_priority_order(self):
        router = OutputRoutingBackend(
            self._router_config(generate_routes=["online:primary-flare", "nai"]),
            self.root / "routes",
            context=self.context,
        )
        prefs = self._preferences(apply_style_prompt_to_nai=False, prompt_format="natural")
        args = {"prompt": "a quiet cafe window at sunset", "subject_mode": "character"}
        inv = ImageInvocation("s", "r-default", "i-default", "o", "generate", args["prompt"],
                              envelope=self._build_envelope(args, "image.generate", prefs))
        fake_session = _FakeHTTPSession(self.online_requests, png_bytes=self.png_online)
        with patch("astrbot_host.native_extensions.image_native.output_routing.aiohttp.ClientSession", return_value=fake_session):
            res = await router.execute(inv, (), self._dispatch)
        self.assertEqual(len(self.online_requests), 1)
        self.assertEqual(len(self.nai_requests), 0)
        self.assertIn("flare.example.test", self.online_requests[0]["url"])
        self.assertIn("photorealistic", self.online_requests[0]["json"]["prompt"])
        self.assertIn("电影感自然光写实人像摄影", self.online_requests[0]["json"]["prompt"])
        self.assertEqual(res.receipt["backend"], "online_api")
        self.assertEqual(res.receipt["endpoint_id"], "primary-flare")
        self.assertEqual(res.receipt["model"], "gpt-image-flare")
        self.assertEqual(res.receipt["route_id"], "online:primary-flare")
        self.assertNotIn("preferred_route_requested", res.receipt)

    async def test_preferred_route_nai_promotes_to_first_and_respects_apply_style_prompt_to_nai(self):
        router = OutputRoutingBackend(
            self._router_config(generate_routes=["online:primary-flare", "nai"]),
            self.root / "routes",
            context=self.context,
        )
        prefs_off = self._preferences(apply_style_prompt_to_nai=False, prompt_format="natural")
        args = {"prompt": "1girl, silver hair, sunlit cafe window", "subject_mode": "character", "preferred_route": "novelai"}
        inv = ImageInvocation(
            "s", "r-nai", "i-nai", "o", "generate", args["prompt"],
            parameters={"preferred_route": "novelai"},
            envelope=self._build_envelope(args, "image.generate", prefs_off),
        )
        fake_session = _FakeHTTPSession(self.online_requests, png_bytes=self.png_online)
        with self.assertLogs("astrbot_host.native_extensions.image_native.output_routing", level=logging.INFO) as logs, \
                patch("astrbot_host.native_extensions.image_native.output_routing.aiohttp.ClientSession", return_value=fake_session):
            res = await router.execute(inv, (), self._dispatch)
        self.assertEqual(len(self.online_requests), 0)
        self.assertEqual(len(self.nai_requests), 1)
        sent_prompt = self.nai_requests[0]["prompt_text"]
        self.assertIn("1girl, silver hair, sunlit cafe window", sent_prompt)
        # Must NOT pollute NAI prompt with online style_prompt, preset style, or natural newline delimiter!
        self.assertNotIn("电影感自然光写实人像摄影", sent_prompt)
        self.assertNotIn("photorealistic", sent_prompt)
        self.assertNotIn("\n", sent_prompt)
        self.assertEqual(self.nai_requests[0]["negative"], "")
        self.assertEqual(self.nai_requests[0]["negative_mode"], "merge")
        self.assertEqual(res.receipt["backend"], "nai")
        self.assertEqual(res.receipt["route_id"], "nai")
        self.assertEqual(res.receipt["model"], self.nai_model)
        self.assertEqual(res.receipt["preferred_route_requested"], "novelai")
        self.assertEqual(res.receipt["preferred_route_matched"], "nai")
        self.assertTrue(res.receipt["preferred_route_hit"])
        joined_logs = "\n".join(logs.output)
        self.assertIn("route=nai", joined_logs)
        self.assertIn(f"model={self.nai_model}", joined_logs)

        # When apply_style_prompt_to_nai=True, style_prompt IS forwarded to NAI cleanly (without preset style).
        prefs_on = self._preferences(apply_style_prompt_to_nai=True, prompt_format="natural")
        inv_on = ImageInvocation(
            "s", "r-nai-on", "i-nai-on", "o", "generate", args["prompt"],
            parameters={"preferred_route": "nai"},
            envelope=self._build_envelope(args, "image.generate", prefs_on),
        )
        await router.execute(inv_on, (), self._dispatch)
        self.assertIn("电影感自然光写实人像摄影", self.nai_requests[-1]["prompt_text"])
        self.assertNotIn("photorealistic", self.nai_requests[-1]["prompt_text"])

    async def test_preferred_route_online_id_and_short_id_override_default_nai(self):
        router = OutputRoutingBackend(
            self._router_config(generate_routes=["nai", "online:primary-flare", "online:backup-ep"]),
            self.root / "routes",
            context=self.context,
        )
        prefs = self._preferences(apply_style_prompt_to_nai=False, prompt_format="nai")
        for req_route, expected_id, expected_host, expected_model in (
            ("online:backup-ep", "online:backup-ep", "backup.example.test", "gpt-image-backup"),
            ("primary-flare", "online:primary-flare", "flare.example.test", "gpt-image-flare"),
        ):
            with self.subTest(req_route=req_route):
                self.online_requests.clear()
                self.nai_requests.clear()
                args = {"prompt": "warm street lantern", "subject_mode": "scene_only", "preferred_route": req_route}
                inv = ImageInvocation(
                    "s", f"r-{req_route}", f"i-{req_route}", "o", "generate", args["prompt"],
                    parameters={"preferred_route": req_route},
                    envelope=self._build_envelope(args, "image.generate", prefs),
                )
                fake_session = _FakeHTTPSession(self.online_requests, png_bytes=self.png_online)
                with patch("astrbot_host.native_extensions.image_native.output_routing.aiohttp.ClientSession", return_value=fake_session):
                    res = await router.execute(inv, (), self._dispatch)
                self.assertEqual(len(self.nai_requests), 0)
                self.assertEqual(len(self.online_requests), 1)
                self.assertIn(expected_host, self.online_requests[0]["url"])
                # Non-NAI effective route receives companion style + style_prompt!
                self.assertIn("photorealistic", self.online_requests[0]["json"]["prompt"])
                self.assertIn("电影感自然光写实人像摄影", self.online_requests[0]["json"]["prompt"])
                self.assertEqual(res.receipt["route_id"], expected_id)
                self.assertEqual(res.receipt["model"], expected_model)
                self.assertTrue(res.receipt["preferred_route_hit"])

    async def test_preferred_route_temporary_failure_falls_back_seamlessly_to_next_route(self):
        # Case 1: preferred NAI is temporarily unavailable -> falls back to online primary-flare with online prompt.
        router = OutputRoutingBackend(
            self._router_config(generate_routes=["online:primary-flare", "nai"]),
            self.root / "routes",
            context=self.context,
        )
        self.nai_available = False
        prefs = self._preferences(apply_style_prompt_to_nai=False, prompt_format="natural")
        args = {"prompt": "1girl, cafe window", "subject_mode": "character", "preferred_route": "nai"}
        inv = ImageInvocation(
            "s", "r-fb-1", "i-fb-1", "o", "generate", args["prompt"],
            parameters={"preferred_route": "nai"},
            envelope=self._build_envelope(args, "image.generate", prefs),
        )
        fake_session = _FakeHTTPSession(self.online_requests, png_bytes=self.png_online)
        with patch("astrbot_host.native_extensions.image_native.output_routing.aiohttp.ClientSession", return_value=fake_session):
            res = await router.execute(inv, (), self._dispatch)
        self.assertEqual(len(self.nai_requests), 0)
        self.assertEqual(len(self.online_requests), 1)
        self.assertIn("电影感自然光写实人像摄影", self.online_requests[0]["json"]["prompt"])
        self.assertEqual(res.receipt["route_id"], "online:primary-flare")
        self.assertEqual(res.receipt["preferred_route_requested"], "nai")
        self.assertEqual(res.receipt["preferred_route_matched"], "nai")
        self.assertFalse(res.receipt["preferred_route_hit"])

        # Case 2: preferred online endpoint refuses with switchable 429 -> falls back to NAI with clean nai_prompt.
        self.nai_available = True
        self.online_requests.clear()
        router2 = OutputRoutingBackend(
            self._router_config(generate_routes=["nai", "online:backup-ep"]),
            self.root / "routes",
            context=self.context,
        )
        args2 = {"prompt": "1girl, rooftop twilight", "subject_mode": "character", "preferred_route": "online:backup-ep"}
        inv2 = ImageInvocation(
            "s", "r-fb-2", "i-fb-2", "o", "generate", args2["prompt"],
            parameters={"preferred_route": "online:backup-ep"},
            envelope=self._build_envelope(args2, "image.generate", prefs),
        )
        failing_session = _FakeHTTPSession(
            self.online_requests,
            png_bytes=self.png_online,
            status_by_host={"backup.example.test": 429},
        )
        with patch("astrbot_host.native_extensions.image_native.output_routing.aiohttp.ClientSession", return_value=failing_session):
            res2 = await router2.execute(inv2, (), self._dispatch)
        self.assertEqual(len(self.online_requests), 1)
        self.assertEqual(len(self.nai_requests), 1)
        self.assertNotIn("电影感自然光写实人像摄影", self.nai_requests[0]["prompt_text"])
        self.assertEqual(res2.receipt["route_id"], "nai")
        self.assertEqual(res2.receipt["preferred_route_matched"], "online:backup-ep")
        self.assertFalse(res2.receipt["preferred_route_hit"])

    async def test_unknown_or_disabled_preferred_route_warns_and_falls_back_to_default(self):
        router = OutputRoutingBackend(
            self._router_config(generate_routes=["online:primary-flare", "online:disabled-ep", "nai"]),
            self.root / "routes",
            context=self.context,
        )
        prefs = self._preferences(apply_style_prompt_to_nai=False, prompt_format="natural")
        for requested in ("midjourney", "online:disabled-ep", "disabled-ep"):
            with self.subTest(requested=requested):
                self.online_requests.clear()
                args = {"prompt": "sunny harbor", "subject_mode": "scene_only", "preferred_route": requested}
                inv = ImageInvocation(
                    "s", f"r-unk-{requested}", f"i-unk-{requested}", "o", "generate", args["prompt"],
                    parameters={"preferred_route": requested},
                    envelope=self._build_envelope(args, "image.generate", prefs),
                )
                fake_session = _FakeHTTPSession(self.online_requests, png_bytes=self.png_online)
                with self.assertLogs("astrbot_host.native_extensions.image_native.output_routing", level=logging.WARNING) as logs, \
                        patch("astrbot_host.native_extensions.image_native.output_routing.aiohttp.ClientSession", return_value=fake_session):
                    res = await router.execute(inv, (), self._dispatch)
                self.assertEqual(len(self.online_requests), 1)
                self.assertIn("flare.example.test", self.online_requests[0]["url"])
                self.assertEqual(res.receipt["route_id"], "online:primary-flare")
                self.assertEqual(res.receipt["preferred_route_requested"], requested)
                self.assertEqual(res.receipt["preferred_route_matched"], "")
                self.assertFalse(res.receipt["preferred_route_hit"])
                self.assertTrue(any("preferred_route unmatched" in line for line in logs.output))

    async def test_preferred_route_edit_and_sd_webui_parameter_stripping(self):
        # 1) image.edit with preferred_route="nai"
        router = OutputRoutingBackend(
            self._router_config(generate_routes=["online:primary-flare", "nai"]),
            self.root / "routes",
            context=self.context,
        )
        prefs = self._preferences(apply_style_prompt_to_nai=False, prompt_format="natural")
        ref_bytes = image_bytes("green")
        ref = ReferenceImage("ref-1", ref_bytes, "src-1", hashlib.sha256(ref_bytes).hexdigest(), "identity")
        args = {"prompt": "1girl, wearing winter scarf", "subject_mode": "character", "preferred_route": "nai"}
        inv = ImageInvocation(
            "s", "r-edit-nai", "i-edit-nai", "o", "edit", args["prompt"],
            parameters={"preferred_route": "nai"},
            reference_ids=("ref-1",),
            envelope=self._build_envelope(args, "image.edit", prefs),
        )
        res = await router.execute(inv, (ref,), self._dispatch)
        self.assertEqual(res.receipt["route_id"], "nai")
        self.assertEqual(self.nai_requests[-1]["workflow_kind"], "edit")
        self.assertNotIn("电影感自然光写实人像摄影", self.nai_requests[-1]["prompt_text"])

        # 2) sd_webui must not fail with unsupported_image_parameter when preferred_route="sd-webui"
        sd_router = OutputRoutingBackend(
            {
                "enabled": True,
                "backend": "auto",
                "endpoints": [],
                "operation_routes": {"generate": ["sd_webui"], "edit": ["sd_webui"]},
                "network": {},
                "sd_webui": {"base_url": "http://127.0.0.1:7860"},
                "comfyui": {},
            },
            self.root / "sd-routes",
            context=self.context,
        )
        captured_sd_inv: list[ImageInvocation] = []

        async def _fake_sd_execute(self_backend, invocation, references, before_dispatch):
            captured_sd_inv.append(invocation)
            # Confirm _plan accepts the stripped invocation cleanly without unsupported_image_parameter.
            plan = self_backend._plan(invocation, tuple(references))
            self.assertNotIn("preferred_route", plan["parameters"])
            await before_dispatch()
            return BackendResult((image_bytes("green"),), receipt={"backend": "sd_webui", "response_received": True})

        inv_sd = ImageInvocation(
            "s", "r-sd", "i-sd", "o", "generate", "1girl, studio portrait",
            parameters={"preferred_route": "sd-webui"},
        )
        with patch.object(NativeTransportBackend, "execute", _fake_sd_execute):
            res_sd = await sd_router.execute(inv_sd, (), self._dispatch)
        self.assertEqual(res_sd.receipt["route_id"], "sd_webui")
        self.assertTrue(res_sd.receipt["preferred_route_hit"])
        self.assertNotIn("preferred_route", captured_sd_inv[0].parameters)

    async def test_end_to_end_registry_invoke_builds_clean_nai_prompt_for_preferred_route(self):
        from companion_v2.identity_policy.models import AuthenticatedHostPrincipal, AuthorizationTier
        from companion_v2.identity_policy.object_access import ObjectAccessPolicy
        from companion_v2.identity_policy.personas import (
            ConversationRoute,
            PersonaBinding,
            PersonaDirectory,
            PersonaSelector,
            SelectorKind,
        )
        from companion_v2.identity_policy.repository import PersistentIdentityDirectory

        now = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)
        installation = "inst-pref"
        runtime = StorageRuntime.open(data_root=self.root / "v2", installation_id=installation)
        self.addCleanup(runtime.close)
        role = SubjectRef(installation, SubjectKind.BOT, "role-1")
        user = SubjectRef(installation, SubjectKind.HUMAN, "user-1")
        scope = ScopeRef(installation, "onebot", ScopeKind.PRIVATE, "native-1", "bot-1", "login-1", "conv-1", "sess-1")
        identity = PersistentIdentityDirectory(runtime)
        policy = ObjectAccessPolicy(runtime)
        principal = AuthenticatedHostPrincipal(installation, "host", "onebot", "user-1", "bot-1", "login-1")
        identity.bind(binding_id="b-1", principal=principal, subject=user, valid_from=now, expected_revision=identity.revision)
        policy.set_tier(user, AuthorizationTier.CORE, expected_revision=policy.revision, observed_at=now)
        actor = identity.resolve_authenticated(principal, observed_at=now).unwrap()
        personas = PersonaDirectory(runtime)
        personas.register_route(ConversationRoute(scope, user=user), observed_at=now)
        personas.set_binding(
            PersonaBinding("base", PersonaSelector(installation, SelectorKind.BOT, bot_id="bot-1"),
                           role, 0, now, "fixture", "admin"),
            expected_revision=0,
            observed_at=now,
        )
        role_binding = identity.resolve_role(scope, observed_at=now).unwrap()

        role_target = ConfigTarget(installation, ConfigLayer.ROLE, role, bot_id=scope.bot_id)
        ImageOutputConfigurationOwner(runtime).write(
            role_target,
            image_output_fields(),
            reset=(),
            expected_revision=0,
            observed_at=now,
            changes={
                IMAGE_OUTPUT_GROUP + ".prompt_format": "natural",
                IMAGE_OUTPUT_GROUP + ".style": "realistic",
                IMAGE_OUTPUT_GROUP + ".style_prompt": "在线专用电影自然光写实风格",
                IMAGE_OUTPUT_GROUP + ".apply_style_prompt_to_nai": False,
                IMAGE_OUTPUT_GROUP + ".text2img_fixed_prompt": "clean composition",
            },
        )

        api = ImageExtensionAPI(
            data_root=self.root / "ext-data",
            config_path=self.root / "ext-config.json",
            version=PRODUCT_VERSION,
            context=self.context,
        )
        self.addCleanup(api.close)
        current = api.output_configuration()
        api.save_output_configuration(current["revision"], {
            "enabled": True,
            "backend": "auto",
            "endpoints": [{
                "id": "primary-flare",
                "name": "Flare",
                "enabled": True,
                "platform": "openai",
                "model": "gpt-image-flare",
                "width": 1024,
                "height": 1024,
                "base_url": "https://flare.example.test/v1",
                "timeout_seconds": 60,
            }],
            "operation_routes": {
                "generate": ["online:primary-flare", "nai"],
                "edit": ["online:primary-flare", "nai"],
            },
        })
        lease = BundledNativeLease(
            PLUGIN_ID,
            api.companion_v2_native(),
            api=api,
            furniture=FurnitureDescriptor("image", "image", "画面工作室", "image"),
        )
        registry = NativeExtensionRegistry(
            NS(get_all_stars=lambda: ()),
            now=lambda: now,
            bundled_extensions=(lease,),
        )
        decl = next(item for item in registry.declarations() if item.descriptor.tool.action == "image.generate")
        registry.runtime = runtime
        registry.application = NS(
            require_running=lambda: None,
            external=NS(providers={decl.descriptor.tool.action: decl}, _admit=lambda *_a, **_kw: None),
            tasks=NS(now=lambda: now),
            tools=NS(weather=None),
            messages=NS(timezone_name="Asia/Shanghai"),
            gateway=NS(
                image_session=lambda *_a, **_kw: NS(
                    execute=lambda _backend, _op, fn, dispatch: fn(dispatch),
                    close=lambda: None,
                )
            ),
        )
        real_ctx = TaskContext(actor, role_binding, AudienceRef(scope, (user,)))
        inv = ExternalToolInvocation(
            "inv-e2e-nai",
            "task-1",
            "call-1",
            real_ctx,
            decl.descriptor,
            encode({"prompt": "1girl, silver hair, coffee cup", "subject_mode": "character", "preferred_route": "nai"}),
            now + timedelta(minutes=2),
            lambda: None,
            None,
        )
        fake_session = _FakeHTTPSession(self.online_requests, png_bytes=self.png_online)
        with patch("astrbot_host.native_extensions.image_native.output_routing.aiohttp.ClientSession", return_value=fake_session):
            response = await registry.invoke(decl.host_tool_id, inv)
        self.assertEqual(response.state, "succeeded")
        self.assertEqual(len(self.online_requests), 0)
        self.assertEqual(len(self.nai_requests), 1)
        sent = self.nai_requests[0]["prompt_text"]
        self.assertIn("1girl, silver hair, coffee cup", sent)
        self.assertNotIn("在线专用电影自然光写实风格", sent)
        self.assertNotIn("photorealistic", sent)
        self.assertNotIn("\n", sent)
        payload = json.loads(response.source.payload)
        self.assertEqual(payload["native"]["result"]["route_id"], "nai")
        self.assertEqual(payload["native"]["result"]["backend"], "nai")
        self.assertEqual(payload["native"]["result"]["model"], self.nai_model)


class PreferredRouteToolsHashStabilityTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temporary = TemporaryDirectory(prefix="pref-route-hash-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.api = ImageExtensionAPI(
            data_root=self.root / "ext",
            config_path=self.root / "image.json",
            version="test",
            context=NS(get_registered_star=lambda _name: NS(
                activated=True,
                star_cls=NS(extension_api=NS(
                    status=lambda: {"call_mode": "novelai", "operations": ["generate", "edit"],
                                    "default_model": "nai-diffusion-5-full", "prompt_format": "nai"},
                    capability_status=lambda _owner: {"available": True, "operations": ["generate", "edit"]},
                    generate_for_companion=AsyncMock(),
                )),
            )),
        )
        self.addCleanup(self.api.close)
        current = self.api.output_configuration()
        self.api.save_output_configuration(current["revision"], {
            "enabled": True,
            "backend": "auto",
            "endpoints": [{
                "id": "primary-flare",
                "name": "Flare",
                "enabled": True,
                "platform": "openai",
                "model": "gpt-image-flare",
                "width": 1024,
                "height": 1024,
                "base_url": "https://flare.example.test/v1",
                "timeout_seconds": 60,
            }],
            "operation_routes": {
                "generate": ["online:primary-flare", "nai"],
                "edit": ["online:primary-flare", "nai"],
            },
        })

    def test_resolved_schema_and_tools_hash_stay_100_percent_invariant_across_turns(self):
        manifest = self.api.companion_v2_native().manifest()
        offered = tuple(
            NS(
                owner="external",
                spec=NS(
                    action=tool["action"],
                    description=tool["description"],
                    parameters_json=encode(tool["parameters"]),
                ),
            )
            for tool in manifest["tools"]
            if tool["action"] in ("image.generate", "image.edit")
        )
        self.assertEqual([item.spec.action for item in offered], ["image.generate", "image.edit"])

        native_port = NS(image_extension_api=lambda: self.api)
        base_values = {**DEFAULTS, "prompt_format": "natural", "trigger_mode": "rules"}

        turn_hashes = []
        turn_schemas = []
        turns = (
            {"text": "早上好呀", "speaker": "member-a", "images": ()},
            {"text": "帮我画一只猫", "speaker": "member-a", "images": ()},
            {"text": "用 NAI 画风画一张海边夕阳", "speaker": "member-b", "images": ()},
            {"text": "把这张图改成二次元", "speaker": "member-c", "images": (object(),)},
        )
        with patch("astrbot_host.core_reply_image_prompt.effective_settings", return_value=base_values):
            for turn in turns:
                session = NS(
                    application=NS(runtime=object(), native_tool_port=native_port, tasks=NS(now=lambda: datetime.now(timezone.utc))),
                    context=NS(scope=NS(kind=ScopeKind.GROUP, platform="qq"), actor=NS(subject=NS(kind=SubjectKind.HUMAN, subject_id=turn["speaker"]))),
                    prepared={"native_input": NS(text=turn["text"], images=turn["images"])},
                    state={},
                    _image_tool_values=None,
                )
                kept, values = core_image_tools(session, offered)
                session._image_tool_values = values
                tools = [CoreReplyFunctionTool.bind_cached(session, item, image_values=values) for item in kept]
                tools_hash, _ = fingerprint_tools(tools)
                turn_hashes.append(tools_hash)
                turn_schemas.append([(t.name, t.description, t.parameters) for t in tools])

        # Every turn produces the exact same tools_hash and exact same tool schemas.
        self.assertEqual(len(set(turn_hashes)), 1)
        for schema in turn_schemas[1:]:
            self.assertEqual(schema, turn_schemas[0])

        # Static config-level enabled routes are cleanly surfaced in preferred_route description.
        gen_schema = turn_schemas[0][0][2]["properties"]["preferred_route"]
        self.assertIn("online:primary-flare（默认）", gen_schema["description"])
        self.assertIn("nai", gen_schema["description"])
        self.assertIn("Danbooru", gen_schema["description"])
        self.assertIn("留空", gen_schema["description"])

    async def test_system_prompt_surfaces_preferred_route_for_deferred_tools_and_keeps_hashes_invariant(self):
        from astrbot_host.core_reply_perception import inject_core_reply_perception_context

        manifest = self.api.companion_v2_native().manifest()
        offered = tuple(
            NS(
                owner="external",
                spec=NS(
                    action=tool["action"],
                    description=tool["description"],
                    parameters_json=encode(tool["parameters"]),
                ),
            )
            for tool in manifest["tools"]
            if tool["action"] in ("image.generate", "image.edit")
        )
        native_port = NS(image_extension_api=lambda: self.api)
        base_values = {**DEFAULTS, "prompt_format": "natural", "trigger_mode": "rules"}

        system_hashes = []
        tool_hashes = []
        turns = (
            {"text": "晚上好呀", "speaker": "member-a", "images": ()},
            {"text": "画一张窗边咖啡", "speaker": "member-a", "images": ()},
            {"text": "用 NAI 画风给我画一张雪夜街头的白衣少女吧", "speaker": "member-b", "images": ()},
            {"text": "把这张图改一下光线", "speaker": "member-c", "images": (object(),)},
        )
        with patch("astrbot_host.core_reply_image_prompt.effective_settings", return_value=base_values):
            for turn in turns:
                req = ProviderRequest(prompt=turn["text"], system_prompt="角色基础人格。", extra_user_content_parts=[])
                prepared = {
                    "channel": "group",
                    "context": NS(
                        scope=NS(kind=ScopeKind.GROUP, platform="qq"),
                        actor=NS(subject=NS(kind=SubjectKind.HUMAN, subject_id=turn["speaker"])),
                    ),
                    "native_input": NS(text=turn["text"], images=turn["images"], at=datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)),
                    "perception_context": json.dumps({
                        "current_local_time": {"period": "夜间", "local_datetime": "2026-12-01T21:00:00", "timezone": "Asia/Shanghai"},
                        "companion_background": {
                            "sections": [{
                                "title": "角色当前状态",
                                "materials": [{"content": {"embodied_prose": "窗外飘着细雪，屋里很暖和。"}}],
                            }],
                        },
                    }, ensure_ascii=False),
                    "zone_c_format": "scene",
                    "static_contract_features": {"state_projection_embodied_prose": True},
                }
                state = {"prepared": prepared}
                session = NS(
                    application=NS(
                        runtime=object(),
                        native_tool_port=native_port,
                        tasks=NS(now=lambda: datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)),
                        messages=NS(reference_materials=None, timezone_name="Asia/Shanghai"),
                    ),
                    context=prepared["context"],
                    prepared=prepared,
                    state=state,
                    _image_tool_values=None,
                )
                kept, values = core_image_tools(session, offered)
                session._image_tool_values = values
                tools = [CoreReplyFunctionTool.bind_cached(session, item, image_values=values) for item in kept]
                # Simulate deferred tool mode (image tools folded off wire behind companion_tool_search).
                wire_toolset, deferred_registry = apply_kv_safe_tool_discovery(tools, event=None, enabled=True)
                wire_names = {t.name for t in wire_toolset.tools}
                self.assertIn("companion_tool_search", wire_names)
                self.assertNotIn("companion_v2_image_generate", wire_names)
                self.assertNotIn("companion_v2_image_edit", wire_names)
                self.assertIsNotNone(deferred_registry)

                inject_core_image_prompt(session, req, kept, values, precomputed_reference_material=None)
                # Ensure <companion_scene> / embodied_prose perception injection never strips or truncates it.
                await inject_core_reply_perception_context(
                    NS(get_extra=lambda _k, _d=None: state),
                    req,
                    prefetched={},
                )
                self.assertTrue(
                    any(getattr(part, "text", "").startswith("<companion_scene>") for part in req.extra_user_content_parts),
                    "expected <companion_scene> wire block in extra_user_content_parts",
                )
                self.assertIn('preferred_route="<路线名>"', req.system_prompt)
                self.assertIn("online:primary-flare（默认）、nai", req.system_prompt)
                self.assertIn("Danbooru", req.system_prompt)
                self.assertIn("日常未点名时留空走默认路线", req.system_prompt)

                system_hashes.append(hashlib.sha256(req.system_prompt.encode("utf-8")).hexdigest())
                th, _ = fingerprint_tools(wire_toolset)
                tool_hashes.append(th)

        self.assertEqual(len(set(system_hashes)), 1)
        self.assertEqual(len(set(tool_hashes)), 1)

    def test_single_route_config_adds_zero_preferred_route_text_to_system_prompt(self):
        current = self.api.output_configuration()
        self.api.save_output_configuration(current["revision"], {
            "operation_routes": {
                "generate": ["online:primary-flare"],
                "edit": ["online:primary-flare"],
            },
        })
        manifest = self.api.companion_v2_native().manifest()
        offered = tuple(
            NS(
                owner="external",
                spec=NS(
                    action=tool["action"],
                    description=tool["description"],
                    parameters_json=encode(tool["parameters"]),
                ),
            )
            for tool in manifest["tools"]
            if tool["action"] in ("image.generate", "image.edit")
        )
        native_port = NS(image_extension_api=lambda: self.api)
        base_values = {**DEFAULTS, "prompt_format": "natural", "trigger_mode": "rules"}
        req = ProviderRequest(prompt="画一张画", system_prompt="角色基础人格。")
        session = NS(
            application=NS(
                runtime=object(),
                native_tool_port=native_port,
                tasks=NS(now=lambda: datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)),
                messages=NS(reference_materials=None, timezone_name="Asia/Shanghai"),
            ),
            context=NS(scope=NS(kind=ScopeKind.PRIVATE, platform="qq"), actor=NS(subject=NS(kind=SubjectKind.HUMAN, subject_id="u1"))),
            prepared={"native_input": NS(text="画一张画", images=())},
            state={},
        )
        with patch("astrbot_host.core_reply_image_prompt.effective_settings", return_value=base_values):
            kept, values = core_image_tools(session, offered)
        inject_core_image_prompt(session, req, kept, values, precomputed_reference_material=None)
        self.assertNotIn("preferred_route", req.system_prompt)


if __name__ == "__main__":
    unittest.main()
