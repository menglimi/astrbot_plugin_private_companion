"""A V2-owned SQLite lifecycle with fail-closed schema upgrades."""

from __future__ import annotations

import asyncio
from contextlib import ExitStack, contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import datetime, timezone
import json
import logging
import os
import re
from pathlib import Path
import sqlite3
import sys
from threading import Condition, Lock, RLock, current_thread, get_ident, local, main_thread
import time
from typing import Iterator

from .sqlite_tuning import SqliteTuningProfile, active_sqlite_tuning_profile, tuning_profile
from .read_cache import RevisionReadCache
from .tuning_config import active_write_batch_window_ms
from .write_batcher import WriteBehindBatcher

from .schema import (
    SCHEMA_VERSION_V69, MIGRATION_V68_TO_V69_ID, MIGRATION_V68_TO_V69_FINGERPRINT,
    V69_MIGRATION_STATEMENTS, V69_REQUIRED_TABLES, V69_SCHEMA_STATEMENTS,
    SCHEMA_VERSION_V68, MIGRATION_V67_TO_V68_ID, MIGRATION_V67_TO_V68_FINGERPRINT,
    V68_MIGRATION_STATEMENTS, V68_REQUIRED_TABLES, V68_SCHEMA_STATEMENTS,
    SCHEMA_VERSION_V67, MIGRATION_V66_TO_V67_ID, MIGRATION_V66_TO_V67_FINGERPRINT,
    V67_MIGRATION_STATEMENTS, V67_REQUIRED_TABLES, V67_SCHEMA_STATEMENTS,
    SCHEMA_VERSION_V66, MIGRATION_V65_TO_V66_ID, MIGRATION_V65_TO_V66_FINGERPRINT,
    V66_MIGRATION_STATEMENTS, V66_REQUIRED_TABLES, V66_SCHEMA_STATEMENTS,
    SCHEMA_VERSION_V65, MIGRATION_V64_TO_V65_ID, MIGRATION_V64_TO_V65_FINGERPRINT,
    V65_MIGRATION_STATEMENTS, V65_REQUIRED_TABLES, V65_SCHEMA_STATEMENTS,
    SCHEMA_VERSION_V64, MIGRATION_V63_TO_V64_ID, MIGRATION_V63_TO_V64_FINGERPRINT,
    V64_MIGRATION_STATEMENTS, V64_REQUIRED_TABLES, V64_SCHEMA_STATEMENTS,
    SCHEMA_VERSION_V63, MIGRATION_V62_TO_V63_ID, MIGRATION_V62_TO_V63_FINGERPRINT,
    V63_MIGRATION_STATEMENTS, V63_REQUIRED_TABLES, V63_SCHEMA_STATEMENTS,
    SCHEMA_VERSION_V62, MIGRATION_V61_TO_V62_ID, MIGRATION_V61_TO_V62_FINGERPRINT,
    V62_MIGRATION_STATEMENTS, V62_REQUIRED_TABLES, V62_SCHEMA_STATEMENTS,
    SCHEMA_VERSION_V61, MIGRATION_V60_TO_V61_ID, MIGRATION_V60_TO_V61_FINGERPRINT,
    V61_MIGRATION_STATEMENTS, V61_REQUIRED_TABLES, V61_SCHEMA_STATEMENTS,
    SCHEMA_VERSION_V60, MIGRATION_V59_TO_V60_ID, MIGRATION_V59_TO_V60_FINGERPRINT,
    V60_MIGRATION_STATEMENTS, V60_REQUIRED_TABLES, V60_SCHEMA_STATEMENTS,
    SCHEMA_VERSION_V59, MIGRATION_V58_TO_V59_ID, MIGRATION_V58_TO_V59_FINGERPRINT,
    V59_MIGRATION_STATEMENTS, V59_REQUIRED_TABLES, V59_SCHEMA_STATEMENTS,
    SCHEMA_VERSION_V58, MIGRATION_V57_TO_V58_ID, MIGRATION_V57_TO_V58_FINGERPRINT,
    V58_MIGRATION_STATEMENTS, V58_REQUIRED_TABLES, V58_SCHEMA_STATEMENTS,
    SCHEMA_VERSION_V57, MIGRATION_V56_TO_V57_ID, MIGRATION_V56_TO_V57_FINGERPRINT,
    V57_MIGRATION_STATEMENTS, V57_REQUIRED_TABLES, V57_SCHEMA_STATEMENTS,
    SCHEMA_VERSION_V56, MIGRATION_V55_TO_V56_ID, MIGRATION_V55_TO_V56_FINGERPRINT,
    V56_MIGRATION_STATEMENTS, V56_REQUIRED_TABLES, V56_SCHEMA_STATEMENTS,
    SCHEMA_VERSION_V55, MIGRATION_V54_TO_V55_ID, MIGRATION_V54_TO_V55_FINGERPRINT,
    V55_MIGRATION_STATEMENTS, V55_REQUIRED_TABLES, V55_SCHEMA_STATEMENTS,
    SCHEMA_VERSION_V54, MIGRATION_V53_TO_V54_ID, MIGRATION_V53_TO_V54_FINGERPRINT,
    V54_MIGRATION_STATEMENTS, V54_REQUIRED_TABLES, V54_SCHEMA_STATEMENTS,
    SCHEMA_VERSION_V53, MIGRATION_V52_TO_V53_ID, MIGRATION_V52_TO_V53_FINGERPRINT,
    V53_MIGRATION_STATEMENTS, V53_REQUIRED_TABLES, V53_SCHEMA_STATEMENTS,
    SCHEMA_VERSION_V52, MIGRATION_V51_TO_V52_ID, MIGRATION_V51_TO_V52_FINGERPRINT,
    V52_MIGRATION_STATEMENTS, V52_REQUIRED_TABLES, V52_SCHEMA_STATEMENTS,
    SCHEMA_VERSION_V51, MIGRATION_V50_TO_V51_ID, MIGRATION_V50_TO_V51_FINGERPRINT,
    V51_MIGRATION_STATEMENTS, V51_REQUIRED_TABLES, V51_SCHEMA_STATEMENTS,
    SCHEMA_VERSION_V50, MIGRATION_V49_TO_V50_ID, MIGRATION_V49_TO_V50_FINGERPRINT,
    V50_MIGRATION_STATEMENTS, V50_REQUIRED_TABLES, V50_SCHEMA_STATEMENTS,
    SCHEMA_VERSION_V49, MIGRATION_V48_TO_V49_ID, MIGRATION_V48_TO_V49_FINGERPRINT,
    V49_MIGRATION_STATEMENTS, V49_REQUIRED_TABLES, V49_SCHEMA_STATEMENTS,
    SCHEMA_VERSION_V48, MIGRATION_V47_TO_V48_ID, MIGRATION_V47_TO_V48_FINGERPRINT,
    V48_MIGRATION_STATEMENTS, V48_REQUIRED_TABLES, V48_SCHEMA_STATEMENTS,
    SCHEMA_VERSION_V47, MIGRATION_V46_TO_V47_ID, MIGRATION_V46_TO_V47_FINGERPRINT,
    V47_MIGRATION_STATEMENTS, V47_REQUIRED_TABLES, V47_SCHEMA_STATEMENTS,
    SCHEMA_VERSION_V46, MIGRATION_V45_TO_V46_ID, MIGRATION_V45_TO_V46_FINGERPRINT,
    V46_MIGRATION_STATEMENTS, V46_REQUIRED_TABLES, V46_SCHEMA_STATEMENTS,
    SCHEMA_VERSION_V45, MIGRATION_V44_TO_V45_ID, MIGRATION_V44_TO_V45_FINGERPRINT,
    V45_MIGRATION_STATEMENTS, V45_REQUIRED_TABLES, V45_SCHEMA_STATEMENTS, PERSONA_CRAFT_TRIGGERS,
    SCHEMA_VERSION_V44, MIGRATION_V43_TO_V44_ID, MIGRATION_V43_TO_V44_FINGERPRINT,
    V44_MIGRATION_STATEMENTS, V44_REQUIRED_TABLES, V44_SCHEMA_STATEMENTS,
    SCHEMA_VERSION_V43, MIGRATION_V42_TO_V43_ID, MIGRATION_V42_TO_V43_FINGERPRINT,
    V43_MIGRATION_STATEMENTS, V43_REQUIRED_TABLES, V43_SCHEMA_STATEMENTS,
    SCHEMA_VERSION_V42, MIGRATION_V41_TO_V42_ID, MIGRATION_V41_TO_V42_FINGERPRINT,
    V42_MIGRATION_STATEMENTS, V42_REQUIRED_TABLES, V42_SCHEMA_STATEMENTS,
    SCHEMA_VERSION_V41, MIGRATION_V40_TO_V41_ID, MIGRATION_V40_TO_V41_FINGERPRINT,
    V41_MIGRATION_STATEMENTS, V41_REQUIRED_TABLES, V41_SCHEMA_STATEMENTS,
    SCHEMA_VERSION_V40, MIGRATION_V39_TO_V40_ID, MIGRATION_V39_TO_V40_FINGERPRINT,
    V40_MIGRATION_STATEMENTS, V40_REQUIRED_TABLES, V40_SCHEMA_STATEMENTS,
    SCHEMA_VERSION_V39, MIGRATION_V38_TO_V39_ID, MIGRATION_V38_TO_V39_FINGERPRINT,
    V39_MIGRATION_STATEMENTS, V39_REQUIRED_TABLES, V39_SCHEMA_STATEMENTS,
    SCHEMA_VERSION_V38, MIGRATION_V37_TO_V38_ID, MIGRATION_V37_TO_V38_FINGERPRINT,
    V38_MIGRATION_STATEMENTS, V38_REQUIRED_TABLES, V38_SCHEMA_STATEMENTS,
    SCHEMA_VERSION_V37, MIGRATION_V36_TO_V37_ID, MIGRATION_V36_TO_V37_FINGERPRINT,
    V37_MIGRATION_STATEMENTS, V37_REQUIRED_TABLES, V37_SCHEMA_STATEMENTS,
    SCHEMA_VERSION_V36, MIGRATION_V35_TO_V36_ID, MIGRATION_V35_TO_V36_FINGERPRINT,
    V36_MIGRATION_STATEMENTS, V36_REQUIRED_TABLES, V36_SCHEMA_STATEMENTS,
    SCHEMA_VERSION_V35, MIGRATION_V34_TO_V35_ID, MIGRATION_V34_TO_V35_FINGERPRINT,
    V35_MIGRATION_STATEMENTS, V35_REQUIRED_TABLES, V35_SCHEMA_STATEMENTS,
    SCHEMA_VERSION_V34, MIGRATION_V33_TO_V34_ID, MIGRATION_V33_TO_V34_FINGERPRINT,
    V34_MIGRATION_STATEMENTS, V34_REQUIRED_TABLES, V34_SCHEMA_STATEMENTS,
    SCHEMA_VERSION_V33, MIGRATION_V32_TO_V33_ID, MIGRATION_V32_TO_V33_FINGERPRINT,
    V33_MIGRATION_STATEMENTS, V33_REQUIRED_TABLES, V33_SCHEMA_STATEMENTS,
    SCHEMA_VERSION_V32, MIGRATION_V31_TO_V32_ID, MIGRATION_V31_TO_V32_FINGERPRINT,
    V32_MIGRATION_STATEMENTS, V32_REQUIRED_TABLES, V32_SCHEMA_STATEMENTS,
    SCHEMA_VERSION_V31, MIGRATION_V30_TO_V31_ID, MIGRATION_V30_TO_V31_FINGERPRINT,
    V31_MIGRATION_STATEMENTS, V31_REQUIRED_TABLES, V31_SCHEMA_STATEMENTS,
    SCHEMA_VERSION_V30, MIGRATION_V29_TO_V30_ID, MIGRATION_V29_TO_V30_FINGERPRINT,
    V30_MIGRATION_STATEMENTS, V30_REQUIRED_TABLES, V30_SCHEMA_STATEMENTS,
    SCHEMA_VERSION_V29, MIGRATION_V28_TO_V29_ID, MIGRATION_V28_TO_V29_FINGERPRINT,
    V29_MIGRATION_STATEMENTS, V29_REQUIRED_TABLES, V29_SCHEMA_STATEMENTS,
    SCHEMA_VERSION_V28, MIGRATION_V27_TO_V28_ID, MIGRATION_V27_TO_V28_FINGERPRINT,
    V28_MIGRATION_STATEMENTS, V28_REQUIRED_TABLES, V28_SCHEMA_STATEMENTS,
    SCHEMA_VERSION_V27, MIGRATION_V26_TO_V27_ID, MIGRATION_V26_TO_V27_FINGERPRINT,
    V27_MIGRATION_STATEMENTS, V27_REQUIRED_TABLES, V27_SCHEMA_STATEMENTS,
    SCHEMA_VERSION_V26, MIGRATION_V25_TO_V26_ID, MIGRATION_V25_TO_V26_FINGERPRINT,
    V26_MIGRATION_STATEMENTS, V26_REQUIRED_TABLES, V26_SCHEMA_STATEMENTS,
    SCHEMA_VERSION_V25, MIGRATION_V24_TO_V25_ID, MIGRATION_V24_TO_V25_FINGERPRINT,
    V25_MIGRATION_STATEMENTS, V25_REQUIRED_TABLES, V25_SCHEMA_STATEMENTS,
    SCHEMA_VERSION_V24, MIGRATION_V23_TO_V24_ID, MIGRATION_V23_TO_V24_FINGERPRINT,
    V24_MIGRATION_STATEMENTS, V24_REQUIRED_TABLES, V24_SCHEMA_STATEMENTS,
    SCHEMA_VERSION_V22, SCHEMA_VERSION_V23, MIGRATION_V22_TO_V23_ID, MIGRATION_V22_TO_V23_FINGERPRINT,
    V23_MIGRATION_STATEMENTS, V23_REQUIRED_TABLES, V23_SCHEMA_STATEMENTS,
    MIGRATION_V21_TO_V22_FINGERPRINT, MIGRATION_V21_TO_V22_ID,
    SCHEMA_VERSION_V21, V21_SCHEMA_STATEMENTS,
    V22_MIGRATION_STATEMENTS, V22_REQUIRED_TABLES, V22_SCHEMA_STATEMENTS,
    MIGRATION_V20_TO_V21_FINGERPRINT, MIGRATION_V20_TO_V21_ID,
    SCHEMA_VERSION_V20, V20_SCHEMA_STATEMENTS,
    V21_MIGRATION_STATEMENTS, V21_REQUIRED_TABLES, V21_SCHEMA_STATEMENTS,
    SCHEMA_VERSION_V19, V19_SCHEMA_STATEMENTS,
    MIGRATION_V19_TO_V20_ID, MIGRATION_V19_TO_V20_FINGERPRINT,
    V20_MIGRATION_STATEMENTS, V20_REQUIRED_TABLES,
    MIGRATION_V1_TO_V2_FINGERPRINT,
    MIGRATION_V1_TO_V2_ID,
    MIGRATION_V2_TO_V3_FINGERPRINT,
    MIGRATION_V2_TO_V3_ID,
    MIGRATION_V3_TO_V4_FINGERPRINT,
    MIGRATION_V3_TO_V4_ID,
    MIGRATION_V4_TO_V5_FINGERPRINT,
    MIGRATION_V4_TO_V5_ID,
    MIGRATION_V5_TO_V6_FINGERPRINT,
    MIGRATION_V5_TO_V6_ID,
    MIGRATION_V6_TO_V7_FINGERPRINT,
    MIGRATION_V6_TO_V7_ID,
    MIGRATION_V7_TO_V8_FINGERPRINT,
    MIGRATION_V7_TO_V8_ID,
    MIGRATION_V8_TO_V9_FINGERPRINT,
    MIGRATION_V8_TO_V9_ID,
    MIGRATION_V9_TO_V10_FINGERPRINT,
    MIGRATION_V9_TO_V10_ID,
    MIGRATION_V10_TO_V11_ID,
    MIGRATION_V10_TO_V11_FINGERPRINT,
    MIGRATION_V11_TO_V12_ID,
    MIGRATION_V11_TO_V12_FINGERPRINT,
    MIGRATION_V12_TO_V13_ID,
    MIGRATION_V12_TO_V13_FINGERPRINT,
    MIGRATION_V13_TO_V14_ID,
    MIGRATION_V13_TO_V14_FINGERPRINT,
    MIGRATION_V14_TO_V15_ID,
    MIGRATION_V14_TO_V15_FINGERPRINT,
    MIGRATION_V15_TO_V16_ID,
    MIGRATION_V15_TO_V16_FINGERPRINT,
    MIGRATION_V16_TO_V17_ID,
    MIGRATION_V16_TO_V17_FINGERPRINT,
    MIGRATION_V17_TO_V18_ID,
    MIGRATION_V17_TO_V18_FINGERPRINT,
    MIGRATION_V18_TO_V19_ID,
    MIGRATION_V18_TO_V19_FINGERPRINT,
    SCHEMA_VERSION_V18,
    V18_SCHEMA_STATEMENTS,
    V19_MIGRATION_STATEMENTS,
    V19_REQUIRED_TABLES,
    SCHEMA_VERSION_V19,
    V19_SCHEMA_STATEMENTS,
    MIGRATION_V19_TO_V20_ID,
    MIGRATION_V19_TO_V20_FINGERPRINT,
    V20_MIGRATION_STATEMENTS,
    SCHEMA_VERSION,
    SCHEMA_VERSION_V1,
    SCHEMA_VERSION_V2,
    SCHEMA_VERSION_V3,
    SCHEMA_VERSION_V4,
    SCHEMA_VERSION_V5,
    SCHEMA_VERSION_V6,
    SCHEMA_VERSION_V7,
    SCHEMA_VERSION_V8,
    SCHEMA_VERSION_V9,
    SCHEMA_VERSION_V10,
    SCHEMA_VERSION_V11,
    SCHEMA_VERSION_V12,
    SCHEMA_VERSION_V13,
    SCHEMA_VERSION_V14,
    SCHEMA_VERSION_V15,
    SCHEMA_VERSION_V16,
    SCHEMA_VERSION_V17,
    V1_REQUIRED_TABLES,
    V1_SCHEMA_STATEMENTS,
    V2_MIGRATION_STATEMENTS,
    V2_REQUIRED_TABLES,
    V3_MIGRATION_STATEMENTS,
    V3_REQUIRED_TABLES,
    V4_MIGRATION_STATEMENTS,
    V4_REQUIRED_TABLES,
    V5_MIGRATION_STATEMENTS,
    V5_REQUIRED_TABLES,
    V5_SCHEMA_STATEMENTS,
    V6_REQUIRED_TABLES,
    V6_TABLE_STATEMENTS,
    V6_INDEX_STATEMENTS,
    V6_SCHEMA_STATEMENTS,
    V7_MIGRATION_STATEMENTS,
    V7_REQUIRED_TABLES,
    V7_SCHEMA_STATEMENTS,
    V8_MIGRATION_STATEMENTS,
    V8_REQUIRED_TABLES,
    V8_SCHEMA_STATEMENTS,
    V9_MIGRATION_STATEMENTS,
    V9_REQUIRED_TABLES,
    V9_SCHEMA_STATEMENTS,
    V10_MIGRATION_STATEMENTS,
    V10_REQUIRED_TABLES,
    V10_SCHEMA_STATEMENTS,
    V11_MIGRATION_STATEMENTS,
    V11_REQUIRED_TABLES,
    V11_SCHEMA_STATEMENTS,
    V12_MIGRATION_STATEMENTS,
    V12_REQUIRED_TABLES,
    V12_SCHEMA_STATEMENTS,
    V13_MIGRATION_STATEMENTS,
    V13_REQUIRED_TABLES,
    V13_SCHEMA_STATEMENTS,
    V14_MIGRATION_STATEMENTS,
    V14_REQUIRED_TABLES,
    V14_SCHEMA_STATEMENTS,
    V15_MIGRATION_STATEMENTS,
    V15_REQUIRED_TABLES,
    V15_SCHEMA_STATEMENTS,
    V16_MIGRATION_STATEMENTS,
    V16_REQUIRED_TABLES,
    V16_SCHEMA_STATEMENTS,
    V17_MIGRATION_STATEMENTS,
    V17_REQUIRED_TABLES,
    V17_SCHEMA_STATEMENTS,
    V18_MIGRATION_STATEMENTS,
    V18_REQUIRED_TABLES,
    SCHEMA_STATEMENTS,
)


class StorageOpenError(RuntimeError):
    """The V2 store could not be opened or did not match the requested installation."""


class StorageReaderBusyError(StorageOpenError):
    """All read connections remained occupied past the acquisition deadline."""


class StorageWriterBusyError(StorageOpenError):
    """The writer lock remained held past the acquisition deadline."""


class StorageTransactionNestingError(StorageOpenError):
    """A durable receipt requires ownership of the actual outer COMMIT."""


class StoragePathError(ValueError):
    """The proposed V2 data root violates the source/data isolation boundary."""


LEGACY_PLUGIN_DIRECTORY_NAMES = frozenset(
    {
        "astrbot_plugin_private_companion",
        "astrbot_plugin_remember_you",
    }
)

logger = logging.getLogger(__name__)


def _running_task_key():
    """Identity of the coroutine that owns a synchronous storage call.

    ``asyncio.current_task`` succeeds only on a thread that is currently
    driving an event loop, which is exactly the thread whose blocking we must
    contain. Worker threads return ``None`` and keep the historical behavior.
    """
    try:
        return asyncio.current_task()
    except RuntimeError:
        return None


SYNC_SQLITE_GUARD_ENV_VAR = "COMPANION_GUARD_SYNC_SQLITE_MAIN_THREAD"
_SYNC_SQLITE_GUARD_MODES = frozenset(("off", "warn", "raise"))
_SYNC_SQLITE_GUARD_OVERRIDE: ContextVar[str | None] = ContextVar(
    "companion_sync_sqlite_guard_mode",
    default=None,
)


def _resolve_sync_sqlite_guard_mode() -> str:
    override = _SYNC_SQLITE_GUARD_OVERRIDE.get()
    if override is not None:
        return override
    raw = os.environ.get(SYNC_SQLITE_GUARD_ENV_VAR)
    if not raw:
        return "off"
    normalized = raw.strip().lower()
    return normalized if normalized in _SYNC_SQLITE_GUARD_MODES else "off"


@contextmanager
def guard_main_thread_sync_sqlite(mode: str = "raise") -> Iterator[str]:
    """Temporarily set the main-thread synchronous SQLite guard mode.

    Supported modes are ``"off"``, ``"warn"``, and ``"raise"``. Uses a
    ``ContextVar`` so tests can safely nest overrides and always restore the
    prior setting on exit.
    """
    normalized = str(mode).strip().lower()
    if normalized not in _SYNC_SQLITE_GUARD_MODES:
        raise ValueError(
            f"Invalid sync SQLite guard mode {mode!r}; expected one of 'off', 'warn', or 'raise'"
        )
    token = _SYNC_SQLITE_GUARD_OVERRIDE.set(normalized)
    try:
        yield normalized
    finally:
        _SYNC_SQLITE_GUARD_OVERRIDE.reset(token)


def _format_sync_sqlite_caller(*, max_frames: int = 10) -> tuple[str, str]:
    frame = sys._getframe(1)
    while frame is not None and Path(frame.f_code.co_filename).name in {"runtime.py", "contextlib.py"}:
        frame = frame.f_back
    if frame is None:
        frame = sys._getframe(1)
    caller = f"{Path(frame.f_code.co_filename).name}:{frame.f_lineno}:{frame.f_code.co_name}"
    frames: list[str] = []
    cursor = frame
    while cursor is not None and len(frames) < max_frames:
        frames.append(f"{Path(cursor.f_code.co_filename).name}:{cursor.f_lineno}({cursor.f_code.co_name})")
        cursor = cursor.f_back
    return caller, " <- ".join(frames)


def _guard_main_thread_sync_sqlite(operation: str) -> None:
    """Detect synchronous SQLite calls executed on the main thread inside a running asyncio loop.

    Defaults to ``off`` for zero production runtime overhead. Worker threads
    (``asyncio.to_thread`` / ``ThreadPoolExecutor``) and synchronous startup
    paths without a running event loop are always permitted.
    """
    mode = _resolve_sync_sqlite_guard_mode()
    if mode == "off":
        return
    if current_thread() is not main_thread():
        return
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return
    caller, stack_summary = _format_sync_sqlite_caller()
    if mode == "raise":
        raise RuntimeError(
            f"Synchronous SQLite '{operation}' called on the main thread while an asyncio "
            f"event loop is running (caller={caller}). "
            f"Offload via asyncio.to_thread() or read_*_async()."
        )
    logger.warning(
        "V2 SQLite main-thread sync guard mode=warn operation=%s caller=%s thread=%s stack=%s",
        operation,
        caller,
        current_thread().name,
        stack_summary,
    )


@dataclass(frozen=True, slots=True)
class _PublishedEpochState:
    """Immutable committed epoch snapshot read lock-free by ``RevisionReadCache``."""

    write_epoch: int
    external_version: int
    expected_probe_dv: int | None
    schema_mutation_epoch: int
    rollback_epoch: int
    table_write_epochs: dict[str, int]
    table_mutation_epochs: dict[str, int]


@dataclass(slots=True)
class _SlowOperationLogState:
    """One rate-limit window for a single (operation, caller) key.

    ``emitted_at`` is when this window's WARNING line was written. ``suppressed``
    counts slow events folded into this window and never logged; ``max_elapsed_ms``
    is the worst duration among those same events. A zero ``max_elapsed_ms`` is
    the invariant that no line was swallowed yet, because every duration here is
    positive (it already cleared SLOW_OPERATION_SECONDS).
    """

    emitted_at: float
    suppressed: int = 0
    max_elapsed_ms: int = 0


CONFIGURATION_STORE_STATEMENTS = (
    """CREATE TABLE IF NOT EXISTS runtime_metadata (
        key TEXT PRIMARY KEY NOT NULL,
        value TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS operations (
        operation_id TEXT PRIMARY KEY NOT NULL,
        owner TEXT NOT NULL,
        installation_id TEXT NOT NULL,
        platform TEXT NOT NULL,
        scope_kind TEXT NOT NULL,
        native_scope_id TEXT NOT NULL,
        bot_id TEXT NOT NULL DEFAULT '',
        account_id TEXT NOT NULL DEFAULT '',
        conversation_id TEXT NOT NULL DEFAULT '',
        session_id TEXT NOT NULL DEFAULT '',
        lineage_id TEXT NOT NULL,
        operation_revision INTEGER NOT NULL CHECK (operation_revision > 0),
        idempotency_key TEXT NOT NULL,
        parameter_hash TEXT NOT NULL,
        state TEXT NOT NULL CHECK (state IN ('accepted', 'completed', 'unknown')),
        commit_state TEXT NOT NULL CHECK (commit_state IN ('committed', 'not_committed', 'unknown')),
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        UNIQUE(owner, installation_id, platform, scope_kind, native_scope_id,
               bot_id, account_id, conversation_id, session_id, idempotency_key)
    )""",
    """CREATE TABLE IF NOT EXISTS configuration_targets (
        target_key TEXT PRIMARY KEY NOT NULL,
        target_json TEXT NOT NULL,
        revision INTEGER NOT NULL CHECK (revision >= 0),
        updated_at TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS configuration_values (
        target_key TEXT NOT NULL,
        field_id TEXT NOT NULL,
        value_json TEXT NOT NULL,
        revision INTEGER NOT NULL CHECK (revision > 0),
        PRIMARY KEY(target_key, field_id),
        FOREIGN KEY(target_key) REFERENCES configuration_targets(target_key)
    )""",
    """CREATE TABLE IF NOT EXISTS configuration_changes (
        sequence INTEGER PRIMARY KEY AUTOINCREMENT,
        operation_id TEXT UNIQUE NOT NULL,
        target_key TEXT NOT NULL,
        group_id TEXT NOT NULL,
        changed INTEGER NOT NULL CHECK (changed IN (0, 1)),
        result_json TEXT NOT NULL,
        created_at TEXT NOT NULL,
        FOREIGN KEY(operation_id) REFERENCES operations(operation_id),
        FOREIGN KEY(target_key) REFERENCES configuration_targets(target_key)
    )""",
    "CREATE INDEX IF NOT EXISTS configuration_changes_target_idx "
    "ON configuration_changes(target_key, group_id, changed, sequence)",
    """CREATE TABLE IF NOT EXISTS configuration_consumers (
        consumer_id TEXT PRIMARY KEY NOT NULL,
        generation INTEGER NOT NULL CHECK (generation > 0),
        started_sequence INTEGER NOT NULL CHECK (started_sequence >= 0)
    )""",
    """CREATE TABLE IF NOT EXISTS configuration_applications (
        target_key TEXT NOT NULL,
        group_id TEXT NOT NULL,
        consumer_id TEXT NOT NULL,
        generation INTEGER NOT NULL CHECK (generation > 0),
        resolution_token TEXT NOT NULL,
        state TEXT NOT NULL CHECK (state IN ('applied', 'failed')),
        adopted_values_json TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        PRIMARY KEY(target_key, group_id, consumer_id),
        FOREIGN KEY(consumer_id) REFERENCES configuration_consumers(consumer_id)
    )""",
)


# Newer releases may append defaulted columns without changing semantics.  The
# data root is allowed to stay at one of these additive versions when an older
# code package is loaded; rejecting it strands an otherwise readable database.
FORWARD_COMPATIBLE_SCHEMA_VERSIONS = frozenset({
    "companion-v2.storage.v69",
    "companion-v2.storage.v70",
    "companion-v2.storage.v71",
})

# The early local builds used these same version numbers before the upstream
# scope backfill was finalized. Keep existing migration records intact.
_V69_LOCAL_INDEX_ONLY_FINGERPRINT = "f582d1f16d10927f376cd977bb60cd915c6bd7eb3ee5169df5effeafb7bfdb03"
_EARLY_V70_MIGRATIONS = (
    (MIGRATION_V68_TO_V69_ID, SCHEMA_VERSION_V68, SCHEMA_VERSION_V69,
     "18d7f090a08f774f9d3fdbfddc0afe891bb756d71d461a9655fad30cf881b455"),
    ("companion-v2.storage.v69-to-v70", SCHEMA_VERSION_V69, "companion-v2.storage.v70",
     "217928112622d21f5cfb55b084a8050782a5a14b93e4c8062b1efa677ba56ebd"),
)


def table_exists(runtime: object, table_name: str) -> bool:
    """Return whether *table_name* exists on *runtime*, using the runtime cache when available."""
    checker = getattr(runtime, "has_table", None)
    if callable(checker):
        return bool(checker(table_name))
    reader = getattr(runtime, "read_one", None)
    if callable(reader):
        return reader(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
            (table_name,),
        ) is not None
    read_all = getattr(runtime, "read_all", None)
    if callable(read_all):
        return bool(read_all(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
            (table_name,),
        ))
    return False


class _WriteTrackedCursor(sqlite3.Cursor):
    def execute(self, sql: str, *args):
        return self.connection._run_tracked(super().execute, sql, *args)

    def executemany(self, sql: str, seq_of_parameters, /):
        return self.connection._run_tracked(super().executemany, sql, seq_of_parameters)


_REPLACE_SQL_RE = re.compile(r"\b(?:INSERT\s+OR\s+REPLACE|REPLACE\s+INTO)\b", re.IGNORECASE)


