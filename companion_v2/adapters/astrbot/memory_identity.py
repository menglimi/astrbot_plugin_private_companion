"""Single source of truth for AstrBot runtime external-memory identity resolution.

All AstrBot-specific platform probing, ``runtime_metadata`` persistence
(``runtime_self_id`` + ``adapter_platform_name``), and scope-divergent platform
handling live in this thin host adapter module, projecting onto the pure-domain
:class:`~companion_v2.capabilities.memory_identity.CanonicalMemoryIdentity`.

Design invariants:
- **Live probe first**: when a platform instance is online, live adapter identity
  takes precedence over cached/persisted state, invalidates stale runtime IDs on
  adapter-type changes, and enforces strict fail-closed isolation for
  ``wechat_native``.
- **Read getters never write SQLite**: ``bridge_adapter_platform_name``,
  ``bridge_runtime_self_id``, and ``resolve_astrbot_*`` only update in-memory
  caches (protected by a per-bridge ``threading.RLock``) and queue pending writes
  for explicit off-loop persistence via :func:`flush_bridge_identity_persistence`
  or :func:`remember_bridge_runtime_self_id`.
- **Epoch-validated read caching**: direct ``StorageRuntime`` reads go through
  :func:`~companion_v2.storage.read_cache.cached_read` with store deduplication
  so misses never issue duplicate queries.
"""

from __future__ import annotations

from collections.abc import Mapping
import json
import threading

from companion_v2.capabilities.memory_identity import (
    CanonicalMemoryIdentity,
    MemoryIdentityResolver,
    clean_concrete_runtime_self_id,
    clean_identity_id,
    clean_runtime_self_id,
    is_v2_derived_bot_id,
    normalize_identity_scope_kind,
    resolve_canonical_memory_identity,
)
from companion_v2.capabilities.memory_push import PUSH_PERSONA_LIFE
from companion_v2.execution.models import digest, encode
from companion_v2.storage.read_cache import cached_read


RUNTIME_SELF_ID_METADATA_PREFIX = "host.runtime_self_id.v1:"
ADAPTER_PLATFORM_NAME_METADATA_PREFIX = "host.adapter_platform_name.v1:"
SCOPE_DIVERGENT_SELF_ID_PLATFORMS = frozenset({"qq_official", "qq_official_webhook"})
FAIL_CLOSED_LIVE_SELF_ID_PLATFORMS = frozenset({"wechat_native"})
_RUNTIME_METADATA_TABLES: frozenset[str] = frozenset({"runtime_metadata"})
_BRIDGE_LOCK_INIT = threading.Lock()
_ALL_RUNTIME_SCOPE_KINDS: tuple[str, ...] = ("", "private", "group")


def is_scope_divergent_platform(platform_name: str) -> bool:
    """Return True when private and group scopes emit different native bot self_ids."""

    return str(platform_name or "").strip().casefold() in SCOPE_DIVERGENT_SELF_ID_PLATFORMS


def is_fail_closed_live_platform(platform_name: str) -> bool:
    """Return True when an online adapter must never fall back to stale cached/persisted self_id."""

    return str(platform_name or "").strip().casefold() in FAIL_CLOSED_LIVE_SELF_ID_PLATFORMS


def event_runtime_scope_kind(event) -> str:
    """Extract normalized ``'private'``, ``'group'``, or ``''`` from a live AstrBot event."""

    message = getattr(event, "message_obj", None)
    session = getattr(event, "session", None)
    for raw in (
        getattr(getattr(message, "type", None), "value", getattr(message, "type", None)),
        getattr(getattr(session, "message_type", None), "value", getattr(session, "message_type", None)),
    ):
        normalized = normalize_identity_scope_kind(raw)
        if normalized:
            return normalized
    if getattr(message, "group_id", None):
        return "group"
    return ""


def event_runtime_self_id(event) -> str:
    """Extract a clean concrete adapter runtime self_id from a live AstrBot event."""

    getter = getattr(event, "get_self_id", None)
    if callable(getter):
        try:
            cleaned = clean_concrete_runtime_self_id(getter())
            if cleaned:
                return cleaned
        except Exception:
            pass
    message = getattr(event, "message_obj", None)
    return clean_concrete_runtime_self_id(getattr(message, "self_id", None))


def event_adapter_platform_name(event) -> str:
    """Extract a clean adapter platform name (e.g. ``'qq_official'``, ``'telegram'``) from an event."""

    meta = getattr(event, "platform_meta", None)
    return clean_identity_id(getattr(meta, "name", None), limit=80)


def runtime_self_id_storage_key(platform_id: str, account_id: str, scope_kind: str = "") -> str:
    """Build the persistent ``runtime_metadata`` key for one ``(platform_id, account_id, scope_kind)``."""

    kind = normalize_identity_scope_kind(scope_kind)
    if kind:
        return RUNTIME_SELF_ID_METADATA_PREFIX + digest([str(platform_id), str(account_id), kind])
    return RUNTIME_SELF_ID_METADATA_PREFIX + digest([str(platform_id), str(account_id)])


def adapter_platform_name_storage_key(platform_id: str) -> str:
    """Build the persistent ``runtime_metadata`` key for one platform instance's adapter name."""

    return ADAPTER_PLATFORM_NAME_METADATA_PREFIX + digest([str(platform_id)])


def probe_platform_adapter_name(platform) -> str:
    """Best-effort read-only probe of a live AstrBot platform adapter's ``meta().name``."""

    if platform is None:
        return ""
    try:
        meta = platform.meta()
    except Exception:
        return ""
    return clean_identity_id(getattr(meta, "name", None), limit=80)


def static_platform_runtime_self_id(adapter_platform_name: str, *, scope_kind: str = "") -> str:
    """Deterministic native self_id rules for adapters whose self_id does not require a live socket."""

    meta_name = str(adapter_platform_name or "").strip().casefold()
    kind = normalize_identity_scope_kind(scope_kind)
    if meta_name == "webchat":
        return "webchat"
    if meta_name in SCOPE_DIVERGENT_SELF_ID_PLATFORMS:
        return "unknown_selfid" if kind == "private" else ""
    return ""


def probe_platform_dynamic_runtime_self_id(platform, *, scope_kind: str = "") -> str:
    """Probe a live AstrBot platform adapter's dynamic runtime self_id without static fallbacks."""

    if platform is None:
        return ""
    try:
        meta = platform.meta()
    except Exception:
        meta = None
    meta_name = str(getattr(meta, "name", "") or "").strip().casefold()
    meta_id = str(getattr(meta, "id", "") or "").strip()
    if meta_name == "telegram":
        client = getattr(platform, "client", None)
        if client is None and callable(getattr(platform, "get_client", None)):
            try:
                client = platform.get_client()
            except Exception:
                client = None
        return clean_concrete_runtime_self_id(
            getattr(client, "username", None)
            or getattr(getattr(client, "bot", None), "username", None)
            or getattr(getattr(getattr(platform, "application", None), "bot", None), "username", None)
        )
    if meta_name == "discord":
        client = getattr(platform, "client", None)
        return clean_concrete_runtime_self_id(
            getattr(platform, "bot_self_id", None)
            or getattr(getattr(client, "user", None), "id", None)
        )
    if meta_name in {"slack", "mattermost", "wechat_native"}:
        return clean_concrete_runtime_self_id(getattr(platform, "bot_self_id", None))
    if meta_name == "lark":
        return clean_concrete_runtime_self_id(
            getattr(platform, "bot_open_id", None)
            or getattr(platform, "bot_name", None)
        )
    if meta_name == "kook":
        client = getattr(platform, "client", None)
        return clean_concrete_runtime_self_id(getattr(client, "bot_id", None))
    if meta_name == "wecom":
        return clean_concrete_runtime_self_id(getattr(platform, "agent_id", None))
    if meta_name == "wecom_ai_bot":
        return clean_concrete_runtime_self_id(getattr(platform, "bot_name", None))
    if meta_name == "dingtalk":
        return clean_concrete_runtime_self_id(getattr(platform, "client_id", None))
    if meta_name == "line":
        return clean_concrete_runtime_self_id(getattr(platform, "destination", None) or meta_id)
    if meta_name == "weixin_oc":
        return clean_concrete_runtime_self_id(meta_id)
    if meta_name == "webchat" or meta_name in SCOPE_DIVERGENT_SELF_ID_PLATFORMS:
        return ""
    return clean_concrete_runtime_self_id(getattr(platform, "bot_self_id", None))


