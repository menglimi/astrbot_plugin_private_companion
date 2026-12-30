"""Hardware-adaptive SQLite PRAGMA profiles shared by V2 main and sidecar stores."""

from __future__ import annotations

import atexit
import ctypes
from dataclasses import dataclass
import logging
import os
from pathlib import Path
import sqlite3
import sys
from threading import Event, Lock, Thread

from companion_v2.storage.wal_probe import (
    DEFAULT_JOURNAL_MODE,
    VALID_JOURNAL_MODES,
    apply_safe_journal_mode,
    normalize_journal_mode,
)

logger = logging.getLogger(__name__)


_GIB = 1024 * 1024 * 1024
_MIB = 1024 * 1024
LOW_MEMORY_THRESHOLD_BYTES = int(2.5 * _GIB)
HIGH_MEMORY_THRESHOLD_BYTES = 6 * _GIB
ULTRA_MEMORY_THRESHOLD_BYTES = 12 * _GIB
VALID_SYNCHRONOUS_MODES = frozenset(("NORMAL", "FULL"))
# Linux cgroup v1 reports an effectively unlimited sentinel near 2^63 - 4096.
_CGROUP_UNLIMITED_THRESHOLD = 1 << 60
_CGROUP_V2_MEMORY_MAX = Path("/sys/fs/cgroup/memory.max")
_CGROUP_V1_MEMORY_LIMIT = Path("/sys/fs/cgroup/memory/memory.limit_in_bytes")

_ACTIVE_PROFILE_LOCK = Lock()
_ACTIVE_PROFILE: "SqliteTuningProfile | None" = None


@dataclass(frozen=True, slots=True)
class SqliteTuningProfile:
    """SQLite cache, mmap, WAL, synchronous, and reader-pool limits."""

    tier: str
    reader_pool_size: int
    cache_size_kib: int
    mmap_size: int
    sidecar_cache_size_kib: int
    sidecar_mmap_size: int
    reader_cache_size_kib: int = 0
    journal_size_limit: int = 32 * _MIB
    synchronous: str = "NORMAL"
    journal_mode: str = DEFAULT_JOURNAL_MODE
    wal_autocheckpoint: int = 0
    busy_timeout_ms: int = 5000

    def effective_reader_cache_size_kib(self) -> int:
        return self.reader_cache_size_kib if self.reader_cache_size_kib > 0 else self.cache_size_kib

    def effective_synchronous(self) -> str:
        mode = str(self.synchronous or "NORMAL").upper()
        return mode if mode in VALID_SYNCHRONOUS_MODES else "NORMAL"

    def effective_journal_mode(self) -> str:
        return normalize_journal_mode(self.journal_mode, default=DEFAULT_JOURNAL_MODE)


_LOW_MEMORY_PROFILE = SqliteTuningProfile(
    tier="low",
    reader_pool_size=4,
    cache_size_kib=8192,
    reader_cache_size_kib=8192,
    mmap_size=0,
    sidecar_cache_size_kib=4096,
    sidecar_mmap_size=0,
    journal_size_limit=16 * _MIB,
    wal_autocheckpoint=0,
    busy_timeout_ms=8000,
)
# Hosts with <6 GiB RAM (including 4C4G VPS hosts reporting ~3.6 GiB usable RAM)
# keep mmap_size=0 and wal_autocheckpoint=0 so low-IOPS cloud disks never trigger
# synchronous page-fault stalls or write-path checkpoint spikes.
_MEDIUM_MEMORY_PROFILE = SqliteTuningProfile(
    tier="medium",
    reader_pool_size=6,
    cache_size_kib=32768,
    reader_cache_size_kib=16384,
    mmap_size=0,
    sidecar_cache_size_kib=8192,
    sidecar_mmap_size=0,
    journal_size_limit=32 * _MIB,
    wal_autocheckpoint=0,
    busy_timeout_ms=8000,
)
_HIGH_MEMORY_PROFILE = SqliteTuningProfile(
    tier="high",
    reader_pool_size=8,
    cache_size_kib=65536,
    reader_cache_size_kib=65536,
    mmap_size=256 * _MIB,
    sidecar_cache_size_kib=16384,
    sidecar_mmap_size=128 * _MIB,
    journal_size_limit=64 * _MIB,
)
_ULTRA_MEMORY_PROFILE = SqliteTuningProfile(
    tier="ultra",
    reader_pool_size=12,
    cache_size_kib=131072,
    reader_cache_size_kib=65536,
    mmap_size=1024 * _MIB,
    sidecar_cache_size_kib=32768,
    sidecar_mmap_size=256 * _MIB,
    journal_size_limit=64 * _MIB,
)


