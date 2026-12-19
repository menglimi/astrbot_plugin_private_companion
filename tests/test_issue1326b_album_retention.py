"""Regression tests for PR-8b (#1326): opt-in album retention policy and 3-store orphan audit."""

from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import time
import unittest

from types import SimpleNamespace as NS

from astrbot_host.native_extensions.image_album_maintenance import NativeAlbumMaintenance
from companion_v2.storage.album_files import file_proof, save_copy_record
from companion_v2.storage.album_retention import (
    AlbumRetentionPolicy,
    audit_three_image_stores,
    evaluate_album_retention,
    read_album_retention_policy,
    save_album_retention_policy,
    sweep_image_store_orphans,
)
from companion_v2.storage.generated_album import (
    ALBUM_HIDDEN_KEY_PREFIX,
    album_filename,
    materialize_album_image,
    prepare_album_folder,
    sync_generated_album_folder,
)
from companion_v2.storage.image_payloads import MARKER_PREFIX, image_root, store_image
from companion_v2.storage.runtime import StorageRuntime


UTC = timezone.utc
PNG_LIVE = b"\x89PNG\r\n\x1a\n" + b"L" * 1024
PNG_ORPHAN = b"\x89PNG\r\n\x1a\n" + b"O" * 2048
PNG_PROTECTED = b"\x89PNG\r\n\x1a\n" + b"P" * 1536
PNG_OLD = b"\x89PNG\r\n\x1a\n" + b"X" * 1200


def _age_file(path: Path, seconds_ago: float) -> None:
    ts = time.time() - seconds_ago
    os.utime(path, (ts, ts))


def _seed_native_store(data_root: Path, *, live_payload: bytes, orphan_payload: bytes) -> tuple[Path, Path]:
    native_dir = data_root / "extensions" / "image" / "native_v2"
    media_root = native_dir / "media" / "images"
    native_dir.mkdir(parents=True, exist_ok=True)
    db_path = native_dir / "native_image.sqlite3"

    def write_blob(payload: bytes) -> tuple[str, Path]:
        h = hashlib.sha256(payload).hexdigest()
        rel = f"{h[:2]}/{h}.png"
        full = media_root / h[:2] / f"{h}.png"
        full.parent.mkdir(parents=True, exist_ok=True)
        full.write_bytes(payload)
        return rel, full

    live_rel, live_path = write_blob(live_payload)
    _, orphan_path = write_blob(orphan_payload)
    _age_file(orphan_path, 3600)

    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute(
            "CREATE TABLE operations (id TEXT PRIMARY KEY, scope TEXT NOT NULL, request_id TEXT NOT NULL, "
            "fingerprint TEXT NOT NULL, generation TEXT NOT NULL, request TEXT NOT NULL, state TEXT NOT NULL, "
            "locator TEXT NOT NULL DEFAULT '{}', receipt TEXT NOT NULL DEFAULT '{}', error TEXT NOT NULL DEFAULT '', "
            "created REAL NOT NULL, updated REAL NOT NULL)"
        )
        conn.execute(
            "CREATE TABLE artifacts (id TEXT PRIMARY KEY, scope TEXT NOT NULL, operation_id TEXT NOT NULL, "
            "ordinal INTEGER NOT NULL, metadata TEXT NOT NULL, data BLOB NOT NULL, "
            "FOREIGN KEY(operation_id) REFERENCES operations(id))"
        )
        conn.execute("INSERT INTO operations VALUES ('op-1','s','r','fp','g','{}','done','{}','{}','',1,1)")
        conn.execute(
            "INSERT INTO artifacts VALUES ('art-live','s','op-1',0,'{}',?)",
            (b"\x00PCNIMG1/" + live_rel.encode("ascii"),),
        )
        conn.commit()
    finally:
        conn.close()
    return live_path, orphan_path


