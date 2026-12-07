"""Installed NAI discovery, configuration, dispatch and artifact ownership."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, Mock, patch

from astrbot_host.native_extensions.image_native.extension import ImageExtensionAPI
from astrbot_host.native_extensions.image_native.nai_backend import NAIImageBackend
from astrbot_host.native_extensions.image_native.output_routing import OutputRoutingBackend
from astrbot_host.native_extensions.image_native.types import ImageInvocation, NativeImageError, ReferenceImage
from tests.test_conversation_images import image_bytes


class NAIBackendTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temporary = TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.mode = "openai"
        self.available = True
        self.api = NS(
            status=lambda: {"call_mode": self.mode, "reference_supported": self.mode in ("openai", "novelai"),
                            "characters_supported": getattr(self, "characters_supported", False),
                            "api_profile": "starbridge", "default_model": "nai-diffusion-5-full",
                            "default_style": "custom", "default_size": "竖图",
                            "prompt_format": "nai tag模式", "reference_mode": "director",
                            "artist_slot_name": "主画风",
                            "api_key": "must-not-be-projected"},
            capability_status=lambda owner: {"available": self.available, "reason": "ready"},
            generate_for_companion=AsyncMock(side_effect=self.generate),
        )
        self.metadata = NS(activated=True, star_cls=NS(extension_api=self.api))
        self.context = NS(get_registered_star=lambda name: self.metadata)
        self.backend = NAIImageBackend(self.context, self.root / "transport")
        self.requests = []
        self.fences = 0

    async def generate(self, owner, request):
        self.requests.append(request)
        self.assertEqual(self.fences, 1)
        for reference in request.get("reference_image_paths", []):
            self.assertTrue(Path(reference).is_file())
        path = self.root / "generated.png"
        path.write_bytes(image_bytes("blue"))
        return {"handled": True, "image_path": str(path)}

    async def dispatch(self):
        self.fences += 1

    def invocation(self, operation="generate", **changes):
        return ImageInvocation("scope", "request", "invocation", "origin", operation, "original",
                               **changes)

    def test_status_exposes_only_selected_safe_fields_and_supported_operations(self):
        status = self.backend.status()
        self.assertTrue(status["available"])
        self.assertEqual(status["operations"], ["generate", "edit"])
        self.assertEqual(status["api_profile"], "starbridge")
        self.assertEqual(status["prompt_format"], "nai")
        self.assertEqual(status["artist_slot_name"], "主画风")
        self.assertEqual(status["reference_mode"], "director")
        self.assertNotIn("api_key", status)
        self.mode = "direct"
        self.assertEqual(self.backend.operations, ("generate",))

    def test_disabled_missing_and_broken_plugins_are_unavailable(self):
        self.metadata.activated = False
        self.assertFalse(self.backend.status()["available"])
        self.metadata = None
        self.assertFalse(self.backend.status()["installed"])
        self.metadata = NS(activated=True, star_cls=NS(extension_api=NS()))
        self.assertEqual(self.backend.operations, ())
        self.metadata = NS(activated=True, star_cls=NS(extension_api=self.api))
        self.available = False
        self.assertEqual(self.backend.operations, ())

    def test_novelai_transport_keeps_reference_editing_for_legacy_api(self):
        self.mode = "novelai"
        self.assertEqual(self.backend.operations, ("generate", "edit"))
        self.assertEqual(self.backend.status()["call_mode"], "novelai")

    def test_explicit_operations_override_transport_inference(self):
        for mode in ("openai", "novelai", "future"):
            with self.subTest(mode=mode):
                self.mode = mode
                self.api.capability_status = lambda owner: {
                    "available": self.available, "operations": ["generate"],
                }
                self.assertEqual(self.backend.operations, ("generate",))
                self.api.capability_status = lambda owner: {
                    "available": self.available, "operations": ["generate", "edit", "unknown"],
                }
                self.assertEqual(self.backend.operations, ("generate", "edit"))
                self.available = False
                self.assertEqual(self.backend.operations, ())
                self.available = True
        self.api.capability_status = lambda owner: {"available": True, "operations": []}
        self.assertEqual(self.backend.operations, ())

    def test_status_operations_are_used_when_capability_has_no_operation_list(self):
        self.api.status = lambda: {"call_mode": "novelai", "operations": ["generate", "edit"]}
        self.assertEqual(self.backend.operations, ("generate", "edit"))

    async def test_novelai_edit_dispatches_references_without_changing_transport(self):
        self.mode = "novelai"
        reference = ReferenceImage("reference", image_bytes("red"), "source", "0" * 64)
        result = await self.backend.execute(self.invocation("edit", reference_ids=("reference",)),
            (reference,), self.dispatch)
        self.assertEqual(self.requests[0]["workflow_kind"], "edit")
        self.assertEqual(len(self.requests[0]["reference_image_paths"]), 1)
        self.assertEqual(result.images, (image_bytes("blue"),))
        self.assertEqual(self.backend.status()["call_mode"], "novelai")

    def test_reload_resolves_the_current_instance_without_cached_credentials(self):
        self.metadata.star_cls = None
        self.assertEqual(self.backend.operations, ())
        self.metadata.star_cls = NS(extension_api=self.api)
        self.assertEqual(self.backend.operations, ("generate", "edit"))

    async def test_generation_uses_host_prompt_and_returns_bytes_to_the_native_owner(self):
        router = OutputRoutingBackend(
            {"enabled": True, "backend": "nai", "operation_routes": {"generate": ["nai"], "edit": []}},
            self.root / "routes", context=self.context)
        result = await router.execute(self.invocation(envelope={
            "image_prompt": {"positive": "host prepared", "negative": "host negative"},
        }), (), self.dispatch)
        self.assertEqual(self.requests[0]["prompt_text"], "host prepared")
        self.assertEqual(self.requests[0]["negative"], "host negative")
        self.assertEqual(result.images, (image_bytes("blue"),))
        self.assertEqual(result.receipt["backend"], "nai")
        self.assertNotIn("api_key", self.requests[0])
        self.assertNotIn("size", self.requests[0])

    async def test_edit_references_are_temporary_and_strength_is_forwarded(self):
        reference = ReferenceImage("reference", image_bytes("red"), "source", "0" * 64)
        await self.backend.execute(self.invocation("edit", reference_ids=("reference",),
            parameters={"denoising_strength": 0.6, "width": 832, "height": 1216}),
            (reference,), self.dispatch)
        request = self.requests[0]
        self.assertEqual(request["strength"], 0.6)
        self.assertEqual(request["size"], "832x1216")
        self.assertTrue(all(not Path(path).exists() for path in request["reference_image_paths"]))

    async def test_nai_uses_its_own_prompt_variant_without_companion_style_or_defaults(self):
        router = OutputRoutingBackend(
            {"enabled": True, "backend": "nai", "operation_routes": {"generate": ["nai"], "edit": []}},
            self.root / "routes", context=self.context)
        await router.execute(self.invocation(envelope={
            "image_prompt": {"positive": "photorealistic, other style", "negative": "host defaults"},
            "nai_prompt": {"positive": "1girl, silver hair, green eyes", "negative": ""},
        }), (), self.dispatch)
        self.assertEqual(self.requests[0]["prompt_text"], "1girl, silver hair, green eyes")
        self.assertEqual(self.requests[0]["negative"], "")

    async def test_prompts_are_dispatched_without_calling_a_legacy_validator(self):
        self.api.validate_companion_prompt = Mock(side_effect=AssertionError("unexpected preflight"))
        router = OutputRoutingBackend(
            {"enabled": True, "backend": "auto", "sd_webui": {"base_url": "http://example.test"},
             "operation_routes": {"generate": ["nai", "sd_webui"], "edit": []}},
            self.root / "routes", context=self.context)
        with patch("astrbot_host.native_extensions.image_native.output_routing.NativeTransportBackend") as local:
            local.return_value.operations = ("generate",)
            local.return_value.execute = AsyncMock()
            result = await router.execute(self.invocation(envelope={
                "nai_prompt": {"positive": "银发女孩坐在窗边", "negative": "不要黑发"},
            }), (), self.dispatch)
            local.return_value.execute.assert_not_awaited()
        self.assertEqual(self.requests[0]["prompt_text"], "银发女孩坐在窗边")
        self.assertEqual(self.requests[0]["negative"], "不要黑发")
        self.assertEqual(result.images, (image_bytes("blue"),))
        self.assertEqual(self.fences, 1)
        self.api.validate_companion_prompt.assert_not_called()
        self.api.generate_for_companion.assert_awaited_once()

    async def test_authority_revocation_prevents_the_plugin_call(self):
        async def revoked():
            raise NativeImageError("image_authority_revoked", unconfirmed=False)
        with self.assertRaisesRegex(NativeImageError, "image_authority_revoked"):
            await self.backend.execute(self.invocation(), (), revoked)
        self.api.generate_for_companion.assert_not_awaited()

    async def test_direct_mode_never_silently_drops_edit_references(self):
        self.mode = "direct"
        with self.assertRaises(NativeImageError):
            await self.backend.execute(self.invocation("edit"), (), self.dispatch)
        self.api.generate_for_companion.assert_not_awaited()

    async def test_unsupported_parameters_are_rejected_before_paid_dispatch(self):
        with self.assertRaisesRegex(NativeImageError, "unsupported_image_parameter"):
            await self.backend.execute(self.invocation(parameters={"steps": 28}), (), self.dispatch)
        self.assertEqual(self.fences, 0)
        self.api.generate_for_companion.assert_not_awaited()

    async def test_failure_after_dispatch_does_not_try_another_paid_backend(self):
        self.api.generate_for_companion.side_effect = TimeoutError("synthetic response lost")
        router = OutputRoutingBackend(
            {"enabled": True, "backend": "auto", "sd_webui": {"base_url": "http://example.test"},
             "operation_routes": {"generate": ["nai", "sd_webui"], "edit": []}},
            self.root / "routes", context=self.context)
        with patch("astrbot_host.native_extensions.image_native.output_routing.NativeTransportBackend") as local:
            local.return_value.operations = ("generate",)
            local.return_value.execute = AsyncMock()
            with self.assertRaisesRegex(NativeImageError, "nai_generation_timed_out"):
                await router.execute(self.invocation(), (), self.dispatch)
            local.return_value.execute.assert_not_awaited()
        self.api.generate_for_companion.assert_awaited_once()

    async def test_confirmed_disabled_result_can_fall_back_without_repeating_a_paid_request(self):
        self.api.generate_for_companion.side_effect = None
        self.api.generate_for_companion.return_value = {"handled": False, "reason": "disabled"}
        router = OutputRoutingBackend(
            {"enabled": True, "backend": "auto", "sd_webui": {"base_url": "http://example.test"},
             "operation_routes": {"generate": ["nai", "sd_webui"], "edit": []}},
            self.root / "routes", context=self.context)
        with patch("astrbot_host.native_extensions.image_native.output_routing.NativeTransportBackend") as local:
            local.return_value.operations = ("generate",)
            local.return_value.execute = AsyncMock(return_value="fallback")
            self.assertEqual(await router.execute(self.invocation(), (), self.dispatch), "fallback")
            local.return_value.execute.assert_awaited_once()
        self.api.generate_for_companion.assert_awaited_once()

    async def test_opaque_error_notes_cannot_be_used_as_proof_to_switch_backends(self):
        self.api.generate_for_companion.side_effect = None
        self.api.generate_for_companion.return_value = {
            "handled": True, "image_path": "", "note": "401 unauthorized; must-not-save"}
        router = OutputRoutingBackend(
            {"enabled": True, "backend": "nai", "operation_routes": {"generate": ["nai", "sd_webui"], "edit": []}},
            self.root / "routes", context=self.context)
        with patch("astrbot_host.native_extensions.image_native.output_routing.NativeTransportBackend") as local:
            local.return_value.operations = ("generate",)
            local.return_value.execute = AsyncMock()
            with self.assertRaises(NativeImageError) as caught:
                await router.execute(self.invocation(), (), self.dispatch)
            local.return_value.execute.assert_not_awaited()
        self.assertTrue(caught.exception.unconfirmed)
        self.assertEqual(caught.exception.diagnostics[0]["reason"], "nai_generation_unconfirmed")
        self.assertNotIn("must-not-save", str(caught.exception.diagnostics))

    async def test_missing_result_is_unconfirmed_and_does_not_leak_plugin_messages(self):
        self.api.generate_for_companion.side_effect = None
        self.api.generate_for_companion.return_value = {"handled": True, "note": "secret"}
        with self.assertRaises(NativeImageError) as raised:
            await self.backend.execute(self.invocation(), (), self.dispatch)
        self.assertTrue(raised.exception.unconfirmed)
        self.assertNotIn("secret", str(raised.exception))

    def test_configuration_roundtrip_reuses_the_plugin_without_storing_its_keys(self):
        api = ImageExtensionAPI(data_root=self.root, config_path=self.root / "image.json",
                                version="test", context=self.context)
        self.addCleanup(api.close)
        before = api.output_configuration()
        saved = api.save_output_configuration(before["revision"], {
            "enabled": True, "backend": "nai",
            "operation_routes": {"generate": ["nai"], "edit": ["nai"]},
        })
        self.assertEqual(saved["settings"]["operation_routes"]["generate"], ["nai"])
        self.assertEqual(api.companion_v2_native().owner.backend.operations, ("generate", "edit"))
        self.assertTrue(saved["nai"]["available"])
        self.assertNotIn("nai", saved["settings"])
        self.assertNotIn("must-not-be-projected", (self.root / "image.json").read_text())
        self.available = False
        reread = api.output_configuration()
        self.assertFalse(reread["nai"]["available"])
        self.assertEqual(reread["revision"], saved["revision"])
        self.assertEqual(reread["settings"]["operation_routes"]["edit"], ["nai"])

    async def test_confirmed_nai_preflight_refusals_surface_sanitized_note_and_mark_confirmed(self):
        cases = (
            (
                {"handled": True, "image_path": "", "note": "🚫 上游返回 HTTP 400：参数错误。\n详情: invalid size https://secret.example/v1 sk-abcdef1234567890 pst-novelaiSecretToken99"},
                "nai_request_rejected",
                400,
                False,
            ),
            (
                {"handled": True, "image_path": "", "note": "🚫 当前模型不支持参考图编辑模式，请切换模型"},
                "nai_request_rejected",
                400,
                False,
            ),
            (
                {"handled": True, "image_path": "", "note": "🚫 精准参考（director）被上游拒绝：参数校验失败"},
                "nai_request_rejected",
                400,
                False,
            ),
            (
                {"handled": True, "image_path": "", "note": "❌ 插件未配置 image_gen_key，请先在插件管理面板填入 token。"},
                "nai_plugin_unavailable",
                0,
                False,
            ),
            (
                {"handled": True, "image_path": "", "note": "⏱ 生图超时。上游可能仍在生成（可能已扣费），请稍后手动重试。"},
                "nai_generation_timed_out",
                0,
                True,
            ),
        )
        for payload, expected_code, expected_status, expected_unconfirmed in cases:
            with self.subTest(expected_code=expected_code, note=payload["note"][:24]):
                self.api.generate_for_companion.side_effect = None
                self.api.generate_for_companion.return_value = payload
                with self.assertRaises(NativeImageError) as raised:
                    await self.backend.execute(self.invocation(), (), self.dispatch)
                self.assertEqual(raised.exception.code, expected_code)
                self.assertEqual(raised.exception.unconfirmed, expected_unconfirmed)
                diag = raised.exception.diagnostics[0]
                self.assertEqual(diag["reason"], expected_code)
                self.assertEqual(diag["status"], expected_status)
                self.assertTrue(diag["detail"])
                self.assertNotIn("secret.example", diag["detail"])
                self.assertNotIn("sk-abcdef1234567890", diag["detail"])
                self.assertNotIn("pst-novelaiSecretToken99", diag["detail"])

    def test_nai5_backend_enriches_tool_prompt_schema_only_for_v5_tag_mode(self):
        from astrbot_host.core_reply_image_prompt import core_image_tool_contract

        for model_name in ("nai-diffusion-5-full", "nai-diffusion-5-curated", "nai5", "nai5-curated"):
            _, v5_params = core_image_tool_contract(
                "image.generate",
                "",
                {"properties": {"prompt": {"type": "string"}}},
                image_values={"nai_backend": True, "nai_model": model_name, "prompt_format": "nai"},
            )
            desc = v5_params["properties"]["prompt"]["description"]
            self.assertIn("NovelAI Diffusion V5", desc)
            self.assertIn("1.3::tag::", desc)

        _, v45_params = core_image_tool_contract(
            "image.generate",
            "",
            {"properties": {"prompt": {"type": "string"}}},
            image_values={"nai_backend": True, "nai_model": "nai-diffusion-4-5-full", "prompt_format": "nai"},
        )
        self.assertEqual(v45_params["properties"]["prompt"]["description"], "画面描述。")

        _, natural_params = core_image_tool_contract(
            "image.generate",
            "",
            {"properties": {"prompt": {"type": "string"}}},
            image_values={"nai_backend": True, "nai_model": "nai-diffusion-5-full", "prompt_format": "natural"},
        )
        self.assertEqual(natural_params["properties"]["prompt"]["description"], "画面描述。")

        _, edit_params = core_image_tool_contract(
            "image.edit",
            "",
            {"properties": {"prompt": {"type": "string"}, "negative_prompt": {"type": "string"}}},
            image_values={
                "nai_backend": True, "nai_model": "nai-diffusion-5-full", "prompt_format": "nai",
                "tool_prompt_routes": {"image.edit": {"prompt_format": "natural"}},
            },
        )
        self.assertNotIn("NovelAI", edit_params["properties"]["prompt"]["description"])
        self.assertNotIn("英文逗号", edit_params["properties"]["negative_prompt"]["description"])

    def test_negative_prompt_tool_schema_reflects_negative_mode_and_format(self):
        from astrbot_host.core_reply_image_prompt import core_image_tool_contract

        for mode in ("safe_default", "merge"):
            _, params = core_image_tool_contract(
                "image.generate",
                "",
                {"properties": {"prompt": {"type": "string"}, "negative_prompt": {"type": "string"}}},
                image_values={"negative_mode": mode, "prompt_format": "nai"},
            )
            desc = params["properties"]["negative_prompt"]["description"]
            self.assertIn("后端按当前设置处理默认排除项", desc)
            self.assertIn("英文逗号分隔", desc)

        _, replaced = core_image_tool_contract(
            "image.generate",
            "",
            {"properties": {"prompt": {"type": "string"}, "negative_prompt": {"type": "string"}}},
            image_values={"negative_mode": "replace", "prompt_format": "natural"},
        )
        self.assertIn("完全替换模式", replaced["properties"]["negative_prompt"]["description"])

    async def test_multi_character_partitions_forward_to_nai_and_manifest_validates_bounds(self):
        from astrbot_host.core_reply_image_prompt import (
            core_image_tool_contract,
            resolve_identity_reference_call,
        )
        from astrbot_host.native_extensions.image_native.adapter import PLUGIN_ID
        from companion_v2.capabilities.native import parse_manifest
        from companion_v2.conversation.media.output_settings import DEFAULTS, apply_prompts

        api = ImageExtensionAPI(data_root=self.root / "ext", config_path=self.root / "ext-image.json",
                                version="test", context=self.context)
        self.addCleanup(api.close)
        provider = api.companion_v2_native()
        manifest = provider.manifest()
        parse_manifest(manifest, plugin_id=PLUGIN_ID, version="test")
        gen_tool = next(t for t in manifest["tools"] if t["action"] == "image.generate")
        self.assertIn("characters", gen_tool["parameters"]["properties"])

        _, non_nai = core_image_tool_contract(
            "image.generate", "", json.loads(json.dumps(gen_tool["parameters"]))
        )
        self.assertNotIn("characters", non_nai["properties"])

        _, nai_supported = core_image_tool_contract(
            "image.generate",
            "",
            json.loads(json.dumps(gen_tool["parameters"])),
            image_values={"nai_backend": True, "nai_characters_supported": True},
        )
        self.assertIn("characters", nai_supported["properties"])
        self.assertIn("characters 数组分区描述", nai_supported["properties"]["prompt"]["description"])

        applied = apply_prompts(
            {"prompt": "1girl, 1boy, cafe", "characters": [{"prompt": "1girl, silver hair"}, {"prompt": "1boy"}]},
            "image.generate",
            {**DEFAULTS, "text2img_fixed_prompt": "single_role_fixed_tags"},
        )
        self.assertNotIn("single_role_fixed_tags", applied["prompt"])

        fake_session = NS(
            state={"_image_reference_material": {
                "references": [{"id": "role-face", "roles": ["identity"], "usage": {"base_identity": True}}],
            }},
            catalog=lambda: (NS(spec=NS(action="image.generate")), NS(spec=NS(action="image.edit"))),
        )
        resolved_action, _ = resolve_identity_reference_call(
            fake_session,
            "image.generate",
            {"prompt": "1girl, 1boy", "characters": [{"prompt": "1girl"}, {"prompt": "1boy"}]},
        )
        self.assertEqual(resolved_action, "image.generate")

        self.assertFalse(self.backend.status()["characters_supported"])
        self.assertFalse(self.backend.status()["supports_multi_char"])
        unsupported = self.invocation("generate", envelope={"arguments": {
            "characters": [{"prompt": "first character"}, {"prompt": "second character"}],
        }})
        with self.assertRaisesRegex(NativeImageError, "unsupported_image_characters"):
            await self.backend.execute(unsupported, (), self.dispatch)
        self.api.generate_for_companion.assert_not_awaited()
        self.assertEqual(self.fences, 0)

        self.characters_supported = True
        self.assertTrue(self.backend.status()["characters_supported"])
        self.assertTrue(self.backend.status()["supports_multi_char"])
        await self.backend.execute(
            self.invocation(
                "generate",
                envelope={
                    "arguments": {
                        "prompt": "1girl, 1boy, evening street",
                        "characters": [
                            {"prompt": "1girl, silver hair", "x": 0.3, "y": 0.5},
                            {"prompt": "1boy, dark coat", "x": 0.7},
                        ],
                    }
                },
            ),
            (),
            self.dispatch,
        )
        self.assertEqual(
            self.requests[-1]["characters"],
            [
                {"prompt": "1girl, silver hair", "x": 0.3, "y": 0.5},
                {"prompt": "1boy, dark coat", "x": 0.7, "y": 0.5},
            ],
        )