class _WriteTrackedConnection(sqlite3.Connection):
    """SQLite writer connection that keeps statement caching enabled while tracking table writes.

    SQLite invokes its authorizer callback only when preparing an uncached
    statement.  Recording each statement's authorizer-verified target tables in
    a bounded LRU map (4x larger than ``cached_statements``) lets cached hits
    replay exact per-table write epochs in O(1) without disabling prepared
    statement reuse.
    """

    _WRITE_PLAN_MAX_ENTRIES = 512

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._sql_write_plan: dict[str, tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...], bool] | None] = {}
        self._auth_prepare_count = 0
        self._prepare_writes: list[str] = []
        self._prepare_mutations: list[str] = []
        self._prepare_schema_tables: list[str] = []
        self._prepare_had_schema = False
        self._tracking_enabled = False
        self._write_epochs: dict[str, int] | None = None
        self._mutation_epochs: dict[str, int] | None = None
        self._on_schema_mutation = None

    def attach_write_tracker(
        self,
        *,
        epochs: dict[str, int],
        mutation_epochs: dict[str, int] | None = None,
        on_schema_mutation,
        write_actions: frozenset[int],
        mutation_actions: frozenset[int] = frozenset(),
        schema_actions: frozenset[int],
    ) -> None:
        self._write_epochs = epochs
        self._mutation_epochs = mutation_epochs
        self._on_schema_mutation = on_schema_mutation

        def _authorizer(
            action: int,
            arg1: str | None,
            _arg2: str | None,
            _db: str | None,
            _src: str | None,
        ) -> int:
            self._auth_prepare_count += 1
            if action in write_actions:
                if arg1:
                    table = arg1.lower()
                    self._prepare_writes.append(table)
                    if self._tracking_enabled:
                        epochs[table] = epochs.get(table, 0) + 1
                    if action in mutation_actions:
                        self._prepare_mutations.append(table)
                        if self._tracking_enabled and mutation_epochs is not None:
                            mutation_epochs[table] = mutation_epochs.get(table, 0) + 1
            elif action in schema_actions:
                self._prepare_had_schema = True
                if arg1:
                    table = arg1.lower()
                    self._prepare_schema_tables.append(table)
                if self._tracking_enabled:
                    on_schema_mutation()
                    if arg1:
                        table = arg1.lower()
                        epochs[table] = epochs.get(table, 0) + 1
                        if mutation_epochs is not None:
                            mutation_epochs[table] = mutation_epochs.get(table, 0) + 1
            return sqlite3.SQLITE_OK

        self.set_authorizer(_authorizer)

    def enable_write_tracking(self) -> None:
        self._tracking_enabled = True

    def _run_tracked(self, runner, sql: str, *args):
        auth_before = self._auth_prepare_count
        self._prepare_writes.clear()
        self._prepare_mutations.clear()
        self._prepare_schema_tables.clear()
        self._prepare_had_schema = False
        try:
            return runner(sql, *args)
        finally:
            plan_map = self._sql_write_plan
            if self._auth_prepare_count != auth_before:
                mutations = list(self._prepare_mutations)
                if self._prepare_writes and _REPLACE_SQL_RE.search(sql):
                    already = set(mutations)
                    for table in self._prepare_writes:
                        if table not in already:
                            mutations.append(table)
                            already.add(table)
                            if self._tracking_enabled and self._mutation_epochs is not None:
                                self._mutation_epochs[table] = self._mutation_epochs.get(table, 0) + 1
                if self._prepare_writes or mutations or self._prepare_schema_tables or self._prepare_had_schema:
                    plan: tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...], bool] | None = (
                        tuple(self._prepare_writes),
                        tuple(mutations),
                        tuple(self._prepare_schema_tables),
                        self._prepare_had_schema,
                    )
                else:
                    plan = None
                if sql in plan_map:
                    del plan_map[sql]
                elif len(plan_map) >= self._WRITE_PLAN_MAX_ENTRIES:
                    del plan_map[next(iter(plan_map))]
                plan_map[sql] = plan
            elif self._tracking_enabled:
                plan = plan_map.get(sql)
                if len(plan_map) > StorageRuntime.WRITER_CACHED_STATEMENTS and sql in plan_map:
                    plan_map[sql] = plan_map.pop(sql)
                if plan is not None and self._write_epochs is not None:
                    writes, mutations, schema_tables, had_schema = plan
                    epochs = self._write_epochs
                    mut_epochs = self._mutation_epochs
                    for table in writes:
                        epochs[table] = epochs.get(table, 0) + 1
                    if mut_epochs is not None:
                        for table in mutations:
                            mut_epochs[table] = mut_epochs.get(table, 0) + 1
                    if had_schema:
                        if self._on_schema_mutation is not None:
                            self._on_schema_mutation()
                        for table in schema_tables:
                            epochs[table] = epochs.get(table, 0) + 1
                            if mut_epochs is not None:
                                mut_epochs[table] = mut_epochs.get(table, 0) + 1

    def cursor(self, factory=None):
        if factory is None:
            return super().cursor(_WriteTrackedCursor)
        return super().cursor(factory)

    def execute(self, sql: str, *args):
        return self.cursor().execute(sql, *args)

    def executemany(self, sql: str, seq_of_parameters, /):
        return self.cursor().executemany(sql, seq_of_parameters)


