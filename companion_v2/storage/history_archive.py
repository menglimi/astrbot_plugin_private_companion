"""Zero-loss 30-day cold-sidecar archiving for the 6 high-growth conversation/proactive hot tables.

Moves aged (>30d by default) terminal rows out of the live ``companion-v2.sqlite3``
hot store into a dedicated ``history-archive.sqlite3`` sidecar using a crash-safe
copy-then-delete protocol (durable ``INSERT OR IGNORE`` in the sidecar committed
before deleting those exact primary keys from the hot database):

1. ``conversation_native_turns`` (preserves open turns and latest turn per context)
2. ``conversation_native_observations`` (preserves open-turn rows, latest row per context,
   and every ``input_observation_id`` still referenced by a live turn)
3. ``conversation_native_sends`` (preserves sends paired with live observations)
4. ``background_deliveries`` (terminal states only; archives paired receipts first and
   protects rows referenced by ``agenda_dispatches``)
5. ``proactive_contacts`` (preserves ``judge_pending``, latest row per origin_key, and
   any contact still referenced by a live ``background_deliveries.request_json.source_ref``)
6. ``sources`` (archives only cold rows with zero live ``evidence`` or live
   ``conversation_native_observations`` references)
"""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import logging
from pathlib import Path
import re
import sqlite3
from typing import Any

from companion_v2.execution.models import stamp
from companion_v2.storage.hot_indexes import (
    ARCHIVE_AND_NATIVE_INDEX_SPECS,
    ensure_archive_and_native_indexes,
)
from companion_v2.storage.runtime import table_exists
from companion_v2.storage.sqlite_tuning import active_sqlite_tuning_profile, apply_sidecar_pragmas

logger = logging.getLogger(__name__)
_SQL_IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")

DEFAULT_HISTORY_ARCHIVE_DAYS = 30
HISTORY_ARCHIVE_FILENAME = "history-archive.sqlite3"
DEFAULT_ARCHIVE_BATCH_SIZE = 500

