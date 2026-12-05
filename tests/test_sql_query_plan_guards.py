"""CI EXPLAIN QUERY PLAN guards & smooth migration checks for hot V2 SQLite tables.

Seeds thousands of realistic synthetic rows across ``proactive_contacts``,
``background_deliveries``, and ``laya_decision_events``, runs ``ANALYZE``, and
asserts that every hot read path resolves via an explicit index (never a full
``SCAN TABLE``) and avoids avoidable temp B-trees.
"""

from __future__ import annotations

from contextlib import closing
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from companion_v2.storage.hot_indexes import (
    HOT_TABLE_INDEX_SPECS,
    MIN_SQLITE_GENERATED_COLUMNS,
    ensure_hot_table_indexes,
    parse_sqlite_version,
    supports_generated_columns,
)
from companion_v2.storage.runtime import StorageRuntime
from companion_v2.storage.schema import (
    SCHEMA_VERSION,
    SCHEMA_VERSION_V1,
    V1_SCHEMA_STATEMENTS,
)


def _explain_lines(runtime: StorageRuntime, sql: str, params: tuple = ()) -> list[str]:
    rows = runtime.read_all("EXPLAIN QUERY PLAN " + sql, params)
    return [str(row["detail"]) for row in rows]


def _seed_hot_tables(runtime: StorageRuntime, *, row_count: int = 3000) -> None:
    ops = []
    contacts = []
    deliveries = []
    laya_events = []

    purposes = ("chat", "greeting", "screen", "news", "followup", "invitation", "care")
    for idx in range(row_count):
        origin = f"origin-{idx % 6}"
        contact_id = f"contact-{idx:05d}"
        task_id = f"task-{idx:05d}"
        op_id = f"op-{idx:05d}"
        delivery_id = f"delivery-{idx:05d}"
        ts = f"2026-12-{(idx % 28) + 1:02d}T{idx % 24:02d}:{idx % 60:02d}:{idx % 60:02d}+00:00"
        ops.append((
            op_id,
            "proactive.contact",
            "plan-guard",
            "onebot",
            "private",
            f"user-{idx % 6}",
            f"lin-{idx}",
            1,
            f"idem-{idx}",
            "ph",
            "completed",
            "committed",
            ts,
            ts,
        ))
        purpose = purposes[idx % len(purposes)]
        decision = "judge_pending" if idx % 300 == 0 else ("skip" if idx % 4 == 0 else "send")
        skip_reason = (
            "persona_review"
            if (decision == "skip" and idx % 8 == 0)
            else ("model_decision" if decision == "skip" else None)
        )
        automatic_origin: dict = {}
        if idx % 35 == 0:
            automatic_origin["morning_event"] = {"kind": "morning", "action": "role_morning"}
        elif idx % 40 == 0:
            automatic_origin["open_loop_event"] = {"memo_id": f"memo-{idx % 80}"}
        elif idx % 50 == 0:
            automatic_origin["official_alert_event"] = {
                "chain_id": f"chain-{idx % 25}",
                "location_hash": "loc-hash-1",
            }
        doc = {
            "purpose": purpose,
            "decision": decision,
            "skip_reason": skip_reason,
            "thought_id": f"thought-{idx % 600}",
            "administrator_test": 0,
            "judge": {"signature": f"sig-{idx % 400}", "task_id": f"judge-task-{idx}"} if idx % 5 == 0 else None,
            "automatic_origin": automatic_origin,
        }
        contacts.append((contact_id, task_id, origin, json.dumps(doc), f"body-{idx}", "ph", op_id, ts))

        state = "delivered" if idx % 10 != 0 else ("pending" if idx % 20 == 0 else "unknown")
        req_doc = {
            "source_ref": contact_id,
            "logical_key": contact_id,
            "sequence": 0,
            "part_count": 2 if idx % 60 == 0 else 1,
            "deadline_at": "2026-12-31T00:00:00+00:00",
        }
        deliveries.append((
            delivery_id,
            "proactive.contact",
            origin,
            json.dumps(req_doc),
            "ph",
            "{}",
            f"dtask-{idx:05d}",
            state,
            op_id,
            ts,
            f"rcpt-{idx}",
            None,
            ts if state == "delivered" else None,
            "",
        ))

        has_payload = idx % 8 == 0
        scope_key = f"scope-{idx % 6}"
        laya_events.append((
            f"{idx:032x}",
            origin,
            f"batch-{idx % 500}",
            "conversation",
            "ok" if idx % 12 != 0 else "failed",
            "local",
            None,
            None,
            15,
            "{}",
            "[]",
            ts,
            "{}" if has_payload else None,
            "{}" if has_payload else None,
            json.dumps({"scope": {"scope_key": scope_key}}),
            scope_key,
        ))

    with runtime.transaction() as connection:
        connection.executemany(
            """INSERT INTO operations (
                operation_id, owner, installation_id, platform, scope_kind, native_scope_id,
                lineage_id, operation_revision, idempotency_key, parameter_hash,
                state, commit_state, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            ops,
        )
        connection.executemany(
            "INSERT INTO proactive_contacts VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            contacts,
        )
        connection.executemany(
            "INSERT INTO background_deliveries VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            deliveries,
        )
        connection.executemany(
            """INSERT INTO laya_decision_events (
                event_id, origin_key, batch_id, source, status, mode, reason_code, reason,
                elapsed_ms, decision_json, enabled_fields_json, observed_at,
                request_json, response_json, processing_json, scope_key
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            laya_events,
        )
        connection.execute("ANALYZE")


class HotTableQueryPlanGuardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = TemporaryDirectory(prefix="pc-sql-plan-guards-")
        cls.runtime = StorageRuntime.open(
            data_root=Path(cls._tmp.name) / "v2",
            installation_id="plan-guard",
        )
        _seed_hot_tables(cls.runtime, row_count=3000)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.runtime.close()
        cls._tmp.cleanup()

    def _assert_uses_index(
        self,
        sql: str,
        params: tuple,
        *,
        expected_index: str,
        table_aliases: tuple[str, ...],
        forbid_temp_btree: bool = False,
    ) -> None:
        lines = _explain_lines(self.runtime, sql, params)
        joined = "\n".join(lines)
        self.assertIn(expected_index, joined, f"Expected index {expected_index}, got:\n{joined}")
        for line in lines:
            for alias in table_aliases:
                self.assertFalse(
                    line.startswith(f"SCAN {alias}") and "USING INDEX" not in line and "USING COVERING INDEX" not in line,
                    f"Full table scan detected for {alias}:\n{joined}",
                )
        if forbid_temp_btree:
            self.assertNotIn("USE TEMP B-TREE FOR ORDER BY", joined, joined)
            self.assertNotIn("USE TEMP B-TREE FOR RIGHT PART OF ORDER BY", joined, joined)

    def test_proactive_contacts_hot_queries_use_indexes_without_full_table_scan(self) -> None:
        # 1. Latest contact by purpose (screen_events / news_events / followup).
        self._assert_uses_index(
            """SELECT MAX(created_at) AS latest FROM proactive_contacts
               WHERE origin_key = ? AND json_extract(record_json, '$.purpose') = 'screen'""",
            ("origin-0",),
            expected_index="idx_proactive_contacts_origin_purpose_created",
            table_aliases=("proactive_contacts",),
        )
        # 2. Daily count by purpose + time range (screen_events._daily_count).
        self._assert_uses_index(
            """SELECT COUNT(*) FROM proactive_contacts
               WHERE origin_key = ? AND json_extract(record_json, '$.purpose') = 'screen'
                 AND created_at >= ? AND created_at < ?""",
            ("origin-0", "2026-12-01T00:00:00+00:00", "2026-12-02T00:00:00+00:00"),
            expected_index="idx_proactive_contacts_origin_purpose_created",
            table_aliases=("proactive_contacts",),
        )
        # 3. Silence feedback lookup (proactive/service.py).
        self._assert_uses_index(
            """SELECT record_json FROM proactive_contacts
               WHERE origin_key = ? AND json_extract(record_json, '$.purpose') = ?
               ORDER BY created_at DESC LIMIT 1""",
            ("origin-0", "chat"),
            expected_index="idx_proactive_contacts_origin_purpose_created",
            table_aliases=("proactive_contacts",),
            forbid_temp_btree=True,
        )
        # 4. skip_cooldown_state by thought_id (proactive/service.py).
        self._assert_uses_index(
            """SELECT record_json, created_at FROM proactive_contacts
               WHERE origin_key = ?
                 AND COALESCE(json_extract(record_json, '$.administrator_test'), 0) = 0
                 AND COALESCE(json_extract(record_json, '$.skip_reason'), '') != 'pre_compose_skip_cooldown'
                 AND json_extract(record_json, '$.purpose') = ?
                 AND json_extract(record_json, '$.thought_id') = ?
               ORDER BY created_at DESC LIMIT 2""",
            ("origin-0", "chat", "thought-10"),
            expected_index="idx_proactive_contacts_origin_thought_created",
            table_aliases=("proactive_contacts",),
            forbid_temp_btree=True,
        )
        # 5. skip_cooldown_state voluntary purpose (proactive/service.py).
        self._assert_uses_index(
            """SELECT record_json, created_at FROM proactive_contacts
               WHERE origin_key = ?
                 AND COALESCE(json_extract(record_json, '$.administrator_test'), 0) = 0
                 AND COALESCE(json_extract(record_json, '$.skip_reason'), '') != 'pre_compose_skip_cooldown'
                 AND json_extract(record_json, '$.purpose') = ?
               ORDER BY created_at DESC LIMIT 2""",
            ("origin-0", "chat"),
            expected_index="idx_proactive_contacts_origin_purpose_created",
            table_aliases=("proactive_contacts",),
            forbid_temp_btree=True,
        )
        # 6. Retention judge_pending guard (execution/retention.py).
        self._assert_uses_index(
            """SELECT task_id, json_extract(record_json, '$.judge.task_id')
               FROM proactive_contacts
               WHERE json_extract(record_json, '$.judge.task_id') IS NOT NULL
                 AND json_extract(record_json, '$.decision') = 'judge_pending'""",
            (),
            expected_index="idx_proactive_contacts_judge_pending",
            table_aliases=("proactive_contacts",),
        )
        # 7. PersonaJudge cached verdict lookup (proactive/persona_judge.py).
        self._assert_uses_index(
            """SELECT record_json FROM proactive_contacts
               WHERE origin_key = ? AND created_at >= ?
                 AND json_extract(record_json, '$.judge.signature') = ?
               ORDER BY created_at DESC, contact_id DESC LIMIT 1""",
            ("origin-0", "2026-12-01T00:00:00+00:00", "sig-10"),
            expected_index="idx_proactive_contacts_origin_judge_sig",
            table_aliases=("proactive_contacts",),
            forbid_temp_btree=True,
        )
        # 8. Morning contact history (proactive/wake_events.py).
        self._assert_uses_index(
            """SELECT c.created_at, c.record_json FROM proactive_contacts c
               WHERE c.origin_key = ?
                 AND json_extract(c.record_json, '$.automatic_origin.morning_event.kind') = 'morning'
               ORDER BY c.created_at DESC LIMIT 120""",
            ("origin-0",),
            expected_index="idx_proactive_contacts_origin_morning_created",
            table_aliases=("proactive_contacts", "c"),
            forbid_temp_btree=True,
        )
        # 9. Open-loop skip probe (proactive/scheduling.py).
        self._assert_uses_index(
            """SELECT 1 FROM proactive_contacts
               WHERE origin_key = ?
                 AND json_extract(record_json, '$.automatic_origin.open_loop_event.memo_id') = ?
                 AND json_extract(record_json, '$.decision') = 'skip'""",
            ("origin-0", "memo-1"),
            expected_index="idx_proactive_contacts_origin_open_loop_skip",
            table_aliases=("proactive_contacts",),
        )
        # 10. Official alert chain dedup (proactive/official_alert_events.py).
        self._assert_uses_index(
            """SELECT json_extract(record_json, '$.automatic_origin.official_alert_event.chain_id') AS chain_id
               FROM proactive_contacts WHERE origin_key = ?
                 AND json_extract(record_json, '$.decision') IN ('send', 'judge_pending')
                 AND json_extract(record_json, '$.automatic_origin.official_alert_event.location_hash') = ?""",
            ("origin-0", "loc-hash-1"),
            expected_index="idx_proactive_contacts_origin_alert_loc",
            table_aliases=("proactive_contacts",),
        )
        # 11. Newest contact per window keeps using proactive_contacts_origin_recent_idx.
        self._assert_uses_index(
            """SELECT c.contact_id, c.created_at, c.record_json FROM proactive_contacts c
               WHERE c.origin_key = ? ORDER BY c.created_at DESC, c.contact_id DESC LIMIT 1""",
            ("origin-0",),
            expected_index="proactive_contacts_origin_recent_idx",
            table_aliases=("proactive_contacts", "c"),
            forbid_temp_btree=True,
        )

    def test_background_deliveries_hot_queries_use_indexes_without_full_table_scan(self) -> None:
        # 1. Interaction unanswered/unresolved counter (delivery/history.py).
        self._assert_uses_index(
            """SELECT
                   COUNT(DISTINCT CASE WHEN state = 'delivered' AND delivered_at > ? AND delivered_at <= ? AND rowid > ?
                       THEN json_extract(request_json, '$.source_ref') END) AS unanswered
               FROM background_deliveries WHERE origin_key = ? AND owner = 'proactive.contact'""",
            ("2026-12-10T00:00:00+00:00", "2026-12-30T00:00:00+00:00", 0, "origin-0"),
            expected_index="idx_background_deliveries_origin_owner_state_delivered",
            table_aliases=("background_deliveries",),
        )
        # 2. Recent delivered rounds capture (delivery/history.py).
        self._assert_uses_index(
            """SELECT owner, json_extract(request_json, '$.logical_key') AS logical_key,
                      MAX(delivered_at) AS latest_at
               FROM background_deliveries
               WHERE origin_key = ? AND state = 'delivered' AND delivered_at <= ? AND rowid > ? AND delivered_at >= ?
               GROUP BY owner, logical_key ORDER BY latest_at DESC, owner, logical_key LIMIT 20""",
            ("origin-0", "2026-12-30T00:00:00+00:00", 0, "2026-12-01T00:00:00+00:00"),
            expected_index="idx_background_deliveries_origin_state_delivered",
            table_aliases=("background_deliveries",),
        )
        # 3. Follow-up candidate lookup (proactive/scheduling.py).
        self._assert_uses_index(
            """SELECT d.*, c.contact_id, c.record_json
               FROM background_deliveries d JOIN proactive_contacts c
                 ON json_extract(d.request_json, '$.source_ref') = c.contact_id
               WHERE d.origin_key = ? AND d.owner = 'proactive.contact' AND d.state = 'delivered'
                 AND d.delivered_at IS NOT NULL
               ORDER BY d.delivered_at DESC, d.delivery_id DESC LIMIT 1""",
            ("origin-0",),
            expected_index="idx_background_deliveries_origin_owner_state_delivered",
            table_aliases=("background_deliveries", "d", "proactive_contacts", "c"),
            forbid_temp_btree=True,
        )
        # 4. Multi-part delivery advancement (proactive/service.py).
        self._assert_uses_index(
            """SELECT d.delivery_id FROM background_deliveries d
               JOIN proactive_contacts c ON c.contact_id = json_extract(d.request_json, '$.source_ref')
               WHERE d.owner = ? AND d.state = 'delivered'
                 AND json_extract(c.record_json, '$.interrupted_at') IS NULL
                 AND julianday(json_extract(d.request_json, '$.deadline_at')) > julianday(?)
                 AND COALESCE(json_extract(d.request_json, '$.sequence'), 0)
                       < COALESCE(json_extract(d.request_json, '$.part_count'), 1) - 1
               ORDER BY d.delivered_at, d.delivery_id LIMIT 8""",
            ("proactive.contact", "2026-12-20T00:00:00+00:00"),
            expected_index="idx_background_deliveries_multipart_delivered",
            table_aliases=("background_deliveries", "d", "proactive_contacts", "c"),
            forbid_temp_btree=True,
        )
        # 5. Reconcile reactions pagination (host/application.py).
        self._assert_uses_index(
            """SELECT delivery_id FROM background_deliveries
               WHERE owner = ? AND state = 'delivered' AND delivery_id > ?
               ORDER BY delivery_id LIMIT 100""",
            ("proactive.contact", ""),
            expected_index="background_deliveries_state_idx",
            table_aliases=("background_deliveries",),
            forbid_temp_btree=True,
        )

    def test_laya_decision_events_hot_queries_use_indexes_without_full_table_scan(self) -> None:
        # 1. Global recent events (decision/service.py recent(all_origins=True)).
        self._assert_uses_index(
            "SELECT event_id, observed_at FROM laya_decision_events ORDER BY observed_at DESC, rowid DESC LIMIT 50",
            (),
            expected_index="idx_laya_decision_events_observed",
            table_aliases=("laya_decision_events",),
            forbid_temp_btree=True,
        )
        # 2. Per-origin recent events (decision/service.py recent()).
        self._assert_uses_index(
            """SELECT event_id, observed_at FROM laya_decision_events
               WHERE origin_key = ? ORDER BY observed_at DESC, rowid DESC LIMIT 50""",
            ("origin-0",),
            expected_index="idx_laya_decision_events_origin_observed",
            table_aliases=("laya_decision_events",),
            forbid_temp_btree=True,
        )
        # 3. Per-origin retention prune (decision/service.py _record()).
        self._assert_uses_index(
            """SELECT event_id FROM laya_decision_events
               WHERE origin_key = ? ORDER BY observed_at DESC, rowid DESC LIMIT -1 OFFSET 2000""",
            ("origin-0",),
            expected_index="idx_laya_decision_events_origin_observed",
            table_aliases=("laya_decision_events",),
            forbid_temp_btree=True,
        )
        # 4. Per-scope recent events (decision/service.py _recent_by_scope()).
        self._assert_uses_index(
            """SELECT rowid AS _rowid, event_id, observed_at FROM laya_decision_events
               WHERE scope_key = ? ORDER BY observed_at DESC, rowid DESC LIMIT 50""",
            ("scope-0",),
            expected_index="laya_decision_events_scope_recent_idx",
            table_aliases=("laya_decision_events",),
            forbid_temp_btree=True,
        )
        # 5. Reply efficiency batch lookup (model_gateway/reply_efficiency.py).
        self._assert_uses_index(
            """SELECT batch_id, source, status, mode, reason_code, elapsed_ms, decision_json, observed_at
               FROM laya_decision_events
               WHERE source = 'conversation' AND batch_id IN (?, ?, ?)
               ORDER BY observed_at""",
            ("batch-1", "batch-2", "batch-3"),
            expected_index="idx_laya_decision_events_source_batch_observed",
            table_aliases=("laya_decision_events",),
        )
        # 6. Cold payload compaction count (storage/compaction.py & telemetry_archive.py).
        self._assert_uses_index(
            """SELECT COUNT(*) FROM laya_decision_events
               WHERE observed_at < ? AND (request_json IS NOT NULL OR response_json IS NOT NULL)""",
            ("2026-12-15T00:00:00+00:00",),
            expected_index="idx_laya_decision_events_cold_payloads",
            table_aliases=("laya_decision_events",),
        )


class HotIndexMigrationAndVersionCompatTests(unittest.TestCase):
    def test_v1_legacy_upgrade_and_reopen_are_idempotent_without_altering_table_shape(self) -> None:
        with TemporaryDirectory(prefix="pc-hot-idx-upgrade-") as tmp:
            root = Path(tmp) / "v2-data"
            root.mkdir()
            db_path = root / StorageRuntime.DATABASE_FILENAME
            with closing(sqlite3.connect(db_path)) as conn:
                for stmt in V1_SCHEMA_STATEMENTS:
                    conn.execute(stmt)
                conn.executemany(
                    "INSERT INTO runtime_metadata(key, value) VALUES (?, ?)",
                    (("installation_id", "legacy-inst"), ("schema_version", SCHEMA_VERSION_V1)),
                )
                conn.commit()

            first = StorageRuntime.open(data_root=root, installation_id="legacy-inst")
            try:
                self.assertEqual(
                    first.read_one("SELECT value FROM runtime_metadata WHERE key = 'schema_version'", ())["value"],
                    SCHEMA_VERSION,
                )
                expected_names = {spec.name for spec in HOT_TABLE_INDEX_SPECS}
                present_names = {
                    row["name"]
                    for row in first.read_all("SELECT name FROM sqlite_master WHERE type = 'index'", ())
                }
                self.assertTrue(expected_names.issubset(present_names))
                # Table column layout stays identical (positional INSERT INTO proactive_contacts intact).
                cols = [row["name"] for row in first.read_all("PRAGMA table_info(proactive_contacts)", ())]
                self.assertEqual(
                    cols,
                    ["contact_id", "task_id", "origin_key", "record_json", "body", "payload_hash", "operation_id", "created_at"],
                )
            finally:
                first.close()

            # Second open is a zero-DDL no-op.
            second = StorageRuntime.open(data_root=root, installation_id="legacy-inst")
            try:
                self.assertFalse(second._schema_indexes_changed)
            finally:
                second.close()

            # Dropping a hot index on an existing DB heals smoothly on reopen.
            with closing(sqlite3.connect(db_path)) as conn:
                conn.execute("DROP INDEX idx_proactive_contacts_origin_purpose_created")
                conn.execute("DROP INDEX idx_background_deliveries_origin_owner_state_delivered")
                conn.execute("DROP INDEX idx_laya_decision_events_observed")
                conn.commit()

            third = StorageRuntime.open(data_root=root, installation_id="legacy-inst")
            try:
                self.assertTrue(third._schema_indexes_changed)
                present_names = {
                    row["name"]
                    for row in third.read_all("SELECT name FROM sqlite_master WHERE type = 'index'", ())
                }
                self.assertTrue({spec.name for spec in HOT_TABLE_INDEX_SPECS}.issubset(present_names))
            finally:
                third.close()

    def test_graceful_degradation_on_older_sqlite_versions_and_missing_json1(self) -> None:
        self.assertEqual(parse_sqlite_version("3.31.0"), (3, 31, 0))
        self.assertEqual(parse_sqlite_version("3.45.3-rc1"), (3, 45, 3))
        self.assertEqual(supports_generated_columns(), parse_sqlite_version(sqlite3.sqlite_version) >= MIN_SQLITE_GENERATED_COLUMNS)

        with TemporaryDirectory(prefix="pc-hot-idx-compat-") as tmp:
            rt = StorageRuntime.open(data_root=Path(tmp) / "v2", installation_id="compat-inst")
            rt.close()
            db_path = Path(tmp) / "v2" / StorageRuntime.DATABASE_FILENAME

            with closing(sqlite3.connect(db_path)) as conn:
                for spec in HOT_TABLE_INDEX_SPECS:
                    conn.execute(f'DROP INDEX IF EXISTS "{spec.name}"')
                conn.commit()

                # Simulated SQLite 3.7.17 (pre-partial & pre-expression indexes): only plain composite indexes install.
                created_37 = set(ensure_hot_table_indexes(conn, sqlite_version=(3, 7, 17)))
                plain_expected = {
                    spec.name
                    for spec in HOT_TABLE_INDEX_SPECS
                    if spec.min_sqlite_version <= (3, 7, 17) and not spec.requires_json1
                }
                self.assertEqual(created_37, plain_expected)

                # Simulated SQLite 3.31.0 without JSON1: partial non-JSON index installs, JSON indexes skip cleanly.
                created_no_json = set(
                    ensure_hot_table_indexes(conn, sqlite_version=(3, 31, 0), json1_available=False)
                )
                self.assertEqual(created_no_json, {"idx_laya_decision_events_cold_payloads"})

                # Full SQLite 3.31+ with JSON1 installs all remaining JSON expression/partial indexes idempotently.
                created_full = set(ensure_hot_table_indexes(conn))
                json_expected = {spec.name for spec in HOT_TABLE_INDEX_SPECS if spec.requires_json1}
                self.assertEqual(created_full, json_expected)

                # Subsequent call is completely idempotent (0 created).
                self.assertEqual(ensure_hot_table_indexes(conn), ())


if __name__ == "__main__":
    unittest.main()