def probe_platform_runtime_self_id(platform, *, scope_kind: str = "") -> str:
    """Best-effort read-only probe of a live AstrBot platform adapter's native self_id."""

    if platform is None:
        return ""
    dynamic = probe_platform_dynamic_runtime_self_id(platform, scope_kind=scope_kind)
    if dynamic:
        return dynamic
    meta_name = probe_platform_adapter_name(platform)
    return static_platform_runtime_self_id(meta_name, scope_kind=scope_kind)


def _store_runtime(store):
    if store is None:
        return None
    if callable(getattr(store, "read_one", None)):
        return store
    backing = getattr(store, "runtime", None)
    if backing is not None and callable(getattr(backing, "read_one", None)):
        return backing
    return None


def _store_metadata_epoch(store):
    runtime = _store_runtime(store)
    if runtime is None:
        return None
    read_cache = getattr(runtime, "_read_cache", None)
    epoch_fn = getattr(read_cache, "epoch_token", None)
    if callable(epoch_fn):
        try:
            return epoch_fn(_RUNTIME_METADATA_TABLES)
        except Exception:
            return None
    return None


def _dedupe_stores(*stores, exclude=()) -> tuple:
    seen_objs: set[int] = set()
    seen_runtimes: set[int] = set()
    for excluded in exclude:
        if excluded is None:
            continue
        seen_objs.add(id(excluded))
        backing = _store_runtime(excluded)
        if backing is not None:
            seen_runtimes.add(id(backing))
    result: list = []
    for store in stores:
        if store is None:
            continue
        oid = id(store)
        if oid in seen_objs:
            continue
        backing = _store_runtime(store)
        if backing is not None:
            rid = id(backing)
            if rid in seen_runtimes:
                continue
            seen_runtimes.add(rid)
        seen_objs.add(oid)
        result.append(store)
    return tuple(result)


_READ_ERROR = object()


def is_main_thread_sync_sqlite_guard_error(exc: BaseException) -> bool:
    """Return True when *exc* was raised by ``guard_main_thread_sync_sqlite('raise')``."""

    if not isinstance(exc, RuntimeError):
        return False
    message = str(exc)
    return "Synchronous SQLite '" in message and "event loop is running" in message


def _read_persisted_metadata_checked(store, key: str):
    """Read one JSON-decoded metadata value, returning ``_READ_ERROR`` on transient failures.

    Main-thread synchronous SQLite guard errors always propagate so they can never
    be conflated with missing rows or cached in ``_identity_miss_cache``.
    """

    if store is None or not key:
        return None
    reader = getattr(store, "read", None)
    if callable(reader):
        try:
            return reader(key)
        except Exception as exc:
            if is_main_thread_sync_sqlite_guard_error(exc):
                raise
            return _READ_ERROR
    read_one = getattr(store, "read_one", None)
    if callable(read_one):
        def _load():
            row = read_one("SELECT value FROM runtime_metadata WHERE key = ?", (key,))
            if row is None:
                return None
            raw_val = row["value"] if isinstance(row, Mapping) or hasattr(row, "keys") else row[0]
            if isinstance(raw_val, str):
                try:
                    return json.loads(raw_val)
                except ValueError:
                    return raw_val
            return raw_val

        try:
            return cached_read(
                store,
                ("memory_identity.runtime_metadata", key),
                _RUNTIME_METADATA_TABLES,
                _load,
            )
        except Exception as exc:
            if is_main_thread_sync_sqlite_guard_error(exc):
                raise
            return _READ_ERROR
    return None


def read_persisted_metadata(store, key: str):
    """Read one JSON-decoded value from an authority store or epoch-cached ``StorageRuntime``."""

    raw = _read_persisted_metadata_checked(store, key)
    return None if raw is _READ_ERROR else raw


def write_persisted_metadata(store, key: str, value) -> bool:
    """Persist one value into either an authority store or a ``StorageRuntime``."""

    if store is None or not key:
        return False
    writer = getattr(store, "write", None)
    if callable(writer):
        try:
            writer(key, value)
            return True
        except Exception as exc:
            if is_main_thread_sync_sqlite_guard_error(exc):
                raise
            return False
    tx = getattr(store, "transaction", None)
    if callable(tx):
        try:
            with tx() as connection:
                connection.execute(
                    "INSERT INTO runtime_metadata(key, value) VALUES (?, ?) "
                    "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                    (key, encode(value)),
                )
            return True
        except Exception as exc:
            if is_main_thread_sync_sqlite_guard_error(exc):
                raise
            return False
    return False


def _apply_persisted_identity_batch(
    store,
    *,
    delete_keys: tuple[str, ...] = (),
    writes: tuple[tuple[str, object], ...] = (),
) -> bool:
    """Atomically invalidate stale keys and persist updated identity rows in one transaction."""

    if store is None or (not delete_keys and not writes):
        return False
    tx_owner = store if callable(getattr(store, "transaction", None)) else _store_runtime(store)
    tx = getattr(tx_owner, "transaction", None) if tx_owner is not None else None
    if callable(tx):
        try:
            with tx() as connection:
                for key in delete_keys:
                    connection.execute("DELETE FROM runtime_metadata WHERE key = ?", (key,))
                for key, value in writes:
                    connection.execute(
                        "INSERT INTO runtime_metadata(key, value) VALUES (?, ?) "
                        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                        (key, encode(value)),
                    )
            return True
        except Exception as exc:
            if is_main_thread_sync_sqlite_guard_error(exc):
                raise
            return False
    # Fallback for lightweight authority stubs (e.g. dict-backed test authorities).
    ok = True
    deleter = getattr(store, "delete", None)
    for key in delete_keys:
        if callable(deleter):
            try:
                deleter(key)
            except Exception as exc:
                if is_main_thread_sync_sqlite_guard_error(exc):
                    raise
                ok = False
        elif read_persisted_metadata(store, key) is not None:
            if not write_persisted_metadata(store, key, ""):
                ok = False
    for key, value in writes:
        if not write_persisted_metadata(store, key, value):
            ok = False
    return ok


def _extract_stored_runtime_self_id(raw_value) -> str:
    if isinstance(raw_value, Mapping):
        return clean_concrete_runtime_self_id(raw_value.get("self_id") or raw_value.get("runtime_self_id"))
    return clean_concrete_runtime_self_id(raw_value)


def _extract_stored_platform_name(raw_value) -> str:
    if isinstance(raw_value, Mapping):
        return clean_identity_id(
            raw_value.get("platform_name") or raw_value.get("adapter_platform_name"),
            limit=80,
        )
    return clean_identity_id(raw_value, limit=80)


def _read_persisted_runtime_self_id_checked(
    store, platform_id: str, account_id: str, scope_kind: str = ""
) -> tuple[str, bool]:
    raw = _read_persisted_metadata_checked(
        store, runtime_self_id_storage_key(platform_id, account_id, scope_kind)
    )
    if raw is _READ_ERROR:
        return "", False
    return _extract_stored_runtime_self_id(raw), True


def _read_persisted_adapter_platform_name_checked(store, platform_id: str) -> tuple[str, bool]:
    if not platform_id:
        return "", True
    raw = _read_persisted_metadata_checked(store, adapter_platform_name_storage_key(platform_id))
    if raw is _READ_ERROR:
        return "", False
    return _extract_stored_platform_name(raw), True


def read_persisted_runtime_self_id(store, platform_id: str, account_id: str, scope_kind: str = "") -> str:
    """Read a persisted runtime self_id (supporting plain string and dict formats)."""

    value, _ = _read_persisted_runtime_self_id_checked(store, platform_id, account_id, scope_kind)
    return value


def read_persisted_adapter_platform_name(store, platform_id: str) -> str:
    """Read a persisted adapter platform name for one configured platform instance ID."""

    value, _ = _read_persisted_adapter_platform_name_checked(store, platform_id)
    return value


def _get_live_platform_inst(platform_id: str, *, native_context=None, bridge=None):
    if not platform_id:
        return None
    for candidate_ctx in (native_context, getattr(bridge, "context", None)):
        getter = getattr(candidate_ctx, "get_platform_inst", None)
        if callable(getter):
            try:
                inst = getter(platform_id)
                if inst is not None:
                    return inst
            except Exception:
                continue
    return None


def _bridge_lock(bridge) -> threading.RLock:
    lock = getattr(bridge, "_identity_lock", None)
    if lock is not None:
        return lock
    with _BRIDGE_LOCK_INIT:
        lock = getattr(bridge, "_identity_lock", None)
        if lock is None:
            lock = threading.RLock()
            try:
                bridge._identity_lock = lock
            except Exception:
                return lock
        return lock


