"""Idempotent hot-table composite, partial, and JSON expression indexes.

Installs targeted read-path indexes for the three highest-churn tables
(``proactive_contacts``, ``background_deliveries``, and ``laya_decision_events``)
without altering table DDL or colliding with forward-compatible schema versions.

Why expression / partial indexes instead of ``ALTER TABLE ... GENERATED ALWAYS``:
1. Existing queries across proactive scheduling, retention, wake/screen/news
   events, and persona judge already filter via ``json_extract(record_json, ...)``.
   SQLite's planner directly matches those expressions against expression indexes
   with zero query rewrites, whereas a VIRTUAL generated-column index is NOT
   automatically matched by ``json_extract(...)`` predicates.
2. Zero ``ALTER TABLE`` schema mutations keep ``PRAGMA table_info`` identical to
   the declared schema, avoid write locks on large legacy databases, remain
   readable on SQLite < 3.31, and stay 100% idempotent across upgrades/downgrades.
3. Graceful SQLite version and JSON1 capability probes ensure older/custom
   SQLite builds skip unsupported index kinds cleanly instead of failing open().
"""

from __future__ import annotations

from dataclasses import dataclass
import logging
import re
import sqlite3


logger = logging.getLogger(__name__)

MIN_SQLITE_PARTIAL_INDEX = (3, 8, 0)
MIN_SQLITE_EXPRESSION_INDEX = (3, 9, 0)
MIN_SQLITE_GENERATED_COLUMNS = (3, 31, 0)

_VERSION_DIGITS_RE = re.compile(r"\d+")


@dataclass(frozen=True, slots=True)
class HotIndexSpec:
    """Declarative specification for one idempotent runtime optimization index."""

    table: str
    name: str
    statement: str
    min_sqlite_version: tuple[int, ...] = (3, 0, 0)
    requires_json1: bool = False