class StorageRuntime:
    """Own the V2 database connection; repositories never open their own connection."""

    DATABASE_FILENAME = "companion-v2.sqlite3"
    WRITER_CACHED_STATEMENTS = 128
    _CONFIGURATION_WAL_TRUNCATE_MIN_BYTES = 256 * 1024
    SLOW_OPERATION_SECONDS = 2.0
    READER_POOL_WAIT_SECONDS = 5.0
    # A synchronous read executed from an async coroutine runs on the event-loop
    # thread. Waiting there freezes every other task, so it fails fast instead
    # of reproducing the historical 30-114 s whole-bot stalls.
    EVENT_LOOP_READER_WAIT_SECONDS = 0.5
    EVENT_LOOP_WRITE_WAIT_SECONDS = 0.75
    # A closing runtime must not wait forever for a leaked snapshot reader.
    CLOSE_DRAIN_TIMEOUT_SECONDS = 5.0
    READER_POOL_WARNING_INTERVAL_SECONDS = 60.0
    SLOW_TRANSACTION_BODY_WARNING_SECONDS = 5.0
    # Same window as the two rate-limited diagnostics this repository already
    # trusts: ProactiveScheduler._write_diagnostic(minimum_interval=60) and
    # report_slow_native_lookup (NATIVE_LOOKUP_SLOW_LOG_INTERVAL_SECONDS = 60).
    # A five-minute window keeps a hot slow query to one line per five minutes
    # per call site; a transaction body that is merely doing Python work is
    # logged separately at INFO instead of flooding the WARNING channel.
    SLOW_OPERATION_LOG_INTERVAL_SECONDS = 300.0
    # Keys are (operation, caller) pairs and callers come from shipped source: a
    # measured 1610 transaction/read_one/read_all/read_snapshot call sites in this
    # tree today. The cap therefore sits above the normal bound so it can only
    # bite on call sites added by extensions; past it the oldest window is
    # dropped, which at worst costs one extra warning line for that key.
    SLOW_OPERATION_LOG_MAX_KEYS = 2048
    # The audit behind this file could name ``read_all`` but not the statement
    # inside a 26 s stall, because the warning carried no SQL: finding the query
    # meant re-deriving the call sites by hand. The statement is code, never its
    # parameters, so it is safe to log and it is what makes the next stall name
    # itself. Truncated so one slow event stays one line.
    SLOW_OPERATION_STATEMENT_CHARS = 160
    OPTIMIZE_INTERVAL_SECONDS = 21600.0
    OPTIMIZE_ANALYSIS_LIMIT = 400
    _PERFORMANCE_INDEX_STATEMENTS = (
        (
            "conversation_native_turns",
            "idx_delivery_audit_turn_time",
            "CREATE INDEX IF NOT EXISTS idx_delivery_audit_turn_time "
            "ON conversation_native_turns(observed_at)",
        ),
        (
            "conversation_native_sends",
            "idx_delivery_audit_send_turn",
            "CREATE INDEX IF NOT EXISTS idx_delivery_audit_send_turn "
            "ON conversation_native_sends(turn_id, sent_at)",
        ),
        (
            "background_deliveries",
            "idx_delivery_audit_background_time",
            "CREATE INDEX IF NOT EXISTS idx_delivery_audit_background_time "
            "ON background_deliveries(COALESCE(delivered_at, dispatched_at, ''))",
        ),
        (
            "inbound_no_replies",
            "idx_delivery_audit_inbound_time",
            "CREATE INDEX IF NOT EXISTS idx_delivery_audit_inbound_time ON inbound_no_replies(observed_at)",
        ),
        (
            "execution_tasks",
            "idx_execution_tasks_origin_kind_id",
            "CREATE INDEX IF NOT EXISTS idx_execution_tasks_origin_kind_id "
            "ON execution_tasks(origin_key, kind, task_id)",
        ),
        (
            "execution_tasks",
            "idx_execution_tasks_kind_state_created",
            "CREATE INDEX IF NOT EXISTS idx_execution_tasks_kind_state_created "
            "ON execution_tasks(kind, state, created_at DESC, task_id DESC)",
        ),
        (
            "execution_tasks",
            "idx_execution_qzone_image_recent",
            "CREATE INDEX IF NOT EXISTS idx_execution_qzone_image_recent "
            "ON execution_tasks(created_at DESC, task_id DESC) "
            "WHERE kind = 'qzone.life_image' AND state = 'succeeded'",
        ),
        (
            "conversation_batches",
            "idx_conversation_batches_group_role",
            "CREATE INDEX IF NOT EXISTS idx_conversation_batches_group_role "
            "ON conversation_batches(json_extract(context_json, '$.role_binding')) "
            "WHERE json_extract(context_json, '$.audience.scope.kind') = 'group'",
        ),
        (
            "sources",
            "idx_sources_owner_inst_state",
            "CREATE INDEX IF NOT EXISTS idx_sources_owner_inst_state "
            "ON sources(owner, installation_id, state)",
        ),
        (
            "astrbot_core_reply_observations",
            "idx_core_reply_role_watermark",
            "CREATE INDEX IF NOT EXISTS idx_core_reply_role_watermark "
            "ON astrbot_core_reply_observations(role_key, received_at, revision, observed_at)",
        ),
        (
            "astrbot_core_reply_observations",
            "idx_core_reply_context_key",
            "CREATE INDEX IF NOT EXISTS idx_core_reply_context_key "
            "ON astrbot_core_reply_observations(context_key)",
        ),
        (
            "proactive_contacts",
            "idx_proactive_judge_pending",
            "CREATE INDEX IF NOT EXISTS idx_proactive_judge_pending "
            "ON proactive_contacts(task_id) "
            "WHERE json_extract(record_json, '$.decision') = 'judge_pending'",
        ),
        (
            "execution_events",
            "idx_execution_events_observed",
            "CREATE INDEX IF NOT EXISTS idx_execution_events_observed "
            "ON execution_events(observed_at, task_id)",
        ),
        (
            "background_deliveries",
            "idx_background_deliveries_owner_source_ref",
            "CREATE INDEX IF NOT EXISTS idx_background_deliveries_owner_source_ref "
            "ON background_deliveries(owner, json_extract(request_json, '$.source_ref'), state)",
        ),
        (
            "operations",
            "idx_operations_owner_created",
            "CREATE INDEX IF NOT EXISTS idx_operations_owner_created "
            "ON operations(owner, created_at DESC)",
        ),
        (
            "runtime_metadata",
            "idx_runtime_metadata_core_tool_task",
            "CREATE INDEX IF NOT EXISTS idx_runtime_metadata_core_tool_task "
            "ON runtime_metadata("
            "json_extract(value, '$.action'), "
            "json_extract(value, '$.origin_key'), "
            "json_extract(value, '$.state'), "
            "json_extract(value, '$.task_id')) "
            "WHERE key >= 'astrbot.core-tool.' AND key < 'astrbot.core-tool/' AND json_valid(value)",
        ),
        (
            "execution_tasks",
            "idx_execution_tasks_origin_kind_created",
            "CREATE INDEX IF NOT EXISTS idx_execution_tasks_origin_kind_created "
            "ON execution_tasks(origin_key, kind, created_at DESC, task_id)",
        ),
        (
            "proactive_contacts",
            "idx_proactive_contacts_origin_voice_recent",
            "CREATE INDEX IF NOT EXISTS idx_proactive_contacts_origin_voice_recent "
            "ON proactive_contacts(origin_key, created_at DESC) "
            "WHERE json_extract(record_json, '$.voice') IS NOT NULL",
        ),
        (
            "proactive_contacts",
            "idx_proactive_contacts_origin_poke_recent",
            "CREATE INDEX IF NOT EXISTS idx_proactive_contacts_origin_poke_recent "
            "ON proactive_contacts(origin_key, created_at DESC) "
            "WHERE json_extract(record_json, '$.poke') IS NOT NULL",
        ),
        (
            "laya_decision_events",
            "laya_decision_events_observed_idx",
            "CREATE INDEX IF NOT EXISTS laya_decision_events_observed_idx "
            "ON laya_decision_events(observed_at DESC, status)",
        ),
        (
            "runtime_metadata",
            "idx_runtime_metadata_account_link_delivery",
            "CREATE INDEX IF NOT EXISTS idx_runtime_metadata_account_link_delivery "
            "ON runtime_metadata("
            "json_extract(value, '$.target_key'), "
            "json_extract(value, '$.at') DESC, "
            "json_extract(value, '$.state')) "
            "WHERE key >= 'account-link-delivery:' AND key < 'account-link-delivery;' AND json_valid(value)",
        ),
        (
            "background_deliveries",
            "idx_background_deliveries_origin_unresolved",
            "CREATE INDEX IF NOT EXISTS idx_background_deliveries_origin_unresolved "
            "ON background_deliveries(origin_key, owner, dispatched_at) "
            "WHERE state IN ('dispatched', 'accepted', 'unknown')",
        ),
        (
            "background_deliveries",
            "idx_background_deliveries_owner_source_seq",
            "CREATE INDEX IF NOT EXISTS idx_background_deliveries_owner_source_seq "
            "ON background_deliveries("
            "owner, json_extract(request_json, '$.source_ref'), "
            "COALESCE(json_extract(request_json, '$.sequence'), 0))",
        ),
        (
            "conversation_batches",
            "idx_conversation_batches_private_role_created",
            "CREATE INDEX IF NOT EXISTS idx_conversation_batches_private_role_created "
            "ON conversation_batches("
            "json_extract(context_json, '$.role_binding.role.subject_id'), "
            "json_extract(context_json, '$.role_binding.scope.bot_id'), "
            "json_extract(context_json, '$.role_binding.scope.installation_id'), "
            "created_at DESC) "
            "WHERE json_extract(context_json, '$.role_binding.scope.kind') = 'private'",
        ),
        (
            "role_activities",
            "idx_role_activities_owner_state_updated",
            "CREATE INDEX IF NOT EXISTS idx_role_activities_owner_state_updated "
            "ON role_activities(owner_key, state, updated_at DESC, activity_id DESC)",
        ),
        (
            "role_activity_revisions",
            "idx_role_activity_revisions_owner_scope",
            "CREATE INDEX IF NOT EXISTS idx_role_activity_revisions_owner_scope "
            "ON role_activity_revisions(owner_key, json_extract(record_json, '$.scope'))",
        ),
        (
            "role_growth_revisions",
            "idx_role_growth_revisions_owner_scope",
            "CREATE INDEX IF NOT EXISTS idx_role_growth_revisions_owner_scope "
            "ON role_growth_revisions(owner_key, json_extract(record_json, '$.scope'))",
        ),
        (
            "role_journals",
            "idx_role_journals_owner_scope_key",
            "CREATE INDEX IF NOT EXISTS idx_role_journals_owner_scope_key "
            "ON role_journals(owner_key, json_extract(context_json, '$.scope'), kind, local_date)",
        ),
        (
            "role_journal_operations",
            "idx_role_journal_ops_owner_key_action",
            "CREATE INDEX IF NOT EXISTS idx_role_journal_ops_owner_key_action "
            "ON role_journal_operations("
            "owner_key, json_extract(result_json, '$.head.key.kind'), "
            "json_extract(result_json, '$.head.key.local_date')) "
            "WHERE json_extract(result_json, '$.action') IN ('save', 'delete', 'restore')",
        ),
    )

    _STARTUP_WAL_TRUNCATE_MIN_BYTES = 8 * 1024 * 1024
    _TABLE_WRITE_ACTIONS = frozenset((
        sqlite3.SQLITE_INSERT,
        sqlite3.SQLITE_UPDATE,
        sqlite3.SQLITE_DELETE,
    ))
    _TABLE_MUTATION_ACTIONS = frozenset((
        sqlite3.SQLITE_UPDATE,
        sqlite3.SQLITE_DELETE,
    ))
    _SCHEMA_MUTATION_ACTIONS = frozenset((
        sqlite3.SQLITE_CREATE_TABLE,
        sqlite3.SQLITE_DROP_TABLE,
        sqlite3.SQLITE_ALTER_TABLE,
        sqlite3.SQLITE_ATTACH,
        sqlite3.SQLITE_DETACH,
    ))

    def __init__(self, *, data_root: Path, installation_id: str) -> None:
        if not installation_id or installation_id != installation_id.strip():
            raise StoragePathError("installation_id must be a non-blank opaque string")
        self._data_root = _validate_data_root(data_root)
        self._installation_id = installation_id
        self._database_path = self._data_root / self.DATABASE_FILENAME
        self._connection: sqlite3.Connection | None = None
        self._lock = RLock()
        self._tuning_profile: SqliteTuningProfile = active_sqlite_tuning_profile()
        self._reader_pool_size: int = self._tuning_profile.reader_pool_size
        self._read_snapshot_diagnostics = local()
        self._read_connections = local()
        self._reader_condition = Condition()
        # Shared pool of read-only WAL connections scaled to host RAM and CPU.
        self._idle_readers: list[sqlite3.Connection] = []
        self._all_readers: list[sqlite3.Connection] = []
        self._reader_generation = 0
        self._reader_generations: dict[int, int] = {}
        self._creating_readers = 0
        self._active_readers = 0
        self._reader_closing = False
        self._last_reader_pool_warning = float("-inf")
        self._meta_cache_lock = Lock()
        self._table_exists_cache: dict[str, tuple[bool, int]] = {}
        self._unhashed_context_cache: dict[tuple[str, str], tuple[int, int, int, bool]] = {}
        self._initialized_schemas: set[str] = set()
        self._write_epoch = 0
        self._table_write_epochs: dict[str, int] = {}
        self._table_mutation_epochs: dict[str, int] = {}
        self._schema_mutation_epoch = 0
        self._epoch_seq = 0
        self._dv_lock = Lock()
        self._dv_conn: sqlite3.Connection | None = None
        self._known_writer_dv: int | None = None
        self._external_version = 0
        self._published_epoch_state = _PublishedEpochState(
            write_epoch=0,
            external_version=0,
            expected_probe_dv=None,
            schema_mutation_epoch=0,
            rollback_epoch=0,
            table_write_epochs={},
            table_mutation_epochs={},
        )
        self._last_optimize_at = 0.0
        self._schema_indexes_changed = False
        self._savepoint_sequence = 0
        self._slow_operation_log_state: dict[tuple[str, str], _SlowOperationLogState] = {}
        # A plain Lock, not the connection RLock: _report_slow_operation runs
        # after the connection lock is released, so the two never nest and this
        # lock can never be held while a caller waits on SQLite.
        self._slow_operation_log_lock = Lock()
        # Test seam: the rate limit reads monotonic time, and a test must be able
        # to advance it without patching the shared time module.
        self._slow_operation_clock = time.monotonic
        self._write_depth = 0
        self._write_owner_thread_id: int | None = None
        self._transaction_rollback_epoch = 0
        self._configuration_only = False
        self._configuration_store: StorageRuntime | None = None
        self._read_cache = RevisionReadCache(self)
        self._write_batcher = WriteBehindBatcher(
            self,
            window_seconds=active_write_batch_window_ms() / 1000.0,
        )

    @property
    def tuning_profile(self) -> SqliteTuningProfile:
        return self._tuning_profile

    @property
    def reader_pool_size(self) -> int:
        return self._reader_pool_size

    @property
    def write_epoch(self) -> int:
        """Monotonic commit counter; cheap key for request-scoped caches."""
        return self._write_epoch

    @property
    def read_cache(self) -> RevisionReadCache:
        return self._read_cache

    def invalidate_read_cache(self) -> None:
        """Drop all cached revision-keyed read projections on this runtime."""
        self._read_cache.clear()
        config_store = self._configuration_store
        if config_store is not None and config_store is not self:
            config_store.invalidate_read_cache()

    def _snapshot_diagnostic_map(self):
        state = self._read_snapshot_diagnostics
        mapping = getattr(state, "currents", None)
        if mapping is None:
            mapping = state.currents = {}
        return state, mapping

    def _current_snapshot_diagnostic(self):
        """Diagnostics for the calling task, never a sibling on the same thread."""
        mapping = getattr(self._read_snapshot_diagnostics, "currents", None)
        if not mapping:
            return None
        return mapping.get(_running_task_key())

    def current_read_snapshot(self):
        """The innermost read snapshot owned by the calling task, if any."""
        return self._current_snapshot_diagnostic()

    def apply_tuning_profile(
        self,
        profile: SqliteTuningProfile,
        *,
        write_batch_window_ms: int | None = None,
    ) -> dict[str, int | str]:
        """Hot-apply SQLite PRAGMAs, reader-pool capacity, and batcher window without downtime.

        Idle readers from previous generations are closed immediately; active
        readers finish their current read uninterrupted and are recycled upon
        release.
        """
        retired_readers: list[sqlite3.Connection] = []
        new_pool_size = max(1, int(profile.reader_pool_size))
        with self._lock:
            self._tuning_profile = profile
            self._reader_pool_size = new_pool_size
            connection = self._connection
            if connection is not None and not connection.in_transaction:
                connection.execute(f"PRAGMA synchronous = {profile.effective_synchronous()}")
                connection.execute(f"PRAGMA journal_size_limit = {int(profile.journal_size_limit)}")
                connection.execute(f"PRAGMA cache_size = -{int(profile.cache_size_kib)}")
                connection.execute(f"PRAGMA mmap_size = {int(profile.mmap_size)}")
            with self._reader_condition:
                self._reader_generation += 1
                generation = self._reader_generation
                if self._idle_readers:
                    idle_set = set(self._idle_readers)
                    retired_readers.extend(self._idle_readers)
                    self._idle_readers.clear()
                    self._all_readers = [conn for conn in self._all_readers if conn not in idle_set]
                    for conn in retired_readers:
                        self._reader_generations.pop(id(conn), None)
                self._reader_condition.notify_all()
            config_store = self._configuration_store
        for reader in retired_readers:
            try:
                reader.close()
            except sqlite3.Error:
                pass
        if write_batch_window_ms is not None:
            self._write_batcher.configure(window_ms=write_batch_window_ms)
        if config_store is not None:
            config_store.apply_tuning_profile(profile, write_batch_window_ms=write_batch_window_ms)
        return {
            "tier": profile.tier,
            "reader_pool_size": new_pool_size,
            "reader_generation": generation,
            "retired_idle_readers": len(retired_readers),
            "synchronous": profile.effective_synchronous(),
        }

    def _install_write_tracker(self, connection: sqlite3.Connection) -> None:
        """Enable per-table in-process write tracking on the writer connection."""
        if isinstance(connection, _WriteTrackedConnection):
            connection.enable_write_tracking()
            return
        write_actions = self._TABLE_WRITE_ACTIONS
        mutation_actions = self._TABLE_MUTATION_ACTIONS
        schema_actions = self._SCHEMA_MUTATION_ACTIONS
        epochs = self._table_write_epochs
        mutation_epochs = self._table_mutation_epochs

        def _authorizer(action: int, arg1: str | None, _arg2: str | None, _db: str | None, _src: str | None) -> int:
            if action in write_actions:
                if arg1:
                    table = arg1.lower()
                    epochs[table] = epochs.get(table, 0) + 1
                    if action in mutation_actions:
                        mutation_epochs[table] = mutation_epochs.get(table, 0) + 1
            elif action in schema_actions:
                self._schema_mutation_epoch += 1
                if arg1:
                    table = arg1.lower()
                    epochs[table] = epochs.get(table, 0) + 1
                    mutation_epochs[table] = mutation_epochs.get(table, 0) + 1
            return sqlite3.SQLITE_OK

        connection.set_authorizer(_authorizer)

    def _bump_schema_mutation_epoch(self) -> None:
        self._schema_mutation_epoch += 1

    def _wal_truncate_threshold(self) -> int:
        limit = int(self._tuning_profile.journal_size_limit)
        if not self._configuration_only:
            return limit
        try:
            db_bytes = self._database_path.stat().st_size if self._database_path.is_file() else 0
        except OSError:
            db_bytes = 0
        return min(limit, max(db_bytes, self._CONFIGURATION_WAL_TRUNCATE_MIN_BYTES))

    @staticmethod
    def _read_connection_data_version(connection: sqlite3.Connection) -> int | None:
        try:
            row = sqlite3.Connection.execute(connection, "PRAGMA data_version").fetchone()
        except sqlite3.Error:
            return None
        return int(row[0]) if row is not None else None

    def _probe_data_version(self) -> int | None:
        """Read ``PRAGMA data_version`` via the dedicated read-only probe without ``self._lock``."""
        with self._dv_lock:
            dv_conn = self._dv_conn
            if dv_conn is None:
                return None
            return self._read_connection_data_version(dv_conn)

    def _publish_epoch_state_locked(self, connection: sqlite3.Connection | None) -> None:
        """Publish an immutable committed epoch snapshot while holding ``self._lock``.

        Samples the read-only probe's ``PRAGMA data_version`` strictly before
        checking the writer's ``PRAGMA data_version`` so external commits before
        the probe advance ``_external_version``, while external commits after the
        probe advance future reader probes past ``expected_probe_dv``.
        """
        probe_dv = self._probe_data_version()
        if connection is not None and not connection.in_transaction:
            writer_dv = self._read_connection_data_version(connection)
            if writer_dv is not None:
                if self._known_writer_dv is not None and writer_dv != self._known_writer_dv:
                    self._external_version += 1
                self._known_writer_dv = writer_dv
        self._published_epoch_state = _PublishedEpochState(
            write_epoch=self._write_epoch,
            external_version=self._external_version,
            expected_probe_dv=probe_dv,
            schema_mutation_epoch=self._schema_mutation_epoch,
            rollback_epoch=self._transaction_rollback_epoch,
            table_write_epochs=dict(self._table_write_epochs),
            table_mutation_epochs=dict(self._table_mutation_epochs),
        )

    def _sync_published_epoch_locked(self, connection: sqlite3.Connection | None) -> None:
        """Refresh the published snapshot after non-transaction writer maintenance."""
        if self._write_depth > 0 or self._dv_conn is None:
            return
        self._epoch_seq += 1
        try:
            self._publish_epoch_state_locked(connection)
        finally:
            self._epoch_seq += 1

    def table_write_epoch_snapshot(self, groups: tuple[frozenset[str], ...]) -> tuple[int, ...]:
        """Return per-group write counters plus the schema-mutation counter.

        100% lock-free for readers: uses a seqlock over the live epoch maps when
        quiescent (preserving visibility of direct mutations) and falls back to
        the immutable last-committed ``_published_epoch_state`` when a write
        transaction is in flight on another thread, never acquiring ``self._lock``.
        """
        if self._write_owner_thread_id == get_ident():
            epochs = self._table_write_epochs
            mut_epochs = self._table_mutation_epochs
            schema_epoch = self._schema_mutation_epoch
        else:
            seq1 = self._epoch_seq
            if (seq1 & 1) == 0 and self._write_depth == 0:
                epochs = self._table_write_epochs
                mut_epochs = self._table_mutation_epochs
                schema_epoch = self._schema_mutation_epoch
                result = (
                    *(
                        sum(
                            mut_epochs.get(table[:-7], 0) if table.endswith(":mutate") else epochs.get(table, 0)
                            for table in group
                        )
                        for group in groups
                    ),
                    schema_epoch,
                )
                if self._epoch_seq == seq1 and self._write_depth == 0:
                    return result
            state = self._published_epoch_state
            epochs = state.table_write_epochs
            mut_epochs = state.table_mutation_epochs
            schema_epoch = state.schema_mutation_epoch
        return (
            *(
                sum(
                    mut_epochs.get(table[:-7], 0) if table.endswith(":mutate") else epochs.get(table, 0)
                    for table in group
                )
                for group in groups
            ),
            schema_epoch,
        )

    def _wal_file_size(self) -> int:
        wal_path = Path(str(self._database_path) + "-wal")
        try:
            return wal_path.stat().st_size
        except OSError:
            return 0

    def _truncate_wal_best_effort(self, connection: sqlite3.Connection) -> tuple[int, int, int] | None:
        if connection.in_transaction:
            return None
        try:
            row = connection.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
            return tuple(int(value) for value in row) if row is not None else None
        except sqlite3.Error:
            return None

    def has_table(self, table_name: str) -> bool:
        """Return whether *table_name* exists, caching hits across hot read paths.

        Inside a WAL ``read_snapshot`` the connection may be pinned to an older
        write epoch than the live writer. Snapshot readers therefore never
        populate the shared cache (preventing negative-cache poisoning), and
        only trust shared positive entries confirmed at or before the snapshot's
        opening epoch (preventing stale-snapshot false positives).
        """
        in_own_write = self._write_owner_thread_id == get_ident()
        snapshot_diag = self._current_snapshot_diagnostic()
        in_read_snapshot = snapshot_diag is not None and not snapshot_diag.get("writer_owned", False)

        if in_read_snapshot:
            local_cache = snapshot_diag.get("table_cache")
            if local_cache is not None and table_name in local_cache:
                return local_cache[table_name]
            snapshot_epoch = snapshot_diag.get("snapshot_epoch", -1)
            with self._meta_cache_lock:
                cached = self._table_exists_cache.get(table_name)
                if (
                    isinstance(cached, tuple)
                    and cached[0] is True
                    and cached[1] <= snapshot_epoch
                ):
                    if local_cache is not None:
                        local_cache[table_name] = True
                    return True
            exists = self.read_one(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
                (table_name,),
            ) is not None
            if local_cache is not None:
                local_cache[table_name] = exists
            return exists

        if not in_own_write:
            with self._meta_cache_lock:
                cached = self._table_exists_cache.get(table_name)
                if isinstance(cached, tuple):
                    if cached[0] is True:
                        return True
                    if cached[0] is False and cached[1] == self._write_epoch:
                        return False
                epoch_before = self._write_epoch
        exists = self.read_one(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
            (table_name,),
        ) is not None
        if not in_own_write:
            with self._meta_cache_lock:
                if exists:
                    # Record the latest epoch so older open snapshots do not
                    # assume a table created after they started is visible.
                    self._table_exists_cache[table_name] = (True, self._write_epoch)
                elif self._write_epoch == epoch_before:
                    self._table_exists_cache[table_name] = (False, epoch_before)
        return exists

    def invalidate_table_cache(self) -> None:
        """Drop cached table-existence probes after optional DDL changes."""
        with self._meta_cache_lock:
            self._table_exists_cache.clear()

    def ensure_schema(self, schema_key: str, initializer) -> bool:
        """Run an optional-table DDL initializer at most once per open runtime.

        Only records *schema_key* as initialized after an outermost write
        transaction commits, so a rolled-back enclosing transaction never
        leaves ``_initialized_schemas`` poisoned.
        """
        with self._meta_cache_lock:
            if schema_key in self._initialized_schemas:
                return False
        with self._lock:
            with self._meta_cache_lock:
                if schema_key in self._initialized_schemas:
                    return False
            with self.transaction() as connection:
                initializer(connection)
            if self._write_depth == 0:
                with self._meta_cache_lock:
                    self._initialized_schemas.add(schema_key)
                    self._table_exists_cache.clear()
            return True

    def _run_pragma_optimize(self, connection: sqlite3.Connection) -> bool:
        if connection.in_transaction:
            return False
        try:
            connection.execute(f"PRAGMA analysis_limit = {int(self.OPTIMIZE_ANALYSIS_LIMIT)}")
            connection.execute("PRAGMA optimize")
            self._last_optimize_at = time.monotonic()
            if connection is self._connection:
                self._sync_published_epoch_locked(connection)
            return True
        except sqlite3.Error:
            return False

    def optimize(self, *, force: bool = False) -> bool:
        """Run bounded SQLite planner optimization if due or forced."""
        if not force and (time.monotonic() - self._last_optimize_at) < self.OPTIMIZE_INTERVAL_SECONDS:
            return False
        with self._lock:
            connection = self._connection
            if connection is None or connection.in_transaction:
                return False
            return self._run_pragma_optimize(connection)

    def incremental_vacuum(self, pages: int = 256) -> int:
        """Reclaim up to *pages* freelist pages when ``auto_vacuum = INCREMENTAL``.

        Returns the number of freelist pages actually reclaimed (0 when the
        database is still in legacy ``auto_vacuum = NONE`` mode or busy).
        """
        page_budget = max(1, int(pages))
        with self._lock:
            connection = self._connection
            if connection is None or connection.in_transaction:
                return 0
            try:
                mode = int(connection.execute("PRAGMA auto_vacuum").fetchone()[0])
                if mode != 2:
                    return 0
                before = int(connection.execute("PRAGMA freelist_count").fetchone()[0])
                if before <= 0:
                    return 0
                connection.execute(f"PRAGMA incremental_vacuum({page_budget})")
                after = int(connection.execute("PRAGMA freelist_count").fetchone()[0])
                self._sync_published_epoch_locked(connection)
                return max(0, before - after)
            except sqlite3.Error:
                return 0

    def enqueue_batched_write(self, callback, *, key: str | None = None) -> bool:
        """Queue a non-critical write callback for coalesced micro-batch commit."""
        return self._write_batcher.enqueue(callback, key=key)

    def flush_batched_writes(self, *, timeout: float = 5.0) -> int:
        """Flush all pending micro-batched writes synchronously."""
        return self._write_batcher.flush(timeout=timeout)

    def batched_write_stats(self) -> dict[str, int]:
        """Return micro-batcher counters for diagnostics and health checks."""
        return self._write_batcher.stats()

    @property
    def configuration_store(self) -> "StorageRuntime":
        """The runtime that owns configuration rows (this one unless split)."""
        return self._configuration_store or self

    def attach_configuration_store(self, store: "StorageRuntime | None") -> None:
        self._configuration_store = store if store is not self else None

    @classmethod
    def open(cls, *, data_root: str | Path, installation_id: str) -> "StorageRuntime":
        runtime = cls(data_root=Path(data_root), installation_id=installation_id)
        runtime._open_connection()
        return runtime

    @classmethod
    def open_configuration(cls, *, data_root: str | Path, installation_id: str) -> "StorageRuntime":
        """Open the small side store without creating the 100+ table conversation schema."""
        runtime = cls(data_root=Path(data_root), installation_id=installation_id)
        runtime._configuration_only = True
        runtime._open_connection()
        return runtime

    @property
    def data_root(self) -> Path:
        return self._data_root

    @property
    def database_path(self) -> Path:
        return self._database_path

    @property
    def installation_id(self) -> str:
        return self._installation_id

    def _admit_slow_operation_log(self, key: tuple[str, str], elapsed_ms: int) -> tuple[bool, int, int]:
        """Decide whether one slow event earns a WARNING line.

        Returns ``(emit, suppressed, max_elapsed_ms)``. Outside a window the
        first slow event is emitted immediately, so a brand-new regression is
        never hidden. Inside the window events only bump the window counters.
        The first event after the window is emitted and carries the count of
        lines swallowed in that window plus the worst duration among them; that
        event starts a fresh window and is deliberately NOT counted as
        suppressed, because its own elapsed_ms is already in the line.

        ``suppressed == 0`` therefore means "nothing hidden", which lets the
        caller keep the original single-line format whenever the rate limit did
        not actually drop anything.

        The caller runs after the connection lock is released, but several
        threads can reach it at once, so every state transition happens under
        ``_slow_operation_log_lock``. ``+=`` on a dict value is not atomic, and
        two threads must never both believe they own the same window.
        """

        now = self._slow_operation_clock()
        with self._slow_operation_log_lock:
            state = self._slow_operation_log_state.get(key)
            if state is None:
                if len(self._slow_operation_log_state) >= self.SLOW_OPERATION_LOG_MAX_KEYS:
                    oldest = min(
                        self._slow_operation_log_state,
                        key=lambda existing: self._slow_operation_log_state[existing].emitted_at,
                    )
                    del self._slow_operation_log_state[oldest]
                self._slow_operation_log_state[key] = _SlowOperationLogState(emitted_at=now)
                return True, 0, 0
            if now - state.emitted_at < self.SLOW_OPERATION_LOG_INTERVAL_SECONDS:
                state.suppressed += 1
                if elapsed_ms > state.max_elapsed_ms:
                    state.max_elapsed_ms = elapsed_ms
                return False, 0, 0
            suppressed, max_elapsed_ms = state.suppressed, state.max_elapsed_ms
            state.emitted_at = now
            state.suppressed = 0
            state.max_elapsed_ms = 0
            return True, suppressed, max_elapsed_ms

    def _report_slow_operation(self, operation: str, started: float, lock_acquired: float,
                               finished: float, *, details: str = "",
                               statement: str = "") -> None:
        elapsed_ms = round((finished - started) * 1000)
        if elapsed_ms < self.SLOW_OPERATION_SECONDS * 1000:
            return
        caller = sys._getframe(1)
        while caller is not None and Path(caller.f_code.co_filename).name in {"runtime.py", "contextlib.py"}:
            caller = caller.f_back
        if caller is None:
            caller = sys._getframe(1)
        caller_name = f"{Path(caller.f_code.co_filename).name}:{caller.f_lineno}"
        # A transaction's total includes the Python body between BEGIN and
        # COMMIT.  Logging that as "SQLite slow" is misleading: the common
        # 1-4 s case has lock_wait_ms=0 and commit_ms=1 while body_ms carries
        # the whole cost.  Separate it from real SQL stalls, keep it at INFO,
        # and only return to WARNING when the body is genuinely pathological.
        if operation == "transaction":
            body_match = re.search(r"body_ms=(\d+)", details)
            commit_match = re.search(r"commit_ms=(\d+)", details)
            begin_match = re.search(r"begin_ms=(\d+)", details)
            body_ms = int(body_match.group(1)) if body_match else 0
            commit_ms = int(commit_match.group(1)) if commit_match else 0
            begin_ms = int(begin_match.group(1)) if begin_match else 0
            lock_wait_ms = round((lock_acquired - started) * 1000)
            sql_phase_ms = lock_wait_ms + begin_ms + commit_ms
            if body_ms < self.SLOW_TRANSACTION_BODY_WARNING_SECONDS * 1000 and sql_phase_ms < 250:
                emit, suppressed, max_elapsed_ms = self._admit_slow_operation_log(
                    ("transaction_body", caller_name), elapsed_ms,
                )
                if not emit:
                    return
                suffix = f" body_ms={body_ms} begin_ms={begin_ms} commit_ms={commit_ms}"
                if suppressed:
                    suffix += f" suppressed={suppressed} max_elapsed_ms={max_elapsed_ms}"
                logger.info(
                    "V2 SQLite transaction body slow elapsed_ms=%d lock_wait_ms=%d caller=%s%s",
                    elapsed_ms, lock_wait_ms, caller_name, suffix,
                )
                return
        emit, suppressed, max_elapsed_ms = self._admit_slow_operation_log(
            (operation, caller_name), elapsed_ms,
        )
        if not emit:
            return
        detail_suffix = " " + details if details else ""
        if operation in {"read_one", "read_all", "read_snapshot"}:
            owner = "loop" if _running_task_key() is not None else "sync"
            writer_owned = self._write_owner_thread_id == get_ident()
            detail_suffix += f" owner={owner} writer_owned={int(writer_owned)}"
        if statement:
            # Only log the unbound template. Also remove inline literals and
            # comments before truncation so a cut cannot reveal half a value.
            template = re.sub(
                r"""'(?:''|[^'])*'|"(?:""|[^"])*"|--[^\n]*|/\*[\s\S]*?\*/|\b\d+\b""",
                "?", statement,
            )
            collapsed = " ".join(template.split())
            if len(collapsed) > self.SLOW_OPERATION_STATEMENT_CHARS:
                collapsed = collapsed[:self.SLOW_OPERATION_STATEMENT_CHARS] + "…"
            detail_suffix += f" sql={collapsed!r}"
        if not suppressed:
            logger.warning(
                "V2 SQLite slow operation=%s elapsed_ms=%d lock_wait_ms=%d held_ms=%d caller=%s%s",
                operation, elapsed_ms, round((lock_acquired - started) * 1000),
                round((finished - lock_acquired) * 1000), caller_name, detail_suffix,
            )
            return
        # Only the window summary appends fields, and they go after details so
        # every pre-existing field keeps its position and meaning.
        logger.warning(
            "V2 SQLite slow operation=%s elapsed_ms=%d lock_wait_ms=%d held_ms=%d caller=%s%s"
            " suppressed=%d max_elapsed_ms=%d",
            operation, elapsed_ms, round((lock_acquired - started) * 1000),
            round((finished - lock_acquired) * 1000), caller_name, detail_suffix,
            suppressed, max_elapsed_ms,
        )

    def close(self) -> None:
        """Close this runtime and its attached configuration store."""
        started = time.perf_counter()
        self._write_batcher.close()
        with self._reader_condition:
            self._reader_closing = True
            self._reader_condition.notify_all()
            deadline = time.monotonic() + self.CLOSE_DRAIN_TIMEOUT_SECONDS
            while self._active_readers or self._creating_readers:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    logger.warning(
                        "V2 SQLite close drain timed out active=%d creating=%d; "
                        "active snapshot readers will close when their lease returns",
                        self._active_readers, self._creating_readers,
                    )
                    break
                self._reader_condition.wait(timeout=remaining)
        if _running_task_key() is not None:
            if not self._lock.acquire(timeout=self.EVENT_LOOP_WRITE_WAIT_SECONDS):
                raise StorageWriterBusyError("V2 SQLite writer is busy while closing")
        else:
            self._lock.acquire()
        lock_acquired = time.perf_counter()
        self._epoch_seq += 1
        try:
            with self._reader_condition:
                # Only idle connections may be closed here. An active snapshot
                # may still be executing queries on its lease; closing it would
                # turn the next query into sqlite3.ProgrammingError. Bump the
                # reader generation instead so the lease return retires and
                # closes its own connection after the snapshot ends.
                idle_ids = {id(reader) for reader in self._idle_readers}
                closing_now = [reader for reader in self._all_readers if id(reader) in idle_ids]
                deferred = [reader for reader in self._all_readers if id(reader) not in idle_ids]
                for reader in closing_now:
                    try:
                        self._all_readers.remove(reader)
                    except ValueError:
                        pass
                    self._reader_generations.pop(id(reader), None)
                self._idle_readers.clear()
                if deferred:
                    self._reader_generation += 1
            for reader in closing_now:
                reader.close()
            with self._dv_lock:
                dv_conn = self._dv_conn
                self._dv_conn = None
            if dv_conn is not None:
                try:
                    dv_conn.close()
                except sqlite3.Error:
                    pass
            if self._connection is not None:
                self._run_pragma_optimize(self._connection)
                wal_size = self._wal_file_size()
                if (self._configuration_only and wal_size > 0) or wal_size > self._wal_truncate_threshold():
                    self._truncate_wal_best_effort(self._connection)
                self._connection.close()
                self._connection = None
            with self._meta_cache_lock:
                self._table_exists_cache.clear()
                self._unhashed_context_cache.clear()
                self._initialized_schemas.clear()
            self._read_cache.clear()
            configuration_store = self._configuration_store
            self._configuration_store = None
        finally:
            self._epoch_seq += 1
            finished = time.perf_counter()
            self._lock.release()
            self._report_slow_operation("close", started, lock_acquired, finished)
        if configuration_store is not None:
            configuration_store.close()

    async def aclose(self) -> None:
        """Close from a worker thread so draining readers cannot freeze the loop."""
        await asyncio.to_thread(self.close)

    def __enter__(self) -> "StorageRuntime":
        return self

    def __exit__(self, exc_type: object, exc_value: object, traceback: object) -> None:
        self.close()

    def checkpoint_passive(self) -> tuple[int, int, int]:
        """Checkpoint committed WAL pages on a maintenance connection."""
        _guard_main_thread_sync_sqlite("checkpoint_passive")
        started = time.perf_counter()
        with self._lock:
            self._require_connection()
        checkpoint = None
        result = None
        mode_used = "PASSIVE"
        try:
            checkpoint = sqlite3.connect(str(self._database_path), timeout=0.2, isolation_level=None)
            checkpoint.execute(f"PRAGMA synchronous = {self._tuning_profile.effective_synchronous()}")
            checkpoint.execute("PRAGMA busy_timeout = 200")
            checkpoint.execute(f"PRAGMA journal_size_limit = {int(self._tuning_profile.journal_size_limit)}")
            if (time.monotonic() - self._last_optimize_at) >= self.OPTIMIZE_INTERVAL_SECONDS:
                self._run_pragma_optimize(checkpoint)
            row = checkpoint.execute("PRAGMA wal_checkpoint(PASSIVE)").fetchone()
            result = tuple(int(value) for value in row)
            if (
                result[0] == 0
                and result[2] == result[1]
                and self._wal_file_size() > self._wal_truncate_threshold()
                and self._active_readers == 0
            ):
                truncated = self._truncate_wal_best_effort(checkpoint)
                if truncated is not None:
                    result = truncated
                    mode_used = "TRUNCATE"
            return result
        finally:
            if checkpoint is not None:
                checkpoint.close()
            elapsed_ms = round((time.perf_counter() - started) * 1000)
            if elapsed_ms >= self.SLOW_OPERATION_SECONDS * 1000:
                details = "" if result is None else (
                    f"busy={result[0]} wal_frames={result[1]} checkpointed_frames={result[2]}")
                logger.warning("V2 SQLite WAL checkpoint slow elapsed_ms=%d mode=%s%s",
                               elapsed_ms, mode_used, " " + details if details else "")

    @contextmanager
    def transaction(self, *, require_outermost: bool = False) -> Iterator[sqlite3.Connection]:
        """Compose repository writes; nested success is not an outer commit."""

        _guard_main_thread_sync_sqlite("transaction")
        diagnostic = self._current_snapshot_diagnostic()
        if diagnostic is not None and not diagnostic["writer_owned"]:
            raise StorageOpenError("a read snapshot cannot be promoted to a write transaction")
        with self._reader_condition:
            if self._reader_closing:
                raise StorageOpenError("V2 storage runtime is closing")
        started = time.perf_counter()
        if _running_task_key() is not None:
            # A long background COMMIT must never freeze the event loop that is
            # merely waiting for the writer lock.
            if not self._lock.acquire(timeout=self.EVENT_LOOP_WRITE_WAIT_SECONDS):
                raise StorageWriterBusyError("V2 SQLite writer is busy")
        else:
            self._lock.acquire()
        lock_acquired = time.perf_counter()
        begin_ms = body_ms = commit_ms = rollback_ms = 0
        entered_outer_seq = False
        try:
            connection = self._require_connection()
            nested = connection.in_transaction
            if nested and require_outermost:
                raise StorageTransactionNestingError("this operation must own its outer transaction")
            if nested and self._write_depth == 0:
                raise StorageOpenError("a read snapshot cannot be promoted to a write transaction")
            self._savepoint_sequence += 1
            savepoint = f"v2_write_{self._savepoint_sequence}"
            begin_started = time.perf_counter()
            if not nested:
                self._epoch_seq += 1
                entered_outer_seq = True
            connection.execute(f"SAVEPOINT {savepoint}" if nested else "BEGIN IMMEDIATE")
            if not nested:
                self._write_owner_thread_id = get_ident()
            begin_ms = round((time.perf_counter() - begin_started) * 1000)
            self._write_depth += 1
            try:
                body_started = time.perf_counter()
                yield connection
                body_ms = round((time.perf_counter() - body_started) * 1000)
                commit_started = time.perf_counter()
                connection.execute(f"RELEASE SAVEPOINT {savepoint}" if nested else "COMMIT")
                commit_ms = round((time.perf_counter() - commit_started) * 1000)
                if not nested:
                    with self._meta_cache_lock:
                        self._write_epoch += 1
                    self._publish_epoch_state_locked(connection)
            except BaseException:
                body_ms = round((time.perf_counter() - body_started) * 1000)
                if connection.in_transaction:
                    rollback_started = time.perf_counter()
                    if nested:
                        connection.execute(f"ROLLBACK TO SAVEPOINT {savepoint}")
                        connection.execute(f"RELEASE SAVEPOINT {savepoint}")
                    else:
                        connection.execute("ROLLBACK")
                    self._transaction_rollback_epoch += 1
                    rollback_ms = round((time.perf_counter() - rollback_started) * 1000)
                if not nested:
                    self._publish_epoch_state_locked(connection)
                raise
            finally:
                self._write_depth -= 1
                if self._write_depth == 0:
                    self._write_owner_thread_id = None
        finally:
            if entered_outer_seq:
                self._epoch_seq += 1
            finished = time.perf_counter()
            self._lock.release()
            self._report_slow_operation(
                "transaction", started, lock_acquired, finished,
                details=f"begin_ms={begin_ms} body_ms={body_ms} commit_ms={commit_ms} rollback_ms={rollback_ms}",
            )

    @contextmanager
    def read_only_snapshot(self) -> Iterator[sqlite3.Connection]:
        """A synchronous projection that cannot borrow or promote a write transaction."""

        if self._write_owner_thread_id == get_ident():
            raise StorageOpenError("a read-only projection cannot borrow a write transaction")
        with self.read_snapshot() as connection:
            previous = connection.execute("PRAGMA query_only").fetchone()[0]
            connection.execute("PRAGMA query_only = ON")
            try:
                yield connection
            finally:
                connection.execute("PRAGMA query_only = ON" if previous else "PRAGMA query_only = OFF")

    @contextmanager
    def read_snapshot(self) -> Iterator[sqlite3.Connection]:
        """Keep related reads on one SQLite snapshot, also inside an owned write."""

        _guard_main_thread_sync_sqlite("read_snapshot")
        started = time.perf_counter()
        diagnostic = self._current_snapshot_diagnostic()
        owns_diagnostic = diagnostic is None
        writer_owned = self._write_owner_thread_id == get_ident()
        lock_acquired = started
        try:
            with ExitStack() as stack:
                if writer_owned:
                    self._lock.acquire()
                    stack.callback(self._lock.release)
                    connection = self._require_connection()
                else:
                    connection = stack.enter_context(self._reader_connection())
                lock_acquired = time.perf_counter()
                if owns_diagnostic:
                    with self._meta_cache_lock:
                        snapshot_epoch = self._write_epoch
                    diagnostic = {
                        "slow_child": False,
                        "read_count": 0,
                        "read_seconds": 0.0,
                        "read_wait_seconds": 0.0,
                        "max_read_seconds": 0.0,
                        "max_read_statement": "",
                        "writer_owned": writer_owned,
                        "snapshot_epoch": snapshot_epoch,
                        "snapshot_data_version": (self._read_cache.snapshot_data_version()
                                                  if not writer_owned else None),
                        "table_cache": {},
                    }
                    diag_state, diag_map = self._snapshot_diagnostic_map()
                    diag_map[_running_task_key()] = diagnostic
                    diag_state.current = diagnostic
                with self._snapshot_on(connection):
                    yield connection
        finally:
            finished = time.perf_counter()
            if owns_diagnostic and diagnostic is not None:
                try:
                    if not diagnostic["slow_child"] and finished - started >= self.SLOW_OPERATION_SECONDS:
                        reads = diagnostic["read_seconds"]
                        waits = diagnostic["read_wait_seconds"]
                        # Direct cursor use, BEGIN/ROLLBACK and user code are all
                        # outside the measured read_one/read_all intervals.
                        other = max(0.0, finished - lock_acquired - reads - waits)
                        self._report_slow_operation(
                            "read_snapshot", started, lock_acquired, finished,
                            details=(
                                f"read_count={diagnostic['read_count']} read_ms={round(reads * 1000)}"
                                f" read_wait_ms={round(waits * 1000)} other_ms={round(other * 1000)}"
                                f" max_read_ms={round(diagnostic['max_read_seconds'] * 1000)}"
                            ),
                            statement=diagnostic["max_read_statement"],
                        )
                finally:
                    diag_state, diag_map = self._snapshot_diagnostic_map()
                    diag_map.pop(_running_task_key(), None)
                    diag_state.current = next(iter(diag_map.values()), None)

    @contextmanager
    def _reader_connection(self) -> Iterator[sqlite3.Connection]:
        owner = _running_task_key()
        frames = getattr(self._read_connections, "frames", None)
        if frames is None:
            frames = self._read_connections.frames = {}
        stack = frames.get(owner)
        if stack:
            # Only the same task may reuse a pinned snapshot connection. A
            # sibling coroutine on the event-loop thread must get its own.
            connection = stack[-1]
            stack.append(connection)
            try:
                yield connection
            finally:
                stack.pop()
                if not stack:
                    frames.pop(owner, None)
            return

        connection: sqlite3.Connection | None = None
        need_create = False
        create_generation = 0
        create_profile: SqliteTuningProfile | None = None
        wait_started = None
        timed_out = False
        warning = None
        on_event_loop = owner is not None
        wait_limit = (min(self.READER_POOL_WAIT_SECONDS, self.EVENT_LOOP_READER_WAIT_SECONDS)
                      if on_event_loop else self.READER_POOL_WAIT_SECONDS)
        with self._reader_condition:
            while True:
                if self._reader_closing or self._connection is None:
                    raise StorageOpenError("V2 storage runtime is closed")
                if self._idle_readers:
                    connection = self._idle_readers.pop()
                    self._active_readers += 1
                    break
                if len(self._all_readers) + self._creating_readers < self._reader_pool_size:
                    self._creating_readers += 1
                    self._active_readers += 1
                    need_create = True
                    create_generation = self._reader_generation
                    create_profile = self._tuning_profile
                    break
                now = time.monotonic()
                if wait_started is None:
                    wait_started = now
                remaining = wait_limit - (now - wait_started)
                if remaining <= 0:
                    timed_out = True
                    if now - self._last_reader_pool_warning >= self.READER_POOL_WARNING_INTERVAL_SECONDS:
                        self._last_reader_pool_warning = now
                        warning = (round((now - wait_started) * 1000),
                                   self._active_readers - self._creating_readers, len(self._idle_readers),
                                   len(self._all_readers), self._creating_readers, self._reader_pool_size)
                    break
                self._reader_condition.wait(timeout=remaining)

        if timed_out:
            if warning is not None:
                logger.warning(
                    "V2 SQLite reader pool exhausted pool_wait_ms=%d active=%d idle=%d all=%d creating=%d capacity=%d",
                    *warning,
                )
            raise StorageReaderBusyError("V2 SQLite reader pool exhausted")

        if need_create:
            assert create_profile is not None
            created: sqlite3.Connection | None = None
            try:
                created = sqlite3.connect(
                    str(self._database_path), timeout=5.0, isolation_level=None,
                    check_same_thread=False)
                created.row_factory = sqlite3.Row
                created.execute("PRAGMA foreign_keys = ON")
                created.execute(f"PRAGMA synchronous = {create_profile.effective_synchronous()}")
                created.execute("PRAGMA busy_timeout = 5000")
                created.execute("PRAGMA wal_autocheckpoint = 0")
                created.execute("PRAGMA query_only = ON")
                created.execute(
                    f"PRAGMA cache_size = -{int(create_profile.effective_reader_cache_size_kib())}"
                )
                created.execute(f"PRAGMA mmap_size = {int(create_profile.mmap_size)}")
                created.execute("PRAGMA temp_store = MEMORY")
            except BaseException as error:
                if created is not None:
                    try:
                        created.close()
                    except Exception:
                        pass
                with self._reader_condition:
                    self._creating_readers -= 1
                    self._active_readers -= 1
                    self._reader_condition.notify_all()
                if isinstance(error, sqlite3.Error):
                    raise StorageOpenError("unable to read V2 SQLite store") from error
                raise
            connection = created
            with self._reader_condition:
                self._all_readers.append(connection)
                self._reader_generations[id(connection)] = create_generation
                self._creating_readers -= 1
                self._reader_condition.notify_all()

        assert connection is not None
        frames.setdefault(owner, []).append(connection)
        # Compatibility view for helpers that only ask whether this thread has
        # any pinned snapshot open.
        self._read_connections.connection = connection
        self._read_connections.depth = 1
        try:
            yield connection
        finally:
            stack = frames.get(owner)
            if stack:
                stack.pop()
                if not stack:
                    frames.pop(owner, None)
            remaining = next((values[-1] for values in frames.values() if values), None)
            self._read_connections.connection = remaining
            self._read_connections.depth = 1 if remaining is not None else 0
            retire = False
            try:
                if connection.in_transaction:
                    connection.execute("ROLLBACK")
            except sqlite3.Error:
                retire = True
            with self._reader_condition:
                conn_gen = self._reader_generations.get(id(connection), -1)
                if (
                    retire
                    or conn_gen != self._reader_generation
                    or len(self._all_readers) > self._reader_pool_size
                ):
                    retire = True
                    try:
                        self._all_readers.remove(connection)
                    except ValueError:
                        pass
                    self._reader_generations.pop(id(connection), None)
                else:
                    self._idle_readers.append(connection)
                self._active_readers -= 1
                self._reader_condition.notify_all()
            if retire:
                try:
                    connection.close()
                except sqlite3.Error:
                    pass

    @contextmanager
    def _snapshot_on(self, connection: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
        if connection.in_transaction:
            yield connection
            return
        connection.execute("BEGIN")
        # A deferred BEGIN does not pin the WAL snapshot until the first real
        # read. Pin it explicitly so a cache hit served before that read cannot
        # let a later query in this snapshot observe frames committed after
        # entry.
        connection.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchone()
        try:
            yield connection
            connection.execute("COMMIT")
        except BaseException:
            if connection.in_transaction:
                connection.execute("ROLLBACK")
            raise

    def _finish_read(self, operation, statement, started, acquired, fetched):
        finished = time.perf_counter()
        if acquired is None:
            acquired = finished
        diagnostic = self._current_snapshot_diagnostic()
        if diagnostic is not None:
            duration = (fetched if fetched is not None else finished) - acquired
            diagnostic["read_count"] += 1
            diagnostic["read_seconds"] += duration
            diagnostic["read_wait_seconds"] += acquired - started
            if duration > diagnostic["max_read_seconds"]:
                diagnostic["max_read_seconds"] = duration
                diagnostic["max_read_statement"] = statement
            if finished - started >= self.SLOW_OPERATION_SECONDS:
                diagnostic["slow_child"] = True
        self._report_slow_operation(operation, started, acquired, finished, statement=statement)

    def read_one(self, statement: str, parameters: tuple[object, ...]) -> sqlite3.Row | None:
        _guard_main_thread_sync_sqlite("read_one")
        started = time.perf_counter()
        lock_acquired = fetched = None
        try:
            with ExitStack() as stack:
                connection = self._read_connection(stack)
                lock_acquired = time.perf_counter()
                result = connection.execute(statement, parameters).fetchone()
                fetched = time.perf_counter()
            return result
        finally:
            self._finish_read("read_one", statement, started, lock_acquired, fetched)

    def read_all(self, statement: str, parameters: tuple[object, ...]) -> tuple[sqlite3.Row, ...]:
        _guard_main_thread_sync_sqlite("read_all")
        started = time.perf_counter()
        lock_acquired = fetched = None
        try:
            with ExitStack() as stack:
                connection = self._read_connection(stack)
                lock_acquired = time.perf_counter()
                result = tuple(connection.execute(statement, parameters).fetchall())
                fetched = time.perf_counter()
            return result
        finally:
            self._finish_read("read_all", statement, started, lock_acquired, fetched)

    async def read_one_async(self, statement: str, parameters: tuple[object, ...] = ()) -> sqlite3.Row | None:
        """Run ``read_one`` on a worker thread so large SQLite scans never freeze the event loop."""
        import asyncio
        return await asyncio.to_thread(self.read_one, statement, parameters)

    async def read_all_async(self, statement: str, parameters: tuple[object, ...] = ()) -> tuple[sqlite3.Row, ...]:
        """Run ``read_all`` on a worker thread so large SQLite scans never freeze the event loop."""
        import asyncio
        return await asyncio.to_thread(self.read_all, statement, parameters)

    async def run_read_async(self, func, *args, **kwargs):
        """Offload a synchronous read-only DB routine onto a worker thread."""
        import asyncio
        return await asyncio.to_thread(func, *args, **kwargs)

    def _read_connection(self, stack: ExitStack) -> sqlite3.Connection:
        if self._write_owner_thread_id == get_ident():
            self._lock.acquire()
            stack.callback(self._lock.release)
            return self._require_connection()
        return stack.enter_context(self._reader_connection())

    def _open_connection(self) -> None:
        connection: sqlite3.Connection | None = None
        try:
            self._data_root.mkdir(parents=True, exist_ok=True)
            is_new_db = not self._database_path.exists() or self._database_path.stat().st_size == 0
            connection = sqlite3.connect(
                str(self._database_path),
                timeout=5.0,
                isolation_level=None,
                check_same_thread=False,
                cached_statements=self.WRITER_CACHED_STATEMENTS,
                factory=_WriteTrackedConnection,
            )
            connection.attach_write_tracker(
                epochs=self._table_write_epochs,
                mutation_epochs=self._table_mutation_epochs,
                on_schema_mutation=self._bump_schema_mutation_epoch,
                write_actions=self._TABLE_WRITE_ACTIONS,
                mutation_actions=self._TABLE_MUTATION_ACTIONS,
                schema_actions=self._SCHEMA_MUTATION_ACTIONS,
            )
            connection.row_factory = sqlite3.Row
            if is_new_db:
                connection.execute("PRAGMA auto_vacuum = INCREMENTAL")
            connection.execute("PRAGMA foreign_keys = ON")
            connection.execute("PRAGMA journal_mode = WAL")
            connection.execute(f"PRAGMA synchronous = {self._tuning_profile.effective_synchronous()}")
            connection.execute("PRAGMA busy_timeout = 5000")
            connection.execute("PRAGMA wal_autocheckpoint = 0")
            connection.execute(f"PRAGMA journal_size_limit = {int(self._tuning_profile.journal_size_limit)}")
            # Scale cache_size and mmap_size to host RAM so low-memory VPS hosts stay
            # bounded while high-RAM hosts map hot tables into OS page cache.
            connection.execute(f"PRAGMA cache_size = -{int(self._tuning_profile.cache_size_kib)}")
            connection.execute(f"PRAGMA mmap_size = {int(self._tuning_profile.mmap_size)}")
            connection.execute("PRAGMA temp_store = MEMORY")
        except (OSError, sqlite3.Error) as error:
            if connection is not None:
                connection.close()
            raise StorageOpenError("unable to open V2 SQLite store") from error
        self._connection = connection
        try:
            # SQLite's documented table rebuild requires foreign keys disabled
            # before BEGIN. Initialization holds the only unpublished connection;
            # every migration checks references before commit and restores them.
            connection.execute("PRAGMA foreign_keys = OFF")
            try:
                if self._configuration_only:
                    for statement in CONFIGURATION_STORE_STATEMENTS:
                        connection.execute(statement)
                    connection.execute(
                        "INSERT OR IGNORE INTO runtime_metadata(key, value) VALUES (?, ?)",
                        ("installation_id", self._installation_id),
                    )
                    connection.execute(
                        "INSERT OR IGNORE INTO runtime_metadata(key, value) VALUES (?, ?)",
                        ("schema_version", "configuration-store.v1"),
                    )
                else:
                    self._initialize_schema()
            finally:
                connection.execute("PRAGMA foreign_keys = ON")
            if not self._configuration_only:
                if self._schema_indexes_changed:
                    self._run_pragma_optimize(connection)
                else:
                    self._last_optimize_at = time.monotonic()
                # Fold migration/index WAL frames back into the main file while we hold
                # the sole connection so mmap covers all hot pages immediately.
                wal_threshold = min(self._STARTUP_WAL_TRUNCATE_MIN_BYTES, self._tuning_profile.journal_size_limit)
                if self._schema_indexes_changed or self._wal_file_size() > wal_threshold:
                    self._truncate_wal_best_effort(connection)
            else:
                self._last_optimize_at = time.monotonic()
                if self._wal_file_size() > self._wal_truncate_threshold():
                    self._truncate_wal_best_effort(connection)
            self._install_write_tracker(connection)
            self._initial_data_version = int(connection.execute("PRAGMA data_version").fetchone()[0])
            dv_conn = sqlite3.connect(
                str(self._database_path),
                timeout=5.0,
                isolation_level=None,
                check_same_thread=False,
            )
            try:
                dv_conn.execute("PRAGMA query_only = ON")
                dv_conn.execute("PRAGMA busy_timeout = 500")
                dv_conn.execute("PRAGMA wal_autocheckpoint = 0")
                dv_conn.execute("PRAGMA cache_size = -64")
                dv_conn.execute("PRAGMA mmap_size = 0")
            except BaseException:
                dv_conn.close()
                raise
            with self._dv_lock:
                self._dv_conn = dv_conn
            self._known_writer_dv = self._initial_data_version
            self._external_version = 0
            self._publish_epoch_state_locked(connection)
        except sqlite3.Error as error:
            self.close()
            raise StorageOpenError("V2 schema validation or migration failed") from error
        except BaseException:
            self.close()
            raise

    def _initialize_schema(self) -> None:
        with self.transaction() as connection:
            existing_tables = _existing_tables(connection)
            if not existing_tables:
                for statement in V1_SCHEMA_STATEMENTS:
                    connection.execute(statement)
                connection.execute(
                    "INSERT INTO runtime_metadata(key, value) VALUES (?, ?)",
                    ("installation_id", self._installation_id),
                )
                connection.execute(
                    "INSERT INTO runtime_metadata(key, value) VALUES (?, ?)",
                    ("schema_version", SCHEMA_VERSION_V1),
                )
                self._migrate_v1_to_v2(connection)
                self._migrate_v2_to_v3(connection)
                self._migrate_v3_to_v4(connection)
                self._migrate_v4_to_v5(connection)
                self._migrate_v5_to_v6(connection)
                self._migrate_v6_to_v7(connection)
                self._migrate_v7_to_v8(connection)
                self._migrate_v8_to_v9(connection)
                self._migrate_v9_to_v10(connection)
                self._migrate_v10_to_v11(connection)
                self._migrate_v11_to_v12(connection)
                self._migrate_v12_to_v13(connection)
                self._migrate_v13_to_v14(connection)
                self._migrate_v14_to_v15(connection)
                self._migrate_v15_to_v16(connection)
                self._migrate_v16_to_v17(connection)
                self._migrate_v17_to_v18(connection)
                self._migrate_v18_to_v19(connection)
                self._migrate_v19_to_v20(connection)
                self._migrate_v20_to_v21(connection)
                self._migrate_v21_to_v22(connection)
                self._migrate_v22_to_v23(connection)
                self._migrate_v23_to_v24(connection)
                self._migrate_v24_to_v25(connection)
                self._migrate_v25_to_v26(connection)
                self._migrate_v26_to_v27(connection)
                self._migrate_v27_to_v28(connection)
                self._migrate_v28_to_v29(connection)
                self._migrate_v29_to_v30(connection)
                self._migrate_v30_to_v31(connection)
                self._migrate_v31_to_v32(connection)
                self._migrate_v32_to_v33(connection)
                self._migrate_v33_to_v34(connection)
                self._migrate_v34_to_v35(connection)
                self._migrate_v35_to_v36(connection)
                self._migrate_v36_to_v37(connection)
                self._migrate_v37_to_v38(connection)
                self._migrate_v38_to_v39(connection)
                self._migrate_v39_to_v40(connection)
                self._migrate_v40_to_v41(connection)
                self._migrate_v41_to_v42(connection)
                self._migrate_v42_to_v43(connection)
                self._migrate_v43_to_v44(connection)
                self._migrate_v44_to_v45(connection)
                self._migrate_v45_to_v46(connection)
                self._migrate_v46_to_v47(connection)
                self._migrate_v47_to_v48(connection)
                self._migrate_v48_to_v49(connection)
                self._migrate_v49_to_v50(connection)
                self._migrate_v50_to_v51(connection)
                self._migrate_v51_to_v52(connection)
                self._migrate_v52_to_v53(connection)
                self._migrate_v53_to_v54(connection)
                self._migrate_v54_to_v55(connection)
                self._migrate_v55_to_v56(connection)
                self._migrate_v56_to_v57(connection)
                self._migrate_v57_to_v58(connection)
                self._migrate_v58_to_v59(connection)
                self._migrate_v59_to_v60(connection)
                self._migrate_v60_to_v61(connection)
                self._migrate_v61_to_v62(connection)
                self._migrate_v62_to_v63(connection)
                self._migrate_v63_to_v64(connection)
                self._migrate_v64_to_v65(connection)
                self._migrate_v65_to_v66(connection)
                self._migrate_v66_to_v67(connection)
                self._migrate_v67_to_v68(connection)
                self._migrate_v68_to_v69(connection)
                self._ensure_performance_indexes(connection)
                return
            if "runtime_metadata" not in existing_tables:
                raise StorageOpenError("V2 data root is partially initialized")
            stored_installation = connection.execute(
                "SELECT value FROM runtime_metadata WHERE key = ?",
                ("installation_id",),
            ).fetchone()
            if stored_installation is None:
                raise StorageOpenError("V2 data root is missing installation identity")
            if stored_installation["value"] != self._installation_id:
                raise StorageOpenError("V2 data root belongs to another installation")
            stored_schema = connection.execute(
                "SELECT value FROM runtime_metadata WHERE key = ?",
                ("schema_version",),
            ).fetchone()
            if stored_schema is None:
                raise StorageOpenError("V2 data root is missing schema version")
            version = stored_schema["value"]
            current_schema_on_open = version == SCHEMA_VERSION
            if version == SCHEMA_VERSION_V1:
                missing = V1_REQUIRED_TABLES.difference(existing_tables)
                v2_tables_present = V23_REQUIRED_TABLES.difference(V1_REQUIRED_TABLES).intersection(
                    existing_tables
                )
                if missing or v2_tables_present:
                    raise StorageOpenError("V2 data root has an incomplete v1-to-v2 migration")
                _validate_table_shapes(connection, V1_SCHEMA_STATEMENTS, V1_REQUIRED_TABLES)
                _validate_integrity(connection)
                self._migrate_v1_to_v2(connection)
                version = SCHEMA_VERSION_V2
                existing_tables = _existing_tables(connection)
            if version == SCHEMA_VERSION_V2:
                if V2_REQUIRED_TABLES.difference(existing_tables) or (
                    V23_REQUIRED_TABLES.difference(V2_REQUIRED_TABLES).intersection(existing_tables)
                ):
                    raise StorageOpenError("V2 data root has an incomplete v2-to-v3 migration")
                _validate_table_shapes(
                    connection, V1_SCHEMA_STATEMENTS + V2_MIGRATION_STATEMENTS, V2_REQUIRED_TABLES,
                )
                _validate_integrity(connection)
                self._validate_v2_migration_record(connection)
                self._migrate_v2_to_v3(connection)
                version = SCHEMA_VERSION_V3
                existing_tables = _existing_tables(connection)
            if version == SCHEMA_VERSION_V3:
                if V3_REQUIRED_TABLES.difference(existing_tables) or (
                    V23_REQUIRED_TABLES.difference(V3_REQUIRED_TABLES).intersection(existing_tables)
                ):
                    raise StorageOpenError("V2 data root has an incomplete v3-to-v4 migration")
                _validate_table_shapes(
                    connection, V1_SCHEMA_STATEMENTS + V2_MIGRATION_STATEMENTS + V3_MIGRATION_STATEMENTS,
                    V3_REQUIRED_TABLES,
                )
                _validate_integrity(connection)
                self._validate_v2_migration_record(connection)
                self._validate_v3_migration_record(connection)
                self._migrate_v3_to_v4(connection)
                version = SCHEMA_VERSION_V4
                existing_tables = _existing_tables(connection)
            if version == SCHEMA_VERSION_V4:
                if V4_REQUIRED_TABLES.difference(existing_tables) or (
                    V23_REQUIRED_TABLES.difference(V4_REQUIRED_TABLES).intersection(existing_tables)
                ):
                    raise StorageOpenError("V2 data root has an incomplete v4-to-v5 migration")
                _validate_table_shapes(
                    connection, V1_SCHEMA_STATEMENTS + V2_MIGRATION_STATEMENTS
                    + V3_MIGRATION_STATEMENTS + V4_MIGRATION_STATEMENTS, V4_REQUIRED_TABLES,
                )
                _validate_integrity(connection)
                self._validate_v2_migration_record(connection)
                self._validate_v3_migration_record(connection)
                self._validate_v4_migration_record(connection)
                self._migrate_v4_to_v5(connection)
                version = SCHEMA_VERSION_V5
                existing_tables = _existing_tables(connection)
            if version == SCHEMA_VERSION_V5:
                if V5_REQUIRED_TABLES.difference(existing_tables) or (
                    V23_REQUIRED_TABLES.difference(V5_REQUIRED_TABLES).intersection(existing_tables)
                ):
                    raise StorageOpenError("V2 data root has an incomplete v5-to-v6 migration")
                _validate_table_shapes(connection, V5_SCHEMA_STATEMENTS, V5_REQUIRED_TABLES)
                _validate_integrity(connection)
                self._validate_v2_migration_record(connection)
                self._validate_v3_migration_record(connection)
                self._validate_v4_migration_record(connection)
                self._validate_v5_migration_record(connection)
                self._migrate_v5_to_v6(connection)
                version = SCHEMA_VERSION_V6
                existing_tables = _existing_tables(connection)
            if version == SCHEMA_VERSION_V6:
                if V6_REQUIRED_TABLES.difference(existing_tables) or (
                    V23_REQUIRED_TABLES.difference(V6_REQUIRED_TABLES).intersection(existing_tables)
                ):
                    raise StorageOpenError("V2 data root has an incomplete v6-to-v7 migration")
                _validate_table_shapes(connection, V6_SCHEMA_STATEMENTS, V6_REQUIRED_TABLES)
                _validate_integrity(connection)
                self._validate_v2_migration_record(connection)
                self._validate_v3_migration_record(connection)
                self._validate_v4_migration_record(connection)
                self._validate_v5_migration_record(connection)
                self._validate_v6_migration_record(connection)
                self._migrate_v6_to_v7(connection)
                version = SCHEMA_VERSION_V7
                existing_tables = _existing_tables(connection)
            if version == SCHEMA_VERSION_V7:
                if V7_REQUIRED_TABLES.difference(existing_tables) or (
                    V23_REQUIRED_TABLES.difference(V7_REQUIRED_TABLES).intersection(existing_tables)
                ):
                    raise StorageOpenError("V2 data root has an incomplete v7-to-v8 migration")
                _validate_table_shapes(connection, V7_SCHEMA_STATEMENTS, V7_REQUIRED_TABLES)
                _validate_integrity(connection)
                self._validate_v2_migration_record(connection)
                self._validate_v3_migration_record(connection)
                self._validate_v4_migration_record(connection)
                self._validate_v5_migration_record(connection)
                self._validate_v6_migration_record(connection)
                self._validate_v7_migration_record(connection)
                self._migrate_v7_to_v8(connection)
                version = SCHEMA_VERSION_V8
                existing_tables = _existing_tables(connection)
            if version == SCHEMA_VERSION_V8:
                if V8_REQUIRED_TABLES.difference(existing_tables) or (
                    V23_REQUIRED_TABLES.difference(V8_REQUIRED_TABLES).intersection(existing_tables)
                ):
                    raise StorageOpenError("V2 data root has an incomplete v8-to-v9 migration")
                _validate_table_shapes(connection, V8_SCHEMA_STATEMENTS, V8_REQUIRED_TABLES)
                _validate_integrity(connection)
                self._validate_v2_migration_record(connection)
                self._validate_v3_migration_record(connection)
                self._validate_v4_migration_record(connection)
                self._validate_v5_migration_record(connection)
                self._validate_v6_migration_record(connection)
                self._validate_v7_migration_record(connection)
                self._validate_v8_migration_record(connection)
                self._migrate_v8_to_v9(connection)
                version = SCHEMA_VERSION_V9
                existing_tables = _existing_tables(connection)
            if version == SCHEMA_VERSION_V9:
                if V9_REQUIRED_TABLES.difference(existing_tables) or (
                    V23_REQUIRED_TABLES.difference(V9_REQUIRED_TABLES).intersection(existing_tables)
                ):
                    raise StorageOpenError("V2 data root has an incomplete v9-to-v10 migration")
                _validate_table_shapes(connection, V9_SCHEMA_STATEMENTS, V9_REQUIRED_TABLES)
                _validate_integrity(connection)
                self._validate_v2_migration_record(connection)
                self._validate_v3_migration_record(connection)
                self._validate_v4_migration_record(connection)
                self._validate_v5_migration_record(connection)
                self._validate_v6_migration_record(connection)
                self._validate_v7_migration_record(connection)
                self._validate_v8_migration_record(connection)
                self._validate_v9_migration_record(connection)
                self._migrate_v9_to_v10(connection)
                version = SCHEMA_VERSION_V10
                existing_tables = _existing_tables(connection)
            if version == SCHEMA_VERSION_V10:
                if V10_REQUIRED_TABLES.difference(existing_tables) or (
                    V23_REQUIRED_TABLES.difference(V10_REQUIRED_TABLES).intersection(existing_tables)
                ):
                    raise StorageOpenError("V2 data root has an incomplete v10-to-v11 migration")
                _validate_table_shapes(connection, V10_SCHEMA_STATEMENTS, V10_REQUIRED_TABLES)
                _validate_integrity(connection)
                for previous in range(2, 11):
                    getattr(self, f"_validate_v{previous}_migration_record")(connection)
                self._migrate_v10_to_v11(connection)
                version = SCHEMA_VERSION_V11
                existing_tables = _existing_tables(connection)
            if version == SCHEMA_VERSION_V11:
                if V11_REQUIRED_TABLES.difference(existing_tables) or (
                    V23_REQUIRED_TABLES.difference(V11_REQUIRED_TABLES).intersection(existing_tables)
                ):
                    raise StorageOpenError("V2 data root has an incomplete v11-to-v12 migration")
                _validate_table_shapes(connection, V11_SCHEMA_STATEMENTS, V11_REQUIRED_TABLES)
                _validate_integrity(connection)
                for previous in range(2, 12):
                    getattr(self, f"_validate_v{previous}_migration_record")(connection)
                self._migrate_v11_to_v12(connection)
                version = SCHEMA_VERSION_V12
                existing_tables = _existing_tables(connection)
            if version == SCHEMA_VERSION_V12:
                if V12_REQUIRED_TABLES.difference(existing_tables) or (
                    V23_REQUIRED_TABLES.difference(V12_REQUIRED_TABLES).intersection(existing_tables)
                ):
                    raise StorageOpenError("V2 data root has an incomplete v12-to-v13 migration")
                _validate_table_shapes(connection, V12_SCHEMA_STATEMENTS, V12_REQUIRED_TABLES)
                _validate_integrity(connection)
                for previous in range(2, 13):
                    getattr(self, f"_validate_v{previous}_migration_record")(connection)
                self._migrate_v12_to_v13(connection)
                version = SCHEMA_VERSION_V13
                existing_tables = _existing_tables(connection)
            if version == SCHEMA_VERSION_V13:
                if V13_REQUIRED_TABLES.difference(existing_tables) or (
                    V23_REQUIRED_TABLES.difference(V13_REQUIRED_TABLES).intersection(existing_tables)
                ):
                    raise StorageOpenError("V2 data root has an incomplete v13-to-v14 migration")
                _validate_table_shapes(connection, V13_SCHEMA_STATEMENTS, V13_REQUIRED_TABLES)
                _validate_integrity(connection)
                for previous in range(2, 14):
                    getattr(self, f"_validate_v{previous}_migration_record")(connection)
                self._migrate_v13_to_v14(connection)
                version = SCHEMA_VERSION_V14
                existing_tables = _existing_tables(connection)
            if version == SCHEMA_VERSION_V14:
                if V14_REQUIRED_TABLES.difference(existing_tables) or (
                    V23_REQUIRED_TABLES.difference(V14_REQUIRED_TABLES).intersection(existing_tables)
                ):
                    raise StorageOpenError("V2 data root has an incomplete v14-to-v15 migration")
                _validate_table_shapes(connection, V14_SCHEMA_STATEMENTS, V14_REQUIRED_TABLES)
                _validate_integrity(connection)
                for previous in range(2, 15):
                    getattr(self, f"_validate_v{previous}_migration_record")(connection)
                self._migrate_v14_to_v15(connection)
                version = SCHEMA_VERSION_V15
                existing_tables = _existing_tables(connection)
            if version == SCHEMA_VERSION_V15:
                if V15_REQUIRED_TABLES.difference(existing_tables) or (
                    V23_REQUIRED_TABLES.difference(V15_REQUIRED_TABLES).intersection(existing_tables)
                ):
                    raise StorageOpenError("V2 data root has an incomplete v15-to-v16 migration")
                _validate_table_shapes(connection, V15_SCHEMA_STATEMENTS, V15_REQUIRED_TABLES)
                _validate_integrity(connection)
                for previous in range(2, 16):
                    getattr(self, f"_validate_v{previous}_migration_record")(connection)
                self._migrate_v15_to_v16(connection)
                version = SCHEMA_VERSION_V16
                existing_tables = _existing_tables(connection)
            if version == SCHEMA_VERSION_V16:
                if V16_REQUIRED_TABLES.difference(existing_tables) or (
                    V23_REQUIRED_TABLES.difference(V16_REQUIRED_TABLES).intersection(existing_tables)
                ):
                    raise StorageOpenError("V2 data root has an incomplete v16-to-v17 migration")
                _validate_table_shapes(connection, V16_SCHEMA_STATEMENTS, V16_REQUIRED_TABLES)
                _validate_integrity(connection)
                for previous in range(2, 17):
                    getattr(self, f"_validate_v{previous}_migration_record")(connection)
                self._migrate_v16_to_v17(connection)
                version = SCHEMA_VERSION_V17
                existing_tables = _existing_tables(connection)
            if version == SCHEMA_VERSION_V17:
                if V17_REQUIRED_TABLES.difference(existing_tables) or (
                    V23_REQUIRED_TABLES.difference(V17_REQUIRED_TABLES).intersection(existing_tables)
                ):
                    raise StorageOpenError("V2 data root has an incomplete v17-to-v18 migration")
                _validate_table_shapes(connection, V17_SCHEMA_STATEMENTS, V17_REQUIRED_TABLES)
                _validate_integrity(connection)
                for previous in range(2, 18):
                    getattr(self, f"_validate_v{previous}_migration_record")(connection)
                self._migrate_v17_to_v18(connection)
                version = SCHEMA_VERSION_V18
                existing_tables = _existing_tables(connection)
            if version == SCHEMA_VERSION_V18:
                if V18_REQUIRED_TABLES.difference(existing_tables) or (
                    V23_REQUIRED_TABLES.difference(V18_REQUIRED_TABLES).intersection(existing_tables)
                ):
                    raise StorageOpenError("V2 data root has an incomplete v18-to-v19 migration")
                _validate_table_shapes(connection, V18_SCHEMA_STATEMENTS, V18_REQUIRED_TABLES)
                _validate_integrity(connection)
                for previous in range(2, 19):
                    getattr(self, f"_validate_v{previous}_migration_record")(connection)
                self._migrate_v18_to_v19(connection)
                version = SCHEMA_VERSION_V19
                existing_tables = _existing_tables(connection)
            if version == SCHEMA_VERSION_V19:
                if V19_REQUIRED_TABLES.difference(existing_tables) or (
                    V23_REQUIRED_TABLES.difference(V19_REQUIRED_TABLES).intersection(existing_tables)
                ):
                    raise StorageOpenError("V2 data root has an incomplete v19-to-v20 migration")
                _validate_table_shapes(connection, V19_SCHEMA_STATEMENTS, V19_REQUIRED_TABLES)
                _validate_integrity(connection)
                for previous in range(2, 20):
                    getattr(self, f"_validate_v{previous}_migration_record")(connection)
                self._migrate_v19_to_v20(connection)
                version = SCHEMA_VERSION_V20
                existing_tables = _existing_tables(connection)
            if version == SCHEMA_VERSION_V20:
                if V20_REQUIRED_TABLES.difference(existing_tables) or (
                    V23_REQUIRED_TABLES.difference(V20_REQUIRED_TABLES).intersection(existing_tables)
                ):
                    raise StorageOpenError("V2 data root has an incomplete v20-to-v21 migration")
                _validate_table_shapes(connection, V20_SCHEMA_STATEMENTS, V20_REQUIRED_TABLES)
                _validate_integrity(connection)
                for previous in range(2, 21):
                    getattr(self, f"_validate_v{previous}_migration_record")(connection)
                self._migrate_v20_to_v21(connection)
                version = SCHEMA_VERSION_V21
                existing_tables = _existing_tables(connection)
            if version == SCHEMA_VERSION_V21:
                if V21_REQUIRED_TABLES.difference(existing_tables) or (
                    V23_REQUIRED_TABLES.difference(V21_REQUIRED_TABLES).intersection(existing_tables)
                ):
                    raise StorageOpenError("V2 data root has an incomplete v21-to-v22 migration")
                _validate_table_shapes(connection, V21_SCHEMA_STATEMENTS, V21_REQUIRED_TABLES)
                _validate_integrity(connection)
                for previous in range(2, 22):
                    getattr(self, f"_validate_v{previous}_migration_record")(connection)
                self._migrate_v21_to_v22(connection)
                version = SCHEMA_VERSION_V22
                existing_tables = _existing_tables(connection)
            if version == SCHEMA_VERSION_V22:
                if V22_REQUIRED_TABLES.difference(existing_tables) or (
                    V23_REQUIRED_TABLES.difference(V22_REQUIRED_TABLES).intersection(existing_tables)
                ):
                    raise StorageOpenError("V2 data root has an incomplete v22-to-v23 migration")
                _validate_table_shapes(connection, V22_SCHEMA_STATEMENTS, V22_REQUIRED_TABLES)
                _validate_integrity(connection)
                for previous in range(2, 23):
                    getattr(self, f"_validate_v{previous}_migration_record")(connection)
                self._migrate_v22_to_v23(connection)
                version = SCHEMA_VERSION_V23
                existing_tables = _existing_tables(connection)
            if version == SCHEMA_VERSION_V23:
                if V23_REQUIRED_TABLES.difference(existing_tables) or (
                    V24_REQUIRED_TABLES.difference(V23_REQUIRED_TABLES).intersection(existing_tables)
                ):
                    raise StorageOpenError("V2 data root has an incomplete v23-to-v24 migration")
                _validate_table_shapes(connection, V23_SCHEMA_STATEMENTS, V23_REQUIRED_TABLES)
                _validate_integrity(connection)
                for previous in range(2, 24):
                    getattr(self, f"_validate_v{previous}_migration_record")(connection)
                self._migrate_v23_to_v24(connection)
                version = SCHEMA_VERSION_V24
                existing_tables = _existing_tables(connection)
            if version == SCHEMA_VERSION_V24:
                if V24_REQUIRED_TABLES.difference(existing_tables) or (
                    V25_REQUIRED_TABLES.difference(V24_REQUIRED_TABLES).intersection(existing_tables)
                ):
                    raise StorageOpenError("V2 data root has an incomplete v24-to-v25 migration")
                _validate_table_shapes(connection, V24_SCHEMA_STATEMENTS, V24_REQUIRED_TABLES)
                _validate_integrity(connection)
                for previous in range(2, 25):
                    getattr(self, f"_validate_v{previous}_migration_record")(connection)
                self._migrate_v24_to_v25(connection)
                version = SCHEMA_VERSION_V25
                existing_tables = _existing_tables(connection)
            if version == SCHEMA_VERSION_V25:
                if V25_REQUIRED_TABLES.difference(existing_tables) or (
                    V26_REQUIRED_TABLES.difference(V25_REQUIRED_TABLES).intersection(existing_tables)
                ):
                    raise StorageOpenError("V2 data root has an incomplete v25-to-v26 migration")
                _validate_table_shapes(connection, V25_SCHEMA_STATEMENTS, V25_REQUIRED_TABLES)
                _validate_integrity(connection)
                for previous in range(2, 26):
                    getattr(self, f"_validate_v{previous}_migration_record")(connection)
                self._migrate_v25_to_v26(connection)
                version = SCHEMA_VERSION_V26
                existing_tables = _existing_tables(connection)
            if version == SCHEMA_VERSION_V26:
                if V26_REQUIRED_TABLES.difference(existing_tables) or (
                    V27_REQUIRED_TABLES.difference(V26_REQUIRED_TABLES).intersection(existing_tables)
                ):
                    raise StorageOpenError("V2 data root has an incomplete v26-to-v27 migration")
                _validate_table_shapes(connection, V26_SCHEMA_STATEMENTS, V26_REQUIRED_TABLES)
                _validate_integrity(connection)
                for previous in range(2, 27):
                    getattr(self, f"_validate_v{previous}_migration_record")(connection)
                self._migrate_v26_to_v27(connection)
                version = SCHEMA_VERSION_V27
                existing_tables = _existing_tables(connection)
            if version == SCHEMA_VERSION_V27:
                if V27_REQUIRED_TABLES.difference(existing_tables) or (
                    V28_REQUIRED_TABLES.difference(V27_REQUIRED_TABLES).intersection(existing_tables)
                ):
                    raise StorageOpenError("V2 data root has an incomplete v27-to-v28 migration")
                _validate_table_shapes(connection, V27_SCHEMA_STATEMENTS, V27_REQUIRED_TABLES)
                _validate_integrity(connection)
                for previous in range(2, 28):
                    getattr(self, f"_validate_v{previous}_migration_record")(connection)
                self._migrate_v27_to_v28(connection)
                version = SCHEMA_VERSION_V28
                existing_tables = _existing_tables(connection)
            if version == SCHEMA_VERSION_V28:
                if V28_REQUIRED_TABLES.difference(existing_tables) or (
                    V29_REQUIRED_TABLES.difference(V28_REQUIRED_TABLES).intersection(existing_tables)
                ):
                    raise StorageOpenError("V2 data root has an incomplete v28-to-v29 migration")
                _validate_table_shapes(connection, V28_SCHEMA_STATEMENTS, V28_REQUIRED_TABLES)
                _validate_integrity(connection)
                for previous in range(2, 29):
                    getattr(self, f"_validate_v{previous}_migration_record")(connection)
                self._migrate_v28_to_v29(connection)
                version = SCHEMA_VERSION_V29
                existing_tables = _existing_tables(connection)
            if version == SCHEMA_VERSION_V29:
                if V29_REQUIRED_TABLES.difference(existing_tables) or (
                    V30_REQUIRED_TABLES.difference(V29_REQUIRED_TABLES).intersection(existing_tables)
                ):
                    raise StorageOpenError("V2 data root has an incomplete v29-to-v30 migration")
                _validate_table_shapes(connection, V29_SCHEMA_STATEMENTS, V29_REQUIRED_TABLES)
                _validate_integrity(connection)
                for previous in range(2, 30):
                    getattr(self, f"_validate_v{previous}_migration_record")(connection)
                self._migrate_v29_to_v30(connection)
                version = SCHEMA_VERSION_V30
                existing_tables = _existing_tables(connection)
            if version == SCHEMA_VERSION_V30:
                if V30_REQUIRED_TABLES.difference(existing_tables) or (
                    V31_REQUIRED_TABLES.difference(V30_REQUIRED_TABLES).intersection(existing_tables)
                ):
                    raise StorageOpenError("V2 data root has an incomplete v30-to-v31 migration")
                _validate_table_shapes(connection, V30_SCHEMA_STATEMENTS, V30_REQUIRED_TABLES)
                _validate_integrity(connection)
                for previous in range(2, 31):
                    getattr(self, f"_validate_v{previous}_migration_record")(connection)
                self._migrate_v30_to_v31(connection)
                version = SCHEMA_VERSION_V31
                existing_tables = _existing_tables(connection)
            if version == SCHEMA_VERSION_V31:
                if V31_REQUIRED_TABLES.difference(existing_tables) or (
                    V32_REQUIRED_TABLES.difference(V31_REQUIRED_TABLES).intersection(existing_tables)
                ):
                    raise StorageOpenError("V2 data root has an incomplete v31-to-v32 migration")
                _validate_table_shapes(connection, V31_SCHEMA_STATEMENTS, V31_REQUIRED_TABLES)
                _validate_integrity(connection)
                for previous in range(2, 32):
                    getattr(self, f"_validate_v{previous}_migration_record")(connection)
                self._migrate_v31_to_v32(connection)
                version = SCHEMA_VERSION_V32
                existing_tables = _existing_tables(connection)
            if version == SCHEMA_VERSION_V32:
                if V32_REQUIRED_TABLES.difference(existing_tables) or (
                    V33_REQUIRED_TABLES.difference(V32_REQUIRED_TABLES).intersection(existing_tables)
                ):
                    raise StorageOpenError("V2 data root has an incomplete v32-to-v33 migration")
                _validate_table_shapes(connection, V32_SCHEMA_STATEMENTS, V32_REQUIRED_TABLES)
                _validate_integrity(connection)
                for previous in range(2, 33):
                    getattr(self, f"_validate_v{previous}_migration_record")(connection)
                self._migrate_v32_to_v33(connection)
                version = SCHEMA_VERSION_V33
                existing_tables = _existing_tables(connection)
            if version == SCHEMA_VERSION_V33:
                if V33_REQUIRED_TABLES.difference(existing_tables) or (
                    V34_REQUIRED_TABLES.difference(V33_REQUIRED_TABLES).intersection(existing_tables)
                ):
                    raise StorageOpenError("V2 data root has an incomplete v33-to-v34 migration")
                _validate_table_shapes(connection, V33_SCHEMA_STATEMENTS, V33_REQUIRED_TABLES)
                _validate_integrity(connection)
                for previous in range(2, 34):
                    getattr(self, f"_validate_v{previous}_migration_record")(connection)
                self._migrate_v33_to_v34(connection)
                version = SCHEMA_VERSION_V34
                existing_tables = _existing_tables(connection)
            if version == SCHEMA_VERSION_V34:
                if V34_REQUIRED_TABLES.difference(existing_tables) or (
                    V35_REQUIRED_TABLES.difference(V34_REQUIRED_TABLES).intersection(existing_tables)
                ):
                    raise StorageOpenError("V2 data root has an incomplete v34-to-v35 migration")
                _validate_table_shapes(connection, V34_SCHEMA_STATEMENTS, V34_REQUIRED_TABLES)
                _validate_integrity(connection)
                for previous in range(2, 35):
                    getattr(self, f"_validate_v{previous}_migration_record")(connection)
                self._migrate_v34_to_v35(connection)
                version = SCHEMA_VERSION_V35
                existing_tables = _existing_tables(connection)
            if version == SCHEMA_VERSION_V35:
                if V35_REQUIRED_TABLES.difference(existing_tables) or "model_call_failures_v36" in existing_tables:
                    raise StorageOpenError("V2 data root has an incomplete v35-to-v36 migration")
                _validate_table_shapes(connection, V35_SCHEMA_STATEMENTS, V35_REQUIRED_TABLES)
                _validate_integrity(connection)
                for previous in range(2, 36):
                    getattr(self, f"_validate_v{previous}_migration_record")(connection)
                self._migrate_v35_to_v36(connection)
                version = SCHEMA_VERSION_V36
                existing_tables = _existing_tables(connection)
            if version == SCHEMA_VERSION_V36:
                if V36_REQUIRED_TABLES.difference(existing_tables) or "proactive_balance_polls" in existing_tables:
                    raise StorageOpenError("V2 data root has an incomplete v36-to-v37 migration")
                _validate_table_shapes(connection, V36_SCHEMA_STATEMENTS, V36_REQUIRED_TABLES)
                _validate_integrity(connection)
                for previous in range(2, 37):
                    getattr(self, f"_validate_v{previous}_migration_record")(connection)
                self._migrate_v36_to_v37(connection)
                version = SCHEMA_VERSION_V37
                existing_tables = _existing_tables(connection)
            if version == SCHEMA_VERSION_V37:
                if V37_REQUIRED_TABLES.difference(existing_tables) or "proactive_news_polls" in existing_tables:
                    raise StorageOpenError("V2 data root has an incomplete v37-to-v38 migration")
                _validate_table_shapes(connection, V37_SCHEMA_STATEMENTS, V37_REQUIRED_TABLES)
                _validate_integrity(connection)
                for previous in range(2, 38):
                    getattr(self, f"_validate_v{previous}_migration_record")(connection)
                self._migrate_v37_to_v38(connection)
                version = SCHEMA_VERSION_V38
                existing_tables = _existing_tables(connection)
            if version == SCHEMA_VERSION_V38:
                if V38_REQUIRED_TABLES.difference(existing_tables) or "role_self_review_runs" in existing_tables:
                    raise StorageOpenError("V2 data root has an incomplete v38-to-v39 migration")
                _validate_table_shapes(connection, V38_SCHEMA_STATEMENTS, V38_REQUIRED_TABLES)
                _validate_integrity(connection)
                for previous in range(2, 39):
                    getattr(self, f"_validate_v{previous}_migration_record")(connection)
                self._migrate_v38_to_v39(connection)
                version = SCHEMA_VERSION_V39
                existing_tables = _existing_tables(connection)
            if version == SCHEMA_VERSION_V39:
                if V39_REQUIRED_TABLES.difference(existing_tables) or "expression_style_runs" in existing_tables:
                    raise StorageOpenError("V2 data root has an incomplete v39-to-v40 migration")
                _validate_table_shapes(connection, V39_SCHEMA_STATEMENTS, V39_REQUIRED_TABLES)
                _validate_integrity(connection)
                for previous in range(2, 40):
                    getattr(self, f"_validate_v{previous}_migration_record")(connection)
                self._migrate_v39_to_v40(connection)
                version = SCHEMA_VERSION_V40
                existing_tables = _existing_tables(connection)
            if version == SCHEMA_VERSION_V40:
                # Group-member safety evidence is additive, so a data root that still
                # carries it is a downgraded copy rather than a half-applied upgrade.
                if V40_REQUIRED_TABLES.difference(existing_tables):
                    raise StorageOpenError("V2 data root has an incomplete v40-to-v41 migration")
                _validate_table_shapes(connection, V40_SCHEMA_STATEMENTS, V40_REQUIRED_TABLES)
                _validate_integrity(connection)
                for previous in range(2, 41):
                    getattr(self, f"_validate_v{previous}_migration_record")(connection)
                self._migrate_v40_to_v41(connection)
                version = SCHEMA_VERSION_V41
                existing_tables = _existing_tables(connection)
            if version == SCHEMA_VERSION_V41:
                # The reading archive is additive, so a data root that still carries it
                # is a downgraded copy rather than a half-applied upgrade.
                if V41_REQUIRED_TABLES.difference(existing_tables):
                    raise StorageOpenError("V2 data root has an incomplete v41-to-v42 migration")
                _validate_table_shapes(connection, V41_SCHEMA_STATEMENTS, V41_REQUIRED_TABLES)
                _validate_integrity(connection)
                for previous in range(2, 42):
                    getattr(self, f"_validate_v{previous}_migration_record")(connection)
                self._migrate_v41_to_v42(connection)
                version = SCHEMA_VERSION_V42
                existing_tables = _existing_tables(connection)
            if version == SCHEMA_VERSION_V42:
                # Reference assets are additive, so a data root that still carries
                # them is a downgraded copy rather than a half-applied upgrade.
                if V42_REQUIRED_TABLES.difference(existing_tables):
                    raise StorageOpenError("V2 data root has an incomplete v42-to-v43 migration")
                _validate_table_shapes(connection, V42_SCHEMA_STATEMENTS, V42_REQUIRED_TABLES)
                _validate_integrity(connection)
                for previous in range(2, 43):
                    getattr(self, f"_validate_v{previous}_migration_record")(connection)
                self._migrate_v42_to_v43(connection)
                version = SCHEMA_VERSION_V43
                existing_tables = _existing_tables(connection)
            if version == SCHEMA_VERSION_V43:
                # The trigger cursors are additive, so a data root that still carries
                # them is a downgraded copy rather than a half-applied upgrade.
                if V43_REQUIRED_TABLES.difference(existing_tables):
                    raise StorageOpenError("V2 data root has an incomplete v43-to-v44 migration")
                _validate_table_shapes(connection, V43_SCHEMA_STATEMENTS, V43_REQUIRED_TABLES)
                _validate_integrity(connection)
                for previous in range(2, 44):
                    getattr(self, f"_validate_v{previous}_migration_record")(connection)
                self._migrate_v43_to_v44(connection)
                version = SCHEMA_VERSION_V44
                existing_tables = _existing_tables(connection)
            if version == SCHEMA_VERSION_V44:
                # Persona draft versions are additive, so a data root that still
                # carries them is a downgraded copy rather than a half-applied
                # upgrade.
                if V44_REQUIRED_TABLES.difference(existing_tables):
                    raise StorageOpenError("V2 data root has an incomplete v44-to-v45 migration")
                _validate_table_shapes(connection, V44_SCHEMA_STATEMENTS, V44_REQUIRED_TABLES)
                _validate_integrity(connection)
                for previous in range(2, 45):
                    getattr(self, f"_validate_v{previous}_migration_record")(connection)
                self._migrate_v44_to_v45(connection)
                version = SCHEMA_VERSION_V45
                existing_tables = _existing_tables(connection)
            if version == SCHEMA_VERSION_V45:
                _validate_table_shapes(connection, V45_SCHEMA_STATEMENTS, V45_REQUIRED_TABLES)
                _validate_integrity(connection)
                for previous in range(2, 46):
                    getattr(self, f"_validate_v{previous}_migration_record")(connection)
                self._migrate_v45_to_v46(connection)
                version = SCHEMA_VERSION_V46
                existing_tables = _existing_tables(connection)
            if version == SCHEMA_VERSION_V46:
                if V46_REQUIRED_TABLES.difference(existing_tables):
                    raise StorageOpenError("V2 data root has an incomplete v46-to-v47 migration")
                _validate_table_shapes(connection, V46_SCHEMA_STATEMENTS, V46_REQUIRED_TABLES)
                _validate_integrity(connection)
                for previous in range(2, 47):
                    getattr(self, f"_validate_v{previous}_migration_record")(connection)
                self._migrate_v46_to_v47(connection)
                version = SCHEMA_VERSION_V47
                existing_tables = _existing_tables(connection)
            if version == SCHEMA_VERSION_V47:
                if V47_REQUIRED_TABLES.difference(existing_tables):
                    raise StorageOpenError("V2 data root has an incomplete v47-to-v48 migration")
                _validate_table_shapes(connection, V47_SCHEMA_STATEMENTS, V47_REQUIRED_TABLES)
                _validate_integrity(connection)
                for previous in range(2, 48):
                    getattr(self, f"_validate_v{previous}_migration_record")(connection)
                self._migrate_v47_to_v48(connection)
                version = SCHEMA_VERSION_V48
                existing_tables = _existing_tables(connection)
            if version == SCHEMA_VERSION_V48:
                if V48_REQUIRED_TABLES.difference(existing_tables):
                    raise StorageOpenError("V2 data root has an incomplete v48-to-v49 migration")
                _validate_table_shapes(connection, V48_SCHEMA_STATEMENTS, V48_REQUIRED_TABLES)
                _validate_integrity(connection)
                for previous in range(2, 49):
                    getattr(self, f"_validate_v{previous}_migration_record")(connection)
                self._migrate_v48_to_v49(connection)
                version = SCHEMA_VERSION_V49
                existing_tables = _existing_tables(connection)
            if version == SCHEMA_VERSION_V49:
                _validate_table_shapes(connection, V49_SCHEMA_STATEMENTS, V49_REQUIRED_TABLES)
                _validate_integrity(connection)
                for previous in range(2, 50):
                    getattr(self, f"_validate_v{previous}_migration_record")(connection)
                self._migrate_v49_to_v50(connection)
                version = SCHEMA_VERSION_V50
                existing_tables = _existing_tables(connection)
            if version == SCHEMA_VERSION_V50:
                _validate_table_shapes(connection, V50_SCHEMA_STATEMENTS, V50_REQUIRED_TABLES)
                _validate_integrity(connection)
                for previous in range(2, 51):
                    getattr(self, f"_validate_v{previous}_migration_record")(connection)
                self._migrate_v50_to_v51(connection)
                version = SCHEMA_VERSION_V51
                existing_tables = _existing_tables(connection)
            if version == SCHEMA_VERSION_V51:
                _validate_table_shapes(connection, V51_SCHEMA_STATEMENTS, V51_REQUIRED_TABLES)
                _validate_integrity(connection)
                for previous in range(2, 52):
                    getattr(self, f"_validate_v{previous}_migration_record")(connection)
                self._migrate_v51_to_v52(connection)
                version = SCHEMA_VERSION_V52
                existing_tables = _existing_tables(connection)
            if version == SCHEMA_VERSION_V52:
                if V53_REQUIRED_TABLES.difference(V52_REQUIRED_TABLES).intersection(existing_tables):
                    raise StorageOpenError("V2 data root has an incomplete v52-to-v53 migration")
                _validate_table_shapes(connection, V52_SCHEMA_STATEMENTS, V52_REQUIRED_TABLES)
                _validate_integrity(connection)
                for previous in range(2, 53):
                    getattr(self, f"_validate_v{previous}_migration_record")(connection)
                self._migrate_v52_to_v53(connection)
                version = SCHEMA_VERSION_V53
                existing_tables = _existing_tables(connection)
            if version == SCHEMA_VERSION_V53:
                if V54_REQUIRED_TABLES.difference(V53_REQUIRED_TABLES).intersection(existing_tables):
                    raise StorageOpenError("V2 data root has an incomplete v53-to-v54 migration")
                _validate_table_shapes(connection, V53_SCHEMA_STATEMENTS, V53_REQUIRED_TABLES)
                _validate_integrity(connection)
                for previous in range(2, 54):
                    getattr(self, f"_validate_v{previous}_migration_record")(connection)
                self._migrate_v53_to_v54(connection)
                version = SCHEMA_VERSION_V54
                existing_tables = _existing_tables(connection)
            if version == SCHEMA_VERSION_V54:
                _validate_table_shapes(connection, V54_SCHEMA_STATEMENTS, V54_REQUIRED_TABLES)
                _validate_integrity(connection)
                for previous in range(2, 55):
                    getattr(self, f"_validate_v{previous}_migration_record")(connection)
                self._migrate_v54_to_v55(connection)
                version = SCHEMA_VERSION_V55
                existing_tables = _existing_tables(connection)
            if version == SCHEMA_VERSION_V55:
                _validate_table_shapes(connection, V55_SCHEMA_STATEMENTS, V55_REQUIRED_TABLES)
                _validate_integrity(connection)
                for previous in range(2, 56):
                    getattr(self, f"_validate_v{previous}_migration_record")(connection)
                self._migrate_v55_to_v56(connection)
                version = SCHEMA_VERSION_V56
                existing_tables = _existing_tables(connection)
            if version == SCHEMA_VERSION_V56:
                _validate_table_shapes(connection, V56_SCHEMA_STATEMENTS, V56_REQUIRED_TABLES)
                _validate_integrity(connection)
                for previous in range(2, 57):
                    getattr(self, f"_validate_v{previous}_migration_record")(connection)
                self._migrate_v56_to_v57(connection)
                version = SCHEMA_VERSION_V57
                existing_tables = _existing_tables(connection)
            if version == SCHEMA_VERSION_V57:
                _validate_table_shapes(connection, V57_SCHEMA_STATEMENTS, V57_REQUIRED_TABLES)
                _validate_integrity(connection)
                for previous in range(2, 58):
                    getattr(self, f"_validate_v{previous}_migration_record")(connection)
                self._migrate_v57_to_v58(connection)
                version = SCHEMA_VERSION_V58
                existing_tables = _existing_tables(connection)
            if version == SCHEMA_VERSION_V58:
                _validate_table_shapes(connection, V58_SCHEMA_STATEMENTS, V58_REQUIRED_TABLES)
                _validate_integrity(connection)
                for previous in range(2, 59):
                    getattr(self, f"_validate_v{previous}_migration_record")(connection)
                self._migrate_v58_to_v59(connection)
                version = SCHEMA_VERSION_V59
                existing_tables = _existing_tables(connection)
            if version == SCHEMA_VERSION_V59:
                _validate_table_shapes(connection, V59_SCHEMA_STATEMENTS, V59_REQUIRED_TABLES)
                _validate_integrity(connection)
                for previous in range(2, 60):
                    getattr(self, f"_validate_v{previous}_migration_record")(connection)
                self._migrate_v59_to_v60(connection)
                version = SCHEMA_VERSION_V60
                existing_tables = _existing_tables(connection)
            if version == SCHEMA_VERSION_V60:
                _validate_table_shapes(connection, V60_SCHEMA_STATEMENTS, V60_REQUIRED_TABLES)
                _validate_integrity(connection)
                for previous in range(2, 61):
                    getattr(self, f"_validate_v{previous}_migration_record")(connection)
                self._migrate_v60_to_v61(connection)
                version = SCHEMA_VERSION_V61
                existing_tables = _existing_tables(connection)
            if version == SCHEMA_VERSION_V61:
                _validate_table_shapes(connection, V61_SCHEMA_STATEMENTS, V61_REQUIRED_TABLES)
                _validate_integrity(connection)
                for previous in range(2, 62):
                    getattr(self, f"_validate_v{previous}_migration_record")(connection)
                self._migrate_v61_to_v62(connection)
                version = SCHEMA_VERSION_V62
                existing_tables = _existing_tables(connection)
            if version == SCHEMA_VERSION_V62:
                _validate_table_shapes(connection, V62_SCHEMA_STATEMENTS, V62_REQUIRED_TABLES)
                _validate_integrity(connection)
                for previous in range(2, 63):
                    getattr(self, f"_validate_v{previous}_migration_record")(connection)
                self._migrate_v62_to_v63(connection)
                version = SCHEMA_VERSION_V63
                existing_tables = _existing_tables(connection)
            if version == SCHEMA_VERSION_V63:
                _validate_table_shapes(connection, V63_SCHEMA_STATEMENTS, V63_REQUIRED_TABLES)
                _validate_integrity(connection)
                for previous in range(2, 64):
                    getattr(self, f"_validate_v{previous}_migration_record")(connection)
                self._migrate_v63_to_v64(connection)
                version = SCHEMA_VERSION_V64
                existing_tables = _existing_tables(connection)
            if version == SCHEMA_VERSION_V64:
                _validate_table_shapes(connection, V64_SCHEMA_STATEMENTS, V64_REQUIRED_TABLES)
                _validate_integrity(connection)
                for previous in range(2, 65):
                    getattr(self, f"_validate_v{previous}_migration_record")(connection)
                self._migrate_v64_to_v65(connection)
                version = SCHEMA_VERSION_V65
                existing_tables = _existing_tables(connection)
            if version == SCHEMA_VERSION_V65:
                _validate_table_shapes(connection, V65_SCHEMA_STATEMENTS, V65_REQUIRED_TABLES)
                _validate_integrity(connection)
                for previous in range(2, 66):
                    getattr(self, f"_validate_v{previous}_migration_record")(connection)
                self._migrate_v65_to_v66(connection)
                version = SCHEMA_VERSION_V66
                existing_tables = _existing_tables(connection)
            if version == SCHEMA_VERSION_V66:
                _validate_table_shapes(connection, V66_SCHEMA_STATEMENTS, V66_REQUIRED_TABLES)
                _validate_integrity(connection)
                for previous in range(2, 67):
                    getattr(self, f"_validate_v{previous}_migration_record")(connection)
                self._migrate_v66_to_v67(connection)
                version = SCHEMA_VERSION_V67
                existing_tables = _existing_tables(connection)
            if version == SCHEMA_VERSION_V67:
                _validate_table_shapes(connection, V67_SCHEMA_STATEMENTS, V67_REQUIRED_TABLES)
                _validate_integrity(connection)
                for previous in range(2, 68):
                    getattr(self, f"_validate_v{previous}_migration_record")(connection)
                self._migrate_v67_to_v68(connection)
                version = SCHEMA_VERSION_V68
                existing_tables = _existing_tables(connection)
            if version == SCHEMA_VERSION_V68:
                _validate_table_shapes(connection, V68_SCHEMA_STATEMENTS, V68_REQUIRED_TABLES)
                _validate_integrity(connection)
                for previous in range(2, 69):
                    getattr(self, f"_validate_v{previous}_migration_record")(connection)
                self._migrate_v68_to_v69(connection)
                version = SCHEMA_VERSION_V69
                existing_tables = _existing_tables(connection)
            forward_compatible = version != SCHEMA_VERSION and version in FORWARD_COMPATIBLE_SCHEMA_VERSIONS
            if version != SCHEMA_VERSION and not forward_compatible:
                raise StorageOpenError("V2 data root has an incompatible schema version")
            early_v70 = version == "companion-v2.storage.v70" and self._prepare_early_v70_laya_schema(connection)
            missing = V69_REQUIRED_TABLES.difference(existing_tables)
            if missing:
                raise StorageOpenError("V2 data root is missing required schema objects")
            _validate_table_shapes(connection, V69_SCHEMA_STATEMENTS, V69_REQUIRED_TABLES,
                                   allow_extra=forward_compatible)
            # Each schema migration runs a full integrity check (PRAGMA quick_check
            # + foreign keys) at its boundary. Steady-state opens skip the full-page
            # quick_check scan, but still run a lightweight PRAGMA foreign_key_check
            # so dangling child rows are quarantined before breaking automatic backups.
            if not current_schema_on_open:
                _validate_integrity(connection)
            else:
                _validate_foreign_keys(connection)
            self._validate_v2_migration_record(connection)
            self._validate_v3_migration_record(connection)
            self._validate_v4_migration_record(connection)
            self._validate_v5_migration_record(connection)
            self._validate_v6_migration_record(connection)
            self._validate_v7_migration_record(connection)
            self._validate_v8_migration_record(connection)
            self._validate_v9_migration_record(connection)
            self._validate_v10_migration_record(connection)
            self._validate_v11_migration_record(connection)
            self._validate_v12_migration_record(connection)
            self._validate_v13_migration_record(connection)
            self._validate_v14_migration_record(connection)
            self._validate_v15_migration_record(connection)
            self._validate_v16_migration_record(connection)
            self._validate_v17_migration_record(connection)
            self._validate_v18_migration_record(connection)
            self._validate_v19_migration_record(connection)
            self._validate_v20_migration_record(connection)
            self._validate_v21_migration_record(connection)
            self._validate_v63_migration_record(connection)
            self._validate_v22_migration_record(connection)
            self._validate_v23_migration_record(connection)
            self._validate_v24_migration_record(connection)
            self._validate_v25_migration_record(connection)
            self._validate_v26_migration_record(connection)
            self._validate_v27_migration_record(connection)
            self._validate_v28_migration_record(connection)
            self._validate_v29_migration_record(connection)
            self._validate_v30_migration_record(connection)
            self._validate_v31_migration_record(connection)
            self._validate_v32_migration_record(connection)
            self._validate_v33_migration_record(connection)
            self._validate_v34_migration_record(connection)
            self._validate_v35_migration_record(connection)
            self._validate_v36_migration_record(connection)
            self._validate_v37_migration_record(connection)
            self._validate_v38_migration_record(connection)
            self._validate_v39_migration_record(connection)
            self._validate_v40_migration_record(connection)
            self._validate_v41_migration_record(connection)
            self._validate_v42_migration_record(connection)
            self._validate_v43_migration_record(connection)
            self._validate_v44_migration_record(connection)
            self._validate_v45_migration_record(connection)
            self._validate_v46_migration_record(connection)
            self._validate_v47_migration_record(connection)
            self._validate_v48_migration_record(connection)
            self._validate_v49_migration_record(connection)
            self._validate_v50_migration_record(connection)
            self._validate_v51_migration_record(connection)
            self._validate_v52_migration_record(connection)
            self._validate_v53_migration_record(connection)
            self._validate_v54_migration_record(connection)
            self._validate_v55_migration_record(connection)
            self._validate_v56_migration_record(connection)
            self._validate_v57_migration_record(connection)
            self._validate_v58_migration_record(connection)
            self._validate_v59_migration_record(connection)
            self._validate_v60_migration_record(connection)
            self._validate_v61_migration_record(connection)
            self._validate_v62_migration_record(connection)
            self._validate_v64_migration_record(connection)
            self._validate_v65_migration_record(connection)
            self._validate_v66_migration_record(connection)
            self._validate_v67_migration_record(connection)
            self._validate_v68_migration_record(connection)
            if not early_v70:
                self._validate_v69_migration_record(connection)
            self._schema_indexes_changed = self._ensure_performance_indexes(connection)

    @staticmethod
    def _ensure_performance_indexes(connection: sqlite3.Connection) -> bool:
        changed = False
        tables = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' AND name IS NOT NULL"
            )
        }
        existing = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'index' AND name IS NOT NULL"
            )
        }
        for table_name, name, statement in StorageRuntime._PERFORMANCE_INDEX_STATEMENTS:
            if table_name in tables and name not in existing:
                connection.execute(statement)
                existing.add(name)
                changed = True
        from .hot_indexes import ensure_archive_and_native_indexes, ensure_hot_table_indexes
        if ensure_hot_table_indexes(connection, tables=tables, existing_indexes=existing):
            changed = True
        if "wardrobe_items" in tables:
            from .reference_asset_schema import WARDROBE_EXTENSION_TABLES, ensure_wardrobe_extension_tables
            if not WARDROBE_EXTENSION_TABLES.issubset(tables):
                changed |= ensure_wardrobe_extension_tables(connection)
        if "conversation_native_turns" in tables or "conversation_native_observations" in tables:
            from .native_conversation_schema import ensure_native_conversation_migrations
            if ensure_native_conversation_migrations(connection):
                changed = True
        if "astrbot_core_reply_observations" in tables:
            from .core_reply_telemetry_schema import ensure_core_reply_telemetry_migrations
            if ensure_core_reply_telemetry_migrations(connection):
                changed = True
        if ensure_archive_and_native_indexes(connection, tables=tables, existing_indexes=existing):
            changed = True
        if "conversation_contexts" in tables:
            from .native_dedup import drop_dead_native_indexes, ensure_dedup_tables
            if ensure_dedup_tables(connection):
                changed = True
            if drop_dead_native_indexes(connection):
                changed = True
        return changed

    @staticmethod
    def _prepare_early_v70_laya_schema(connection):
        records = tuple(tuple(row) for row in connection.execute(
            "SELECT migration_id, from_version, to_version, fingerprint FROM schema_migrations "
            "WHERE migration_id IN (?, ?) ORDER BY migration_id",
            tuple(record[0] for record in _EARLY_V70_MIGRATIONS)))
        if records != _EARLY_V70_MIGRATIONS:
            return False
        columns = {row["name"] for row in connection.execute("PRAGMA table_info(laya_decision_events)")}
        if "scope_key" not in columns:
            for statement in V69_MIGRATION_STATEMENTS:
                connection.execute(statement)
        return True

    def _migrate_v53_to_v54(self, connection):
        for statement in V54_MIGRATION_STATEMENTS:
            connection.execute(statement)
        _validate_table_shapes(connection, V54_SCHEMA_STATEMENTS, V54_REQUIRED_TABLES)
        _validate_integrity(connection)
        connection.execute("INSERT INTO schema_migrations VALUES (?, ?, ?, ?, ?)", (
            MIGRATION_V53_TO_V54_ID, SCHEMA_VERSION_V53, SCHEMA_VERSION_V54,
            MIGRATION_V53_TO_V54_FINGERPRINT, datetime.now(timezone.utc).isoformat()))
        changed = connection.execute("UPDATE runtime_metadata SET value = ? WHERE key = ? AND value = ?",
                                     (SCHEMA_VERSION_V54, "schema_version", SCHEMA_VERSION_V53))
        if changed.rowcount != 1:
            raise StorageOpenError("V2 v54 migration lost its schema boundary")

    @staticmethod
    def _validate_v54_migration_record(connection):
        row = connection.execute("SELECT * FROM schema_migrations WHERE migration_id = ?",
                                 (MIGRATION_V53_TO_V54_ID,)).fetchone()
        if row is None or (row["from_version"] != SCHEMA_VERSION_V53 or row["to_version"] != SCHEMA_VERSION_V54
                           or row["fingerprint"] != MIGRATION_V53_TO_V54_FINGERPRINT):
            raise StorageOpenError("V2 data root has an untrusted v54 migration record")

    def _migrate_v54_to_v55(self, connection):
        for statement in V55_MIGRATION_STATEMENTS:
            connection.execute(statement)
        _validate_table_shapes(connection, V55_SCHEMA_STATEMENTS, V55_REQUIRED_TABLES)
        _validate_integrity(connection)
        connection.execute("INSERT INTO schema_migrations VALUES (?, ?, ?, ?, ?)", (
            MIGRATION_V54_TO_V55_ID, SCHEMA_VERSION_V54, SCHEMA_VERSION_V55,
            MIGRATION_V54_TO_V55_FINGERPRINT, datetime.now(timezone.utc).isoformat()))
        changed = connection.execute("UPDATE runtime_metadata SET value = ? WHERE key = ? AND value = ?",
                                     (SCHEMA_VERSION_V55, "schema_version", SCHEMA_VERSION_V54))
        if changed.rowcount != 1:
            raise StorageOpenError("V2 v55 migration lost its schema boundary")

    @staticmethod
    def _validate_v55_migration_record(connection):
        row = connection.execute("SELECT * FROM schema_migrations WHERE migration_id = ?",
                                 (MIGRATION_V54_TO_V55_ID,)).fetchone()
        if row is None or (row["from_version"] != SCHEMA_VERSION_V54 or row["to_version"] != SCHEMA_VERSION_V55
                           or row["fingerprint"] != MIGRATION_V54_TO_V55_FINGERPRINT):
            raise StorageOpenError("V2 data root has an untrusted v55 migration record")

    def _migrate_v55_to_v56(self, connection):
        for statement in V56_MIGRATION_STATEMENTS:
            connection.execute(statement)
        _validate_table_shapes(connection, V56_SCHEMA_STATEMENTS, V56_REQUIRED_TABLES)
        _validate_integrity(connection)
        connection.execute("INSERT INTO schema_migrations VALUES (?, ?, ?, ?, ?)", (
            MIGRATION_V55_TO_V56_ID, SCHEMA_VERSION_V55, SCHEMA_VERSION_V56,
            MIGRATION_V55_TO_V56_FINGERPRINT, datetime.now(timezone.utc).isoformat()))
        changed = connection.execute("UPDATE runtime_metadata SET value = ? WHERE key = ? AND value = ?",
                                     (SCHEMA_VERSION_V56, "schema_version", SCHEMA_VERSION_V55))
        if changed.rowcount != 1:
            raise StorageOpenError("V2 v56 migration lost its schema boundary")

    @staticmethod
    def _validate_v56_migration_record(connection):
        row = connection.execute("SELECT * FROM schema_migrations WHERE migration_id = ?",
                                 (MIGRATION_V55_TO_V56_ID,)).fetchone()
        if row is None or (row["from_version"] != SCHEMA_VERSION_V55 or row["to_version"] != SCHEMA_VERSION_V56
                           or row["fingerprint"] != MIGRATION_V55_TO_V56_FINGERPRINT):
            raise StorageOpenError("V2 data root has an untrusted v56 migration record")

    def _migrate_v56_to_v57(self, connection):
        for statement in V57_MIGRATION_STATEMENTS:
            connection.execute(statement)
        _validate_table_shapes(connection, V57_SCHEMA_STATEMENTS, V57_REQUIRED_TABLES)
        _validate_integrity(connection)
        connection.execute("INSERT INTO schema_migrations VALUES (?, ?, ?, ?, ?)", (
            MIGRATION_V56_TO_V57_ID, SCHEMA_VERSION_V56, SCHEMA_VERSION_V57,
            MIGRATION_V56_TO_V57_FINGERPRINT, datetime.now(timezone.utc).isoformat()))
        changed = connection.execute("UPDATE runtime_metadata SET value = ? WHERE key = ? AND value = ?",
                                     (SCHEMA_VERSION_V57, "schema_version", SCHEMA_VERSION_V56))
        if changed.rowcount != 1:
            raise StorageOpenError("V2 v57 migration lost its schema boundary")

    @staticmethod
    def _validate_v57_migration_record(connection):
        row = connection.execute("SELECT * FROM schema_migrations WHERE migration_id = ?",
                                 (MIGRATION_V56_TO_V57_ID,)).fetchone()
        if row is None or (row["from_version"] != SCHEMA_VERSION_V56 or row["to_version"] != SCHEMA_VERSION_V57
                           or row["fingerprint"] != MIGRATION_V56_TO_V57_FINGERPRINT):
            raise StorageOpenError("V2 data root has an untrusted v57 migration record")

    def _migrate_v57_to_v58(self, connection):
        for statement in V58_MIGRATION_STATEMENTS:
            connection.execute(statement)
        _validate_table_shapes(connection, V58_SCHEMA_STATEMENTS, V58_REQUIRED_TABLES)
        _validate_integrity(connection)
        connection.execute("INSERT INTO schema_migrations VALUES (?, ?, ?, ?, ?)", (
            MIGRATION_V57_TO_V58_ID, SCHEMA_VERSION_V57, SCHEMA_VERSION_V58,
            MIGRATION_V57_TO_V58_FINGERPRINT, datetime.now(timezone.utc).isoformat()))
        changed = connection.execute("UPDATE runtime_metadata SET value = ? WHERE key = ? AND value = ?",
                                     (SCHEMA_VERSION_V58, "schema_version", SCHEMA_VERSION_V57))
        if changed.rowcount != 1:
            raise StorageOpenError("V2 v58 migration lost its schema boundary")

    @staticmethod
    def _validate_v58_migration_record(connection):
        row = connection.execute("SELECT * FROM schema_migrations WHERE migration_id = ?",
                                 (MIGRATION_V57_TO_V58_ID,)).fetchone()
        if row is None or (row["from_version"] != SCHEMA_VERSION_V57 or row["to_version"] != SCHEMA_VERSION_V58
                           or row["fingerprint"] != MIGRATION_V57_TO_V58_FINGERPRINT):
            raise StorageOpenError("V2 data root has an untrusted v58 migration record")

    def _migrate_v58_to_v59(self, connection):
        for statement in V59_MIGRATION_STATEMENTS:
            connection.execute(statement)
        _validate_table_shapes(connection, V59_SCHEMA_STATEMENTS, V59_REQUIRED_TABLES)
        _validate_integrity(connection)
        connection.execute("INSERT INTO schema_migrations VALUES (?, ?, ?, ?, ?)", (
            MIGRATION_V58_TO_V59_ID, SCHEMA_VERSION_V58, SCHEMA_VERSION_V59,
            MIGRATION_V58_TO_V59_FINGERPRINT, datetime.now(timezone.utc).isoformat()))
        changed = connection.execute("UPDATE runtime_metadata SET value = ? WHERE key = ? AND value = ?",
                                     (SCHEMA_VERSION_V59, "schema_version", SCHEMA_VERSION_V58))
        if changed.rowcount != 1:
            raise StorageOpenError("V2 v59 migration lost its schema boundary")

    @staticmethod
    def _validate_v59_migration_record(connection):
        row = connection.execute("SELECT * FROM schema_migrations WHERE migration_id = ?",
                                 (MIGRATION_V58_TO_V59_ID,)).fetchone()
        if row is None or (row["from_version"] != SCHEMA_VERSION_V58 or row["to_version"] != SCHEMA_VERSION_V59
                           or row["fingerprint"] != MIGRATION_V58_TO_V59_FINGERPRINT):
            raise StorageOpenError("V2 data root has an untrusted v59 migration record")

    def _migrate_v59_to_v60(self, connection):
        for statement in V60_MIGRATION_STATEMENTS:
            connection.execute(statement)
        _validate_table_shapes(connection, V60_SCHEMA_STATEMENTS, V60_REQUIRED_TABLES)
        _validate_integrity(connection)
        connection.execute("INSERT INTO schema_migrations VALUES (?, ?, ?, ?, ?)", (
            MIGRATION_V59_TO_V60_ID, SCHEMA_VERSION_V59, SCHEMA_VERSION_V60,
            MIGRATION_V59_TO_V60_FINGERPRINT, datetime.now(timezone.utc).isoformat()))
        changed = connection.execute("UPDATE runtime_metadata SET value = ? WHERE key = ? AND value = ?",
                                     (SCHEMA_VERSION_V60, "schema_version", SCHEMA_VERSION_V59))
        if changed.rowcount != 1:
            raise StorageOpenError("V2 v60 migration lost its schema boundary")

    @staticmethod
    def _validate_v60_migration_record(connection):
        row = connection.execute("SELECT * FROM schema_migrations WHERE migration_id = ?",
                                 (MIGRATION_V59_TO_V60_ID,)).fetchone()
        if row is None or (row["from_version"] != SCHEMA_VERSION_V59 or row["to_version"] != SCHEMA_VERSION_V60
                           or row["fingerprint"] != MIGRATION_V59_TO_V60_FINGERPRINT):
            raise StorageOpenError("V2 data root has an untrusted v60 migration record")

    def _migrate_v60_to_v61(self, connection):
        for statement in V61_MIGRATION_STATEMENTS:
            connection.execute(statement)
        _validate_table_shapes(connection, V61_SCHEMA_STATEMENTS, V61_REQUIRED_TABLES)
        _validate_integrity(connection)
        connection.execute("INSERT INTO schema_migrations VALUES (?, ?, ?, ?, ?)", (
            MIGRATION_V60_TO_V61_ID, SCHEMA_VERSION_V60, SCHEMA_VERSION_V61,
            MIGRATION_V60_TO_V61_FINGERPRINT, datetime.now(timezone.utc).isoformat()))
        changed = connection.execute("UPDATE runtime_metadata SET value = ? WHERE key = ? AND value = ?",
                                     (SCHEMA_VERSION_V61, "schema_version", SCHEMA_VERSION_V60))
        if changed.rowcount != 1:
            raise StorageOpenError("V2 v61 migration lost its schema boundary")

    @staticmethod
    def _validate_v61_migration_record(connection):
        row = connection.execute("SELECT * FROM schema_migrations WHERE migration_id = ?",
                                 (MIGRATION_V60_TO_V61_ID,)).fetchone()
        if row is None or (row["from_version"] != SCHEMA_VERSION_V60 or row["to_version"] != SCHEMA_VERSION_V61
                           or row["fingerprint"] != MIGRATION_V60_TO_V61_FINGERPRINT):
            raise StorageOpenError("V2 data root has an untrusted v61 migration record")

    def _migrate_v61_to_v62(self, connection):
        for statement in V62_MIGRATION_STATEMENTS:
            connection.execute(statement)
        _validate_table_shapes(connection, V62_SCHEMA_STATEMENTS, V62_REQUIRED_TABLES)
        _validate_integrity(connection)
        connection.execute("INSERT INTO schema_migrations VALUES (?, ?, ?, ?, ?)", (
            MIGRATION_V61_TO_V62_ID, SCHEMA_VERSION_V61, SCHEMA_VERSION_V62,
            MIGRATION_V61_TO_V62_FINGERPRINT, datetime.now(timezone.utc).isoformat()))
        changed = connection.execute("UPDATE runtime_metadata SET value = ? WHERE key = ? AND value = ?",
                                     (SCHEMA_VERSION_V62, "schema_version", SCHEMA_VERSION_V61))
        if changed.rowcount != 1:
            raise StorageOpenError("V2 v62 migration lost its schema boundary")

    @staticmethod
    def _validate_v62_migration_record(connection):
        row = connection.execute("SELECT * FROM schema_migrations WHERE migration_id = ?",
                                 (MIGRATION_V61_TO_V62_ID,)).fetchone()
        if row is None or (row["from_version"] != SCHEMA_VERSION_V61 or row["to_version"] != SCHEMA_VERSION_V62
                           or row["fingerprint"] != MIGRATION_V61_TO_V62_FINGERPRINT):
            raise StorageOpenError("V2 data root has an untrusted v62 migration record")

    def _migrate_v62_to_v63(self, connection):
        for statement in V63_MIGRATION_STATEMENTS:
            connection.execute(statement)
        _validate_table_shapes(connection, V63_SCHEMA_STATEMENTS, V63_REQUIRED_TABLES)
        _validate_integrity(connection)
        connection.execute("INSERT INTO schema_migrations VALUES (?, ?, ?, ?, ?)", (
            MIGRATION_V62_TO_V63_ID, SCHEMA_VERSION_V62, SCHEMA_VERSION_V63,
            MIGRATION_V62_TO_V63_FINGERPRINT, datetime.now(timezone.utc).isoformat()))
        changed = connection.execute("UPDATE runtime_metadata SET value = ? WHERE key = ? AND value = ?",
                                     (SCHEMA_VERSION_V63, "schema_version", SCHEMA_VERSION_V62))
        if changed.rowcount != 1:
            raise StorageOpenError("V2 v63 migration lost its schema boundary")

    @staticmethod
    def _validate_v63_migration_record(connection):
        row = connection.execute("SELECT * FROM schema_migrations WHERE migration_id = ?",
                                 (MIGRATION_V62_TO_V63_ID,)).fetchone()
        if row is None or (row["from_version"] != SCHEMA_VERSION_V62 or row["to_version"] != SCHEMA_VERSION_V63
                           or row["fingerprint"] != MIGRATION_V62_TO_V63_FINGERPRINT):
            raise StorageOpenError("V2 data root has an untrusted v63 migration record")

    def _migrate_v63_to_v64(self, connection):
        for statement in V64_MIGRATION_STATEMENTS:
            connection.execute(statement)
        _validate_table_shapes(connection, V64_SCHEMA_STATEMENTS, V64_REQUIRED_TABLES)
        _validate_integrity(connection)
        connection.execute("INSERT INTO schema_migrations VALUES (?, ?, ?, ?, ?)", (
            MIGRATION_V63_TO_V64_ID, SCHEMA_VERSION_V63, SCHEMA_VERSION_V64,
            MIGRATION_V63_TO_V64_FINGERPRINT, datetime.now(timezone.utc).isoformat()))
        changed = connection.execute("UPDATE runtime_metadata SET value = ? WHERE key = ? AND value = ?",
                                     (SCHEMA_VERSION_V64, "schema_version", SCHEMA_VERSION_V63))
        if changed.rowcount != 1:
            raise StorageOpenError("V2 v64 migration lost its schema boundary")

    @staticmethod
    def _validate_v64_migration_record(connection):
        row = connection.execute("SELECT * FROM schema_migrations WHERE migration_id = ?",
                                 (MIGRATION_V63_TO_V64_ID,)).fetchone()
        if row is None or (row["from_version"] != SCHEMA_VERSION_V63 or row["to_version"] != SCHEMA_VERSION_V64
                           or row["fingerprint"] != MIGRATION_V63_TO_V64_FINGERPRINT):
            raise StorageOpenError("V2 data root has an untrusted v64 migration record")

    def _migrate_v64_to_v65(self, connection):
        for statement in V65_MIGRATION_STATEMENTS:
            connection.execute(statement)
        _validate_table_shapes(connection, V65_SCHEMA_STATEMENTS, V65_REQUIRED_TABLES)
        _validate_integrity(connection)
        connection.execute("INSERT INTO schema_migrations VALUES (?, ?, ?, ?, ?)", (
            MIGRATION_V64_TO_V65_ID, SCHEMA_VERSION_V64, SCHEMA_VERSION_V65,
            MIGRATION_V64_TO_V65_FINGERPRINT, datetime.now(timezone.utc).isoformat()))
        changed = connection.execute("UPDATE runtime_metadata SET value = ? WHERE key = ? AND value = ?",
                                     (SCHEMA_VERSION_V65, "schema_version", SCHEMA_VERSION_V64))
        if changed.rowcount != 1:
            raise StorageOpenError("V2 v65 migration lost its schema boundary")

    @staticmethod
    def _validate_v65_migration_record(connection):
        row = connection.execute("SELECT * FROM schema_migrations WHERE migration_id = ?",
                                 (MIGRATION_V64_TO_V65_ID,)).fetchone()
        if row is None or (row["from_version"] != SCHEMA_VERSION_V64 or row["to_version"] != SCHEMA_VERSION_V65
                           or row["fingerprint"] != MIGRATION_V64_TO_V65_FINGERPRINT):
            raise StorageOpenError("V2 data root has an untrusted v65 migration record")

    def _migrate_v65_to_v66(self, connection):
        for statement in V66_MIGRATION_STATEMENTS:
            connection.execute(statement)
        _validate_table_shapes(connection, V66_SCHEMA_STATEMENTS, V66_REQUIRED_TABLES)
        _validate_integrity(connection)
        connection.execute("INSERT INTO schema_migrations VALUES (?, ?, ?, ?, ?)", (
            MIGRATION_V65_TO_V66_ID, SCHEMA_VERSION_V65, SCHEMA_VERSION_V66,
            MIGRATION_V65_TO_V66_FINGERPRINT, datetime.now(timezone.utc).isoformat()))
        changed = connection.execute("UPDATE runtime_metadata SET value = ? WHERE key = ? AND value = ?",
                                     (SCHEMA_VERSION_V66, "schema_version", SCHEMA_VERSION_V65))
        if changed.rowcount != 1:
            raise StorageOpenError("V2 v66 migration lost its schema boundary")

    @staticmethod
    def _validate_v66_migration_record(connection):
        row = connection.execute("SELECT * FROM schema_migrations WHERE migration_id = ?",
                                 (MIGRATION_V65_TO_V66_ID,)).fetchone()
        if row is None or (row["from_version"] != SCHEMA_VERSION_V65 or row["to_version"] != SCHEMA_VERSION_V66
                           or row["fingerprint"] != MIGRATION_V65_TO_V66_FINGERPRINT):
            raise StorageOpenError("V2 data root has an untrusted v66 migration record")

    def _migrate_v66_to_v67(self, connection):
        for statement in V67_MIGRATION_STATEMENTS:
            connection.execute(statement)
        _validate_table_shapes(connection, V67_SCHEMA_STATEMENTS, V67_REQUIRED_TABLES)
        _validate_integrity(connection)
        connection.execute("INSERT INTO schema_migrations VALUES (?, ?, ?, ?, ?)", (
            MIGRATION_V66_TO_V67_ID, SCHEMA_VERSION_V66, SCHEMA_VERSION_V67,
            MIGRATION_V66_TO_V67_FINGERPRINT, datetime.now(timezone.utc).isoformat()))
        changed = connection.execute("UPDATE runtime_metadata SET value = ? WHERE key = ? AND value = ?",
                                     (SCHEMA_VERSION_V67, "schema_version", SCHEMA_VERSION_V66))
        if changed.rowcount != 1:
            raise StorageOpenError("V2 v67 migration lost its schema boundary")

    @staticmethod
    def _validate_v67_migration_record(connection):
        row = connection.execute("SELECT * FROM schema_migrations WHERE migration_id = ?",
                                 (MIGRATION_V66_TO_V67_ID,)).fetchone()
        if row is None or (row["from_version"] != SCHEMA_VERSION_V66 or row["to_version"] != SCHEMA_VERSION_V67
                           or row["fingerprint"] != MIGRATION_V66_TO_V67_FINGERPRINT):
            raise StorageOpenError("V2 data root has an untrusted v67 migration record")

    def _migrate_v67_to_v68(self, connection):
        for statement in V68_MIGRATION_STATEMENTS:
            connection.execute(statement)
        _validate_table_shapes(connection, V68_SCHEMA_STATEMENTS, V68_REQUIRED_TABLES)
        _validate_integrity(connection)
        connection.execute("INSERT INTO schema_migrations VALUES (?, ?, ?, ?, ?)", (
            MIGRATION_V67_TO_V68_ID, SCHEMA_VERSION_V67, SCHEMA_VERSION_V68,
            MIGRATION_V67_TO_V68_FINGERPRINT, datetime.now(timezone.utc).isoformat()))
        changed = connection.execute("UPDATE runtime_metadata SET value = ? WHERE key = ? AND value = ?",
                                     (SCHEMA_VERSION_V68, "schema_version", SCHEMA_VERSION_V67))
        if changed.rowcount != 1:
            raise StorageOpenError("V2 v68 migration lost its schema boundary")

    @staticmethod
    def _validate_v68_migration_record(connection):
        row = connection.execute("SELECT * FROM schema_migrations WHERE migration_id = ?",
                                 (MIGRATION_V67_TO_V68_ID,)).fetchone()
        if row is None or (row["from_version"] != SCHEMA_VERSION_V67 or row["to_version"] != SCHEMA_VERSION_V68
                           or row["fingerprint"] != MIGRATION_V67_TO_V68_FINGERPRINT):
            raise StorageOpenError("V2 data root has an untrusted v68 migration record")

    def _migrate_v68_to_v69(self, connection):
        for statement in V69_MIGRATION_STATEMENTS:
            connection.execute(statement)
        _validate_table_shapes(connection, V69_SCHEMA_STATEMENTS, V69_REQUIRED_TABLES)
        _validate_integrity(connection)
        connection.execute("INSERT INTO schema_migrations VALUES (?, ?, ?, ?, ?)", (
            MIGRATION_V68_TO_V69_ID, SCHEMA_VERSION_V68, SCHEMA_VERSION_V69,
            MIGRATION_V68_TO_V69_FINGERPRINT, datetime.now(timezone.utc).isoformat()))
        changed = connection.execute("UPDATE runtime_metadata SET value = ? WHERE key = ? AND value = ?",
                                     (SCHEMA_VERSION_V69, "schema_version", SCHEMA_VERSION_V68))
        if changed.rowcount != 1:
            raise StorageOpenError("V2 v69 migration lost its schema boundary")

    @staticmethod
    def _validate_v69_migration_record(connection):
        row = connection.execute("SELECT * FROM schema_migrations WHERE migration_id = ?",
                                 (MIGRATION_V68_TO_V69_ID,)).fetchone()
        if row is None or (row["from_version"] != SCHEMA_VERSION_V68 or row["to_version"] != SCHEMA_VERSION_V69
                           or row["fingerprint"] not in (MIGRATION_V68_TO_V69_FINGERPRINT,
                                                         _V69_LOCAL_INDEX_ONLY_FINGERPRINT)):
            raise StorageOpenError("V2 data root has an untrusted v69 migration record")

    def _migrate_v52_to_v53(self, connection):
        for statement in V53_MIGRATION_STATEMENTS:
            connection.execute(statement)
        _validate_table_shapes(connection, V53_SCHEMA_STATEMENTS, V53_REQUIRED_TABLES)
        _validate_integrity(connection)
        connection.execute("INSERT INTO schema_migrations VALUES (?, ?, ?, ?, ?)", (
            MIGRATION_V52_TO_V53_ID, SCHEMA_VERSION_V52, SCHEMA_VERSION_V53,
            MIGRATION_V52_TO_V53_FINGERPRINT, datetime.now(timezone.utc).isoformat()))
        changed = connection.execute("UPDATE runtime_metadata SET value = ? WHERE key = ? AND value = ?",
                                     (SCHEMA_VERSION_V53, "schema_version", SCHEMA_VERSION_V52))
        if changed.rowcount != 1:
            raise StorageOpenError("V2 v53 migration lost its schema boundary")

    @staticmethod
    def _validate_v53_migration_record(connection):
        row = connection.execute("SELECT * FROM schema_migrations WHERE migration_id = ?",
                                 (MIGRATION_V52_TO_V53_ID,)).fetchone()
        if row is None or (row["from_version"] != SCHEMA_VERSION_V52 or row["to_version"] != SCHEMA_VERSION_V53
                           or row["fingerprint"] != MIGRATION_V52_TO_V53_FINGERPRINT):
            raise StorageOpenError("V2 data root has an untrusted v53 migration record")

    def _migrate_v49_to_v50(self, connection):
        for statement in V50_MIGRATION_STATEMENTS:
            connection.execute(statement)
        _validate_table_shapes(connection, V50_SCHEMA_STATEMENTS, V50_REQUIRED_TABLES)
        _validate_integrity(connection)
        connection.execute("INSERT INTO schema_migrations VALUES (?, ?, ?, ?, ?)", (
            MIGRATION_V49_TO_V50_ID, SCHEMA_VERSION_V49, SCHEMA_VERSION_V50,
            MIGRATION_V49_TO_V50_FINGERPRINT, datetime.now(timezone.utc).isoformat()))
        changed = connection.execute("UPDATE runtime_metadata SET value = ? WHERE key = ? AND value = ?",
                                     (SCHEMA_VERSION_V50, "schema_version", SCHEMA_VERSION_V49))
        if changed.rowcount != 1:
            raise StorageOpenError("V2 v50 migration lost its schema boundary")

    @staticmethod
    def _validate_v50_migration_record(connection):
        row = connection.execute("SELECT * FROM schema_migrations WHERE migration_id = ?",
                                 (MIGRATION_V49_TO_V50_ID,)).fetchone()
        if row is None or (row["from_version"] != SCHEMA_VERSION_V49 or row["to_version"] != SCHEMA_VERSION_V50
                           or row["fingerprint"] != MIGRATION_V49_TO_V50_FINGERPRINT):
            raise StorageOpenError("V2 data root has an untrusted v50 migration record")

    def _migrate_v50_to_v51(self, connection):
        for statement in V51_MIGRATION_STATEMENTS:
            connection.execute(statement)
        _validate_table_shapes(connection, V51_SCHEMA_STATEMENTS, V51_REQUIRED_TABLES)
        _validate_integrity(connection)
        connection.execute("INSERT INTO schema_migrations VALUES (?, ?, ?, ?, ?)", (
            MIGRATION_V50_TO_V51_ID, SCHEMA_VERSION_V50, SCHEMA_VERSION_V51,
            MIGRATION_V50_TO_V51_FINGERPRINT, datetime.now(timezone.utc).isoformat()))
        changed = connection.execute("UPDATE runtime_metadata SET value = ? WHERE key = ? AND value = ?",
                                     (SCHEMA_VERSION_V51, "schema_version", SCHEMA_VERSION_V50))
        if changed.rowcount != 1:
            raise StorageOpenError("V2 v51 migration lost its schema boundary")

    @staticmethod
    def _validate_v51_migration_record(connection):
        row = connection.execute("SELECT * FROM schema_migrations WHERE migration_id = ?",
                                 (MIGRATION_V50_TO_V51_ID,)).fetchone()
        if row is None or (row["from_version"] != SCHEMA_VERSION_V50 or row["to_version"] != SCHEMA_VERSION_V51
                           or row["fingerprint"] != MIGRATION_V50_TO_V51_FINGERPRINT):
            raise StorageOpenError("V2 data root has an untrusted v51 migration record")

    def _migrate_v51_to_v52(self, connection):
        for statement in V52_MIGRATION_STATEMENTS:
            connection.execute(statement)
        _validate_table_shapes(connection, V52_SCHEMA_STATEMENTS, V52_REQUIRED_TABLES)
        _validate_integrity(connection)
        connection.execute("INSERT INTO schema_migrations VALUES (?, ?, ?, ?, ?)", (
            MIGRATION_V51_TO_V52_ID, SCHEMA_VERSION_V51, SCHEMA_VERSION_V52,
            MIGRATION_V51_TO_V52_FINGERPRINT, datetime.now(timezone.utc).isoformat()))
        changed = connection.execute("UPDATE runtime_metadata SET value = ? WHERE key = ? AND value = ?",
                                     (SCHEMA_VERSION_V52, "schema_version", SCHEMA_VERSION_V51))
        if changed.rowcount != 1:
            raise StorageOpenError("V2 v52 migration lost its schema boundary")

    @staticmethod
    def _validate_v52_migration_record(connection):
        row = connection.execute("SELECT * FROM schema_migrations WHERE migration_id = ?",
                                 (MIGRATION_V51_TO_V52_ID,)).fetchone()
        if row is None or (row["from_version"] != SCHEMA_VERSION_V51 or row["to_version"] != SCHEMA_VERSION_V52
                           or row["fingerprint"] != MIGRATION_V51_TO_V52_FINGERPRINT):
            raise StorageOpenError("V2 data root has an untrusted v52 migration record")

    def _migrate_v48_to_v49(self, connection):
        for statement in V49_MIGRATION_STATEMENTS:
            connection.execute(statement)
        _validate_table_shapes(connection, V49_SCHEMA_STATEMENTS, V49_REQUIRED_TABLES)
        _validate_integrity(connection)
        connection.execute("INSERT INTO schema_migrations VALUES (?, ?, ?, ?, ?)", (
            MIGRATION_V48_TO_V49_ID, SCHEMA_VERSION_V48, SCHEMA_VERSION_V49,
            MIGRATION_V48_TO_V49_FINGERPRINT, datetime.now(timezone.utc).isoformat()))
        changed = connection.execute("UPDATE runtime_metadata SET value = ? WHERE key = ? AND value = ?",
                                     (SCHEMA_VERSION_V49, "schema_version", SCHEMA_VERSION_V48))
        if changed.rowcount != 1:
            raise StorageOpenError("V2 v49 migration lost its schema boundary")

    @staticmethod
    def _validate_v49_migration_record(connection):
        row = connection.execute("SELECT * FROM schema_migrations WHERE migration_id = ?",
                                 (MIGRATION_V48_TO_V49_ID,)).fetchone()
        if row is None or (row["from_version"] != SCHEMA_VERSION_V48 or row["to_version"] != SCHEMA_VERSION_V49
                           or row["fingerprint"] != MIGRATION_V48_TO_V49_FINGERPRINT):
            raise StorageOpenError("V2 data root has an untrusted v49 migration record")

    def _migrate_v47_to_v48(self, connection):
        for statement in V48_MIGRATION_STATEMENTS:
            connection.execute(statement)
        _validate_table_shapes(connection, V48_SCHEMA_STATEMENTS, V48_REQUIRED_TABLES)
        _validate_integrity(connection)
        connection.execute("INSERT INTO schema_migrations VALUES (?, ?, ?, ?, ?)", (
            MIGRATION_V47_TO_V48_ID, SCHEMA_VERSION_V47, SCHEMA_VERSION_V48,
            MIGRATION_V47_TO_V48_FINGERPRINT, datetime.now(timezone.utc).isoformat()))
        changed = connection.execute("UPDATE runtime_metadata SET value = ? WHERE key = ? AND value = ?",
                                     (SCHEMA_VERSION_V48, "schema_version", SCHEMA_VERSION_V47))
        if changed.rowcount != 1:
            raise StorageOpenError("V2 v48 migration lost its schema boundary")

    @staticmethod
    def _validate_v48_migration_record(connection):
        row = connection.execute("SELECT * FROM schema_migrations WHERE migration_id = ?",
                                 (MIGRATION_V47_TO_V48_ID,)).fetchone()
        if row is None or (row["from_version"] != SCHEMA_VERSION_V47 or row["to_version"] != SCHEMA_VERSION_V48
                           or row["fingerprint"] != MIGRATION_V47_TO_V48_FINGERPRINT):
            raise StorageOpenError("V2 data root has an untrusted v48 migration record")

    def _migrate_v41_to_v42(self, connection):
        for statement in V42_MIGRATION_STATEMENTS:
            connection.execute(statement)
        _validate_table_shapes(connection, V42_SCHEMA_STATEMENTS, V42_REQUIRED_TABLES)
        _validate_integrity(connection)
        connection.execute("INSERT INTO schema_migrations VALUES (?, ?, ?, ?, ?)", (
            MIGRATION_V41_TO_V42_ID, SCHEMA_VERSION_V41, SCHEMA_VERSION_V42,
            MIGRATION_V41_TO_V42_FINGERPRINT, datetime.now(timezone.utc).isoformat()))
        changed = connection.execute("UPDATE runtime_metadata SET value = ? WHERE key = ? AND value = ?",
                                     (SCHEMA_VERSION_V42, "schema_version", SCHEMA_VERSION_V41))
        if changed.rowcount != 1:
            raise StorageOpenError("V2 v42 migration lost its schema boundary")

    @staticmethod
    def _validate_v42_migration_record(connection):
        row = connection.execute("SELECT * FROM schema_migrations WHERE migration_id = ?", (MIGRATION_V41_TO_V42_ID,)).fetchone()
        if row is None or (row["from_version"] != SCHEMA_VERSION_V41 or row["to_version"] != SCHEMA_VERSION_V42
                           or row["fingerprint"] != MIGRATION_V41_TO_V42_FINGERPRINT):
            raise StorageOpenError("V2 data root has an untrusted v42 migration record")

    def _migrate_v42_to_v43(self, connection):
        for statement in V43_MIGRATION_STATEMENTS:
            connection.execute(statement)
        _validate_table_shapes(connection, V43_SCHEMA_STATEMENTS, V43_REQUIRED_TABLES)
        _validate_integrity(connection)
        connection.execute("INSERT INTO schema_migrations VALUES (?, ?, ?, ?, ?)", (
            MIGRATION_V42_TO_V43_ID, SCHEMA_VERSION_V42, SCHEMA_VERSION_V43,
            MIGRATION_V42_TO_V43_FINGERPRINT, datetime.now(timezone.utc).isoformat()))
        changed = connection.execute("UPDATE runtime_metadata SET value = ? WHERE key = ? AND value = ?",
                                     (SCHEMA_VERSION_V43, "schema_version", SCHEMA_VERSION_V42))
        if changed.rowcount != 1:
            raise StorageOpenError("V2 v43 migration lost its schema boundary")

    @staticmethod
    def _validate_v43_migration_record(connection):
        row = connection.execute("SELECT * FROM schema_migrations WHERE migration_id = ?", (MIGRATION_V42_TO_V43_ID,)).fetchone()
        if row is None or (row["from_version"] != SCHEMA_VERSION_V42 or row["to_version"] != SCHEMA_VERSION_V43
                           or row["fingerprint"] != MIGRATION_V42_TO_V43_FINGERPRINT):
            raise StorageOpenError("V2 data root has an untrusted v43 migration record")

    def _migrate_v43_to_v44(self, connection):
        for statement in V44_MIGRATION_STATEMENTS:
            connection.execute(statement)
        _validate_table_shapes(connection, V44_SCHEMA_STATEMENTS, V44_REQUIRED_TABLES)
        _validate_integrity(connection)
        connection.execute("INSERT INTO schema_migrations VALUES (?, ?, ?, ?, ?)", (
            MIGRATION_V43_TO_V44_ID, SCHEMA_VERSION_V43, SCHEMA_VERSION_V44,
            MIGRATION_V43_TO_V44_FINGERPRINT, datetime.now(timezone.utc).isoformat()))
        changed = connection.execute("UPDATE runtime_metadata SET value = ? WHERE key = ? AND value = ?",
                                     (SCHEMA_VERSION_V44, "schema_version", SCHEMA_VERSION_V43))
        if changed.rowcount != 1:
            raise StorageOpenError("V2 v44 migration lost its schema boundary")

    @staticmethod
    def _validate_v44_migration_record(connection):
        row = connection.execute("SELECT * FROM schema_migrations WHERE migration_id = ?", (MIGRATION_V43_TO_V44_ID,)).fetchone()
        if row is None or (row["from_version"] != SCHEMA_VERSION_V43 or row["to_version"] != SCHEMA_VERSION_V44
                           or row["fingerprint"] != MIGRATION_V43_TO_V44_FINGERPRINT):
            raise StorageOpenError("V2 data root has an untrusted v44 migration record")

    def _migrate_v44_to_v45(self, connection):
        for statement in V45_MIGRATION_STATEMENTS:
            connection.execute(statement)
        _validate_table_shapes(connection, V45_SCHEMA_STATEMENTS, V45_REQUIRED_TABLES)
        _validate_integrity(connection)
        connection.execute("INSERT INTO schema_migrations VALUES (?, ?, ?, ?, ?)", (
            MIGRATION_V44_TO_V45_ID, SCHEMA_VERSION_V44, SCHEMA_VERSION_V45,
            MIGRATION_V44_TO_V45_FINGERPRINT, datetime.now(timezone.utc).isoformat()))
        changed = connection.execute("UPDATE runtime_metadata SET value = ? WHERE key = ? AND value = ?",
                                     (SCHEMA_VERSION_V45, "schema_version", SCHEMA_VERSION_V44))
        if changed.rowcount != 1:
            raise StorageOpenError("V2 v45 migration lost its schema boundary")

    @staticmethod
    def _validate_v45_migration_record(connection):
        row = connection.execute("SELECT * FROM schema_migrations WHERE migration_id = ?", (MIGRATION_V44_TO_V45_ID,)).fetchone()
        if row is None or (row["from_version"] != SCHEMA_VERSION_V44 or row["to_version"] != SCHEMA_VERSION_V45
                           or row["fingerprint"] != MIGRATION_V44_TO_V45_FINGERPRINT):
            raise StorageOpenError("V2 data root has an untrusted v45 migration record")
        # The append-only guarantee *is* these triggers, so a root without them is
        # not a complete v45 root -- same reasoning as the recall triggers.
        for name in PERSONA_CRAFT_TRIGGERS:
            trigger = connection.execute("SELECT sql FROM sqlite_master WHERE type = 'trigger' AND name = ?",
                                         (name,)).fetchone()
            if trigger is None:
                raise StorageOpenError("V2 persona draft history is not append-only")

    def _migrate_v45_to_v46(self, connection):
        for statement in V46_MIGRATION_STATEMENTS:
            connection.execute(statement)
        _validate_table_shapes(connection, V46_SCHEMA_STATEMENTS, V46_REQUIRED_TABLES)
        _validate_integrity(connection)
        connection.execute("INSERT INTO schema_migrations VALUES (?, ?, ?, ?, ?)", (
            MIGRATION_V45_TO_V46_ID, SCHEMA_VERSION_V45, SCHEMA_VERSION_V46,
            MIGRATION_V45_TO_V46_FINGERPRINT, datetime.now(timezone.utc).isoformat()))
        changed = connection.execute("UPDATE runtime_metadata SET value = ? WHERE key = ? AND value = ?",
                                     (SCHEMA_VERSION_V46, "schema_version", SCHEMA_VERSION_V45))
        if changed.rowcount != 1:
            raise StorageOpenError("V2 v46 migration lost its schema boundary")

    @staticmethod
    def _validate_v46_migration_record(connection):
        row = connection.execute("SELECT * FROM schema_migrations WHERE migration_id = ?",
                                 (MIGRATION_V45_TO_V46_ID,)).fetchone()
        if row is None or (row["from_version"] != SCHEMA_VERSION_V45 or row["to_version"] != SCHEMA_VERSION_V46
                           or row["fingerprint"] != MIGRATION_V45_TO_V46_FINGERPRINT):
            raise StorageOpenError("V2 data root has an untrusted v46 migration record")

    def _migrate_v46_to_v47(self, connection):
        for statement in V47_MIGRATION_STATEMENTS:
            connection.execute(statement)
        _validate_table_shapes(connection, V47_SCHEMA_STATEMENTS, V47_REQUIRED_TABLES)
        _validate_integrity(connection)
        connection.execute("INSERT INTO schema_migrations VALUES (?, ?, ?, ?, ?)", (
            MIGRATION_V46_TO_V47_ID, SCHEMA_VERSION_V46, SCHEMA_VERSION_V47,
            MIGRATION_V46_TO_V47_FINGERPRINT, datetime.now(timezone.utc).isoformat()))
        changed = connection.execute("UPDATE runtime_metadata SET value = ? WHERE key = ? AND value = ?",
                                     (SCHEMA_VERSION_V47, "schema_version", SCHEMA_VERSION_V46))
        if changed.rowcount != 1:
            raise StorageOpenError("V2 v47 migration lost its schema boundary")

    @staticmethod
    def _validate_v47_migration_record(connection):
        row = connection.execute("SELECT * FROM schema_migrations WHERE migration_id = ?",
                                 (MIGRATION_V46_TO_V47_ID,)).fetchone()
        if row is None or (row["from_version"] != SCHEMA_VERSION_V46 or row["to_version"] != SCHEMA_VERSION_V47
                           or row["fingerprint"] != MIGRATION_V46_TO_V47_FINGERPRINT):
            raise StorageOpenError("V2 data root has an untrusted v47 migration record")

    def _migrate_v40_to_v41(self, connection):
        for statement in V41_MIGRATION_STATEMENTS:
            connection.execute(statement)
        _validate_table_shapes(connection, V41_SCHEMA_STATEMENTS, V41_REQUIRED_TABLES)
        _validate_integrity(connection)
        connection.execute("INSERT INTO schema_migrations VALUES (?, ?, ?, ?, ?)", (
            MIGRATION_V40_TO_V41_ID, SCHEMA_VERSION_V40, SCHEMA_VERSION_V41,
            MIGRATION_V40_TO_V41_FINGERPRINT, datetime.now(timezone.utc).isoformat()))
        changed = connection.execute("UPDATE runtime_metadata SET value = ? WHERE key = ? AND value = ?",
                                     (SCHEMA_VERSION_V41, "schema_version", SCHEMA_VERSION_V40))
        if changed.rowcount != 1:
            raise StorageOpenError("V2 v41 migration lost its schema boundary")

    @staticmethod
    def _validate_v41_migration_record(connection):
        row = connection.execute("SELECT * FROM schema_migrations WHERE migration_id = ?", (MIGRATION_V40_TO_V41_ID,)).fetchone()
        if row is None or (row["from_version"] != SCHEMA_VERSION_V40 or row["to_version"] != SCHEMA_VERSION_V41
                           or row["fingerprint"] != MIGRATION_V40_TO_V41_FINGERPRINT):
            raise StorageOpenError("V2 data root has an untrusted v41 migration record")

    def _migrate_v39_to_v40(self, connection):
        for statement in V40_MIGRATION_STATEMENTS:
            connection.execute(statement)
        _validate_table_shapes(connection, V40_SCHEMA_STATEMENTS, V40_REQUIRED_TABLES)
        _validate_integrity(connection)
        connection.execute("INSERT INTO schema_migrations VALUES (?, ?, ?, ?, ?)", (
            MIGRATION_V39_TO_V40_ID, SCHEMA_VERSION_V39, SCHEMA_VERSION_V40,
            MIGRATION_V39_TO_V40_FINGERPRINT, datetime.now(timezone.utc).isoformat()))
        changed = connection.execute("UPDATE runtime_metadata SET value = ? WHERE key = ? AND value = ?",
                                     (SCHEMA_VERSION_V40, "schema_version", SCHEMA_VERSION_V39))
        if changed.rowcount != 1:
            raise StorageOpenError("V2 v40 migration lost its schema boundary")

    @staticmethod
    def _validate_v40_migration_record(connection):
        row = connection.execute("SELECT * FROM schema_migrations WHERE migration_id = ?", (MIGRATION_V39_TO_V40_ID,)).fetchone()
        if row is None or (row["from_version"] != SCHEMA_VERSION_V39 or row["to_version"] != SCHEMA_VERSION_V40
                           or row["fingerprint"] != MIGRATION_V39_TO_V40_FINGERPRINT):
            raise StorageOpenError("V2 data root has an untrusted v40 migration record")

    def _migrate_v38_to_v39(self, connection):
        for statement in V39_MIGRATION_STATEMENTS:
            connection.execute(statement)
        _validate_table_shapes(connection, V39_SCHEMA_STATEMENTS, V39_REQUIRED_TABLES)
        _validate_integrity(connection)
        connection.execute("INSERT INTO schema_migrations VALUES (?, ?, ?, ?, ?)", (
            MIGRATION_V38_TO_V39_ID, SCHEMA_VERSION_V38, SCHEMA_VERSION_V39,
            MIGRATION_V38_TO_V39_FINGERPRINT, datetime.now(timezone.utc).isoformat()))
        changed = connection.execute("UPDATE runtime_metadata SET value = ? WHERE key = ? AND value = ?",
                                     (SCHEMA_VERSION_V39, "schema_version", SCHEMA_VERSION_V38))
        if changed.rowcount != 1:
            raise StorageOpenError("V2 v39 migration lost its schema boundary")

    @staticmethod
    def _validate_v39_migration_record(connection):
        row = connection.execute("SELECT * FROM schema_migrations WHERE migration_id = ?", (MIGRATION_V38_TO_V39_ID,)).fetchone()
        if row is None or (row["from_version"] != SCHEMA_VERSION_V38 or row["to_version"] != SCHEMA_VERSION_V39
                           or row["fingerprint"] != MIGRATION_V38_TO_V39_FINGERPRINT):
            raise StorageOpenError("V2 data root has an untrusted v39 migration record")

    def _migrate_v37_to_v38(self, connection):
        for statement in V38_MIGRATION_STATEMENTS:
            connection.execute(statement)
        _validate_table_shapes(connection, V38_SCHEMA_STATEMENTS, V38_REQUIRED_TABLES)
        _validate_integrity(connection)
        connection.execute("INSERT INTO schema_migrations VALUES (?, ?, ?, ?, ?)", (
            MIGRATION_V37_TO_V38_ID, SCHEMA_VERSION_V37, SCHEMA_VERSION_V38,
            MIGRATION_V37_TO_V38_FINGERPRINT, datetime.now(timezone.utc).isoformat()))
        changed = connection.execute("UPDATE runtime_metadata SET value = ? WHERE key = ? AND value = ?",
                                     (SCHEMA_VERSION_V38, "schema_version", SCHEMA_VERSION_V37))
        if changed.rowcount != 1:
            raise StorageOpenError("V2 v38 migration lost its schema boundary")

    @staticmethod
    def _validate_v38_migration_record(connection):
        row = connection.execute("SELECT * FROM schema_migrations WHERE migration_id = ?", (MIGRATION_V37_TO_V38_ID,)).fetchone()
        if row is None or (row["from_version"] != SCHEMA_VERSION_V37 or row["to_version"] != SCHEMA_VERSION_V38
                           or row["fingerprint"] != MIGRATION_V37_TO_V38_FINGERPRINT):
            raise StorageOpenError("V2 data root has an untrusted v38 migration record")

    def _migrate_v36_to_v37(self, connection):
        for statement in V37_MIGRATION_STATEMENTS:
            connection.execute(statement)
        _validate_table_shapes(connection, V37_SCHEMA_STATEMENTS, V37_REQUIRED_TABLES)
        _validate_integrity(connection)
        connection.execute("INSERT INTO schema_migrations VALUES (?, ?, ?, ?, ?)", (
            MIGRATION_V36_TO_V37_ID, SCHEMA_VERSION_V36, SCHEMA_VERSION_V37,
            MIGRATION_V36_TO_V37_FINGERPRINT, datetime.now(timezone.utc).isoformat()))
        changed = connection.execute("UPDATE runtime_metadata SET value = ? WHERE key = ? AND value = ?",
                                     (SCHEMA_VERSION_V37, "schema_version", SCHEMA_VERSION_V36))
        if changed.rowcount != 1:
            raise StorageOpenError("V2 v37 migration lost its schema boundary")

    @staticmethod
    def _validate_v37_migration_record(connection):
        row = connection.execute("SELECT * FROM schema_migrations WHERE migration_id = ?", (MIGRATION_V36_TO_V37_ID,)).fetchone()
        if row is None or (row["from_version"] != SCHEMA_VERSION_V36 or row["to_version"] != SCHEMA_VERSION_V37
                           or row["fingerprint"] != MIGRATION_V36_TO_V37_FINGERPRINT):
            raise StorageOpenError("V2 data root has an untrusted v37 migration record")

    def _migrate_v35_to_v36(self, connection):
        for statement in V36_MIGRATION_STATEMENTS:
            connection.execute(statement)
        _validate_table_shapes(connection, V36_SCHEMA_STATEMENTS, V36_REQUIRED_TABLES)
        _validate_integrity(connection)
        connection.execute("INSERT INTO schema_migrations VALUES (?, ?, ?, ?, ?)", (
            MIGRATION_V35_TO_V36_ID, SCHEMA_VERSION_V35, SCHEMA_VERSION_V36,
            MIGRATION_V35_TO_V36_FINGERPRINT, datetime.now(timezone.utc).isoformat()))
        changed = connection.execute("UPDATE runtime_metadata SET value = ? WHERE key = ? AND value = ?",
                                     (SCHEMA_VERSION_V36, "schema_version", SCHEMA_VERSION_V35))
        if changed.rowcount != 1:
            raise StorageOpenError("V2 v36 migration lost its schema boundary")

    @staticmethod
    def _validate_v36_migration_record(connection):
        row = connection.execute("SELECT * FROM schema_migrations WHERE migration_id = ?", (MIGRATION_V35_TO_V36_ID,)).fetchone()
        if row is None or (row["from_version"] != SCHEMA_VERSION_V35 or row["to_version"] != SCHEMA_VERSION_V36
                           or row["fingerprint"] != MIGRATION_V35_TO_V36_FINGERPRINT):
            raise StorageOpenError("V2 data root has an untrusted v36 migration record")

    def _migrate_v34_to_v35(self, connection):
        for statement in V35_MIGRATION_STATEMENTS:
            connection.execute(statement)
        _validate_table_shapes(connection, V35_SCHEMA_STATEMENTS, V35_REQUIRED_TABLES)
        _validate_integrity(connection)
        connection.execute("INSERT INTO schema_migrations VALUES (?, ?, ?, ?, ?)", (
            MIGRATION_V34_TO_V35_ID, SCHEMA_VERSION_V34, SCHEMA_VERSION_V35,
            MIGRATION_V34_TO_V35_FINGERPRINT, datetime.now(timezone.utc).isoformat()))
        changed = connection.execute("UPDATE runtime_metadata SET value = ? WHERE key = ? AND value = ?",
                                     (SCHEMA_VERSION_V35, "schema_version", SCHEMA_VERSION_V34))
        if changed.rowcount != 1:
            raise StorageOpenError("V2 v35 migration lost its schema boundary")

    @staticmethod
    def _validate_v35_migration_record(connection):
        row = connection.execute("SELECT * FROM schema_migrations WHERE migration_id = ?", (MIGRATION_V34_TO_V35_ID,)).fetchone()
        if row is None or (row["from_version"] != SCHEMA_VERSION_V34 or row["to_version"] != SCHEMA_VERSION_V35
                           or row["fingerprint"] != MIGRATION_V34_TO_V35_FINGERPRINT):
            raise StorageOpenError("V2 data root has an untrusted v35 migration record")

    def _migrate_v33_to_v34(self, connection):
        for statement in V34_MIGRATION_STATEMENTS:
            connection.execute(statement)
        _validate_table_shapes(connection, V34_SCHEMA_STATEMENTS, V34_REQUIRED_TABLES)
        _validate_integrity(connection)
        connection.execute("INSERT INTO schema_migrations VALUES (?, ?, ?, ?, ?)", (
            MIGRATION_V33_TO_V34_ID, SCHEMA_VERSION_V33, SCHEMA_VERSION_V34,
            MIGRATION_V33_TO_V34_FINGERPRINT, datetime.now(timezone.utc).isoformat()))
        changed = connection.execute("UPDATE runtime_metadata SET value = ? WHERE key = ? AND value = ?",
                                     (SCHEMA_VERSION_V34, "schema_version", SCHEMA_VERSION_V33))
        if changed.rowcount != 1:
            raise StorageOpenError("V2 v34 migration lost its schema boundary")

    @staticmethod
    def _validate_v34_migration_record(connection):
        row = connection.execute("SELECT * FROM schema_migrations WHERE migration_id = ?", (MIGRATION_V33_TO_V34_ID,)).fetchone()
        if row is None or (row["from_version"] != SCHEMA_VERSION_V33 or row["to_version"] != SCHEMA_VERSION_V34
                           or row["fingerprint"] != MIGRATION_V33_TO_V34_FINGERPRINT):
            raise StorageOpenError("V2 data root has an untrusted v34 migration record")

    def _migrate_v32_to_v33(self, connection):
        for statement in V33_MIGRATION_STATEMENTS:
            connection.execute(statement)
        _validate_table_shapes(connection, V33_SCHEMA_STATEMENTS, V33_REQUIRED_TABLES)
        _validate_integrity(connection)
        connection.execute("INSERT INTO schema_migrations VALUES (?, ?, ?, ?, ?)", (
            MIGRATION_V32_TO_V33_ID, SCHEMA_VERSION_V32, SCHEMA_VERSION_V33,
            MIGRATION_V32_TO_V33_FINGERPRINT, datetime.now(timezone.utc).isoformat()))
        changed = connection.execute("UPDATE runtime_metadata SET value = ? WHERE key = ? AND value = ?",
                                     (SCHEMA_VERSION_V33, "schema_version", SCHEMA_VERSION_V32))
        if changed.rowcount != 1:
            raise StorageOpenError("V2 v33 migration lost its schema boundary")

    @staticmethod
    def _validate_v33_migration_record(connection):
        row = connection.execute("SELECT * FROM schema_migrations WHERE migration_id = ?", (MIGRATION_V32_TO_V33_ID,)).fetchone()
        if row is None or (row["from_version"] != SCHEMA_VERSION_V32 or row["to_version"] != SCHEMA_VERSION_V33
                           or row["fingerprint"] != MIGRATION_V32_TO_V33_FINGERPRINT):
            raise StorageOpenError("V2 data root has an untrusted v33 migration record")

    def _migrate_v31_to_v32(self, connection):
        for statement in V32_MIGRATION_STATEMENTS:
            connection.execute(statement)
        _validate_table_shapes(connection, V32_SCHEMA_STATEMENTS, V32_REQUIRED_TABLES)
        _validate_integrity(connection)
        connection.execute("INSERT INTO schema_migrations VALUES (?, ?, ?, ?, ?)", (
            MIGRATION_V31_TO_V32_ID, SCHEMA_VERSION_V31, SCHEMA_VERSION_V32,
            MIGRATION_V31_TO_V32_FINGERPRINT, datetime.now(timezone.utc).isoformat()))
        changed = connection.execute("UPDATE runtime_metadata SET value = ? WHERE key = ? AND value = ?",
                                     (SCHEMA_VERSION_V32, "schema_version", SCHEMA_VERSION_V31))
        if changed.rowcount != 1:
            raise StorageOpenError("V2 v32 migration lost its schema boundary")

    @staticmethod
    def _validate_v32_migration_record(connection):
        row = connection.execute("SELECT * FROM schema_migrations WHERE migration_id = ?", (MIGRATION_V31_TO_V32_ID,)).fetchone()
        if row is None or (row["from_version"] != SCHEMA_VERSION_V31 or row["to_version"] != SCHEMA_VERSION_V32
                           or row["fingerprint"] != MIGRATION_V31_TO_V32_FINGERPRINT):
            raise StorageOpenError("V2 data root has an untrusted v32 migration record")

    def _migrate_v30_to_v31(self, connection):
        for statement in V31_MIGRATION_STATEMENTS:
            connection.execute(statement)
        _validate_table_shapes(connection, V31_SCHEMA_STATEMENTS, V31_REQUIRED_TABLES)
        _validate_integrity(connection)
        connection.execute("INSERT INTO schema_migrations VALUES (?, ?, ?, ?, ?)", (
            MIGRATION_V30_TO_V31_ID, SCHEMA_VERSION_V30, SCHEMA_VERSION_V31,
            MIGRATION_V30_TO_V31_FINGERPRINT, datetime.now(timezone.utc).isoformat()))
        changed = connection.execute("UPDATE runtime_metadata SET value = ? WHERE key = ? AND value = ?",
                                     (SCHEMA_VERSION_V31, "schema_version", SCHEMA_VERSION_V30))
        if changed.rowcount != 1:
            raise StorageOpenError("V2 v31 migration lost its schema boundary")

    @staticmethod
    def _validate_v31_migration_record(connection):
        row = connection.execute("SELECT * FROM schema_migrations WHERE migration_id = ?", (MIGRATION_V30_TO_V31_ID,)).fetchone()
        if row is None or (row["from_version"] != SCHEMA_VERSION_V30 or row["to_version"] != SCHEMA_VERSION_V31
                           or row["fingerprint"] != MIGRATION_V30_TO_V31_FINGERPRINT):
            raise StorageOpenError("V2 data root has an untrusted v31 migration record")

    def _migrate_v29_to_v30(self, connection):
        for statement in V30_MIGRATION_STATEMENTS:
            connection.execute(statement)
        _validate_table_shapes(connection, V30_SCHEMA_STATEMENTS, V30_REQUIRED_TABLES)
        _validate_integrity(connection)
        connection.execute("INSERT INTO schema_migrations VALUES (?, ?, ?, ?, ?)", (
            MIGRATION_V29_TO_V30_ID, SCHEMA_VERSION_V29, SCHEMA_VERSION_V30,
            MIGRATION_V29_TO_V30_FINGERPRINT, datetime.now(timezone.utc).isoformat()))
        changed = connection.execute("UPDATE runtime_metadata SET value = ? WHERE key = ? AND value = ?",
                                     (SCHEMA_VERSION_V30, "schema_version", SCHEMA_VERSION_V29))
        if changed.rowcount != 1:
            raise StorageOpenError("V2 v30 migration lost its schema boundary")

    @staticmethod
    def _validate_v30_migration_record(connection):
        row = connection.execute("SELECT * FROM schema_migrations WHERE migration_id = ?", (MIGRATION_V29_TO_V30_ID,)).fetchone()
        if row is None or (row["from_version"] != SCHEMA_VERSION_V29 or row["to_version"] != SCHEMA_VERSION_V30
                           or row["fingerprint"] != MIGRATION_V29_TO_V30_FINGERPRINT):
            raise StorageOpenError("V2 data root has an untrusted v30 migration record")

    def _migrate_v28_to_v29(self, connection):
        for statement in V29_MIGRATION_STATEMENTS:
            connection.execute(statement)
        _validate_table_shapes(connection, V29_SCHEMA_STATEMENTS, V29_REQUIRED_TABLES)
        _validate_integrity(connection)
        connection.execute("INSERT INTO schema_migrations VALUES (?, ?, ?, ?, ?)", (
            MIGRATION_V28_TO_V29_ID, SCHEMA_VERSION_V28, SCHEMA_VERSION_V29,
            MIGRATION_V28_TO_V29_FINGERPRINT, datetime.now(timezone.utc).isoformat()))
        changed = connection.execute("UPDATE runtime_metadata SET value = ? WHERE key = ? AND value = ?",
                                     (SCHEMA_VERSION_V29, "schema_version", SCHEMA_VERSION_V28))
        if changed.rowcount != 1:
            raise StorageOpenError("V2 v29 migration lost its schema boundary")

    @staticmethod
    def _validate_v29_migration_record(connection):
        row = connection.execute("SELECT * FROM schema_migrations WHERE migration_id = ?", (MIGRATION_V28_TO_V29_ID,)).fetchone()
        if row is None or (row["from_version"] != SCHEMA_VERSION_V28 or row["to_version"] != SCHEMA_VERSION_V29
                           or row["fingerprint"] != MIGRATION_V28_TO_V29_FINGERPRINT):
            raise StorageOpenError("V2 data root has an untrusted v29 migration record")

    def _migrate_v27_to_v28(self, connection):
        for statement in V28_MIGRATION_STATEMENTS:
            connection.execute(statement)
        _validate_table_shapes(connection, V28_SCHEMA_STATEMENTS, V28_REQUIRED_TABLES)
        _validate_integrity(connection)
        connection.execute("INSERT INTO schema_migrations VALUES (?, ?, ?, ?, ?)", (
            MIGRATION_V27_TO_V28_ID, SCHEMA_VERSION_V27, SCHEMA_VERSION_V28,
            MIGRATION_V27_TO_V28_FINGERPRINT, datetime.now(timezone.utc).isoformat()))
        changed = connection.execute("UPDATE runtime_metadata SET value = ? WHERE key = ? AND value = ?",
                                     (SCHEMA_VERSION_V28, "schema_version", SCHEMA_VERSION_V27))
        if changed.rowcount != 1:
            raise StorageOpenError("V2 v28 migration lost its schema boundary")

    @staticmethod
    def _validate_v28_migration_record(connection):
        row = connection.execute("SELECT * FROM schema_migrations WHERE migration_id = ?", (MIGRATION_V27_TO_V28_ID,)).fetchone()
        if row is None or (row["from_version"] != SCHEMA_VERSION_V27 or row["to_version"] != SCHEMA_VERSION_V28
                           or row["fingerprint"] != MIGRATION_V27_TO_V28_FINGERPRINT):
            raise StorageOpenError("V2 data root has an untrusted v28 migration record")

    def _migrate_v26_to_v27(self, connection):
        for statement in V27_MIGRATION_STATEMENTS:
            connection.execute(statement)
        _validate_table_shapes(connection, V27_SCHEMA_STATEMENTS, V27_REQUIRED_TABLES)
        _validate_integrity(connection)
        connection.execute("INSERT INTO schema_migrations VALUES (?, ?, ?, ?, ?)", (
            MIGRATION_V26_TO_V27_ID, SCHEMA_VERSION_V26, SCHEMA_VERSION_V27,
            MIGRATION_V26_TO_V27_FINGERPRINT, datetime.now(timezone.utc).isoformat()))
        changed = connection.execute("UPDATE runtime_metadata SET value = ? WHERE key = ? AND value = ?",
                                     (SCHEMA_VERSION_V27, "schema_version", SCHEMA_VERSION_V26))
        if changed.rowcount != 1:
            raise StorageOpenError("V2 v27 migration lost its schema boundary")

    @staticmethod
    def _validate_v27_migration_record(connection):
        row = connection.execute("SELECT * FROM schema_migrations WHERE migration_id = ?", (MIGRATION_V26_TO_V27_ID,)).fetchone()
        if row is None or (row["from_version"] != SCHEMA_VERSION_V26 or row["to_version"] != SCHEMA_VERSION_V27
                           or row["fingerprint"] != MIGRATION_V26_TO_V27_FINGERPRINT):
            raise StorageOpenError("V2 data root has an untrusted v27 migration record")
        for statement in V27_MIGRATION_STATEMENTS:
            if statement.startswith("CREATE TRIGGER "):
                trigger = connection.execute("SELECT sql FROM sqlite_master WHERE type = 'trigger' AND name = ?",
                                             (statement.split()[2],)).fetchone()
                if trigger is None or trigger[0] != statement:
                    raise StorageOpenError("V2 reflection input reservations are incomplete")

    def _migrate_v25_to_v26(self, connection):
        for statement in V26_MIGRATION_STATEMENTS:
            connection.execute(statement)
        _validate_table_shapes(connection, V26_SCHEMA_STATEMENTS, V26_REQUIRED_TABLES)
        _validate_integrity(connection)
        connection.execute("INSERT INTO schema_migrations VALUES (?, ?, ?, ?, ?)", (
            MIGRATION_V25_TO_V26_ID, SCHEMA_VERSION_V25, SCHEMA_VERSION_V26,
            MIGRATION_V25_TO_V26_FINGERPRINT, datetime.now(timezone.utc).isoformat()))
        changed = connection.execute("UPDATE runtime_metadata SET value = ? WHERE key = ? AND value = ?",
                                     (SCHEMA_VERSION_V26, "schema_version", SCHEMA_VERSION_V25))
        if changed.rowcount != 1:
            raise StorageOpenError("V2 v26 migration lost its schema boundary")

    @staticmethod
    def _validate_v26_migration_record(connection):
        row = connection.execute("SELECT * FROM schema_migrations WHERE migration_id = ?", (MIGRATION_V25_TO_V26_ID,)).fetchone()
        if row is None or (row["from_version"] != SCHEMA_VERSION_V25 or row["to_version"] != SCHEMA_VERSION_V26
                           or row["fingerprint"] != MIGRATION_V25_TO_V26_FINGERPRINT):
            raise StorageOpenError("V2 data root has an untrusted v26 migration record")
        # Unlike optional cache tables, these triggers certify completeness.
        for statement in V26_MIGRATION_STATEMENTS:
            if statement.startswith("CREATE TRIGGER "):
                name = statement.split()[2]
                trigger = connection.execute("SELECT sql FROM sqlite_master WHERE type = 'trigger' AND name = ?", (name,)).fetchone()
                if trigger is None or trigger[0] != statement:
                    raise StorageOpenError("V2 memory recall change tracking is incomplete")

    def _migrate_v1_to_v2(self, connection: sqlite3.Connection) -> None:
        for statement in V2_MIGRATION_STATEMENTS:
            connection.execute(statement)
        connection.execute(
            """
            INSERT INTO schema_migrations(migration_id, from_version, to_version, fingerprint, applied_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                MIGRATION_V1_TO_V2_ID,
                SCHEMA_VERSION_V1,
                SCHEMA_VERSION_V2,
                MIGRATION_V1_TO_V2_FINGERPRINT,
                datetime.now(timezone.utc).isoformat(),
            ),
        )
        updated = connection.execute(
            "UPDATE runtime_metadata SET value = ? WHERE key = ? AND value = ?",
            (SCHEMA_VERSION_V2, "schema_version", SCHEMA_VERSION_V1),
        )
        if updated.rowcount != 1:
            raise StorageOpenError("V2 schema version changed during migration")

    @staticmethod
    def _validate_v2_migration_record(connection: sqlite3.Connection) -> None:
        row = connection.execute(
            "SELECT * FROM schema_migrations WHERE migration_id = ?",
            (MIGRATION_V1_TO_V2_ID,),
        ).fetchone()
        if row is None:
            raise StorageOpenError("V2 data root has no trusted schema migration record")
        if (
            row["from_version"] != SCHEMA_VERSION_V1
            or row["to_version"] != SCHEMA_VERSION_V2
            or row["fingerprint"] != MIGRATION_V1_TO_V2_FINGERPRINT
        ):
            raise StorageOpenError("V2 data root has an untrusted schema migration record")

    def _migrate_v2_to_v3(self, connection: sqlite3.Connection) -> None:
        for statement in V3_MIGRATION_STATEMENTS:
            connection.execute(statement)
        connection.execute(
            "INSERT INTO schema_migrations VALUES (?, ?, ?, ?, ?)",
            (MIGRATION_V2_TO_V3_ID, SCHEMA_VERSION_V2, SCHEMA_VERSION_V3,
             MIGRATION_V2_TO_V3_FINGERPRINT, datetime.now(timezone.utc).isoformat()),
        )
        updated = connection.execute(
            "UPDATE runtime_metadata SET value = ? WHERE key = ? AND value = ?",
            (SCHEMA_VERSION_V3, "schema_version", SCHEMA_VERSION_V2),
        )
        if updated.rowcount != 1:
            raise StorageOpenError("V2 schema version changed during migration")

    @staticmethod
    def _validate_v3_migration_record(connection: sqlite3.Connection) -> None:
        row = connection.execute(
            "SELECT * FROM schema_migrations WHERE migration_id = ?", (MIGRATION_V2_TO_V3_ID,),
        ).fetchone()
        if row is None or (
            row["from_version"] != SCHEMA_VERSION_V2
            or row["to_version"] != SCHEMA_VERSION_V3
            or row["fingerprint"] != MIGRATION_V2_TO_V3_FINGERPRINT
        ):
            raise StorageOpenError("V2 data root has an untrusted v3 migration record")
        metadata = connection.execute("SELECT revision FROM identity_policy_metadata WHERE singleton = 1").fetchone()
        if metadata is None or metadata["revision"] < 1:
            raise StorageOpenError("V2 identity policy metadata is missing")

    def _migrate_v3_to_v4(self, connection: sqlite3.Connection) -> None:
        for statement in V4_MIGRATION_STATEMENTS:
            connection.execute(statement)
        connection.execute(
            "INSERT INTO schema_migrations VALUES (?, ?, ?, ?, ?)",
            (MIGRATION_V3_TO_V4_ID, SCHEMA_VERSION_V3, SCHEMA_VERSION_V4,
             MIGRATION_V3_TO_V4_FINGERPRINT, datetime.now(timezone.utc).isoformat()),
        )
        updated = connection.execute(
            "UPDATE runtime_metadata SET value = ? WHERE key = ? AND value = ?",
            (SCHEMA_VERSION_V4, "schema_version", SCHEMA_VERSION_V3),
        )
        if updated.rowcount != 1:
            raise StorageOpenError("V2 schema version changed during migration")

    @staticmethod
    def _validate_v4_migration_record(connection: sqlite3.Connection) -> None:
        row = connection.execute(
            "SELECT * FROM schema_migrations WHERE migration_id = ?", (MIGRATION_V3_TO_V4_ID,),
        ).fetchone()
        if row is None or (
            row["from_version"] != SCHEMA_VERSION_V3 or row["to_version"] != SCHEMA_VERSION_V4
            or row["fingerprint"] != MIGRATION_V3_TO_V4_FINGERPRINT
        ):
            raise StorageOpenError("V2 data root has an untrusted v4 migration record")

    def _migrate_v4_to_v5(self, connection: sqlite3.Connection) -> None:
        for statement in V5_MIGRATION_STATEMENTS:
            connection.execute(statement)
        connection.execute(
            "INSERT INTO schema_migrations VALUES (?, ?, ?, ?, ?)",
            (MIGRATION_V4_TO_V5_ID, SCHEMA_VERSION_V4, SCHEMA_VERSION_V5,
             MIGRATION_V4_TO_V5_FINGERPRINT, datetime.now(timezone.utc).isoformat()),
        )
        updated = connection.execute(
            "UPDATE runtime_metadata SET value = ? WHERE key = ? AND value = ?",
            (SCHEMA_VERSION_V5, "schema_version", SCHEMA_VERSION_V4),
        )
        if updated.rowcount != 1:
            raise StorageOpenError("V2 schema version changed during migration")

    @staticmethod
    def _validate_v5_migration_record(connection: sqlite3.Connection) -> None:
        row = connection.execute(
            "SELECT * FROM schema_migrations WHERE migration_id = ?", (MIGRATION_V4_TO_V5_ID,),
        ).fetchone()
        if row is None or (
            row["from_version"] != SCHEMA_VERSION_V4 or row["to_version"] != SCHEMA_VERSION_V5
            or row["fingerprint"] != MIGRATION_V4_TO_V5_FINGERPRINT
        ):
            raise StorageOpenError("V2 data root has an untrusted v5 migration record")
        metadata = connection.execute("SELECT revision FROM object_policy_metadata WHERE singleton = 1").fetchone()
        if metadata is None or metadata["revision"] < 1:
            raise StorageOpenError("V2 object policy metadata is missing")

    def _migrate_v5_to_v6(self, connection: sqlite3.Connection) -> None:
        for table, statement in V6_TABLE_STATEMENTS.items():
            temporary = "scope_v6_" + table
            if temporary in _existing_tables(connection):
                raise StorageOpenError("V2 scope migration has an unexpected temporary table")
            connection.execute(statement.replace(table + " (", temporary + " (", 1))
            columns = ", ".join('"' + row["name"] + '"' for row in connection.execute(f'PRAGMA table_info("{table}")'))
            connection.execute(f'INSERT INTO "{temporary}" ({columns}) SELECT {columns} FROM "{table}"')
            connection.execute(f'DROP TABLE "{table}"')
            connection.execute(f'ALTER TABLE "{temporary}" RENAME TO "{table}"')
        for statement in V6_INDEX_STATEMENTS:
            connection.execute(statement)
        _validate_table_shapes(connection, V6_SCHEMA_STATEMENTS, V6_REQUIRED_TABLES)
        _validate_integrity(connection)
        connection.execute("INSERT INTO schema_migrations VALUES (?, ?, ?, ?, ?)", (
            MIGRATION_V5_TO_V6_ID, SCHEMA_VERSION_V5, SCHEMA_VERSION_V6,
            MIGRATION_V5_TO_V6_FINGERPRINT, datetime.now(timezone.utc).isoformat(),
        ))
        updated = connection.execute("UPDATE runtime_metadata SET value = ? WHERE key = ? AND value = ?",
                                     (SCHEMA_VERSION_V6, "schema_version", SCHEMA_VERSION_V5))
        if updated.rowcount != 1:
            raise StorageOpenError("V2 schema version changed during migration")

    @staticmethod
    def _validate_v6_migration_record(connection: sqlite3.Connection) -> None:
        row = connection.execute("SELECT * FROM schema_migrations WHERE migration_id = ?", (MIGRATION_V5_TO_V6_ID,)).fetchone()
        if row is None or (row["from_version"] != SCHEMA_VERSION_V5 or row["to_version"] != SCHEMA_VERSION_V6
                           or row["fingerprint"] != MIGRATION_V5_TO_V6_FINGERPRINT):
            raise StorageOpenError("V2 data root has an untrusted v6 migration record")

    def _migrate_v6_to_v7(self, connection: sqlite3.Connection) -> None:
        for statement in V7_MIGRATION_STATEMENTS:
            connection.execute(statement)
        _validate_table_shapes(connection, V7_SCHEMA_STATEMENTS, V7_REQUIRED_TABLES)
        _validate_integrity(connection)
        connection.execute("INSERT INTO schema_migrations VALUES (?, ?, ?, ?, ?)", (
            MIGRATION_V6_TO_V7_ID, SCHEMA_VERSION_V6, SCHEMA_VERSION_V7,
            MIGRATION_V6_TO_V7_FINGERPRINT, datetime.now(timezone.utc).isoformat(),
        ))
        updated = connection.execute("UPDATE runtime_metadata SET value = ? WHERE key = ? AND value = ?",
                                     (SCHEMA_VERSION_V7, "schema_version", SCHEMA_VERSION_V6))
        if updated.rowcount != 1:
            raise StorageOpenError("V2 schema version changed during migration")

    @staticmethod
    def _validate_v7_migration_record(connection: sqlite3.Connection) -> None:
        row = connection.execute("SELECT * FROM schema_migrations WHERE migration_id = ?", (MIGRATION_V6_TO_V7_ID,)).fetchone()
        if row is None or (row["from_version"] != SCHEMA_VERSION_V6 or row["to_version"] != SCHEMA_VERSION_V7
                           or row["fingerprint"] != MIGRATION_V6_TO_V7_FINGERPRINT):
            raise StorageOpenError("V2 data root has an untrusted v7 migration record")

    def _migrate_v7_to_v8(self, connection: sqlite3.Connection) -> None:
        for statement in V8_MIGRATION_STATEMENTS:
            connection.execute(statement)
        _validate_table_shapes(connection, V8_SCHEMA_STATEMENTS, V8_REQUIRED_TABLES)
        _validate_integrity(connection)
        connection.execute("INSERT INTO schema_migrations VALUES (?, ?, ?, ?, ?)", (
            MIGRATION_V7_TO_V8_ID, SCHEMA_VERSION_V7, SCHEMA_VERSION_V8,
            MIGRATION_V7_TO_V8_FINGERPRINT, datetime.now(timezone.utc).isoformat(),
        ))
        updated = connection.execute("UPDATE runtime_metadata SET value = ? WHERE key = ? AND value = ?",
                                     (SCHEMA_VERSION_V8, "schema_version", SCHEMA_VERSION_V7))
        if updated.rowcount != 1:
            raise StorageOpenError("V2 schema version changed during migration")

    @staticmethod
    def _validate_v8_migration_record(connection: sqlite3.Connection) -> None:
        row = connection.execute("SELECT * FROM schema_migrations WHERE migration_id = ?", (MIGRATION_V7_TO_V8_ID,)).fetchone()
        if row is None or (row["from_version"] != SCHEMA_VERSION_V7 or row["to_version"] != SCHEMA_VERSION_V8
                           or row["fingerprint"] != MIGRATION_V7_TO_V8_FINGERPRINT):
            raise StorageOpenError("V2 data root has an untrusted v8 migration record")

    def _migrate_v8_to_v9(self, connection: sqlite3.Connection) -> None:
        for statement in V9_MIGRATION_STATEMENTS:
            connection.execute(statement)
        _validate_table_shapes(connection, V9_SCHEMA_STATEMENTS, V9_REQUIRED_TABLES)
        _validate_integrity(connection)
        connection.execute("INSERT INTO schema_migrations VALUES (?, ?, ?, ?, ?)", (
            MIGRATION_V8_TO_V9_ID, SCHEMA_VERSION_V8, SCHEMA_VERSION_V9,
            MIGRATION_V8_TO_V9_FINGERPRINT, datetime.now(timezone.utc).isoformat(),
        ))
        updated = connection.execute("UPDATE runtime_metadata SET value = ? WHERE key = ? AND value = ?",
                                     (SCHEMA_VERSION_V9, "schema_version", SCHEMA_VERSION_V8))
        if updated.rowcount != 1:
            raise StorageOpenError("V2 schema version changed during migration")

    @staticmethod
    def _validate_v9_migration_record(connection: sqlite3.Connection) -> None:
        row = connection.execute("SELECT * FROM schema_migrations WHERE migration_id = ?", (MIGRATION_V8_TO_V9_ID,)).fetchone()
        if row is None or (row["from_version"] != SCHEMA_VERSION_V8 or row["to_version"] != SCHEMA_VERSION_V9
                           or row["fingerprint"] != MIGRATION_V8_TO_V9_FINGERPRINT):
            raise StorageOpenError("V2 data root has an untrusted v9 migration record")

    def _migrate_v9_to_v10(self, connection: sqlite3.Connection) -> None:
        for statement in V10_MIGRATION_STATEMENTS:
            connection.execute(statement)
        _validate_table_shapes(connection, V10_SCHEMA_STATEMENTS, V10_REQUIRED_TABLES)
        _validate_integrity(connection)
        connection.execute("INSERT INTO schema_migrations VALUES (?, ?, ?, ?, ?)", (
            MIGRATION_V9_TO_V10_ID, SCHEMA_VERSION_V9, SCHEMA_VERSION_V10,
            MIGRATION_V9_TO_V10_FINGERPRINT, datetime.now(timezone.utc).isoformat(),
        ))
        updated = connection.execute("UPDATE runtime_metadata SET value = ? WHERE key = ? AND value = ?",
                                     (SCHEMA_VERSION_V10, "schema_version", SCHEMA_VERSION_V9))
        if updated.rowcount != 1:
            raise StorageOpenError("V2 schema version changed during migration")

    @staticmethod
    def _validate_v10_migration_record(connection: sqlite3.Connection) -> None:
        row = connection.execute("SELECT * FROM schema_migrations WHERE migration_id = ?", (MIGRATION_V9_TO_V10_ID,)).fetchone()
        if row is None or (row["from_version"] != SCHEMA_VERSION_V9 or row["to_version"] != SCHEMA_VERSION_V10
                           or row["fingerprint"] != MIGRATION_V9_TO_V10_FINGERPRINT):
            raise StorageOpenError("V2 data root has an untrusted v10 migration record")

    def _migrate_v10_to_v11(self, connection: sqlite3.Connection) -> None:
        for statement in V11_MIGRATION_STATEMENTS:
            connection.execute(statement)
        _validate_table_shapes(connection, V11_SCHEMA_STATEMENTS, V11_REQUIRED_TABLES)
        _validate_integrity(connection)
        connection.execute("INSERT INTO schema_migrations VALUES (?, ?, ?, ?, ?)", (
            MIGRATION_V10_TO_V11_ID, SCHEMA_VERSION_V10, SCHEMA_VERSION_V11,
            MIGRATION_V10_TO_V11_FINGERPRINT, datetime.now(timezone.utc).isoformat(),
        ))
        updated = connection.execute("UPDATE runtime_metadata SET value = ? WHERE key = ? AND value = ?",
                                     (SCHEMA_VERSION_V11, "schema_version", SCHEMA_VERSION_V10))
        if updated.rowcount != 1:
            raise StorageOpenError("V2 schema version changed during migration")

    @staticmethod
    def _validate_v11_migration_record(connection: sqlite3.Connection) -> None:
        row = connection.execute("SELECT * FROM schema_migrations WHERE migration_id = ?", (MIGRATION_V10_TO_V11_ID,)).fetchone()
        if row is None or (row["from_version"] != SCHEMA_VERSION_V10 or row["to_version"] != SCHEMA_VERSION_V11
                           or row["fingerprint"] != MIGRATION_V10_TO_V11_FINGERPRINT):
            raise StorageOpenError("V2 data root has an untrusted v11 migration record")

    def _migrate_v11_to_v12(self, connection: sqlite3.Connection) -> None:
        for statement in V12_MIGRATION_STATEMENTS:
            connection.execute(statement)
        _validate_table_shapes(connection, V12_SCHEMA_STATEMENTS, V12_REQUIRED_TABLES)
        _validate_integrity(connection)
        connection.execute("INSERT INTO schema_migrations VALUES (?, ?, ?, ?, ?)", (
            MIGRATION_V11_TO_V12_ID, SCHEMA_VERSION_V11, SCHEMA_VERSION_V12,
            MIGRATION_V11_TO_V12_FINGERPRINT, datetime.now(timezone.utc).isoformat(),
        ))
        updated = connection.execute("UPDATE runtime_metadata SET value = ? WHERE key = ? AND value = ?",
                                     (SCHEMA_VERSION_V12, "schema_version", SCHEMA_VERSION_V11))
        if updated.rowcount != 1:
            raise StorageOpenError("V2 schema version changed during migration")

    @staticmethod
    def _validate_v12_migration_record(connection: sqlite3.Connection) -> None:
        row = connection.execute("SELECT * FROM schema_migrations WHERE migration_id = ?", (MIGRATION_V11_TO_V12_ID,)).fetchone()
        if row is None or (row["from_version"] != SCHEMA_VERSION_V11 or row["to_version"] != SCHEMA_VERSION_V12
                           or row["fingerprint"] != MIGRATION_V11_TO_V12_FINGERPRINT):
            raise StorageOpenError("V2 data root has an untrusted v12 migration record")

    def _migrate_v12_to_v13(self, connection: sqlite3.Connection) -> None:
        for statement in V13_MIGRATION_STATEMENTS:
            connection.execute(statement)
        _validate_table_shapes(connection, V13_SCHEMA_STATEMENTS, V13_REQUIRED_TABLES)
        _validate_integrity(connection)
        connection.execute("INSERT INTO schema_migrations VALUES (?, ?, ?, ?, ?)", (
            MIGRATION_V12_TO_V13_ID, SCHEMA_VERSION_V12, SCHEMA_VERSION_V13,
            MIGRATION_V12_TO_V13_FINGERPRINT, datetime.now(timezone.utc).isoformat(),
        ))
        updated = connection.execute("UPDATE runtime_metadata SET value = ? WHERE key = ? AND value = ?",
                                     (SCHEMA_VERSION_V13, "schema_version", SCHEMA_VERSION_V12))
        if updated.rowcount != 1:
            raise StorageOpenError("V2 schema version changed during migration")

    @staticmethod
    def _validate_v13_migration_record(connection: sqlite3.Connection) -> None:
        row = connection.execute("SELECT * FROM schema_migrations WHERE migration_id = ?", (MIGRATION_V12_TO_V13_ID,)).fetchone()
        if row is None or (row["from_version"] != SCHEMA_VERSION_V12 or row["to_version"] != SCHEMA_VERSION_V13
                           or row["fingerprint"] != MIGRATION_V12_TO_V13_FINGERPRINT):
            raise StorageOpenError("V2 data root has an untrusted v13 migration record")

    def _migrate_v13_to_v14(self, connection: sqlite3.Connection) -> None:
        for statement in V14_MIGRATION_STATEMENTS:
            connection.execute(statement)
        _validate_table_shapes(connection, V14_SCHEMA_STATEMENTS, V14_REQUIRED_TABLES)
        _validate_integrity(connection)
        connection.execute("INSERT INTO schema_migrations VALUES (?, ?, ?, ?, ?)", (
            MIGRATION_V13_TO_V14_ID, SCHEMA_VERSION_V13, SCHEMA_VERSION_V14,
            MIGRATION_V13_TO_V14_FINGERPRINT, datetime.now(timezone.utc).isoformat(),
        ))
        updated = connection.execute("UPDATE runtime_metadata SET value = ? WHERE key = ? AND value = ?",
                                     (SCHEMA_VERSION_V14, "schema_version", SCHEMA_VERSION_V13))
        if updated.rowcount != 1:
            raise StorageOpenError("V2 schema version changed during migration")

    @staticmethod
    def _validate_v14_migration_record(connection: sqlite3.Connection) -> None:
        row = connection.execute("SELECT * FROM schema_migrations WHERE migration_id = ?", (MIGRATION_V13_TO_V14_ID,)).fetchone()
        if row is None or (row["from_version"] != SCHEMA_VERSION_V13 or row["to_version"] != SCHEMA_VERSION_V14
                           or row["fingerprint"] != MIGRATION_V13_TO_V14_FINGERPRINT):
            raise StorageOpenError("V2 data root has an untrusted v14 migration record")

    def _migrate_v14_to_v15(self, connection: sqlite3.Connection) -> None:
        for statement in V15_MIGRATION_STATEMENTS:
            connection.execute(statement)
        _validate_table_shapes(connection, V15_SCHEMA_STATEMENTS, V15_REQUIRED_TABLES)
        _validate_integrity(connection)
        connection.execute("INSERT INTO schema_migrations VALUES (?, ?, ?, ?, ?)", (
            MIGRATION_V14_TO_V15_ID, SCHEMA_VERSION_V14, SCHEMA_VERSION_V15,
            MIGRATION_V14_TO_V15_FINGERPRINT, datetime.now(timezone.utc).isoformat(),
        ))
        updated = connection.execute("UPDATE runtime_metadata SET value = ? WHERE key = ? AND value = ?",
                                     (SCHEMA_VERSION_V15, "schema_version", SCHEMA_VERSION_V14))
        if updated.rowcount != 1:
            raise StorageOpenError("V2 schema version changed during migration")

    @staticmethod
    def _validate_v15_migration_record(connection: sqlite3.Connection) -> None:
        row = connection.execute("SELECT * FROM schema_migrations WHERE migration_id = ?", (MIGRATION_V14_TO_V15_ID,)).fetchone()
        if row is None or (row["from_version"] != SCHEMA_VERSION_V14 or row["to_version"] != SCHEMA_VERSION_V15
                           or row["fingerprint"] != MIGRATION_V14_TO_V15_FINGERPRINT):
            raise StorageOpenError("V2 data root has an untrusted v15 migration record")

    def _migrate_v15_to_v16(self, connection: sqlite3.Connection) -> None:
        for statement in V16_MIGRATION_STATEMENTS:
            connection.execute(statement)
        _validate_table_shapes(connection, V16_SCHEMA_STATEMENTS, V16_REQUIRED_TABLES)
        _validate_integrity(connection)
        connection.execute("INSERT INTO schema_migrations VALUES (?, ?, ?, ?, ?)", (
            MIGRATION_V15_TO_V16_ID, SCHEMA_VERSION_V15, SCHEMA_VERSION_V16,
            MIGRATION_V15_TO_V16_FINGERPRINT, datetime.now(timezone.utc).isoformat(),
        ))
        updated = connection.execute("UPDATE runtime_metadata SET value = ? WHERE key = ? AND value = ?",
                                     (SCHEMA_VERSION_V16, "schema_version", SCHEMA_VERSION_V15))
        if updated.rowcount != 1:
            raise StorageOpenError("V2 schema version changed during migration")

    @staticmethod
    def _validate_v16_migration_record(connection: sqlite3.Connection) -> None:
        row = connection.execute("SELECT * FROM schema_migrations WHERE migration_id = ?", (MIGRATION_V15_TO_V16_ID,)).fetchone()
        if row is None or (row["from_version"] != SCHEMA_VERSION_V15 or row["to_version"] != SCHEMA_VERSION_V16
                           or row["fingerprint"] != MIGRATION_V15_TO_V16_FINGERPRINT):
            raise StorageOpenError("V2 data root has an untrusted v16 migration record")

    def _migrate_v16_to_v17(self, connection: sqlite3.Connection) -> None:
        for statement in V17_MIGRATION_STATEMENTS:
            connection.execute(statement)
        _validate_table_shapes(connection, V17_SCHEMA_STATEMENTS, V17_REQUIRED_TABLES)
        _validate_integrity(connection)
        connection.execute("INSERT INTO schema_migrations VALUES (?, ?, ?, ?, ?)", (
            MIGRATION_V16_TO_V17_ID, SCHEMA_VERSION_V16, SCHEMA_VERSION_V17,
            MIGRATION_V16_TO_V17_FINGERPRINT, datetime.now(timezone.utc).isoformat(),
        ))
        updated = connection.execute("UPDATE runtime_metadata SET value = ? WHERE key = ? AND value = ?",
                                     (SCHEMA_VERSION_V17, "schema_version", SCHEMA_VERSION_V16))
        if updated.rowcount != 1:
            raise StorageOpenError("V2 schema version changed during migration")

    @staticmethod
    def _validate_v17_migration_record(connection: sqlite3.Connection) -> None:
        row = connection.execute("SELECT * FROM schema_migrations WHERE migration_id = ?", (MIGRATION_V16_TO_V17_ID,)).fetchone()
        if row is None or (row["from_version"] != SCHEMA_VERSION_V16 or row["to_version"] != SCHEMA_VERSION_V17
                           or row["fingerprint"] != MIGRATION_V16_TO_V17_FINGERPRINT):
            raise StorageOpenError("V2 data root has an untrusted v17 migration record")

    def _migrate_v17_to_v18(self, connection: sqlite3.Connection) -> None:
        for statement in V18_MIGRATION_STATEMENTS:
            connection.execute(statement)
        _validate_table_shapes(connection, V18_SCHEMA_STATEMENTS, V18_REQUIRED_TABLES)
        _validate_integrity(connection)
        connection.execute("INSERT INTO schema_migrations VALUES (?, ?, ?, ?, ?)", (
            MIGRATION_V17_TO_V18_ID, SCHEMA_VERSION_V17, SCHEMA_VERSION_V18,
            MIGRATION_V17_TO_V18_FINGERPRINT, datetime.now(timezone.utc).isoformat(),
        ))
        updated = connection.execute("UPDATE runtime_metadata SET value = ? WHERE key = ? AND value = ?",
                                     (SCHEMA_VERSION_V18, "schema_version", SCHEMA_VERSION_V17))
        if updated.rowcount != 1:
            raise StorageOpenError("V2 schema version changed during migration")

    @staticmethod
    def _validate_v18_migration_record(connection: sqlite3.Connection) -> None:
        row = connection.execute("SELECT * FROM schema_migrations WHERE migration_id = ?", (MIGRATION_V17_TO_V18_ID,)).fetchone()
        if row is None or (row["from_version"] != SCHEMA_VERSION_V17 or row["to_version"] != SCHEMA_VERSION_V18
                           or row["fingerprint"] != MIGRATION_V17_TO_V18_FINGERPRINT):
            raise StorageOpenError("V2 data root has an untrusted v18 migration record")

    def _migrate_v18_to_v19(self, connection: sqlite3.Connection) -> None:
        for statement in V19_MIGRATION_STATEMENTS:
            connection.execute(statement)
        _validate_table_shapes(connection, V19_SCHEMA_STATEMENTS, V19_REQUIRED_TABLES)
        _validate_integrity(connection)
        connection.execute("INSERT INTO schema_migrations VALUES (?, ?, ?, ?, ?)", (
            MIGRATION_V18_TO_V19_ID, SCHEMA_VERSION_V18, SCHEMA_VERSION_V19,
            MIGRATION_V18_TO_V19_FINGERPRINT, datetime.now(timezone.utc).isoformat(),
        ))
        updated = connection.execute("UPDATE runtime_metadata SET value = ? WHERE key = ? AND value = ?",
                                     (SCHEMA_VERSION_V19, "schema_version", SCHEMA_VERSION_V18))
        if updated.rowcount != 1:
            raise StorageOpenError("V2 schema version changed during migration")

    @staticmethod
    def _validate_v19_migration_record(connection: sqlite3.Connection) -> None:
        row = connection.execute("SELECT * FROM schema_migrations WHERE migration_id = ?", (MIGRATION_V18_TO_V19_ID,)).fetchone()
        if row is None or (row["from_version"] != SCHEMA_VERSION_V18 or row["to_version"] != SCHEMA_VERSION_V19
                           or row["fingerprint"] != MIGRATION_V18_TO_V19_FINGERPRINT):
            raise StorageOpenError("V2 data root has an untrusted v19 migration record")

    def _migrate_v19_to_v20(self, connection: sqlite3.Connection) -> None:
        for statement in V20_MIGRATION_STATEMENTS:
            connection.execute(statement)
        _validate_table_shapes(connection, V20_SCHEMA_STATEMENTS, V20_REQUIRED_TABLES)
        _validate_integrity(connection)
        connection.execute("INSERT INTO schema_migrations VALUES (?, ?, ?, ?, ?)", (
            MIGRATION_V19_TO_V20_ID, SCHEMA_VERSION_V19, SCHEMA_VERSION_V20,
            MIGRATION_V19_TO_V20_FINGERPRINT, datetime.now(timezone.utc).isoformat(),
        ))
        updated = connection.execute("UPDATE runtime_metadata SET value = ? WHERE key = ? AND value = ?",
                                     (SCHEMA_VERSION_V20, "schema_version", SCHEMA_VERSION_V19))
        if updated.rowcount != 1:
            raise StorageOpenError("V2 schema version changed during migration")

    @staticmethod
    def _validate_v20_migration_record(connection: sqlite3.Connection) -> None:
        row = connection.execute("SELECT * FROM schema_migrations WHERE migration_id = ?", (MIGRATION_V19_TO_V20_ID,)).fetchone()
        if row is None or (row["from_version"] != SCHEMA_VERSION_V19 or row["to_version"] != SCHEMA_VERSION_V20
                           or row["fingerprint"] != MIGRATION_V19_TO_V20_FINGERPRINT):
            raise StorageOpenError("V2 data root has an untrusted v20 migration record")

    def _migrate_v20_to_v21(self, connection: sqlite3.Connection) -> None:
        for statement in V21_MIGRATION_STATEMENTS:
            connection.execute(statement)
        _validate_table_shapes(connection, V21_SCHEMA_STATEMENTS, V21_REQUIRED_TABLES)
        _validate_integrity(connection)
        connection.execute("INSERT INTO schema_migrations VALUES (?, ?, ?, ?, ?)", (
            MIGRATION_V20_TO_V21_ID, SCHEMA_VERSION_V20, SCHEMA_VERSION_V21,
            MIGRATION_V20_TO_V21_FINGERPRINT, datetime.now(timezone.utc).isoformat(),
        ))
        updated = connection.execute("UPDATE runtime_metadata SET value = ? WHERE key = ? AND value = ?",
                                     (SCHEMA_VERSION_V21, "schema_version", SCHEMA_VERSION_V20))
        if updated.rowcount != 1:
            raise StorageOpenError("V2 data root has an incompatible schema version")

    @staticmethod
    def _validate_v21_migration_record(connection: sqlite3.Connection) -> None:
        row = connection.execute("SELECT * FROM schema_migrations WHERE migration_id = ?", (MIGRATION_V20_TO_V21_ID,)).fetchone()
        if row is None or (row["from_version"] != SCHEMA_VERSION_V20 or row["to_version"] != SCHEMA_VERSION_V21
                           or row["fingerprint"] != MIGRATION_V20_TO_V21_FINGERPRINT):
            raise StorageOpenError("V2 data root has an untrusted v21 migration record")

    def _migrate_v21_to_v22(self, connection: sqlite3.Connection) -> None:
        for statement in V22_MIGRATION_STATEMENTS:
            connection.execute(statement)
        _validate_table_shapes(connection, V22_SCHEMA_STATEMENTS, V22_REQUIRED_TABLES)
        _validate_integrity(connection)
        connection.execute("INSERT INTO schema_migrations VALUES (?, ?, ?, ?, ?)", (
            MIGRATION_V21_TO_V22_ID, SCHEMA_VERSION_V21, SCHEMA_VERSION_V22,
            MIGRATION_V21_TO_V22_FINGERPRINT, datetime.now(timezone.utc).isoformat(),
        ))
        updated = connection.execute("UPDATE runtime_metadata SET value = ? WHERE key = ? AND value = ?",
                                     (SCHEMA_VERSION_V22, "schema_version", SCHEMA_VERSION_V21))
        if updated.rowcount != 1:
            raise StorageOpenError("V2 schema version changed during migration")

    @staticmethod
    def _validate_v22_migration_record(connection: sqlite3.Connection) -> None:
        row = connection.execute("SELECT * FROM schema_migrations WHERE migration_id = ?", (MIGRATION_V21_TO_V22_ID,)).fetchone()
        if row is None or (row["from_version"] != SCHEMA_VERSION_V21 or row["to_version"] != SCHEMA_VERSION_V22
                           or row["fingerprint"] != MIGRATION_V21_TO_V22_FINGERPRINT):
            raise StorageOpenError("V2 data root has an untrusted v22 migration record")

    def _migrate_v22_to_v23(self, connection):
        from .activity_history import backfill
        for statement in V23_MIGRATION_STATEMENTS:
            connection.execute(statement)
        backfill(connection)
        _validate_table_shapes(connection, V23_SCHEMA_STATEMENTS, V23_REQUIRED_TABLES)
        _validate_integrity(connection)
        connection.execute("INSERT INTO schema_migrations VALUES (?, ?, ?, ?, ?)", (
            MIGRATION_V22_TO_V23_ID, SCHEMA_VERSION_V22, SCHEMA_VERSION_V23,
            MIGRATION_V22_TO_V23_FINGERPRINT, datetime.now(timezone.utc).isoformat()))
        updated = connection.execute("UPDATE runtime_metadata SET value = ? WHERE key = ? AND value = ?",
                                     (SCHEMA_VERSION_V23, "schema_version", SCHEMA_VERSION_V22))
        if updated.rowcount != 1:
            raise StorageOpenError("V2 schema version changed during migration")

    @staticmethod
    def _validate_v23_migration_record(connection):
        row = connection.execute("SELECT * FROM schema_migrations WHERE migration_id = ?", (MIGRATION_V22_TO_V23_ID,)).fetchone()
        if row is None or (row["from_version"] != SCHEMA_VERSION_V22 or row["to_version"] != SCHEMA_VERSION_V23
                           or row["fingerprint"] != MIGRATION_V22_TO_V23_FINGERPRINT):
            raise StorageOpenError("V2 data root has an untrusted v23 migration record")

    def _migrate_v23_to_v24(self, connection):
        for statement in V24_MIGRATION_STATEMENTS:
            connection.execute(statement)
        _validate_table_shapes(connection, V24_SCHEMA_STATEMENTS, V24_REQUIRED_TABLES)
        _validate_integrity(connection)
        connection.execute("INSERT INTO schema_migrations VALUES (?, ?, ?, ?, ?)", (
            MIGRATION_V23_TO_V24_ID, SCHEMA_VERSION_V23, SCHEMA_VERSION_V24,
            MIGRATION_V23_TO_V24_FINGERPRINT, datetime.now(timezone.utc).isoformat()))
        updated = connection.execute("UPDATE runtime_metadata SET value = ? WHERE key = ? AND value = ?",
                                     (SCHEMA_VERSION_V24, "schema_version", SCHEMA_VERSION_V23))
        if updated.rowcount != 1:
            raise StorageOpenError("V2 schema version changed during migration")

    @staticmethod
    def _validate_v24_migration_record(connection):
        row = connection.execute("SELECT * FROM schema_migrations WHERE migration_id = ?", (MIGRATION_V23_TO_V24_ID,)).fetchone()
        if row is None or (row["from_version"] != SCHEMA_VERSION_V23 or row["to_version"] != SCHEMA_VERSION_V24
                           or row["fingerprint"] != MIGRATION_V23_TO_V24_FINGERPRINT):
            raise StorageOpenError("V2 data root has an untrusted v24 migration record")

    def _migrate_v24_to_v25(self, connection):
        for statement in V25_MIGRATION_STATEMENTS:
            connection.execute(statement)
        _validate_table_shapes(connection, V25_SCHEMA_STATEMENTS, V25_REQUIRED_TABLES)
        _validate_integrity(connection)
        connection.execute("INSERT INTO schema_migrations VALUES (?, ?, ?, ?, ?)", (
            MIGRATION_V24_TO_V25_ID, SCHEMA_VERSION_V24, SCHEMA_VERSION_V25,
            MIGRATION_V24_TO_V25_FINGERPRINT, datetime.now(timezone.utc).isoformat()))
        changed = connection.execute("UPDATE runtime_metadata SET value = ? WHERE key = ? AND value = ?",
                                     (SCHEMA_VERSION_V25, "schema_version", SCHEMA_VERSION_V24))
        if changed.rowcount != 1:
            raise StorageOpenError("V2 schema version changed during v25 migration")

    @staticmethod
    def _validate_v25_migration_record(connection):
        row = connection.execute("SELECT * FROM schema_migrations WHERE migration_id = ?", (MIGRATION_V24_TO_V25_ID,)).fetchone()
        if row is None or (row["from_version"] != SCHEMA_VERSION_V24 or row["to_version"] != SCHEMA_VERSION_V25
                           or row["fingerprint"] != MIGRATION_V24_TO_V25_FINGERPRINT):
            raise StorageOpenError("V2 data root has an untrusted v25 migration record")

    def _require_connection(self) -> sqlite3.Connection:
        if self._connection is None:
            raise StorageOpenError("V2 storage runtime is closed")
        return self._connection


def _existing_tables(connection: sqlite3.Connection) -> set[str]:
    rows = connection.execute(
        """
        SELECT name FROM sqlite_master
        WHERE type = 'table' AND name NOT LIKE 'sqlite_%'
        """
    ).fetchall()
    return {row["name"] for row in rows}


def _validate_table_shapes(
    connection: sqlite3.Connection,
    statements: tuple[str, ...],
    tables: frozenset[str],
    *,
    allow_extra: bool = False,
) -> None:
    # Let SQLite interpret its DDL so column checks cannot drift from the schema.
    expected = sqlite3.connect(":memory:")
    try:
        for statement in statements:
            expected.execute(statement)
        for table in sorted(tables):
            if table in ("model_call_failures", "inbound_no_replies"):
                actual_sql = connection.execute("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = ?",
                                                (table,)).fetchone()
                expected_sql = expected.execute("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = ?",
                                                (table,)).fetchone()
                if actual_sql is None or actual_sql[0] != expected_sql[0]:
                    raise StorageOpenError(f"V2 table constraint does not match: {table}")
            for pragma in ("table_info", "foreign_key_list"):
                query = f'PRAGMA {pragma}("{table}")'
                actual_rows = [tuple(row) for row in connection.execute(query)]
                expected_rows = [tuple(row) for row in expected.execute(query).fetchall()]
                if actual_rows == expected_rows:
                    continue
                # Newer additive releases may append a defaulted column.  Accept
                # that shape without weakening the strict check for the current
                # schema or allowing a changed/removed declared column.
                if (allow_extra and pragma == "table_info"
                        and len(actual_rows) > len(expected_rows)
                        and actual_rows[:len(expected_rows)] == expected_rows
                        and all(row[4] is not None or row[3] == 0 for row in actual_rows[len(expected_rows):])):
                    continue
                if (allow_extra and pragma == "foreign_key_list"
                        and all(row in actual_rows for row in expected_rows)):
                    continue
                raise StorageOpenError(f"V2 table structure does not match: {table}")
            # Runtime owners may add optimization indexes after the schema is
            # current (the native-conversation module indexes conversation_batches).
            # An extra index cannot corrupt the declared shape, so require every
            # declared index and tolerate additions; strict equality here made the
            # plugin unable to reopen a database it had just written.
            actual_indexes = _index_shapes(connection, table)
            missing = [shape for shape in _index_shapes(expected, table)
                       if shape not in actual_indexes]
            if missing:
                raise StorageOpenError(f"V2 table indexes do not match: {table}")
    finally:
        expected.close()


def _index_shapes(connection: sqlite3.Connection, table: str) -> list[tuple]:
    shapes = []
    for row in connection.execute(f'PRAGMA index_list("{table}")'):
        # The index name comes from SQLite metadata and is quoted as an identifier.
        quoted_name = row[1].replace('"', '""')
        columns = tuple(tuple(info) for info in connection.execute(f'PRAGMA index_xinfo("{quoted_name}")'))
        shapes.append((row[2], row[3], row[4], columns))
    return sorted(shapes)


_BROKEN_REFERENCE_ROW_LIMIT = 20000


def _store_path(connection: sqlite3.Connection) -> Path | None:
    for row in connection.execute("PRAGMA database_list"):
        if str(row[1]) == "main" and row[2]:
            return Path(str(row[2]))
    return None


def _quarantine_value(value: object) -> object:
    if isinstance(value, (bytes, bytearray, memoryview)):
        return {"__bytes_hex__": bytes(value).hex()}
    return value


def summarize_foreign_key_violations(
    violations: list[tuple] | tuple[tuple, ...],
    *,
    max_tables: int = 6,
    max_sample_rowids: int = 5,
) -> str:
    """Format a privacy-safe summary of PRAGMA foreign_key_check rows (table names, counts, rowids)."""
    grouped: dict[str, list[int | None]] = {}
    for row in violations:
        child = str(row[0])
        rowid = int(row[1]) if len(row) > 1 and row[1] is not None else None
        grouped.setdefault(child, []).append(rowid)
    parts: list[str] = []
    sorted_items = sorted(grouped.items(), key=lambda item: (-len(item[1]), item[0]))
    for table_name, rowids in sorted_items[:max_tables]:
        concrete = [rid for rid in rowids if rid is not None]
        if concrete:
            sample = ",".join(str(rid) for rid in concrete[:max_sample_rowids])
            suffix = ",..." if len(concrete) > max_sample_rowids else ""
            parts.append(f"{table_name}:{len(rowids)}(rowids={sample}{suffix})")
        else:
            parts.append(f"{table_name}:{len(rowids)}")
    if len(sorted_items) > max_tables:
        parts.append(f"+{len(sorted_items) - max_tables} more table(s)")
    return "; ".join(parts)


def _quarantine_broken_references(connection: sqlite3.Connection) -> int:
    """Drop child rows whose parent row disappeared, keeping a JSONL record.

    A dangling child row can never be reached again: every read path joins it to
    the parent that is gone.  Refusing to open the store over such rows keeps the
    whole companion offline until an operator removes them by hand, so the row is
    copied out first and then deleted in place.
    """
    removed: list[dict[str, object]] = []
    by_table: dict[str, int] = {}
    passes = 0
    while passes < 10:
        violations = list(connection.execute("PRAGMA foreign_key_check"))
        if not violations:
            break
        passes += 1
        for child, rowid, _parent, _foreign_key in violations:
            if rowid is None:
                continue
            if len(removed) >= _BROKEN_REFERENCE_ROW_LIMIT:
                raise StorageOpenError("V2 SQLite has too many broken references to quarantine")
            quoted = '"' + str(child).replace('"', '""') + '"'
            row = connection.execute(f"SELECT * FROM {quoted} WHERE rowid = ?", (rowid,)).fetchone()
            if row is None:
                continue
            table_name = str(child)
            by_table[table_name] = by_table.get(table_name, 0) + 1
            removed.append({
                "table": table_name,
                "rowid": int(rowid),
                "row": {key: _quarantine_value(row[key]) for key in row.keys()},
            })
            connection.execute(f"DELETE FROM {quoted} WHERE rowid = ?", (rowid,))
    if not removed:
        return 0

    quarantine: Path | None = None
    store = _store_path(connection)
    if store is not None:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        quarantine = store.with_name(f"{store.name}.fk-repair-{stamp}.jsonl")
        try:
            with quarantine.open("w", encoding="utf-8") as handle:
                for item in removed:
                    handle.write(json.dumps(item, ensure_ascii=False, default=str) + "\n")
        except OSError as error:
            logging.getLogger(__name__).warning(
                "V2 SQLite could not persist the foreign-key quarantine file: %s", error)
            quarantine = None
    table_summary = ", ".join(f"{name}:{count}" for name, count in sorted(by_table.items()))
    logging.getLogger(__name__).warning(
        "V2 SQLite quarantined %d orphaned row(s) while opening the store tables=%s%s",
        len(removed), table_summary, f" (rows saved to {quarantine})" if quarantine else "")
    return len(removed)


def _validate_foreign_keys(connection: sqlite3.Connection) -> int:
    if connection.execute("PRAGMA foreign_key_check").fetchone() is None:
        return 0
    # Orphaned child rows are unusable, yet a single one is enough to keep
    # upgrades or automatic backups failing. Quarantine them in place.
    quarantined = _quarantine_broken_references(connection)
    remaining = list(connection.execute("PRAGMA foreign_key_check"))
    if remaining:
        summary = summarize_foreign_key_violations(remaining)
        raise StorageOpenError(
            f"V2 SQLite contains broken references ({summary})"
            if summary
            else "V2 SQLite contains broken references"
        )
    return quarantined


def _validate_integrity(connection: sqlite3.Connection) -> None:
    if [tuple(row) for row in connection.execute("PRAGMA quick_check")] != [("ok",)]:
        raise StorageOpenError("V2 SQLite integrity check failed")
    _validate_foreign_keys(connection)


def _validate_data_root(value: Path) -> Path:
    root = value.resolve()
    if not root.name:
        raise StoragePathError("data_root must name a dedicated V2 directory")
    for ancestor in (root, *root.parents):
        if ancestor.name.casefold() not in LEGACY_PLUGIN_DIRECTORY_NAMES:
            continue
        relative = root.relative_to(ancestor).parts
        # The public plugin name is shared with 6.x. Its isolated upgrade child
        # and a fresh installation's profiles/runtime/installations must remain
        # usable after takeover. Old data itself, other legacy plugins and
        # arbitrary children stay read-only.
        if (ancestor.name.casefold() != "astrbot_plugin_private_companion" or not relative
                or relative[0].casefold() not in ("companion-7", "profiles", "runtime", "installations")):
            raise StoragePathError("V2 must not use a V1 plugin directory as its data root")
        if any((ancestor / marker).is_file() for marker in ("main.py", "pyproject.toml")):
            raise StoragePathError("V2 runtime must not be inside the plugin code directory")
        boundary = ancestor / relative[0]
        checked = (root, *(parent for parent in root.parents if parent.is_relative_to(boundary)))
        owned = any((ancestor / marker).is_file() for marker in (
            ".companion-v2-storage-owner.json", ".companion-v2-storage-location.json"))
        if relative[0].casefold() in ("profiles", "runtime", "installations") and not owned:
            checked = (*checked, ancestor)
        if any((folder / marker).exists() for folder in checked
               for marker in ("companions.json", "companions.db", ".storage-backend-state.json")):
            raise StoragePathError("V2 runtime must stay outside legacy user data")
    return root