_HISTORY_ARCHIVE_STATEMENTS = (
    """CREATE TABLE IF NOT EXISTS archived_conversation_native_observations (
        observation_id TEXT PRIMARY KEY,
        context_key TEXT NOT NULL,
        memory_owner TEXT NOT NULL,
        conversation_owner TEXT NOT NULL,
        turn_id TEXT NOT NULL,
        event_id TEXT NOT NULL,
        kind TEXT NOT NULL,
        delivery_state TEXT NOT NULL,
        context_json TEXT NOT NULL,
        source_json TEXT NOT NULL,
        content_hash TEXT NOT NULL,
        observed_at TEXT NOT NULL,
        effective_at TEXT NOT NULL DEFAULT '',
        scope_kind TEXT NOT NULL DEFAULT '',
        role_binding_key TEXT NOT NULL DEFAULT '',
        context_hash TEXT NOT NULL DEFAULT '',
        archived_at TEXT NOT NULL
    )""",
    "CREATE INDEX IF NOT EXISTS idx_arch_native_obs_ctx_at ON archived_conversation_native_observations(context_key, observed_at DESC)",
    """CREATE TABLE IF NOT EXISTS archived_conversation_native_turns (
        turn_id TEXT PRIMARY KEY,
        context_key TEXT NOT NULL,
        context_json TEXT NOT NULL,
        role_instruction TEXT NOT NULL,
        input_observation_id TEXT,
        observed_at TEXT NOT NULL,
        generation_state TEXT NOT NULL,
        phase_at TEXT NOT NULL,
        last_sent_at TEXT,
        scope_kind TEXT NOT NULL DEFAULT '',
        role_binding_key TEXT NOT NULL DEFAULT '',
        context_hash TEXT NOT NULL DEFAULT '',
        archived_at TEXT NOT NULL
    )""",
    "CREATE INDEX IF NOT EXISTS idx_arch_native_turns_ctx_at ON archived_conversation_native_turns(context_key, observed_at DESC)",
    """CREATE TABLE IF NOT EXISTS archived_conversation_native_sends (
        observation_id TEXT PRIMARY KEY,
        turn_id TEXT NOT NULL,
        sent_at TEXT NOT NULL,
        archived_at TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS archived_proactive_contacts (
        contact_id TEXT PRIMARY KEY,
        task_id TEXT NOT NULL,
        origin_key TEXT NOT NULL,
        record_json TEXT NOT NULL,
        body TEXT NOT NULL,
        payload_hash TEXT NOT NULL,
        operation_id TEXT NOT NULL,
        created_at TEXT NOT NULL,
        archived_at TEXT NOT NULL
    )""",
    "CREATE INDEX IF NOT EXISTS idx_arch_proactive_origin_at ON archived_proactive_contacts(origin_key, created_at DESC)",
    """CREATE TABLE IF NOT EXISTS archived_background_deliveries (
        delivery_id TEXT PRIMARY KEY,
        owner TEXT NOT NULL,
        origin_key TEXT NOT NULL,
        request_json TEXT NOT NULL,
        payload_hash TEXT NOT NULL,
        sender_json TEXT NOT NULL,
        task_id TEXT NOT NULL,
        state TEXT NOT NULL,
        operation_id TEXT,
        dispatched_at TEXT,
        receipt_ref TEXT,
        platform_ref TEXT,
        delivered_at TEXT,
        reason TEXT NOT NULL DEFAULT '',
        archived_at TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS archived_background_delivery_receipts (
        delivery_id TEXT NOT NULL,
        receipt_ref TEXT NOT NULL,
        receipt_json TEXT NOT NULL,
        observed_at TEXT NOT NULL,
        archived_at TEXT NOT NULL,
        PRIMARY KEY(delivery_id, receipt_ref)
    )""",
    """CREATE TABLE IF NOT EXISTS archived_sources (
        source_id TEXT NOT NULL,
        lineage_id TEXT NOT NULL,
        source_revision INTEGER NOT NULL,
        owner TEXT NOT NULL,
        installation_id TEXT NOT NULL,
        platform TEXT NOT NULL,
        scope_kind TEXT NOT NULL,
        native_scope_id TEXT NOT NULL,
        bot_id TEXT NOT NULL DEFAULT '',
        account_id TEXT NOT NULL DEFAULT '',
        conversation_id TEXT NOT NULL DEFAULT '',
        session_id TEXT NOT NULL DEFAULT '',
        issued_at TEXT NOT NULL,
        expires_at TEXT,
        recipients_json TEXT NOT NULL,
        content_hash TEXT NOT NULL,
        payload_json TEXT NOT NULL,
        state TEXT NOT NULL,
        governance_revision INTEGER NOT NULL,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        archived_at TEXT NOT NULL,
        PRIMARY KEY(source_id, lineage_id, source_revision)
    )""",
    "CREATE INDEX IF NOT EXISTS idx_arch_sources_created ON archived_sources(created_at DESC)",
)


class HistoryArchiveStore:
    """Sidecar SQLite store for archived cold conversation, proactive, delivery, and source rows."""

    BUSY_TIMEOUT_MS = 5000

    def __init__(self, data_root: str | Path, *, profile=None) -> None:
        self.root = Path(data_root)
        self.path = self.root / HISTORY_ARCHIVE_FILENAME
        self._explicit_profile = profile
        self._initialized = False

    @property
    def _profile(self):
        return self._explicit_profile or active_sqlite_tuning_profile()

    def ensure_initialized(self) -> None:
        if self._initialized and self.path.exists():
            return
        self.root.mkdir(parents=True, exist_ok=True)
        is_new = not self.path.exists()
        with self.db(enable_wal=True, set_incremental_vacuum=is_new) as db:
            for stmt in _HISTORY_ARCHIVE_STATEMENTS:
                db.execute(stmt)
        self._initialized = True

    @contextmanager
    def db(
        self,
        *,
        read_only: bool = False,
        enable_wal: bool = False,
        set_incremental_vacuum: bool = False,
    ):
        self.root.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(
            str(self.path),
            timeout=self.BUSY_TIMEOUT_MS / 1000.0,
            isolation_level=None,
        )
        connection.row_factory = sqlite3.Row
        try:
            if set_incremental_vacuum and not read_only:
                try:
                    connection.execute("PRAGMA auto_vacuum = INCREMENTAL")
                except sqlite3.Error:
                    pass
            apply_sidecar_pragmas(
                connection,
                busy_timeout_ms=self.BUSY_TIMEOUT_MS,
                enable_wal=enable_wal,
                read_only=read_only,
                profile=self._profile,
                db_path=self.path,
            )
            connection.execute("BEGIN" if read_only else "BEGIN IMMEDIATE")
            yield connection
            connection.execute("COMMIT")
        except BaseException:
            if connection.in_transaction:
                connection.execute("ROLLBACK")
            raise
        finally:
            connection.close()

    def _insert_rows(self, table: str, columns: tuple[str, ...], rows: list[tuple[Any, ...]]) -> int:
        if not rows:
            return 0
        self.ensure_initialized()
        col_sql = ", ".join(columns)
        placeholders = ", ".join("?" for _ in columns)
        sql = f"INSERT OR IGNORE INTO {table} ({col_sql}) VALUES ({placeholders})"
        with self.db() as db:
            db.executemany(sql, rows)
        return len(rows)


