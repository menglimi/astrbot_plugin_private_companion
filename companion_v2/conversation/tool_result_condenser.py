"""Opt-in long tool-result condenser with bounded TTL handle store.

Clean-room pure domain module (zero host / AstrBot imports, zero natural-language
wordlists, opt-in by default so existing tool flows are never broken).

When a tool payload exceeds ``threshold_chars`` (default ``2000`` chars):
1. The lossless original payload is stored in :class:`ToolResultHandleStore`
   under a short opaque ``handle_id`` with bounded capacity and TTL expiration.
2. A compact ``<= 600``-char condensed representation is returned for history
   injection — produced either by an optional lightweight zero-parent-context
   async summarizer callback OR by a deterministic head + structural-anchor
   extractor (preserving URLs, file paths, IDs/UUIDs/hashes, and JSON keys).
3. Whenever the model needs exact details later, it calls
   ``read_tool_result(handle_id, keyword="", offset=0, limit=1200)`` to fetch
   either keyword-matched snippets or paginated slices on demand.
"""

from __future__ import annotations

import asyncio
from collections import OrderedDict
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
import hashlib
import json
import logging
import math
import os
from pathlib import Path
import re
import threading
import time
from typing import Any
import uuid

logger = logging.getLogger(__name__)

_SAFE_HANDLE_ID_RE = re.compile(r"^tr_[0-9a-f_]{8,40}$")
_SAFE_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


# Pure syntax-only structural anchor detectors (ZERO natural-language wordlists).
_URL_RE = re.compile(r"https?://[^\s\"'<>\]\)]+", re.IGNORECASE)
_PATH_RE = re.compile(
    r"(?:[A-Za-z]:\\(?:[^\s\"'<>|*?\\]+\\)*[^\s\"'<>|*?\\]+|/(?:[A-Za-z0-9._-]+/)+[A-Za-z0-9._-]+)"
)
_STRUCTURED_ID_RE = re.compile(
    r"(?:\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b"
    r"|\b[A-Za-z_]*id\s*[:=]\s*\"?[A-Za-z0-9_.:/-]{2,48}\"?"
    r"|#[1-9]\d{0,6}\b)",
    re.IGNORECASE,
)


CONSERVATIVE_LOSSLESS_THRESHOLD_CHARS = 3500
CONSERVATIVE_LOSSLESS_MAX_CONDENSED_CHARS = 800


def matches_conversation_scope(key: str, scope: str) -> bool:
    """Match a window and its current (::) or legacy (|) conversation keys."""
    return bool(scope) and (key == scope or key.startswith((scope + "::", scope + "|")))


@dataclass(frozen=True)
class ToolCondenserConfig:
    """Opt-in configuration for condensing oversized tool results."""

    enabled: bool = False
    threshold_chars: int = 2000
    max_condensed_chars: int = 600
    ttl_seconds: float = 1800.0
    max_handles: int = 128
    max_payload_chars: int = 262_144

    def __post_init__(self) -> None:
        if type(self.enabled) is not bool:
            raise ValueError("tool condenser enabled flag must be bool")
        if type(self.threshold_chars) is not int or self.threshold_chars < 100:
            raise ValueError("threshold_chars must be an integer >= 100")
        if type(self.max_condensed_chars) is not int or self.max_condensed_chars < 120:
            raise ValueError("max_condensed_chars must be an integer >= 120")
        if (
            isinstance(self.ttl_seconds, bool)
            or not isinstance(self.ttl_seconds, (int, float))
            or not math.isfinite(self.ttl_seconds)
            or float(self.ttl_seconds) <= 0.0
        ):
            raise ValueError("ttl_seconds must be a positive finite float")
        if type(self.max_handles) is not int or self.max_handles < 1:
            raise ValueError("max_handles must be an integer >= 1")
        if type(self.max_payload_chars) is not int or self.max_payload_chars < 1000:
            raise ValueError("max_payload_chars must be an integer >= 1000")

    @classmethod
    def from_mapping(cls, raw: Mapping[str, Any] | None) -> "ToolCondenserConfig":
        if not isinstance(raw, Mapping):
            return cls()
        kwargs: dict[str, Any] = {}
        if "enabled" in raw:
            kwargs["enabled"] = bool(raw["enabled"])
        for int_key in ("threshold_chars", "max_condensed_chars", "max_handles", "max_payload_chars"):
            if int_key in raw and raw[int_key] is not None and not isinstance(raw[int_key], bool):
                kwargs[int_key] = int(raw[int_key])
        if "ttl_seconds" in raw and raw["ttl_seconds"] is not None:
            kwargs["ttl_seconds"] = float(raw["ttl_seconds"])
        return cls(**kwargs)

    @classmethod
    def conservative_lossless(
        cls,
        *,
        threshold_chars: int = CONSERVATIVE_LOSSLESS_THRESHOLD_CHARS,
        max_condensed_chars: int = CONSERVATIVE_LOSSLESS_MAX_CONDENSED_CHARS,
        ttl_seconds: float = 1800.0,
        max_handles: int = 128,
        max_payload_chars: int = 262_144,
    ) -> "ToolCondenserConfig":
        """Conservative lossless preset: high >=3500 char floor + 800 char summary + handle recovery."""
        return cls(
            enabled=True,
            threshold_chars=max(CONSERVATIVE_LOSSLESS_THRESHOLD_CHARS, int(threshold_chars)),
            max_condensed_chars=int(max_condensed_chars),
            ttl_seconds=float(ttl_seconds),
            max_handles=int(max_handles),
            max_payload_chars=int(max_payload_chars),
        )


@dataclass(frozen=True)
class StoredToolResult:
    """One stored full tool payload tracked by handle ID, session scope, and expiration."""

    handle_id: str
    tool_name: str
    payload: str
    char_count: int
    sha256: str
    created_at: float
    expires_at: float
    scope: str = ""