def _bridge_flush_lock(bridge) -> threading.Lock:
    """Dedicated per-bridge flush lock so worker flushes commit in order without blocking readers."""

    lock = getattr(bridge, "_identity_flush_lock", None)
    if lock is not None:
        return lock
    with _BRIDGE_LOCK_INIT:
        lock = getattr(bridge, "_identity_flush_lock", None)
        if lock is None:
            lock = threading.Lock()
            try:
                bridge._identity_flush_lock = lock
            except Exception:
                return lock
        return lock


def _bridge_store(bridge, store=None):
    if store is not None:
        return store
    if bridge is None:
        return None
    authority = getattr(bridge, "authority", None)
    if authority is not None:
        return authority
    return getattr(bridge, "_identity_runtime", None)


def _ensure_bridge_dict(bridge, attr: str) -> dict:
    value = getattr(bridge, attr, None)
    if not isinstance(value, dict):
        value = {}
        try:
            setattr(bridge, attr, value)
        except Exception:
            pass
    return value


def _ensure_bridge_set(bridge, attr: str) -> set:
    value = getattr(bridge, attr, None)
    if not isinstance(value, set):
        value = set()
        try:
            setattr(bridge, attr, value)
        except Exception:
            pass
    return value


def _is_miss_cached(bridge, miss_key: tuple, store) -> bool:
    epoch = _store_metadata_epoch(store)
    if epoch is None:
        return False
    misses = getattr(bridge, "_identity_miss_cache", None)
    if not isinstance(misses, dict):
        return False
    return misses.get(miss_key) == (id(store), epoch)


def _record_miss(bridge, miss_key: tuple, store) -> None:
    epoch = _store_metadata_epoch(store)
    if epoch is None:
        return
    misses = _ensure_bridge_dict(bridge, "_identity_miss_cache")
    misses[miss_key] = (id(store), epoch)


def _clear_miss(bridge, miss_key: tuple) -> None:
    misses = getattr(bridge, "_identity_miss_cache", None)
    if isinstance(misses, dict):
        misses.pop(miss_key, None)


def _clear_pid_misses(bridge, pid: str) -> None:
    misses = getattr(bridge, "_identity_miss_cache", None)
    if not isinstance(misses, dict):
        return
    stale = [key for key in misses if len(key) >= 2 and key[1] == pid]
    for key in stale:
        misses.pop(key, None)


def _mark_bridge_persisted_runtime_stale_locked(
    bridge,
    pid: str,
    *,
    aid: str = "",
    extra_accounts: tuple[str, ...] = (),
) -> None:
    """Mark persisted runtime_self_id rows stale for ``pid`` without wiping fresh memory cache."""

    known_accounts: set[str] = {pid}
    if aid:
        known_accounts.add(aid)
    for account in extra_accounts:
        if account:
            known_accounts.add(account)
    for attr in ("_runtime_self_ids", "_persisted_runtime_self_ids", "_pending_runtime_self_ids"):
        mapping = getattr(bridge, attr, None)
        if not isinstance(mapping, dict):
            continue
        for key in mapping:
            if (
                isinstance(key, tuple)
                and len(key) >= 2
                and key[0] == pid
                and isinstance(key[1], str)
                and key[1]
            ):
                known_accounts.add(key[1])
    check_accounts = getattr(bridge, "_pending_adapter_check_accounts", None)
    if isinstance(check_accounts, dict):
        queued = check_accounts.get(pid)
        if isinstance(queued, set):
            known_accounts.update(account for account in queued if isinstance(account, str) and account)
    stale_pids = _ensure_bridge_set(bridge, "_stale_persisted_runtime_pids")
    stale_pids.add(pid)
    invalidations = _ensure_bridge_dict(bridge, "_pending_runtime_invalidations")
    bucket = invalidations.get(pid)
    if not isinstance(bucket, set):
        bucket = set()
        invalidations[pid] = bucket
    bucket.update(known_accounts)


def _evict_bridge_runtime_cache_for_pid_locked(
    bridge,
    pid: str,
    *,
    mark_stale: bool = False,
    aid: str = "",
) -> None:
    """Evict all in-memory runtime_self_id caches for ``pid`` (caller holds ``_bridge_lock``)."""

    known_accounts: set[str] = {pid}
    if aid:
        known_accounts.add(aid)
    for attr in ("_runtime_self_ids", "_persisted_runtime_self_ids", "_pending_runtime_self_ids"):
        mapping = getattr(bridge, attr, None)
        if not isinstance(mapping, dict):
            continue
        stale_keys = [key for key in mapping if isinstance(key, tuple) and key and key[0] == pid]
        for key in stale_keys:
            if len(key) >= 2 and isinstance(key[1], str) and key[1]:
                known_accounts.add(key[1])
            mapping.pop(key, None)
    _clear_pid_misses(bridge, pid)
    if mark_stale:
        _mark_bridge_persisted_runtime_stale_locked(
            bridge,
            pid,
            aid=aid,
            extra_accounts=tuple(known_accounts),
        )


def _is_bridge_persisted_runtime_stale(bridge, pid: str) -> bool:
    if bridge is None or not pid:
        return False
    with _bridge_lock(bridge):
        stale = getattr(bridge, "_stale_persisted_runtime_pids", None)
        return isinstance(stale, set) and pid in stale


def _record_deferred_adapter_store_check_locked(bridge, pid: str, aid: str = "") -> None:
    _ensure_bridge_set(bridge, "_unverified_persisted_adapter_pids").add(pid)
    if aid:
        check_accounts = _ensure_bridge_dict(bridge, "_pending_adapter_check_accounts")
        bucket = check_accounts.get(pid)
        if not isinstance(bucket, set):
            bucket = set()
            check_accounts[pid] = bucket
        bucket.add(aid)


def _reconcile_unverified_persisted_adapter(bridge, pid: str, target_store, *, aid: str = "") -> bool:
    """Run a deferred persisted-adapter verification before trusting persisted ``runtime_self_id``.

    Returns True when persisted ``runtime_self_id`` rows for ``pid`` must be treated as stale.
    """

    if bridge is None or not pid or target_store is None:
        return _is_bridge_persisted_runtime_stale(bridge, pid)
    with _bridge_lock(bridge):
        unverified = getattr(bridge, "_unverified_persisted_adapter_pids", None)
        if not isinstance(unverified, set) or pid not in unverified:
            return _is_bridge_persisted_runtime_stale(bridge, pid)
        persisted_names = _ensure_bridge_dict(bridge, "_persisted_adapter_platform_names")
        known_persisted = persisted_names.get(pid, "")
        cached_now = (getattr(bridge, "_adapter_platform_names", None) or {}).get(pid, "")
    stored_name = known_persisted
    read_ok = True
    if not stored_name:
        stored_name, read_ok = _read_persisted_adapter_platform_name_checked(target_store, pid)
    with _bridge_lock(bridge):
        if not read_ok:
            return True
        persisted_names = _ensure_bridge_dict(bridge, "_persisted_adapter_platform_names")
        unverified = getattr(bridge, "_unverified_persisted_adapter_pids", None)
        if isinstance(unverified, set):
            unverified.discard(pid)
        if stored_name:
            persisted_names[pid] = stored_name
            _clear_miss(bridge, ("adapter", pid))
        else:
            _record_miss(bridge, ("adapter", pid), target_store)
        effective_cached = (getattr(bridge, "_adapter_platform_names", None) or {}).get(pid, "") or cached_now
        if stored_name and effective_cached and stored_name.casefold() != effective_cached.casefold():
            _mark_bridge_persisted_runtime_stale_locked(bridge, pid, aid=aid)
            return True
        stale_pids = getattr(bridge, "_stale_persisted_runtime_pids", None)
        return isinstance(stale_pids, set) and pid in stale_pids


