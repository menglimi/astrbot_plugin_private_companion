"""Tests for QZone life publish image route selection, validation, prompt-mode switching, and routing."""

from __future__ import annotations

from datetime import timedelta
import json
import re
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, patch

from astrbot_host.native_extensions.image_native.output_routing import OutputRoutingBackend
from astrbot_host.native_extensions.image_native.types import BackendResult
from astrbot_host.qzone_life_publish import QzoneLifePublisher
from companion_v2.capabilities.models import CapabilityAuthorizationState
from companion_v2.capabilities.repositories import CapabilityRepository
from companion_v2.configuration.models import ConfigurationError
from companion_v2.execution.models import TaskContext
from companion_v2.foundation.refs import AudienceRef
from companion_v2.model_gateway.models import Amount, BudgetPolicy
from companion_v2.qzone import configuration as qcfg
from companion_v2.references.prompt_authoring import (
    _profile_from_output_configuration,
    author_scene_image_prompt,
    detect_image_prompt_mode,
)
from tests.multi_host_support import MultiFixture
from tests.native_image_support import NativeImageFixture
from tests.test_conversation_images import image_bytes
from tests.test_host_application import HostFixture
from tests.test_management_access import NOW, SCOPE
from tests.test_qzone_images import ImageTransport, picture
from tests.test_qzone_life_publish import _configure_qzone_role, _patch_role_config, _save_role_profile_and_diary

_CJK_RE = re.compile(r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af]")


def _online_first_nai_second_config(*, nai_available: bool = True, nai_prompt_format: str = "nai") -> dict:
    return {
        "settings": {
            "enabled": True,
            "backend": "auto",
            "endpoints": [
                {
                    "id": "ep_online",
                    "name": "在线主力生图",
                    "enabled": True,
                    "platform": "openrouter",
                    "model": "google/gemini-2.5-flash-image",
                    "base_url": "https://example.invalid/v1",
                    "api_key": "test-key",
                },
            ],
            "operation_routes": {
                "generate": ["online:ep_online", "nai"],
                "edit": ["online:ep_online", "nai"],
            },
            "comfyui": {"base_url": ""},
            "sd_webui": {"base_url": ""},
        },
        "nai": {
            "available": nai_available,
            "prompt_format": nai_prompt_format,
            "default_model": "nai-diffusion-4-5-full",
            "operations": ["generate", "edit"],
        },
    }


class QzoneImageRouteConfigurationTests(unittest.TestCase):
    def test_defaults_metadata_and_field_definition(self):
        self.assertEqual(qcfg.DEFAULTS["life_publish_image_route"], "")
        self.assertIn("life_publish_image_route", qcfg.TEXT_FIELDS)
        meta = qcfg.FIELD_METADATA["life_publish_image_route"]
        self.assertEqual(meta["label"], "生活说说生图路线")
        self.assertIn("生图路线", meta["description"])

        fields = {field.field_id: field for field in qcfg.configuration_fields()}
        self.assertIn("qzone.life_publish_image_route", fields)
        field = fields["qzone.life_publish_image_route"]
        self.assertEqual(field.default, "")
        self.assertEqual(field.maximum_chars, 64)

    def test_validate_accepts_routes_and_rejects_invalid_values(self):
        for route, expected in (
            ("", ""),
            ("nai", "nai"),
            ("  nai  ", "nai"),
            ("comfyui", "comfyui"),
            ("sd_webui", "sd_webui"),
            ("online:ep_gemini", "online:ep_gemini"),
            ("a" * 64, "a" * 64),
        ):
            with self.subTest(route=route):
                validated = qcfg.validate({**qcfg.DEFAULTS, "life_publish_image_route": route})
                self.assertEqual(validated["life_publish_image_route"], expected)

        for bad in (123, None, True, "a" * 65, "nai\nrm", "nai\r", "nai\x00"):
            with self.subTest(bad=bad):
                with self.assertRaises(ConfigurationError) as caught:
                    qcfg.validate({**qcfg.DEFAULTS, "life_publish_image_route": bad})
                self.assertEqual(caught.exception.code, "qzone_configuration_invalid")


