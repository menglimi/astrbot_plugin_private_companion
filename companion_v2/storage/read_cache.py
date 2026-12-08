"""Process-local, write-epoch-keyed read cache owned by one ``StorageRuntime``.

Hot tick paths repeatedly resolve the same immutable or rarely-changing metadata
(conversation routes, persona bindings, identity bindings/grants, access tiers,
sparse configuration layers, account-link documents, role body-clock records,
latest native turn scope, and proactive rhythm bounds) through freshly
instantiated helper objects.

Rather than relying on TTLs that can serve stale reads after a mutation, every
entry is validated against the runtime's exact per-table write epochs tracked by
``_WriteTrackedConnection`` plus its schema-mutation and rollback epochs.  Reads
occurring inside an active write transaction or a WAL snapshot that has fallen
behind the writer bypass the shared cache.
"""

from __future__ import annotations

from collections import OrderedDict
import sqlite3
from threading import Lock, get_ident
from typing import Callable, TypeVar


T = TypeVar("T")

_MISSING = object()


class _TransientReadError(RuntimeError):
    """A read failed transiently; its result must never enter the revision cache.

    ``RevisionReadCache.get_or_load`` only stores values returned normally, so a
    loader that raises this sentinel leaves the cache untouched and the next read
    observes fresh state. Callers catch it to preserve their fail-open contract.
    """


def is_missing_schema_error(error: BaseException) -> bool:
    """Whether *error* only reports absent optional schema (safe to skip silently)."""
    message = str(error).lower()
    return "no such table" in message or "no such column" in message


def transient_read_error(error: BaseException) -> _TransientReadError | None:
    """Translate a transient storage failure into the cache-poisoning sentinel.

    Missing schema is not transient: callers keep skipping it. Busy or locked
    readers and unopenable storage are transient and must not be cached.
    """
    from companion_v2.storage.runtime import StorageOpenError

    if isinstance(error, StorageOpenError):
        return _TransientReadError(str(error))
    if isinstance(error, sqlite3.OperationalError) and not is_missing_schema_error(error):
        return _TransientReadError(str(error))
    return None


class RevisionReadCache:
    """Bounded LRU cache keyed by ``(namespace_key, table_epoch_token)``."""

    DEFAULT_MAX_ENTRIES = 1024

    def __init__(self, runtime, *, max_entries: int = DEFAULT_MAX_ENTRIES) -> None:
        self._runtime = runtime
        self._max_entries = max(64, int(max_entries))
        self._lock = Lock()
        self._entries: OrderedDict[object, tuple[tuple[int, ...], object]] = OrderedDict()
        self._hits = 0
        self._misses = 0

    @staticmethod
    def _data_version(connection) -> int | None:
        try:
            row = sqlite3.Connection.execute(connection, "PRAGMA data_version").fetchone()
        except sqlite3.Error:
            return None
        return int(row[0]) if row is not None else None

    def snapshot_data_version(self) -> int | None:
        """Sample the writer's data version before a reader opens its snapshot."""
        runtime = self._runtime
        if not runtime._lock.acquire(blocking=False):
            return None
        try:
            connection = runtime._connection
            if connection is not None and not connection.in_transaction:
                return self._data_version(connection)
            return None
        finally:
            runtime._lock.release()

    def epoch_token(self, tables: frozenset[str]) -> tuple[int, ...] | None:
        """Return an O(1) consistency token for *tables*, or ``None`` if uncacheable now."""
        runtime = self._runtime
        if runtime._connection is None or runtime._write_depth > 0:
            return None
        if runtime._write_owner_thread_id == get_ident():
            return None
        snapshot = runtime.current_read_snapshot()
        if not runtime._lock.acquire(blocking=False):
            return None
        try:
            connection = runtime._connection
            if connection is None or runtime._write_depth > 0 or connection.in_transaction:
                return None
            data_version = self._data_version(connection)
            if data_version is None:
                return None
            if snapshot is not None and (
                snapshot["snapshot_epoch"] != runtime._write_epoch
                or snapshot["snapshot_data_version"] != data_version
            ):
                return None
            epochs = runtime._table_write_epochs
            table_sum = sum(epochs.get(table, 0) for table in tables)
            return (
                data_version,
                table_sum,
                runtime._schema_mutation_epoch,
                runtime._transaction_rollback_epoch,
            )
        finally:
            runtime._lock.release()

    def peek(self, key: object, tables: frozenset[str]):
        """Return ``(hit, value, token)`` without invoking a loader."""
        token = self.epoch_token(tables)
        if token is None:
            return False, None, None
        with self._lock:
            cached = self._entries.get(key)
            if cached is not None and cached[0] == token:
                self._entries.move_to_end(key)
                self._hits += 1
                return True, cached[1], token
            self._misses += 1
        return False, None, token

    def store(self, key: object, tables: frozenset[str], token: tuple[int, ...] | None, value: object) -> None:
        """Store *value* only when the table epoch remained unchanged during loading."""
        if token is None:
            return
        if self.epoch_token(tables) != token:
            return
        with self._lock:
            if key in self._entries:
                del self._entries[key]
            elif len(self._entries) >= self._max_entries:
                self._entries.popitem(last=False)
            self._entries[key] = (token, value)

    def get_or_load(self, key: object, tables: frozenset[str], loader: Callable[[], T]) -> T:
        """Return the cached value for *key* if *tables* are unchanged, else load and store."""
        hit, value, token = self.peek(key, tables)
        if hit:
            return value  # type: ignore[return-value]
        loaded = loader()
        self.store(key, tables, token, loaded)
        return loaded

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()

    def stats(self) -> dict[str, int]:
        with self._lock:
            return {
                "size": len(self._entries),
                "hits": self._hits,
                "misses": self._misses,
            }