def _row_dict(row: Any) -> dict[str, Any]:
    return {k: row[k] for k in row.keys()}


def _text(value: Any) -> str:
    return "" if value is None else str(value)


def _proactive_contact_live_delivery_guard(alias: str) -> str:
    """Keep contacts referenced by live delivery JSON; SQLite cannot enforce this soft reference."""
    return (
        "AND NOT EXISTS (SELECT 1 FROM background_deliveries ref "
        "WHERE ref.owner = 'proactive.contact' "
        "AND json_valid(ref.request_json) "
        f"AND json_extract(ref.request_json, '$.source_ref') = +{alias}.contact_id)"
    )


def _ensure_archive_indexes(runtime: Any) -> None:
    """Ensure lightweight composite/partial archive indexes exist without opening a write lock if already present."""
    try:
        present_tables = {
            row[0]
            for row in runtime.read_all(
                "SELECT name FROM sqlite_master WHERE type = 'table' AND name IS NOT NULL", ()
            )
        }
        present_indexes = {
            row[0]
            for row in runtime.read_all(
                "SELECT name FROM sqlite_master WHERE type = 'index' AND name IS NOT NULL", ()
            )
        }
    except Exception:
        return
    needed = [
        spec
        for spec in ARCHIVE_AND_NATIVE_INDEX_SPECS
        if spec.table in present_tables and spec.name not in present_indexes
    ]
    if not needed:
        return
    try:
        with runtime.transaction() as conn:
            ensure_archive_and_native_indexes(
                conn, tables=present_tables, existing_indexes=present_indexes
            )
    except Exception as error:
        logger.debug("[CompanionV2] 归档索引按需安装跳过 error_type=%s", type(error).__name__)


def _discover_foreign_key_guards(
    runtime: Any,
    parent_table: str,
    parent_alias: str,
) -> list[str]:
    """Return indexed ``AND NOT EXISTS`` guards for every live table holding an FK to *parent_table*."""
    guards: list[str] = []
    try:
        table_rows = runtime.read_all(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name IS NOT NULL ORDER BY name",
            (),
        )
    except Exception:
        return guards
    seen_guards: set[str] = set()
    for trow in table_rows:
        child = str(trow[0] or "")
        if not child or child == parent_table or not _SQL_IDENT_RE.fullmatch(child):
            continue
        try:
            fk_rows = runtime.read_all(f'PRAGMA foreign_key_list("{child}")', ())
        except Exception:
            continue
        by_id: dict[int, list[tuple[int, str, str]]] = {}
        for fk in fk_rows:
            if str(fk[2] or "") != parent_table:
                continue
            fk_id = int(fk[0])
            seq = int(fk[1])
            from_col = str(fk[3] or "")
            to_col = str(fk[4] or "")
            if _SQL_IDENT_RE.fullmatch(from_col) and _SQL_IDENT_RE.fullmatch(to_col):
                by_id.setdefault(fk_id, []).append((seq, from_col, to_col))
        for fk_id in sorted(by_id):
            pairs = sorted(by_id[fk_id], key=lambda item: item[0])
            if not pairs:
                continue
            predicates = " AND ".join(
                f'fk_child."{from_col}" = {parent_alias}."{to_col}"'
                for _, from_col, to_col in pairs
            )
            clause = (
                f'AND NOT EXISTS (SELECT 1 FROM "{child}" fk_child WHERE {predicates})'
            )
            if clause not in seen_guards:
                seen_guards.add(clause)
                guards.append(clause)
    return guards


