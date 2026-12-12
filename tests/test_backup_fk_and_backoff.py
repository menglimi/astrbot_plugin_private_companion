"""Regression tests for steady-state SQLite FK quarantine and structural backup backoff."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from astrbot_host.automatic_backup import (
    FAILURE_RETRY_SECONDS,
    STRUCTURAL_BACKOFF_SECONDS,
    AutomaticBackup,
)
from companion_v2.foundation.outcome import Outcome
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


class BackupFKAndBackoffTests(unittest.IsolatedAsyncioTestCase):
    def test_steady_state_open_quarantines_broken_foreign_keys_without_full_quick_check(self) -> None:
        with TemporaryDirectory(prefix="companion-v2-fk-steady-") as temporary:
            root = Path(temporary) / "runtime"
            runtime = StorageRuntime.open(data_root=root, installation_id="fk-steady-test")
            db_path = runtime.database_path
            runtime.close()

            _inject_orphan_outbox_rows(db_path, count=2)

            # Steady-state open must skip full _validate_integrity (PRAGMA quick_check),
            # yet still run lightweight PRAGMA foreign_key_check and quarantine dangling rows.
            with patch("companion_v2.storage.runtime._validate_integrity") as full_integrity, \
                    self.assertLogs("companion_v2.storage.runtime", level="WARNING") as logs:
                reopened = StorageRuntime.open(data_root=root, installation_id="fk-steady-test")
            try:
                full_integrity.assert_not_called()
                self.assertEqual(reopened.read_all("PRAGMA foreign_key_check", ()), ())
                self.assertEqual(reopened.read_one("SELECT COUNT(*) AS n FROM outbox", ())["n"], 0)
                self.assertTrue(any("tables=outbox:2" in line for line in logs.output), logs.output)
                quarantine_files = list(root.glob("*.fk-repair-*.jsonl"))
                self.assertEqual(len(quarantine_files), 1)
                lines = quarantine_files[0].read_text(encoding="utf-8").splitlines()
                self.assertEqual(len(lines), 2)

                # Once quarantined on open, a snapshot backup must succeed cleanly.
                backup = InstallationBackup(reopened, now=lambda: datetime(2026, 11, 18, tzinfo=timezone.utc))
                created = backup.create(note="after-fk-quarantine")
                self.assertTrue(created.is_success, created.failure)
            finally:
                reopened.close()

    def test_backup_broken_references_error_includes_offending_table_summary(self) -> None:
        with TemporaryDirectory(prefix="companion-v2-fk-backup-") as temporary:
            root = Path(temporary) / "runtime"
            runtime = StorageRuntime.open(data_root=root, installation_id="fk-backup-test")
            try:
                # Inject a broken FK while runtime is already open so backup validation catches it.
                _inject_orphan_outbox_rows(runtime.database_path, count=3)
                backup = InstallationBackup(runtime, now=lambda: datetime(2026, 11, 18, tzinfo=timezone.utc))
                result = backup.create(note="live-fk-violation")
                self.assertFalse(result.is_success)
                self.assertEqual(result.failure.code, "backup_snapshot_broken_references")
                self.assertIn("outbox:3", result.failure.reason)
                self.assertIn("rowids=", result.failure.reason)
            finally:
                runtime.close()

    async def test_automatic_backup_exponential_backoff_and_first_warning_detail(self) -> None:
        with TemporaryDirectory(prefix="companion-v2-auto-backoff-") as temporary:
            root = Path(temporary)
            runtime = StorageRuntime.open(data_root=root / "runtime", installation_id="auto-backoff-test")
            try:
                runtime.backup_directory = root / "selected-backups"
                now = datetime(2026, 11, 18, tzinfo=timezone.utc)
                controller = SimpleNamespace(
                    runtime=runtime,
                    _control_lock=asyncio.Lock(),
                    _terminated=False,
                    config={"storage": {"auto_backup_enabled": True, "auto_backup_interval_minutes": 1}},
                    now=lambda: now,
                )
                scheduler = AutomaticBackup(controller)
                loop = asyncio.get_running_loop()

                structural_failure = Outcome.failed(
                    "backup_snapshot_broken_references",
                    "the snapshot contains broken references (outbox:3(rowids=1,2,3))",
                )
                expected_delays = (*STRUCTURAL_BACKOFF_SECONDS, STRUCTURAL_BACKOFF_SECONDS[-1])
                with patch.object(InstallationBackup, "create", return_value=structural_failure):
                    for idx, expected_delay in enumerate(expected_delays, start=1):
                        scheduler._retry_at = 0.0
                        before = loop.time()
                        with self.assertLogs("astrbot_host.automatic_backup", level="WARNING") as logs:
                            await scheduler._tick()
                        actual_delay = scheduler._retry_at - before
                        self.assertGreaterEqual(actual_delay, expected_delay - 2.0)
                        self.assertLessEqual(actual_delay, expected_delay + 2.0)
                        if idx == 1:
                            self.assertTrue(
                                any("outbox:3(rowids=1,2,3)" in line and f"next_retry_seconds={expected_delay}" in line
                                    for line in logs.output),
                                logs.output,
                            )
                        else:
                            self.assertTrue(
                                any(f"consecutive={idx}" in line and f"next_retry_seconds={expected_delay}" in line
                                    for line in logs.output),
                                logs.output,
                            )

                # A transient failure uses the flat retry interval and resets the structural streak.
                transient_failure = Outcome.failed("backup_write_failed", "disk busy")
                with patch.object(InstallationBackup, "create", return_value=transient_failure):
                    scheduler._retry_at = 0.0
                    before = loop.time()
                    with self.assertLogs("astrbot_host.automatic_backup", level="WARNING"):
                        await scheduler._tick()
                    self.assertEqual(scheduler._structural_failure_count, 0)
                    self.assertIsNone(scheduler._structural_failure_code)
                    self.assertAlmostEqual(scheduler._retry_at - before, FAILURE_RETRY_SECONDS, delta=2.0)

                # A successful backup also clears any structural backoff state.
                corrupt_failure = Outcome.failed("backup_snapshot_corrupt", "integrity check failed (malformed)")
                with patch.object(InstallationBackup, "create", return_value=corrupt_failure):
                    scheduler._retry_at = 0.0
                    with self.assertLogs("astrbot_host.automatic_backup", level="WARNING") as logs:
                        await scheduler._tick()
                    self.assertEqual(scheduler._structural_failure_count, 1)
                    self.assertTrue(any("malformed" in line for line in logs.output), logs.output)

                now = now + timedelta(minutes=5)
                scheduler._retry_at = 0.0
                await scheduler._tick()
                self.assertEqual(scheduler._structural_failure_count, 0)
                self.assertIsNone(scheduler._structural_failure_code)
            finally:
                runtime.close()


if __name__ == "__main__":
    unittest.main()