def _detect_windows_memory_bytes() -> int | None:
    class _MemoryStatusEx(ctypes.Structure):
        _fields_ = [
            ("dwLength", ctypes.c_ulong),
            ("dwMemoryLoad", ctypes.c_ulong),
            ("ullTotalPhys", ctypes.c_ulonglong),
            ("ullAvailPhys", ctypes.c_ulonglong),
            ("ullTotalPageFile", ctypes.c_ulonglong),
            ("ullAvailPageFile", ctypes.c_ulonglong),
            ("ullTotalVirtual", ctypes.c_ulonglong),
            ("ullAvailVirtual", ctypes.c_ulonglong),
            ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
        ]

    try:
        status = _MemoryStatusEx()
        status.dwLength = ctypes.sizeof(_MemoryStatusEx)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
            total = int(status.ullTotalPhys)
            return total if total > 0 else None
    except Exception:
        return None
    return None


def _detect_proc_meminfo_bytes() -> int | None:
    try:
        with open("/proc/meminfo", "r", encoding="ascii", errors="ignore") as handle:
            for line in handle:
                if line.startswith("MemTotal:"):
                    parts = line.split()
                    if len(parts) >= 2 and parts[1].isdigit():
                        total = int(parts[1]) * 1024
                        return total if total > 0 else None
                    break
    except OSError:
        return None
    return None


def _detect_posix_sysconf_bytes() -> int | None:
    sysconf = getattr(os, "sysconf", None)
    if not callable(sysconf):
        return None
    try:
        page_size = int(sysconf("SC_PAGE_SIZE"))
        pages = int(sysconf("SC_PHYS_PAGES"))
        total = page_size * pages
        return total if total > 0 else None
    except (OSError, ValueError):
        return None


def _read_cgroup_limit_file(path: Path) -> int | None:
    try:
        raw = path.read_text(encoding="ascii", errors="ignore").strip()
    except OSError:
        return None
    if not raw or raw == "max" or not raw.isdigit():
        return None
    limit = int(raw)
    if limit <= 0 or limit >= _CGROUP_UNLIMITED_THRESHOLD:
        return None
    return limit


def detect_cgroup_memory_limit_bytes(
    *,
    v2_path: Path | None = None,
    v1_path: Path | None = None,
) -> int | None:
    """Return Linux container cgroup memory limit in bytes, or None if unconstrained."""
    if sys.platform == "win32" and v2_path is None and v1_path is None:
        return None
    for candidate in (v2_path or _CGROUP_V2_MEMORY_MAX, v1_path or _CGROUP_V1_MEMORY_LIMIT):
        limit = _read_cgroup_limit_file(candidate)
        if limit is not None:
            return limit
    return None


def detect_host_memory_bytes() -> int | None:
    """Return raw host physical RAM in bytes without container cgroup clamping."""
    if sys.platform == "win32":
        return _detect_windows_memory_bytes()
    total = _detect_proc_meminfo_bytes()
    if total is not None:
        return total
    return _detect_posix_sysconf_bytes()


def detect_total_memory_bytes() -> int | None:
    """Return effective available RAM in bytes (min of host RAM and cgroup limit)."""
    host = detect_host_memory_bytes()
    cgroup = detect_cgroup_memory_limit_bytes()
    if host is not None and cgroup is not None:
        return min(host, cgroup)
    return cgroup if cgroup is not None else host


def set_active_sqlite_tuning_profile(profile: SqliteTuningProfile | None) -> None:
    """Register the active process-wide SQLite tuning profile for main & sidecar stores."""
    global _ACTIVE_PROFILE
    with _ACTIVE_PROFILE_LOCK:
        _ACTIVE_PROFILE = profile


def active_sqlite_tuning_profile() -> SqliteTuningProfile:
    """Return the active configured SQLite profile, or auto-detect from host hardware."""
    with _ACTIVE_PROFILE_LOCK:
        if _ACTIVE_PROFILE is not None:
            return _ACTIVE_PROFILE
    return tuning_profile()


def clear_active_sqlite_tuning_profile() -> None:
    """Reset the active profile back to hardware auto-detection (primarily for tests)."""
    set_active_sqlite_tuning_profile(None)


def detect_cpu_count() -> int:
    """Return available logical CPU count, defaulting conservatively to 2."""
    try:
        count = os.cpu_count()
        return int(count) if count and count > 0 else 2
    except Exception:
        return 2