def _delete_row_fk_safe(
    conn: sqlite3.Connection,
    sql: str,
    params: tuple[Any, ...],
    *,
    savepoint: str = "sp_hist_arch_del",
) -> int:
    """Delete one row inside a savepoint, skipping cleanly if a concurrent FK reference appeared."""
    conn.execute(f"SAVEPOINT {savepoint}")
    try:
        cur = conn.execute(sql, params)
        deleted = max(0, int(cur.rowcount or 0))
    except sqlite3.IntegrityError:
        conn.execute(f"ROLLBACK TO SAVEPOINT {savepoint}")
        conn.execute(f"RELEASE SAVEPOINT {savepoint}")
        logger.debug("[CompanionV2] 冷归档跳过存在实时外键引用的行 sql=%s", sql[:80])
        return 0
    conn.execute(f"RELEASE SAVEPOINT {savepoint}")
    return deleted


def _archive_native_observations_and_sends(
    runtime: Any,
    store: HistoryArchiveStore,
    *,
    cutoff_iso: str,
    archived_at: str,
    batch_size: int,
) -> tuple[int, int]:
    obs_archived = 0
    sends_archived = 0
    if not table_exists(runtime, "conversation_native_observations"):
        return 0, 0
    has_turns = table_exists(runtime, "conversation_native_turns")
    has_sends = table_exists(runtime, "conversation_native_sends")

    # Fetch aged observations while protecting open turns, the newest observation per
    # context_key, and inputs still referenced by a live turn.
    open_guard = (
        "AND NOT EXISTS (SELECT 1 FROM conversation_native_turns t "
        "WHERE t.turn_id = o.turn_id AND t.generation_state IN ('prepared', 'running'))"
        if has_turns else ""
    )
    input_ref_guard = (
        "AND NOT EXISTS (SELECT 1 FROM conversation_native_turns t "
        "WHERE t.input_observation_id = o.observation_id)"
        if has_turns else ""
    )
    rows = runtime.read_all(
        f"""SELECT o.* FROM conversation_native_observations o
            WHERE o.observed_at < ?
              {open_guard}
              {input_ref_guard}
              AND EXISTS (
                  SELECT 1 FROM conversation_native_observations newer
                  WHERE newer.context_key = o.context_key
                    AND newer.observed_at >= o.observed_at
                    AND (newer.observed_at > o.observed_at OR newer.observation_id > o.observation_id)
              )
            ORDER BY o.observed_at ASC, o.observation_id ASC LIMIT ?""",
        (cutoff_iso, batch_size),
    )
    if rows:
        obs_cols = (
            "observation_id", "context_key", "memory_owner", "conversation_owner",
            "turn_id", "event_id", "kind", "delivery_state", "context_json",
            "source_json", "content_hash", "observed_at", "effective_at",
            "scope_kind", "role_binding_key", "context_hash", "archived_at",
        )
        obs_tuples = []
        obs_ids: list[str] = []
        for row in rows:
            d = _row_dict(row)
            obs_ids.append(d["observation_id"])
            obs_tuples.append((
                d["observation_id"], d["context_key"], d["memory_owner"], d["conversation_owner"],
                d["turn_id"], d["event_id"], d["kind"], d["delivery_state"], d["context_json"],
                d["source_json"], d["content_hash"], d["observed_at"],
                _text(d.get("effective_at")), _text(d.get("scope_kind")),
                _text(d.get("role_binding_key")), _text(d.get("context_hash")), archived_at,
            ))

        # Archive paired sends before deleting observations.
        send_ids: list[str] = []
        if has_sends and obs_ids:
            placeholders = ",".join("?" for _ in obs_ids)
            send_rows = runtime.read_all(
                f"SELECT observation_id, turn_id, sent_at FROM conversation_native_sends WHERE observation_id IN ({placeholders})",
                tuple(obs_ids),
            )
            if send_rows:
                send_tuples = [(r["observation_id"], r["turn_id"], r["sent_at"], archived_at) for r in send_rows]
                store._insert_rows(
                    "archived_conversation_native_sends",
                    ("observation_id", "turn_id", "sent_at", "archived_at"),
                    send_tuples,
                )
                send_ids = [r["observation_id"] for r in send_rows]

        store._insert_rows("archived_conversation_native_observations", obs_cols, obs_tuples)
        with runtime.transaction() as conn:
            o_ph = ",".join("?" for _ in obs_ids)
            obs_delete_guards = (
                "AND NOT EXISTS (SELECT 1 FROM conversation_native_turns t "
                "WHERE t.input_observation_id = conversation_native_observations.observation_id) "
                "AND NOT EXISTS (SELECT 1 FROM conversation_native_turns t "
                "WHERE t.turn_id = conversation_native_observations.turn_id "
                "AND t.generation_state IN ('prepared', 'running'))"
                if has_turns else ""
            )
            cur_o = conn.execute(
                f"""DELETE FROM conversation_native_observations
                    WHERE observation_id IN ({o_ph}) {obs_delete_guards}""",
                tuple(obs_ids),
            )
            obs_archived += max(0, cur_o.rowcount)
            if send_ids:
                s_ph = ",".join("?" for _ in send_ids)
                cur_s = conn.execute(
                    f"""DELETE FROM conversation_native_sends
                        WHERE observation_id IN ({s_ph})
                          AND NOT EXISTS (
                              SELECT 1 FROM conversation_native_observations o
                              WHERE o.observation_id = conversation_native_sends.observation_id
                          )""",
                    tuple(send_ids),
                )
                sends_archived += max(0, cur_s.rowcount)

    # Also archive orphan cold sends older than cutoff with no remaining live observation.
    if has_sends:
        orphan_sends = runtime.read_all(
            """SELECT s.observation_id, s.turn_id, s.sent_at FROM conversation_native_sends s
               WHERE s.sent_at < ?
                 AND NOT EXISTS (
                     SELECT 1 FROM conversation_native_observations o WHERE o.observation_id = s.observation_id
                 )
               ORDER BY s.sent_at ASC, s.observation_id ASC LIMIT ?""",
            (cutoff_iso, batch_size),
        )
        if orphan_sends:
            send_tuples = [(r["observation_id"], r["turn_id"], r["sent_at"], archived_at) for r in orphan_sends]
            store._insert_rows(
                "archived_conversation_native_sends",
                ("observation_id", "turn_id", "sent_at", "archived_at"),
                send_tuples,
            )
            ids = [r["observation_id"] for r in orphan_sends]
            ph = ",".join("?" for _ in ids)
            with runtime.transaction() as conn:
                cur = conn.execute(
                    f"""DELETE FROM conversation_native_sends
                        WHERE observation_id IN ({ph})
                          AND NOT EXISTS (
                              SELECT 1 FROM conversation_native_observations o
                              WHERE o.observation_id = conversation_native_sends.observation_id
                          )""",
                    tuple(ids),
                )
                sends_archived += max(0, cur.rowcount)
    return obs_archived, sends_archived