class AlbumRetentionAndOrphanAuditTests(unittest.TestCase):
    def test_default_retention_policy_is_opt_in_noop_and_validates_bounds(self):
        with TemporaryDirectory(prefix="companion-ret-default-") as tmp:
            runtime = StorageRuntime.open(data_root=Path(tmp) / "data", installation_id="install-ret-default")
            try:
                owner = "owner-ret-123456"
                policy = read_album_retention_policy(runtime, owner)
                self.assertFalse(policy.enabled)
                self.assertEqual(policy.max_age_days, 0)
                self.assertEqual(policy.max_images, 0)

                report = evaluate_album_retention(
                    runtime, owner=owner, role_id="role-1", policy=policy,
                    now=datetime(2026, 12, 12, 10, 0, tzinfo=UTC), apply=True,
                )
                self.assertEqual(report["mode"], "noop")
                self.assertFalse(report["enabled"])

                saved = save_album_retention_policy(
                    runtime, owner, AlbumRetentionPolicy(enabled=True, max_age_days=30, max_images=200),
                )
                self.assertEqual(read_album_retention_policy(runtime, owner), saved)
                with self.assertRaises(ValueError):
                    AlbumRetentionPolicy.parse({"enabled": True, "max_age_days": -1})
                with self.assertRaises(ValueError):
                    AlbumRetentionPolicy.parse({"enabled": "yes"})
            finally:
                runtime.close()

    def test_three_store_orphan_audit_and_two_step_sweep(self):
        with TemporaryDirectory(prefix="companion-orphan-audit-") as tmp:
            root = Path(tmp) / "data"
            runtime = StorageRuntime.open(data_root=root, installation_id="install-ret-audit")
            try:
                owner = "owner-audit-123456"
                role_id = "role-audit"

                # Store 1: 1 live referenced file + 1 unreferenced old orphan file
                live_marker = store_image(root, PNG_LIVE, mime_type="image/png")
                orphan_marker = store_image(root, PNG_ORPHAN, mime_type="image/png")
                live_conv = image_root(root) / live_marker[len(MARKER_PREFIX):].decode("ascii")
                orphan_conv = image_root(root) / orphan_marker[len(MARKER_PREFIX):].decode("ascii")
                _age_file(orphan_conv, 3600)

                with runtime.transaction() as conn:
                    conn.execute(
                        "INSERT INTO runtime_metadata(key,value) VALUES (?,?)",
                        ("external-generated-album.v1:ctx:1", json.dumps({"marker": live_marker.decode("ascii")})),
                    )
                    conn.execute(
                        "INSERT INTO runtime_metadata(key,value) VALUES (?,?)",
                        (ALBUM_HIDDEN_KEY_PREFIX + "ctx-1", json.dumps(["generated-image:hidden-1:0"])),
                    )

                # Hiding a card never authorizes removal of its copy.
                album_dir = prepare_album_folder(root, role_id, owner=owner)
                hidden_copy = album_dir / album_filename(
                    "generated-image:hidden-1:0", "2026-12-10T08:00:00Z", "image.generate", PNG_ORPHAN,
                )
                materialize_album_image(album_dir, filename=hidden_copy.name, content=PNG_ORPHAN)
                _age_file(hidden_copy, 3600)
                live_copy = album_dir / album_filename(
                    "generated-image:live-1:0", "2026-12-12T08:00:00Z", "image.generate", PNG_LIVE,
                )
                materialize_album_image(album_dir, filename=live_copy.name, content=PNG_LIVE)

                # Store 3: 1 live artifact + 1 orphan file
                native_live, native_orphan = _seed_native_store(
                    root, live_payload=PNG_LIVE, orphan_payload=PNG_ORPHAN,
                )

                native = NativeAlbumMaintenance(native_live.parents[3])
                with native._open(write=True) as db:
                    db.execute("INSERT INTO operations VALUES ('old','s','old','fp','g','{}','pending','{}','{}','',1,1)")
                options = dict(min_age_seconds=300.0, owner=owner, role_id=role_id, native=native)
                before = audit_three_image_stores(runtime, **options)
                self.assertEqual(before["stores"]["generated_album"]["orphan_files"], 0)

                # Only a previously retired, unchanged copy is an orphan.
                with runtime.transaction() as db:
                    proof = file_proof(album_dir, hidden_copy.name, hashlib.sha256(PNG_ORPHAN).hexdigest())
                    save_copy_record(db, owner, {"image_id": "generated-image:hidden-1:0", "state": "retired",
                                                 "proof": proof, "created_at": "2026-12-10T08:00:00Z"})
                audit = audit_three_image_stores(runtime, **options)
                self.assertEqual(audit["stores"]["conversation_images"]["orphan_files"], 1)
                self.assertEqual(audit["stores"]["generated_album"]["orphan_files"], 1)
                self.assertEqual(audit["stores"]["native_v2"]["orphan_files"], 1)
                self.assertEqual(audit["totals"]["orphan_files"], 3)
                self.assertEqual(audit["totals"]["orphan_bytes"], len(PNG_ORPHAN) * 3)
                self.assertGreater(audit["totals"]["duplicate_copy_bytes"], 0)

                # Step 1 preview -> Step 2 confirmed sweep removes ONLY orphans!
                preview = sweep_image_store_orphans(runtime, scope_key="scope-audit", **options)
                self.assertEqual(preview["mode"], "preview")
                self.assertEqual(preview["orphan_files"], 3)
                self.assertIsNotNone(preview["confirmation_token"])
                self.assertIsNone(
                    sweep_image_store_orphans(
                        runtime, scope_key="scope-audit", **options, confirmation_token="0" * 64,
                    )
                )

                # A new reference in any store invalidates the prior batch before the first unlink.
                with runtime.transaction() as conn:
                    conn.execute("INSERT INTO runtime_metadata VALUES (?, ?)",
                                 ("owner-added", json.dumps({"marker": orphan_marker.decode("ascii")})))
                self.assertIsNone(sweep_image_store_orphans(
                    runtime, scope_key="scope-audit", **options, confirmation_token=preview["confirmation_token"]))
                self.assertTrue(native_orphan.exists() and hidden_copy.exists() and orphan_conv.exists())
                with runtime.transaction() as conn:
                    conn.execute("DELETE FROM runtime_metadata WHERE key='owner-added'")
                offline = native.path.with_suffix(".offline")
                native.path.rename(offline)
                self.assertIsNone(sweep_image_store_orphans(
                    runtime, scope_key="scope-audit", **options, confirmation_token=preview["confirmation_token"]))
                self.assertFalse(native.path.exists())
                self.assertTrue(native_orphan.exists() and hidden_copy.exists() and orphan_conv.exists())
                offline.rename(native.path)

                cleaned = sweep_image_store_orphans(
                    runtime, scope_key="scope-audit", **options,
                    confirmation_token=preview["confirmation_token"],
                )
                self.assertEqual(cleaned["mode"], "cleaned")
                self.assertEqual(cleaned["retained_reasons"], {})
                with native._open() as db:
                    self.assertEqual(db.execute("SELECT state FROM operations WHERE id='old'").fetchone()[0], "pending")
                self.assertEqual(cleaned["removed_files"], 3)
                self.assertEqual(cleaned["reclaimed_bytes"], len(PNG_ORPHAN) * 3)

                self.assertFalse(orphan_conv.exists())
                self.assertFalse(hidden_copy.exists())
                self.assertFalse(native_orphan.exists())
                self.assertTrue(live_conv.is_file())
                self.assertTrue(live_copy.is_file())
                self.assertTrue(native_live.is_file())
            finally:
                runtime.close()

    def test_opt_in_retention_prunes_old_copies_but_protects_active_reference_assets(self):
        with TemporaryDirectory(prefix="companion-ret-apply-") as tmp:
            root = Path(tmp) / "data"
            runtime = StorageRuntime.open(data_root=root, installation_id="install-ret-audit")
            try:
                owner = "owner-ret-apply12"
                role_id = "role-ret"
                now = datetime(2026, 12, 12, 12, 0, tzinfo=UTC)

                with runtime.transaction() as conn:
                    conn.execute(
                        "INSERT INTO reference_assets "
                        "(owner_key, asset_id, kind, role, label, content_hash, size_bytes, mime_type, "
                        "media_ref, source, state, revision, created_at, updated_at, position) "
                        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (owner, "ref-keep", "reference_image", "identity", "base",
                         hashlib.sha256(PNG_PROTECTED).hexdigest(), len(PNG_PROTECTED), "image/png",
                         "owned-ref:upload:ref-keep", "operator", "active", 1,
                         "2026-10-01T08:00:00+00:00", "2026-10-01T08:00:00+00:00", 0),
                    )

                album_dir = prepare_album_folder(root, role_id, owner=owner)
                old_file = album_dir / album_filename("gen-old", "2026-10-01T00:00:00Z", "image.generate", PNG_OLD)
                prot_file = album_dir / album_filename("gen-prot", "2026-10-01T00:00:00Z", "image.generate", PNG_PROTECTED)
                new_file = album_dir / album_filename("gen-new", "2026-12-12T00:00:00Z", "image.generate", PNG_LIVE)
                entries = [NS(image_id=key, content=payload, created_at=created, action="image.generate")
                           for key, payload, created in (
                               ("gen-old", PNG_OLD, "2026-10-01T00:00:00Z"),
                               ("gen-prot", PNG_PROTECTED, "2026-10-01T00:00:00Z"),
                               ("gen-new", PNG_LIVE, "2026-12-12T00:00:00Z"),
                           )]
                sync_generated_album_folder(root, entries, role_id=role_id, owner=owner, runtime=runtime)
                unrelated = album_dir / "my-own-photo.png"
                unrelated.write_bytes(PNG_OLD)
                _age_file(unrelated, 90 * 86400)

                policy = AlbumRetentionPolicy(enabled=True, max_age_days=30, max_images=0)
                save_album_retention_policy(runtime, owner, policy)
                preview = evaluate_album_retention(
                    runtime, owner=owner, role_id=role_id, policy=policy, now=now, apply=False,
                )
                self.assertEqual(preview["eligible_files"], 1)
                self.assertEqual(preview["skipped_protected"], 1)
                self.assertTrue(old_file.is_file())

                with self.assertRaises(ValueError):
                    evaluate_album_retention(runtime, owner=owner, role_id=role_id, policy=policy, now=now, apply=True)
                applied = evaluate_album_retention(
                    runtime, owner=owner, role_id=role_id, policy=policy, now=now, apply=True,
                    confirmation_token=preview["confirmation_token"],
                )
                self.assertEqual(applied["removed_files"], 1)
                self.assertEqual(applied["reclaimed_bytes"], len(PNG_OLD))
                sync_generated_album_folder(root, entries, role_id=role_id, owner=owner, runtime=runtime)
                self.assertEqual(unrelated.read_bytes(), PNG_OLD)
                self.assertFalse(old_file.exists())
                self.assertTrue(prot_file.is_file())
                self.assertTrue(new_file.is_file())
            finally:
                runtime.close()


if __name__ == "__main__":
    unittest.main()
