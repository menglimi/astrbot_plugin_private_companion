"""SQLite WAL filesystem safety probe with automatic DELETE fallback.

Pure-domain storage utility (zero AstrBot / host imports). Probes whether a
target database directory safely supports SQLite Write-Ahead Logging (WAL) and
SHM shared-memory locks. On container mounts, NFS/SMB/CIFS/9p/UNC network
shares, or any filesystem where WAL fails to activate or fails a live
writer+reader probe, it automatically degrades to ``DELETE`` journal mode and
records a structured diagnostic snapshot for performance tuning UIs.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import os
from pathlib import Path
import sqlite3
import sys
from threading import Lock
import uuid


VALID_JOURNAL_MODES = frozenset(("AUTO", "WAL", "DELETE"))
DEFAULT_JOURNAL_MODE = "AUTO"

_NETWORK_FS_TYPES = frozenset(
    {
        "nfs",
        "nfs4",
        "cifs",
        "smb",
        "smb2",
        "smb3",
        "smbfs",
        "fuse.sshfs",
        "sshfs",
        "9p",
        "vboxsf",
        "davfs",
        "fuse.rclone",
        "glusterfs",
        "ceph",
    }
)


@dataclass(frozen=True, slots=True)
class WalProbeResult:
    """Outcome of probing SQLite WAL safety for one storage directory."""

    requested_mode: str
    effective_mode: str
    wal_safe: bool
    fallback_triggered: bool
    reason: str
    filesystem_hint: str = "local"
    probed_path: str = ""
    checked_at: str = ""

    def to_dict(self) -> dict[str, object]:
        return {
            "requested_mode": self.requested_mode,
            "effective_mode": self.effective_mode,
            "wal_safe": self.wal_safe,
            "fallback_triggered": self.fallback_triggered,
            "reason": self.reason,
            "filesystem_hint": self.filesystem_hint,
            "probed_path": self.probed_path,
            "checked_at": self.checked_at,
            "badge": (
                "WAL"
                if self.effective_mode == "WAL"
                else ("已自动降级 DELETE" if self.fallback_triggered else "DELETE")
            ),
        }


_PROBE_CACHE_LOCK = Lock()
_PROBE_CACHE: dict[tuple[str, str], WalProbeResult] = {}
_LAST_PROBE_RESULT: WalProbeResult | None = None


def normalize_journal_mode(mode: object, *, default: str = DEFAULT_JOURNAL_MODE) -> str:
    """Normalize a requested journal mode into ``AUTO``, ``WAL``, or ``DELETE``."""
    raw = str(mode or "").strip().upper()
    if raw in VALID_JOURNAL_MODES:
        return raw
    fallback = str(default or DEFAULT_JOURNAL_MODE).strip().upper()
    return fallback if fallback in VALID_JOURNAL_MODES else DEFAULT_JOURNAL_MODE


def detect_filesystem_hint(
    target_path: Path | str,
    *,
    proc_mounts_path: Path | str | None = None,
) -> str:
    """Best-effort filesystem classification for WAL risk awareness (never raises)."""
    raw_str = str(target_path or "")
    if raw_str.startswith("\\\\") or raw_str.startswith("//"):
        return "network_unc"
    try:
        resolved = Path(target_path).resolve()
    except OSError:
        resolved = Path(raw_str)
    if sys.platform != "win32" or proc_mounts_path is not None:
        mounts_file = Path(proc_mounts_path) if proc_mounts_path is not None else Path("/proc/mounts")
        try:
            text = mounts_file.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            return "local"
        resolved_str = str(resolved)
        best_len = -1
        best_fs = "local"
        for line in text.splitlines():
            parts = line.split()
            if len(parts) < 3:
                continue
            mount_point = parts[1].replace("\\040", " ")
            fs_type = parts[2].strip().lower()
            if resolved_str == mount_point or resolved_str.startswith(
                mount_point.rstrip("/") + "/"
            ) or mount_point == "/":
                if len(mount_point) > best_len:
                    best_len = len(mount_point)
                    best_fs = fs_type
        if best_fs in _NETWORK_FS_TYPES:
            return f"network:{best_fs}"
        return best_fs or "local"
    return "local"


def _cleanup_probe_files(probe_db: Path) -> None:
    for suffix in ("", "-wal", "-shm", "-journal"):
        candidate = Path(str(probe_db) + suffix)
        try:
            if candidate.exists():
                candidate.unlink()
        except OSError:
            pass


def _live_probe_wal_directory(directory: Path, *, timeout_seconds: float = 2.0) -> tuple[bool, str]:
    """Run an isolated temporary SQLite WAL write + concurrent read probe."""
    probe_db = directory / f".pc_wal_probe_{os.getpid()}_{uuid.uuid4().hex[:8]}.sqlite3"
    writer: sqlite3.Connection | None = None
    reader: sqlite3.Connection | None = None
    try:
        directory.mkdir(parents=True, exist_ok=True)
        writer = sqlite3.connect(str(probe_db), timeout=max(0.2, float(timeout_seconds)))
        writer.execute("PRAGMA busy_timeout = 1000")
        row = writer.execute("PRAGMA journal_mode = WAL").fetchone()
        active_mode = str(row[0]).strip().upper() if row and row[0] is not None else ""
        if active_mode != "WAL":
            return False, f"文件系统不支持 WAL（SQLite 返回 {active_mode or 'unknown'}），已自动降级为 DELETE。"
        writer.execute("CREATE TABLE IF NOT EXISTS _wal_probe (id INTEGER PRIMARY KEY, val TEXT)")
        writer.execute("INSERT INTO _wal_probe(id, val) VALUES (1, 'ok')")
        writer.commit()

        reader = sqlite3.connect(str(probe_db), timeout=max(0.2, float(timeout_seconds)))
        reader.execute("PRAGMA busy_timeout = 1000")
        fetched = reader.execute("SELECT val FROM _wal_probe WHERE id = 1").fetchone()
        if fetched is None or fetched[0] != "ok":
            return False, "WAL 并发读取校验未返回预期记录，已自动降级为 DELETE。"
        writer.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        return True, "本地目录通过 SQLite WAL 写入与并发读取实测，已启用 WAL 日志模式。"
    except (sqlite3.Error, OSError) as exc:
        return (
            False,
            f"SQLite WAL 实测失败（{type(exc).__name__}），为防网络盘/容器挂载损库已自动降级为 DELETE。",
        )
    finally:
        for conn in (reader, writer):
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass
        _cleanup_probe_files(probe_db)


def probe_sqlite_wal_safety(
    db_path: Path | str,
    *,
    requested_mode: str = DEFAULT_JOURNAL_MODE,
    timeout_seconds: float = 2.0,
    use_cache: bool = True,
    proc_mounts_path: Path | str | None = None,
) -> WalProbeResult:
    """Probe SQLite WAL safety for ``db_path`` and return a cached diagnostic result."""
    global _LAST_PROBE_RESULT

    normalized = normalize_journal_mode(requested_mode)
    path_obj = Path(db_path)
    target_dir = path_obj if (path_obj.exists() and path_obj.is_dir()) else path_obj.parent
    try:
        cache_dir = str(target_dir.resolve())
    except OSError:
        cache_dir = str(target_dir)
    cache_key = (cache_dir, normalized)

    if use_cache:
        with _PROBE_CACHE_LOCK:
            cached = _PROBE_CACHE.get(cache_key)
            if cached is not None:
                _LAST_PROBE_RESULT = cached
                return cached

    checked_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    fs_hint = detect_filesystem_hint(target_dir, proc_mounts_path=proc_mounts_path)

    if normalized == "DELETE":
        result = WalProbeResult(
            requested_mode="DELETE",
            effective_mode="DELETE",
            wal_safe=False,
            fallback_triggered=False,
            reason="已按配置显式使用 DELETE 日志模式（未启用 WAL 探测，最稳妥兼容网络盘/慢盘）。",
            filesystem_hint=fs_hint,
            probed_path=cache_dir,
            checked_at=checked_at,
        )
    elif fs_hint.startswith("network"):
        if normalized == "AUTO":
            result = WalProbeResult(
                requested_mode="AUTO",
                effective_mode="DELETE",
                wal_safe=False,
                fallback_triggered=True,
                reason=f"检测到网络/容器远程挂载（{fs_hint}），WAL 共享内存锁不可靠，已自动降级为 DELETE。",
                filesystem_hint=fs_hint,
                probed_path=cache_dir,
                checked_at=checked_at,
            )
        else:
            ok, reason = _live_probe_wal_directory(target_dir, timeout_seconds=timeout_seconds)
            result = WalProbeResult(
                requested_mode="WAL",
                effective_mode="WAL" if ok else "DELETE",
                wal_safe=ok,
                fallback_triggered=not ok,
                reason=(
                    f"检测到远程挂载（{fs_hint}），但显式 WAL 实测通过；若出现锁冲突请改用 AUTO 或 DELETE。"
                    if ok
                    else reason
                ),
                filesystem_hint=fs_hint,
                probed_path=cache_dir,
                checked_at=checked_at,
            )
    else:
        ok, reason = _live_probe_wal_directory(target_dir, timeout_seconds=timeout_seconds)
        result = WalProbeResult(
            requested_mode=normalized,
            effective_mode="WAL" if ok else "DELETE",
            wal_safe=ok,
            fallback_triggered=not ok,
            reason=reason,
            filesystem_hint=fs_hint,
            probed_path=cache_dir,
            checked_at=checked_at,
        )

    with _PROBE_CACHE_LOCK:
        if use_cache:
            _PROBE_CACHE[cache_key] = result
        _LAST_PROBE_RESULT = result
    return result


def apply_safe_journal_mode(
    connection: sqlite3.Connection,
    *,
    db_path: Path | str | None = None,
    requested_mode: str = DEFAULT_JOURNAL_MODE,
    use_cache: bool = True,
) -> WalProbeResult:
    """Apply safe ``WAL`` or ``DELETE`` journal mode to an open SQLite connection."""
    global _LAST_PROBE_RESULT
    normalized = normalize_journal_mode(requested_mode)
    if db_path is not None and str(db_path) != ":memory:":
        probe = probe_sqlite_wal_safety(db_path, requested_mode=normalized, use_cache=use_cache)
        target_mode = probe.effective_mode
    else:
        target_mode = "DELETE" if normalized == "DELETE" else "WAL"
        probe = WalProbeResult(
            requested_mode=normalized,
            effective_mode=target_mode,
            wal_safe=(target_mode == "WAL"),
            fallback_triggered=False,
            reason=f"已设置 SQLite 日志模式为 {target_mode}。",
            filesystem_hint="memory" if str(db_path or "") == ":memory:" else "local",
            probed_path=str(db_path or ""),
            checked_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        )

    try:
        current = connection.execute("PRAGMA journal_mode").fetchone()
        current_mode = str(current[0]).strip().upper() if current and current[0] is not None else ""
        if current_mode != target_mode:
            row = connection.execute(f"PRAGMA journal_mode = {target_mode}").fetchone()
            actual = str(row[0]).strip().upper() if row and row[0] is not None else ""
            if target_mode == "WAL" and actual != "WAL":
                connection.execute("PRAGMA journal_mode = DELETE")
                probe = WalProbeResult(
                    requested_mode=normalized,
                    effective_mode="DELETE",
                    wal_safe=False,
                    fallback_triggered=True,
                    reason=f"运行时切换 WAL 返回 {actual or 'unknown'}，已自动降级为 DELETE。",
                    filesystem_hint=probe.filesystem_hint,
                    probed_path=probe.probed_path,
                    checked_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                )
    except sqlite3.Error as exc:
        if target_mode == "WAL":
            try:
                connection.execute("PRAGMA journal_mode = DELETE")
            except sqlite3.Error:
                pass
            probe = WalProbeResult(
                requested_mode=normalized,
                effective_mode="DELETE",
                wal_safe=False,
                fallback_triggered=True,
                reason=f"运行时启用 WAL 异常（{type(exc).__name__}），已自动降级为 DELETE。",
                filesystem_hint=probe.filesystem_hint,
                probed_path=probe.probed_path,
                checked_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
            )

    with _PROBE_CACHE_LOCK:
        _LAST_PROBE_RESULT = probe
    return probe


def active_wal_probe_diagnostic() -> dict[str, object] | None:
    """Return the most recent WAL probe diagnostic payload for tuning UIs."""
    with _PROBE_CACHE_LOCK:
        return _LAST_PROBE_RESULT.to_dict() if _LAST_PROBE_RESULT is not None else None


def clear_wal_probe_cache() -> None:
    """Clear cached WAL probe entries (primarily for tests)."""
    global _LAST_PROBE_RESULT
    with _PROBE_CACHE_LOCK:
        _PROBE_CACHE.clear()
        _LAST_PROBE_RESULT = None


__all__ = [
    "DEFAULT_JOURNAL_MODE",
    "VALID_JOURNAL_MODES",
    "WalProbeResult",
    "active_wal_probe_diagnostic",
    "apply_safe_journal_mode",
    "clear_wal_probe_cache",
    "detect_filesystem_hint",
    "normalize_journal_mode",
    "probe_sqlite_wal_safety",
]