def tuning_profile(
    total_memory_bytes: int | None = None,
    *,
    cpu_count: int | None = None,
    low_io: bool = False,
) -> SqliteTuningProfile:
    """Select SQLite cache, mmap, WAL, and reader-pool limits for host RAM, CPU, and disk IO."""
    if total_memory_bytes is None:
        total_memory_bytes = detect_total_memory_bytes()
    if low_io:
        return SqliteTuningProfile(
            tier="low_io",
            reader_pool_size=3,
            cache_size_kib=16384,
            reader_cache_size_kib=8192,
            mmap_size=0,
            sidecar_cache_size_kib=4096,
            sidecar_mmap_size=0,
            journal_size_limit=16 * _MIB,
            wal_autocheckpoint=0,
            busy_timeout_ms=8000,
        )
    if total_memory_bytes is None or total_memory_bytes < LOW_MEMORY_THRESHOLD_BYTES:
        return _LOW_MEMORY_PROFILE
    cpus = detect_cpu_count() if cpu_count is None else max(1, int(cpu_count))
    if total_memory_bytes < HIGH_MEMORY_THRESHOLD_BYTES:
        return _MEDIUM_MEMORY_PROFILE
    if total_memory_bytes <= ULTRA_MEMORY_THRESHOLD_BYTES:
        pool_size = min(10, max(6, cpus))
        if pool_size == _HIGH_MEMORY_PROFILE.reader_pool_size:
            return _HIGH_MEMORY_PROFILE
        return SqliteTuningProfile(
            tier=_HIGH_MEMORY_PROFILE.tier,
            reader_pool_size=pool_size,
            cache_size_kib=_HIGH_MEMORY_PROFILE.cache_size_kib,
            reader_cache_size_kib=_HIGH_MEMORY_PROFILE.reader_cache_size_kib,
            mmap_size=_HIGH_MEMORY_PROFILE.mmap_size,
            sidecar_cache_size_kib=_HIGH_MEMORY_PROFILE.sidecar_cache_size_kib,
            sidecar_mmap_size=_HIGH_MEMORY_PROFILE.sidecar_mmap_size,
            journal_size_limit=_HIGH_MEMORY_PROFILE.journal_size_limit,
        )
    pool_size = min(16, max(8, cpus))
    if pool_size == _ULTRA_MEMORY_PROFILE.reader_pool_size:
        return _ULTRA_MEMORY_PROFILE
    return SqliteTuningProfile(
        tier=_ULTRA_MEMORY_PROFILE.tier,
        reader_pool_size=pool_size,
        cache_size_kib=_ULTRA_MEMORY_PROFILE.cache_size_kib,
        reader_cache_size_kib=_ULTRA_MEMORY_PROFILE.reader_cache_size_kib,
        mmap_size=_ULTRA_MEMORY_PROFILE.mmap_size,
        sidecar_cache_size_kib=_ULTRA_MEMORY_PROFILE.sidecar_cache_size_kib,
        sidecar_mmap_size=_ULTRA_MEMORY_PROFILE.sidecar_mmap_size,
        journal_size_limit=_ULTRA_MEMORY_PROFILE.journal_size_limit,
    )


_SAFE_FALLBACK_WAL_AUTOCHECKPOINT = 1000


def _is_file_db_path(db_path: Path | str | None) -> Path | None:
    if db_path is None:
        return None
    raw = str(db_path).strip()
    if not raw or raw == ":memory:" or raw.startswith("file::memory:"):
        return None
    return Path(raw).resolve(strict=False)


def _resolve_connection_db_path(
    connection: sqlite3.Connection,
    db_path: Path | str | None,
) -> Path | None:
    resolved = _is_file_db_path(db_path)
    if resolved is not None:
        return resolved
    try:
        rows = connection.execute("PRAGMA database_list").fetchall()
    except sqlite3.Error:
        return None
    for row in rows:
        if len(row) >= 3 and str(row[1]).lower() == "main":
            return _is_file_db_path(row[2])
    return None