@dataclass(frozen=True)
class CondensedToolResult:
    """Output of condensing a tool payload."""

    condensed: bool
    text: str
    handle_id: str | None
    original_chars: int
    condensed_chars: int
    used_summarizer: bool = False


def compute_stable_handle_id(
    payload: str,
    *,
    tool_name: str = "",
    scope: str = "",
) -> str:
    """Compute a deterministic session-scoped content-addressed handle ``tr_<sha256[:12]>``."""
    text = str(payload or "")
    cleaned_tool = str(tool_name or "").strip()[:64]
    cleaned_scope = str(scope or "").strip()
    digest_hex = hashlib.sha256(text.encode("utf-8", errors="replace")).hexdigest()
    key_digest = hashlib.sha256(
        f"{cleaned_scope}\0{cleaned_tool}\0{digest_hex}".encode("utf-8", errors="replace")
    ).hexdigest()
    return f"tr_{key_digest[:12]}"


def _atomic_write_bytes(target: Path, data: bytes) -> None:
    """Write immutable bytes atomically, deduplicating concurrent identical writes."""
    if target.is_file():
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = target.with_name(f".{target.name}.{uuid.uuid4().hex}.tmp")
    try:
        tmp_path.write_bytes(data)
        try:
            os.replace(tmp_path, target)
        except OSError:
            if target.is_file():
                tmp_path.unlink(missing_ok=True)
                return
            raise
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise


class PersistentToolResultCAS:
    """Durable disk content-addressed store for lossless tool-result recovery across restarts.

    Layout under ``base_dir``:
      - ``blobs/<sha256>.txt``: immutable UTF-8 original payload (deduplicated across turns).
      - ``handles/<scope_hash>/<handle_id>.json``: session-scoped handle metadata record.

    Directories are created lazily on first ``put()`` so disabled configurations
    perform zero filesystem writes. Bounded by ``max_age_seconds`` TTL and
    ``max_total_bytes`` capacity with automatic lazy GC and explicit scope reset.
    """

    DEFAULT_MAX_AGE_SECONDS: float = 7.0 * 86400.0
    DEFAULT_MAX_TOTAL_BYTES: int = 64 * 1024 * 1024
    DEFAULT_GC_INTERVAL_SECONDS: float = 300.0

    def __init__(
        self,
        base_dir: Path | str,
        *,
        max_payload_chars: int = 262_144,
        max_age_seconds: float = DEFAULT_MAX_AGE_SECONDS,
        max_total_bytes: int = DEFAULT_MAX_TOTAL_BYTES,
        gc_interval_seconds: float = DEFAULT_GC_INTERVAL_SECONDS,
        wall_clock: Callable[[], float] = time.time,
        async_gc: bool | None = None,
    ) -> None:
        self.base_dir = Path(base_dir)
        self.max_payload_chars = max(1000, int(max_payload_chars))
        self.max_age_seconds = max(0.0, float(max_age_seconds))
        self.max_total_bytes = max(1024, int(max_total_bytes))
        self.gc_interval_seconds = max(0.0, float(gc_interval_seconds))
        self._wall_clock = wall_clock
        self._async_gc = async_gc
        self._last_gc_at: float = 0.0
        self._lock = threading.RLock()
        self._gc_lock = threading.Lock()
        self._inflight_digests: dict[str, int] = {}
        self._recent_digests: dict[str, float] = {}
        self._gc_scheduled: bool = False
        self._pending_gc_task: asyncio.Task[Any] | None = None
        self._pending_gc_thread: threading.Thread | None = None

    @property
    def blobs_dir(self) -> Path:
        return self.base_dir / "blobs"

    @property
    def handles_dir(self) -> Path:
        return self.base_dir / "handles"

    @staticmethod
    def _scope_dir_name(scope: str) -> str:
        return hashlib.sha256(scope.encode("utf-8", errors="replace")).hexdigest()[:24]

    def _begin_put_digest(self, digest_hex: str) -> None:
        with self._lock:
            self._inflight_digests[digest_hex] = self._inflight_digests.get(digest_hex, 0) + 1

    def _end_put_digest(self, digest_hex: str, *, wall_now: float | None = None) -> None:
        with self._lock:
            count = self._inflight_digests.get(digest_hex, 0)
            if count <= 1:
                self._inflight_digests.pop(digest_hex, None)
            else:
                self._inflight_digests[digest_hex] = count - 1
            if wall_now is not None:
                self._recent_digests[digest_hex] = wall_now
                if len(self._recent_digests) > 256:
                    cutoff = wall_now - 60.0
                    self._recent_digests = {
                        k: ts for k, ts in self._recent_digests.items() if ts >= cutoff
                    }

    def _snapshot_protected_digests(self, gc_started_wall: float) -> set[str]:
        with self._lock:
            protected = set(self._inflight_digests)
            for digest_hex, written_at in self._recent_digests.items():
                if written_at >= gc_started_wall - 1.0:
                    protected.add(digest_hex)
            return protected

    def _schedule_background_gc(self) -> bool:
        """Schedule a single coalesced off-loop GC pass without blocking the caller."""
        with self._lock:
            if self._gc_scheduled:
                return True
            self._gc_scheduled = True

        def _run_sync() -> dict[str, int]:
            try:
                return self.gc(force=True)
            except OSError:
                return {"removed_handles": 0, "removed_blobs": 0, "reclaimed_bytes": 0}
            finally:
                with self._lock:
                    self._gc_scheduled = False

        loop: asyncio.AbstractEventLoop | None = None
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            loop = None

        if loop is not None and not loop.is_closed():
            async def _bg_coro() -> dict[str, int]:
                try:
                    return await asyncio.to_thread(_run_sync)
                finally:
                    with self._lock:
                        self._pending_gc_task = None
                        self._gc_scheduled = False

            task = loop.create_task(_bg_coro(), name="companion:tool-result-cas-gc")
            task.add_done_callback(lambda t: None if t.cancelled() else t.exception())
            with self._lock:
                self._pending_gc_task = task
            return True

        if self._async_gc is True:
            def _thread_entry() -> None:
                try:
                    _run_sync()
                finally:
                    with self._lock:
                        self._pending_gc_thread = None
                        self._gc_scheduled = False

            thread = threading.Thread(
                target=_thread_entry,
                name="companion-tool-result-cas-gc",
                daemon=True,
            )
            with self._lock:
                self._pending_gc_thread = thread
            thread.start()
            return True

        # No running asyncio event loop and async_gc is not forced: release flag so
        # synchronous CLI/unit-test callers run deterministic inline GC.
        with self._lock:
            self._gc_scheduled = False
        return False

    async def await_pending_gc(self) -> None:
        """Await any in-flight async GC task (for deterministic testing and shutdown)."""
        with self._lock:
            task = self._pending_gc_task
            thread = self._pending_gc_thread
        if task is not None and not task.done():
            await asyncio.gather(task, return_exceptions=True)
        if thread is not None and thread.is_alive():
            await asyncio.to_thread(thread.join, 5.0)

    def wait_pending_gc(self, *, timeout: float = 5.0) -> None:
        """Join any in-flight background GC thread (for sync callers/tests)."""
        with self._lock:
            thread = self._pending_gc_thread
        if thread is not None and thread.is_alive():
            thread.join(timeout=timeout)

    def put(self, entry: StoredToolResult) -> bool:
        """Persist ``entry`` losslessly and idempotently on disk without stalling the event loop."""
        if (
            not isinstance(entry, StoredToolResult)
            or not _SAFE_HANDLE_ID_RE.fullmatch(entry.handle_id)
            or not _SAFE_SHA256_RE.fullmatch(entry.sha256)
            or len(entry.payload) > self.max_payload_chars
        ):
            return False
        raw = entry.payload.encode("utf-8", errors="replace")
        if hashlib.sha256(raw).hexdigest() != entry.sha256:
            return False
        self._begin_put_digest(entry.sha256)
        now_wall: float | None = None
        try:
            blob_path = self.blobs_dir / f"{entry.sha256}.txt"
            _atomic_write_bytes(blob_path, raw)
            now_wall = float(self._wall_clock())
            meta = {
                "handle_id": entry.handle_id,
                "scope": entry.scope,
                "tool_name": entry.tool_name,
                "sha256": entry.sha256,
                "char_count": entry.char_count,
                "created_at": now_wall,
            }
            meta_bytes = json.dumps(meta, ensure_ascii=False, sort_keys=True).encode("utf-8")
            scope_dir = self.handles_dir / self._scope_dir_name(entry.scope)
            meta_path = scope_dir / f"{entry.handle_id}.json"
            _atomic_write_bytes(meta_path, meta_bytes)
        except OSError as error:
            self._end_put_digest(entry.sha256)
            logger.warning(
                "[CompanionV2] 工具结果持久 CAS 落盘失败 handle=%s error_type=%s",
                entry.handle_id,
                type(error).__name__,
            )
            return False
        self._end_put_digest(entry.sha256, wall_now=now_wall)
        should_gc = False
        with self._lock:
            if now_wall is not None and self._gc_due(now_wall) and not self._gc_scheduled:
                should_gc = True
        if should_gc:
            if self._async_gc is False:
                try:
                    self.gc()
                except OSError:
                    pass
            elif not self._schedule_background_gc():
                try:
                    self.gc()
                except OSError:
                    pass
        return True

    def get(
        self,
        handle_id: str,
        *,
        scope: str = "",
        now: float = 0.0,
        ttl_seconds: float = 1800.0,
    ) -> StoredToolResult | None:
        """Load and integrity-verify a persisted tool payload for ``(scope, handle_id)``."""
        with self._lock:
            return self._get_locked(handle_id, scope=scope, now=now, ttl_seconds=ttl_seconds)

    def _get_locked(
        self,
        handle_id: str,
        *,
        scope: str = "",
        now: float = 0.0,
        ttl_seconds: float = 1800.0,
    ) -> StoredToolResult | None:
        if not isinstance(handle_id, str):
            return None
        cleaned_handle = handle_id.strip()
        if not _SAFE_HANDLE_ID_RE.fullmatch(cleaned_handle):
            return None
        cleaned_scope = str(scope or "").strip()
        meta_path = self.handles_dir / self._scope_dir_name(cleaned_scope) / f"{cleaned_handle}.json"
        if not meta_path.is_file():
            return None
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        if not isinstance(meta, dict):
            return None
        if (
            meta.get("handle_id") != cleaned_handle
            or str(meta.get("scope") or "").strip() != cleaned_scope
        ):
            return None
        created_wall = meta.get("created_at")
        if (
            self.max_age_seconds > 0
            and isinstance(created_wall, (int, float))
            and not isinstance(created_wall, bool)
            and (float(self._wall_clock()) - float(created_wall)) > self.max_age_seconds
        ):
            try:
                meta_path.unlink(missing_ok=True)
            except OSError:
                pass
            return None
        digest_hex = meta.get("sha256")
        if not isinstance(digest_hex, str) or not _SAFE_SHA256_RE.fullmatch(digest_hex):
            return None
        blob_path = self.blobs_dir / f"{digest_hex}.txt"
        if not blob_path.is_file():
            return None
        try:
            raw_bytes = blob_path.read_bytes()
        except OSError:
            return None
        if hashlib.sha256(raw_bytes).hexdigest() != digest_hex:
            return None
        payload = raw_bytes.decode("utf-8", errors="replace")
        if len(payload) > self.max_payload_chars:
            return None
        expected_chars = meta.get("char_count")
        if type(expected_chars) is int and expected_chars != len(payload):
            return None
        cleaned_tool = str(meta.get("tool_name") or "").strip()[:64]
        return StoredToolResult(
            handle_id=cleaned_handle,
            tool_name=cleaned_tool,
            payload=payload,
            char_count=len(payload),
            sha256=digest_hex,
            created_at=float(now),
            expires_at=float(now) + max(0.01, float(ttl_seconds)),
            scope=cleaned_scope,
        )

    def _gc_due(self, now_wall: float) -> bool:
        if self._last_gc_at <= 0.0:
            return True
        return (now_wall - self._last_gc_at) >= self.gc_interval_seconds

    def _sweep_orphan_blobs(self, referenced_digests: set[str]) -> tuple[int, int]:
        removed_blobs = 0
        reclaimed_bytes = 0
        if not self.blobs_dir.is_dir():
            return 0, 0
        for blob_path in list(self.blobs_dir.iterdir()):
            if not blob_path.is_file() or blob_path.suffix != ".txt":
                continue
            digest_hex = blob_path.stem
            if digest_hex in referenced_digests:
                continue
            try:
                size = blob_path.stat().st_size
                blob_path.unlink(missing_ok=True)
                removed_blobs += 1
                reclaimed_bytes += size
            except OSError:
                continue
        return removed_blobs, reclaimed_bytes

    def _prune_empty_scope_dirs(self) -> None:
        if not self.handles_dir.is_dir():
            return
        for scope_dir in list(self.handles_dir.iterdir()):
            if not scope_dir.is_dir():
                continue
            try:
                if not any(scope_dir.iterdir()):
                    scope_dir.rmdir()
            except OSError:
                continue

    def gc(self, *, force: bool = False) -> dict[str, int]:
        """Evict expired handles, enforce ``max_total_bytes`` LRU cap, and remove orphan blobs.

        Uses a dedicated ``_gc_lock`` so background GC never blocks foreground
        ``put()`` / ``get()`` calls on the asyncio event loop.
        """
        with self._gc_lock:
            return self._gc_locked(force=force)

    def _gc_locked(self, *, force: bool = False) -> dict[str, int]:
        now_wall = float(self._wall_clock())
        with self._lock:
            if not force and not self._gc_due(now_wall):
                return {"removed_handles": 0, "removed_blobs": 0, "reclaimed_bytes": 0}
            self._last_gc_at = now_wall
        removed_handles = 0
        reclaimed_bytes = 0
        surviving: list[tuple[float, Path, int, str]] = []
        if self.handles_dir.is_dir():
            for scope_dir in list(self.handles_dir.iterdir()):
                if not scope_dir.is_dir():
                    continue
                for meta_path in list(scope_dir.iterdir()):
                    if not meta_path.is_file() or meta_path.suffix != ".json":
                        continue
                    try:
                        stat = meta_path.stat()
                        meta = json.loads(meta_path.read_text(encoding="utf-8"))
                    except (OSError, ValueError):
                        try:
                            reclaimed_bytes += meta_path.stat().st_size if meta_path.is_file() else 0
                            meta_path.unlink(missing_ok=True)
                            removed_handles += 1
                        except OSError:
                            pass
                        continue
                    if not isinstance(meta, dict):
                        try:
                            meta_path.unlink(missing_ok=True)
                            removed_handles += 1
                            reclaimed_bytes += stat.st_size
                        except OSError:
                            pass
                        continue
                    created_raw = meta.get("created_at")
                    created_at = (
                        float(created_raw)
                        if isinstance(created_raw, (int, float)) and not isinstance(created_raw, bool)
                        else float(stat.st_mtime)
                    )
                    digest_hex = str(meta.get("sha256") or "")
                    if self.max_age_seconds > 0 and (now_wall - created_at) > self.max_age_seconds:
                        try:
                            meta_path.unlink(missing_ok=True)
                            removed_handles += 1
                            reclaimed_bytes += stat.st_size
                        except OSError:
                            pass
                        continue
                    surviving.append((created_at, meta_path, stat.st_size, digest_hex))

        blob_sizes: dict[str, int] = {}
        if self.blobs_dir.is_dir():
            for blob_path in list(self.blobs_dir.iterdir()):
                if blob_path.is_file() and blob_path.suffix == ".txt":
                    try:
                        blob_sizes[blob_path.stem] = blob_path.stat().st_size
                    except OSError:
                        pass

        # Enforce total byte cap by evicting oldest handles first (FIFO/LRU by created_at).
        surviving.sort(key=lambda row: row[0])
        ref_counts: dict[str, int] = {}
        total_handle_bytes = 0
        for _created, _path, h_size, d_hex in surviving:
            total_handle_bytes += h_size
            if d_hex:
                ref_counts[d_hex] = ref_counts.get(d_hex, 0) + 1
        total_blob_bytes = sum(blob_sizes.get(d_hex, 0) for d_hex in ref_counts)
        total_bytes = total_handle_bytes + total_blob_bytes

        kept: list[tuple[float, Path, int, str]] = []
        for idx, row in enumerate(surviving):
            if total_bytes <= self.max_total_bytes:
                kept.extend(surviving[idx:])
                break
            _created, meta_path, h_size, d_hex = row
            try:
                meta_path.unlink(missing_ok=True)
                removed_handles += 1
                reclaimed_bytes += h_size
                total_bytes -= h_size
                if d_hex and d_hex in ref_counts:
                    ref_counts[d_hex] -= 1
                    if ref_counts[d_hex] <= 0:
                        ref_counts.pop(d_hex, None)
                        total_bytes -= blob_sizes.get(d_hex, 0)
            except OSError:
                kept.append(row)

        referenced = {row[3] for row in kept if row[3]} | self._snapshot_protected_digests(now_wall)
        removed_blobs, blob_reclaimed = self._sweep_orphan_blobs(referenced)
        reclaimed_bytes += blob_reclaimed
        self._prune_empty_scope_dirs()
        return {
            "removed_handles": removed_handles,
            "removed_blobs": removed_blobs,
            "reclaimed_bytes": reclaimed_bytes,
        }

    def clear_scope(self, scope: str, *, prefix_match: bool = False) -> int:
        """Delete persisted handles for *scope* (or scopes prefixed by *scope*) and sweep orphan blobs."""
        with self._gc_lock:
            return self._clear_scope_locked(scope, prefix_match=prefix_match)

    def _clear_scope_locked(self, scope: str, *, prefix_match: bool = False) -> int:
        cleaned_scope = str(scope or "").strip()
        if not cleaned_scope or not self.handles_dir.is_dir():
            return 0
        clear_wall = float(self._wall_clock())
        removed_handles = 0
        if not prefix_match:
            scope_dir = self.handles_dir / self._scope_dir_name(cleaned_scope)
            if scope_dir.is_dir():
                for meta_path in list(scope_dir.iterdir()):
                    if not meta_path.is_file() or meta_path.suffix != ".json":
                        continue
                    try:
                        meta_path.unlink(missing_ok=True)
                        removed_handles += 1
                    except OSError:
                        pass
        else:
            for scope_dir in list(self.handles_dir.iterdir()):
                if not scope_dir.is_dir():
                    continue
                for meta_path in list(scope_dir.iterdir()):
                    if not meta_path.is_file() or meta_path.suffix != ".json":
                        continue
                    try:
                        meta = json.loads(meta_path.read_text(encoding="utf-8"))
                    except (OSError, ValueError):
                        continue
                    meta_scope = str(meta.get("scope") or "").strip() if isinstance(meta, dict) else ""
                    if matches_conversation_scope(meta_scope, cleaned_scope):
                        try:
                            meta_path.unlink(missing_ok=True)
                            removed_handles += 1
                        except OSError:
                            pass
        if removed_handles > 0:
            referenced: set[str] = set()
            for scope_dir in list(self.handles_dir.iterdir()):
                if not scope_dir.is_dir():
                    continue
                for meta_path in list(scope_dir.iterdir()):
                    if not meta_path.is_file() or meta_path.suffix != ".json":
                        continue
                    try:
                        meta = json.loads(meta_path.read_text(encoding="utf-8"))
                    except (OSError, ValueError):
                        continue
                    if isinstance(meta, dict) and isinstance(meta.get("sha256"), str):
                        referenced.add(meta["sha256"])
            referenced |= self._snapshot_protected_digests(clear_wall)
            self._sweep_orphan_blobs(referenced)
            self._prune_empty_scope_dirs()
        return removed_handles


