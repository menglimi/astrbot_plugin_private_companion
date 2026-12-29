"""Regression: QZone life images above the chat intake budget stay visible in the album projection."""

from dataclasses import replace
from datetime import timedelta
from hashlib import sha256
from io import BytesIO
import json
from types import SimpleNamespace as NS
import unittest

from PIL import Image

from companion_v2.capabilities.models import CapabilityAuthorizationState
from companion_v2.capabilities.repositories import CapabilityRepository
from companion_v2.conversation.flow import ConversationPolicy
from companion_v2.conversation.media.models import MAX_IMAGE_BYTES, MAX_IMAGE_PIXELS, ImageDescriptor
from companion_v2.execution.models import TaskContext, TaskError, TaskSpec, digest, encode, require
from companion_v2.foundation.refs import AudienceRef, ScopeKind, ScopeRef
from companion_v2.qzone.images import MAX_IMAGE_BYTES as QZONE_MAX_IMAGE_BYTES
from companion_v2.qzone.life_images import INVOCATION_PREFIX, KIND, TASK_PREFIX, QzoneLifeImageGenerator
from companion_v2.proactive.generated_images import _fit_proactive_image
from companion_v2.references.configuration import (
    GROUP as REFERENCE_GROUP, ReferenceConfigurationOwner, configuration_fields as reference_fields,
)
from companion_v2.references.management import MANAGEMENT_ACTION, MANAGEMENT_SCOPE, ReferenceMaterialManagement
from tests.native_image_support import NativeImageFixture
from tests.test_host_application import HostFixture
from tests.test_management_access import NOW, SCOPE


def _png_bytes(size: tuple[int, int], *, compress_level: int | None = None) -> bytes:
    with BytesIO() as buffer:
        options = {} if compress_level is None else {"compress_level": compress_level}
        Image.new("RGB", size).save(buffer, format="PNG", **options)
        return buffer.getvalue()