HOT_TABLE_INDEX_SPECS: tuple[HotIndexSpec, ...] = (
    # --- proactive_contacts -------------------------------------------------
    # Covers MAX(created_at) / COUNT(*) / latest-per-purpose queries in
    # screen_events, news_events, scheduling._followup_candidate,
    # service._pre_compose_skip_reason / skip_cooldown_state, and silence feedback.
    HotIndexSpec(
        table="proactive_contacts",
        name="idx_proactive_contacts_origin_purpose_created",
        statement=(
            "CREATE INDEX IF NOT EXISTS idx_proactive_contacts_origin_purpose_created "
            "ON proactive_contacts("
            "origin_key, json_extract(record_json, '$.purpose'), created_at DESC, contact_id DESC)"
        ),
        min_sqlite_version=MIN_SQLITE_EXPRESSION_INDEX,
        requires_json1=True,
    ),
    # Eliminates scanning an entire window's proactive_contacts history when
    # skip_cooldown_state probes repeated persona_review skips by thought_id.
    HotIndexSpec(
        table="proactive_contacts",
        name="idx_proactive_contacts_origin_thought_created",
        statement=(
            "CREATE INDEX IF NOT EXISTS idx_proactive_contacts_origin_thought_created "
            "ON proactive_contacts("
            "origin_key, json_extract(record_json, '$.thought_id'), created_at DESC) "
            "WHERE json_extract(record_json, '$.thought_id') IS NOT NULL"
        ),
        min_sqlite_version=MIN_SQLITE_EXPRESSION_INDEX,
        requires_json1=True,
    ),
    # Ultra-sparse partial index eliminating full-table SCAN proactive_contacts
    # in execution/retention.py when protecting active judge_pending tasks.
    HotIndexSpec(
        table="proactive_contacts",
        name="idx_proactive_contacts_judge_pending",
        statement=(
            "CREATE INDEX IF NOT EXISTS idx_proactive_contacts_judge_pending "
            "ON proactive_contacts(task_id, json_extract(record_json, '$.judge.task_id')) "
            "WHERE json_extract(record_json, '$.decision') = 'judge_pending' "
            "AND json_extract(record_json, '$.judge.task_id') IS NOT NULL"
        ),
        min_sqlite_version=MIN_SQLITE_EXPRESSION_INDEX,
        requires_json1=True,
    ),
    # Sparse partial index accelerating PersonaJudge.cached() lookup by signature.
    HotIndexSpec(
        table="proactive_contacts",
        name="idx_proactive_contacts_origin_judge_sig",
        statement=(
            "CREATE INDEX IF NOT EXISTS idx_proactive_contacts_origin_judge_sig "
            "ON proactive_contacts("
            "origin_key, json_extract(record_json, '$.judge.signature'), created_at DESC, contact_id DESC) "
            "WHERE json_extract(record_json, '$.judge.signature') IS NOT NULL"
        ),
        min_sqlite_version=MIN_SQLITE_EXPRESSION_INDEX,
        requires_json1=True,
    ),
    # Ultra-sparse partial index for wake_events morning contact lookups.
    HotIndexSpec(
        table="proactive_contacts",
        name="idx_proactive_contacts_origin_morning_created",
        statement=(
            "CREATE INDEX IF NOT EXISTS idx_proactive_contacts_origin_morning_created "
            "ON proactive_contacts(origin_key, created_at DESC, contact_id DESC) "
            "WHERE json_extract(record_json, '$.automatic_origin.morning_event.kind') = 'morning'"
        ),
        min_sqlite_version=MIN_SQLITE_EXPRESSION_INDEX,
        requires_json1=True,
    ),
    # Ultra-sparse partial index for scheduling._validate_open_loop skip probe.
    HotIndexSpec(
        table="proactive_contacts",
        name="idx_proactive_contacts_origin_open_loop_skip",
        statement=(
            "CREATE INDEX IF NOT EXISTS idx_proactive_contacts_origin_open_loop_skip "
            "ON proactive_contacts("
            "origin_key, json_extract(record_json, '$.automatic_origin.open_loop_event.memo_id')) "
            "WHERE json_extract(record_json, '$.decision') = 'skip' "
            "AND json_extract(record_json, '$.automatic_origin.open_loop_event.memo_id') IS NOT NULL"
        ),
        min_sqlite_version=MIN_SQLITE_EXPRESSION_INDEX,
        requires_json1=True,
    ),
    # Ultra-sparse covering partial index for official_alert_events chain dedup.
    HotIndexSpec(
        table="proactive_contacts",
        name="idx_proactive_contacts_origin_alert_loc",
        statement=(
            "CREATE INDEX IF NOT EXISTS idx_proactive_contacts_origin_alert_loc "
            "ON proactive_contacts("
            "origin_key, "
            "json_extract(record_json, '$.automatic_origin.official_alert_event.location_hash'), "
            "json_extract(record_json, '$.automatic_origin.official_alert_event.chain_id')) "
            "WHERE json_extract(record_json, '$.decision') IN ('send', 'judge_pending') "
            "AND json_extract(record_json, '$.automatic_origin.official_alert_event.location_hash') IS NOT NULL"
        ),
        min_sqlite_version=MIN_SQLITE_EXPRESSION_INDEX,
        requires_json1=True,
    ),
    # Ultra-sparse partial index for proactive generated album projection.
    HotIndexSpec(
        table="proactive_contacts",
        name="idx_proactive_contacts_generated_image",
        statement=(
            "CREATE INDEX IF NOT EXISTS idx_proactive_contacts_generated_image "
            "ON proactive_contacts(created_at DESC, contact_id DESC) "
            "WHERE json_extract(record_json, '$.generated_image.marker') IS NOT NULL"
        ),
        min_sqlite_version=MIN_SQLITE_EXPRESSION_INDEX,
        requires_json1=True,
    ),
    # --- background_deliveries ----------------------------------------------
    # Eliminates SCAN background_deliveries in delivery/history.interaction()
    # and eliminates cross-user scan + temp B-tree in scheduling._followup_candidate.
    HotIndexSpec(
        table="background_deliveries",
        name="idx_background_deliveries_origin_owner_state_delivered",
        statement=(
            "CREATE INDEX IF NOT EXISTS idx_background_deliveries_origin_owner_state_delivered "
            "ON background_deliveries(origin_key, owner, state, delivered_at DESC, delivery_id DESC)"
        ),
    ),
    # Eliminates cross-user ANY(owner) skip-scan in delivery/history.capture().
    HotIndexSpec(
        table="background_deliveries",
        name="idx_background_deliveries_origin_state_delivered",
        statement=(
            "CREATE INDEX IF NOT EXISTS idx_background_deliveries_origin_state_delivered "
            "ON background_deliveries(origin_key, state, delivered_at DESC, delivery_id DESC)"
        ),
    ),
    # Ultra-sparse partial index for proactive/service.advance_deliveries():
    # indexes only delivered non-final parts of multi-part deliveries in exact
    # (owner, delivered_at, delivery_id) order with zero temp B-tree.
    HotIndexSpec(
        table="background_deliveries",
        name="idx_background_deliveries_multipart_delivered",
        statement=(
            "CREATE INDEX IF NOT EXISTS idx_background_deliveries_multipart_delivered "
            "ON background_deliveries(owner, delivered_at, delivery_id) "
            "WHERE state = 'delivered' "
            "AND COALESCE(json_extract(request_json, '$.sequence'), 0) "
            "< COALESCE(json_extract(request_json, '$.part_count'), 1) - 1"
        ),
        min_sqlite_version=MIN_SQLITE_EXPRESSION_INDEX,
        requires_json1=True,
    ),
    # --- laya_decision_events -----------------------------------------------
    # Ascending observed_at aligns with implicit trailing rowid ASC so backwards
    # index walks satisfy ORDER BY observed_at DESC, rowid DESC with zero temp
    # B-tree in decision/service.recent(all_origins=True).
    HotIndexSpec(
        table="laya_decision_events",
        name="idx_laya_decision_events_observed",
        statement=(
            "CREATE INDEX IF NOT EXISTS idx_laya_decision_events_observed "
            "ON laya_decision_events(observed_at)"
        ),
    ),
    # Ascending (origin_key, observed_at) aligns with implicit trailing rowid ASC,
    # satisfying per-origin recent() and 2000-row retention prune with zero temp
    # B-tree and preventing the planner from falling back to global observed_at scan.
    HotIndexSpec(
        table="laya_decision_events",
        name="idx_laya_decision_events_origin_observed",
        statement=(
            "CREATE INDEX IF NOT EXISTS idx_laya_decision_events_origin_observed "
            "ON laya_decision_events(origin_key, observed_at)"
        ),
    ),
    # Eliminates ANY(origin_key) skip-scan in reply_efficiency and maintenance_cache.
    HotIndexSpec(
        table="laya_decision_events",
        name="idx_laya_decision_events_source_batch_observed",
        statement=(
            "CREATE INDEX IF NOT EXISTS idx_laya_decision_events_source_batch_observed "
            "ON laya_decision_events(source, batch_id, observed_at)"
        ),
    ),
    # Sparse partial index for cold payload compaction & archival scans.
    HotIndexSpec(
        table="laya_decision_events",
        name="idx_laya_decision_events_cold_payloads",
        statement=(
            "CREATE INDEX IF NOT EXISTS idx_laya_decision_events_cold_payloads "
            "ON laya_decision_events(observed_at) "
            "WHERE request_json IS NOT NULL OR response_json IS NOT NULL"
        ),
        min_sqlite_version=MIN_SQLITE_PARTIAL_INDEX,
    ),
)