def apply_sidecar_pragmas(
    connection: sqlite3.Connection,
    *,
    profile: SqliteTuningProfile | None = None,
    enable_wal: bool = False,
    read_only: bool = False,
    busy_timeout_ms: int | None = None,
    foreign_keys: bool = False,
    db_path: Path | str | None = None,
    background_checkpointer: bool | None = None,
) -> None:
    """Apply WAL-safe, hardware-adaptive PRAGMAs to a sidecar SQLite connection."""
    selected = profile or active_sqlite_tuning_profile()
    effective_busy = selected.busy_timeout_ms if busy_timeout_ms is None else int(busy_timeout_ms)
    if foreign_keys:
        connection.execute("PRAGMA foreign_keys = ON")
    if effective_busy is not None:
        connection.execute(f"PRAGMA busy_timeout = {int(effective_busy)}")
    if enable_wal:
        resolved_path = _resolve_connection_db_path(connection, db_path)
        apply_safe_journal_mode(
            connection,
            db_path=resolved_path or db_path,
            requested_mode=selected.effective_journal_mode(),
        )
        wal_pages = int(selected.wal_autocheckpoint)
        if wal_pages == 0:
            if background_checkpointer is False:
                wal_pages = _SAFE_FALLBACK_WAL_AUTOCHECKPOINT
            elif resolved_path is not None:
                register_sidecar_wal_path(resolved_path, profile=selected)
                wal_pages = 0
            elif background_checkpointer is True:
                wal_pages = 0
            else:
                # Never disable automatic WAL checkpointing without an active background checkpointer
                # (e.g. in-memory or temporary connections without a filesystem path).
                wal_pages = _SAFE_FALLBACK_WAL_AUTOCHECKPOINT
        connection.execute(f"PRAGMA wal_autocheckpoint = {wal_pages}")
    connection.execute(f"PRAGMA synchronous = {selected.effective_synchronous()}")
    connection.execute(f"PRAGMA cache_size = -{int(selected.sidecar_cache_size_kib)}")
    connection.execute(f"PRAGMA mmap_size = {int(selected.sidecar_mmap_size)}")
    connection.execute("PRAGMA temp_store = MEMORY")
    if not read_only:
        connection.execute(f"PRAGMA journal_size_limit = {int(selected.journal_size_limit)}")
    else:
        connection.execute("PRAGMA query_only = ON")


class BackgroundPassiveCheckpointer:
    """Dedicated daemon thread running non-blocking ``PRAGMA wal_checkpoint(PASSIVE)``.

    Pairs with ``wal_autocheckpoint = 0`` on low-RAM / low-IOPS hosts so normal write
    transactions never stall on synchronous WAL flushes, while WAL growth stays bounded
    in the background off the asyncio event loop.
    """

    def __init__(
        self,
        db_path: Path | str,
        *,
        interval_seconds: float = 45.0,
        profile: SqliteTuningProfile | None = None,
    ) -> None:
        self._db_path = Path(db_path)
        self._interval = max(1.0, float(interval_seconds))
        self._profile = profile
        self._stop = Event()
        self._wake = Event()
        self._lock = Lock()
        self._thread: Thread | None = None
        self._runs = 0
        self._last_result: tuple[int, int, int] | None = None

    @property
    def runs(self) -> int:
        return self._runs

    @property
    def last_result(self) -> tuple[int, int, int] | None:
        return self._last_result

    def start(self) -> None:
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._stop.clear()
            self._wake.clear()
            worker = Thread(
                target=self._loop,
                name=f"v2-wal-passive-{self._db_path.stem[:20]}",
                daemon=True,
            )
            self._thread = worker
            worker.start()

    def request_checkpoint(self) -> None:
        self._wake.set()

    def stop(self, *, timeout: float = 2.0) -> None:
        self._stop.set()
        self._wake.set()
        with self._lock:
            worker = self._thread
            self._thread = None
        if worker is not None and worker.is_alive():
            worker.join(timeout=max(0.1, float(timeout)))

    def run_once(self) -> tuple[int, int, int]:
        """Run one non-blocking ``PRAGMA wal_checkpoint(PASSIVE)`` on a fresh connection."""
        selected = self._profile or active_sqlite_tuning_profile()
        conn: sqlite3.Connection | None = None
        try:
            # Open via mode=rw URI so a concurrently deleted DB never recreates a 0-byte ghost file.
            db_uri = f"{self._db_path.resolve(strict=False).as_uri()}?mode=rw"
            conn = sqlite3.connect(db_uri, uri=True, timeout=0.5, isolation_level=None)
            conn.execute("PRAGMA busy_timeout = 500")
            conn.execute(f"PRAGMA synchronous = {selected.effective_synchronous()}")
            conn.execute(f"PRAGMA journal_size_limit = {int(selected.journal_size_limit)}")
            row = conn.execute("PRAGMA wal_checkpoint(PASSIVE)").fetchone()
            result = tuple(int(v) for v in row) if row is not None else (0, -1, -1)
            self._runs += 1
            self._last_result = result
            return result
        except sqlite3.Error as exc:
            logger.debug("background passive checkpoint skipped path=%s err=%s", self._db_path.name, exc)
            return (1, -1, -1)
        finally:
            if conn is not None:
                try:
                    conn.close()
                except sqlite3.Error:
                    pass

    def _loop(self) -> None:
        while not self._stop.is_set():
            self._wake.wait(timeout=self._interval)
            self._wake.clear()
            if self._stop.is_set():
                break
            self.run_once()


