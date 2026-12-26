"""Tests for explicit QZone life image subject_mode and real proactive identity reference resolution."""

from __future__ import annotations

from contextlib import nullcontext
from datetime import datetime, timezone
import hashlib
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock

from companion_v2.configuration.models import ConfigLayer, ConfigTarget
from companion_v2.conversation.media.output_settings import (
    GROUP as IMAGE_OUTPUT_GROUP,
    OWNER as IMAGE_OUTPUT_OWNER,
    ImageOutputConfigurationOwner,
    configuration_fields as image_output_fields,
)
from companion_v2.execution.models import TaskContext
from companion_v2.foundation.refs import AudienceRef, OperationRef, VersionRef
from companion_v2.proactive.generated_images import ProactiveImages
from companion_v2.qzone.life_images import QzoneLifeImageGenerator
from companion_v2.references.models import ReferenceKind, ReferenceRole
from companion_v2.references.service import ReferenceAssetService
from companion_v2.references.usage import default_usage
from tests.native_image_support import NativeImageFixture
from tests.test_conversation_images import image_bytes
from tests.test_conversation_messages import MessageFixture
from tests.test_management_access import NOW, SCOPE
from tests.test_reference_assets import SettingsStub, digest_of, payload_for


class QzoneLifeImageSubjectModeTests(NativeImageFixture):
    async def test_life_image_generator_passes_explicit_subject_mode_for_scene_and_character(self):
        self.grant(self.important, SCOPE, "extension.tool.invoke")
        host = await self.image_host()
        app = host.application
        context = TaskContext(
            self.important,
            self.identity.resolve_role(SCOPE, observed_at=NOW).unwrap(),
            AudienceRef(SCOPE, (self.important.subject,)),
        )
        captured_calls = []

        async def _fake_generate(run, prompt, identity, *, invocation_id, call_id,
                                 on_dispatch=None, subject_mode=None):
            captured_calls.append({
                "prompt": prompt,
                "identity": identity,
                "subject_mode": subject_mode,
            })
            run.begin_effect()
            return NS(
                state="succeeded",
                effect="committed",
                operation_id=f"op-{len(captured_calls)}",
                receipt_ref=f"rcpt-{len(captured_calls)}",
                images=(NS(content=image_bytes("blue"), descriptor=NS(mime_type="image/png")),),
            )

        app.qzone_life_images.port = NS(
            role_image_route=lambda ctx, identity=None: NS(descriptor=NS(tool=NS(action="image.generate"))),
            generate_role_image=AsyncMock(side_effect=_fake_generate),
        )

        img_scene = await app.qzone_life_images.generate(
            context,
            "傍晚雨停后的安静老街，湿润石板路倒映暖黄色路灯",
            operation_key="qzone-subject-scene",
            include_character=False,
        )
        self.assertIsNotNone(img_scene)

        img_char = await app.qzone_life_images.generate(
            context,
            "傍晚在公园散步，穿着浅蓝针织开衫",
            operation_key="qzone-subject-char",
            include_character=True,
        )
        self.assertIsNotNone(img_char)

        self.assertEqual(len(captured_calls), 2)
        self.assertEqual(captured_calls[0]["subject_mode"], "scene_only")
        self.assertIsNone(captured_calls[0]["identity"])
        self.assertEqual(captured_calls[1]["subject_mode"], "character")

    async def test_scene_only_qzone_life_image_does_not_inject_character_fixed_prompt(self):
        self.grant(self.important, SCOPE, "extension.tool.invoke")
        host = await self.image_host()
        app = host.application
        context = TaskContext(
            self.important,
            self.identity.resolve_role(SCOPE, observed_at=NOW).unwrap(),
            AudienceRef(SCOPE, (self.important.subject,)),
        )
        target = ConfigTarget(
            context.scope.installation_id,
            ConfigLayer.ROLE,
            context.role_binding.role,
            bot_id=context.scope.bot_id,
        )
        owner = ImageOutputConfigurationOwner(self.runtime)
        current = owner.read(target, image_output_fields())
        operation = OperationRef(
            "op-qzone-fixed-prompt",
            IMAGE_OUTPUT_OWNER,
            target.authorization_scope,
            VersionRef("op-qzone-fixed-prompt", 1),
            "op-qzone-fixed-prompt",
        )
        owner.write(
            target,
            image_output_fields(),
            operation=operation,
            expected_edit_token=current.edit_token,
            changes={
                f"{IMAGE_OUTPUT_GROUP}.style": "custom",
                f"{IMAGE_OUTPUT_GROUP}.style_prompt": "",
                f"{IMAGE_OUTPUT_GROUP}.text2img_fixed_prompt": "SIGNATURE_CHARACTER_LOOK_MARKER",
                f"{IMAGE_OUTPUT_GROUP}.apply_fixed_prompt_only_for_character": True,
            },
            observed_at=NOW,
        )

        # Scene-only QZone image must NOT inherit text2img_fixed_prompt.
        scene_img = await app.qzone_life_images.generate(
            context,
            "窗台上的雨滴与暖黄色台灯，安静的傍晚街角",
            operation_key="qzone-no-leak-scene",
            include_character=False,
        )
        self.assertIsNotNone(scene_img)
        self.assertEqual(len(self.image_backend.calls), 1)
        scene_invocation, _ = self.image_backend.calls[0]
        self.assertNotIn("SIGNATURE_CHARACTER_LOOK_MARKER", scene_invocation.prompt)

        # Character QZone image keeps subject_mode="character" and injects text2img_fixed_prompt.
        char_img = await app.qzone_life_images.generate(
            context,
            "在窗边泡热茶微笑看着窗外",
            operation_key="qzone-keep-char",
            include_character=True,
        )
        self.assertIsNotNone(char_img)
        self.assertEqual(len(self.image_backend.calls), 2)
        char_invocation, _ = self.image_backend.calls[1]
        self.assertIn("SIGNATURE_CHARACTER_LOOK_MARKER", char_invocation.prompt)