# Dedicated idempotent indexes for native conversation turn lookups and 6-table
# cold-history archival (kept separate from HOT_TABLE_INDEX_SPECS so existing
# core-table index assertions stay 100% compatible).
ARCHIVE_AND_NATIVE_INDEX_SPECS: tuple[HotIndexSpec, ...] = (
    # --- conversation_native_turns ------------------------------------------
    # Partial index on non-absorbed turns in ascending (context_key, observed_at)
    # order aligns with trailing rowid ASC so native_turns.latest() walks backwards
    # with zero temp B-tree and never reads absorbed turn rows from the main table.
    HotIndexSpec(
        table="conversation_native_turns",
        name="idx_native_turns_ctx_active_observed",
        statement=(
            "CREATE INDEX IF NOT EXISTS idx_native_turns_ctx_active_observed "
            "ON conversation_native_turns(context_key, observed_at) "
            "WHERE generation_state != 'absorbed'"
        ),
        min_sqlite_version=MIN_SQLITE_PARTIAL_INDEX,
    ),
    # Composite index accelerating per-context state+time queries across all SQLite builds.
    HotIndexSpec(
        table="conversation_native_turns",
        name="idx_native_turns_ctx_state_observed",
        statement=(
            "CREATE INDEX IF NOT EXISTS idx_native_turns_ctx_state_observed "
            "ON conversation_native_turns(context_key, generation_state, observed_at)"
        ),
    ),
    # Protects live turn input_observation_id references during cold archival
    # without scanning every turn for each aged observation.
    HotIndexSpec(
        table="conversation_native_turns",
        name="idx_native_turns_input_observation",
        statement=(
            "CREATE INDEX IF NOT EXISTS idx_native_turns_input_observation "
            "ON conversation_native_turns(input_observation_id) "
            "WHERE input_observation_id IS NOT NULL"
        ),
        min_sqlite_version=MIN_SQLITE_PARTIAL_INDEX,
    ),
    # --- conversation_native_observations -----------------------------------
    # Eliminates ANY(memory_owner) skip-scan and temp B-tree during cold archival.
    HotIndexSpec(
        table="conversation_native_observations",
        name="idx_native_obs_observed_at",
        statement=(
            "CREATE INDEX IF NOT EXISTS idx_native_obs_observed_at "
            "ON conversation_native_observations(observed_at, observation_id)"
        ),
    ),
    # Non-partial covering index for O(log N) newer-row existence checks per context.
    HotIndexSpec(
        table="conversation_native_observations",
        name="idx_native_obs_ctx_observed_id",
        statement=(
            "CREATE INDEX IF NOT EXISTS idx_native_obs_ctx_observed_id "
            "ON conversation_native_observations(context_key, observed_at, observation_id)"
        ),
    ),
    # --- conversation_native_sends ------------------------------------------
    HotIndexSpec(
        table="conversation_native_sends",
        name="idx_native_sends_sent_at",
        statement=(
            "CREATE INDEX IF NOT EXISTS idx_native_sends_sent_at "
            "ON conversation_native_sends(sent_at, observation_id)"
        ),
    ),
    # --- proactive_contacts -------------------------------------------------
    # Eliminates ANY(origin_key) skip-scan and temp B-tree during cold archival.
    HotIndexSpec(
        table="proactive_contacts",
        name="idx_proactive_contacts_created_at",
        statement=(
            "CREATE INDEX IF NOT EXISTS idx_proactive_contacts_created_at "
            "ON proactive_contacts(created_at, contact_id)"
        ),
    ),
    # --- sources / evidence / agenda_dispatches -----------------------------
    # Eliminates full-table SCAN sources + temp B-tree during cold archival.
    HotIndexSpec(
        table="sources",
        name="idx_sources_created_at",
        statement=(
            "CREATE INDEX IF NOT EXISTS idx_sources_created_at "
            "ON sources(created_at, source_id, lineage_id, source_revision)"
        ),
    ),
    # Eliminates full-table SCAN evidence during FK protection checks on sources.
    HotIndexSpec(
        table="evidence",
        name="idx_evidence_source_ref",
        statement=(
            "CREATE INDEX IF NOT EXISTS idx_evidence_source_ref "
            "ON evidence(source_id, source_lineage_id, source_revision)"
        ),
    ),
    # Eliminates full-table SCAN agenda_dispatches during background_deliveries archival.
    HotIndexSpec(
        table="agenda_dispatches",
        name="idx_agenda_dispatches_delivery_id",
        statement=(
            "CREATE INDEX IF NOT EXISTS idx_agenda_dispatches_delivery_id "
            "ON agenda_dispatches(delivery_id) "
            "WHERE delivery_id IS NOT NULL"
        ),
        min_sqlite_version=MIN_SQLITE_PARTIAL_INDEX,
    ),
    HotIndexSpec(
        table="conversation_native_observations",
        name="idx_native_obs_kind_hash_obs_delivery",
        statement=(
            "CREATE INDEX IF NOT EXISTS idx_native_obs_kind_hash_obs_delivery "
            "ON conversation_native_observations(kind, context_hash, delivery_state, observed_at, turn_id)"
        ),
    ),
    HotIndexSpec(
        table="conversation_native_observations",
        name="idx_native_obs_legacy_unhashed_input",
        statement=(
            "CREATE INDEX IF NOT EXISTS idx_native_obs_legacy_unhashed_input "
            "ON conversation_native_observations("
            "json_extract(CASE WHEN role_binding_key <> '' THEN role_binding_key "
            "ELSE json_extract(context_json, '$.role_binding') END, '$.scope.installation_id'), "
            "json_extract(CASE WHEN role_binding_key <> '' THEN role_binding_key "
            "ELSE json_extract(context_json, '$.role_binding') END, '$.scope.bot_id'), "
            "json_extract(CASE WHEN role_binding_key <> '' THEN role_binding_key "
            "ELSE json_extract(context_json, '$.role_binding') END, '$.role.subject_id'), "
            "observed_at) "
            "WHERE kind = 'input' AND delivery_state = 'input_observed' "
            "AND (context_hash = '' OR context_hash IS NULL)"
        ),
        min_sqlite_version=MIN_SQLITE_EXPRESSION_INDEX,
        requires_json1=True,
    ),
    HotIndexSpec(
        table="role_activities",
        name="idx_role_activities_owner_private_kind_updated",
        statement=(
            "CREATE INDEX IF NOT EXISTS idx_role_activities_owner_private_kind_updated "
            "ON role_activities("
            "owner_key, json_extract(record_json, '$.work.kind'), updated_at DESC, activity_id DESC) "
            "WHERE json_extract(record_json, '$.scope.kind') = 'private'"
        ),
        min_sqlite_version=MIN_SQLITE_EXPRESSION_INDEX,
        requires_json1=True,
    ),
    HotIndexSpec(
        table="conversation_batches",
        name="idx_conv_batches_private_role_created",
        statement=(
            "CREATE INDEX IF NOT EXISTS idx_conv_batches_private_role_created "
            "ON conversation_batches("
            "json_extract(context_json, '$.role_binding.role.subject_id'), "
            "json_extract(context_json, '$.role_binding.scope.bot_id'), "
            "json_extract(context_json, '$.role_binding.scope.installation_id'), "
            "created_at) "
            "WHERE json_extract(context_json, '$.role_binding.scope.kind') = 'private'"
        ),
        min_sqlite_version=MIN_SQLITE_EXPRESSION_INDEX,
        requires_json1=True,
    ),
    HotIndexSpec(
        table="model_call_accounts",
        name="idx_model_call_accounts_account_call",
        statement=(
            "CREATE INDEX IF NOT EXISTS idx_model_call_accounts_account_call "
            "ON model_call_accounts(account_key, call_id)"
        ),
    ),
    HotIndexSpec(
        table="model_calls",
        name="idx_model_calls_task_call",
        statement=(
            "CREATE INDEX IF NOT EXISTS idx_model_calls_task_call "
            "ON model_calls(task_id, call_id)"
        ),
    ),
    HotIndexSpec(
        table="execution_tasks",
        name="idx_execution_tasks_kind_origin_task",
        statement=(
            "CREATE INDEX IF NOT EXISTS idx_execution_tasks_kind_origin_task "
            "ON execution_tasks(kind, origin_key, task_id)"
        ),
    ),
    HotIndexSpec(
        table="source_dependencies",
        name="idx_source_dependencies_dependent_covering",
        statement=(
            "CREATE INDEX IF NOT EXISTS idx_source_dependencies_dependent_covering "
            "ON source_dependencies("
            "dependent_id, dependent_lineage, dependent_revision, "
            "input_id, input_lineage, input_revision)"
        ),
    ),
    HotIndexSpec(
        table="role_journals",
        name="idx_role_journals_owner_active_local_date",
        statement=(
            "CREATE INDEX IF NOT EXISTS idx_role_journals_owner_active_local_date "
            "ON role_journals(owner_key, local_date DESC, kind) WHERE state = 'active'"
        ),
        min_sqlite_version=MIN_SQLITE_PARTIAL_INDEX,
    ),
    HotIndexSpec(
        table="role_journals",
        name="idx_role_journals_owner_active_updated",
        statement=(
            "CREATE INDEX IF NOT EXISTS idx_role_journals_owner_active_updated "
            "ON role_journals(owner_key, state, updated_at DESC, local_date DESC, kind)"
        ),
    ),
    HotIndexSpec(
        table="astrbot_core_reply_observations",
        name="idx_core_reply_obs_received_at",
        statement=(
            "CREATE INDEX IF NOT EXISTS idx_core_reply_obs_received_at "
            "ON astrbot_core_reply_observations(received_at)"
        ),
    ),
    # --- role_activities JSON expression & sparse partial indexes -----------
    # Eliminates full-role scans in ledger.context_activities / context_reading_activities / archive_activities.
    HotIndexSpec(
        table="role_activities",
        name="idx_role_activities_owner_scope_updated",
        statement=(
            "CREATE INDEX IF NOT EXISTS idx_role_activities_owner_scope_updated "
            "ON role_activities("
            "owner_key, json_extract(record_json, '$.scope'), updated_at DESC, activity_id DESC)"
        ),
        min_sqlite_version=MIN_SQLITE_EXPRESSION_INDEX,
        requires_json1=True,
    ),
    # Point-seek index for RoleBodyClock.scheduled_sleep() (owner + private + work.kind + work.request_id).
    HotIndexSpec(
        table="role_activities",
        name="idx_role_activities_owner_private_kind_request",
        statement=(
            "CREATE INDEX IF NOT EXISTS idx_role_activities_owner_private_kind_request "
            "ON role_activities("
            "owner_key, json_extract(record_json, '$.work.kind'), "
            "json_extract(record_json, '$.work.request_id'), updated_at DESC, activity_id DESC) "
            "WHERE json_extract(record_json, '$.scope.kind') = 'private' "
            "AND json_extract(record_json, '$.work.request_id') IS NOT NULL"
        ),
        min_sqlite_version=MIN_SQLITE_EXPRESSION_INDEX,
        requires_json1=True,
    ),
    # Ultra-sparse partial index for active/paused private activities (body_clock.active/pending_sleep & rest_gate).
    HotIndexSpec(
        table="role_activities",
        name="idx_role_activities_owner_active_private_kind",
        statement=(
            "CREATE INDEX IF NOT EXISTS idx_role_activities_owner_active_private_kind "
            "ON role_activities("
            "owner_key, json_extract(record_json, '$.work.kind'), updated_at DESC, activity_id DESC) "
            "WHERE state IN ('active', 'paused') "
            "AND json_extract(record_json, '$.scope.kind') = 'private'"
        ),
        min_sqlite_version=MIN_SQLITE_EXPRESSION_INDEX,
        requires_json1=True,
    ),
    # Sparse reading-source index accelerating ledger.book_progress_for_sources during activity ingestion.
    HotIndexSpec(
        table="role_activities",
        name="idx_role_activities_owner_reading_source",
        statement=(
            "CREATE INDEX IF NOT EXISTS idx_role_activities_owner_reading_source "
            "ON role_activities("
            "owner_key, json_extract(record_json, '$.work.source.source_id'), updated_at DESC) "
            "WHERE json_extract(record_json, '$.work.kind') = 'reading' "
            "AND json_extract(record_json, '$.work.source.source_id') IS NOT NULL"
        ),
        min_sqlite_version=MIN_SQLITE_EXPRESSION_INDEX,
        requires_json1=True,
    ),
    # Ultra-sparse per-origin partial index eliminating full-origin JSON scan in
    # proactive/service.has_inflight_contact() judge_pending probe.
    HotIndexSpec(
        table="proactive_contacts",
        name="idx_proactive_contacts_origin_judge_pending_expires",
        statement=(
            "CREATE INDEX IF NOT EXISTS idx_proactive_contacts_origin_judge_pending_expires "
            "ON proactive_contacts("
            "origin_key, json_extract(record_json, '$.expires_at')) "
            "WHERE json_extract(record_json, '$.decision') = 'judge_pending' "
            "AND json_extract(record_json, '$.expires_at') IS NOT NULL"
        ),
        min_sqlite_version=MIN_SQLITE_EXPRESSION_INDEX,
        requires_json1=True,
    ),
    # Ultra-sparse active-task covering partial index eliminating historical
    # terminal task scans in proactive/budget.py (_decision_usage pending probe)
    # and active execution_tasks counts.
    HotIndexSpec(
        table="execution_tasks",
        name="idx_execution_tasks_origin_kind_active",
        statement=(
            "CREATE INDEX IF NOT EXISTS idx_execution_tasks_origin_kind_active "
            "ON execution_tasks(origin_key, kind, state, task_id) "
            "WHERE state IN ('created', 'admitted', 'running', 'retry_scheduled', 'cancelling')"
        ),
        min_sqlite_version=MIN_SQLITE_PARTIAL_INDEX,
    ),
    # Ultra-sparse partial index for unresolved background_deliveries so
    # proactive/budget.py (_session_delivery_counts recent_d CTE) never falls
    # back to a full table scan on skewed single-origin databases after ANALYZE.
    HotIndexSpec(
        table="background_deliveries",
        name="idx_background_deliveries_origin_owner_unresolved",
        statement=(
            "CREATE INDEX IF NOT EXISTS idx_background_deliveries_origin_owner_unresolved "
            "ON background_deliveries(origin_key, owner, state) "
            "WHERE state IN ('pending', 'dispatched', 'accepted', 'unknown')"
        ),
        min_sqlite_version=MIN_SQLITE_PARTIAL_INDEX,
    ),
)