class ToolResultHandleStore:
    """Bounded in-memory LRU + TTL store with optional durable disk CAS backing."""

    def __init__(
        self,
        *,
        ttl_seconds: float = 1800.0,
        max_handles: int = 128,
        max_payload_chars: int = 262_144,
        clock: Callable[[], float] = time.monotonic,
        persistent_store: PersistentToolResultCAS | None = None,
    ) -> None:
        self.ttl_seconds = max(0.01, float(ttl_seconds))
        self.max_handles = max(1, int(max_handles))
        self.max_payload_chars = max(1000, int(max_payload_chars))
        self._clock = clock
        self._seq = 0
        self._entries: OrderedDict[tuple[str, str], StoredToolResult] = OrderedDict()
        self._lock = threading.RLock()
        self.persistent_store: PersistentToolResultCAS | None = persistent_store

    def prune_expired(self) -> int:
        with self._lock:
            now = float(self._clock())
            expired = [entry_key for entry_key, entry in list(self._entries.items()) if now >= entry.expires_at]
            for entry_key in expired:
                self._entries.pop(entry_key, None)
            return len(expired)

    def put(
        self,
        payload: str,
        *,
        tool_name: str = "",
        ttl_seconds: float | None = None,
        stable_handle: bool = False,
        scope: str = "",
    ) -> StoredToolResult:
        text = str(payload or "")
        if len(text) > self.max_payload_chars:
            raise ValueError("tool result exceeds the lossless handle budget")
        cleaned_tool = str(tool_name or "").strip()[:64]
        cleaned_scope = str(scope or "").strip()
        digest_hex = hashlib.sha256(text.encode("utf-8", errors="replace")).hexdigest()
        with self._lock:
            self.prune_expired()
            now = float(self._clock())
            eff_ttl = self.ttl_seconds if ttl_seconds is None else max(0.01, float(ttl_seconds))
            if stable_handle:
                handle_id = compute_stable_handle_id(
                    text,
                    tool_name=cleaned_tool,
                    scope=cleaned_scope,
                )
            else:
                self._seq += 1
                handle_id = f"tr_{digest_hex[:10]}_{self._seq:x}"
            entry = StoredToolResult(
                handle_id=handle_id,
                tool_name=cleaned_tool,
                payload=text,
                char_count=len(text),
                sha256=digest_hex,
                created_at=now,
                expires_at=now + eff_ttl,
                scope=cleaned_scope,
            )
            entry_key = (cleaned_scope, handle_id)
            self._entries[entry_key] = entry
            self._entries.move_to_end(entry_key)
            while len(self._entries) > self.max_handles:
                self._entries.popitem(last=False)
            # Serialize persistence with reset so an old write cannot outlive its scope.
            if self.persistent_store is not None:
                self.persistent_store.put(entry)
        return entry

    def get_persistent(self, handle_id: str, *, scope: str = "") -> StoredToolResult | None:
        """Read directly from durable disk CAS (ignoring in-memory TTL/LRU eviction)."""
        if self.persistent_store is None:
            return None
        return self.persistent_store.get(
            handle_id,
            scope=scope,
            now=float(self._clock()),
            ttl_seconds=self.ttl_seconds,
        )

    def get(self, handle_id: str, *, scope: str = "") -> StoredToolResult | None:
        if not isinstance(handle_id, str) or not handle_id.strip():
            return None
        cleaned_scope = str(scope or "").strip()
        cleaned_handle = handle_id.strip()
        entry_key = (cleaned_scope, cleaned_handle)
        with self._lock:
            entry = self._entries.get(entry_key)
            now = float(self._clock())
            if entry is not None:
                if now < entry.expires_at:
                    self._entries.move_to_end(entry_key)
                    return entry
                self._entries.pop(entry_key, None)
            restored = self.get_persistent(cleaned_handle, scope=cleaned_scope)
            if restored is not None:
                self._entries[entry_key] = restored
                self._entries.move_to_end(entry_key)
                while len(self._entries) > self.max_handles:
                    self._entries.popitem(last=False)
            return restored

    def clear_scope(self, scope: str, *, prefix_match: bool = False) -> int:
        """Remove in-memory and durable disk CAS handles for a reset conversation scope."""
        cleaned = str(scope or "").strip()
        if not cleaned:
            return 0
        with self._lock:
            to_remove = [
                key
                for key in list(self._entries)
                if key[0] == cleaned or (prefix_match and matches_conversation_scope(key[0], cleaned))
            ]
            for key in to_remove:
                self._entries.pop(key, None)
            disk_removed = 0
            if self.persistent_store is not None:
                try:
                    disk_removed = self.persistent_store.clear_scope(cleaned, prefix_match=prefix_match)
                except OSError as error:
                    logger.warning("[CompanionV2] 工具结果清理失败 error_type=%s", type(error).__name__)
            return len(to_remove) + disk_removed

    def __len__(self) -> int:
        with self._lock:
            self.prune_expired()
            return len(self._entries)

    def read_tool_result(
        self,
        handle_id: str,
        *,
        scope: str = "",
        keyword: str = "",
        offset: int = 0,
        limit: int = 1200,
    ) -> dict[str, Any]:
        """Retrieve paginated slice or literal keyword snippets from a stored handle."""
        entry = self.get(handle_id, scope=scope)
        if entry is None:
            return {
                "ok": False,
                "code": "handle_not_found_or_expired",
                "handle_id": str(handle_id or ""),
                "content": "",
            }
        return self.read_entry(entry, keyword=keyword, offset=offset, limit=limit)

    @staticmethod
    def read_entry(entry, *, keyword="", offset=0, limit=1200):
        """Slice one exact record verified against the active request by its owner."""
        safe_offset = max(0, int(offset))
        safe_limit = max(1, min(16000, int(limit)))
        cleaned_kw = str(keyword or "").strip()

        if cleaned_kw:
            kw_folded = cleaned_kw.casefold()
            lines = entry.payload.splitlines()
            matched_chunks: list[str] = []
            if len(lines) > 1:
                for line_no, line in enumerate(lines, start=1):
                    if kw_folded in line.casefold():
                        matched_chunks.append(f"L{line_no}: {line}")
            else:
                # Single-line payload (e.g., minified JSON): extract centered windows.
                lowered = entry.payload.casefold()
                pos = 0
                while True:
                    hit = lowered.find(kw_folded, pos)
                    if hit < 0:
                        break
                    win_start = max(0, hit - 120)
                    win_end = min(len(entry.payload), hit + len(cleaned_kw) + 180)
                    matched_chunks.append(entry.payload[win_start:win_end])
                    pos = win_end
                    if len(matched_chunks) >= 64:
                        break
            joined = "\n".join(matched_chunks)
            page = joined[safe_offset : safe_offset + safe_limit]
            next_offset = safe_offset + len(page)
            return {
                "ok": True,
                "mode": "keyword",
                "handle_id": entry.handle_id,
                "tool_name": entry.tool_name,
                "sha256": entry.sha256,
                "original_chars": entry.char_count,
                "keyword": cleaned_kw,
                "match_count": len(matched_chunks),
                "offset": safe_offset,
                "next_offset": next_offset,
                "total_chars": len(joined),
                "has_more": next_offset < len(joined),
                "content": page,
            }

        page = entry.payload[safe_offset : safe_offset + safe_limit]
        next_offset = safe_offset + len(page)
        return {
            "ok": True,
            "mode": "slice",
            "handle_id": entry.handle_id,
            "tool_name": entry.tool_name,
            "sha256": entry.sha256,
            "original_chars": entry.char_count,
            "offset": safe_offset,
            "next_offset": next_offset,
            "total_chars": entry.char_count,
            "has_more": next_offset < entry.char_count,
            "content": page,
        }


