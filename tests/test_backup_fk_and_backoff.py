"""Regression tests for non-destructive SQLite FK diagnostics."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from companion_v2.storage.backup import InstallationBackup
from companion_v2.storage.runtime import StorageRuntime


def _inject_orphan_outbox_rows(database_path: Path, count: int = 2) -> None:
    connection = sqlite3.connect(database_path)
    try:
        connection.execute("PRAGMA foreign_keys = OFF")
        for idx in range(count):
            connection.execute(
                """INSERT INTO outbox(outbox_id, operation_id, part_id, payload_hash, state, created_at)
                   VALUES (?, ?, ?, ?, 'pending', '2026-11-18T00:00:00+00:00')""",
                (f"orphan-outbox-{idx}", f"missing-op-{idx}", f"part-{idx}", f"hash-{idx}"),
            )
        connection.commit()
    finally:
        connection.close()


class BackupFKAndBackoffTests(unittest.TestCase):
    def test_steady_state_reopen_leaves_broken_references_for_snapshot_diagnostics(self) -> None:
        with TemporaryDirectory(prefix="companion-v2-fk-steady-") as temporary:
            root = Path(temporary) / "runtime"
            runtime = StorageRuntime.open(data_root=root, installation_id="fk-steady-test")
            db_path = runtime.database_path
            runtime.close()

            _inject_orphan_outbox_rows(db_path, count=2)

            with patch("companion_v2.storage.runtime._validate_integrity") as full_integrity, \
                    patch("companion_v2.storage.runtime._validate_foreign_keys") as foreign_keys:
                reopened = StorageRuntime.open(data_root=root, installation_id="fk-steady-test")
            try:
                full_integrity.assert_not_called()
                foreign_keys.assert_not_called()
                self.assertEqual(reopened.read_one("SELECT COUNT(*) AS n FROM outbox", ())["n"], 2)
                self.assertFalse(list(root.glob("*.fk-repair-*.jsonl")))
                backup = InstallationBackup(reopened, now=lambda: datetime(2026, 11, 18, tzinfo=timezone.utc))
                result = backup.create()
                self.assertEqual(result.failure.code, "backup_snapshot_broken_references")
                self.assertEqual(reopened.read_one("SELECT COUNT(*) AS n FROM outbox", ())["n"], 2)
            finally:
                reopened.close()