def parse_sqlite_version(version_text: str) -> tuple[int, ...]:
    """Parse an SQLite version string like ``'3.45.3'`` into an integer tuple."""
    parts = [int(match) for match in _VERSION_DIGITS_RE.findall(str(version_text or ""))[:3]]
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts)


def sqlite_version_tuple(connection: sqlite3.Connection | None = None) -> tuple[int, ...]:
    """Return the active SQLite runtime version as a ``(major, minor, patch)`` tuple."""
    if connection is not None:
        try:
            row = connection.execute("SELECT sqlite_version()").fetchone()
            if row and row[0]:
                return parse_sqlite_version(str(row[0]))
        except sqlite3.Error:
            pass
    return parse_sqlite_version(sqlite3.sqlite_version)


def supports_generated_columns(connection: sqlite3.Connection | None = None) -> bool:
    """Return True when the active SQLite engine supports 3.31+ generated columns."""
    return sqlite_version_tuple(connection) >= MIN_SQLITE_GENERATED_COLUMNS


def supports_json_extract(connection: sqlite3.Connection) -> bool:
    """Probe whether JSON1 ``json_extract`` is available on *connection*."""
    try:
        row = connection.execute("SELECT json_extract('{\"k\":1}', '$.k')").fetchone()
        return bool(row and row[0] == 1)
    except sqlite3.Error:
        return False