def _extract_structural_anchors(payload: str, *, max_refs: int = 6) -> list[str]:
    """Extract syntax-only refs (URLs, file paths, structured IDs, JSON keys) without wordlists."""
    refs: list[str] = []
    seen: set[str] = set()

    def _add(val: str) -> None:
        cleaned = val.strip().rstrip(".,;:")
        if not cleaned or len(cleaned) > 96:
            return
        key = cleaned.casefold()
        if key in seen:
            return
        seen.add(key)
        refs.append(cleaned)

    sample = payload[:24000]
    for pattern in (_URL_RE, _PATH_RE, _STRUCTURED_ID_RE):
        for match in pattern.finditer(sample):
            _add(match.group(0))
            if len(refs) >= max_refs:
                return refs

    stripped = sample.lstrip()
    if stripped.startswith("{") and len(refs) < max_refs:
        try:
            parsed = json.loads(payload)
            if isinstance(parsed, dict):
                keys = [str(k) for k in list(parsed.keys())[:8]]
                if keys:
                    _add("keys=" + ",".join(keys))
        except Exception:
            pass
    return refs


def condense_tool_search_schema_payload(
    payload: str,
    *,
    handle_id: str,
    tool_name: str = "astrbot_tool_search",
    max_chars: int = 800,
    lookup_tool_name: str = "read_tool_result",
) -> str | None:
    """Fold a completed-turn tool-search JSON schema result into one deterministic index line.

    Returns ``None`` when ``payload`` is not a recognized tool-search schema object
    (so callers can fall back to generic condensing or keep short non-schema messages).
    """
    stripped = str(payload or "").strip()
    if not stripped.startswith("{"):
        return None
    try:
        parsed = json.loads(stripped)
    except ValueError:
        return None
    if not isinstance(parsed, dict):
        return None
    matches = parsed.get("matches")
    if not isinstance(matches, list):
        return None

    tool_names: list[str] = []
    seen: set[str] = set()
    for item in matches:
        if not isinstance(item, Mapping):
            continue
        raw_name = item.get("name")
        if isinstance(raw_name, str) and raw_name.strip():
            cleaned = raw_name.strip()
            if cleaned not in seen:
                seen.add(cleaned)
                tool_names.append(cleaned)
    if not tool_names and "total_deferred" not in parsed and "returned" not in parsed:
        return None

    budget = max(120, int(max_chars))
    resolved_tool = str(tool_name or "astrbot_tool_search").strip() or "astrbot_tool_search"
    resolved_lookup = str(lookup_tool_name or "read_tool_result").strip() or "read_tool_result"
    count = len(tool_names)
    prefix = f"[condensed tool={resolved_tool} chars={len(payload)} handle={handle_id} | 已检索 {count} 个工具定义"
    suffix = f"; 需参数时可再次调用 {resolved_tool} 或 {resolved_lookup}(handle_id=\"{handle_id}\")]"
    if not tool_names:
        rendered = f"{prefix}{suffix}"
        return rendered if len(rendered) <= budget else f"[condensed tool={resolved_tool} chars={len(payload)} handle={handle_id}]"[:budget]

    # Fit as many matched tool names as possible on one deterministic line while
    # always preserving the handle and lookup hint inside ``budget``.
    sep = ": "
    avail = budget - len(prefix) - len(sep) - len(suffix)
    if avail <= 6:
        minimal = f"[condensed tool={resolved_tool} chars={len(payload)} handle={handle_id}]"
        return minimal[:budget]

    chosen: list[str] = []
    used = 0
    truncated = False
    for name in tool_names:
        piece = name if not chosen else f", {name}"
        reserve = 5 if len(chosen) + 1 < len(tool_names) else 0
        if used + len(piece) + reserve <= avail:
            chosen.append(name)
            used += len(piece)
        else:
            truncated = True
            break
    if not chosen:
        names_str = tool_names[0][: max(1, avail - 3)] + "..."
    else:
        names_str = ", ".join(chosen) + (", ..." if truncated else "")
    return f"{prefix}{sep}{names_str}{suffix}"


