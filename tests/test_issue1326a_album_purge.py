"""Regression tests for PR-8a (#1326): 2-step confirmed 3-store physical album purge + ref-count GC."""

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

from astrbot_host.native_extensions.image_album_maintenance import NativeAlbumMaintenance
from astrbot_host.native_extensions.image_native.types import fingerprint

from companion_v2.storage.album_gc import pending_purges, preview_or_purge_album_images
from companion_v2.storage.generated_album import (
    ALBUM_HIDDEN_KEY_PREFIX,
    album_filename,
    prepare_album_folder,
    materialize_album_image,
)
from companion_v2.storage.image_payloads import (
    ImagePayloadPurgedError,
    image_root,
    is_marker,
    is_purged_marker,
    load_image,
    marker_filename,
    store_image,
)
from companion_v2.storage.runtime import StorageRuntime


UTC = timezone.utc
PNG_A = b"\x89PNG\r\n\x1a\n" + b"A" * 1024
PNG_B = b"\x89PNG\r\n\x1a\n" + b"B" * 2048
PNG_PROTECTED = b"\x89PNG\r\n\x1a\n" + b"P" * 512


def _seed_native_v2(data_root: Path, entries: list[tuple[str, bytes]]) -> Path:
    native_dir = data_root / "extensions" / "image" / "native_v2"
    media_root = native_dir / "media" / "images"
    native_dir.mkdir(parents=True, exist_ok=True)
    db_path = native_dir / "native_image.sqlite3"
    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute(
            "CREATE TABLE operations ("
            "id TEXT PRIMARY KEY, scope TEXT NOT NULL, request_id TEXT NOT NULL, "
            "fingerprint TEXT NOT NULL, generation TEXT NOT NULL, request TEXT NOT NULL, "
            "state TEXT NOT NULL, locator TEXT NOT NULL DEFAULT '{}', "
            "receipt TEXT NOT NULL DEFAULT '{}', error TEXT NOT NULL DEFAULT '', "
            "created REAL NOT NULL, updated REAL NOT NULL)"
        )
        conn.execute(
            "CREATE TABLE artifacts ("
            "id TEXT PRIMARY KEY, scope TEXT NOT NULL, operation_id TEXT NOT NULL, "
            "ordinal INTEGER NOT NULL, metadata TEXT NOT NULL, data BLOB NOT NULL, "
            "FOREIGN KEY(operation_id) REFERENCES operations(id))"
        )
        for idx, (art_id, payload) in enumerate(entries):
            op_id = f"op-{idx}"
            conn.execute(
                "INSERT INTO operations VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (op_id, "s1", f"req-{idx}", f"fp-{idx}", "g1", "{}", "done", "{}", "{}", "", 1.0, 1.0),
            )
            h = hashlib.sha256(payload).hexdigest()
            rel = f"{h[:2]}/{h}.png"
            target = media_root / h[:2] / f"{h}.png"
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(payload)
            marker = b"\x00PCNIMG1/" + rel.encode("ascii")
            descriptor = {"scope_key": "s1", "artifact_id": art_id, "operation_id": op_id,
                          "origin_key": "ctx-album-purge", "invocation_id": "inv-a", "ordinal": 0,
                          "sha256": h, "size_bytes": len(payload), "media_type": "image/png"}
            receipt = {"artifacts": [descriptor], "state": "succeeded", "operation_id": op_id}
            receipt["fingerprint"] = fingerprint(receipt)
            conn.execute("UPDATE operations SET receipt=?, state='succeeded' WHERE id=?", (json.dumps(receipt), op_id))
            metadata = {**descriptor, "operation_receipt": receipt}
            conn.execute(
                "INSERT INTO artifacts VALUES (?,?,?,?,?,?)",
                (art_id, "s1", op_id, 0, json.dumps(metadata), marker),
            )
        conn.commit()
    finally:
        conn.close()
    return native_dir


