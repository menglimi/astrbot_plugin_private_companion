"""Tests for issue #1326: album hardlink dedup, tombstone purge with protection checks, retention policy, and 2-phase orphan cleanup."""

from __future__ import annotations

import base64
from datetime import datetime, timedelta, timezone
import errno
import hashlib
import io
import json
import os
from pathlib import Path
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

from PIL import Image

from companion_v2.conversation.media.generated import GeneratedAlbumImage
from companion_v2.conversation.media.models import ImageDescriptor
from companion_v2.execution.models import TaskContext, TaskError, digest, encode
from companion_v2.foundation.refs import AudienceRef, ScopeKind, ScopeRef, SubjectKind, SubjectRef
from companion_v2.references.management import ReferenceMaterialManagement
from companion_v2.references.models import (
    ContentDigest,
    ReferenceAsset,
    ReferenceKind,
    ReferenceRole,
    ReferenceSource,
)
from companion_v2.references.repositories import ReferenceAssetRepository
from companion_v2.storage.generated_album import (
    album_filename,
    generated_album_root,
    materialize_album_image,
    purged_album_ids,
    sync_generated_album_folder,
)
from companion_v2.storage.image_payloads import image_root, store_image
from companion_v2.storage.runtime import StorageRuntime
from tests.test_management_access import INSTALLATION, ManagementFixture, NOW, ROLE, SCOPE


def _png_bytes(color: str, size: tuple[int, int] = (32, 32)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, format="PNG")
    return buf.getvalue()


def _album_item(image_id: str, content: bytes, *, created_at: str = "2026-09-21T10:00:00+00:00",
                action: str = "image.generate", origin_kind: str = "private") -> GeneratedAlbumImage:
    h = hashlib.sha256(content).hexdigest()
    desc = ImageDescriptor(0, "image/png", 32, 32, len(content), h)
    return GeneratedAlbumImage(image_id, created_at, action, desc, content, origin_kind=origin_kind)


class _StubGeneratedImages:
    def __init__(self, items: list[GeneratedAlbumImage]):
        self.items = list(items)

    def album_image(self, _context, _at, image_id, include_groups=True):
        for item in self.items:
            if item.image_id == image_id:
                return item
        raise TaskError("generated_image_missing", "missing")

    def album_page(self, _context, _at, limit=24, cursor=None, include_groups=True,
                   origin_kind=None, origin_scope_id=None):
        return {"items": tuple(self.items[:limit]), "next_cursor": None}


class HardlinkAndFallbackTests(unittest.TestCase):
    def test_hardlink_and_automatic_fallback_to_shutil_copy2(self):
        import tempfile

        with tempfile.TemporaryDirectory(prefix="pc-1326-hl-") as tmp:
            root = Path(tmp)
            png = _png_bytes("#225588")
            store_image(root, png, mime_type="image/png")
            src_path = image_root(root) / f"{hashlib.sha256(png).hexdigest()}.png"
            entry = _album_item("generated-image:inv-hl:0", png)

            res = sync_generated_album_folder(root, [entry], role_id="role-a")
            album_file = next(Path(res["path"]).iterdir())
            self.assertEqual(res["synced_count"], 1)
            self.assertEqual(res["hardlinked_count"], 1)
            self.assertTrue(os.path.samefile(src_path, album_file))

            # Fallback when os.link fails (e.g. EXDEV cross-device) uses shutil.copy2 cleanly
            album_file.unlink()
            with patch("companion_v2.storage.generated_album.os.link", side_effect=OSError(errno.EXDEV, "cross-device")):
                res2 = sync_generated_album_folder(root, [entry], role_id="role-a")
            copied = next(Path(res2["path"]).iterdir())
            self.assertEqual(res2["synced_count"], 1)
            self.assertEqual(res2["hardlinked_count"], 0)
            self.assertFalse(os.path.samefile(src_path, copied))
            self.assertEqual(copied.read_bytes(), png)


