"""Regression: proactive generated image above chat budget recovers original from native receipt."""

import base64
from dataclasses import replace
import hashlib
from io import BytesIO
import json
import unittest
from unittest.mock import Mock

from PIL import Image

from companion_v2.capabilities.models import CapabilityAuthorizationState
from companion_v2.capabilities.repositories import CapabilityRepository
from companion_v2.configuration.models import ConfigLayer, ConfigTarget
from companion_v2.conversation.media.models import MIME_TYPES, MAX_IMAGE_BYTES
from companion_v2.delivery.media import ImageDeliveryEnvelope
from companion_v2.execution.models import digest
from companion_v2.model_gateway.models import Amount, BudgetPolicy
from tests.native_image_support import NativeImageFixture
from tests.proactive_support import ContactFixture
from tests.test_role_tool_loop import answered
from tests.test_semantic_integration import SemanticPort


class ProactiveImageReceiptRegressionTests(NativeImageFixture, ContactFixture, unittest.IsolatedAsyncioTestCase):
    async def image_app(self):
        registry = self.create_image_port(self.root.parent / "proactive-image-native", self.clock.now)
        context = self.contact_context()
        package = registry.declarations()[0].descriptor.package
        repo = CapabilityRepository(self.runtime)
        now = self.clock.now()
        repo.register_descriptor(package, registered_at=now).unwrap()
        repo.acquire(extension_id=package.extension_id, package_id=package.package_id,
                     package_version=package.package_version, expected_revision=0, observed_at=now).unwrap()
        repo.set_role_enabled(extension_id=package.extension_id, bot_id=context.scope.bot_id,
                              role=context.role_binding.role, enabled=True, expected_revision=0,
                              observed_at=now).unwrap()
        for capability in package.capabilities:
            repo.set_authorization(extension_id=package.extension_id, capability_id=capability,
                subject=context.actor.subject, scope=context.scope, state=CapabilityAuthorizationState.ACTIVE,
                expected_revision=0, observed_at=now).unwrap()
        budget = BudgetPolicy(*(Amount(100000, 100000) for _ in range(5)), enabled=False)
        self.sender = replace(self.sender, supports_images=True)
        host = self.host(tool_port=registry, budget=budget)
        self.semantic = host.application.attach_semantics(SemanticPort())
        await self.start(host)
        app = host.application
        self.settings(app, {"enabled": True, "automatic_enabled": True}).unwrap()
        from companion_v2.conversation.media.output_settings import GROUP as IMAGE_OUTPUT_GROUP
        target = ConfigTarget(context.scope.installation_id, ConfigLayer.ROLE,
                              context.role_binding.role, bot_id=context.scope.bot_id)
        snapshot = app.configuration.read(self.core, target=target, group_id=IMAGE_OUTPUT_GROUP,
                                          observed_at=self.clock.now()).unwrap()
        app.configuration.patch(self.core, target=target, group_id=IMAGE_OUTPUT_GROUP,
            expected_edit_token=snapshot.edit_token,
            changes={IMAGE_OUTPUT_GROUP + ".proactive_enabled": True,
                     IMAGE_OUTPUT_GROUP + ".proactive_probability": 1.0,
                     IMAGE_OUTPUT_GROUP + ".proactive_max_daily": 1},
            operation=self.operation(target.authorization_scope, owner=IMAGE_OUTPUT_GROUP),
            observed_at=self.clock.now()).unwrap()
        return app, context, registry

    async def test_proactive_image_above_chat_budget_is_recovered_from_native_receipt(self):
        app, context, _registry = await self.image_app()
        with BytesIO() as buffer:
            Image.new("RGB", (1400, 1300)).save(buffer, format="PNG", compress_level=0)
            raw = buffer.getvalue()
        self.assertGreater(len(raw), MAX_IMAGE_BYTES)

        async def large_image(invocation, references, before_dispatch):
            await before_dispatch()
            self.image_backend.calls.append((invocation, references))
            return self.image_backend.result_type(images=(raw,), receipt={"backend": "synthetic"})

        self.image_backend.execute = large_image

        async def respond(envelope):
            return answered(json.dumps({"decision": "send", "text": "窗边的光很柔。",
                "image_prompt": "窗边的书和热茶，水彩插画。"}, ensure_ascii=False))

        self.model_behavior = respond
        opportunity = self.opportunity("generated-image")
        intent = self.intent(opportunity, sources=(self.source(app, "generated-image-source"),))
        app.contact_schedule.validate_origin = Mock()
        app.contact_schedule._origin = Mock(return_value=(None, {"role_instruction": "原角色"}, None))
        task = (await app.proactive.contact(context, opportunity, (intent,), role_instruction="原角色",
            selection_seed="generated-image", automatic_origin={
                "batch_id": "generated-image-batch", "role_hash": digest("原角色"),
            })).unwrap().task
        await self.delivery_state(app, task.task_id, "delivered")

        observation = app.proactive.observe(context, task.task_id).unwrap()
        generation = observation["stage_metrics"]["image_generation"]
        self.assertEqual(generation, {"state": "passed"})
        self.assertEqual(len(self.image_backend.calls), 1)
        self.assertEqual(len(self.sent), 2)
        envelope = self.sent[1]
        self.assertIsInstance(envelope, ImageDeliveryEnvelope)
        image = envelope.images[0]
        content = base64.b64decode(image.data_base64, validate=True)
        self.assertLessEqual(len(content), MAX_IMAGE_BYTES)
        self.assertIn(image.descriptor.mime_type, MIME_TYPES)
        self.assertEqual(len(content), image.descriptor.byte_count)
        self.assertEqual(hashlib.sha256(content).hexdigest(), image.descriptor.content_hash)
        self.assertNotEqual(image.descriptor.content_hash, hashlib.sha256(raw).hexdigest())
        self.assertEqual(image.parent.owner, "image.native")
        self.assertEqual(image.parent.source_id, "native:contact-" + digest(task.task_id))


if __name__ == "__main__":
    unittest.main()