def _archive_native_turns(
    runtime: Any,
    store: HistoryArchiveStore,
    *,
    cutoff_iso: str,
    archived_at: str,
    batch_size: int,
) -> int:
    if not table_exists(runtime, "conversation_native_turns"):
        return 0
    rows = runtime.read_all(
        """SELECT t.* FROM conversation_native_turns t
           WHERE t.observed_at < ?
             AND t.generation_state NOT IN ('prepared', 'running')
             AND EXISTS (
                 SELECT 1 FROM conversation_native_turns newer
                 WHERE newer.context_key = t.context_key
                   AND newer.observed_at >= t.observed_at
                   AND (newer.observed_at > t.observed_at OR newer.turn_id > t.turn_id)
             )
           ORDER BY t.observed_at ASC LIMIT ?""",
        (cutoff_iso, batch_size),
    )
    if not rows:
        return 0
    cols = (
        "turn_id", "context_key", "context_json", "role_instruction", "input_observation_id",
        "observed_at", "generation_state", "phase_at", "last_sent_at",
        "scope_kind", "role_binding_key", "context_hash", "archived_at",
    )
    tuples = []
    turn_ids: list[str] = []
    for row in rows:
        d = _row_dict(row)
        turn_ids.append(d["turn_id"])
        tuples.append((
            d["turn_id"], d["context_key"], d["context_json"], d["role_instruction"],
            d.get("input_observation_id"), d["observed_at"], d["generation_state"],
            d["phase_at"], d.get("last_sent_at"), _text(d.get("scope_kind")),
            _text(d.get("role_binding_key")), _text(d.get("context_hash")), archived_at,
        ))
    store._insert_rows("archived_conversation_native_turns", cols, tuples)
    ph = ",".join("?" for _ in turn_ids)
    with runtime.transaction() as conn:
        cur = conn.execute(
            f"DELETE FROM conversation_native_turns WHERE turn_id IN ({ph}) AND generation_state NOT IN ('prepared', 'running')",
            tuple(turn_ids),
        )
        return max(0, cur.rowcount)