class PromptModePreferredRouteTests(unittest.IsolatedAsyncioTestCase):
    async def test_global_online_first_with_preferred_route_nai_switches_to_danbooru_no_humans(self):
        cfg = _online_first_nai_second_config(nai_available=True)
        port = NS(image_extension_api=lambda: NS(output_configuration=lambda: cfg))

        # Global default (#1) is online endpoint -> natural language.
        default_profile = detect_image_prompt_mode(port=port, operation="generate")
        self.assertFalse(default_profile.is_tag_based)
        self.assertEqual(default_profile.mode, "natural")
        self.assertEqual(default_profile.backend, "openrouter")

        # Per-call preferred_route="nai" promotes NAI -> tag mode.
        nai_profile = detect_image_prompt_mode(port=port, operation="generate", preferred_route="nai")
        self.assertTrue(nai_profile.is_tag_based)
        self.assertEqual(nai_profile.mode, "tag")
        self.assertEqual(nai_profile.backend, "nai")
        self.assertEqual(nai_profile.prompt_format, "nai")

        # Aliases like "novelai" also promote NAI.
        alias_profile = _profile_from_output_configuration(cfg, operation="generate", preferred_route="novelai")
        self.assertIsNotNone(alias_profile)
        self.assertTrue(alias_profile.is_tag_based)
        self.assertEqual(alias_profile.backend, "nai")

        # Scene-only authoring with preferred_route="nai" emits Danbooru tags with "no humans" and zero CJK.
        authored_nai = await author_scene_image_prompt(
            app=None,
            port=port,
            context=None,
            scene_prompt="傍晚雨停后的安静老街，湿润石板路倒映暖黄色路灯",
            include_character=False,
            source="qzone_life_image",
            preferred_route="nai",
        )
        self.assertEqual(authored_nai.mode, "tag")
        self.assertEqual(authored_nai.backend, "nai")
        self.assertFalse(_CJK_RE.search(authored_nai.prompt), f"CJK leaked to NAI prompt: {authored_nai.prompt!r}")
        self.assertIn("no humans", authored_nai.prompt)

        # Without preferred_route (global #1 online endpoint), natural-language mode is preserved.
        authored_online = await author_scene_image_prompt(
            app=None,
            port=port,
            context=None,
            scene_prompt="傍晚雨停后的安静老街，湿润石板路倒映暖黄色路灯",
            include_character=False,
            source="qzone_life_image",
            preferred_route="",
        )
        self.assertEqual(authored_online.mode, "natural")
        self.assertEqual(authored_online.backend, "openrouter")

    def test_unavailable_or_unmatched_preferred_route_falls_back_to_global_route(self):
        cfg_nai_off = _online_first_nai_second_config(nai_available=False)
        profile_off = _profile_from_output_configuration(cfg_nai_off, operation="generate", preferred_route="nai")
        self.assertIsNotNone(profile_off)
        self.assertFalse(profile_off.is_tag_based)
        self.assertEqual(profile_off.backend, "openrouter")

        cfg_nai_on = _online_first_nai_second_config(nai_available=True)
        profile_missing = _profile_from_output_configuration(
            cfg_nai_on, operation="generate", preferred_route="online:deleted_ep",
        )
        self.assertIsNotNone(profile_missing)
        self.assertFalse(profile_missing.is_tag_based)
        self.assertEqual(profile_missing.backend, "openrouter")


