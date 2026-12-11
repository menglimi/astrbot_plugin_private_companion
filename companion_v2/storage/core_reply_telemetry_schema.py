"""Optional body-free telemetry for replies executed by AstrBot itself."""

from __future__ import annotations

from companion_v2.storage.hot_indexes import ensure_archive_and_native_indexes
from companion_v2.storage.native_dedup import (
    DEDUP_INDEX_STATEMENTS,
    DEDUP_TABLE_STATEMENTS,
    drop_dead_native_indexes,
    ensure_dedup_tables,
)

TABLE = "astrbot_core_reply_observations"
ROLLUPS_TABLE = "core_reply_daily_rollups"
OBSERVED_MODEL_CATALOG_TABLE = "observed_model_catalog"
OBSERVED_TURN_USAGE_TABLE = "observed_core_reply_turn_usage"
SCHEMA_KEY = "astrbot_core_reply_observations.v3"

STATEMENTS = (
    *DEDUP_TABLE_STATEMENTS,
    *DEDUP_INDEX_STATEMENTS,
    """CREATE TABLE IF NOT EXISTS astrbot_core_reply_observations (
        turn_id TEXT PRIMARY KEY, revision INTEGER NOT NULL,
        role_key TEXT NOT NULL, context_key TEXT NOT NULL, scope_kind TEXT NOT NULL,
        context_json TEXT NOT NULL, received_at TEXT NOT NULL,
        observed_at TEXT NOT NULL, record_json TEXT NOT NULL,
        context_hash TEXT NOT NULL DEFAULT ''
    )""",
    "CREATE INDEX IF NOT EXISTS astrbot_core_reply_role_idx "
    "ON astrbot_core_reply_observations(role_key, received_at, turn_id)",
    "CREATE INDEX IF NOT EXISTS idx_core_reply_role_watermark "
    "ON astrbot_core_reply_observations(role_key, received_at, revision, observed_at)",
    "CREATE INDEX IF NOT EXISTS idx_core_reply_context_key "
    "ON astrbot_core_reply_observations(context_key)",
    "CREATE INDEX IF NOT EXISTS idx_core_reply_context_hash "
    "ON astrbot_core_reply_observations(role_key, context_hash, received_at)",
    "CREATE INDEX IF NOT EXISTS idx_core_reply_role_scope_ctxhash "
    "ON astrbot_core_reply_observations("
    "role_key, scope_kind, context_hash, received_at DESC, turn_id DESC)",
    "CREATE INDEX IF NOT EXISTS idx_core_reply_empty_ctxhash "
    "ON astrbot_core_reply_observations(turn_id) "
    "WHERE COALESCE(context_hash, '') = ''",
    """CREATE TABLE IF NOT EXISTS core_reply_daily_rollups (
        role_key TEXT NOT NULL,
        day TEXT NOT NULL,
        source_row_count INTEGER NOT NULL DEFAULT 0,
        max_rowid INTEGER NOT NULL DEFAULT 0,
        archived_row_count INTEGER NOT NULL DEFAULT 0,
        rollup_json TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        PRIMARY KEY (role_key, day)
    )""",
    "CREATE INDEX IF NOT EXISTS idx_core_reply_rollups_day "
    "ON core_reply_daily_rollups(day)",
    """CREATE TABLE IF NOT EXISTS observed_model_catalog (
        role_key TEXT NOT NULL,
        provider_id TEXT NOT NULL,
        calls INTEGER NOT NULL DEFAULT 0,
        requests INTEGER NOT NULL DEFAULT 0,
        total_tokens INTEGER NOT NULL DEFAULT 0,
        input_tokens INTEGER NOT NULL DEFAULT 0,
        cached_input_tokens INTEGER NOT NULL DEFAULT 0,
        cache_creation_tokens INTEGER NOT NULL DEFAULT 0,
        output_tokens INTEGER NOT NULL DEFAULT 0,
        last_observed_at TEXT NOT NULL DEFAULT '',
        PRIMARY KEY (role_key, provider_id)
    )""",
    "CREATE INDEX IF NOT EXISTS idx_observed_model_catalog_provider "
    "ON observed_model_catalog(provider_id)",
    """CREATE TABLE IF NOT EXISTS observed_core_reply_turn_usage (
        turn_id TEXT NOT NULL,
        role_key TEXT NOT NULL,
        revision INTEGER NOT NULL DEFAULT 0,
        provider_id TEXT NOT NULL,
        calls INTEGER NOT NULL DEFAULT 0,
        total_tokens INTEGER NOT NULL DEFAULT 0,
        input_tokens INTEGER NOT NULL DEFAULT 0,
        cached_input_tokens INTEGER NOT NULL DEFAULT 0,
        cache_creation_tokens INTEGER NOT NULL DEFAULT 0,
        output_tokens INTEGER NOT NULL DEFAULT 0,
        observed_at TEXT NOT NULL DEFAULT '',
        PRIMARY KEY (turn_id, provider_id)
    )""",
    "CREATE INDEX IF NOT EXISTS idx_observed_turn_usage_role "
    "ON observed_core_reply_turn_usage(role_key, provider_id)",
)