def _archive_proactive_contacts(
    runtime: Any,
    store: HistoryArchiveStore,
    *,
    cutoff_iso: str,
    archived_at: str,
    batch_size: int,
) -> int:
    if not table_exists(runtime, "proactive_contacts"):
        return 0
    delivery_guard = (
        _proactive_contact_live_delivery_guard("c")
        if table_exists(runtime, "background_deliveries") else ""
    )
    rows = runtime.read_all(
        f"""SELECT c.* FROM proactive_contacts c
           WHERE c.created_at < ?
             AND COALESCE(json_extract(c.record_json, '$.decision'), '') != 'judge_pending'
             {delivery_guard}
             AND EXISTS (
                 SELECT 1 FROM proactive_contacts newer
                 WHERE newer.origin_key = c.origin_key
                   AND newer.created_at >= c.created_at
                   AND (newer.created_at > c.created_at OR newer.contact_id > c.contact_id)
             )
           ORDER BY c.created_at ASC, c.contact_id ASC LIMIT ?""",
        (cutoff_iso, batch_size),
    )
    if not rows:
        return 0
    cols = (
        "contact_id", "task_id", "origin_key", "record_json", "body",
        "payload_hash", "operation_id", "created_at", "archived_at",
    )
    tuples = [
        (r["contact_id"], _text(r["task_id"]), r["origin_key"], r["record_json"], _text(r["body"]),
         _text(r["payload_hash"]), _text(r["operation_id"]), r["created_at"], archived_at)
        for r in rows
    ]
    ids = [r["contact_id"] for r in rows]
    store._insert_rows("archived_proactive_contacts", cols, tuples)
    ph = ",".join("?" for _ in ids)
    with runtime.transaction() as conn:
        cur = conn.execute(
            f"DELETE FROM proactive_contacts AS c WHERE c.contact_id IN ({ph}) {delivery_guard}",
            tuple(ids),
        )
        return max(0, cur.rowcount)