def _normalize_index_sql(sql: str) -> str:
    cleaned = re.sub(r"\bIF\s+NOT\s+EXISTS\b", "", str(sql or ""), flags=re.IGNORECASE)
    cleaned = " ".join(cleaned.split())
    cleaned = re.sub(r"\s*\(\s*", "(", cleaned)
    cleaned = re.sub(r"\s*\)\s*", ")", cleaned)
    cleaned = re.sub(r"\s*,\s*", ", ", cleaned)
    return cleaned.strip().lower()


def _install_index_specs(
    connection: sqlite3.Connection,
    specs: tuple[HotIndexSpec, ...],
    *,
    tables: set[str] | None = None,
    existing_indexes: set[str] | None = None,
    sqlite_version: tuple[int, ...] | None = None,
    json1_available: bool | None = None,
) -> tuple[str, ...]:
    present_tables = (
        tables
        if tables is not None
        else {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' AND name IS NOT NULL"
            )
        }
    )
    existing_sql_map: dict[str, str] = {}
    if existing_indexes is not None:
        present_indexes = existing_indexes
        candidate_names = [
            spec.name for spec in specs if spec.table in present_tables and spec.name in present_indexes
        ]
        if candidate_names:
            marks = ",".join("?" for _ in candidate_names)
            try:
                rows = connection.execute(
                    f"SELECT name, sql FROM sqlite_master WHERE type = 'index' AND name IN ({marks})",
                    tuple(candidate_names),
                ).fetchall()
                existing_sql_map = {row[0]: _normalize_index_sql(row[1] or "") for row in rows}
            except sqlite3.Error:
                existing_sql_map = {}
    else:
        rows = connection.execute(
            "SELECT name, sql FROM sqlite_master WHERE type = 'index' AND name IS NOT NULL"
        ).fetchall()
        present_indexes = {row[0] for row in rows}
        existing_sql_map = {row[0]: _normalize_index_sql(row[1] or "") for row in rows}

    pending: list[tuple[HotIndexSpec, bool]] = []
    for spec in specs:
        if spec.table not in present_tables:
            continue
        if spec.name not in present_indexes:
            pending.append((spec, False))
        else:
            existing_sql = existing_sql_map.get(spec.name)
            if existing_sql and existing_sql != _normalize_index_sql(spec.statement):
                pending.append((spec, True))
    if not pending:
        return ()

    version = sqlite_version if sqlite_version is not None else sqlite_version_tuple(connection)
    has_json1: bool | None = json1_available
    created: list[str] = []

    for spec, needs_rebuild in pending:
        if version < spec.min_sqlite_version:
            logger.info(
                "Skipping SQLite hot index %s (requires SQLite %s, running %s)",
                spec.name,
                ".".join(str(n) for n in spec.min_sqlite_version),
                ".".join(str(n) for n in version),
            )
            continue
        if spec.requires_json1:
            if has_json1 is None:
                has_json1 = supports_json_extract(connection)
            if not has_json1:
                logger.info("Skipping SQLite JSON hot index %s (json_extract unavailable)", spec.name)
                continue
        if needs_rebuild:
            sp_name = "_hot_idx_rebuild"
            try:
                connection.execute(f"SAVEPOINT {sp_name}")
                connection.execute(f'DROP INDEX IF EXISTS "{spec.name}"')
                connection.execute(spec.statement)
                connection.execute(f"RELEASE SAVEPOINT {sp_name}")
                created.append(spec.name)
                present_indexes.add(spec.name)
            except sqlite3.Error as error:
                try:
                    connection.execute(f"ROLLBACK TO SAVEPOINT {sp_name}")
                    connection.execute(f"RELEASE SAVEPOINT {sp_name}")
                except sqlite3.Error:
                    pass
                logger.warning(
                    "Skipping optional SQLite hot index %s on %s: %s",
                    spec.name,
                    spec.table,
                    type(error).__name__,
                )
        else:
            try:
                connection.execute(spec.statement)
                created.append(spec.name)
                present_indexes.add(spec.name)
            except sqlite3.OperationalError as error:
                logger.warning(
                    "Skipping optional SQLite hot index %s on %s: %s",
                    spec.name,
                    spec.table,
                    type(error).__name__,
                )
    return tuple(created)