class AlbumPurgeRetentionOrphanTests(ManagementFixture):
    def _build_manager(self, items: list[GeneratedAlbumImage]):
        self.grant(self.core, ScopeRef(INSTALLATION, "companion", ScopeKind.SYSTEM, "page.management"), "memory.manage")
        role_binding = self.identity.resolve_role(SCOPE, observed_at=NOW).unwrap()
        ctx = TaskContext(self.important, role_binding, AudienceRef(SCOPE, (self.important.subject,)))
        gen = _StubGeneratedImages(items)
        app = NS(
            runtime=self.runtime,
            messages=NS(generated_images=gen),
            references=NS(owner=lambda c: f"owner-{c.role_binding.role.subject_id}"),
            now=lambda: NOW,
        )
        mgr = ReferenceMaterialManagement(app)
        return mgr, ctx, gen

    def _seed_all_three_stores(self, item: GeneratedAlbumImage, *, owner: str, role_id: str = ROLE.subject_id):
        root = Path(self.runtime.data_root)
        marker = store_image(root, item.content, mime_type="image/png")
        ch = item.descriptor.content_hash
        parts = item.image_id.split(":", 2)
        inv_id, pos = parts[1], int(parts[2])
        parent_id = "generated-images-" + digest(inv_id)
        with self.runtime.transaction() as conn:
            src_id = f"src-{inv_id}"
            asset_id = f"asset-{inv_id}"
            now_iso = NOW.isoformat()
            for sid in (parent_id, src_id):
                conn.execute(
                    """INSERT OR IGNORE INTO sources(
                           source_id, lineage_id, source_revision, owner, installation_id, platform,
                           scope_kind, native_scope_id, bot_id, account_id, conversation_id, session_id,
                           issued_at, expires_at, recipients_json, content_hash, payload_json,
                           state, governance_revision, created_at, updated_at
                       ) VALUES (?, ?, 1, 'image.generated', ?, 'onebot', 'private', 'native-a',
                                 'bot-a', 'login-a', 'conversation-a', 'session-a',
                                 ?, NULL, '[]', ?, '{}', 'active', 1, ?, ?)""",
                    (sid, sid, INSTALLATION, now_iso, ch, now_iso, now_iso),
                )
            conn.execute(
                """INSERT OR IGNORE INTO assets(
                       asset_id, lineage_id, asset_revision, owner, installation_id, platform,
                       scope_kind, native_scope_id, bot_id, account_id, conversation_id, session_id,
                       recipients_json, content_hash, state, governance_revision, created_at, updated_at
                   ) VALUES (?, ?, 1, 'image.generated', ?, 'onebot', 'private', 'native-a',
                             'bot-a', 'login-a', 'conversation-a', 'session-a',
                             '[]', ?, 'active', 1, ?, ?)""",
                (asset_id, asset_id, INSTALLATION, ch, now_iso, now_iso),
            )
            conn.execute(
                """INSERT INTO conversation_image_payloads(
                       parent_id, parent_lineage, parent_revision, position,
                       source_id, source_lineage, source_revision,
                       asset_id, asset_lineage, asset_revision,
                       descriptor_json, content
                   ) VALUES (?, ?, 1, ?, ?, ?, 1, ?, ?, 1, ?, ?)""",
                (
                    parent_id, parent_id, pos,
                    src_id, src_id,
                    asset_id, asset_id,
                    encode(item.descriptor), marker,
                ),
            )
        # Native v2 store mirror
        native_bucket = root / "extensions" / "image" / "native_v2" / "media" / "images" / ch[:2]
        native_bucket.mkdir(parents=True, exist_ok=True)
        native_file = native_bucket / f"{ch}.png"
        native_file.write_bytes(item.content)

        # Generated album folder copy
        sync_generated_album_folder(root, [item], role_id=role_id, owner=owner)
        conv_file = image_root(root) / f"{ch}.png"
        return conv_file, native_file

    def test_hide_stays_non_destructive_while_purge_cleans_all_stores_and_prevents_resurrection(self):
        img_a = _album_item("generated-image:inv-hide:0", _png_bytes("#112233"))
        img_b = _album_item("generated-image:inv-purge:0", _png_bytes("#445566"))
        mgr, ctx, _gen = self._build_manager([img_a, img_b])
        owner = mgr._admit(self.core, ctx, NOW)

        conv_a, native_a = self._seed_all_three_stores(img_a, owner=owner)
        conv_b, native_b = self._seed_all_three_stores(img_b, owner=owner)

        # 1. Non-destructive hide keeps files intact
        hidden = mgr.hide_album_images(self.core, ctx, at=NOW, image_ids=[img_a.image_id])
        self.assertEqual(hidden["hidden"], 1)
        self.assertTrue(conv_a.is_file())
        self.assertTrue(native_a.is_file())

        # 2. Explicit purge cleans generated-album, SQLite index, conversation-images & native_v2/media/images + records tombstone
        purged = mgr.purge_album_images(self.core, ctx, at=NOW, image_ids=[img_b.image_id])
        self.assertEqual(purged["purged"], 1)
        self.assertEqual(purged["tombstoned"], 1)
        self.assertEqual(purged["removed_album_files"], 1)
        self.assertEqual(purged["removed_payload_files"], 1)
        self.assertEqual(purged["removed_native_files"], 1)
        self.assertGreater(purged["freed_bytes"], 0)
        self.assertFalse(conv_b.exists())
        self.assertFalse(native_b.exists())
        self.assertIn(img_b.image_id, purged_album_ids(self.runtime, ctx, owner=owner))

        # 3. sync_generated_album_folder MUST NOT resurrect tombstoned image even if passed in entries
        tombstones = purged_album_ids(self.runtime, ctx, owner=owner)
        resync = sync_generated_album_folder(
            Path(self.runtime.data_root), [img_b], role_id=ROLE.subject_id, owner=owner, purged_ids=tombstones,
        )
        self.assertEqual(resync["synced_count"], 0)
        self.assertEqual(resync["total_count"], 0)

    def test_purge_rejects_protected_avatar_reference_qzone_and_work_cover(self):
        avatar_bytes = _png_bytes("#aa1111")
        ref_bytes = _png_bytes("#11aa11")
        qzone_bytes = _png_bytes("#1111aa")
        cover_bytes = _png_bytes("#aaaa11")

        img_avatar = _album_item("generated-image:inv-avatar:0", avatar_bytes)
        img_ref = _album_item("generated-image:inv-ref:0", ref_bytes)
        img_qzone = _album_item("generated-image:inv-qzone:0", qzone_bytes, origin_kind="qzone", action="qzone.life_image")
        img_cover = _album_item("generated-image:inv-cover:0", cover_bytes)

        mgr, ctx, _gen = self._build_manager([img_avatar, img_ref, img_qzone, img_cover])
        owner = mgr._admit(self.core, ctx, NOW)
        for item in (img_avatar, img_ref, img_qzone, img_cover):
            self._seed_all_three_stores(item, owner=owner)

        # Register avatar in configuration_values
        avatar_url = "data:image/png;base64," + base64.b64encode(avatar_bytes).decode("ascii")
        with self.runtime.transaction() as conn:
            conn.execute(
                "INSERT INTO configuration_targets(target_key, target_json, revision, updated_at) VALUES (?, '{}', 1, ?)",
                ("role-target", NOW.isoformat()),
            )
            conn.execute(
                "INSERT INTO configuration_values(target_key, field_id, value_json, revision) VALUES (?, 'role.profile.avatar_data_url', ?, 1)",
                ("role-target", json.dumps(avatar_url)),
            )
            # Register active work cover in runtime_metadata
            conn.execute(
                "INSERT INTO runtime_metadata(key, value) VALUES (?, ?)",
                ("content.work.cover:w1", json.dumps({
                    "state": "active", "content_hash": img_cover.descriptor.content_hash, "asset_id": "cover-asset-1",
                })),
            )
        # Register active reference photo in reference_assets
        repo = ReferenceAssetRepository(self.runtime)
        repo.put(
            owner,
            ReferenceAsset(
                asset_id="ref-asset-1",
                kind=ReferenceKind.REFERENCE_IMAGE,
                role=ReferenceRole.IDENTITY,
                content_hash=ContentDigest(img_ref.descriptor.content_hash),
                size_bytes=len(ref_bytes),
                mime_type="image/png",
                media_ref="ref:album:" + img_ref.image_id,
                source=ReferenceSource.OPERATOR,
                label="身份参考",
            ),
            created_at=NOW,
            payload=ref_bytes,
        )

        for item, expected_reason in (
            (img_avatar, "avatar"),
            (img_ref, "reference_photo"),
            (img_qzone, "unrevoked_qzone"),
            (img_cover, "active_work_cover"),
        ):
            with self.subTest(reason=expected_reason):
                with self.assertRaises(TaskError) as caught:
                    mgr.purge_album_images(self.core, ctx, at=NOW, image_ids=[item.image_id])
                self.assertEqual(caught.exception.code, "album_image_protected")
                protected = caught.exception.details["protected"]
                self.assertEqual(protected[0]["image_id"], item.image_id)
                self.assertIn(expected_reason, protected[0]["reasons"])

    def test_retention_policy_defaults_disabled_and_applies_days_and_max_count_respecting_protection(self):
        old_free = _album_item("generated-image:inv-old:0", _png_bytes("#202020"), created_at=(NOW - timedelta(days=30)).isoformat())
        old_ref = _album_item("generated-image:inv-old-ref:0", _png_bytes("#303030"), created_at=(NOW - timedelta(days=25)).isoformat())
        mid_free = _album_item("generated-image:inv-mid:0", _png_bytes("#404040"), created_at=(NOW - timedelta(days=2)).isoformat())
        new_free = _album_item("generated-image:inv-new:0", _png_bytes("#505050"), created_at=(NOW - timedelta(hours=1)).isoformat())

        mgr, ctx, _gen = self._build_manager([old_free, old_ref, mid_free, new_free])
        owner = mgr._admit(self.core, ctx, NOW)
        for item in (old_free, old_ref, mid_free, new_free):
            self._seed_all_three_stores(item, owner=owner)
        ReferenceAssetRepository(self.runtime).put(
            owner,
            ReferenceAsset(
                asset_id="ref-keep",
                kind=ReferenceKind.REFERENCE_IMAGE,
                role=ReferenceRole.IDENTITY,
                content_hash=ContentDigest(old_ref.descriptor.content_hash),
                size_bytes=len(old_ref.content),
                mime_type="image/png",
                media_ref="ref:keep",
                source=ReferenceSource.OPERATOR,
                label="保护图",
            ),
            created_at=NOW,
            payload=old_ref.content,
        )

        # Default disabled (0 / 0) is a safe no-op
        default_policy = mgr.album_retention_policy(self.core, ctx, at=NOW)
        self.assertEqual(default_policy["retention_days"], 0)
        self.assertEqual(default_policy["retention_max_count"], 0)
        noop = mgr.apply_album_retention(self.core, ctx, at=NOW)
        self.assertFalse(noop["enabled"])
        self.assertEqual(noop["purged"], 0)

        # Enable retention_days=14, retention_max_count=1 -> purges old_free and mid_free, skips old_ref (protected), keeps new_free!
        mgr.save_album_retention_policy(self.core, ctx, at=NOW, retention_days=14, retention_max_count=1)
        applied = mgr.apply_album_retention(self.core, ctx, at=NOW)
        self.assertTrue(applied["enabled"])
        self.assertEqual(applied["purged"], 2)
        self.assertEqual(applied["skipped_protected"], 1)
        tombstones = purged_album_ids(self.runtime, ctx, owner=owner)
        self.assertIn(old_free.image_id, tombstones)
        self.assertIn(mid_free.image_id, tombstones)
        self.assertNotIn(old_ref.image_id, tombstones)
        self.assertNotIn(new_free.image_id, tombstones)

    def test_two_phase_orphan_scan_preview_and_cleanup(self):
        live_img = _album_item("generated-image:inv-live:0", _png_bytes("#007700"))
        mgr, ctx, _gen = self._build_manager([live_img])
        owner = mgr._admit(self.core, ctx, NOW)
        live_conv, live_native = self._seed_all_three_stores(live_img, owner=owner)

        # Plant orphan files across all 3 buckets
        root = Path(self.runtime.data_root)
        orphan_bytes = _png_bytes("#770077", size=(64, 64))
        orphan_hash = hashlib.sha256(orphan_bytes).hexdigest()
        orphan_conv = image_root(root) / f"{orphan_hash}.png"
        orphan_conv.write_bytes(orphan_bytes)
        orphan_native_dir = root / "extensions" / "image" / "native_v2" / "media" / "images" / orphan_hash[:2]
        orphan_native_dir.mkdir(parents=True, exist_ok=True)
        orphan_native = orphan_native_dir / f"{orphan_hash}.png"
        orphan_native.write_bytes(orphan_bytes)
        orphan_album_dir = generated_album_root(root) / "orphan-role"
        orphan_album_dir.mkdir(parents=True, exist_ok=True)
        orphan_album = orphan_album_dir / "20260901-000000-generate-abcdef012345.png"
        orphan_album.write_bytes(orphan_bytes)

        # Phase 1: read-only scan preview
        preview = mgr.scan_orphan_image_files(self.core, ctx, at=NOW)
        self.assertEqual(preview["orphan_count"], 3)
        self.assertEqual(preview["total_bytes"], len(orphan_bytes) * 3)
        self.assertEqual(preview["buckets"]["conversation_images"]["count"], 1)
        self.assertEqual(preview["buckets"]["generated_album"]["count"], 1)
        self.assertEqual(preview["buckets"]["native_images"]["count"], 1)
        # Phase 1 must NOT delete anything
        self.assertTrue(orphan_conv.is_file())
        self.assertTrue(orphan_native.is_file())
        self.assertTrue(orphan_album.is_file())

        # Stale scan_token rejected safely
        with self.assertRaises(TaskError) as stale:
            mgr.cleanup_orphan_image_files(self.core, ctx, at=NOW, scan_token="stale-token")
        self.assertEqual(stale.exception.code, "generated_album_orphan_scan_stale")

        # Phase 2: cleanup removes ONLY orphans and leaves live files untouched
        cleaned = mgr.cleanup_orphan_image_files(self.core, ctx, at=NOW, scan_token=preview["scan_token"])
        self.assertEqual(cleaned["removed_count"], 3)
        self.assertEqual(cleaned["freed_bytes"], len(orphan_bytes) * 3)
        self.assertFalse(orphan_conv.exists())
        self.assertFalse(orphan_native.exists())
        self.assertFalse(orphan_album.exists())
        self.assertTrue(live_conv.is_file())
        self.assertTrue(live_native.is_file())


if __name__ == "__main__":
    unittest.main()
