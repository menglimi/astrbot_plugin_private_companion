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
from threading import Event, Lock, get_ident
from typing import Callable, TypeVar


T = TypeVar("T")

_MISSING = object()
_MUTATE_SUFFIX = ":mutate"
_SINGLEFLIGHT_WAIT_SECONDS = 30.0


def mutate_table(table_name: str) -> str:
    """Return a mutation-only epoch key (tracks UPDATE/DELETE/REPLACE/DDL, ignores pure INSERT)."""
    return f"{table_name}{_MUTATE_SUFFIX}"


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
        self._inflight: dict[tuple[object, tuple[int, ...]], tuple[Event, int, list[object]]] = {}
        self._hits = 0
        self._misses = 0
        self._coalesced = 0

    @staticmethod
    def _data_version(connection) -> int | None:
        try:
            row = sqlite3.Connection.execute(connection, "PRAGMA data_version").fetchone()
        except sqlite3.Error:
            return None
        return int(row[0]) if row is not None else None

    def _effective_data_version(self) -> tuple[int, int] | None:
        """Return a lock-free ``(external_version, probe_delta)`` pair without ``runtime._lock``."""
        runtime = self._runtime
        if runtime._connection is None or runtime._write_depth > 0:
            return None
        seq1 = getattr(runtime, "_epoch_seq", 0)
        if seq1 & 1:
            return None
        state = getattr(runtime, "_published_epoch_state", None)
        probe_fn = getattr(runtime, "_probe_data_version", None)
        if state is None or not callable(probe_fn):
            return None
        probe_dv = probe_fn()
        if probe_dv is None:
            return None
        if getattr(runtime, "_epoch_seq", 0) != seq1 or runtime._write_depth > 0 or runtime._connection is None:
            return None
        probe_delta = 0 if probe_dv == state.expected_probe_dv else probe_dv
        return (state.external_version, probe_delta)

    def snapshot_data_version(self) -> tuple[int, int] | None:
        """Sample the lock-free effective data version before a reader opens its snapshot."""
        return self._effective_data_version()

    def epoch_token(self, tables: frozenset[str]) -> tuple[int, ...] | None:
        """Return an O(1) lock-free consistency token for *tables*, or ``None`` if uncacheable now.

        Never acquires ``runtime._lock``: reads the writer's seqlock, published
        immutable epoch metadata, and dedicated read-only probe ``PRAGMA data_version``
        so cache validation never contends with concurrent SQLite reads/writes.
        """
        runtime = self._runtime
        if runtime._connection is None or runtime._write_depth > 0:
            return None
        if runtime._write_owner_thread_id == get_ident():
            return None
        seq1 = getattr(runtime, "_epoch_seq", 0)
        if seq1 & 1:
            return None
        state = getattr(runtime, "_published_epoch_state", None)
        probe_fn = getattr(runtime, "_probe_data_version", None)
        if state is None or not callable(probe_fn):
            return None
        probe_dv = probe_fn()
        if probe_dv is None:
            return None
        probe_delta = 0 if probe_dv == state.expected_probe_dv else probe_dv
        effective_dv = (state.external_version, probe_delta)
        snapshot = runtime.current_read_snapshot()
        if snapshot is not None and (
            snapshot["snapshot_epoch"] != state.write_epoch
            or snapshot["snapshot_data_version"] != effective_dv
        ):
            return None
        epochs = runtime._table_write_epochs
        mut_epochs = getattr(runtime, "_table_mutation_epochs", None)
        table_sum = 0
        for table in tables:
            if table.endswith(_MUTATE_SUFFIX):
                base = table[:-len(_MUTATE_SUFFIX)]
                table_sum += (
                    mut_epochs.get(base, 0)
                    if mut_epochs is not None
                    else epochs.get(base, 0)
                )
            else:
                table_sum += epochs.get(table, 0)
        schema_epoch = runtime._schema_mutation_epoch
        rollback_epoch = runtime._transaction_rollback_epoch
        if (
            getattr(runtime, "_epoch_seq", 0) != seq1
            or runtime._write_depth > 0
            or runtime._connection is None
        ):
            return None
        return (
            effective_dv[0],
            effective_dv[1],
            table_sum,
            schema_epoch,
            rollback_epoch,
        )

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

    def get_or_load(
        self,
        key: object,
        tables: frozenset[str],
        loader: Callable[[], T],
        *,
        singleflight: bool = False,
    ) -> T:
        """Return the cached value for *key* if *tables* are unchanged, else load and store."""
        hit, value, token = self.peek(key, tables)
        if hit:
            return value  # type: ignore[return-value]
        if not singleflight or token is None or self._runtime.current_read_snapshot() is not None:
            loaded = loader()
            self.store(key, tables, token, loaded)
            return loaded
        flight_key = (key, token)
        caller_tid = get_ident()
        flight: tuple[Event, int, list[object]] | None = None
        is_leader = False
        with self._lock:
            cached = self._entries.get(key)
            if cached is not None and cached[0] == token:
                self._entries.move_to_end(key)
                self._hits += 1
                return cached[1]  # type: ignore[return-value]
            existing = self._inflight.get(flight_key)
            if existing is not None and existing[1] != caller_tid:
                flight = existing
            elif existing is None:
                flight = (Event(), caller_tid, [])
                self._inflight[flight_key] = flight
                is_leader = True
        if not is_leader:
            if flight is not None:
                flight[0].wait(timeout=_SINGLEFLIGHT_WAIT_SECONDS)
                outcome = flight[2]
                if len(outcome) == 2 and outcome[0] is True and self.epoch_token(tables) == token:
                    with self._lock:
                        self._coalesced += 1
                    return outcome[1]  # type: ignore[return-value]
            loaded = loader()
            self.store(key, tables, token, loaded)
            return loaded
        assert flight is not None
        try:
            loaded = loader()
            self.store(key, tables, token, loaded)
            flight[2].extend((True, loaded))
            return loaded
        finally:
            with self._lock:
                if self._inflight.get(flight_key) is flight:
                    del self._inflight[flight_key]
            flight[0].set()

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()

    def stats(self) -> dict[str, int]:
        with self._lock:
            return {
                "size": len(self._entries),
                "hits": self._hits,
                "misses": self._misses,
                "coalesced": self._coalesced,
            }