def _record_bridge_live_adapter_name(
    bridge,
    pid: str,
    live_name: str,
    *,
    store=None,
    aid: str = "",
    allow_store_read: bool = True,
) -> bool:
    """Update bridge in-memory adapter state from a live probe without writing SQLite.

    When ``allow_store_read=False`` (used by ``persist=False`` event-loop capture),
    skips synchronous SQLite reads and defers persisted-adapter verification to
    :func:`flush_bridge_identity_persistence` or the next off-loop read.

    Returns True when persisted ``runtime_self_id`` rows for ``pid`` are known to be stale
    due to an adapter-type change and must not be trusted until flushed.
    """

    cleaned = clean_identity_id(live_name, limit=80)
    if bridge is None or not pid or not cleaned:
        return False
    target_store = _bridge_store(bridge, store)
    with _bridge_lock(bridge):
        persisted_names = _ensure_bridge_dict(bridge, "_persisted_adapter_platform_names")
        known_persisted = persisted_names.get(pid, "")
        miss_key = ("adapter", pid)
        should_verify_store = (
            not known_persisted
            and target_store is not None
            and not _is_miss_cached(bridge, miss_key, target_store)
        )
        need_store_check = allow_store_read and should_verify_store
    stored_name = ""
    read_ok = True
    if need_store_check:
        stored_name, read_ok = _read_persisted_adapter_platform_name_checked(target_store, pid)
    with _bridge_lock(bridge):
        names = _ensure_bridge_dict(bridge, "_adapter_platform_names")
        persisted_names = _ensure_bridge_dict(bridge, "_persisted_adapter_platform_names")
        pending_names = _ensure_bridge_dict(bridge, "_pending_adapter_platform_names")
        unverified = getattr(bridge, "_unverified_persisted_adapter_pids", None)
        if need_store_check:
            if read_ok:
                if isinstance(unverified, set):
                    unverified.discard(pid)
                if stored_name:
                    persisted_names[pid] = stored_name
                    _clear_miss(bridge, ("adapter", pid))
                else:
                    _record_miss(bridge, ("adapter", pid), target_store)
            else:
                _record_deferred_adapter_store_check_locked(bridge, pid, aid=aid)
        elif not allow_store_read and should_verify_store:
            _record_deferred_adapter_store_check_locked(bridge, pid, aid=aid)

        persisted_now = persisted_names.get(pid, "")
        cached_now = names.get(pid, "")
        cached_mismatch = bool(cached_now and cached_now.casefold() != cleaned.casefold())
        persisted_mismatch = bool(persisted_now and persisted_now.casefold() != cleaned.casefold())
        first_persisted_mismatch = persisted_mismatch and (
            not cached_now or cached_now.casefold() != cleaned.casefold()
        )
        names[pid] = cleaned
        if cached_mismatch or first_persisted_mismatch:
            # Always mark persisted runtime_self_id stale on any adapter-type switch,
            # including upgraded databases that do not yet persist adapter_platform_name.
            _evict_bridge_runtime_cache_for_pid_locked(
                bridge,
                pid,
                mark_stale=True,
                aid=aid,
            )
        elif persisted_mismatch:
            # Persisted mismatch discovered after an earlier allow_store_read=False capture
            # already set names[pid] to cleaned: keep fresh in-memory cache for the new
            # adapter while marking persisted rows stale and queueing deletion.
            _mark_bridge_persisted_runtime_stale_locked(bridge, pid, aid=aid)
        elif _is_bridge_persisted_runtime_stale(bridge, pid) and aid:
            invalidations = _ensure_bridge_dict(bridge, "_pending_runtime_invalidations")
            bucket = invalidations.get(pid)
            if not isinstance(bucket, set):
                bucket = set()
                invalidations[pid] = bucket
            bucket.add(aid)
        if persisted_now != cleaned:
            pending_names[pid] = cleaned
        else:
            pending_names.pop(pid, None)
        stale_pids = getattr(bridge, "_stale_persisted_runtime_pids", None)
        return (
            persisted_mismatch
            or (not read_ok)
            or (isinstance(stale_pids, set) and pid in stale_pids)
        )


def _cache_bridge_runtime_self_id_in_memory(
    bridge,
    pid: str,
    aid: str,
    kind: str,
    self_id: str,
    *,
    scope_divergent: bool = False,
) -> None:
    """Update in-memory runtime_self_id cache and queue pending persistence (zero SQLite writes)."""

    if bridge is None or not pid or not aid or not self_id:
        return
    keys = [(pid, aid, kind) if kind else (pid, aid)]
    if kind and not scope_divergent:
        keys.append((pid, aid))
    with _bridge_lock(bridge):
        cache = _ensure_bridge_dict(bridge, "_runtime_self_ids")
        persisted = _ensure_bridge_dict(bridge, "_persisted_runtime_self_ids")
        pending = _ensure_bridge_dict(bridge, "_pending_runtime_self_ids")
        for cache_key in keys:
            cache[cache_key] = self_id
            _clear_miss(bridge, ("runtime", *cache_key))
            if persisted.get(cache_key) != self_id:
                pending[cache_key] = self_id
            else:
                pending.pop(cache_key, None)


def flush_bridge_identity_persistence(bridge, *, store=None) -> bool:
    """Persist queued adapter-name updates, stale-key invalidations, and runtime_self_ids.

    Call this explicitly from off-loop worker threads (e.g. ``asyncio.to_thread``) or
    synchronous write paths; read-only getters never invoke this automatically.
    """

    if bridge is None:
        return False
    target_store = _bridge_store(bridge, store)
    if target_store is None:
        return False
    with _bridge_flush_lock(bridge):
        with _bridge_lock(bridge):
            pending_invalidations = getattr(bridge, "_pending_runtime_invalidations", None)
            invalidation_snapshot: dict[str, set[str]] = (
                {pid: set(accounts) for pid, accounts in pending_invalidations.items() if accounts}
                if isinstance(pending_invalidations, dict)
                else {}
            )
            pending_adapters = getattr(bridge, "_pending_adapter_platform_names", None)
            adapter_snapshot: dict[str, str] = (
                dict(pending_adapters) if isinstance(pending_adapters, dict) else {}
            )
            pending_runtimes = getattr(bridge, "_pending_runtime_self_ids", None)
            runtime_snapshot: dict[tuple[str, ...], str] = (
                dict(pending_runtimes) if isinstance(pending_runtimes, dict) else {}
            )
            persisted_adapters_known = dict(
                getattr(bridge, "_persisted_adapter_platform_names", None) or {}
            )
            unverified_pids = set(
                getattr(bridge, "_unverified_persisted_adapter_pids", None) or ()
            )
            check_accounts_live = getattr(bridge, "_pending_adapter_check_accounts", None)
            check_accounts_snapshot: dict[str, set[str]] = (
                {pid: set(accounts) for pid, accounts in check_accounts_live.items() if accounts}
                if isinstance(check_accounts_live, dict)
                else {}
            )
            cached_accounts_by_pid: dict[str, set[str]] = {}
            for attr in ("_runtime_self_ids", "_persisted_runtime_self_ids", "_pending_runtime_self_ids"):
                mapping = getattr(bridge, attr, None)
                if not isinstance(mapping, dict):
                    continue
                for key in mapping:
                    if (
                        isinstance(key, tuple)
                        and len(key) >= 2
                        and isinstance(key[0], str)
                        and isinstance(key[1], str)
                        and key[1]
                    ):
                        cached_accounts_by_pid.setdefault(key[0], set()).add(key[1])
        if not invalidation_snapshot and not adapter_snapshot and not runtime_snapshot:
            return False

        # Reconcile deferred persisted-adapter checks on this off-loop worker thread before
        # writing new adapter names so adapter-type switches always purge stale runtime IDs
        # atomically in the same transaction.
        skip_adapter_writes: set[str] = set()
        for pid, adapter_name in adapter_snapshot.items():
            if pid not in unverified_pids and pid in persisted_adapters_known:
                continue
            stored_adapter, read_ok = _read_persisted_adapter_platform_name_checked(target_store, pid)
            if not read_ok:
                return False
            if stored_adapter:
                if stored_adapter.casefold() != adapter_name.casefold():
                    bucket = invalidation_snapshot.setdefault(pid, set())
                    bucket.add(pid)
                    bucket.update(check_accounts_snapshot.get(pid, ()))
                    bucket.update(cached_accounts_by_pid.get(pid, ()))
                    for cache_key in runtime_snapshot:
                        if len(cache_key) >= 2 and cache_key[0] == pid and cache_key[1]:
                            bucket.add(cache_key[1])
                elif stored_adapter == adapter_name:
                    skip_adapter_writes.add(pid)

        invalidation_tuples: dict[str, tuple[str, ...]] = {
            pid: tuple(sorted(accounts)) for pid, accounts in invalidation_snapshot.items() if accounts
        }

        delete_keys_list: list[str] = []
        seen_deletes: set[str] = set()
        for pid, accounts in invalidation_tuples.items():
            for account in accounts:
                for scope_kind in _ALL_RUNTIME_SCOPE_KINDS:
                    key = runtime_self_id_storage_key(pid, account, scope_kind)
                    if key not in seen_deletes:
                        seen_deletes.add(key)
                        delete_keys_list.append(key)

        writes_list: list[tuple[str, object]] = []
        for pid, adapter_name in adapter_snapshot.items():
            if pid not in skip_adapter_writes:
                writes_list.append((adapter_platform_name_storage_key(pid), adapter_name))
        for cache_key, self_id in runtime_snapshot.items():
            pid = cache_key[0]
            aid = cache_key[1]
            kind = cache_key[2] if len(cache_key) >= 3 else ""
            writes_list.append((runtime_self_id_storage_key(pid, aid, kind), self_id))

        did_write = False
        if delete_keys_list or writes_list:
            if not _apply_persisted_identity_batch(
                target_store,
                delete_keys=tuple(delete_keys_list),
                writes=tuple(writes_list),
            ):
                return False
            did_write = True

        with _bridge_lock(bridge):
            persisted_adapters = _ensure_bridge_dict(bridge, "_persisted_adapter_platform_names")
            pending_adapters_live = getattr(bridge, "_pending_adapter_platform_names", None)
            unverified_live = getattr(bridge, "_unverified_persisted_adapter_pids", None)
            check_accounts_live = getattr(bridge, "_pending_adapter_check_accounts", None)
            for pid, adapter_name in adapter_snapshot.items():
                persisted_adapters[pid] = adapter_name
                _clear_miss(bridge, ("adapter", pid))
                if isinstance(pending_adapters_live, dict) and pending_adapters_live.get(pid) == adapter_name:
                    pending_adapters_live.pop(pid, None)
                if isinstance(unverified_live, set):
                    if not isinstance(pending_adapters_live, dict) or pid not in pending_adapters_live:
                        unverified_live.discard(pid)
                if isinstance(check_accounts_live, dict) and pid in check_accounts_snapshot:
                    remaining_check = check_accounts_live.get(pid)
                    if isinstance(remaining_check, set):
                        remaining_check.difference_update(check_accounts_snapshot[pid])
                        if not remaining_check:
                            check_accounts_live.pop(pid, None)

            persisted_runtimes = _ensure_bridge_dict(bridge, "_persisted_runtime_self_ids")
            pending_runtimes_live = getattr(bridge, "_pending_runtime_self_ids", None)
            for cache_key, self_id in runtime_snapshot.items():
                persisted_runtimes[cache_key] = self_id
                _clear_miss(bridge, ("runtime", *cache_key))
                if isinstance(pending_runtimes_live, dict) and pending_runtimes_live.get(cache_key) == self_id:
                    pending_runtimes_live.pop(cache_key, None)

            pending_inv_live = getattr(bridge, "_pending_runtime_invalidations", None)
            stale_pids = getattr(bridge, "_stale_persisted_runtime_pids", None)
            for pid, accounts in invalidation_tuples.items():
                concurrent_adapter_change = (
                    isinstance(pending_adapters_live, dict) and pid in pending_adapters_live
                )
                if not concurrent_adapter_change and isinstance(pending_inv_live, dict):
                    remaining = pending_inv_live.get(pid)
                    if isinstance(remaining, set):
                        remaining.difference_update(accounts)
                        if not remaining:
                            pending_inv_live.pop(pid, None)
                if (
                    not concurrent_adapter_change
                    and isinstance(stale_pids, set)
                    and (not isinstance(pending_inv_live, dict) or pid not in pending_inv_live)
                ):
                    stale_pids.discard(pid)
        return did_write


