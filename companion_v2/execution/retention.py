"""Foreign-key-safe terminal task retention and capacity diagnostics.

Keeps ``execution_tasks`` bounded as a ring buffer of terminal history without
ever deleting active work, held execution slots, unconfirmed model budget
reservations, unresolved deliveries, pending persona judgements, or asset-backed
album index rows. Child tables are discovered dynamically from SQLite
``PRAGMA foreign_key_list`` so future schema additions are handled automatically.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from logging import getLogger
import os
import sqlite3
from typing import Iterable, Mapping

from companion_v2.foundation.refs import normalize_utc
from companion_v2.model_gateway.models import RELEASE_RECEIPT_PREFIX

from .models import SupervisorLimits, TERMINAL, stamp


logger = getLogger(__name__)

ROOT_TABLE = "execution_tasks"
TERMINAL_STATES = tuple(sorted(TERMINAL))
ACTIVE_STATES = ("created", "admitted", "running", "retry_scheduled", "cancelling")

DEFAULT_RETENTION_DAYS = 30
RECENT_BILLING_PROTECT_HOURS = 48
PERIODIC_HIGH_WATER_RATIO = 0.85
PERIODIC_LOW_WATER_RATIO = 0.60
SUBMIT_EVICT_RATIO = 0.05
SUBMIT_EVICT_MAX_BATCH = 256
UTILIZATION_WARNING_RATIO = 0.80
UTILIZATION_WARNING_INTERVAL_SECONDS = 900.0

_SQL_IN_CHUNK_SIZE = 400
_GRAPH_CACHE_MAX = 32

_PROTECTED_DELIVERY_STATES = ("pending", "dispatched", "accepted", "unknown")
_PROTECTED_ASSET_KINDS = ("qzone.life_image", "role.daily_outfit", "content.work.cover")
_PROTECTED_IMAGE_ACTIONS = ("image.generate", "image.edit", "image.mask_edit")
_CORE_TOOL_PREFIX = "astrbot.core-tool."
_CORE_TOOL_PREFIX_END = _CORE_TOOL_PREFIX[:-1] + chr(ord(_CORE_TOOL_PREFIX[-1]) + 1)

_TERMINAL_SQL_LIST = ", ".join(f"'{state}'" for state in TERMINAL_STATES)
_ACTIVE_SQL_LIST = ", ".join(f"'{state}'" for state in ACTIVE_STATES)
_TERMINAL_PARTIAL_PREDICATE = f"(state IN ({_TERMINAL_SQL_LIST})) = 1"

RETENTION_INDEX_STATEMENTS = (
    (
        "idx_execution_tasks_state_created",
        "CREATE INDEX IF NOT EXISTS idx_execution_tasks_state_created "
        "ON execution_tasks(state, created_at, task_id)",
    ),
    (
        "idx_execution_tasks_terminal_created",
        "CREATE INDEX IF NOT EXISTS idx_execution_tasks_terminal_created "
        "ON execution_tasks(created_at, task_id) "
        f"WHERE {_TERMINAL_PARTIAL_PREDICATE}",
    ),
)


@dataclass(frozen=True)
class ForeignKeyEdge:
    """One foreign-key constraint from ``table`` to ``ref_table``."""

    table: str
    from_cols: tuple[str, ...]
    ref_table: str
    to_cols: tuple[str, ...]


@dataclass(frozen=True)
class RetentionGraph:
    """Schema-derived deletion topology rooted at ``execution_tasks``."""

    all_tables: frozenset[str]
    closure_tables: frozenset[str]
    top_down_order: tuple[str, ...]
    bottom_up_order: tuple[str, ...]
    edges_by_table: Mapping[str, tuple[ForeignKeyEdge, ...]]
    referenced_key_cols: Mapping[str, tuple[tuple[str, ...], ...]]


@dataclass(frozen=True)
class PruneReport:
    """Measured counts from one terminal-task retention pass."""

    tasks_deleted: int = 0
    child_rows_deleted: int = 0
    remaining_total: int = 0
    remaining_active: int = 0
    remaining_terminal: int = 0
    protected_skipped: int = 0
    by_table: tuple[tuple[str, int], ...] = ()

    def as_dict(self) -> dict:
        return {
            "tasks_deleted": self.tasks_deleted,
            "child_rows_deleted": self.child_rows_deleted,
            "remaining_total": self.remaining_total,
            "remaining_active": self.remaining_active,
            "remaining_terminal": self.remaining_terminal,
            "protected_skipped": self.protected_skipped,
            "by_table": dict(self.by_table),
        }


_GRAPH_CACHE: dict[tuple[str, int, int], RetentionGraph] = {}


def _quote_ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _connection_cache_key(connection: sqlite3.Connection) -> tuple[str, int, int] | None:
    db_path = ""
    for row in connection.execute("PRAGMA database_list").fetchall():
        if row[1] == "main":
            db_path = str(row[2] or "")
            break
    if not db_path:
        return None
    schema_version = int(connection.execute("PRAGMA schema_version").fetchone()[0])
    try:
        inode = int(os.stat(db_path).st_ino)
    except OSError:
        inode = 0
    return (db_path, inode, schema_version)


def ensure_retention_indexes(connection: sqlite3.Connection) -> bool:
    """Idempotently create covering indexes that make active counts and FIFO pruning O(log N)."""
    existing = {
        row[0]
        for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'index' AND tbl_name = ?",
            (ROOT_TABLE,),
        ).fetchall()
    }
    created = False
    for name, statement in RETENTION_INDEX_STATEMENTS:
        if name not in existing:
            connection.execute(statement)
            created = True
    return created


def discover_retention_graph(connection: sqlite3.Connection) -> RetentionGraph:
    """Inspect ``PRAGMA foreign_key_list`` and topologically sort all tables referencing ``execution_tasks``."""
    cache_key = _connection_cache_key(connection)
    cached = _GRAPH_CACHE.get(cache_key) if cache_key is not None else None
    if cached is not None:
        return cached

    all_tables = frozenset(
        row[0]
        for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
        ).fetchall()
    )
    if ROOT_TABLE not in all_tables:
        graph = RetentionGraph(
            all_tables=all_tables,
            closure_tables=frozenset(),
            top_down_order=(),
            bottom_up_order=(),
            edges_by_table={},
            referenced_key_cols={},
        )
        return graph

    raw_edges: dict[str, list[ForeignKeyEdge]] = {}
    for table in sorted(all_tables):
        fk_rows = connection.execute(f"PRAGMA foreign_key_list({_quote_ident(table)})").fetchall()
        if not fk_rows:
            continue
        grouped: dict[int, list[tuple[int, str, str, str]]] = {}
        for fk in fk_rows:
            fk_id = int(fk[0])
            seq = int(fk[1])
            ref_table = str(fk[2])
            from_col = str(fk[3])
            to_col = "" if fk[4] is None else str(fk[4])
            grouped.setdefault(fk_id, []).append((seq, ref_table, from_col, to_col))
        table_edges: list[ForeignKeyEdge] = []
        for fk_id in sorted(grouped):
            items = sorted(grouped[fk_id], key=lambda item: item[0])
            ref_table = items[0][1]
            from_cols = tuple(item[2] for item in items)
            to_cols = tuple(item[3] for item in items)
            if not to_cols or any(not col for col in to_cols):
                pk_cols = tuple(
                    str(col_row[1])
                    for col_row in sorted(
                        (r for r in connection.execute(f"PRAGMA table_info({_quote_ident(ref_table)})").fetchall() if r[5] > 0),
                        key=lambda r: r[5],
                    )
                )
                to_cols = pk_cols[: len(from_cols)]
            table_edges.append(ForeignKeyEdge(table, from_cols, ref_table, to_cols))
        if table_edges:
            raw_edges[table] = table_edges

    # Compute transitive closure of tables that reference execution_tasks (directly or indirectly).
    closure = {ROOT_TABLE}
    changed = True
    while changed:
        changed = False
        for table, edges in raw_edges.items():
            if table in closure:
                continue
            if any(edge.ref_table in closure for edge in edges):
                closure.add(table)
                changed = True

    closure_edges: dict[str, tuple[ForeignKeyEdge, ...]] = {}
    referenced_cols_map: dict[str, set[tuple[str, ...]]] = {ROOT_TABLE: {("task_id",)}}
    children_of: dict[str, set[str]] = {table: set() for table in closure}
    parent_count: dict[str, int] = {table: 0 for table in closure}

    for table in sorted(closure):
        internal_edges = tuple(
            edge for edge in raw_edges.get(table, ()) if edge.ref_table in closure
        )
        closure_edges[table] = internal_edges
        parents = {edge.ref_table for edge in internal_edges if edge.ref_table != table}
        parent_count[table] = len(parents)
        for parent in parents:
            children_of[parent].add(table)
        for edge in internal_edges:
            referenced_cols_map.setdefault(edge.ref_table, set()).add(edge.to_cols)

    # Kahn topological sort from parents to children (top-down).
    ready = deque(sorted(table for table, deg in parent_count.items() if deg == 0))
    top_down: list[str] = []
    while ready:
        current = ready.popleft()
        top_down.append(current)
        for child in sorted(children_of[current]):
            parent_count[child] -= 1
            if parent_count[child] == 0:
                ready.append(child)
    if len(top_down) != len(closure):
        remaining = sorted(closure - set(top_down))
        top_down.extend(remaining)

    graph = RetentionGraph(
        all_tables=all_tables,
        closure_tables=frozenset(closure),
        top_down_order=tuple(top_down),
        bottom_up_order=tuple(reversed(top_down)),
        edges_by_table=closure_edges,
        referenced_key_cols={
            table: tuple(sorted(cols))
            for table, cols in referenced_cols_map.items()
        },
    )
    if cache_key is not None:
        if len(_GRAPH_CACHE) >= _GRAPH_CACHE_MAX:
            _GRAPH_CACHE.pop(next(iter(_GRAPH_CACHE)))
        _GRAPH_CACHE[cache_key] = graph
    return graph


def _chunked(values: list[tuple], chunk_size: int) -> Iterable[list[tuple]]:
    for start in range(0, len(values), chunk_size):
        yield values[start : start + chunk_size]


def _where_clause_for_keys(cols: tuple[str, ...], key_chunk: list[tuple]) -> tuple[str, list]:
    if len(cols) == 1:
        quoted = _quote_ident(cols[0])
        placeholders = ", ".join("?" for _ in key_chunk)
        params = [item[0] for item in key_chunk]
        return f"{quoted} IN ({placeholders})", params
    quoted_tuple = "(" + ", ".join(_quote_ident(col) for col in cols) + ")"
    row_expr = "(" + ", ".join("?" for _ in cols) + ")"
    values_sql = ", ".join(row_expr for _ in key_chunk)
    params = [val for item in key_chunk for val in item]
    return f"{quoted_tuple} IN (VALUES {values_sql})", params


def _collect_soft_protected_task_ids(
    connection: sqlite3.Connection,
    all_tables: frozenset[str],
    *,
    protect_asset_tasks: bool,
) -> set[str]:
    """Collect task IDs still needed by active business rows or asset-backed album indexes."""
    protected: set[str] = set()
    state_placeholders = ", ".join("?" for _ in _PROTECTED_DELIVERY_STATES)

    if "background_deliveries" in all_tables:
        for row in connection.execute(
            f"SELECT DISTINCT task_id FROM background_deliveries WHERE state IN ({state_placeholders})",
            _PROTECTED_DELIVERY_STATES,
        ).fetchall():
            if row[0]:
                protected.add(row[0])

    if "conversation_parts" in all_tables:
        for row in connection.execute(
            f"SELECT DISTINCT task_id FROM conversation_parts WHERE state IN ({state_placeholders})",
            _PROTECTED_DELIVERY_STATES,
        ).fetchall():
            if row[0]:
                protected.add(row[0])

    if "proactive_contacts" in all_tables:
        for row in connection.execute(
            """SELECT task_id, json_extract(record_json, '$.judge.task_id')
               FROM proactive_contacts
               WHERE json_valid(record_json)
                 AND json_extract(record_json, '$.decision') = 'judge_pending'"""
        ).fetchall():
            if row[0]:
                protected.add(row[0])
            if row[1]:
                protected.add(row[1])

    if protect_asset_tasks and "runtime_metadata" in all_tables:
        for row in connection.execute(
            """SELECT CASE WHEN json_valid(value) THEN json_extract(value, '$.task_id') END
               FROM runtime_metadata
               WHERE key >= ? AND key < ?""",
            (_CORE_TOOL_PREFIX, _CORE_TOOL_PREFIX_END),
        ).fetchall():
            if isinstance(row[0], str) and row[0]:
                protected.add(row[0])

    return protected


def _select_prunable_candidates(
    connection: sqlite3.Connection,
    all_tables: frozenset[str],
    *,
    limit: int,
    created_before: str | None,
    reservation_protect_after: str | None,
    protected_ids: set[str],
    protect_asset_tasks: bool,
) -> tuple[list[str], int]:
    """Return oldest prunable terminal task IDs (up to ``limit``) and count of protected hits skipped."""
    if limit <= 0:
        return [], 0

    predicates = [f"(t.state IN ({_TERMINAL_SQL_LIST})) = 1"]
    params: list = []

    if created_before is not None:
        predicates.append("t.created_at < ?")
        params.append(created_before)

    if "execution_attempts" in all_tables:
        predicates.append(
            "NOT EXISTS (SELECT 1 FROM execution_attempts a "
            "WHERE a.task_id = t.task_id AND a.slot_held = 1)"
        )

    if "model_calls" in all_tables:
        if reservation_protect_after is not None:
            predicates.append(
                "NOT EXISTS (SELECT 1 FROM model_calls c "
                "WHERE c.task_id = t.task_id AND c.actual_tokens IS NULL "
                "AND COALESCE(c.receipt_ref, '') NOT LIKE ? "
                "AND (c.state IN ('reserved', 'dispatched') OR t.created_at >= ?))"
            )
            params.extend((RELEASE_RECEIPT_PREFIX + "%", reservation_protect_after))
        else:
            predicates.append(
                "NOT EXISTS (SELECT 1 FROM model_calls c "
                "WHERE c.task_id = t.task_id AND c.actual_tokens IS NULL "
                "AND COALESCE(c.receipt_ref, '') NOT LIKE ? "
                "AND c.state IN ('reserved', 'dispatched'))"
            )
            params.append(RELEASE_RECEIPT_PREFIX + "%")

    if protect_asset_tasks:
        kind_list = ", ".join("?" for _ in _PROTECTED_ASSET_KINDS)
        predicates.append(f"NOT (t.state = 'succeeded' AND t.kind IN ({kind_list}))")
        params.extend(_PROTECTED_ASSET_KINDS)
        if "extension_tool_invocations" in all_tables:
            action_list = ", ".join("?" for _ in _PROTECTED_IMAGE_ACTIONS)
            predicates.append(
                "NOT EXISTS (SELECT 1 FROM extension_tool_invocations i "
                f"WHERE i.parent_task_id = t.task_id AND i.state = 'succeeded' AND i.action IN ({action_list}))"
            )
            params.extend(_PROTECTED_IMAGE_ACTIONS)

    where_sql = " AND ".join(predicates)
    selected: list[str] = []
    skipped = 0
    cursor_created = ""
    cursor_task_id = ""

    # Page cleanly past any soft-protected IDs so we still gather up to ``limit`` prunable rows.
    while len(selected) < limit:
        remaining = limit - len(selected)
        page_limit = min(max(remaining + len(protected_ids), remaining * 2, 64), 2000)
        page_params = list(params)
        cursor_clause = ""
        if cursor_created or cursor_task_id:
            cursor_clause = " AND (t.created_at, t.task_id) > (?, ?)"
            page_params.extend((cursor_created, cursor_task_id))
        page_params.append(page_limit)
        rows = connection.execute(
            f"""SELECT t.task_id, t.created_at
                FROM execution_tasks t
                WHERE {where_sql}{cursor_clause}
                ORDER BY t.created_at ASC, t.task_id ASC
                LIMIT ?""",
            tuple(page_params),
        ).fetchall()
        if not rows:
            break
        for row in rows:
            task_id = row[0]
            cursor_task_id = task_id
            cursor_created = row[1]
            if task_id in protected_ids:
                skipped += 1
                continue
            selected.append(task_id)
            if len(selected) >= limit:
                break
        if len(rows) < page_limit:
            break

    return selected, skipped


def _delete_task_batch_fk_safe(
    connection: sqlite3.Connection,
    graph: RetentionGraph,
    task_ids: list[str],
    deleted_counts: dict[str, int],
) -> None:
    """Delete one batch of tasks and all transitive FK descendants in topological bottom-up order."""
    if not task_ids:
        return

    # 1. Top-down key propagation: for every parent table referenced inside the closure,
    #    collect the exact key tuples of rows that belong to this doomed task batch.
    doomed_keys: dict[tuple[str, tuple[str, ...]], set[tuple]] = {
        (ROOT_TABLE, ("task_id",)): {(task_id,) for task_id in task_ids},
    }

    for table in graph.top_down_order:
        if table == ROOT_TABLE:
            continue
        needed_key_tuples = graph.referenced_key_cols.get(table, ())
        if not needed_key_tuples:
            continue
        edges = graph.edges_by_table.get(table, ())
        if not edges:
            continue
        quoted_table = _quote_ident(table)
        for key_cols in needed_key_tuples:
            collected: set[tuple] = doomed_keys.setdefault((table, key_cols), set())
            select_cols = ", ".join(_quote_ident(col) for col in key_cols)
            for edge in edges:
                parent_keys = doomed_keys.get((edge.ref_table, edge.to_cols))
                if not parent_keys:
                    continue
                chunk_size = max(1, _SQL_IN_CHUNK_SIZE // len(edge.from_cols))
                sorted_parent = sorted(parent_keys)
                for key_chunk in _chunked(sorted_parent, chunk_size):
                    where_sql, params = _where_clause_for_keys(edge.from_cols, key_chunk)
                    rows = connection.execute(
                        f"SELECT DISTINCT {select_cols} FROM {quoted_table} WHERE {where_sql}",
                        tuple(params),
                    ).fetchall()
                    for row in rows:
                        key_tuple = tuple(row)
                        if all(value is not None for value in key_tuple):
                            collected.add(key_tuple)

            # Support self-referencing tables if a future schema ever introduces one.
            self_edges = [edge for edge in edges if edge.ref_table == table and edge.to_cols == key_cols]
            if self_edges and collected:
                frontier = set(collected)
                while frontier:
                    next_frontier: set[tuple] = set()
                    for edge in self_edges:
                        chunk_size = max(1, _SQL_IN_CHUNK_SIZE // len(edge.from_cols))
                        for key_chunk in _chunked(sorted(frontier), chunk_size):
                            where_sql, params = _where_clause_for_keys(edge.from_cols, key_chunk)
                            rows = connection.execute(
                                f"SELECT DISTINCT {select_cols} FROM {quoted_table} WHERE {where_sql}",
                                tuple(params),
                            ).fetchall()
                            for row in rows:
                                key_tuple = tuple(row)
                                if all(value is not None for value in key_tuple) and key_tuple not in collected:
                                    collected.add(key_tuple)
                                    next_frontier.add(key_tuple)
                    frontier = next_frontier

    # 2. Bottom-up deletion: delete every leaf/child before its referenced parent,
    #    running one indexed DELETE per FK edge so multi-FK tables (such as model_rounds
    #    referencing call_id, attempt_id, and task_id) never leave dangling rows.
    for table in graph.bottom_up_order:
        quoted_table = _quote_ident(table)
        if table == ROOT_TABLE:
            root_keys = sorted(doomed_keys[(ROOT_TABLE, ("task_id",))])
            removed = 0
            for key_chunk in _chunked(root_keys, _SQL_IN_CHUNK_SIZE):
                where_sql, params = _where_clause_for_keys(("task_id",), key_chunk)
                cursor = connection.execute(
                    f"DELETE FROM {quoted_table} WHERE {where_sql}",
                    tuple(params),
                )
                removed += max(0, cursor.rowcount)
            if removed:
                deleted_counts[table] = deleted_counts.get(table, 0) + removed
            continue

        removed = 0
        edges = graph.edges_by_table.get(table, ())
        self_edges = tuple(edge for edge in edges if edge.ref_table == table)
        if self_edges:
            leaf_guards = []
            for s_edge in self_edges:
                join_pred = " AND ".join(
                    f"_c.{_quote_ident(fc)} = {quoted_table}.{_quote_ident(tc)}"
                    for fc, tc in zip(s_edge.from_cols, s_edge.to_cols)
                )
                leaf_guards.append(f"NOT EXISTS (SELECT 1 FROM {quoted_table} _c WHERE {join_pred})")
            leaf_guard_sql = " AND ".join(leaf_guards)
            while True:
                pass_removed = 0
                for edge in edges:
                    parent_keys = doomed_keys.get((edge.ref_table, edge.to_cols))
                    if not parent_keys:
                        continue
                    chunk_size = max(1, _SQL_IN_CHUNK_SIZE // len(edge.from_cols))
                    for key_chunk in _chunked(sorted(parent_keys), chunk_size):
                        where_sql, params = _where_clause_for_keys(edge.from_cols, key_chunk)
                        cursor = connection.execute(
                            f"DELETE FROM {quoted_table} WHERE ({where_sql}) AND {leaf_guard_sql}",
                            tuple(params),
                        )
                        pass_removed += max(0, cursor.rowcount)
                removed += pass_removed
                if pass_removed == 0:
                    break
        else:
            for edge in edges:
                parent_keys = doomed_keys.get((edge.ref_table, edge.to_cols))
                if not parent_keys:
                    continue
                chunk_size = max(1, _SQL_IN_CHUNK_SIZE // len(edge.from_cols))
                for key_chunk in _chunked(sorted(parent_keys), chunk_size):
                    where_sql, params = _where_clause_for_keys(edge.from_cols, key_chunk)
                    cursor = connection.execute(
                        f"DELETE FROM {quoted_table} WHERE {where_sql}",
                        tuple(params),
                    )
                    removed += max(0, cursor.rowcount)
        if removed:
            deleted_counts[table] = deleted_counts.get(table, 0) + removed


def task_storage_stats(
    connection: sqlite3.Connection,
    *,
    limits: SupervisorLimits,
) -> dict:
    """Return indexed storage utilization counts for ``execution_tasks``."""
    total = int(connection.execute("SELECT COUNT(*) FROM execution_tasks").fetchone()[0])
    active = int(
        connection.execute(
            f"SELECT COUNT(*) FROM execution_tasks WHERE state IN ({_ACTIVE_SQL_LIST})"
        ).fetchone()[0]
    )
    terminal = max(0, total - active)
    lane_rows = connection.execute(
        f"""SELECT lane, COUNT(*) FROM execution_tasks
            WHERE state IN ({_ACTIVE_SQL_LIST})
            GROUP BY lane"""
    ).fetchall()
    queued_by_lane = {str(row[0]): int(row[1]) for row in lane_rows}
    retained_limit = max(1, int(limits.retained_tasks))
    return {
        "total": total,
        "active": active,
        "terminal": terminal,
        "retained_tasks": int(limits.retained_tasks),
        "queued_per_lane": int(limits.queued_per_lane),
        "queued_by_lane": queued_by_lane,
        "utilization": total / retained_limit,
        "active_utilization": active / retained_limit,
    }


def prune_terminal_tasks_in_transaction(
    connection: sqlite3.Connection,
    *,
    now: datetime | None = None,
    retention_days: int | None = None,
    max_total: int | None = None,
    high_water_total: int | None = None,
    low_water_total: int | None = None,
    max_delete: int | None = None,
    recent_protect_hours: int = RECENT_BILLING_PROTECT_HOURS,
    emergency_evict: bool = False,
    protect_asset_tasks: bool = True,
) -> PruneReport:
    """Prune oldest terminal tasks inside an active SQLite transaction.

    Supports two composable criteria:
    1. Age-based retention: delete terminal rows older than ``retention_days``.
    2. Capacity watermark eviction: when total rows exceed ``high_water_total``
       (or ``max_total``), evict oldest terminal rows down to ``low_water_total``
       (or ``max_total``).

    Routine passes protect the recent billing window (``recent_protect_hours``)
    so daily model/contact/image quotas remain exact. When ``emergency_evict`` is
    True and capacity is still above target after exhausting older rows, older
    recent terminal rows that have no active slot, reservation, delivery, or
    asset-index reference may be evicted as a last resort so submission never
    bricks.
    """
    now_utc = normalize_utc(now or datetime.now(timezone.utc), field="task retention clock")
    graph = discover_retention_graph(connection)
    if ROOT_TABLE not in graph.closure_tables:
        return PruneReport()

    total_before = int(connection.execute("SELECT COUNT(*) FROM execution_tasks").fetchone()[0])
    target_delete = 0

    # Determine capacity-driven target count.
    effective_target_total: int | None = None
    if max_total is not None and total_before > max_total:
        effective_target_total = max(0, int(max_total))
    if high_water_total is not None and total_before >= high_water_total:
        low_target = int(low_water_total) if low_water_total is not None else max(0, int(high_water_total) - 1)
        low_target = max(0, low_target)
        effective_target_total = (
            low_target if effective_target_total is None else min(effective_target_total, low_target)
        )

    capacity_needed = max(0, total_before - effective_target_total) if effective_target_total is not None else 0
    if max_delete is not None:
        max_delete = max(0, int(max_delete))

    protected_ids = _collect_soft_protected_task_ids(
        connection, graph.all_tables, protect_asset_tasks=protect_asset_tasks
    )
    deleted_counts: dict[str, int] = {}
    deleted_task_ids: set[str] = set()
    protected_skipped = 0

    recent_cutoff_iso = (
        stamp(now_utc - timedelta(hours=max(0, int(recent_protect_hours))))
        if recent_protect_hours and recent_protect_hours > 0
        else None
    )

    def _run_phase(limit_count: int, cutoff_iso: str | None) -> int:
        nonlocal protected_skipped
        if limit_count <= 0:
            return 0
        if max_delete is not None:
            remaining_budget = max_delete - len(deleted_task_ids)
            if remaining_budget <= 0:
                return 0
            limit_count = min(limit_count, remaining_budget)
        candidates, skipped = _select_prunable_candidates(
            connection,
            graph.all_tables,
            limit=limit_count,
            created_before=cutoff_iso,
            reservation_protect_after=recent_cutoff_iso,
            protected_ids=protected_ids | deleted_task_ids,
            protect_asset_tasks=protect_asset_tasks,
        )
        protected_skipped += skipped
        if not candidates:
            return 0
        for batch in _chunked([(tid,) for tid in candidates], _SQL_IN_CHUNK_SIZE):
            batch_ids = [item[0] for item in batch]
            _delete_task_batch_fk_safe(connection, graph, batch_ids, deleted_counts)
            deleted_task_ids.update(batch_ids)
        return len(candidates)

    # Phase 1: Age-based retention (oldest terminal rows older than retention_days).
    if retention_days is not None and retention_days > 0:
        age_cutoff = stamp(now_utc - timedelta(days=int(retention_days)))
        if recent_cutoff_iso is not None:
            age_cutoff = min(age_cutoff, recent_cutoff_iso)
        age_budget = max_delete if max_delete is not None else total_before
        _run_phase(age_budget, age_cutoff)

    # Phase 2: Capacity-based watermark eviction respecting the recent billing window.
    if effective_target_total is not None:
        current_total = total_before - len(deleted_task_ids)
        target_delete = max(0, current_total - effective_target_total)
        if target_delete > 0:
            _run_phase(target_delete, recent_cutoff_iso)

    # Phase 3: Emergency capacity eviction fallback (recent terminal rows without active refs)
    #          only when total is still above target and emergency_evict is enabled.
    if emergency_evict and effective_target_total is not None:
        current_total = total_before - len(deleted_task_ids)
        remaining_needed = max(0, current_total - effective_target_total)
        if remaining_needed > 0:
            _run_phase(remaining_needed, None)

    tasks_deleted = deleted_counts.get(ROOT_TABLE, 0)
    child_rows_deleted = sum(count for table, count in deleted_counts.items() if table != ROOT_TABLE)
    remaining_total = int(connection.execute("SELECT COUNT(*) FROM execution_tasks").fetchone()[0])
    remaining_active = int(
        connection.execute(
            f"SELECT COUNT(*) FROM execution_tasks WHERE state IN ({_ACTIVE_SQL_LIST})"
        ).fetchone()[0]
    )
    remaining_terminal = max(0, remaining_total - remaining_active)
    return PruneReport(
        tasks_deleted=tasks_deleted,
        child_rows_deleted=child_rows_deleted,
        remaining_total=remaining_total,
        remaining_active=remaining_active,
        remaining_terminal=remaining_terminal,
        protected_skipped=protected_skipped,
        by_table=tuple(sorted(deleted_counts.items())),
    )