class ProactiveIdentityReferenceResolutionTests(MessageFixture):
    def setUp(self):
        super().setUp()
        self.ref_settings = SettingsStub(enabled=True)
        self.ref_service = ReferenceAssetService(
            self.runtime,
            self.tasks,
            settings=self.ref_settings,
            authorize=lambda context, **kwargs: True,
        )
        self.app = NS(
            references=self.ref_service,
            reference_settings=self.ref_settings,
            messages=NS(role_profile_context=None),
            state_maintenance=None,
        )
        self.proactive = ProactiveImages(self.runtime, app=self.app)

    def _register(self, asset_id: str, *, role: ReferenceRole, base_identity: bool = False):
        raw = payload_for(f"bytes-{asset_id}")
        asset = self.ref_service.register_asset(
            self.context,
            asset_id=asset_id,
            kind=ReferenceKind.REFERENCE_IMAGE,
            role=role,
            content_hash=digest_of(raw),
            size_bytes=len(raw),
            mime_type="image/png",
            media_ref=f"media-{asset_id}",
            payload=raw,
        ).unwrap()
        if base_identity:
            usage = {**default_usage(), "base_identity": True}
            self.ref_service.assets.update_registration(
                self.ref_service.owner(self.context),
                asset.asset_id,
                label=asset.label,
                roles=(role,),
                expected_revision=asset.revision,
                updated_at=self.clock.now(),
                usage=usage,
            )
        return asset

    def test_prefers_base_identity_asset_over_earlier_identity_asset(self):
        self._register("id-first", role=ReferenceRole.IDENTITY, base_identity=False)
        self._register("id-base", role=ReferenceRole.IDENTITY, base_identity=True)
        resolved = self.proactive._resolve_identity_reference(self.app, self.context, self.clock.now())
        self.assertEqual(resolved, "id-base")

    def test_falls_back_to_first_identity_asset_when_no_base_identity_marked(self):
        self._register("outfit-only", role=ReferenceRole.OUTFIT)
        self._register("id-fallback-1", role=ReferenceRole.IDENTITY)
        self._register("id-fallback-2", role=ReferenceRole.IDENTITY)
        resolved = self.proactive._resolve_identity_reference(self.app, self.context, self.clock.now())
        self.assertEqual(resolved, "id-fallback-1")

    def test_returns_none_when_disabled_or_no_identity_assets(self):
        self._register("scene-only", role=ReferenceRole.SCENE)
        self.assertIsNone(self.proactive._resolve_identity_reference(self.app, self.context, self.clock.now()))

        self._register("id-base", role=ReferenceRole.IDENTITY, base_identity=True)
        self.assertEqual(
            self.proactive._resolve_identity_reference(self.app, self.context, self.clock.now()),
            "id-base",
        )
        self.ref_settings.options["enabled"] = False
        self.assertIsNone(self.proactive._resolve_identity_reference(self.app, self.context, self.clock.now()))

    def test_proactive_generate_passes_real_base_identity_only_when_character_included(self):
        import asyncio

        self._register("id-other", role=ReferenceRole.IDENTITY, base_identity=False)
        self._register("id-primary", role=ReferenceRole.IDENTITY, base_identity=True)

        captured = []

        async def _fake_generate_role_image(_run, prompt, identity_ref, **kwargs):
            captured.append((prompt, identity_ref, kwargs))
            return NS(state="failed", images=(), effect="not_committed", error_code="stop")

        self.proactive.check = lambda *_a, **_kw: 5
        self.proactive.quota = NS(
            admit_proactive_message=lambda *_a: None,
            reserve_proactive_message=lambda *_a: "slot",
            release_proactive_message=lambda *_a: None,
        )
        self.proactive.port = NS(
            application=self.app,
            role_image_route=lambda _ctx: True,
            generate_role_image=_fake_generate_role_image,
            image_prompt_backend_info=lambda *_a, **_kw: {"mode": "natural", "backend": "openai"},
        )
        run = NS(
            task=NS(spec=NS(context=self.context)),
            supervisor=NS(now=self.clock.now),
            validate=lambda: None,
            begin_effect=lambda: None,
        )

        asyncio.run(
            self.proactive.generate(
                run,
                "contact-char",
                "在咖啡馆窗边喝冰拿铁自拍",
                "hash-char",
                subject_mode="character_scene",
                visual_worthy=True,
                gate_engine="rules",
            )
        )
        asyncio.run(
            self.proactive.generate(
                run,
                "contact-scene",
                "窗台上的咖啡杯和雨滴",
                "hash-scene",
                subject_mode="scene_only",
                visual_worthy=True,
                gate_engine="rules",
            )
        )

        self.assertEqual(len(captured), 2)
        self.assertEqual(captured[0][1], "id-primary")
        self.assertEqual(captured[0][2].get("subject_mode"), "character")
        self.assertIsNone(captured[1][1])
        self.assertEqual(captured[1][2].get("subject_mode"), "scene_only")


if __name__ == "__main__":
    unittest.main()