def store_bridge_adapter_platform_name(
    bridge,
    pid: str,
    platform_name: str,
    *,
    store=None,
    persist: bool = True,
) -> None:
    """Cache (and optionally persist) one platform instance's AstrBot adapter name on a bridge."""

    cleaned = clean_identity_id(platform_name, limit=80)
    if bridge is None or not pid or not cleaned:
        return
    _record_bridge_live_adapter_name(
        bridge,
        pid,
        cleaned,
        store=store,
        allow_store_read=persist,
    )
    if persist:
        flush_bridge_identity_persistence(bridge, store=store)


def bridge_adapter_platform_name(bridge, platform_id: str, *, store=None) -> str:
    """Read-only lookup of a bridge's adapter platform name (live probe first, then cache/store)."""

    pid = str(platform_id or "").strip()
    if bridge is None or not pid:
        return ""
    target_store = _bridge_store(bridge, store)
    getter = getattr(getattr(bridge, "context", None), "get_platform_inst", None)
    live_inst = None
    if callable(getter):
        try:
            live_inst = getter(pid)
        except Exception:
            live_inst = None
    if live_inst is not None:
        live_name = probe_platform_adapter_name(live_inst)
        if live_name:
            _record_bridge_live_adapter_name(bridge, pid, live_name, store=target_store)
            return live_name
    miss_key = ("adapter", pid)
    with _bridge_lock(bridge):
        cached = (getattr(bridge, "_adapter_platform_names", None) or {}).get(pid)
        if cached:
            return cached
        if target_store is None or _is_miss_cached(bridge, miss_key, target_store):
            return ""
    stored, read_ok = _read_persisted_adapter_platform_name_checked(target_store, pid)
    with _bridge_lock(bridge):
        if stored:
            names = _ensure_bridge_dict(bridge, "_adapter_platform_names")
            persisted = _ensure_bridge_dict(bridge, "_persisted_adapter_platform_names")
            names[pid] = stored
            persisted[pid] = stored
            _clear_miss(bridge, miss_key)
            return stored
        if read_ok:
            _record_miss(bridge, miss_key, target_store)
    return ""


def store_bridge_runtime_self_id(
    bridge,
    pid: str,
    aid: str,
    kind: str,
    self_id: str,
    *,
    store=None,
    persist: bool = True,
) -> None:
    """Cache (and optionally persist) one scope-aware runtime self_id on a host bridge."""

    if bridge is None or not pid or not aid or not self_id:
        return
    cache_key = (pid, aid, kind) if kind else (pid, aid)
    with _bridge_lock(bridge):
        cache = _ensure_bridge_dict(bridge, "_runtime_self_ids")
        persisted = _ensure_bridge_dict(bridge, "_persisted_runtime_self_ids")
        pending = _ensure_bridge_dict(bridge, "_pending_runtime_self_ids")
        cache[cache_key] = self_id
        _clear_miss(bridge, ("runtime", *cache_key))
        if persisted.get(cache_key) != self_id:
            pending[cache_key] = self_id
    if persist:
        flush_bridge_identity_persistence(bridge, store=store)


def lookup_bridge_cached_or_stored_runtime_self_id(
    bridge,
    pid: str,
    aid: str,
    kind: str,
    *,
    store=None,
    allow_persisted: bool = True,
) -> str:
    """Read one scope-aware runtime self_id from bridge memory cache or persistent metadata."""

    if bridge is None or not pid or not aid:
        return ""
    cache_key = (pid, aid, kind) if kind else (pid, aid)
    miss_key = ("runtime", *cache_key)
    target_store = _bridge_store(bridge, store)
    with _bridge_lock(bridge):
        cache = getattr(bridge, "_runtime_self_ids", None)
        if isinstance(cache, dict):
            cached = clean_concrete_runtime_self_id(cache.get(cache_key))
            if cached:
                return cached
        if not allow_persisted or target_store is None or _is_miss_cached(bridge, miss_key, target_store):
            return ""
    stored, read_ok = _read_persisted_runtime_self_id_checked(target_store, pid, aid, kind)
    with _bridge_lock(bridge):
        if stored:
            cache = _ensure_bridge_dict(bridge, "_runtime_self_ids")
            persisted = _ensure_bridge_dict(bridge, "_persisted_runtime_self_ids")
            cache[cache_key] = stored
            persisted[cache_key] = stored
            _clear_miss(bridge, miss_key)
            return stored
        if read_ok:
            _record_miss(bridge, miss_key, target_store)
    return ""