class _AlbumFixture(HostFixture, unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.app = (await self.start(self.host())).application
        self.context = TaskContext(
            self.important,
            require(self.identity.resolve_role(SCOPE, observed_at=NOW)),
            AudienceRef(SCOPE, (self.important.subject,)),
        )
        mgmt_scope = ScopeRef(self.runtime.installation_id, "companion", ScopeKind.SYSTEM, MANAGEMENT_SCOPE)
        self.grant(self.core, mgmt_scope, MANAGEMENT_ACTION)
        ref_owner = ReferenceConfigurationOwner(self.runtime)
        ref_target = self.app.reference_settings.target(self.context)
        ref_owner.write(
            ref_target, reference_fields(), changes={f"{REFERENCE_GROUP}.enabled": True}, reset=(),
            expected_revision=ref_owner.read(ref_target, reference_fields()).revision, observed_at=NOW,
        )

    def seed_life_task(self, operation_key):
        suffix = digest([self.context.key, operation_key])
        task_id = TASK_PREFIX + suffix
        invocation_id = INVOCATION_PREFIX + suffix
        created = NOW.isoformat()
        spec = TaskSpec(task_id, self.context, KIND, invocation_id, operation_key,
                        NOW, NOW + timedelta(seconds=300))
        record = {
            "spec": json.loads(encode(spec)),
            "effect": "committed",
            "result_ref": invocation_id,
            "operation_id": "op-" + operation_key,
            "receipt_ref": "rcpt-" + operation_key,
        }
        with self.runtime.transaction() as conn:
            conn.execute(
                """INSERT INTO execution_tasks(
                       task_id, origin_key, kind, lane, dedupe_key, request_hash, revision,
                       state, generation, attempt_no, attempt_id, next_run_at, deadline_at,
                       created_at, updated_at, record_json
                   ) VALUES (?, ?, ?, 'background', ?, ?, 1,
                             'succeeded', 1, 1, ?, ?, ?, ?, ?, ?)""",
                (
                    task_id, self.context.key, KIND, operation_key, "req-" + operation_key,
                    "att-" + operation_key, created, (NOW + timedelta(seconds=300)).isoformat(),
                    created, created, encode(record),
                ),
            )
        return invocation_id


class QzoneAlbumOverChatBudgetTests(_AlbumFixture):
    async def test_life_image_above_chat_budget_is_projected_into_the_album(self):
        raw = _png_bytes((1400, 1300), compress_level=0)
        self.assertGreater(len(raw), MAX_IMAGE_BYTES)
        self.assertLessEqual(len(raw), QZONE_MAX_IMAGE_BYTES)
        invocation_id = self.seed_life_task("album-large-life")
        image_id = f"generated-image:{invocation_id}:0"
        generated = self.app.messages.generated_images
        generated.read_qzone_life_image = lambda spec, op_id, rcpt, load_content=True: (
            {"operation_id": op_id, "frame_count": 1, "media_type": "image/png", "width": 1400, "height": 1300, "size_bytes": len(raw),
             "sha256": sha256(raw).hexdigest()},
            raw if load_content else b"",
        )

        page = generated.album_page(self.context, NOW, origin_kind="qzone")
        self.assertEqual([item.image_id for item in page["items"]], [image_id])
        from companion_v2.conversation.media.qzone_generated_album import QzoneLifeImageDescriptor
        item = page["items"][0]
        self.assertEqual((item.action, item.origin_kind), (KIND, "qzone"))
        self.assertIs(type(item.descriptor), QzoneLifeImageDescriptor)
        self.assertEqual((item.descriptor.width, item.descriptor.height, item.descriptor.byte_count),
                         (1400, 1300, len(raw)))
        self.assertEqual(item.descriptor.content_hash, sha256(raw).hexdigest())
        self.assertEqual(generated.album_count(self.context, NOW, origin_kind="qzone"), 1)
        self.assertEqual(generated.album_count(self.context, NOW, origin_kind="qzone", hidden_ids=(image_id,)), 0)
        self.assertEqual(generated.album_image(self.context, NOW, image_id).content, raw)

        manager = ReferenceMaterialManagement(self.app)
        self.assertEqual([entry.image_id for entry in manager._iter_album_items(self.context, NOW)], [image_id])
        registered = manager.register_from_album(
            self.core, self.context, at=NOW, image_id=image_id, label="河边", roles=["scene"],
            operation_key="album-large-life-ref",
        )
        self.assertEqual(registered["label"], "河边")

    async def test_static_receipt_must_match_the_actual_frames_dimensions_and_hash(self):
        invocation_id = self.seed_life_task("checked-life")
        generated = self.app.messages.generated_images
        generator = QzoneLifeImageGenerator(self.runtime)
        generator.port = generated
        result = NS(state="succeeded", effect="committed", images=(), error_code="host_image_limit",
                    operation_id="op", receipt_ref="receipt")
        out = BytesIO()
        Image.new("RGB", (12, 10), "red").save(
            out, format="PNG", save_all=True, append_images=[Image.new("RGB", (12, 10), "blue")])
        still = _png_bytes((12, 10))
        for raw, overrides in ((out.getvalue(), {}), (still, {"width": 13}), (still, {"sha256": "a" * 64}),
                               (still, {"size_bytes": len(still) + 1}), (still, {"media_type": "image/jpeg"})):
            with self.subTest(animated=raw != still, changes=overrides):
                def read(spec, op_id, rcpt, load_content=True):
                    return ({"operation_id": op_id, "frame_count": 1, "media_type": "image/png",
                             "width": 12, "height": 10, "size_bytes": len(raw),
                             "sha256": sha256(raw).hexdigest(), **overrides}, raw if load_content else b"")

                generated.read_qzone_life_image = read
                with self.assertRaises(TaskError):
                    generator._publish_image(None, result)
                with self.assertRaises(TaskError):
                    _fit_proactive_image(read(None, "op", "receipt"), "op")
                with self.assertRaises(TaskError):
                    generated.album_image(self.context, NOW, f"generated-image:{invocation_id}:0")

    async def test_life_image_above_pixel_or_edge_budget_is_projected(self):
        sizes = {
            "album-pixels-life": (5000, 4000),
            "album-edge-life": (9000, 100),
        }
        decoded = {key: _png_bytes(size) for key, size in sizes.items()}
        for key, size in sizes.items():
            raw = decoded[key]
            self.assertLessEqual(len(raw), MAX_IMAGE_BYTES)
            if key == "album-pixels-life":
                self.assertGreater(size[0] * size[1], MAX_IMAGE_PIXELS)
            else:
                self.assertGreater(max(size), 8192)
            with self.assertRaises(TaskError):
                ImageDescriptor(0, "image/png", size[0], size[1], len(raw), sha256(raw).hexdigest())
        invocation_ids = {key: self.seed_life_task(key) for key in sizes}
        generated = self.app.messages.generated_images
        generated.read_qzone_life_image = lambda spec, op_id, rcpt, load_content=True: (
            {"operation_id": op_id, "frame_count": 1, "media_type": "image/png", "width": sizes[spec.idempotency_key][0],
             "height": sizes[spec.idempotency_key][1], "size_bytes": len(decoded[spec.idempotency_key]),
             "sha256": sha256(decoded[spec.idempotency_key]).hexdigest()},
            decoded[spec.idempotency_key] if load_content else b"",
        )

        expected = {f"generated-image:{invocation_id}:0": key for key, invocation_id in invocation_ids.items()}
        page = generated.album_page(self.context, NOW, origin_kind="qzone")
        self.assertEqual({item.image_id for item in page["items"]}, set(expected))
        from companion_v2.conversation.media.qzone_generated_album import QzoneLifeImageDescriptor
        for item in page["items"]:
            self.assertIs(type(item.descriptor), QzoneLifeImageDescriptor)
            self.assertEqual(item.action, KIND)
        self.assertEqual(generated.album_count(self.context, NOW, origin_kind="qzone"), 2)


class QzoneLifeImageReceiptTests(NativeImageFixture, HostFixture, unittest.IsolatedAsyncioTestCase):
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
        raw = _png_bytes((1400, 1300), compress_level=0)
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
        album = app.messages.generated_images
        page = album.album_page(context, self.clock.now(), origin_kind="qzone")
        self.assertEqual(len(page["items"]), 1)
        entry = page["items"][0]
        self.assertEqual(entry.descriptor.content_hash, image.content_hash)
        self.assertEqual(album.album_image(context, self.clock.now(), entry.image_id).content, raw)

    async def test_small_life_image_keeps_the_chat_image_descriptor(self):
        self.grant(self.important, SCOPE, "extension.tool.invoke")
        host = await self.start(self.host(tool_port=self.native_registry, policy=ConversationPolicy(0, 0, 180, 0)))
        app = host.application
        context = TaskContext(self.important, self.identity.resolve_role(SCOPE, observed_at=NOW).unwrap(),
                              AudienceRef(SCOPE, (self.important.subject,)))
        image = await app.qzone_life_images.generate(context, "河边的风景", operation_key="small-life")
        self.assertIsNotNone(image)
        album = app.messages.generated_images
        page = album.album_page(context, self.clock.now(), origin_kind="qzone")
        self.assertEqual(len(page["items"]), 1)
        item = page["items"][0]
        self.assertEqual(item.image_id, "generated-image:" + INVOCATION_PREFIX + digest([context.key, "small-life"]) + ":0")
        self.assertIs(type(item.descriptor), ImageDescriptor)
        self.assertEqual(album.album_count(context, self.clock.now(), origin_kind="qzone"), 1)
        self.assertEqual(album.album_image(context, self.clock.now(), item.image_id).content, image.content)


if __name__ == "__main__":
    unittest.main()