def cached_read(
    runtime,
    key: object,
    tables: frozenset[str],
    loader: Callable[[], T],
    *,
    singleflight: bool = False,
) -> T:
    """Read through *runtime*'s revision cache when it owns one, else invoke *loader*.

    Only values returned normally are cached; a loader raising ``_TransientReadError``
    (or anything else) leaves the cache untouched.
    """
    cache = getattr(runtime, "_read_cache", None)
    if not isinstance(cache, RevisionReadCache):
        return loader()
    return cache.get_or_load(key, tables, loader, singleflight=singleflight)


def cached_dual_read(
    runtime,
    key: object,
    main_tables: frozenset[str],
    loader: Callable[[], T],
    *,
    config_tables: frozenset[str] | None = None,
    singleflight: bool = False,
) -> T:
    """Read through *runtime*'s revision cache while incorporating configuration-store epochs.

    Used by management status views (life/state/growth) that read both main-DB
    domain tables and the separate configuration SQLite database.  Any mutation
    to *main_tables* or *config_tables* invalidates the cached entry immediately.
    """
    eff_config_tables = CONFIGURATION_STORE_TABLES if config_tables is None else config_tables
    cache = getattr(runtime, "_read_cache", None)
    if not isinstance(cache, RevisionReadCache):
        return loader()
    config_store = getattr(runtime, "configuration_store", None)
    if config_store is None:
        config_store = getattr(runtime, "_configuration_store", None)
    if config_store is None or config_store is runtime:
        return cache.get_or_load(key, main_tables | eff_config_tables, loader, singleflight=singleflight)
    cfg_cache = getattr(config_store, "_read_cache", None)
    if not isinstance(cfg_cache, RevisionReadCache):
        return loader()
    cfg_token = cfg_cache.epoch_token(eff_config_tables)
    if cfg_token is None:
        return loader()
    composite_key = (key, cfg_token)
    if singleflight:
        hit, value, main_token = cache.peek(composite_key, main_tables)
        if hit:
            return value  # type: ignore[return-value]
        if main_token is not None and runtime.current_read_snapshot() is None:
            def _dual_load() -> T:
                loaded = loader()
                if cfg_cache.epoch_token(eff_config_tables) != cfg_token:
                    # Bypass caching if configuration changed concurrently while loading.
                    raise _UncacheableDualResult(loaded)
                return loaded

            try:
                return cache.get_or_load(composite_key, main_tables, _dual_load, singleflight=True)
            except _UncacheableDualResult as carrier:
                return carrier.value  # type: ignore[return-value]
    hit, value, main_token = cache.peek(composite_key, main_tables)
    if hit:
        return value  # type: ignore[return-value]
    loaded = loader()
    if cfg_cache.epoch_token(eff_config_tables) == cfg_token:
        cache.store(composite_key, main_tables, main_token, loaded)
    return loaded


class _UncacheableDualResult(Exception):
    """Internal carrier returning a freshly loaded value without caching across config drift."""

    __slots__ = ("value",)

    def __init__(self, value: object) -> None:
        self.value = value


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