def remember_bridge_runtime_self_id(
    bridge,
    event,
    *,
    platform_id: str = "",
    account_id: str = "",
    scope_kind: str = "",
    account_id_resolver=None,
    store=None,
    persist: bool = True,
) -> str:
    """Capture and optionally persist both runtime_self_id and adapter_platform_name from an event."""

    self_id = event_runtime_self_id(event)
    if not self_id:
        return ""
    try:
        pid = str(platform_id or getattr(getattr(event, "platform_meta", None), "id", "") or "").strip()
        resolved_aid = account_id or (account_id_resolver(event) if callable(account_id_resolver) else "")
        aid = str(resolved_aid or "").strip()
    except Exception:
        pid = str(platform_id or "").strip()
        aid = str(account_id or "").strip()
    if not pid or not aid:
        return ""
    adapter_name = event_adapter_platform_name(event)
    if adapter_name:
        _record_bridge_live_adapter_name(
            bridge,
            pid,
            adapter_name,
            store=store,
            aid=aid,
            allow_store_read=persist,
        )
    kind = normalize_identity_scope_kind(scope_kind) or event_runtime_scope_kind(event)
    if is_scope_divergent_platform(adapter_name) and not kind:
        if persist and adapter_name:
            flush_bridge_identity_persistence(bridge, store=store)
        return ""
    _cache_bridge_runtime_self_id_in_memory(
        bridge,
        pid,
        aid,
        kind,
        self_id,
        scope_divergent=is_scope_divergent_platform(adapter_name),
    )
    if persist:
        flush_bridge_identity_persistence(bridge, store=store)
    return self_id


def bridge_runtime_self_id(
    bridge,
    platform_id: str,
    account_id: str,
    *,
    scope_kind: str = "",
    store=None,
) -> str:
    """Read-only lookup of a bridge's real adapter self_id (live probe first, zero SQLite writes)."""

    pid = str(platform_id or "").strip()
    aid = str(account_id or "").strip()
    if bridge is None or not pid or not aid:
        return ""
    kind = normalize_identity_scope_kind(scope_kind)
    target_store = _bridge_store(bridge, store)
    platform = None
    meta_name = ""
    persisted_stale = False
    getter = getattr(getattr(bridge, "context", None), "get_platform_inst", None)
    if callable(getter):
        try:
            platform = getter(pid)
        except Exception:
            platform = None

    if platform is not None:
        live_name = probe_platform_adapter_name(platform)
        if live_name:
            persisted_stale = _record_bridge_live_adapter_name(
                bridge, pid, live_name, store=target_store, aid=aid
            )
            meta_name = live_name.casefold()
        else:
            meta_name = bridge_adapter_platform_name(bridge, pid, store=target_store).casefold()
            persisted_stale = _reconcile_unverified_persisted_adapter(
                bridge, pid, target_store, aid=aid
            )

        if is_fail_closed_live_platform(meta_name):
            dynamic = probe_platform_dynamic_runtime_self_id(platform, scope_kind=kind)
            if dynamic:
                _cache_bridge_runtime_self_id_in_memory(
                    bridge, pid, aid, kind, dynamic, scope_divergent=False
                )
                return dynamic
            with _bridge_lock(bridge):
                _evict_bridge_runtime_cache_for_pid_locked(bridge, pid, mark_stale=True, aid=aid)
            return ""

        dynamic = probe_platform_dynamic_runtime_self_id(platform, scope_kind=kind)
        if dynamic:
            _cache_bridge_runtime_self_id_in_memory(
                bridge,
                pid,
                aid,
                kind,
                dynamic,
                scope_divergent=is_scope_divergent_platform(meta_name),
            )
            return dynamic
    else:
        meta_name = bridge_adapter_platform_name(bridge, pid, store=target_store).casefold()
        persisted_stale = _reconcile_unverified_persisted_adapter(
            bridge, pid, target_store, aid=aid
        )

    allow_persisted = not persisted_stale
    if kind:
        scoped = lookup_bridge_cached_or_stored_runtime_self_id(
            bridge, pid, aid, kind, store=target_store, allow_persisted=allow_persisted
        )
        if scoped:
            return scoped
    if not is_scope_divergent_platform(meta_name):
        base = lookup_bridge_cached_or_stored_runtime_self_id(
            bridge, pid, aid, "", store=target_store, allow_persisted=allow_persisted
        )
        if base:
            return base
        if not kind:
            priv = lookup_bridge_cached_or_stored_runtime_self_id(
                bridge, pid, aid, "private", store=target_store, allow_persisted=allow_persisted
            )
            if priv:
                return priv

    static_id = static_platform_runtime_self_id(meta_name, scope_kind=kind)
    if static_id:
        _cache_bridge_runtime_self_id_in_memory(
            bridge,
            pid,
            aid,
            kind,
            static_id,
            scope_divergent=is_scope_divergent_platform(meta_name),
        )
        return static_id
    return ""


def resolve_astrbot_adapter_platform_name(
    platform_id: str,
    *,
    native_context=None,
    platform_inst=None,
    bridge=None,
    runtime=None,
    authority=None,
) -> str:
    """Resolve canonical AstrBot adapter platform name (live probe first, then bridge/store)."""

    pid = clean_identity_id(platform_id, limit=80)
    if not pid:
        return ""

    live_inst = platform_inst if platform_inst is not None else _get_live_platform_inst(
        pid, native_context=native_context, bridge=bridge
    )
    if live_inst is not None:
        live_name = probe_platform_adapter_name(live_inst)
        if live_name:
            if bridge is not None:
                _record_bridge_live_adapter_name(
                    bridge,
                    pid,
                    live_name,
                    store=authority or _bridge_store(bridge) or runtime,
                )
            return live_name

    excluded_stores: list = []
    bridge_lookup = getattr(bridge, "adapter_platform_name", None)
    if callable(bridge_lookup):
        try:
            resolved = clean_identity_id(bridge_lookup(pid), limit=80)
            if resolved:
                return resolved
        except Exception as exc:
            if is_main_thread_sync_sqlite_guard_error(exc):
                raise
        bridge_store = _bridge_store(bridge)
        if bridge_store is not None:
            excluded_stores.append(bridge_store)

    for store in _dedupe_stores(authority, _bridge_store(bridge), runtime, exclude=excluded_stores):
        stored = read_persisted_adapter_platform_name(store, pid)
        if stored:
            return stored
    return ""


def _lookup_bridge_runtime_self_id(bridge, pid: str, aid: str, scope_kind: str) -> str:
    lookup = getattr(bridge, "runtime_self_id", None)
    if not callable(lookup):
        return ""
    try:
        try:
            raw = lookup(pid, aid, scope_kind=scope_kind)
        except TypeError:
            raw = lookup(pid, aid)
        return clean_concrete_runtime_self_id(raw)
    except Exception as exc:
        if is_main_thread_sync_sqlite_guard_error(exc):
            raise
        return ""


def _lookup_bridge_in_memory_runtime_self_id(
    bridge,
    pid: str,
    aid: str,
    scope_kind: str,
    *,
    scope_divergent: bool,
) -> str:
    """Read only evicted-and-freshly-populated bridge memory cache (never persisted SQLite or stub callbacks)."""

    if scope_kind:
        scoped = lookup_bridge_cached_or_stored_runtime_self_id(
            bridge, pid, aid, scope_kind, allow_persisted=False
        )
        if scoped:
            return scoped
    if not scope_divergent:
        base = lookup_bridge_cached_or_stored_runtime_self_id(
            bridge, pid, aid, "", allow_persisted=False
        )
        if base:
            return base
        if not scope_kind:
            priv = lookup_bridge_cached_or_stored_runtime_self_id(
                bridge, pid, aid, "private", allow_persisted=False
            )
            if priv:
                return priv
    return ""


def _stores_persisted_adapter_mismatches_live(pid: str, live_adapter_name: str, stores: tuple) -> bool:
    if not pid or not live_adapter_name:
        return False
    live_norm = live_adapter_name.casefold()
    for store in stores:
        stored = read_persisted_adapter_platform_name(store, pid)
        if stored:
            return stored.casefold() != live_norm
    return False