def _archive_background_deliveries(
    runtime: Any,
    store: HistoryArchiveStore,
    *,
    cutoff_iso: str,
    archived_at: str,
    batch_size: int,
) -> int:
    if not table_exists(runtime, "background_deliveries"):
        return 0
    has_agenda = table_exists(runtime, "agenda_dispatches")
    has_receipts = table_exists(runtime, "background_delivery_receipts")
    agenda_guard = (
        "AND NOT EXISTS (SELECT 1 FROM agenda_dispatches a WHERE a.delivery_id = d.delivery_id)"
        if has_agenda else ""
    )
    rows = runtime.read_all(
        f"""SELECT d.* FROM background_deliveries d
            WHERE d.state IN ('delivered', 'failed', 'cancelled')
              AND COALESCE(d.delivered_at, d.dispatched_at, '') > ''
              AND COALESCE(d.delivered_at, d.dispatched_at, '') < ?
              {agenda_guard}
            ORDER BY COALESCE(d.delivered_at, d.dispatched_at, '') ASC LIMIT ?""",
        (cutoff_iso, batch_size),
    )
    if not rows:
        return 0
    ids = [r["delivery_id"] for r in rows]
    ph = ",".join("?" for _ in ids)

    # Archive child receipts first to satisfy FK constraints cleanly.
    if has_receipts:
        receipt_rows = runtime.read_all(
            f"SELECT delivery_id, receipt_ref, receipt_json, observed_at FROM background_delivery_receipts WHERE delivery_id IN ({ph})",
            tuple(ids),
        )
        if receipt_rows:
            store._insert_rows(
                "archived_background_delivery_receipts",
                ("delivery_id", "receipt_ref", "receipt_json", "observed_at", "archived_at"),
                [(r["delivery_id"], r["receipt_ref"], r["receipt_json"], r["observed_at"], archived_at) for r in receipt_rows],
            )

    cols = (
        "delivery_id", "owner", "origin_key", "request_json", "payload_hash",
        "sender_json", "task_id", "state", "operation_id", "dispatched_at",
        "receipt_ref", "platform_ref", "delivered_at", "reason", "archived_at",
    )
    tuples = [
        (r["delivery_id"], r["owner"], r["origin_key"], r["request_json"], r["payload_hash"],
         r["sender_json"], r["task_id"], r["state"], r["operation_id"], r["dispatched_at"],
         r["receipt_ref"], r["platform_ref"], r["delivered_at"], _text(r["reason"]), archived_at)
        for r in rows
    ]
    store._insert_rows("archived_background_deliveries", cols, tuples)
    deleted = 0
    with runtime.transaction() as conn:
        for delivery_id in ids:
            conn.execute("SAVEPOINT sp_hist_arch_deliv")
            try:
                if has_receipts:
                    conn.execute(
                        "DELETE FROM background_delivery_receipts WHERE delivery_id = ?",
                        (delivery_id,),
                    )
                cur = conn.execute(
                    "DELETE FROM background_deliveries WHERE delivery_id = ?",
                    (delivery_id,),
                )
                deleted += max(0, int(cur.rowcount or 0))
                conn.execute("RELEASE SAVEPOINT sp_hist_arch_deliv")
            except sqlite3.IntegrityError:
                conn.execute("ROLLBACK TO SAVEPOINT sp_hist_arch_deliv")
                conn.execute("RELEASE SAVEPOINT sp_hist_arch_deliv")
                logger.debug(
                    "[CompanionV2] 冷归档跳过存在外键引用的投递记录 delivery_id=%s",
                    delivery_id,
                )
    return deleted