class SidecarPassiveCheckpointerPool:
    """Single shared daemon thread periodically running PASSIVE checkpoints for all WAL sidecars."""

    def __init__(self, *, interval_seconds: float = 45.0) -> None:
        self._interval = max(1.0, float(interval_seconds))
        self._lock = Lock()
        self._stop = Event()
        self._wake = Event()
        self._paths: dict[Path, SqliteTuningProfile | None] = {}
        self._thread: Thread | None = None
        self._runs = 0

    def register(self, db_path: Path | str, *, profile: SqliteTuningProfile | None = None) -> Path:
        resolved = Path(db_path).resolve(strict=False)
        with self._lock:
            self._paths[resolved] = profile
            if self._thread is None or not self._thread.is_alive():
                self._stop.clear()
                self._wake.clear()
                worker = Thread(
                    target=self._loop,
                    name="v2-sidecar-wal-passive",
                    daemon=True,
                )
                self._thread = worker
                worker.start()
        return resolved

    def unregister(self, db_path: Path | str) -> None:
        resolved = Path(db_path).resolve(strict=False)
        with self._lock:
            self._paths.pop(resolved, None)

    def registered_paths(self) -> tuple[Path, ...]:
        with self._lock:
            return tuple(self._paths.keys())

    def run_once(self) -> dict[Path, tuple[int, int, int]]:
        with self._lock:
            items = list(self._paths.items())
        results: dict[Path, tuple[int, int, int]] = {}
        stale: list[Path] = []
        for path, profile in items:
            if not path.is_file():
                stale.append(path)
                continue
            wal_file = Path(f"{path}-wal")
            if not wal_file.is_file():
                continue
            helper = BackgroundPassiveCheckpointer(path, profile=profile)
            results[path] = helper.run_once()
        if stale:
            with self._lock:
                for path in stale:
                    self._paths.pop(path, None)
        self._runs += 1
        return results

    def stop(self, *, timeout: float = 2.0) -> None:
        self._stop.set()
        self._wake.set()
        with self._lock:
            worker = self._thread
            self._thread = None
            self._paths.clear()
        if worker is not None and worker.is_alive():
            worker.join(timeout=max(0.1, float(timeout)))

    def _loop(self) -> None:
        while not self._stop.is_set():
            self._wake.wait(timeout=self._interval)
            self._wake.clear()
            if self._stop.is_set():
                break
            self.run_once()


_SIDECAR_CHECKPOINTER_POOL = SidecarPassiveCheckpointerPool()
atexit.register(_SIDECAR_CHECKPOINTER_POOL.stop)


def register_sidecar_wal_path(
    db_path: Path | str,
    *,
    profile: SqliteTuningProfile | None = None,
) -> Path:
    """Register a WAL-mode sidecar SQLite database for background PASSIVE checkpointing."""
    return _SIDECAR_CHECKPOINTER_POOL.register(db_path, profile=profile)


def unregister_sidecar_wal_path(db_path: Path | str) -> None:
    """Remove a sidecar SQLite path from the background PASSIVE checkpoint pool."""
    _SIDECAR_CHECKPOINTER_POOL.unregister(db_path)


def registered_sidecar_wal_paths() -> tuple[Path, ...]:
    """Return currently registered WAL sidecar paths managed by the background checkpointer."""
    return _SIDECAR_CHECKPOINTER_POOL.registered_paths()


def run_sidecar_passive_checkpoints_once() -> dict[Path, tuple[int, int, int]]:
    """Run one non-blocking PASSIVE checkpoint pass over all registered WAL sidecars."""
    return _SIDECAR_CHECKPOINTER_POOL.run_once()


def stop_sidecar_checkpointers(*, timeout: float = 2.0) -> None:
    """Stop the shared sidecar background checkpointer daemon cleanly."""
    _SIDECAR_CHECKPOINTER_POOL.stop(timeout=timeout)