def deterministic_condense_payload(
    payload: str,
    *,
    handle_id: str,
    tool_name: str = "",
    max_chars: int = 600,
    footer: str | None = None,
    include_lookup_hint: bool = True,
    lookup_tool_name: str = "read_tool_result",
) -> str:
    """Deterministically condense ``payload`` to ``<= max_chars`` keeping head + IDs/URLs/paths."""
    budget = max(120, int(max_chars))
    cleaned_tool_name = str(tool_name or "").strip()
    label = f" tool={cleaned_tool_name}" if cleaned_tool_name else ""
    header = f"[condensed{label} chars={len(payload)} handle={handle_id}]"
    resolved_tool = str(lookup_tool_name or "read_tool_result").strip() or "read_tool_result"
    if isinstance(footer, str) and footer.strip():
        resolved_footer = footer.strip()
    elif include_lookup_hint and cleaned_tool_name == "memory_companion_recall":
        resolved_footer = (
            f'提示：handle="{handle_id}" 仅含该次召回的 top-K 切片；查新话题请直接调 '
            f'memory_companion_recall，仅回看本切片用 {resolved_tool}(handle_id="{handle_id}")。'
        )
    elif include_lookup_hint:
        resolved_footer = f'Use {resolved_tool}(handle_id="{handle_id}", keyword="", offset=0) for full details.'
    else:
        resolved_footer = f"[handle={handle_id} archived from {len(payload)} chars]"
    if len(header) + len(resolved_footer) + 2 >= budget:
        combined = f"{header}\n{resolved_footer}"
        return combined[:budget]

    anchors = _extract_structural_anchors(payload, max_refs=6)
    anchor_line = ("refs: " + " | ".join(anchors)) if anchors else ""
    fixed_len = len(header) + len(resolved_footer) + 2
    if anchor_line and fixed_len + len(anchor_line) + 1 <= budget - 48:
        body_budget = budget - fixed_len - len(anchor_line) - 1
    else:
        anchor_line = ""
        body_budget = budget - fixed_len

    # Preserve non-empty leading lines / head excerpt within remaining budget.
    lines = [line.strip() for line in payload[: max(body_budget * 3, 1200)].splitlines() if line.strip()]
    head_raw = "\n".join(lines[:6]) if lines else " ".join(payload[:body_budget].split())
    if len(head_raw) > body_budget:
        if body_budget > 3:
            head_excerpt = head_raw[: body_budget - 3].rstrip() + "..."
        else:
            head_excerpt = head_raw[:body_budget]
    else:
        head_excerpt = head_raw

    parts = [header]
    if anchor_line:
        parts.append(anchor_line)
    if head_excerpt:
        parts.append(head_excerpt)
    parts.append(resolved_footer)
    rendered = "\n".join(parts)
    if len(rendered) <= budget:
        return rendered
    # Hard safety clamp preserving handle_id in footer.
    overflow = len(rendered) - budget
    if head_excerpt and len(head_excerpt) > overflow + 3:
        head_excerpt = head_excerpt[: len(head_excerpt) - overflow - 3].rstrip() + "..."
        parts = [p for p in (header, anchor_line, head_excerpt, resolved_footer) if p]
        rendered = "\n".join(parts)
    return rendered[:budget]