def ensure_core_reply_telemetry_migrations(connection) -> bool:
    """Idempotently add ``context_hash`` and ``core_reply_daily_rollups`` to existing stores."""
    tables = {
        row[0]
        for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name IS NOT NULL"
        )
    }
    changed = False
    if TABLE in tables:
        if ensure_dedup_tables(connection):
            changed = True
        if drop_dead_native_indexes(connection):
            changed = True
        existing_indexes = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'index' AND name IS NOT NULL"
            )
        }
        columns = {row[1] for row in connection.execute(f"PRAGMA table_info({TABLE})")}
        if "context_hash" not in columns:
            connection.execute(
                f"ALTER TABLE {TABLE} ADD COLUMN context_hash TEXT NOT NULL DEFAULT ''"
            )
            changed = True
        for index_name, statement in (
            (
                "idx_core_reply_context_key",
                "CREATE INDEX IF NOT EXISTS idx_core_reply_context_key "
                "ON astrbot_core_reply_observations(context_key)",
            ),
            (
                "idx_core_reply_context_hash",
                "CREATE INDEX IF NOT EXISTS idx_core_reply_context_hash "
                "ON astrbot_core_reply_observations(role_key, context_hash, received_at)",
            ),
            (
                "idx_core_reply_role_scope_ctxhash",
                "CREATE INDEX IF NOT EXISTS idx_core_reply_role_scope_ctxhash "
                "ON astrbot_core_reply_observations("
                "role_key, scope_kind, context_hash, received_at DESC, turn_id DESC)",
            ),
            (
                "idx_core_reply_empty_ctxhash",
                "CREATE INDEX IF NOT EXISTS idx_core_reply_empty_ctxhash "
                "ON astrbot_core_reply_observations(turn_id) "
                "WHERE COALESCE(context_hash, '') = ''",
            ),
        ):
            if index_name not in existing_indexes:
                connection.execute(statement)
                changed = True
        if ROLLUPS_TABLE not in tables:
            connection.execute(
                """CREATE TABLE IF NOT EXISTS core_reply_daily_rollups (
                    role_key TEXT NOT NULL,
                    day TEXT NOT NULL,
                    source_row_count INTEGER NOT NULL DEFAULT 0,
                    max_rowid INTEGER NOT NULL DEFAULT 0,
                    archived_row_count INTEGER NOT NULL DEFAULT 0,
                    rollup_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (role_key, day)
                )"""
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_core_reply_rollups_day "
                "ON core_reply_daily_rollups(day)"
            )
            changed = True
        if OBSERVED_MODEL_CATALOG_TABLE not in tables:
            connection.execute(
                """CREATE TABLE IF NOT EXISTS observed_model_catalog (
                    role_key TEXT NOT NULL,
                    provider_id TEXT NOT NULL,
                    calls INTEGER NOT NULL DEFAULT 0,
                    requests INTEGER NOT NULL DEFAULT 0,
                    total_tokens INTEGER NOT NULL DEFAULT 0,
                    input_tokens INTEGER NOT NULL DEFAULT 0,
                    cached_input_tokens INTEGER NOT NULL DEFAULT 0,
                    cache_creation_tokens INTEGER NOT NULL DEFAULT 0,
                    output_tokens INTEGER NOT NULL DEFAULT 0,
                    last_observed_at TEXT NOT NULL DEFAULT '',
                    PRIMARY KEY (role_key, provider_id)
                )"""
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_observed_model_catalog_provider "
                "ON observed_model_catalog(provider_id)"
            )
            changed = True
        if OBSERVED_TURN_USAGE_TABLE not in tables:
            connection.execute(
                """CREATE TABLE IF NOT EXISTS observed_core_reply_turn_usage (
                    turn_id TEXT NOT NULL,
                    role_key TEXT NOT NULL,
                    revision INTEGER NOT NULL DEFAULT 0,
                    provider_id TEXT NOT NULL,
                    calls INTEGER NOT NULL DEFAULT 0,
                    total_tokens INTEGER NOT NULL DEFAULT 0,
                    input_tokens INTEGER NOT NULL DEFAULT 0,
                    cached_input_tokens INTEGER NOT NULL DEFAULT 0,
                    cache_creation_tokens INTEGER NOT NULL DEFAULT 0,
                    output_tokens INTEGER NOT NULL DEFAULT 0,
                    observed_at TEXT NOT NULL DEFAULT '',
                    PRIMARY KEY (turn_id, provider_id)
                )"""
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_observed_turn_usage_role "
                "ON observed_core_reply_turn_usage(role_key, provider_id)"
            )
            changed = True
    return changed


def ensure_core_reply_telemetry_schema(runtime) -> None:
    """Create and migrate core-reply telemetry & daily rollup tables once per runtime."""
    def _init(connection) -> None:
        for statement in STATEMENTS:
            connection.execute(statement)
        ensure_core_reply_telemetry_migrations(connection)
        ensure_archive_and_native_indexes(connection, tables={TABLE})

    ensure = getattr(runtime, "ensure_schema", None)
    if callable(ensure):
        ensure(SCHEMA_KEY, _init)
        return
    with runtime.transaction() as connection:
        _init(connection)