def resolve_astrbot_runtime_self_id(
    platform_id: str,
    account_id: str,
    *,
    scope_kind: str = "",
    prefer_private_role_owner: bool = False,
    adapter_platform_name: str = "",
    native_context=None,
    platform_inst=None,
    bridge=None,
    runtime=None,
    authority=None,
) -> str:
    """Resolve the real adapter runtime self_id (live probe first, then cache/store/static).

    When ``prefer_private_role_owner=True`` (used for role-level ``PUSH_PERSONA_LIFE`` /
    ``visibility="bot_self"`` records), scope-divergent platforms (``qq_official`` /
    ``qq_official_webhook``) resolve the private role owner first so group-triggered
    ``persona_life`` writes never split onto ``bot-...`` or a group-only mention openid.
    """

    pid = clean_identity_id(platform_id, limit=80)
    aid = clean_identity_id(account_id, limit=120) or pid
    if not pid:
        return ""

    kind = normalize_identity_scope_kind(scope_kind)
    live_inst = platform_inst if platform_inst is not None else _get_live_platform_inst(
        pid, native_context=native_context, bridge=bridge
    )
    live_adapter_name = probe_platform_adapter_name(live_inst) if live_inst is not None else ""
    all_stores = _dedupe_stores(authority, _bridge_store(bridge), runtime)

    persisted_stale = False
    if live_adapter_name:
        meta_name = live_adapter_name
        if bridge is not None:
            persisted_stale = _record_bridge_live_adapter_name(
                bridge,
                pid,
                live_adapter_name,
                store=authority or _bridge_store(bridge) or runtime,
                aid=aid,
            )
        if not persisted_stale and all_stores:
            persisted_stale = _stores_persisted_adapter_mismatches_live(pid, live_adapter_name, all_stores)
            if persisted_stale and bridge is not None:
                with _bridge_lock(bridge):
                    _evict_bridge_runtime_cache_for_pid_locked(bridge, pid, mark_stale=True, aid=aid)
    else:
        meta_name = (
            clean_identity_id(adapter_platform_name, limit=80)
            or resolve_astrbot_adapter_platform_name(
                pid,
                native_context=native_context,
                platform_inst=live_inst,
                bridge=bridge,
                runtime=runtime,
                authority=authority,
            )
        )
        persisted_stale = _reconcile_unverified_persisted_adapter(
            bridge, pid, authority or _bridge_store(bridge) or runtime, aid=aid
        )

    scope_divergent = is_scope_divergent_platform(meta_name)
    fail_closed_live = live_inst is not None and is_fail_closed_live_platform(meta_name)

    if prefer_private_role_owner:
        probe_kinds: list[str] = ["private"]
        if kind and kind != "private":
            probe_kinds.append(kind)
    else:
        probe_kinds = [kind] if kind else [""]

    bridge_store = _bridge_store(bridge)
    extra_stores = (
        _dedupe_stores(authority, runtime, exclude=(bridge_store,))
        if bridge is not None and callable(getattr(bridge, "runtime_self_id", None))
        else all_stores
    )

    for candidate_kind in probe_kinds:
        if fail_closed_live:
            dynamic = probe_platform_dynamic_runtime_self_id(live_inst, scope_kind=candidate_kind)
            if dynamic:
                _cache_bridge_runtime_self_id_in_memory(
                    bridge, pid, aid, candidate_kind, dynamic, scope_divergent=False
                )
                return dynamic
            if bridge is not None:
                with _bridge_lock(bridge):
                    _evict_bridge_runtime_cache_for_pid_locked(bridge, pid, mark_stale=True, aid=aid)
            return ""

        if live_inst is not None:
            dynamic = probe_platform_dynamic_runtime_self_id(live_inst, scope_kind=candidate_kind)
            if dynamic:
                _cache_bridge_runtime_self_id_in_memory(
                    bridge, pid, aid, candidate_kind, dynamic, scope_divergent=scope_divergent
                )
                return dynamic

        if bridge is not None:
            # When persisted state is stale after an adapter-type switch, never invoke arbitrary
            # bridge.runtime_self_id(...) callbacks (e.g. unguarded stubs); consult only the
            # evicted-and-freshly-populated bridge in-memory cache.
            if persisted_stale:
                from_bridge = _lookup_bridge_in_memory_runtime_self_id(
                    bridge, pid, aid, candidate_kind, scope_divergent=scope_divergent
                )
            else:
                from_bridge = _lookup_bridge_runtime_self_id(bridge, pid, aid, candidate_kind)
            if from_bridge:
                return from_bridge

        if not persisted_stale:
            storage_kinds: list[str] = []
            if candidate_kind:
                storage_kinds.append(candidate_kind)
            if not scope_divergent:
                if "" not in storage_kinds:
                    storage_kinds.append("")
                if not candidate_kind and "private" not in storage_kinds:
                    storage_kinds.append("private")
            for store in extra_stores:
                for storage_kind in storage_kinds:
                    stored = read_persisted_runtime_self_id(store, pid, aid, storage_kind)
                    if stored:
                        return stored

        static_id = static_platform_runtime_self_id(meta_name, scope_kind=candidate_kind)
        if static_id:
            if bridge is not None:
                _cache_bridge_runtime_self_id_in_memory(
                    bridge, pid, aid, candidate_kind, static_id, scope_divergent=scope_divergent
                )
            return static_id

    return ""


def _strip_stale_identity_metadata(
    raw_metadata: Mapping | None,
    *,
    known_derived: tuple[str, ...],
) -> Mapping | None:
    if not isinstance(raw_metadata, Mapping):
        return raw_metadata
    if not (
        "runtime_self_id" in raw_metadata
        or "owner_bot_id" in raw_metadata
        or "bot_id" in raw_metadata
    ):
        return raw_metadata
    cleaned_meta = dict(raw_metadata)
    cleaned_meta.pop("runtime_self_id", None)
    for key in ("owner_bot_id", "bot_id"):
        val = clean_identity_id(cleaned_meta.get(key))
        if val and not is_v2_derived_bot_id(val, known_derived=known_derived):
            cleaned_meta.pop(key, None)
    return cleaned_meta