def _archive_cold_sources(
    runtime: Any,
    store: HistoryArchiveStore,
    *,
    cutoff_iso: str,
    archived_at: str,
    batch_size: int,
) -> int:
    if not table_exists(runtime, "sources"):
        return 0
    has_obs = table_exists(runtime, "conversation_native_observations")
    # Dynamically guard EVERY child table holding a SQLite FOREIGN KEY to ``sources``
    # (evidence, screen_captures, source_dependencies, conversation_*_payloads, etc.).
    guards = _discover_foreign_key_guards(runtime, "sources", "s")
    if not guards and table_exists(runtime, "evidence"):
        guards.append(
            "AND NOT EXISTS (SELECT 1 FROM evidence e "
            "WHERE e.source_id = s.source_id AND e.source_lineage_id = s.lineage_id "
            "AND e.source_revision = s.source_revision)"
        )
    if has_obs:
        # Unary ``+`` removes TEXT column affinity from s.source_id so SQLite seeks
        # the expression index ``conversation_native_source_idx`` instead of scanning it.
        guards.append(
            "AND NOT EXISTS (SELECT 1 FROM conversation_native_observations o "
            "WHERE json_extract(o.source_json, '$.source_id') = +s.source_id)"
        )
    guard_sql = " ".join(guards)
    rows = runtime.read_all(
        f"""SELECT s.* FROM sources s
            WHERE s.created_at < ?
              {guard_sql}
            ORDER BY s.created_at ASC, s.source_id ASC, s.lineage_id ASC, s.source_revision ASC LIMIT ?""",
        (cutoff_iso, batch_size),
    )
    if not rows:
        return 0
    cols = (
        "source_id", "lineage_id", "source_revision", "owner", "installation_id",
        "platform", "scope_kind", "native_scope_id", "bot_id", "account_id",
        "conversation_id", "session_id", "issued_at", "expires_at",
        "recipients_json", "content_hash", "payload_json", "state",
        "governance_revision", "created_at", "updated_at", "archived_at",
    )
    tuples = []
    for r in rows:
        d = _row_dict(r)
        tuples.append((
            d["source_id"], d["lineage_id"], d["source_revision"], d["owner"], d["installation_id"],
            d["platform"], d["scope_kind"], d["native_scope_id"],
            _text(d.get("bot_id")), _text(d.get("account_id")),
            _text(d.get("conversation_id")), _text(d.get("session_id")),
            d["issued_at"], d.get("expires_at"), d["recipients_json"], d["content_hash"],
            d["payload_json"], d["state"], d["governance_revision"], d["created_at"],
            d["updated_at"], archived_at,
        ))
    store._insert_rows("archived_sources", cols, tuples)
    deleted = 0
    with runtime.transaction() as conn:
        for r in rows:
            deleted += _delete_row_fk_safe(
                conn,
                "DELETE FROM sources WHERE source_id = ? AND lineage_id = ? AND source_revision = ?",
                (r["source_id"], r["lineage_id"], r["source_revision"]),
            )
    return deleted


def archive_cold_history(
    runtime: Any,
    *,
    ttl_days: int = DEFAULT_HISTORY_ARCHIVE_DAYS,
    now: datetime | None = None,
    batch_size: int = DEFAULT_ARCHIVE_BATCH_SIZE,
    data_root: str | Path | None = None,
) -> dict[str, Any]:
    """Archive aged (>ttl_days) rows across the 6 hot tables into ``history-archive.sqlite3``."""
    _ensure_archive_indexes(runtime)
    effective_days = max(1, int(ttl_days))
    effective_batch = max(1, int(batch_size))
    current_now = now if isinstance(now, datetime) else datetime.now(timezone.utc)
    if current_now.tzinfo is None:
        current_now = current_now.replace(tzinfo=timezone.utc)
    cutoff_iso = stamp(current_now - timedelta(days=effective_days))
    archived_at = stamp(current_now)
    root = Path(data_root) if data_root is not None else Path(runtime.data_root)
    store = HistoryArchiveStore(root)

    # Archive turns before their dependent observations so a live turn can never
    # keep an input_observation_id that was already removed from the hot store.
    turns_archived = _archive_native_turns(
        runtime, store, cutoff_iso=cutoff_iso, archived_at=archived_at, batch_size=effective_batch,
    )
    obs_archived, sends_archived = _archive_native_observations_and_sends(
        runtime, store, cutoff_iso=cutoff_iso, archived_at=archived_at, batch_size=effective_batch,
    )
    deliveries_archived = _archive_background_deliveries(
        runtime, store, cutoff_iso=cutoff_iso, archived_at=archived_at, batch_size=effective_batch,
    )
    proactive_archived = _archive_proactive_contacts(
        runtime, store, cutoff_iso=cutoff_iso, archived_at=archived_at, batch_size=effective_batch,
    )
    sources_archived = _archive_cold_sources(
        runtime, store, cutoff_iso=cutoff_iso, archived_at=archived_at, batch_size=effective_batch,
    )
    total = (
        obs_archived + sends_archived + turns_archived
        + proactive_archived + deliveries_archived + sources_archived
    )
    return {
        "archive_path": str(store.path),
        "ttl_days": effective_days,
        "cutoff": cutoff_iso,
        "observations_archived": obs_archived,
        "sends_archived": sends_archived,
        "turns_archived": turns_archived,
        "proactive_contacts_archived": proactive_archived,
        "background_deliveries_archived": deliveries_archived,
        "sources_archived": sources_archived,
        "total_archived": total,
    }