def cached_read(runtime, key: object, tables: frozenset[str], loader: Callable[[], T]) -> T:
    """Read through *runtime*'s revision cache when it owns one, else invoke *loader*.

    Only values returned normally are cached; a loader raising ``_TransientReadError``
    (or anything else) leaves the cache untouched.
    """
    cache = getattr(runtime, "_read_cache", None)
    if not isinstance(cache, RevisionReadCache):
        return loader()
    return cache.get_or_load(key, tables, loader)


# Main-DB tables affecting tool catalogs, capability admission, and access tiers.
# Deliberately excludes high-frequency ``runtime_metadata`` so routine heartbeats,
# debounce bookkeeping, and group observation writes never bust steady-state caches.
CAPABILITY_AND_IDENTITY_TABLES: frozenset[str] = frozenset({
    "capability_descriptors",
    "capability_installations",
    "capability_role_selections",
    "capability_authorizations",
    "capability_settings",
    "identity_policy_metadata",
    "identity_bindings",
    "identity_grants",
    "role_bindings",
    "object_policy_metadata",
    "subject_access_tiers",
    "access_objects",
    "object_access_shares",
    "conversation_routes",
})

# Configuration-store tables governing role/window switches (calendar, image,
# relay, reminder voice, group sensitive tools). Tracked on ``runtime.configuration_store``
# because settings live in a separate SQLite database from the main runtime.
CONFIGURATION_STORE_TABLES: frozenset[str] = frozenset({
    "configuration_values",
    "configuration_targets",
})


def capability_config_epoch_token(runtime) -> tuple[object, ...] | None:
    """Return a dual-DB consistency token covering capability/identity and config tables.

    Uses ``RevisionReadCache.epoch_token`` on both the main runtime and its
    attached ``configuration_store`` so setting changes in the dedicated
    configuration DB immediately invalidate tool-catalog and access caches while
    high-frequency main-DB writes (observations, inbox, ``runtime_metadata``)
    preserve steady-state cache hits.  Returns ``None`` inside active write
    transactions or lagged WAL snapshots (fail-open).
    """
    if runtime is None:
        return None
    read_cache = getattr(runtime, "_read_cache", None)
    epoch_fn = getattr(read_cache, "epoch_token", None)
    if callable(epoch_fn):
        main_token = epoch_fn(CAPABILITY_AND_IDENTITY_TABLES)
        if main_token is None:
            return None
        config_store = getattr(runtime, "configuration_store", None)
        if config_store is None:
            config_store = getattr(runtime, "_configuration_store", None)
        cfg_cache = getattr(config_store, "_read_cache", None) if config_store is not None else None
        cfg_epoch_fn = getattr(cfg_cache, "epoch_token", None)
        if callable(cfg_epoch_fn):
            cfg_token = cfg_epoch_fn(CONFIGURATION_STORE_TABLES)
            if cfg_token is None:
                return None
        else:
            cfg_token = ()
        return ("rev", main_token, cfg_token)
    # Fallback strictly for lightweight unit-test stubs without a RevisionReadCache.
    write_epoch = getattr(runtime, "_write_epoch", None)
    if type(write_epoch) is int:
        return ("legacy", write_epoch)
    return None