def ensure_hot_table_indexes(
    connection: sqlite3.Connection,
    *,
    tables: set[str] | None = None,
    existing_indexes: set[str] | None = None,
    sqlite_version: tuple[int, ...] | None = None,
    json1_available: bool | None = None,
) -> tuple[str, ...]:
    """Idempotently install all supported hot-table indexes on *connection*.

    Returns the tuple of index names newly created during this call. Skips any
    index whose table is absent, already exists, or requires an SQLite feature
    not supported by the running engine.
    """
    return _install_index_specs(
        connection,
        HOT_TABLE_INDEX_SPECS,
        tables=tables,
        existing_indexes=existing_indexes,
        sqlite_version=sqlite_version,
        json1_available=json1_available,
    )


def ensure_archive_and_native_indexes(
    connection: sqlite3.Connection,
    *,
    tables: set[str] | None = None,
    existing_indexes: set[str] | None = None,
    sqlite_version: tuple[int, ...] | None = None,
    json1_available: bool | None = None,
) -> tuple[str, ...]:
    """Idempotently install native-turn and cold-history archive indexes on *connection*."""
    return _install_index_specs(
        connection,
        ARCHIVE_AND_NATIVE_INDEX_SPECS,
        tables=tables,
        existing_indexes=existing_indexes,
        sqlite_version=sqlite_version,
        json1_available=json1_available,
    )
