"""Regression tests for oversized QZone life-image album projection and security bounds."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from PIL import Image

from companion_v2.conversation.media.qzone_generated_album import (
    MAX_QZONE_IMAGE_EDGE,
    MAX_QZONE_IMAGE_PIXELS,
    QzoneLifeImageDescriptor,
    count as album_count,
    image as album_image,
    page as album_page,
)
from companion_v2.execution.models import ScopeRef, TaskContext, TaskError, TaskSpec, digest, encode
from companion_v2.foundation.refs import AudienceRef, ScopeKind, SubjectKind, SubjectRef
from companion_v2.identity_policy.models import AuthenticatedHostPrincipal, ResolvedIdentity, RoleBinding
from companion_v2.qzone.life_images import INVOCATION_PREFIX, KIND, TASK_PREFIX
from companion_v2.references.management import ReferenceMaterialManagement
from companion_v2.references.models import ReferenceRole
from companion_v2.references.service import ReferenceAssetService
from companion_v2.storage.runtime import StorageRuntime


NOW = datetime(2026, 12, 28, 12, 0, tzinfo=timezone.utc)
EXPIRES = NOW + timedelta(minutes=10)


def _make_image_bytes(width: int, height: int) -> bytes:
    img = Image.new("RGB", (width, height), (40, 90, 140))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _setup_context_and_task(runtime: StorageRuntime, key_seed: str = "qzone-album-1"):
    scope = ScopeRef("inst-1", "qq", ScopeKind.PRIVATE, "u-1", "bot-1", "100", "conv-1", "sess-1")
    subject = SubjectRef("inst-1", SubjectKind.HUMAN, "u-1")
    principal = AuthenticatedHostPrincipal("inst-1", "host-1", "qq", "u-1", "bot-1", "100")
    actor = ResolvedIdentity(principal, subject, "b-1", 1, 1)
    binding = RoleBinding(scope, SubjectRef("inst-1", SubjectKind.BOT, "role-1"), 1)
    context = TaskContext(actor, binding, AudienceRef(scope, (subject,)))
    suffix = digest([context.key, key_seed])
    task_id = TASK_PREFIX + suffix
    request_ref = INVOCATION_PREFIX + suffix
    spec = TaskSpec(task_id, context, KIND, request_ref, key_seed, NOW, EXPIRES)
    record = {
        "spec": json.loads(encode(spec)),
        "effect": "committed",
        "result_ref": request_ref,
        "operation_id": "op-" + key_seed,
        "receipt_ref": "rcpt-" + key_seed,
    }
    with runtime.transaction() as conn:
        conn.execute(
            "INSERT INTO execution_tasks VALUES (?, ?, ?, ?, ?, ?, 1, 'succeeded', ?, 0, NULL, ?, ?, ?, ?, ?)",
            (task_id, context.key, KIND, "background", key_seed, digest([task_id]), "gen-1",
             "2026-12-28T10:00:00+00:00", "2026-12-28T10:10:00+00:00",
             "2026-12-28T10:00:00+00:00", "2026-12-28T10:00:00+00:00", encode(record)),
        )
    return context, spec


class QzoneAlbumOverChatBudgetTests(unittest.TestCase):
    def test_qzone_life_image_descriptor_enforces_edge_and_pixel_bomb_bounds(self):
        valid = QzoneLifeImageDescriptor(0, "image/png", 5000, 4000, 7 * 1024 * 1024, "a" * 64)
        self.assertEqual(valid.rendered_count, 1)
        self.assertEqual(valid.retained_bytes, 7 * 1024 * 1024)

        for dims in ((MAX_QZONE_IMAGE_EDGE + 1, 100), (100, MAX_QZONE_IMAGE_EDGE + 1), (8000, 5001)):
            with self.subTest(dims=dims), self.assertRaises(TaskError) as caught:
                QzoneLifeImageDescriptor(0, "image/png", dims[0], dims[1], 1024, "b" * 64)
            self.assertEqual(caught.exception.code, "image_manifest_invalid")
        self.assertGreater(8000 * 5001, MAX_QZONE_IMAGE_PIXELS)

    def test_rejects_animated_and_size_mismatch_and_renders_thumbnail_and_registers_reference(self):
        with TemporaryDirectory(prefix="v2-qzone-album-") as tmp:
            runtime = StorageRuntime.open(data_root=Path(tmp) / "v2", installation_id="inst-1")
            try:
                context, spec = _setup_context_and_task(runtime, "big-life")
                raw = _make_image_bytes(5000, 4000)
                sha = hashlib.sha256(raw).hexdigest()
                good_meta = {
                    "media_type": "image/png",
                    "width": 5000,
                    "height": 4000,
                    "size_bytes": len(raw),
                    "sha256": sha,
                    "frame_count": 1,
                }
                current_meta = dict(good_meta)
                current_raw = raw

                class _Owner:
                    def __init__(self, rt):
                        self.runtime = rt

                    def read_qzone_life_image(self, _spec, _op, _rcpt, *, load_content=True):
                        return dict(current_meta), (current_raw if load_content else None)

                owner = _Owner(runtime)
                # 1) Animated frame_count != 1 and boolean True must be excluded BEFORE constructing descriptor.
                for bad_fc in (2, True):
                    current_meta["frame_count"] = bad_fc
                    self.assertEqual(album_count(owner, context, hidden_ids=frozenset()), 0)
                    self.assertEqual(album_page(owner, context, before=None, limit=10), [])

                # 2) Mismatched content length must be rejected when load_content=True.
                current_meta["frame_count"] = 1
                current_raw = raw + b"tamper"
                self.assertEqual(album_page(owner, context, before=None, limit=10), [])

                # 3) Valid over-chat-budget image appears in page, count, image, manager.album(), and register_from_album.
                current_raw = raw
                self.assertEqual(album_count(owner, context, hidden_ids=frozenset()), 1)
                items = album_page(owner, context, before=None, limit=10)
                self.assertEqual(len(items), 1)
                self.assertIsInstance(items[0].descriptor, QzoneLifeImageDescriptor)
                fetched = album_image(owner, context, spec.request_ref, 0)
                self.assertEqual(fetched.content, raw)

                generated_stub = SimpleNamespace(
                    album=lambda _ctx, _at, **_kw: items,
                    album_page=lambda _ctx, _at, **_kw: {"items": items, "next_cursor": None},
                    album_total=lambda _ctx, _at, **_kw: 1,
                    album_image=lambda _ctx, _at, img_id, **_kw: fetched,
                    album_prompt_excerpt=lambda *_a, **_kw: "over-budget scene",
                )
                ref_service = ReferenceAssetService(runtime, SimpleNamespace(runtime=runtime), require_running=lambda: None)
                app_stub = SimpleNamespace(
                    runtime=runtime,
                    now=lambda: NOW,
                    notify=lambda: None,
                    references=ref_service,
                    messages=SimpleNamespace(generated_images=generated_stub),
                )
                mgmt = ReferenceMaterialManagement(app_stub)
                mgmt._admit = lambda _op, _ctx, _at: "owner-1"
                mgmt._settings = lambda _ctx: ({"enabled": True}, {})

                album_view = mgmt.album(SimpleNamespace(), context, at=NOW, limit=10)
                self.assertEqual(len(album_view["items"]), 1)
                self.assertTrue(album_view["items"][0]["thumbnail"].startswith("data:image/jpeg;base64,"))

                registered = mgmt.register_from_album(
                    SimpleNamespace(), context, at=NOW,
                    image_id=items[0].image_id, label="夜景大图", roles=[ReferenceRole.SCENE.value],
                    operation_key="reg-big-life-00000001",
                )
                self.assertEqual(registered["size_bytes"], len(raw))
            finally:
                runtime.close()


if __name__ == "__main__":
    unittest.main()
