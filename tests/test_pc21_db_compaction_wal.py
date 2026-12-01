"""Unit tests for PR-PC-21: sidecar discovery, chunked incremental vacuum, config WAL, screen/search pragmas, and writer statement cache."""

from __future__ import annotations

import asyncio
from io import BytesIO
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

from PIL import Image

from tests import astrbot_data_root  # noqa: F401
from astrbot_host.native_extensions.image_native.store import ImageStore
from astrbot_host.native_extensions.screen_provider import NativeScreenProvider
from astrbot_host.storage_api import StorageWebAPI
from companion_v2.host.application import CompanionApplication
from companion_v2.memory.search import SearchIndex
from companion_v2.storage.compaction import (
    INCREMENTAL_VACUUM_CHUNK_PAGES,
    _discover_sidecar_paths,
    compact_and_slim_databases,
    database_health_report,
)
from companion_v2.storage.runtime import StorageRuntime, _WriteTrackedConnection


def _sample_png() -> bytes:
    buf = BytesIO()
    Image.new("RGB", (8, 8), "#224466").save(buf, format="PNG")
    return buf.getvalue()


class Pc21CompactionAndWalTests(unittest.TestCase):
    def test_native_image_sidecar_discovered_at_extensions_native_v2_and_offloaded(self):
        with TemporaryDirectory(prefix="pc21-native-img-") as tmp, StorageRuntime.open(
            data_root=Path(tmp), installation_id="pc21-img-inst"
        ) as runtime:
            native_dir = runtime.data_root / "extensions" / "image" / "native_v2"
            store = ImageStore(native_dir, generation="gen-1", identity_key="id-1")
            png = _sample_png()
            # Insert a legacy inline BLOB artifact directly to simulate pre-offload production DB.
            with store.db() as db:
                db.execute(
                    "INSERT INTO operations(id, scope, request_id, fingerprint, generation, request, state, created, updated) "
                    "VALUES ('op-1', 's', 'r-1', 'fp', 'gen-1', '{}', 'succeeded', 1.0, 1.0)"
                )
                db.execute(
                    "INSERT INTO artifacts(id, scope, operation_id, ordinal, metadata, data) "
                    "VALUES ('art-1', 's', 'op-1', 0, '{}', ?)",
                    (png,),
                )

            paths = _discover_sidecar_paths(runtime)
            self.assertEqual(paths.get("native_image"), store.path)

            health_before = database_health_report(runtime)
            self.assertTrue(health_before["databases"]["native_image"]["exists"])
            self.assertEqual(health_before["opportunities"]["inline_native_image_blobs"], 1)

            compacted = compact_and_slim_databases(runtime, vacuum=False)
            self.assertEqual(compacted["steps"]["media_offload"]["native_images"]["migrated"], 1)
            self.assertEqual(compacted["after"]["opportunities"]["inline_native_image_blobs"], 0)
            # Verify StorageWebAPI also resolves native_image_dir explicitly.
            api = StorageWebAPI(NS(runtime=runtime, session=None, last_session=None))
            self.assertEqual(api._resolve_native_image_dir(runtime), native_dir)

    def test_chunked_incremental_vacuum_reclaims_beyond_old_1024_page_cap(self):
        with TemporaryDirectory(prefix="pc21-incr-vac-") as tmp, StorageRuntime.open(
            data_root=Path(tmp), installation_id="pc21-vac-inst"
        ) as runtime:
            # Create > 2500 freelist pages (>10 MB), well above the old 1024-page (4 MB) cap.
            blob = "x" * 16384
            with runtime.transaction() as conn:
                conn.executemany(
                    "INSERT INTO runtime_metadata(key, value) VALUES (?, ?)",
                    [(f"pc21-pad-{i}", blob) for i in range(700)],
                )
            with runtime.transaction() as conn:
                conn.execute("DELETE FROM runtime_metadata WHERE key LIKE 'pc21-pad-%'")

            before = database_health_report(runtime)
            freelist_before = before["databases"]["main"]["freelist_count"]
            self.assertGreater(freelist_before, INCREMENTAL_VACUUM_CHUNK_PAGES)

            result = compact_and_slim_databases(
                runtime,
                vacuum=False,
                archive_telemetry=False,
                dedup_native=False,
                offload_media=False,
            )
            self.assertGreater(result["steps"]["vacuum"]["main"]["freed_pages"], 1024)
            self.assertEqual(result["after"]["databases"]["main"]["freelist_count"], 0)

    def test_configuration_store_periodic_and_shutdown_wal_checkpoint(self):
        with TemporaryDirectory(prefix="pc21-cfg-wal-") as tmp:
            root = Path(tmp)
            main_rt = StorageRuntime.open(data_root=root, installation_id="pc21-cfg-inst")
            cfg_rt = StorageRuntime.open_configuration(
                data_root=root / "configuration", installation_id="pc21-cfg-inst"
            )
            main_rt.attach_configuration_store(cfg_rt)
            try:
                # Generate > 300 KiB of WAL frames in the split configuration store.
                payload = "v" * 8192
                with cfg_rt.transaction() as conn:
                    conn.executemany(
                        "INSERT INTO runtime_metadata(key, value) VALUES (?, ?) "
                        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                        [(f"cfg-wal-{i}", payload) for i in range(60)],
                    )
                wal_path = Path(str(cfg_rt.database_path) + "-wal")
                self.assertTrue(wal_path.exists())
                self.assertGreater(wal_path.stat().st_size, 256 * 1024)

                # Verify application periodic checkpoint helper checkpoints BOTH main and config stores.
                fake_app = NS(runtime=main_rt)
                calls: list[str] = []
                orig_main_cp = main_rt.checkpoint_passive
                orig_cfg_cp = cfg_rt.checkpoint_passive

                def spy_main():
                    calls.append("main")
                    return orig_main_cp()

                def spy_cfg():
                    calls.append("config")
                    return orig_cfg_cp()

                with (
                    patch.object(main_rt, "checkpoint_passive", side_effect=spy_main),
                    patch.object(cfg_rt, "checkpoint_passive", side_effect=spy_cfg),
                ):
                    CompanionApplication._checkpoint_wal_stores(fake_app)
                self.assertEqual(calls, ["main", "config"])
                # Because config WAL exceeded threshold with no active readers, TRUNCATE shrank it to 0.
                self.assertEqual(wal_path.stat().st_size if wal_path.exists() else 0, 0)

                # Write another smaller update and verify close() also truncates config WAL cleanly.
                with cfg_rt.transaction() as conn:
                    conn.execute(
                        "INSERT INTO runtime_metadata(key, value) VALUES ('cfg-close', '1') "
                        "ON CONFLICT(key) DO UPDATE SET value = excluded.value"
                    )
            finally:
                main_rt.close()

            wal_after_close = Path(str(cfg_rt.database_path) + "-wal")
            self.assertEqual(wal_after_close.stat().st_size if wal_after_close.exists() else 0, 0)

    def test_screen_provider_uses_wal_and_busy_timeout(self):
        from astrbot_host.native_extensions.builtins import _configure_screen_provider_sqlite

        with TemporaryDirectory(prefix="pc21-screen-") as tmp:
            provider = _configure_screen_provider_sqlite(
                NativeScreenProvider(Path(tmp) / "screen", version="1.0.0")
            )
            with provider._connect() as conn:
                mode = str(conn.execute("PRAGMA journal_mode").fetchone()[0]).lower()
                busy = int(conn.execute("PRAGMA busy_timeout").fetchone()[0])
            self.assertEqual(mode, "wal")
            self.assertGreaterEqual(busy, 5000)

    def test_memory_search_index_uses_short_nonzero_busy_timeout(self):
        with TemporaryDirectory(prefix="pc21-search-") as tmp:
            idx = SearchIndex(Path(tmp))
            conn = idx._connect()
            try:
                busy = int(conn.execute("PRAGMA busy_timeout").fetchone()[0])
                self.assertGreater(busy, 0)
                self.assertLessEqual(busy, 500)
            finally:
                conn.close()

    def test_writer_statement_cache_reuses_prepared_statements_and_tracks_write_epochs(self):
        with TemporaryDirectory(prefix="pc21-stmt-cache-") as tmp, StorageRuntime.open(
            data_root=Path(tmp), installation_id="pc21-cache-inst"
        ) as runtime:
            conn = runtime._connection
            self.assertIsInstance(conn, _WriteTrackedConnection)
            groups = (frozenset(("runtime_metadata",)), frozenset(("sources",)))
            before = runtime.table_write_epoch_snapshot(groups)
            sql = (
                "INSERT INTO runtime_metadata(key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value"
            )
            with runtime.transaction() as writer:
                # Prime once (cache miss -> SQLite authorizer prepares statement).
                writer.execute(sql, ("stmt-0", "v0"))
                prepares_after_first = writer._auth_prepare_count
                # Execute 9 more identical statements -> must hit statement cache without re-preparing!
                for i in range(1, 10):
                    writer.execute(sql, (f"stmt-{i}", f"v{i}"))
                prepares_after_loop = writer._auth_prepare_count
                # Also verify cursor().execute() and pure SELECT do not corrupt tracking.
                cur = writer.cursor()
                cur.execute(sql, ("stmt-10", "v10"))
                cur.execute("SELECT value FROM runtime_metadata WHERE key = ?", ("stmt-10",))
                self.assertEqual(cur.fetchone()[0], "v10")

            # Statement cache hit: authorizer was NOT re-invoked during the 9 repeated executions!
            self.assertEqual(prepares_after_loop, prepares_after_first)
            after = runtime.table_write_epoch_snapshot(groups)
            # 11 UPSERT statements (each touching runtime_metadata insert+update) tracked accurately.
            self.assertGreaterEqual(after[0] - before[0], 11)
            self.assertEqual(after[1], before[1])


if __name__ == "__main__":
    unittest.main()