def _resolve_astrbot_memory_identity_parts(
    context,
    *,
    record_kind: str = "",
    fallback_platform: str = "",
    fallback_scope: str = "",
    native_context=None,
    platform_inst=None,
    bridge=None,
    runtime=None,
    authority=None,
    resolved: Mapping | CanonicalMemoryIdentity | None = None,
    metadata: Mapping | None = None,
) -> tuple[CanonicalMemoryIdentity, str]:
    """Resolve ``(CanonicalMemoryIdentity, resolved_adapter_platform_name)`` in one SSOT pass."""

    scope = getattr(context, "scope", None)
    if isinstance(resolved, CanonicalMemoryIdentity):
        distinct_adapter = resolved.distinct_adapter_platform_name
        res_map: dict = {
            **resolved.document(),
            **({"adapter_platform_name": distinct_adapter} if distinct_adapter else {}),
        }
    elif isinstance(resolved, Mapping):
        res_map = dict(resolved)
    else:
        res_map = {}

    platform_id = (
        clean_identity_id(getattr(scope, "platform", None), limit=80)
        or clean_identity_id(fallback_platform, limit=80)
        or clean_identity_id(res_map.get("platform_instance_id"), limit=80)
    )
    account_id = clean_identity_id(getattr(scope, "account_id", None), limit=120) or platform_id
    scope_kind = (
        normalize_identity_scope_kind(getattr(scope, "kind", None))
        or normalize_identity_scope_kind(fallback_scope)
    )
    prefer_private_role_owner = record_kind == PUSH_PERSONA_LIFE

    live_inst = platform_inst if platform_inst is not None else _get_live_platform_inst(
        platform_id, native_context=native_context, bridge=bridge
    )
    live_adapter_name = probe_platform_adapter_name(live_inst) if live_inst is not None else ""
    all_stores = _dedupe_stores(authority, _bridge_store(bridge), runtime)

    prior_adapter_hint = clean_identity_id(res_map.get("adapter_platform_name"), limit=80)
    adapter_changed_from_hint = False
    persisted_stale = False
    if live_adapter_name:
        if prior_adapter_hint and prior_adapter_hint != platform_id and prior_adapter_hint.casefold() != live_adapter_name.casefold():
            adapter_changed_from_hint = True
        adapter_name = live_adapter_name
        res_map["adapter_platform_name"] = adapter_name
        if bridge is not None and platform_id:
            persisted_stale = _record_bridge_live_adapter_name(
                bridge,
                platform_id,
                live_adapter_name,
                store=authority or _bridge_store(bridge) or runtime,
                aid=account_id,
            )
        if not persisted_stale and platform_id and all_stores:
            persisted_stale = _stores_persisted_adapter_mismatches_live(
                platform_id, live_adapter_name, all_stores
            )
            if persisted_stale and bridge is not None:
                with _bridge_lock(bridge):
                    _evict_bridge_runtime_cache_for_pid_locked(
                        bridge, platform_id, mark_stale=True, aid=account_id
                    )
    else:
        adapter_name = prior_adapter_hint
        if platform_id and (not adapter_name or adapter_name == platform_id):
            probed_adapter = resolve_astrbot_adapter_platform_name(
                platform_id,
                native_context=native_context,
                platform_inst=live_inst,
                bridge=bridge,
                runtime=runtime,
                authority=authority,
            )
            if probed_adapter:
                adapter_name = probed_adapter
                res_map["adapter_platform_name"] = adapter_name
        if platform_id:
            persisted_stale = _reconcile_unverified_persisted_adapter(
                bridge, platform_id, authority or _bridge_store(bridge) or runtime, aid=account_id
            )

    scope_bot_id = clean_identity_id(getattr(scope, "bot_id", None))
    explicit_v2_derived = (
        clean_identity_id((metadata or {}).get("v2_derived_bot_id"))
        or clean_identity_id(res_map.get("v2_derived_bot_id"))
    )
    known_derived = tuple(
        c
        for c in (explicit_v2_derived, scope_bot_id if is_v2_derived_bot_id(scope_bot_id) else "")
        if c
    )

    effective_metadata: Mapping | None = metadata
    if adapter_changed_from_hint or persisted_stale:
        res_map.pop("runtime_self_id", None)
        res_map.pop("owner_bot_id", None)
        res_map.pop("bot_id", None)
        effective_metadata = _strip_stale_identity_metadata(
            effective_metadata, known_derived=known_derived
        )

    runtime_self_id = clean_concrete_runtime_self_id(res_map.get("runtime_self_id"), known_derived=known_derived)
    if not runtime_self_id:
        res_map.pop("runtime_self_id", None)

    if live_inst is not None and is_fail_closed_live_platform(adapter_name):
        live_self = resolve_astrbot_runtime_self_id(
            platform_id,
            account_id,
            scope_kind=scope_kind,
            prefer_private_role_owner=prefer_private_role_owner,
            adapter_platform_name=adapter_name,
            native_context=native_context,
            platform_inst=live_inst,
            bridge=bridge,
            runtime=runtime,
            authority=authority,
        )
        if live_self:
            runtime_self_id = live_self
            res_map["runtime_self_id"] = live_self
            res_map["owner_bot_id"] = live_self
            res_map["bot_id"] = live_self
        else:
            runtime_self_id = ""
            res_map.pop("runtime_self_id", None)
            res_map.pop("owner_bot_id", None)
            res_map.pop("bot_id", None)
            effective_metadata = _strip_stale_identity_metadata(
                effective_metadata, known_derived=known_derived
            )
    elif (
        prefer_private_role_owner
        and scope_kind != "private"
        and is_scope_divergent_platform(adapter_name)
    ):
        # Always unify role-level persona_life ownership on scope-divergent platforms.
        private_owner = resolve_astrbot_runtime_self_id(
            platform_id,
            account_id,
            scope_kind=scope_kind,
            prefer_private_role_owner=True,
            adapter_platform_name=adapter_name,
            native_context=native_context,
            platform_inst=live_inst,
            bridge=bridge,
            runtime=runtime,
            authority=authority,
        )
        if private_owner:
            runtime_self_id = private_owner
            res_map["runtime_self_id"] = private_owner
            res_map["owner_bot_id"] = private_owner
            res_map["bot_id"] = private_owner
    else:
        live_dynamic = (
            probe_platform_dynamic_runtime_self_id(live_inst, scope_kind=scope_kind)
            if live_inst is not None
            else ""
        )
        if live_dynamic:
            runtime_self_id = live_dynamic
            res_map["runtime_self_id"] = live_dynamic
            res_map["owner_bot_id"] = live_dynamic
            res_map["bot_id"] = live_dynamic
            if bridge is not None and platform_id:
                _cache_bridge_runtime_self_id_in_memory(
                    bridge,
                    platform_id,
                    account_id,
                    scope_kind,
                    live_dynamic,
                    scope_divergent=is_scope_divergent_platform(adapter_name),
                )
        elif not runtime_self_id and platform_id:
            runtime_self_id = resolve_astrbot_runtime_self_id(
                platform_id,
                account_id,
                scope_kind=scope_kind,
                prefer_private_role_owner=prefer_private_role_owner,
                adapter_platform_name=adapter_name,
                native_context=native_context,
                platform_inst=live_inst,
                bridge=bridge,
                runtime=runtime,
                authority=authority,
            )
            if runtime_self_id:
                res_map["runtime_self_id"] = runtime_self_id

    canonical = resolve_canonical_memory_identity(
        scope=scope,
        record_platform=fallback_platform,
        adapter_platform_name=adapter_name,
        resolved=res_map,
        metadata=effective_metadata,
    )
    return canonical, adapter_name


def resolve_astrbot_memory_identity(
    context,
    *,
    record_kind: str = "",
    fallback_platform: str = "",
    fallback_scope: str = "",
    native_context=None,
    platform_inst=None,
    bridge=None,
    runtime=None,
    authority=None,
    resolved: Mapping | CanonicalMemoryIdentity | None = None,
    metadata: Mapping | None = None,
) -> CanonicalMemoryIdentity:
    """Single AstrBot adapter SSOT resolving :class:`CanonicalMemoryIdentity` for all callers."""

    canonical, _ = _resolve_astrbot_memory_identity_parts(
        context,
        record_kind=record_kind,
        fallback_platform=fallback_platform,
        fallback_scope=fallback_scope,
        native_context=native_context,
        platform_inst=platform_inst,
        bridge=bridge,
        runtime=runtime,
        authority=authority,
        resolved=resolved,
        metadata=metadata,
    )
    return canonical


def resolve_astrbot_memory_identity_with_adapter(
    context,
    *,
    record_kind: str = "",
    fallback_platform: str = "",
    fallback_scope: str = "",
    native_context=None,
    platform_inst=None,
    bridge=None,
    runtime=None,
    authority=None,
    resolved: Mapping | CanonicalMemoryIdentity | None = None,
    metadata: Mapping | None = None,
) -> tuple[CanonicalMemoryIdentity, str]:
    """Resolve ``(CanonicalMemoryIdentity, adapter_platform_name)`` without redundant probing."""

    return _resolve_astrbot_memory_identity_parts(
        context,
        record_kind=record_kind,
        fallback_platform=fallback_platform,
        fallback_scope=fallback_scope,
        native_context=native_context,
        platform_inst=platform_inst,
        bridge=bridge,
        runtime=runtime,
        authority=authority,
        resolved=resolved,
        metadata=metadata,
    )


class AstrBotMemoryIdentityResolver:
    """Thin AstrBot implementation of the pure-domain :class:`MemoryIdentityResolver` protocol."""

    def __init__(self, native_context=None, *, bridge=None, runtime=None, authority=None):
        self._native_context = native_context
        self._bridge = bridge
        self._runtime = runtime
        self._authority = authority

    def resolve(
        self,
        context: object | None,
        *,
        record_kind: str = "",
        fallback_platform: str = "",
    ) -> CanonicalMemoryIdentity:
        return resolve_astrbot_memory_identity(
            context,
            record_kind=record_kind,
            fallback_platform=fallback_platform,
            native_context=self._native_context,
            bridge=self._bridge,
            runtime=self._runtime,
            authority=self._authority,
        )


__all__ = [
    "ADAPTER_PLATFORM_NAME_METADATA_PREFIX",
    "AstrBotMemoryIdentityResolver",
    "CanonicalMemoryIdentity",
    "FAIL_CLOSED_LIVE_SELF_ID_PLATFORMS",
    "MemoryIdentityResolver",
    "RUNTIME_SELF_ID_METADATA_PREFIX",
    "SCOPE_DIVERGENT_SELF_ID_PLATFORMS",
    "adapter_platform_name_storage_key",
    "bridge_adapter_platform_name",
    "bridge_runtime_self_id",
    "clean_concrete_runtime_self_id",
    "clean_runtime_self_id",
    "event_adapter_platform_name",
    "event_runtime_scope_kind",
    "event_runtime_self_id",
    "flush_bridge_identity_persistence",
    "is_fail_closed_live_platform",
    "is_main_thread_sync_sqlite_guard_error",
    "is_scope_divergent_platform",
    "lookup_bridge_cached_or_stored_runtime_self_id",
    "normalize_identity_scope_kind",
    "probe_platform_adapter_name",
    "probe_platform_dynamic_runtime_self_id",
    "probe_platform_runtime_self_id",
    "read_persisted_adapter_platform_name",
    "read_persisted_metadata",
    "read_persisted_runtime_self_id",
    "remember_bridge_runtime_self_id",
    "resolve_astrbot_adapter_platform_name",
    "resolve_astrbot_memory_identity",
    "resolve_astrbot_memory_identity_with_adapter",
    "resolve_astrbot_runtime_self_id",
    "resolve_canonical_memory_identity",
    "runtime_self_id_storage_key",
    "static_platform_runtime_self_id",
    "store_bridge_adapter_platform_name",
    "store_bridge_runtime_self_id",
    "write_persisted_metadata",
]