class ToolResultCondenser:
    """Condense oversized tool results into ``<= 600``-char handle-backed summaries."""

    def __init__(
        self,
        config: ToolCondenserConfig | None = None,
        *,
        store: ToolResultHandleStore | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.config = config if config is not None else ToolCondenserConfig()
        self.store = (
            store
            if store is not None
            else ToolResultHandleStore(
                ttl_seconds=self.config.ttl_seconds,
                max_handles=self.config.max_handles,
                max_payload_chars=self.config.max_payload_chars,
                clock=clock,
            )
        )

    def condense_sync(
        self,
        payload: Any,
        *,
        tool_name: str = "",
        stable_handle: bool = False,
        scope: str = "",
        footer: str | None = None,
        include_lookup_hint: bool = True,
        lookup_tool_name: str = "read_tool_result",
    ) -> CondensedToolResult:
        """Deterministically condense ``payload`` synchronously when enabled and oversized."""
        text = payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False)
        orig_len = len(text)
        if (
            not self.config.enabled
            or orig_len <= self.config.threshold_chars
            or orig_len > min(self.config.max_payload_chars, self.store.max_payload_chars)
            or text.startswith("[condensed")
        ):
            return CondensedToolResult(
                condensed=False,
                text=text,
                handle_id=None,
                original_chars=orig_len,
                condensed_chars=orig_len,
                used_summarizer=False,
            )

        stored = self.store.put(
            text,
            tool_name=tool_name,
            ttl_seconds=self.config.ttl_seconds,
            stable_handle=stable_handle,
            scope=scope,
        )
        condensed_text = deterministic_condense_payload(
            text,
            handle_id=stored.handle_id,
            tool_name=tool_name,
            max_chars=self.config.max_condensed_chars,
            footer=footer,
            include_lookup_hint=include_lookup_hint,
            lookup_tool_name=lookup_tool_name,
        )
        return CondensedToolResult(
            condensed=True,
            text=condensed_text,
            handle_id=stored.handle_id,
            original_chars=orig_len,
            condensed_chars=len(condensed_text),
            used_summarizer=False,
        )

    async def condense(
        self,
        payload: Any,
        *,
        tool_name: str = "",
        scope: str = "",
        lookup_tool_name: str = "read_tool_result",
        summarizer: Callable[[str, str, int], Awaitable[str | None]] | None = None,
    ) -> CondensedToolResult:
        """Condense ``payload`` when enabled and ``len(payload) > threshold_chars``."""
        if not callable(summarizer):
            return self.condense_sync(
                payload,
                tool_name=tool_name,
                scope=scope,
                lookup_tool_name=lookup_tool_name,
            )
        text = payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False)
        orig_len = len(text)
        if (
            not self.config.enabled
            or orig_len <= self.config.threshold_chars
            or orig_len > min(self.config.max_payload_chars, self.store.max_payload_chars)
            or text.startswith("[condensed")
        ):
            return CondensedToolResult(
                condensed=False,
                text=text,
                handle_id=None,
                original_chars=orig_len,
                condensed_chars=orig_len,
                used_summarizer=False,
            )

        stored = self.store.put(
            text,
            tool_name=tool_name,
            ttl_seconds=self.config.ttl_seconds,
            scope=scope,
        )
        budget = self.config.max_condensed_chars
        resolved_tool = str(lookup_tool_name or "read_tool_result").strip() or "read_tool_result"
        if str(tool_name or "").strip() == "memory_companion_recall":
            footer = (
                f'[handle={stored.handle_id} chars={orig_len} | 仅含该次召回 top-K 切片，查新话题请直接调 '
                f'memory_companion_recall，回看用 {resolved_tool}(handle_id="{stored.handle_id}")]'
            )
        else:
            footer = f'[handle={stored.handle_id} chars={orig_len} | {resolved_tool}(handle_id="{stored.handle_id}")]'

        used_summarizer = False
        condensed_text = ""
        try:
            body_budget = max(80, budget - len(footer) - 1)
            candidate = await summarizer(tool_name, text, body_budget)
            if isinstance(candidate, str) and candidate.strip():
                body = candidate.strip()
                if stored.handle_id in body and len(body) <= budget:
                    condensed_text = body
                else:
                    if len(body) > body_budget:
                        body = body[: max(0, body_budget - 3)].rstrip() + "..."
                    condensed_text = f"{body}\n{footer}"
                used_summarizer = True
        except Exception:
            condensed_text = ""

        if not condensed_text or len(condensed_text) > budget:
            condensed_text = deterministic_condense_payload(
                text,
                handle_id=stored.handle_id,
                tool_name=tool_name,
                max_chars=budget,
                lookup_tool_name=resolved_tool,
            )

        return CondensedToolResult(
            condensed=True,
            text=condensed_text,
            handle_id=stored.handle_id,
            original_chars=orig_len,
            condensed_chars=len(condensed_text),
            used_summarizer=used_summarizer,
        )

    def read_tool_result(
        self,
        handle_id: str,
        *,
        scope: str = "",
        keyword: str = "",
        offset: int = 0,
        limit: int = 1200,
    ) -> dict[str, Any]:
        return self.store.read_tool_result(
            handle_id,
            scope=scope,
            keyword=keyword,
            offset=offset,
            limit=limit,
        )


def read_tool_result(
    store: ToolResultHandleStore | ToolResultCondenser,
    handle_id: str,
    *,
    scope: str = "",
    keyword: str = "",
    offset: int = 0,
    limit: int = 1200,
) -> dict[str, Any]:
    """Read paginated slices or keyword matches from a condensed tool-result handle."""
    return store.read_tool_result(
        handle_id,
        scope=scope,
        keyword=keyword,
        offset=offset,
        limit=limit,
    )


async def condense_tool_result(
    payload: Any,
    *,
    condenser: ToolResultCondenser,
    tool_name: str = "",
    summarizer: Callable[[str, str, int], Awaitable[str | None]] | None = None,
) -> CondensedToolResult:
    """Functional helper delegating to ``condenser.condense(...)``."""
    return await condenser.condense(payload, tool_name=tool_name, summarizer=summarizer)


__all__ = [
    "CondensedToolResult",
    "PersistentToolResultCAS",
    "StoredToolResult",
    "ToolCondenserConfig",
    "ToolResultCondenser",
    "ToolResultHandleStore",
    "compute_stable_handle_id",
    "condense_tool_result",
    "condense_tool_search_schema_payload",
    "deterministic_condense_payload",
    "read_tool_result",
]