class QzoneLifeImagesRoutingE2ETests(NativeImageFixture, HostFixture, unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        super().setUp()
        self.image_directory = self.root.parent / "image-native-qzone-route"
        self.native_registry = self.create_image_port(self.image_directory, self.clock.now)
        self.package = self.native_registry.declarations()[0].descriptor.package
        self.capabilities = CapabilityRepository(self.runtime)
        self.capabilities.register_descriptor(self.package, registered_at=NOW).unwrap()
        self.capabilities.acquire(
            extension_id=self.package.extension_id,
            package_id=self.package.package_id,
            package_version=self.package.package_version,
            expected_revision=0,
            observed_at=NOW,
        ).unwrap()
        self.capabilities.set_role_enabled(
            extension_id=self.package.extension_id,
            role=self.window.role,
            bot_id=SCOPE.bot_id,
            enabled=True,
            expected_revision=0,
            observed_at=NOW,
        ).unwrap()
        for capability in self.package.capabilities:
            self.capabilities.set_authorization(
                extension_id=self.package.extension_id,
                capability_id=capability,
                subject=self.important.subject,
                scope=SCOPE,
                state=CapabilityAuthorizationState.ACTIVE,
                expected_revision=0,
                observed_at=self.clock.now(),
            ).unwrap()
        self.grant(self.important, SCOPE, "extension.tool.invoke")

    async def test_e2e_preferred_route_nai_dispatches_to_nai_with_danbooru_tags_when_global_is_online(self):
        cfg = _online_first_nai_second_config(nai_available=True)
        nai_calls = []
        online_calls = []

        async def _fake_nai_generate(owner, request):
            nai_calls.append(dict(request))
            out = self.root.parent / f"nai-qzone-{len(nai_calls)}.png"
            out.write_bytes(image_bytes("blue"))
            return {"handled": True, "image_path": str(out)}

        nai_api = NS(
            status=lambda: {
                "call_mode": "direct",
                "reference_supported": True,
                "default_model": "nai-diffusion-4-5-full",
                "prompt_format": "nai",
            },
            capability_status=lambda owner: {"available": True, "operations": ["generate", "edit"]},
            generate_for_companion=AsyncMock(side_effect=_fake_nai_generate),
        )
        nai_meta = NS(activated=True, star_cls=NS(extension_api=nai_api))
        self.image_context.get_registered_star = lambda name: nai_meta if name == "astrbot_plugin_nai_image" else None
        self.image_owner.backend = OutputRoutingBackend(
            cfg["settings"],
            self.root.parent / "routing-transport",
            context=self.image_context,
        )
        self.native_registry.image_extension_api = lambda: NS(output_configuration=lambda: cfg)

        async def _fake_online_execute(self_backend, invocation, references=(), before_dispatch=None):
            if callable(before_dispatch):
                await before_dispatch()
            online_calls.append({"prompt": invocation.prompt, "parameters": dict(invocation.parameters)})
            return BackendResult(
                images=(image_bytes("green"),),
                receipt={"backend": "online_api", "provider_ref": "online-ref-1"},
            )

        unbudgeted = BudgetPolicy(*(Amount(100000, 100000) for _ in range(5)), enabled=False)
        host = await self.start(self.host(tool_port=self.native_registry, budget=unbudgeted))
        app = host.application
        context = TaskContext(
            self.important,
            self.identity.resolve_role(SCOPE, observed_at=NOW).unwrap(),
            AudienceRef(SCOPE, (self.important.subject,)),
        )

        # Verify NativeExtensionRegistry.image_prompt_backend_info honors preferred_route.
        self.assertEqual(self.native_registry.image_prompt_backend_info(context)["mode"], "natural")
        nai_info = self.native_registry.image_prompt_backend_info(context, preferred_route="nai")
        self.assertEqual(nai_info["mode"], "tag")
        self.assertTrue(nai_info["tag_based"])
        self.assertEqual(nai_info["backend"], "nai")

        with patch(
            "astrbot_host.native_extensions.image_native.output_routing.OnlineImageBackend.execute",
            new=_fake_online_execute,
        ):
            # 1. preferred_route="nai" routes to NAI with Danbooru tags + "no humans".
            img_nai = await app.qzone_life_images.generate(
                context,
                "傍晚雨停后的安静老街，湿润石板路倒映暖黄色路灯",
                operation_key="qzone-route-nai-1",
                include_character=False,
                preferred_route="nai",
            )
            self.assertIsNotNone(img_nai)
            self.assertEqual(len(nai_calls), 1)
            self.assertEqual(len(online_calls), 0)
            sent_prompt = nai_calls[0]["prompt_text"]
            self.assertFalse(_CJK_RE.search(sent_prompt), f"CJK leaked to NAI: {sent_prompt!r}")
            self.assertIn("no humans", sent_prompt)

            # 2. Empty preferred_route follows global #1 online endpoint.
            img_online = await app.qzone_life_images.generate(
                context,
                "雨后窗台上的热茶杯",
                operation_key="qzone-route-default-1",
                include_character=False,
                preferred_route="",
            )
            self.assertIsNotNone(img_online)
            self.assertEqual(len(nai_calls), 1)
            self.assertEqual(len(online_calls), 1)
            self.assertIn("热茶杯", online_calls[0]["prompt"])


class QzoneLifePublisherRoutePropagationTests(MultiFixture, unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        super().setUp()
        self.clock.advance(timedelta(hours=1))  # 09:00 Asia/Shanghai

    async def test_life_publisher_propagates_configured_image_route_to_life_images(self):
        from astrbot_host.management_identity import dashboard_operator

        scene_text = "傍晚雨停后去巷口走了走，石板路上全是暖黄色的路灯倒影。"
        transport = ImageTransport(photos=1, text=scene_text, psc=True)
        with patch("astrbot_host.multi_controller.build_qzone_transport", return_value=transport):
            app = await self.start_host()
        session = self.controller.session
        context, _ = await session.synchronize(session.settings.target("first"))
        at = self.clock.now()
        _configure_qzone_role(self.controller, context, at, op_prefix="route-prop")
        operator = dashboard_operator(self.controller.runtime, "admin", at=at)
        _patch_role_config(
            app,
            operator,
            qcfg.target_for(context),
            qcfg.GROUP,
            qcfg.OWNER,
            {f"{qcfg.GROUP}.life_publish_image_route": "nai"},
            at=at,
            key="route-prop-image-route",
        )
        _save_role_profile_and_diary(
            self.controller,
            context,
            at,
            name="星缘",
            personality="安静温和",
            diary_body="雨停后出门散步，老街很安静。",
            op_prefix="route-prop",
        )

        captured_calls = []
        generated_img = picture("blue")

        async def _fake_generate_role_image(run, prompt, identity, *, invocation_id, call_id,
                                            on_dispatch=None, subject_mode=None, preferred_route=None):
            captured_calls.append({
                "prompt": prompt,
                "identity": identity,
                "subject_mode": subject_mode,
                "preferred_route": preferred_route,
            })
            run.begin_effect()
            return NS(
                state="succeeded",
                effect="committed",
                operation_id="life-route-op-1",
                receipt_ref="life-route-rcpt-1",
                images=(NS(content=generated_img.content,
                           descriptor=NS(mime_type=generated_img.mime_type)),),
            )

        cfg = _online_first_nai_second_config(nai_available=True)
        app.qzone_life_images.port = NS(
            role_image_route=lambda ctx, identity=None: NS(descriptor=NS(tool=NS(action="image.generate"))),
            image_extension_api=lambda: NS(output_configuration=lambda: cfg),
            generate_role_image=AsyncMock(side_effect=_fake_generate_role_image),
        )

        reply_json = json.dumps({
            "event_summary": "雨停后老街散步",
            "text": scene_text,
            "image_source": "generate",
            "album_image_id": "",
            "image_prompt": "傍晚雨停后的安静老街，湿润石板路倒映暖黄色路灯",
            "include_character": False,
        }, ensure_ascii=False)
        publisher = QzoneLifePublisher(self.controller, draw=lambda: 0.0)
        with patch.object(self.native.provider, "text_chat", AsyncMock(return_value=NS(completion_text=reply_json))):
            result = await publisher.tick(now=at)

        self.assertEqual(result["reason"], "published", result)
        self.assertEqual(result["image_count"], 1)
        self.assertEqual(len(captured_calls), 1)
        self.assertEqual(captured_calls[0]["preferred_route"], "nai")
        self.assertEqual(captured_calls[0]["subject_mode"], "scene_only")
        self.assertFalse(_CJK_RE.search(captured_calls[0]["prompt"]))
        self.assertIn("no humans", captured_calls[0]["prompt"])

    async def test_available_inspects_preferred_route_and_logs_debug_on_invalid_or_unavailable_fallback(self):
        from companion_v2.qzone.life_images import QzoneLifeImageGenerator

        gen = QzoneLifeImageGenerator(runtime=None)
        gen.app = NS(state="running", references=None, reference_settings=None)
        gen.runner = object()
        ctx = NS(scope=NS(kind=qcfg.ScopeKind.PRIVATE if hasattr(qcfg, "ScopeKind") else __import__("companion_v2.foundation.refs", fromlist=["ScopeKind"]).ScopeKind.PRIVATE))

        cfg_active = _online_first_nai_second_config(nai_available=False)
        gen.port = NS(
            role_image_route=lambda _ctx, _identity=None: NS(descriptor=NS(tool=NS(action="image.generate"))),
            image_extension_api=lambda: NS(output_configuration=lambda: cfg_active),
        )
        # Invalid preferred_route logs debug and falls back to global queue.
        with self.assertLogs("companion_v2.qzone.life_images", level="DEBUG") as cm_invalid:
            self.assertTrue(gen.available(ctx, self.clock.now(), preferred_route="nai\nrm"))
        self.assertTrue(any("回退全局队列" in line for line in cm_invalid.output))

        # Unavailable preferred_route ("nai" disabled while online endpoint is active) logs debug and falls back.
        with self.assertLogs("companion_v2.qzone.life_images", level="DEBUG") as cm_unavail:
            self.assertTrue(gen.available(ctx, self.clock.now(), preferred_route="nai"))
        self.assertTrue(any("当前不可用" in line for line in cm_unavail.output))

        # Disabled output configuration reports unavailable when inspecting preferred_route.
        cfg_disabled = _online_first_nai_second_config(nai_available=False)
        cfg_disabled["settings"]["enabled"] = False
        gen.port = NS(
            role_image_route=lambda _ctx, _identity=None: NS(descriptor=NS(tool=NS(action="image.generate"))),
            image_extension_api=lambda: NS(output_configuration=lambda: cfg_disabled),
        )
        self.assertFalse(gen.available(ctx, self.clock.now(), preferred_route="nai"))


if __name__ == "__main__":
    unittest.main()
