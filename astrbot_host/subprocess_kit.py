"""Host subprocess toolkit façade: re-exports core primitives and resolves media binaries."""

from __future__ import annotations

import os
from pathlib import Path
import shutil
import threading
from typing import Iterable

from companion_v2.foundation.subprocess_kit import (
    ManagedAsyncProcess,
    SafeTemporaryDirectory,
    SubprocessOutcome,
    WindowsProcessJob,
    atomic_replace_win_safe,
    hidden_subprocess_kwargs,
    rmtree_win_safe,
    run_managed_subprocess_async,
    run_managed_subprocess_sync,
    spawn_managed_subprocess_async,
    terminate_process_tree_async,
    terminate_process_tree_sync,
    unlink_win_safe,
)

__all__ = [
    "ManagedAsyncProcess",
    "SafeTemporaryDirectory",
    "SubprocessOutcome",
    "WindowsProcessJob",
    "atomic_replace_win_safe",
    "hidden_subprocess_kwargs",
    "resolve_media_binary",
    "rmtree_win_safe",
    "run_managed_subprocess_async",
    "run_managed_subprocess_sync",
    "spawn_managed_subprocess_async",
    "terminate_process_tree_async",
    "terminate_process_tree_sync",
    "unlink_win_safe",
]

_BINARY_CACHE_LOCK = threading.Lock()
_BINARY_CACHE: dict[str, str] = {}


def _astrbot_tools_bin() -> Path | None:
    try:
        from astrbot.core.utils.astrbot_path import get_astrbot_data_path

        return Path(get_astrbot_data_path()) / "tools" / "bin"
    except Exception:
        return None


def resolve_media_binary(
    name: str,
    *,
    extra_dirs: Iterable[str | Path] = (),
    use_cache: bool = True,
) -> str | None:
    """Resolve ``ffmpeg``/``ffplay``/``ffprobe`` across AstrBot tools/bin and PATH."""
    base = str(name or "").strip()
    if not base:
        return None
    filename = f"{base}.exe" if (os.name == "nt" and not base.lower().endswith(".exe")) else base
    extra_tuple = tuple(str(Path(d)) for d in extra_dirs if d)
    cache_key = f"{base}|{'|'.join(extra_tuple)}"

    if use_cache:
        with _BINARY_CACHE_LOCK:
            cached = _BINARY_CACHE.get(cache_key)
        if cached and Path(cached).is_file():
            return cached

    candidates: list[Path] = []
    tools_bin = _astrbot_tools_bin()
    if tools_bin is not None:
        candidates.append(tools_bin / filename)
    for directory in extra_tuple:
        candidates.append(Path(directory) / filename)

    found: str | None = None
    for candidate in candidates:
        try:
            if candidate.is_file():
                found = str(candidate)
                break
        except OSError:
            continue

    if not found:
        found = shutil.which(base)

    # If looking for ffprobe/ffplay and not found directly, check beside ffmpeg.
    if not found and base in {"ffprobe", "ffplay"}:
        ffmpeg_path = resolve_media_binary("ffmpeg", extra_dirs=extra_dirs, use_cache=use_cache)
        if ffmpeg_path:
            sibling = Path(ffmpeg_path).with_name(filename)
            if sibling.is_file():
                found = str(sibling)

    if found and use_cache:
        with _BINARY_CACHE_LOCK:
            _BINARY_CACHE[cache_key] = found
    return found