def _seed_source_and_asset(conn, source_id: str, asset_id: str, *, revision: int = 1):
    now_iso = "2026-12-12T08:00:00+00:00"
    for sid in (source_id, f"{source_id}:img"):
        conn.execute(
            "INSERT OR IGNORE INTO sources("
            "source_id, lineage_id, source_revision, owner, installation_id, platform, "
            "scope_kind, native_scope_id, issued_at, expires_at, recipients_json, "
            "content_hash, payload_json, state, governance_revision, created_at, updated_at"
            ") VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                sid, "lin-1", revision, "image", "install-album-purge", "onebot",
                "private", "scope-1", now_iso, None, "[]",
                "h", "{}", "active", 1, now_iso, now_iso,
            ),
        )
    conn.execute(
        "INSERT OR IGNORE INTO assets("
        "asset_id, lineage_id, asset_revision, owner, installation_id, platform, "
        "scope_kind, native_scope_id, recipients_json, content_hash, state, "
        "governance_revision, created_at, updated_at"
        ") VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            asset_id, "lin-1", revision, "image", "install-album-purge", "onebot",
            "private", "scope-1", "[]", "h", "active",
            1, now_iso, now_iso,
        ),
    )


class AlbumPurgeThreeStoreTests(unittest.TestCase):
    def test_two_step_purge_frees_all_three_stores_with_refcount_and_tombstone_safety(self):
        with TemporaryDirectory(prefix="companion-album-purge-") as tmp:
            root = Path(tmp) / "data"
            runtime = StorageRuntime.open(data_root=root, installation_id="install-album-purge")
            try:
                at = datetime(2026, 12, 12, 10, 0, tzinfo=UTC)
                context = NS(key="ctx-album-purge")
                owner = "owner-abcdef123456"
                role_id = "role-alpha"
                scope_key = "scope-key-1"

                # Store 1: conversation-images (PNG_A unique, PNG_B shared by 2 rows, PNG_PROTECTED referenced)
                marker_a = store_image(root, PNG_A, mime_type="image/png")
                marker_b = store_image(root, PNG_B, mime_type="image/png")
                marker_p = store_image(root, PNG_PROTECTED, mime_type="image/png")
                file_a = image_root(root) / marker_filename(marker_a)
                file_b = image_root(root) / marker_filename(marker_b)
                file_p = image_root(root) / marker_filename(marker_p)

                with runtime.transaction() as conn:
                    _seed_source_and_asset(conn, "generated-image:inv-a", "asset-a")
                    _seed_source_and_asset(conn, "generated-image:inv-b1", "asset-b1")
                    _seed_source_and_asset(conn, "generated-image:inv-b2", "asset-b2")
                    _seed_source_and_asset(conn, "generated-image:inv-p", "asset-p")
                    for parent_id, asset_id, marker in (
                        ("generated-image:inv-a", "asset-a", marker_a),
                        ("generated-image:inv-b1", "asset-b1", marker_b),
                        ("generated-image:inv-b2", "asset-b2", marker_b),
                        ("generated-image:inv-p", "asset-p", marker_p),
                    ):
                        conn.execute(
                            "INSERT INTO conversation_image_payloads VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                            (parent_id, "lin-1", 1, 0, f"{parent_id}:img", "lin-1", 1,
                             asset_id, "lin-1", 1, "{}", marker),
                        )
                    # Register PNG_PROTECTED as an active role reference asset.
                    conn.execute(
                        "INSERT INTO reference_assets "
                        "(owner_key, asset_id, kind, role, label, content_hash, size_bytes, mime_type, "
                        "media_ref, source, state, revision, created_at, updated_at, position) "
                        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (owner, "ref-1", "reference_image", "identity", "base",
                         hashlib.sha256(PNG_PROTECTED).hexdigest(), len(PNG_PROTECTED), "image/png",
                         "owned-ref:upload:ref-1", "operator", "active", 1,
                         "2026-12-12T08:00:00+00:00", "2026-12-12T08:00:00+00:00", 0),
                    )

                # Store 2: generated-album role folder copies
                album_dir = prepare_album_folder(root, role_id, owner=owner)
                copy_a_name = album_filename("generated-image:inv-a:0", "2026-12-12T08:00:00Z", "image.generate", PNG_A)
                materialize_album_image(album_dir, filename=copy_a_name, content=PNG_A)
                copy_a = album_dir / copy_a_name

                # Store 3: native_v2 artifacts (PNG_A unique artifact, PNG_B shared by 2 artifacts)
                native_dir = _seed_native_v2(root, [("imgart_a", PNG_A), ("imgart_p", PNG_PROTECTED)])
                native_a_rel = f"{hashlib.sha256(PNG_A).hexdigest()[:2]}/{hashlib.sha256(PNG_A).hexdigest()}.png"
                native_a_file = native_dir / "media" / "images" / native_a_rel
                self.assertTrue(file_a.is_file() and file_b.is_file() and file_p.is_file())
                self.assertTrue(copy_a.is_file() and native_a_file.is_file())

                native = NativeAlbumMaintenance(native_dir)

                def resolve(image_id):
                    _, invocation, position = image_id.split(":")
                    data = {"inv-a": PNG_A, "inv-b1": PNG_B, "inv-p": PNG_PROTECTED}.get(invocation)
                    if not data:
                        return None
                    meta = NS(content_hash=hashlib.sha256(data).hexdigest(), byte_count=len(data),
                              position=int(position), mime_type="image/png")
                    artifact = {"artifact_id": "imgart_a", "origin_key": context.key, "operation_id": "op-0",
                                "invocation_id": invocation, "ordinal": 0, "content_hash": meta.content_hash,
                                "size_bytes": len(data), "mime_type": "image/png"} if invocation == "inv-a" else None
                    return NS(image_id=image_id, content=data, descriptor=meta, native_artifact=artifact,
                              parent=NS(source_id="generated-image:" + invocation,
                                        version=NS(lineage_id="lin-1", revision=1)),
                              origin_kind="private", created_at="2026-12-12T08:00:00Z", action="image.generate")

                # Step 1: Preview (no files modified)
                preview = preview_or_purge_album_images(
                    runtime, context, owner=owner, role_id=role_id, scope_key=scope_key, resolver=resolve, native=native,
                    image_ids=["generated-image:inv-a:0", "generated-image:inv-b1:0", "generated-image:inv-p:0"],
                    at=at, confirmation_token=None,
                )
                self.assertEqual(preview["mode"], "preview")
                self.assertIsNotNone(preview["confirmation_token"])
                self.assertEqual(preview["purgeable_ids"], ["generated-image:inv-a:0", "generated-image:inv-b1:0"])
                self.assertEqual(
                    preview["protected"],
                    [{"image_id": "generated-image:inv-p:0", "reason": "referenced_by_role_asset"}],
                )
                # PNG_A freed across all 3 stores; PNG_B retained in Store 1 because inv-b2 still references it!
                self.assertEqual(preview["stores"]["conversation_images"]["files"], 1)
                self.assertEqual(preview["stores"]["conversation_images"]["shared_retained"], 1)
                self.assertEqual(preview["stores"]["generated_album"]["files"], 1)
                self.assertEqual(preview["stores"]["native_v2"]["files"], 1)
                self.assertEqual(preview["reclaimable_bytes"], len(PNG_A) * 3)
                # Preview must never delete anything.
                self.assertTrue(file_a.is_file() and copy_a.is_file() and native_a_file.is_file())

                # Wrong/stale token is refused without side effects.
                stale = preview_or_purge_album_images(
                    runtime, context, owner=owner, role_id=role_id, scope_key=scope_key, resolver=resolve, native=native,
                    image_ids=["generated-image:inv-a:0", "generated-image:inv-b1:0", "generated-image:inv-p:0"],
                    at=at, confirmation_token="0" * 64,
                )
                self.assertIsNone(stale)
                self.assertTrue(file_a.is_file())

                # A same-size edit invalidates the preview, including its original file identity.
                copy_a.write_bytes(PNG_A[:-1] + b"x")
                options = dict(owner=owner, role_id=role_id, scope_key=scope_key,
                               image_ids=["generated-image:inv-a:0", "generated-image:inv-b1:0", "generated-image:inv-p:0"],
                               resolver=resolve, native=native, at=at)
                self.assertIsNone(preview_or_purge_album_images(
                    runtime, context, **options, confirmation_token=preview["confirmation_token"]))
                self.assertEqual(copy_a.read_bytes(), PNG_A[:-1] + b"x")
                copy_a.write_bytes(PNG_A)
                preview = preview_or_purge_album_images(runtime, context, **options)

                # The first store commits, the sidecar goes offline, then the same operation resumes.
                with patch.object(native, "retire", side_effect=OSError("offline")):
                    paused = preview_or_purge_album_images(
                        runtime, context, **options, confirmation_token=preview["confirmation_token"])
                self.assertEqual(paused["mode"], "pending")
                self.assertFalse(pending_purges(runtime, owner=owner, role_id=role_id, scope_key="other"))
                pending, = pending_purges(runtime, owner=owner, role_id=role_id, scope_key=scope_key)
                self.assertEqual(pending["confirmation_token"], preview["confirmation_token"])
                self.assertTrue(file_a.is_file() and native_a_file.is_file())
                # Step 2: Confirmed purge executes across all 3 stores.
                purged = preview_or_purge_album_images(
                    runtime, context, owner=owner, role_id=role_id, scope_key=scope_key, resolver=resolve, native=native,
                    image_ids=["generated-image:inv-a:0", "generated-image:inv-b1:0", "generated-image:inv-p:0"],
                    at=at, confirmation_token=preview["confirmation_token"],
                )
                self.assertEqual(purged["mode"], "purged")
                replay = preview_or_purge_album_images(
                    runtime, context, **options, confirmation_token=preview["confirmation_token"])
                self.assertTrue(replay["replayed"])
                self.assertFalse(pending_purges(runtime, owner=owner, role_id=role_id, scope_key=scope_key))
                self.assertEqual(purged["tombstoned_rows"], 2)
                self.assertEqual(purged["reclaimed_bytes"], len(PNG_A) * 3)

                # PNG_A unlinked from all 3 stores; PNG_B and PNG_PROTECTED preserved intact!
                self.assertFalse(file_a.exists())
                self.assertFalse(copy_a.exists())
                self.assertFalse(native_a_file.exists())
                self.assertTrue(file_b.is_file())
                self.assertTrue(file_p.is_file())

                # Verify tombstone safety + zero FK violations!
                row_a = runtime.read_one(
                    "SELECT content FROM conversation_image_payloads WHERE parent_id = ?",
                    ("generated-image:inv-a",),
                )
                self.assertTrue(is_purged_marker(row_a["content"]))
                self.assertFalse(is_marker(row_a["content"]))
                with self.assertRaises(ImagePayloadPurgedError):
                    load_image(root, row_a["content"])

                # inv-b2 still loads PNG_B seamlessly!
                row_b2 = runtime.read_one(
                    "SELECT content FROM conversation_image_payloads WHERE parent_id = ?",
                    ("generated-image:inv-b2",),
                )
                self.assertEqual(load_image(root, row_b2["content"]), PNG_B)

                # SQLite FK check remains 100% clean.
                with runtime.read_snapshot() as conn:
                    self.assertEqual(conn.execute("PRAGMA foreign_key_check").fetchall(), [])

                # Hidden list records purged IDs so gallery drops cards cleanly.
                hrow = runtime.read_one(
                    "SELECT value FROM runtime_metadata WHERE key = ?",
                    (ALBUM_HIDDEN_KEY_PREFIX + context.key,),
                )
                self.assertEqual(
                    set(json.loads(hrow["value"])),
                    {"generated-image:inv-a:0", "generated-image:inv-b1:0"},
                )
            finally:
                runtime.close()


if __name__ == "__main__":
    unittest.main()
