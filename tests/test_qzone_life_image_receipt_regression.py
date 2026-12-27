"""Regression: a QZone life image above the chat intake budget is recovered from its native receipt."""

from dataclasses import replace
from io import BytesIO
import json
import unittest

from PIL import Image

from companion_v2.capabilities.models import CapabilityAuthorizationState
from companion_v2.capabilities.repositories import CapabilityRepository
from companion_v2.conversation.flow import ConversationPolicy
from companion_v2.conversation.media.models import MAX_IMAGE_BYTES
from companion_v2.execution.models import TaskContext
from companion_v2.foundation.refs import AudienceRef
from companion_v2.qzone.images import MAX_IMAGE_BYTES as QZONE_MAX_IMAGE_BYTES
from tests.native_image_support import NativeImageFixture
from tests.test_host_application import HostFixture
from tests.test_management_access import NOW, SCOPE


class QzoneLifeImageReceiptRegressionTests(NativeImageFixture, HostFixture, unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        super().setUp()
        self.image_directory = self.root.parent / "image-native-v2"
        self.native_registry = self.create_image_port(self.image_directory, self.clock.now)
        self.providers = tuple(replace(p, capabilities=("text", "tools", "image")) for p in self.providers)
        self.sender = replace(self.sender, supports_images=True)
        self.package = self.native_registry.declarations()[0].descriptor.package
        self.capabilities = CapabilityRepository(self.runtime)
        self.capabilities.register_descriptor(self.package, registered_at=NOW).unwrap()
        self.capabilities.acquire(extension_id=self.package.extension_id, package_id=self.package.package_id,
            package_version=self.package.package_version, expected_revision=0, observed_at=NOW).unwrap()
        self.capabilities.set_role_enabled(extension_id=self.package.extension_id, role=self.window.role,
            bot_id=SCOPE.bot_id, enabled=True, expected_revision=0, observed_at=NOW).unwrap()
        for capability in self.package.capabilities:
            self.capabilities.set_authorization(extension_id=self.package.extension_id, capability_id=capability,
                subject=self.important.subject, scope=SCOPE, state=CapabilityAuthorizationState.ACTIVE,
                expected_revision=0, observed_at=self.clock.now()).unwrap()

    async def test_life_image_above_chat_budget_is_recovered_from_its_native_receipt(self):
        self.grant(self.important, SCOPE, "extension.tool.invoke")
        host = await self.start(self.host(tool_port=self.native_registry, policy=ConversationPolicy(0, 0, 180, 0)))
        app = host.application
        context = TaskContext(self.important, self.identity.resolve_role(SCOPE, observed_at=NOW).unwrap(),
                              AudienceRef(SCOPE, (self.important.subject,)))
        with BytesIO() as buffer:
            Image.new("RGB", (1400, 1300)).save(buffer, format="PNG", compress_level=0)
            raw = buffer.getvalue()
        self.assertGreater(len(raw), MAX_IMAGE_BYTES)
        self.assertLessEqual(len(raw), QZONE_MAX_IMAGE_BYTES)

        async def large_image(invocation, references, before_dispatch):
            await before_dispatch()
            self.image_backend.calls.append((invocation, references))
            return self.image_backend.result_type(images=(raw,), receipt={"backend": "synthetic"})

        self.image_backend.execute = large_image
        image = await app.qzone_life_images.generate(context, "河边的风景", operation_key="large-life")
        task = self.runtime.read_one("SELECT * FROM execution_tasks WHERE kind = 'qzone.life_image'", ())
        record = json.loads(task["record_json"])
        self.assertEqual((task["state"], record["effect"]), ("succeeded", "committed"),
                         {"task_state": task["state"], "effect": record["effect"]})
        self.assertTrue(record["operation_id"] and record["receipt_ref"])
        self.assertIsNotNone(image)
        self.assertEqual(image.content, raw)
        self.assertEqual(image.mime_type, "image/png")
        self.assertEqual(len(self.image_backend.calls), 1)


if __name__ == "__main__":
    unittest.main()
