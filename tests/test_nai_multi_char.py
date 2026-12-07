"""Incremental tests for NAI multi-character hardening, dual-key compat, and fallback flattening."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, patch

from tests import astrbot_data_root  # noqa: F401
from astrbot_host.core_reply_image_prompt import (
    core_image_tool_contract,
    core_image_tools,
    resolve_identity_reference_call,
)
from astrbot_host.core_reply_tools import CoreReplyFunctionTool
from astrbot_host.native_extensions import image_prompt_capture
from astrbot_host.native_extensions.image_native.adapter import NativeImageProvider, PROVIDER_ID, SCHEMA
from astrbot_host.native_extensions.image_native.backends import NativeTransportBackend
from astrbot_host.native_extensions.image_native.nai_backend import NAIImageBackend
from astrbot_host.native_extensions.image_native.output_routing import (
    OutputRoutingBackend,
    _flatten_characters_for_fallback,
)
from astrbot_host.native_extensions.image_native.owner import NativeImageOwner
from astrbot_host.native_extensions.image_native.types import (
    BackendResult,
    ImageInvocation,
    NativeImageError,
    normalize_characters,
)
from companion_v2.conversation.external_tools import _check_arguments, _check_schema
from companion_v2.conversation.media.output_settings import DEFAULTS
from companion_v2.conversation.tool_failures import retry_disposition_for
from companion_v2.execution.models import TaskError, digest as v2_digest, encode as v2_encode
from companion_v2.model_gateway.models import ToolSpec, portable_tool_schema
from tests.test_conversation_images import image_bytes


_FORBIDDEN_SCHEMA_KEYS = frozenset({
    "maxItems", "minItems", "minimum", "maximum", "minLength", "maxLength",
})


def _collect_schema_keys(node) -> set[str]:
    found: set[str] = set()
    if isinstance(node, dict):
        found.update(node.keys())
        for value in node.values():
            found.update(_collect_schema_keys(value))
    elif isinstance(node, list):
        for item in node:
            found.update(_collect_schema_keys(item))
    return found


class ClosedSchemaAndNormalizationTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temporary = TemporaryDirectory()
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
                return BackendResult((self.outer.png,), receipt={"backend": "stub"})

            async def close(self):
                pass

        self.owner = NativeImageOwner(self.root / "store", _CaptureBackend(self))
        self.provider = NativeImageProvider(self.owner)
        self.addAsyncCleanup(self.provider.close)

    def _build_request(self, action: str, arguments: dict, *, invocation_id: str = "inv-1") -> dict:
        deadline = (datetime.now(timezone.utc) + timedelta(minutes=2)).isoformat()
        try:
            args_hash = v2_digest(arguments)
        except (TypeError, ValueError):
            args_hash = "0" * 64
        return {
            "schema": SCHEMA,
            "invocation_id": invocation_id,
            "parent_task_id": "task-1",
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
            "arguments_hash": args_hash,
            "deadline_at": deadline,
        }

    def test_manifest_passes_closed_schema_validator_and_has_no_forbidden_keywords(self):
        manifest = self.provider.manifest()
        tools = {tool["action"]: tool for tool in manifest["tools"]}
        for action, tool in tools.items():
            schema = tool["parameters"]
            with self.subTest(action=action):
                _check_schema(schema)
                self.assertFalse(_collect_schema_keys(schema) & _FORBIDDEN_SCHEMA_KEYS)
                portable = portable_tool_schema(schema)
                _check_schema(portable)

        gen_props = tools["image.generate"]["parameters"]["properties"]
        self.assertIn("characters", gen_props)
        self.assertNotIn("characters", tools["image.generate"]["parameters"]["required"])
        self.assertEqual(gen_props["characters"]["type"], "array")
        self.assertEqual(gen_props["characters"]["items"]["required"], ["prompt"])
        self.assertIs(gen_props["characters"]["items"]["additionalProperties"], False)
        self.assertNotIn("characters", tools["image.edit"]["parameters"]["properties"])
        self.assertNotIn("characters", tools["image.mask_edit"]["parameters"]["properties"])

    def test_external_tools_check_arguments_validates_characters(self):
        tools = {tool["action"]: tool for tool in self.provider.manifest()["tools"]}
        gen_schema = tools["image.generate"]["parameters"]
        edit_schema = tools["image.edit"]["parameters"]

        _check_arguments(gen_schema, {
            "prompt": "2girls, park",
            "characters": [
                {"prompt": "1girl, silver hair", "x": 0.25, "y": 0.5},
                {"prompt": "1girl, black hair"},
                {"prompt": "1girl, blonde hair", "x": 0, "y": 1},
            ],
        })
        _check_arguments(gen_schema, {"prompt": "1girl, cafe", "characters": []})

        invalid_payloads = (
            {"prompt": "2girls", "characters": [{"prompt": "1girl", "x": True}]},
            {"prompt": "2girls", "characters": [{"prompt": "1girl", "extra": 1}]},
            {"prompt": "2girls", "characters": [{"x": 0.5}]},
            {"prompt": "2girls", "characters": "not-a-list"},
        )
        for payload in invalid_payloads:
            with self.subTest(payload=payload):
                with self.assertRaises(TaskError) as caught:
                    _check_arguments(gen_schema, payload)
                self.assertEqual(caught.exception.code, "invalid_tool_arguments")

        with self.assertRaises(TaskError) as caught:
            _check_arguments(edit_schema, {
                "prompt": "edit",
                "characters": [{"prompt": "1girl"}],
            })
        self.assertEqual(caught.exception.code, "invalid_tool_arguments")

    def test_normalize_characters_clamps_rounds_defaults_and_rejects_bad_inputs(self):
        self.assertEqual(normalize_characters([]), ())
        normalized = normalize_characters([
            {"prompt": "  1girl, silver hair  ", "x": -0.2, "y": 1.8},
            {"prompt": "1girl, red dress", "x": 0.12345, "y": -0.0},
            {"prompt": "1boy, glasses"},
        ])
        self.assertIsInstance(normalized, tuple)
        self.assertEqual(normalized, (
            {"prompt": "1girl, silver hair", "x": 0.0, "y": 1.0},
            {"prompt": "1girl, red dress", "x": 0.123, "y": 0.0},
            {"prompt": "1boy, glasses", "x": 0.5, "y": 0.5},
        ))

        six_slots = [{"prompt": f"char {i}"} for i in range(6)]
        self.assertEqual(len(normalize_characters(six_slots)), 6)
        bounded = normalize_characters([{"prompt": "1girl", "x": 10 ** 400, "y": -(10 ** 400)}])
        self.assertEqual(bounded, ({"prompt": "1girl", "x": 1.0, "y": 0.0},))

        bad_cases = (
            [{"prompt": f"char {i}"} for i in range(7)],
            [{"prompt": "   "}],
            [{"prompt": "a" * 1201}],
            [{"prompt": "bad\x00prompt"}],
            [{"prompt": "1girl", "x": True}],
            [{"prompt": "1girl", "y": False}],
            [{"prompt": "1girl", "x": None}],
            [{"prompt": "1girl", "x": float("nan")}],
            [{"prompt": "1girl", "y": float("inf")}],
            [{"prompt": "1girl", "x": float("-inf")}],
            [{"prompt": "1girl", "x": "0.5"}],
            [{"prompt": "1girl", "unknown": 1}],
            ["not-a-dict"],
            "not-a-list",
        )
        for bad in bad_cases:
            with self.subTest(bad=repr(bad)[:60]):
                with self.assertRaises(NativeImageError) as caught:
                    normalize_characters(bad, allow_tuple=False)
                self.assertEqual(caught.exception.code, "invalid_image_characters")
                self.assertFalse(caught.exception.unconfirmed)

        self.assertEqual(retry_disposition_for("invalid_image_characters", "failed"), "input_invalid")

    async def test_adapter_execute_normalizes_characters_ignores_empty_and_preserves_lookup(self):
        req = self._build_request("image.generate", {
            "prompt": "2girls, garden",
            "characters": [
                {"prompt": " 1girl, silver hair ", "x": -0.25, "y": 1.75},
                {"prompt": "1girl, dark hair"},
            ],
        }, invocation_id="inv-multi")
        result = await self.provider.execute(req, before_dispatch=lambda: True)
        self.assertEqual(result["state"], "succeeded")
        self.assertEqual(self.invocations[-1].parameters["characters"], (
            {"prompt": "1girl, silver hair", "x": 0.0, "y": 1.0},
            {"prompt": "1girl, dark hair", "x": 0.5, "y": 0.5},
        ))
        # lookup() with the original un-clamped request must still pass _same_request().
        looked_up = await self.provider.lookup(req, before_dispatch=lambda: True)
        self.assertEqual(looked_up["operation_id"], result["operation_id"])

        empty_req = self._build_request("image.generate", {
            "prompt": "1girl, cafe",
            "characters": [],
        }, invocation_id="inv-empty")
        empty_res = await self.provider.execute(empty_req, before_dispatch=lambda: True)
        self.assertEqual(empty_res["state"], "succeeded")
        self.assertNotIn("characters", self.invocations[-1].parameters)

    def test_adapter_request_rejects_nan_bool_over_6_over_1200_and_edit_characters(self):
        for bad_chars in (
            [{"prompt": "1girl", "x": float("nan")}],
            [{"prompt": "1girl", "y": float("inf")}],
            [{"prompt": "1girl", "x": True}],
            [{"prompt": "x" * 1201}],
            [{"prompt": f"slot {i}"} for i in range(7)],
        ):
            req = self._build_request("image.generate", {"prompt": "2girls", "characters": bad_chars})
            with self.assertRaises(NativeImageError) as caught:
                self.provider._request(req)
            self.assertEqual(caught.exception.code, "invalid_image_characters")
            self.assertFalse(caught.exception.unconfirmed)

        edit_req = self._build_request("image.edit", {
            "prompt": "edit image",
            "characters": [{"prompt": "1girl"}],
        })
        with self.assertRaises(NativeImageError) as caught:
            self.provider._request(edit_req)
        self.assertEqual(caught.exception.code, "invalid_image_arguments")

        with self.assertRaises(NativeImageError) as caught:
            ImageInvocation("s", "r", "i", "o", "edit", "edit", parameters={"characters": [{"prompt": "1girl"}]})
        self.assertEqual(caught.exception.code, "unsupported_image_parameter")


class ConditionalExposureAndIdentityPolicyTests(unittest.TestCase):
    def setUp(self):
        self.temporary = TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        owner = NativeImageOwner(Path(self.temporary.name) / "store", NS(operations=("generate", "edit")))
        self.provider = NativeImageProvider(owner)
        self.gen_tool = next(t for t in self.provider.manifest()["tools"] if t["action"] == "image.generate")
        self.offered_gen = NS(spec=ToolSpec(
            "image.generate", self.gen_tool["description"], v2_encode(self.gen_tool["parameters"]),
        ))
        self.offered_all = (NS(spec=NS(action="memory.query")), self.offered_gen)

    def _session_with_config(self, config):
        api = NS(output_configuration=lambda: config)
        port = NS(image_extension_api=lambda: api)
        app = NS(runtime=object(), tasks=NS(now=lambda: None), native_tool_port=port)
        return NS(application=app, context=NS(scope=NS(platform="qq-main")), state={})

    def test_non_nai_direct_and_v3_strip_characters_with_zero_extra_schema_cost(self):
        cases = (
            ("non_nai_primary", {
                "settings": {"enabled": True, "operation_routes": {"generate": ["online:p1", "nai"]}},
                "nai": {
                    "available": True, "prompt_format": "nai",
                    "characters_supported": True, "supports_multi_char": True,
                },
            }),
            ("nai_direct", {
                "settings": {"enabled": True, "operation_routes": {"generate": ["nai"]}},
                "nai": {
                    "available": True, "call_mode": "direct", "prompt_format": "nai",
                    "characters_supported": False, "supports_multi_char": False,
                },
            }),
            ("nai_v3", {
                "settings": {"enabled": True, "operation_routes": {"generate": ["nai"]}},
                "nai": {
                    "available": True, "call_mode": "openai", "default_model": "nai-diffusion-3",
                    "prompt_format": "nai", "characters_supported": False, "supports_multi_char": False,
                },
            }),
            ("nai_unavailable", {
                "settings": {"enabled": True, "operation_routes": {"generate": ["nai"]}},
                "nai": {
                    "available": False, "prompt_format": "nai",
                    "characters_supported": True, "supports_multi_char": True,
                },
            }),
        )
        for label, config in cases:
            with self.subTest(label=label):
                session = self._session_with_config(config)
                with patch("astrbot_host.core_reply_image_prompt.effective_settings", return_value=dict(DEFAULTS)):
                    _, values = core_image_tools(session, self.offered_all)
                self.assertFalse(values.get("nai_characters_supported", False))
                session._image_tool_values = values
                tool = CoreReplyFunctionTool(session, self.offered_gen, image_values=values)
                self.assertNotIn("characters", tool.parameters["properties"])
                self.assertNotIn("characters", tool.parameters["properties"]["prompt"]["description"])

    def test_dual_key_nai_config_exposes_characters_via_either_flag(self):
        for flag_name in ("supports_multi_char", "characters_supported"):
            with self.subTest(flag=flag_name):
                config = {
                    "settings": {"enabled": True, "operation_routes": {"generate": ["nai"]}},
                    "nai": {
                        "available": True,
                        "call_mode": "openai",
                        "default_model": "nai-diffusion-4-5-full",
                        "prompt_format": "nai",
                        flag_name: True,
                    },
                }
                session = self._session_with_config(config)
                with patch("astrbot_host.core_reply_image_prompt.effective_settings", return_value=dict(DEFAULTS)):
                    _, values = core_image_tools(session, self.offered_all)
                self.assertTrue(values["nai_backend"])
                self.assertTrue(values["nai_characters_supported"])
                session._image_tool_values = values
                tool = CoreReplyFunctionTool(session, self.offered_gen, image_values=values)
                self.assertIn("characters", tool.parameters["properties"])
                self.assertEqual(tool.parameters["properties"]["characters"]["type"], "array")

        _, stripped = core_image_tool_contract(
            "image.generate", self.gen_tool["description"],
            json.loads(v2_encode(self.gen_tool["parameters"])),
            image_values={"nai_backend": True, "nai_characters_supported": False},
        )
        self.assertNotIn("characters", stripped["properties"])

    def test_resolve_identity_reference_call_preserves_multi_char_generate_and_strips_empty(self):
        session = NS(
            application=NS(native_tool_port=None),
            state={"_image_reference_material": {
                "references": [{"id": "base-face", "roles": ["identity"], "usage": {"base_identity": True}}],
            }},
            catalog=lambda: (NS(spec=NS(action="image.generate")), NS(spec=NS(action="image.edit"))),
        )
        multi_args = {
            "prompt": "2girls, street",
            "characters": [{"prompt": "1girl, red hair", "x": 0.25}, {"prompt": "1girl, blue hair", "x": 0.75}],
        }
        action, resolved = resolve_identity_reference_call(session, "image.generate", multi_args)
        self.assertEqual(action, "image.generate")
        self.assertEqual(resolved, multi_args)

        empty_args = {"prompt": "角色自拍", "characters": []}
        action2, resolved2 = resolve_identity_reference_call(session, "image.generate", empty_args)
        self.assertEqual(action2, "image.edit")
        self.assertNotIn("characters", resolved2)
        self.assertEqual(resolved2["reference_ids"], ["base-face"])

        no_edit_session = NS(
            application=NS(native_tool_port=None),
            state=session.state,
            catalog=lambda: (NS(spec=NS(action="image.generate")),),
        )
        action3, resolved3 = resolve_identity_reference_call(no_edit_session, "image.generate", empty_args)
        self.assertEqual(action3, "image.generate")
        self.assertNotIn("characters", resolved3)


class NAIBackendDualKeySanitizationAndFallbackTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temporary = TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.available = True
        self.status_flags: dict[str, object] = {}
        self.capability_flags: dict[str, object] = {"supports_multi_char": True}
        self.requests: list[dict] = []
        self.fences = 0
        self.api = NS(
            status=lambda: {
                "call_mode": "openai",
                "reference_supported": True,
                "api_profile": "starbridge",
                "default_model": "nai-diffusion-4-5-full",
                "prompt_format": "nai",
                **self.status_flags,
            },
            capability_status=lambda owner: {
                "available": self.available,
                "reason": "ready",
                **self.capability_flags,
            },
            generate_for_companion=AsyncMock(side_effect=self._generate),
        )
        self.metadata = NS(activated=True, star_cls=NS(extension_api=self.api))
        self.context = NS(get_registered_star=lambda name: self.metadata)
        self.backend = NAIImageBackend(self.context, self.root / "nai")

    async def _generate(self, owner, request):
        self.requests.append(request)
        path = self.root / "out.png"
        path.write_bytes(image_bytes("blue"))
        return {"handled": True, "image_path": str(path)}

    async def _dispatch(self):
        self.fences += 1

    def test_nai_status_dual_key_compatibility(self):
        # 1. capability["supports_multi_char"] = True (nai_image#23)
        st = self.backend.status()
        self.assertTrue(st["supports_multi_char"])
        self.assertTrue(st["characters_supported"])

        # 2. capability["characters_supported"] = True
        self.capability_flags = {"characters_supported": True}
        self.status_flags = {}
        st = self.backend.status()
        self.assertTrue(st["supports_multi_char"])
        self.assertTrue(st["characters_supported"])

        # 3. status["characters_supported"] = True (#1189 contract)
        self.capability_flags = {}
        self.status_flags = {"characters_supported": True}
        st = self.backend.status()
        self.assertTrue(st["supports_multi_char"])
        self.assertTrue(st["characters_supported"])

        # 4. status["supports_multi_char"] = True
        self.capability_flags = {}
        self.status_flags = {"supports_multi_char": True}
        st = self.backend.status()
        self.assertTrue(st["supports_multi_char"])
        self.assertTrue(st["characters_supported"])

        # 5. False / unavailable / truthy-non-bool / no generate operation
        self.capability_flags = {"supports_multi_char": False}
        self.status_flags = {}
        st = self.backend.status()
        self.assertFalse(st["supports_multi_char"])
        self.assertFalse(st["characters_supported"])

        self.capability_flags = {"supports_multi_char": True}
        self.available = False
        st = self.backend.status()
        self.assertFalse(st["supports_multi_char"])
        self.assertFalse(st["characters_supported"])

        self.available = True
        self.capability_flags = {"supports_multi_char": "true", "characters_supported": 1}
        st = self.backend.status()
        self.assertFalse(st["supports_multi_char"])
        self.assertFalse(st["characters_supported"])

        self.capability_flags = {"supports_multi_char": True, "operations": ["edit"]}
        st = self.backend.status()
        self.assertFalse(st["supports_multi_char"])
        self.assertFalse(st["characters_supported"])

    async def test_single_polluted_slot_is_sanitized_independently_and_captured(self):
        data_root = self.root / "capture"
        image_prompt_capture.settings(data_root, "scope-multi", enabled=True)
        inv = ImageInvocation(
            "scope-multi", "req-1", "inv-1", "origin-1", "generate",
            "2girls, sunny park, holding hands",
            parameters={
                "characters": [
                    {"prompt": "1girl, silver hair, white dress, smile", "x": 0.25, "y": 0.5},
                    {
                        "prompt": '1girl, blue hair, {"secret_dump": "leak", "character": "bad", "wardrobe": "sweater"}',
                        "x": 0.75,
                        "y": 0.5,
                    },
                ],
            },
        )
        with image_prompt_capture.capture_turn(
            data_root, "scope-multi", "inv-1", inv.prompt, "", "generate", dict(inv.parameters),
        ):
            result = await self.backend.execute(inv, (), self._dispatch)
        self.assertEqual(result.images, (image_bytes("blue"),))
        sent = self.requests[0]
        self.assertEqual(sent["prompt_text"], "2girls, sunny park, holding hands")
        self.assertEqual(len(sent["characters"]), 2)
        self.assertEqual(sent["characters"][0], {
            "prompt": "1girl, silver hair, white dress, smile",
            "x": 0.25,
            "y": 0.5,
        })
        self.assertEqual(sent["characters"][1]["x"], 0.75)
        self.assertEqual(sent["characters"][1]["y"], 0.5)
        self.assertNotIn("{", sent["characters"][1]["prompt"])
        self.assertNotIn("secret_dump", sent["characters"][1]["prompt"])
        self.assertTrue(sent["characters"][1]["prompt"])

        listed = image_prompt_capture.listing(data_root, "scope-multi")
        self.assertEqual(len(listed["items"]), 1)
        captured = image_prompt_capture.detail(data_root, "scope-multi", listed["items"][0]["id"])
        self.assertEqual(captured["submissions"][0]["prompts"]["characters"], sent["characters"])

    def test_flatten_characters_for_fallback_adds_positional_hints_cleanly(self):
        flattened = _flatten_characters_for_fallback(
            "2girls, sunset beach",
            (
                {"prompt": "1girl, silver hair, white dress", "x": 0.25, "y": 0.5},
                {"prompt": "1girl, brown hair, casual jacket", "x": 0.5, "y": 0.5},
                {"prompt": "1girl, black hair, blue coat", "x": 0.78, "y": 0.5},
            ),
        )
        self.assertEqual(
            flattened,
            "2girls, sunset beach; 1girl, silver hair, white dress, on the left; "
            "1girl, brown hair, casual jacket; 1girl, black hair, blue coat, on the right",
        )
        deduped = _flatten_characters_for_fallback(
            "2girls, cafe",
            [{"prompt": "1girl, red hair, on the left", "x": 0.2, "y": 0.5}],
        )
        self.assertEqual(deduped.count("on the left"), 1)
        self.assertEqual(_flatten_characters_for_fallback("1girl, cafe", ()), "1girl, cafe")

    async def test_routing_fallback_to_non_nai_backend_flattens_prompt_and_strips_characters(self):
        self.api.generate_for_companion.side_effect = None
        self.api.generate_for_companion.return_value = {"handled": False, "reason": "disabled"}

        captured_fallback: list[ImageInvocation] = []
        sd_backend = NativeTransportBackend("sd_webui", {"base_url": "http://127.0.0.1:7860"}, self.root / "sd")

        async def _fake_sd_execute(inv, refs, dispatch):
            plan = sd_backend._plan(inv, tuple(refs))
            self.assertNotIn("characters", plan["parameters"])
            captured_fallback.append(inv)
            await dispatch()
            return BackendResult(images=(image_bytes("red"),), receipt={"backend": "sd_webui"})

        router = OutputRoutingBackend(
            {
                "enabled": True,
                "backend": "auto",
                "sd_webui": {"base_url": "http://127.0.0.1:7860"},
                "operation_routes": {"generate": ["nai", "sd_webui"], "edit": []},
            },
            self.root / "routes",
            context=self.context,
        )
        inv = ImageInvocation(
            "scope", "req-fb", "inv-fb", "origin", "generate",
            "2girls, coffee shop",
            parameters={
                "aspect_ratio": "3:2",
                "characters": [
                    {"prompt": "1girl, silver hair", "x": 0.2, "y": 0.5},
                    {"prompt": "1girl, black hair", "x": 0.8, "y": 0.5},
                ],
            },
        )
        with patch("astrbot_host.native_extensions.image_native.output_routing.NativeTransportBackend") as local_cls:
            local_cls.return_value.operations = ("generate",)
            local_cls.return_value.execute = AsyncMock(side_effect=_fake_sd_execute)
            result = await router.execute(inv, (), self._dispatch)

        self.assertEqual(result.images, (image_bytes("red"),))
        self.assertEqual(len(captured_fallback), 1)
        fb_inv = captured_fallback[0]
        self.assertNotIn("characters", fb_inv.parameters)
        self.assertEqual(fb_inv.parameters["aspect_ratio"], "3:2")
        self.assertIn("1girl, silver hair, on the left", fb_inv.prompt)
        self.assertIn("1girl, black hair, on the right", fb_inv.prompt)

    async def test_routing_falls_back_when_nai_lacks_multi_char_and_preserves_error_if_nai_only(self):
        self.capability_flags = {"supports_multi_char": False}
        self.status_flags = {"characters_supported": False}

        inv = ImageInvocation(
            "scope", "req-v3", "inv-v3", "origin", "generate",
            "2girls, park",
            parameters={
                "characters": [
                    {"prompt": "1girl, silver hair", "x": 0.25, "y": 0.5},
                    {"prompt": "1girl, black hair", "x": 0.75, "y": 0.5},
                ],
            },
        )

        # NAI-only route without multi-char still reports unsupported_image_characters.
        nai_only = OutputRoutingBackend(
            {
                "enabled": True,
                "backend": "nai",
                "operation_routes": {"generate": ["nai"], "edit": []},
            },
            self.root / "routes-nai-only",
            context=self.context,
        )
        with self.assertRaises(NativeImageError) as caught:
            await nai_only.execute(inv, (), self._dispatch)
        self.assertEqual(caught.exception.code, "unsupported_image_characters")
        self.assertFalse(caught.exception.unconfirmed)

        # NAI + non-NAI fallback smoothly flattens to sd_webui instead of hard failing.
        captured: list[ImageInvocation] = []

        async def _fake_sd_execute(fallback_inv, refs, dispatch):
            captured.append(fallback_inv)
            await dispatch()
            return BackendResult(images=(image_bytes("red"),), receipt={"backend": "sd_webui"})

        with_fallback = OutputRoutingBackend(
            {
                "enabled": True,
                "backend": "auto",
                "sd_webui": {"base_url": "http://127.0.0.1:7860"},
                "operation_routes": {"generate": ["nai", "sd_webui"], "edit": []},
            },
            self.root / "routes-nai-sd",
            context=self.context,
        )
        with patch("astrbot_host.native_extensions.image_native.output_routing.NativeTransportBackend") as local_cls:
            local_cls.return_value.operations = ("generate",)
            local_cls.return_value.execute = AsyncMock(side_effect=_fake_sd_execute)
            result = await with_fallback.execute(inv, (), self._dispatch)

        self.assertEqual(result.images, (image_bytes("red"),))
        self.assertEqual(len(captured), 1)
        self.assertNotIn("characters", captured[0].parameters)
        self.assertIn("1girl, silver hair, on the left", captured[0].prompt)
        self.assertIn("1girl, black hair, on the right", captured[0].prompt)

    async def test_routing_does_not_try_backup_after_slot_error_from_dispatched_request(self):
        router = OutputRoutingBackend(
            {"enabled": True, "backend": "auto",
             "sd_webui": {"base_url": "http://127.0.0.1:7860"},
             "operation_routes": {"generate": ["nai", "sd_webui"], "edit": []}},
            self.root / "routes-dispatched",
            context=self.context,
        )
        invocation = ImageInvocation(
            "scope", "req-fenced", "inv-fenced", "origin", "generate",
            "2girls, coffee shop", parameters={"characters": [{"prompt": "silver hair"}]},
        )

        async def fail_after_dispatch(_invocation, _references, dispatch):
            await dispatch()
            raise NativeImageError("unsupported_image_characters", unconfirmed=False)

        with (
            patch.object(NAIImageBackend, "execute", side_effect=fail_after_dispatch),
            patch("astrbot_host.native_extensions.image_native.output_routing.NativeTransportBackend") as backup,
        ):
            with self.assertRaises(NativeImageError) as caught:
                await router.execute(invocation, (), self._dispatch)
            backup.return_value.execute.assert_not_called()
        self.assertEqual(self.fences, 1)
        self.assertEqual(caught.exception.code, "unsupported_image_characters")

    async def test_routing_fallback_to_online_backend_flattens_prompt_and_strips_characters(self):
        self.api.generate_for_companion.side_effect = None
        self.api.generate_for_companion.return_value = {"handled": False, "reason": "disabled"}

        captured_online: list[ImageInvocation] = []

        async def _fake_online_execute(inv, refs, dispatch):
            captured_online.append(inv)
            await dispatch()
            return BackendResult(images=(image_bytes("green"),), receipt={"backend": "online"})

        router = OutputRoutingBackend(
            {
                "enabled": True,
                "backend": "auto",
                "endpoints": [{
                    "id": "primary",
                    "enabled": True,
                    "platform": "openai",
                    "base_url": "https://api.example.test/v1",
                    "model": "gpt-image-1",
                }],
                "operation_routes": {"generate": ["nai", "online:primary"], "edit": []},
            },
            self.root / "routes-online",
            context=self.context,
        )
        inv = ImageInvocation(
            "scope", "req-online-fb", "inv-online-fb", "origin", "generate",
            "2girls, library",
            parameters={
                "characters": [
                    {"prompt": "1girl, glasses, cardigan", "x": 0.3, "y": 0.5},
                    {"prompt": "1girl, ribbon, blazer", "x": 0.7, "y": 0.5},
                ],
            },
            envelope={
                "image_prompt": {"positive": "anime illustration, 2girls, library", "negative": "lowres"},
                "nai_prompt": {"positive": "2girls, library", "negative": ""},
            },
        )
        with patch("astrbot_host.native_extensions.image_native.output_routing.OnlineImageBackend") as online_cls:
            online_cls.return_value.operations = ("generate",)
            online_cls.return_value.execute = AsyncMock(side_effect=_fake_online_execute)
            result = await router.execute(inv, (), self._dispatch)

        self.assertEqual(result.images, (image_bytes("green"),))
        self.assertEqual(len(captured_online), 1)
        online_inv = captured_online[0]
        self.assertNotIn("characters", online_inv.parameters)
        self.assertTrue(online_inv.prompt.startswith("anime illustration, 2girls, library; "))
        self.assertIn("1girl, glasses, cardigan, on the left", online_inv.prompt)
        self.assertIn("1girl, ribbon, blazer, on the right", online_inv.prompt)

    async def test_routing_direct_non_nai_route_with_envelope_characters_flattens_cleanly(self):
        captured_online: list[ImageInvocation] = []

        async def _fake_online_execute(inv, refs, dispatch):
            captured_online.append(inv)
            await dispatch()
            return BackendResult(images=(image_bytes("green"),), receipt={"backend": "online"})

        router = OutputRoutingBackend(
            {
                "enabled": True,
                "backend": "online_api",
                "endpoints": [{
                    "id": "doubao",
                    "enabled": True,
                    "platform": "doubao",
                    "base_url": "https://api.example.test/v1",
                    "model": "doubao-seedream",
                }],
                "operation_routes": {"generate": ["online:doubao"], "edit": []},
            },
            self.root / "routes-doubao",
            context=self.context,
        )
        inv = ImageInvocation(
            "scope", "req-doubao", "inv-doubao", "origin", "generate",
            "2girls, balcony",
            envelope={
                "arguments": {
                    "prompt": "2girls, balcony",
                    "characters": [
                        {"prompt": "1girl, ponytail", "x": 0.25},
                        {"prompt": "1girl, short hair", "x": 0.75},
                    ],
                },
            },
        )
        with patch("astrbot_host.native_extensions.image_native.output_routing.OnlineImageBackend") as online_cls:
            online_cls.return_value.operations = ("generate",)
            online_cls.return_value.execute = AsyncMock(side_effect=_fake_online_execute)
            result = await router.execute(inv, (), self._dispatch)

        self.assertEqual(result.images, (image_bytes("green"),))
        self.assertEqual(len(captured_online), 1)
        self.assertIn("1girl, ponytail, on the left", captured_online[0].prompt)
        self.assertIn("1girl, short hair, on the right", captured_online[0].prompt)


if __name__ == "__main__":
    unittest.main()
