"""SQLite WAL schema and idempotent migrations for companion-owned group lurking messages."""

from __future__ import annotations

TABLE = "group_lurking_messages"
SCHEMA_KEY = "group_lurking_messages.v1"

TABLE_STATEMENTS = (
    """CREATE TABLE IF NOT EXISTS group_lurking_messages (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        scope_key TEXT NOT NULL,
        route_key TEXT NOT NULL DEFAULT '',
        window_key TEXT NOT NULL DEFAULT '',
        role_binding_key TEXT NOT NULL,
        event_id TEXT NOT NULL,
        message_id TEXT NOT NULL DEFAULT '',
        kind TEXT NOT NULL CHECK(kind IN ('member', 'bot')),
        speaker_id TEXT NOT NULL DEFAULT '',
        speaker_name TEXT NOT NULL DEFAULT '',
        speaker_role TEXT NOT NULL DEFAULT '',
        text TEXT NOT NULL DEFAULT '',
        reply_to_id TEXT NOT NULL DEFAULT '',
        components_json TEXT NOT NULL DEFAULT '{}',
        media_refs_json TEXT NOT NULL DEFAULT '[]',
        received_at TEXT NOT NULL,
        withdrawn INTEGER NOT NULL DEFAULT 0,
        UNIQUE(scope_key, role_binding_key, event_id)
    )""",
)

INDEX_STATEMENTS = (
    "CREATE INDEX IF NOT EXISTS idx_group_lurking_scope_role_id "
    "ON group_lurking_messages(scope_key, role_binding_key, id DESC)",
    "CREATE INDEX IF NOT EXISTS idx_group_lurking_scope_msg "
    "ON group_lurking_messages(scope_key, message_id) "
    "WHERE message_id <> ''",
    "CREATE INDEX IF NOT EXISTS idx_group_lurking_route_msg "
    "ON group_lurking_messages(route_key, message_id) "
    "WHERE route_key <> ''",
    "CREATE INDEX IF NOT EXISTS idx_group_lurking_window "
    "ON group_lurking_messages(window_key) "
    "WHERE window_key <> ''",
    "CREATE INDEX IF NOT EXISTS idx_group_lurking_scope_event "
    "ON group_lurking_messages(scope_key, event_id)",
    "CREATE INDEX IF NOT EXISTS idx_group_lurking_scope_received "
    "ON group_lurking_messages(scope_key, role_binding_key, received_at DESC)",
)

STATEMENTS = (*TABLE_STATEMENTS, *INDEX_STATEMENTS)

_REQUIRED_COLUMNS: tuple[tuple[str, str], ...] = (
    ("route_key", "TEXT NOT NULL DEFAULT ''"),
    ("window_key", "TEXT NOT NULL DEFAULT ''"),
    ("message_id", "TEXT NOT NULL DEFAULT ''"),
    ("speaker_name", "TEXT NOT NULL DEFAULT ''"),
    ("speaker_role", "TEXT NOT NULL DEFAULT ''"),
    ("reply_to_id", "TEXT NOT NULL DEFAULT ''"),
    ("components_json", "TEXT NOT NULL DEFAULT '{}'"),
    ("media_refs_json", "TEXT NOT NULL DEFAULT '[]'"),
    ("withdrawn", "INTEGER NOT NULL DEFAULT 0"),
)


def ensure_group_lurking_migrations(connection) -> bool:
    """Idempotently evolve an existing ``group_lurking_messages`` table without data loss."""
    tables = {
        row[0]
        for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name IS NOT NULL"
        )
    }
    if TABLE not in tables:
        return False
    columns = {row[1] for row in connection.execute(f"PRAGMA table_info({TABLE})")}
    changed = False
    for col_name, col_ddl in _REQUIRED_COLUMNS:
        if col_name not in columns:
            connection.execute(f"ALTER TABLE {TABLE} ADD COLUMN {col_name} {col_ddl}")
            changed = True
    return changed


def ensure_group_lurking_schema(runtime) -> None:
    """Create and migrate ``group_lurking_messages`` once per runtime (100% idempotent)."""

    def _init(connection) -> None:
        for statement in TABLE_STATEMENTS:
            connection.execute(statement)
        ensure_group_lurking_migrations(connection)
        for statement in INDEX_STATEMENTS:
            connection.execute(statement)

    ensure = getattr(runtime, "ensure_schema", None)
    if callable(ensure):
        ensure(SCHEMA_KEY, _init)
        return
    with runtime.transaction() as connection:
        _init(connection)


__all__ = [
    "SCHEMA_KEY",
    "STATEMENTS",
    "TABLE",
    "ensure_group_lurking_migrations",
    "ensure_group_lurking_schema",
]
