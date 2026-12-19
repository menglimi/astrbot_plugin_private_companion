"""Regression tests for Windows >260-char backup verification, cleanup, copy, and inventory."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from companion_v2.storage import backup as backup_mod
from companion_v2.storage.backup import (
    BACKUP_FORMAT,
    InstallationBackup,
    _io_path,
    _live_connection,
    _policy_document,
    _readonly_connection,
    normalize_windows_long_path,
)
from companion_v2.storage.management import (
    backup_directories,
    cleanup_backups,
    cleanup_plan,
    copy_backup_snapshots,
    inventory,
    quarantine_incomplete_snapshots,
    remove_transferred_backup_snapshots,
)
from companion_v2.storage.runtime import StorageRuntime


NOW = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)
INSTALLATION_ID = "installation-long-path-fixture"


def _long_nested_dir(base: Path, *, min_len: int = 245) -> Path:
    current = base
    segment_index = 0
    while len(str(current)) < min_len:
        segment_index += 1
        current = current / f"nested-segment-{segment_index:02d}-padding-for-long-path"
    return current


def _write_long_bundle(
    directory: Path,
    snapshot_id: str,
    *,
    created_at: datetime,
    deep_relative: str,
    payload_bytes: bytes = b"artifact-payload-bytes",
    db_bytes: bytes = b"sqlite-placeholder-bytes",
) -> tuple[Path, Path]:
    io_dir = _io_path(directory)
    io_dir.mkdir(parents=True, exist_ok=True)
    bundle = directory / f"companion-v2-{snapshot_id}.bundle"
    payload_root = bundle / "payload"

    db_file = _io_path(payload_root / "companion-v2.sqlite3")
    db_file.parent.mkdir(parents=True, exist_ok=True)
    db_file.write_bytes(db_bytes)

    deep_file = _io_path(payload_root.joinpath(*deep_relative.split("/")))
    deep_file.parent.mkdir(parents=True, exist_ok=True)
    deep_file.write_bytes(payload_bytes)

    artifacts = [
        {
            "path": "companion-v2.sqlite3",
            "kind": "file",
            "bytes": len(db_bytes),
            "sha256": hashlib.sha256(db_bytes).hexdigest(),
        },
        {
            "path": deep_relative,
            "kind": "file",
            "bytes": len(payload_bytes),
            "sha256": hashlib.sha256(payload_bytes).hexdigest(),
        },
    ]
    sidecar = _io_path(directory / f"companion-v2-{snapshot_id}.json")
    sidecar.write_text(
        json.dumps(
            {
                "format": BACKUP_FORMAT,
                "snapshot_id": snapshot_id,
                "created_at": created_at.isoformat(),
                "installation_id": INSTALLATION_ID,
                "schema_version": "companion-v2.storage.v1",
                "byte_size": len(db_bytes) + len(payload_bytes),
                "content_hash": "a" * 64,
                "note": "long-path-fixture",
                "artifacts": artifacts,
                "policy": _policy_document(),
            }
        ),
        encoding="utf-8",
    )
    return bundle, sidecar


class Win32LongPathBackupAndCleanupTests(unittest.TestCase):
    def test_create_inspect_list_and_delete_backup_with_over_260_char_artifact_path(self) -> None:
        with TemporaryDirectory(prefix="companion-longpath-", ignore_cleanup_errors=True) as temporary:
            data_root = Path(temporary) / "runtime"
            runtime = StorageRuntime.open(data_root=data_root, installation_id=INSTALLATION_ID)
            try:
                deep_rel = (
                    "extensions/image/nested-long-subdir-alpha-0001/"
                    "nested-long-subdir-beta-0002/nested-long-subdir-gamma-0003/"
                    "generated-sample-image-record-with-very-long-filename.json"
                )
                deep_file = _io_path(data_root.joinpath(*deep_rel.split("/")))
                deep_file.parent.mkdir(parents=True, exist_ok=True)
                deep_file.write_text(json.dumps({"ok": True}), encoding="utf-8")

                backup_dir = _long_nested_dir(Path(temporary) / "bk", min_len=210)
                backup = InstallationBackup(runtime, directory=backup_dir, now=lambda: NOW)

                created = backup.create(note="deep-path-check")
                self.assertTrue(created.is_success, created.failure)
                manifest = created.unwrap()
                snapshot_id = manifest["snapshot_id"]

                full_artifact_path = (
                    backup_dir / f"companion-v2-{snapshot_id}.bundle" / "payload" / Path(deep_rel)
                )
                self.assertGreater(len(str(full_artifact_path)), 260)

                inspected = backup.inspect(snapshot_id=snapshot_id)
                self.assertTrue(inspected.is_success, inspected.failure)
                self.assertTrue(inspected.unwrap()["restorable"])

                listed = backup.listing()
                self.assertTrue(listed.is_success, listed.failure)
                self.assertEqual([item["snapshot_id"] for item in listed.unwrap()["snapshots"]], [snapshot_id])

                deleted = backup.delete(
                    snapshot_id=snapshot_id,
                    confirmed_hash=manifest["content_hash"],
                    confirm=True,
                )
                self.assertTrue(deleted.is_success, deleted.failure)
                self.assertFalse(_io_path(backup_dir / f"companion-v2-{snapshot_id}.bundle").exists())
                self.assertFalse(_io_path(backup_dir / f"companion-v2-{snapshot_id}.json").exists())
            finally:
                runtime.close()

    def test_cleanup_copy_quarantine_and_inventory_handle_over_260_char_bundles(self) -> None:
        with TemporaryDirectory(prefix="companion-longmgmt-", ignore_cleanup_errors=True) as temporary:
            root = Path(temporary) / "data"
            backup_dir = _long_nested_dir(root / "installations" / "main", min_len=190) / "backups"
            dest_dir = _long_nested_dir(Path(temporary) / "relocated", min_len=190) / "backups"
            deep_rel = (
                "extensions/media/subdir-alpha-0001/subdir-beta-0002/"
                "deeply-nested-payload-artifact-exceeding-win32-max-path.bin"
            )

            older_id = "1" * 32
            newer_id = "2" * 32
            broken_id = "3" * 32

            older_bundle, older_sidecar = _write_long_bundle(
                backup_dir, older_id, created_at=NOW - timedelta(days=5), deep_relative=deep_rel
            )
            newer_bundle, _newer_sidecar = _write_long_bundle(
                backup_dir, newer_id, created_at=NOW - timedelta(hours=1), deep_relative=deep_rel
            )
            self.assertGreater(
                len(str(older_bundle / "payload" / Path(deep_rel))),
                260,
            )

            discovered_dirs = backup_directories(root)
            self.assertEqual(discovered_dirs, (backup_dir,))

            usage = inventory(root)
            self.assertEqual(usage["categories"]["backups"]["files"], 6)
            self.assertGreater(usage["categories"]["backups"]["bytes"], 0)

            plan = cleanup_plan(
                root, retention_count=1, retention_days=90, now=NOW, backup_directory=backup_dir
            )
            self.assertEqual(plan["snapshot_count"], 2)
            self.assertEqual(plan["snapshot_ids"], [older_id])

            cleaned = cleanup_backups(
                root, retention_count=1, retention_days=90, now=NOW, backup_directory=backup_dir
            )
            self.assertFalse(cleaned["failed"])
            self.assertEqual(cleaned["removed_count"], 1)
            self.assertFalse(_io_path(older_bundle).exists())
            self.assertFalse(_io_path(older_sidecar).exists())
            self.assertTrue(_io_path(newer_bundle).exists())

            transferred = copy_backup_snapshots(backup_dir, dest_dir)
            self.assertEqual(len(transferred), 1)
            self.assertEqual(remove_transferred_backup_snapshots(transferred, dest_dir), 1)
            self.assertFalse(_io_path(newer_bundle).exists())
            self.assertTrue(_io_path(dest_dir / f"companion-v2-{newer_id}.bundle").is_dir())

            # Quarantine an incomplete snapshot inside a long backup directory.
            broken_bundle, broken_sidecar = _write_long_bundle(
                dest_dir, broken_id, created_at=NOW, deep_relative=deep_rel
            )
            _io_path(broken_bundle / "payload" / Path(deep_rel)).unlink()
            quarantined = quarantine_incomplete_snapshots(dest_dir, snapshot_id=broken_id)
            self.assertEqual(quarantined["snapshot_id"], broken_id)
            self.assertFalse(_io_path(broken_sidecar).exists())

    def test_readonly_and_live_connection_windows_long_path_fallback_and_missing_guard(self) -> None:
        with TemporaryDirectory(prefix="companion-longsql-", ignore_cleanup_errors=True) as temporary:
            long_dir = _long_nested_dir(Path(temporary) / "sql", min_len=245)
            db_path = long_dir / "companion-v2.sqlite3"
            io_db = _io_path(db_path)
            io_db.parent.mkdir(parents=True, exist_ok=True)
            writer = sqlite3.connect(str(io_db))
            try:
                writer.execute("CREATE TABLE probe (value TEXT)")
                writer.execute("INSERT INTO probe VALUES ('ok')")
                writer.commit()
            finally:
                writer.close()

            real_connect = sqlite3.connect

            def fail_uri_connect(target, *args, **kwargs):
                if kwargs.get("uri"):
                    raise sqlite3.OperationalError("unable to open database file")
                return real_connect(target, *args, **kwargs)

            if os.name == "nt":
                with patch.object(backup_mod.sqlite3, "connect", side_effect=fail_uri_connect):
                    conn = _readonly_connection(db_path)
                    try:
                        self.assertEqual(conn.execute("SELECT value FROM probe").fetchone()[0], "ok")
                        self.assertEqual(conn.execute("PRAGMA query_only").fetchone()[0], 1)
                    finally:
                        conn.close()

                    live = _live_connection(db_path)
                    try:
                        self.assertEqual(live.execute("SELECT value FROM probe").fetchone()[0], "ok")
                        self.assertEqual(live.execute("PRAGMA query_only").fetchone()[0], 1)
                    finally:
                        live.close()

                    # Missing files must NOT fall back and create an empty DB file.
                    missing_short = Path(temporary) / "missing-short.sqlite3"
                    missing_long = long_dir / "missing-long.sqlite3"
                    for missing in (missing_short, missing_long):
                        with self.assertRaises(sqlite3.OperationalError):
                            _readonly_connection(missing)
                        with self.assertRaises(sqlite3.OperationalError):
                            _live_connection(missing)
                        self.assertFalse(_io_path(missing).exists())
            else:
                # Cross-platform contract check for Linux CI: simulate Windows extended path fallback.
                fake_conn = real_connect(":memory:")
                fake_calls: list[tuple[str, bool]] = []

                def fake_connect(target, *args, **kwargs):
                    fake_calls.append((str(target), bool(kwargs.get("uri"))))
                    if kwargs.get("uri"):
                        raise sqlite3.OperationalError("unable to open database file")
                    return fake_conn

                fake_long_path = Path("\\\\?\\C:\\" + ("segment\\" * 35) + "companion-v2.sqlite3")
                with (
                    patch.object(backup_mod.os, "name", "nt"),
                    patch.object(backup_mod, "_io_path", return_value=fake_long_path),
                    patch.object(Path, "is_file", return_value=True),
                    patch.object(backup_mod.sqlite3, "connect", side_effect=fake_connect),
                ):
                    conn = _readonly_connection(db_path)
                    try:
                        self.assertIs(conn, fake_conn)
                        self.assertEqual(conn.execute("PRAGMA query_only").fetchone()[0], 1)
                        self.assertEqual(fake_calls[-1], (str(fake_long_path), False))
                    finally:
                        conn.close()

                # Missing file must re-raise without opening a new writable DB.
                with (
                    patch.object(backup_mod.os, "name", "nt"),
                    patch.object(backup_mod, "_io_path", return_value=fake_long_path),
                    patch.object(Path, "is_file", return_value=False),
                    patch.object(backup_mod.sqlite3, "connect", side_effect=fake_connect),
                ):
                    with self.assertRaises(sqlite3.OperationalError):
                        _readonly_connection(db_path)

    def test_normalize_windows_long_path_contract(self) -> None:
        normalized = normalize_windows_long_path("C:\\example\\deep\\backup.sqlite3", force_windows=True)
        self.assertTrue(str(normalized).startswith("\\\\?\\"))


if __name__ == "__main__":
    unittest.main()
