"""SQLite WAL schema and idempotent migrations for companion-owned vision caption & thumbnail cache."""

from __future__ import annotations

ASSETS_TABLE = "vision_caption_assets"
INDEX_TABLE = "vision_message_media_index"
SCHEMA_KEY = "vision_caption_cache.v1"

TABLE_STATEMENTS = (
    """CREATE TABLE IF NOT EXISTS vision_caption_assets (
        content_sha256 TEXT PRIMARY KEY,
        content_md5 TEXT NOT NULL DEFAULT '',
        dhash64 TEXT NOT NULL DEFAULT '',
        mime_type TEXT NOT NULL DEFAULT 'image/webp',
        width INTEGER NOT NULL DEFAULT 0,
        height INTEGER NOT NULL DEFAULT 0,
        is_sticker INTEGER NOT NULL DEFAULT 0,
        is_animated INTEGER NOT NULL DEFAULT 0,
        thumb_relpath TEXT NOT NULL DEFAULT '',
        thumb_bytes INTEGER NOT NULL DEFAULT 0,
        thumb_expires_at TEXT NOT NULL DEFAULT '',
        caption_text TEXT NOT NULL DEFAULT '',
        caption_model_key TEXT NOT NULL DEFAULT '',
        caption_status TEXT NOT NULL DEFAULT 'pending'
            CHECK(caption_status IN ('pending', 'ready', 'failed', 'skipped_sticker')),
        caption_error TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        last_hit_at TEXT NOT NULL,
        expires_at TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS vision_message_media_index (
        scope_key TEXT NOT NULL,
        route_key TEXT NOT NULL DEFAULT '',
        window_key TEXT NOT NULL DEFAULT '',
        role_binding_key TEXT NOT NULL,
        message_id TEXT NOT NULL,
        slot_index INTEGER NOT NULL DEFAULT 0,
        content_sha256 TEXT NOT NULL,
        content_md5 TEXT NOT NULL DEFAULT '',
        speaker_id TEXT NOT NULL DEFAULT '',
        is_sticker INTEGER NOT NULL DEFAULT 0,
        is_animated INTEGER NOT NULL DEFAULT 0,
        received_at TEXT NOT NULL,
        withdrawn INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY (scope_key, role_binding_key, message_id, slot_index)
    )""",
)

INDEX_STATEMENTS = (
    "CREATE INDEX IF NOT EXISTS idx_vision_assets_md5 "
    "ON vision_caption_assets(content_md5) WHERE content_md5 <> ''",
    "CREATE INDEX IF NOT EXISTS idx_vision_assets_dhash "
    "ON vision_caption_assets(dhash64) WHERE dhash64 <> ''",
    "CREATE INDEX IF NOT EXISTS idx_vision_assets_last_hit "
    "ON vision_caption_assets(last_hit_at)",
    "CREATE INDEX IF NOT EXISTS idx_vision_assets_thumb_lru "
    "ON vision_caption_assets(last_hit_at) WHERE thumb_relpath <> ''",
    "CREATE INDEX IF NOT EXISTS idx_vision_msg_sha "
    "ON vision_message_media_index(content_sha256)",
    "CREATE INDEX IF NOT EXISTS idx_vision_msg_route "
    "ON vision_message_media_index(route_key, message_id) WHERE route_key <> ''",
    "CREATE INDEX IF NOT EXISTS idx_vision_msg_window "
    "ON vision_message_media_index(window_key) WHERE window_key <> ''",
    "CREATE INDEX IF NOT EXISTS idx_vision_msg_scope_md5 "
    "ON vision_message_media_index(scope_key, role_binding_key, content_md5) "
    "WHERE content_md5 <> ''",
    "CREATE INDEX IF NOT EXISTS idx_vision_msg_scope_recent "
    "ON vision_message_media_index(scope_key, role_binding_key, received_at DESC)",
)

STATEMENTS = (*TABLE_STATEMENTS, *INDEX_STATEMENTS)

_ASSETS_COLUMNS: tuple[tuple[str, str], ...] = (
    ("content_md5", "TEXT NOT NULL DEFAULT ''"),
    ("dhash64", "TEXT NOT NULL DEFAULT ''"),
    ("mime_type", "TEXT NOT NULL DEFAULT 'image/webp'"),
    ("width", "INTEGER NOT NULL DEFAULT 0"),
    ("height", "INTEGER NOT NULL DEFAULT 0"),
    ("is_sticker", "INTEGER NOT NULL DEFAULT 0"),
    ("is_animated", "INTEGER NOT NULL DEFAULT 0"),
    ("thumb_relpath", "TEXT NOT NULL DEFAULT ''"),
    ("thumb_bytes", "INTEGER NOT NULL DEFAULT 0"),
    ("thumb_expires_at", "TEXT NOT NULL DEFAULT ''"),
    ("caption_text", "TEXT NOT NULL DEFAULT ''"),
    ("caption_model_key", "TEXT NOT NULL DEFAULT ''"),
    ("caption_status", "TEXT NOT NULL DEFAULT 'pending'"),
    ("caption_error", "TEXT NOT NULL DEFAULT ''"),
)

_INDEX_COLUMNS: tuple[tuple[str, str], ...] = (
    ("route_key", "TEXT NOT NULL DEFAULT ''"),
    ("window_key", "TEXT NOT NULL DEFAULT ''"),
    ("content_md5", "TEXT NOT NULL DEFAULT ''"),
    ("speaker_id", "TEXT NOT NULL DEFAULT ''"),
    ("is_sticker", "INTEGER NOT NULL DEFAULT 0"),
    ("is_animated", "INTEGER NOT NULL DEFAULT 0"),
    ("withdrawn", "INTEGER NOT NULL DEFAULT 0"),
)


def ensure_vision_cache_migrations(connection) -> bool:
    """Idempotently add any missing columns to existing vision cache tables."""
    tables = {
        row[0]
        for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name IS NOT NULL"
        )
    }
    changed = False
    for table_name, required in ((ASSETS_TABLE, _ASSETS_COLUMNS), (INDEX_TABLE, _INDEX_COLUMNS)):
        if table_name not in tables:
            continue
        existing = {row[1] for row in connection.execute(f"PRAGMA table_info({table_name})")}
        for col_name, col_ddl in required:
            if col_name not in existing:
                connection.execute(f"ALTER TABLE {table_name} ADD COLUMN {col_name} {col_ddl}")
                changed = True
    return changed


def ensure_vision_cache_schema(runtime) -> None:
    """Create and migrate vision cache tables once per runtime (100% idempotent)."""

    def _init(connection) -> None:
        for statement in TABLE_STATEMENTS:
            connection.execute(statement)
        ensure_vision_cache_migrations(connection)
        for statement in INDEX_STATEMENTS:
            connection.execute(statement)

    ensure = getattr(runtime, "ensure_schema", None)
    if callable(ensure):
        ensure(SCHEMA_KEY, _init)
        return
    with runtime.transaction() as connection:
        _init(connection)


__all__ = [
    "ASSETS_TABLE",
    "INDEX_TABLE",
    "SCHEMA_KEY",
    "STATEMENTS",
    "ensure_vision_cache_migrations",
    "ensure_vision_cache_schema",
]
