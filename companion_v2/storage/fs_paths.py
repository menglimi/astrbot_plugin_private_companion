"""Cross-platform filesystem path helpers with Windows extended-length support.

Windows APIs default to the legacy 260-character MAX_PATH ceiling unless
LongPathsEnabled is explicitly configured. Content-addressed media files
(64-hex SHA-256 names under deeply nested plugin data directories) easily cross
260 characters, causing ``os.replace`` to raise ``FileNotFoundError`` (WinError 3)
and lose freshly generated paid media.

This pure-stdlib helper transparently applies the ``\\\\?\\`` (or ``\\\\?\\UNC\\``)
extended-length prefix on Windows, retries transient AV/sync file locks
(WinError 5/32/33), and provides atomic write/read/stat/unlink primitives.
"""

from __future__ import annotations

import os
from pathlib import Path
import stat
import tempfile
import time
from typing import Iterator

WINDOWS_LONG_PATH_THRESHOLD = 240
_TRANSIENT_WINERRORS = frozenset({5, 32, 33})
_DEFAULT_RETRY_DELAYS = (0.05, 0.1, 0.15)


def fs_path(path: Path | str, *, force_extended: bool = False, is_nt: bool | None = None) -> str:
    """Return a filesystem path string safe for >260-char paths on Windows."""
    raw = os.fspath(path)
    nt = (os.name == "nt") if is_nt is None else bool(is_nt)
    if not nt:
        return raw
    if raw.startswith("\\\\?\\") or raw.startswith("\\\\.\\"):
        return raw
    normalized = os.path.abspath(raw)
    if not force_extended and len(normalized) < WINDOWS_LONG_PATH_THRESHOLD:
        return normalized
    if normalized.startswith("\\\\"):
        return "\\\\?\\UNC\\" + normalized.lstrip("\\")
    return "\\\\?\\" + normalized


def ensure_dir(directory: Path | str, *, force_extended: bool = False) -> None:
    """Create *directory* and parents safely even beyond Windows MAX_PATH."""
    os.makedirs(fs_path(directory, force_extended=force_extended), exist_ok=True)


def path_stat(path: Path | str, *, force_extended: bool = False) -> os.stat_result | None:
    """Return ``os.stat`` result using extended-length path when needed, or ``None``."""
    try:
        return os.stat(fs_path(path, force_extended=force_extended))
    except FileNotFoundError:
        if os.name == "nt" and not force_extended:
            try:
                return os.stat(fs_path(path, force_extended=True))
            except FileNotFoundError:
                return None
        return None


def is_file_with_size(path: Path | str, expected_size: int) -> bool:
    """True when *path* exists as a regular file with exact byte size *expected_size*."""
    st = path_stat(path)
    return st is not None and stat.S_ISREG(st.st_mode) and st.st_size == expected_size


def read_file_bytes(path: Path | str) -> bytes:
    """Read all bytes from *path* with Windows extended-length fallback."""
    target = fs_path(path)
    try:
        with open(target, "rb") as handle:
            return handle.read()
    except FileNotFoundError:
        if os.name == "nt":
            extended = fs_path(path, force_extended=True)
            if extended != target:
                with open(extended, "rb") as handle:
                    return handle.read()
        raise


def remove_file(path: Path | str, *, retry_delays: tuple[float, ...] = _DEFAULT_RETRY_DELAYS) -> bool:
    """Unlink *path* with extended-length support and short Windows lock retry."""
    target = fs_path(path)
    for attempt in range(len(retry_delays) + 1):
        try:
            os.unlink(target)
            return True
        except FileNotFoundError:
            if os.name == "nt":
                extended = fs_path(path, force_extended=True)
                if extended != target:
                    try:
                        os.unlink(extended)
                        return True
                    except FileNotFoundError:
                        return False
            return False
        except OSError as error:
            winerr = getattr(error, "winerror", None)
            if winerr in _TRANSIENT_WINERRORS and attempt < len(retry_delays):
                time.sleep(retry_delays[attempt])
                continue
            raise
    return False


def _replace_with_retry(
    src: str,
    dst: str,
    *,
    retry_delays: tuple[float, ...] = _DEFAULT_RETRY_DELAYS,
) -> None:
    for attempt in range(len(retry_delays) + 1):
        try:
            os.replace(src, dst)
            return
        except OSError as error:
            winerr = getattr(error, "winerror", None)
            if winerr in _TRANSIENT_WINERRORS and attempt < len(retry_delays):
                time.sleep(retry_delays[attempt])
                continue
            raise


def atomic_write_bytes(
    target: Path | str,
    content: bytes,
    *,
    prefix: str = ".tmp-",
    suffix: str = ".tmp",
    skip_if_same_size: bool = True,
    retry_delays: tuple[float, ...] = _DEFAULT_RETRY_DELAYS,
) -> bool:
    """Atomically persist *content* to *target*, handling Windows MAX_PATH and AV locks.

    Returns ``True`` when the file was written/replaced and ``False`` when skipped
    because an identical-size regular file was already present.
    """
    target_path = Path(target)
    if skip_if_same_size and is_file_with_size(target_path, len(content)):
        return False
    use_extended = os.name == "nt" and len(os.path.abspath(os.fspath(target_path))) >= WINDOWS_LONG_PATH_THRESHOLD
    parent_str = fs_path(target_path.parent, force_extended=use_extended)
    target_str = fs_path(target_path, force_extended=use_extended)
    os.makedirs(parent_str, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=prefix, suffix=suffix, dir=parent_str)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        try:
            _replace_with_retry(tmp_name, target_str, retry_delays=retry_delays)
        except FileNotFoundError:
            if os.name == "nt" and not use_extended:
                ext_parent = fs_path(target_path.parent, force_extended=True)
                ext_target = fs_path(target_path, force_extended=True)
                ext_tmp = fs_path(tmp_name, force_extended=True)
                os.makedirs(ext_parent, exist_ok=True)
                _replace_with_retry(ext_tmp, ext_target, retry_delays=retry_delays)
            else:
                raise
    finally:
        try:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
        except OSError:
            pass
    return True


def iter_files_under(root: Path | str) -> Iterator[tuple[str, str]]:
    """Yield ``(rel_posix_path, fs_full_path)`` for every file under *root* safely."""
    root_str = fs_path(root)
    if not os.path.isdir(root_str):
        if os.name == "nt":
            ext_root = fs_path(root, force_extended=True)
            if os.path.isdir(ext_root):
                root_str = ext_root
            else:
                return
        else:
            return
    for dirpath, _dirnames, filenames in os.walk(root_str):
        rel_dir = os.path.relpath(dirpath, root_str)
        for filename in filenames:
            full = os.path.join(dirpath, filename)
            rel = filename if rel_dir in ("", ".") else os.path.join(rel_dir, filename)
            yield rel.replace("\\", "/"), full
