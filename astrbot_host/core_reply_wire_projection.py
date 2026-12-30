"""Read-only outbound wire projection for core-reply conversation history.

AstrBot 4.30 tracks conversation history mutations via ``ConversationHistoryObserver``
after ``on_llm_request``, ``on_agent_begin``, and ``on_agent_done``. Any plugin that
rewrites ``req.contexts`` or ``run_context.messages`` in place triggers
``context.rebased(origin="plugin")``, which rewrites persisted conversation history
and invalidates KV-cache prefixes across subsequent turns.

This module moves all history legality repairs (historical assistant reasoning cleanup, Breeze
``<pc_instr>`` normalization, tool-call pairing repair, orphan batch cleanup, and
undeclared ``companion_v2_*`` tool-call omission) into a pure copy-on-write
outbound wire projection installed on the active runner's provider boundary
(``_recorded_responses`` on AstrBot 4.30+, or ``_sanitize_contexts_for_provider``
on older hosts). ``req.contexts`` and ``run_context.messages`` stay 100% untouched.
"""

from __future__ import annotations

import asyncio
from collections import OrderedDict
from collections.abc import Mapping, Sequence
from contextlib import aclosing
from copy import copy as shallow_copy, deepcopy
from dataclasses import dataclass, replace
import hashlib
import inspect
import json
import logging
from pathlib import Path
import posixpath
import re
import threading
import time
from types import SimpleNamespace
from typing import Any
from urllib.parse import unquote, urlparse

try:
    from astrbot.core.agent.tool import FunctionTool, ToolSet
except Exception:  # pragma: no cover - pure-Python offline fallback
    class FunctionTool:  # type: ignore[no-redef]
        def __init__(self, *, name: str, description: str, parameters: dict[str, Any]):
            self.name = name
            self.description = description
            self.parameters = parameters

    class ToolSet:  # type: ignore[no-redef]
        def __init__(self, *, tools: list[Any]):
            self.tools = list(tools)

from companion_v2.conversation.history_compaction import (
    CompactionConfig,
    GroupTopicCardCache,
    RollingContextSummary,
    RollingGroupTopicCard,
    StepBatchHistoryCompactor,
    VALID_SUMMARY_ROLES,
    choose_step_batch_split,
    find_complete_turn_spans,
    history_prefix_digest,
    is_compaction_summary_message,
    is_turn_continuation_message,
    validate_tool_span_integrity,
)
from companion_v2.conversation.history_legality import (
    MISSING_TOOL_RESULT_TEXT,
    tool_call_pairing_is_legal,
)
from companion_v2.model_gateway.history_legality import sanitize_cross_provider_history
from companion_v2.conversation.tool_discovery import TOOL_SEARCH_NAME
from companion_v2.conversation.tool_result_condenser import (
    CondensedToolResult,
    PersistentToolResultCAS,
    StoredToolResult,
    ToolCondenserConfig,
    ToolResultCondenser,
    ToolResultHandleStore,
    compute_stable_handle_id,
    condense_tool_search_schema_payload,
    matches_conversation_scope,
)
from companion_v2.conversation.voice_markup import (
    extract_pc_instructions,
    strip_pc_instructions,
)
from companion_v2.proactive.cache_sharing import (
    BEGIN_DIALOGS_BOUNDARY_USER_CONTENT,
    build_begin_dialogs_boundary_messages,
    ends_with_begin_dialogs_boundary,
    insert_begin_dialogs_system_instruction,
    is_begin_dialogs_boundary_message,
)
from .core_reply_history_guard import (
    _copy_with,
    _current_turn_start,
    _event_ref,
    _factory_for,
    _is_companion_turn,
    _reasoning_trim_cutoff,
    _trim_assistant_reasoning,
)
from .core_reply_tool_guard import (
    DEFERRED_TOOL_META_NAMES,
    _call_name,
    _has_content,
    _value,
    declared_tool_names,
    summarize_names,
    turn_identity,
    undeclared_companion_calls,
)
from .core_reply_warm_compaction import (
    CRITICAL_CONTEXT_PRESSURE_RATIO,
    WarmCompactionCoordinator,
    WarmPrefixSnapshot,
    estimate_messages_tokens,
    evaluate_warm_compaction_trigger,
    resolve_model_max_context_tokens,
)
from .settings import RuntimeCompactionSettings, parse_runtime_compaction_settings

logger = logging.getLogger(__name__)

CORE_WIRE_PROJECTION_EXTRA = "_companion_v2_wire_projection"
CORE_WIRE_COMPACTION_EXTRA = "_companion_v2_wire_compaction"
READ_TOOL_RESULT_TOOL_NAME = "companion_v2_read_tool_result"
SCHEMA_SEARCH_META_TOOL_NAMES = frozenset({"astrbot_tool_search", TOOL_SEARCH_NAME})
PROXY_INVOKE_META_TOOL_NAMES = frozenset({"astrbot_invoke_tool", TOOL_SEARCH_NAME})
_SCHEMA_SEARCH_MIN_FOLD_CHARS = 320
READ_TOOL_RESULT_TOOL_DESCRIPTION = (
    "按句柄回查已被折叠的较早工具完整结果。支持按 keyword 检索匹配片段，或按 offset/limit 分段读取原文。"
    "仅在需要核对被折叠工具结果的完整细节时调用。"
)
READ_TOOL_RESULT_TOOL_PARAMETERS: dict[str, Any] = {
    "type": "object",
    "properties": {
        "handle_id": {
            "type": "string",
            "description": "被折叠工具结果中的句柄编号（例如 tr_xxxxxxxxxxxx）。",
        },
        "keyword": {
            "type": "string",
            "description": "可选：按字面关键词检索匹配行或上下文片段；留空则按 offset/limit 分段读取。",
        },
        "offset": {
            "type": "integer",
            "minimum": 0,
            "description": "可选：字符起始偏移量（默认 0）。",
        },
        "limit": {
            "type": "integer",
            "minimum": 1,
            "maximum": 16000,
            "description": "可选：本次最多返回的字符数（默认 1200，上限 16000）。",
        },
    },
    "required": ["handle_id"],
    "additionalProperties": False,
}
_UNSET = object()


def _clone_schema(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _clone_schema(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_clone_schema(item) for item in value]
    return value


@dataclass(frozen=True)
class WireProjectionStats:
    """Summary of read-only outbound wire transformations applied to a call."""

    reasoning_trimmed: int = 0
    pc_instr_normalized: int = 0
    pairing_filled: int = 0
    pairing_dropped_isolated: int = 0
    orphan_batches_removed: int = 0
    undeclared_calls_dropped: int = 0
    undeclared_results_dropped: int = 0
    undeclared_emptied: int = 0
    undeclared_names: tuple[str, ...] = ()
    tool_results_condensed: int = 0
    tool_result_chars_saved: int = 0
    history_compacted: int = 0
    history_summary_active: bool = False
    layered_images_decayed: int = 0
    layered_images_evicted: int = 0
    layered_captions_stripped: int = 0
    layered_captions_restored: int = 0
    banter_history_sliced: int = 0
    banter_prompt_blocks_stripped: int = 0
    warm_summary_promoted: bool = False
    warm_compaction_scheduled: bool = False
    submitted_images_evicted: int = 0
    begin_dialogs_boundary_inserted: int = 0

    @property
    def changed(self) -> bool:
        return bool(
            self.reasoning_trimmed
            or self.pc_instr_normalized
            or self.pairing_filled
            or self.pairing_dropped_isolated
            or self.orphan_batches_removed
            or self.undeclared_calls_dropped
            or self.undeclared_results_dropped
            or self.tool_results_condensed
            or self.history_compacted
            or self.history_summary_active
            or self.layered_images_decayed
            or self.layered_images_evicted
            or self.layered_captions_stripped
            or self.layered_captions_restored
            or self.banter_history_sliced
            or self.banter_prompt_blocks_stripped
            or self.warm_summary_promoted
            or self.submitted_images_evicted
            or self.begin_dialogs_boundary_inserted
        )


@dataclass
class _SessionCompactionCursor:
    compactor: StepBatchHistoryCompactor
    config_signature: tuple[Any, ...]
    compacted_through: int = 0
    compacted_prefix_hash: str = ""


class WireCompactionRuntime:
    """Bounded per-session state for non-destructive outbound wire compaction.

    Tracks per-session step-batch compaction cursors (so the KV prompt cache
    prefix stays byte-locked between step thresholds even though persisted
    AstrBot history is never mutated) and a bounded TTL/LRU handle store for
    condensed completed tool results.
    """

    def __init__(
        self,
        *,
        max_sessions: int = 256,
        ttl_seconds: float = 1800.0,
        max_handles: int = 1024,
        clock=time.monotonic,
        group_topic_cards: GroupTopicCardCache | None = None,
        cas_dir: Path | str | None = None,
        history_loader: Any = None,
    ) -> None:
        self._max_sessions = max(1, int(max_sessions))
        self._lock = threading.RLock()
        self._sqlite_io_lock = threading.Lock()
        self._discard_generation = 0
        self._epoch_key_versions: dict[str, int] = {}
        self._epoch_io_tasks: set[asyncio.Task[Any]] = set()
        self._sessions: OrderedDict[str, _SessionCompactionCursor] = OrderedDict()
        self._epoch_watermarks: OrderedDict[str, Any] = OrderedDict()
        self._storage_runtime: Any = None
        self.persistent_store: PersistentToolResultCAS | None = (
            PersistentToolResultCAS(cas_dir) if cas_dir is not None else None
        )
        self.handle_store = ToolResultHandleStore(
            ttl_seconds=ttl_seconds,
            max_handles=max_handles,
            clock=clock,
            persistent_store=self.persistent_store,
        )
        self._history_loader = history_loader
        self.group_topic_cards = group_topic_cards if group_topic_cards is not None else GroupTopicCardCache(max_groups=max_sessions)
        self.warm_coordinator = WarmCompactionCoordinator(
            max_sessions=self._max_sessions,
            clock=clock,
        )

    def warm_compaction_telemetry(self) -> dict[str, Any]:
        """Return thread-safe telemetry for 陪伴小屋 Token/Cache diagnostics & 「灵动升级」."""
        return self.warm_coordinator.telemetry_snapshot()

    def get_warm_snapshot(self, session_key: str) -> WarmPrefixSnapshot | None:
        return self.warm_coordinator.get_snapshot(session_key)

    async def await_warm_compaction(self, session_key: str, *, timeout: float = 5.0) -> bool:
        return await self.warm_coordinator.wait_for_session(session_key, timeout=timeout)

    async def flush_epoch_persistence(self, *, timeout: float = 2.0) -> None:
        """Await any pending background SQLite epoch persistence/cleanup tasks."""
        with self._lock:
            pending = [task for task in self._epoch_io_tasks if not task.done()]
        if not pending:
            return
        try:
            await asyncio.wait(pending, timeout=max(0.0, float(timeout)))
        except Exception:
            pass

    async def shutdown_warm_compaction(self) -> None:
        await self.warm_coordinator.shutdown()
        await self.flush_epoch_persistence(timeout=2.0)
        if self.persistent_store is not None:
            await self.persistent_store.await_pending_gc()

    def _run_storage_op_off_loop(self, fn: Any, *, label: str) -> bool:
        """Run a SQLite watermark operation off the asyncio event loop when a loop is active."""
        def _guarded() -> None:
            try:
                fn()
            except Exception as exc:
                logger.warning(
                    "[CompanionV2] wire_epoch SQLite 操作失败 op=%s error_type=%s",
                    label,
                    type(exc).__name__,
                )

        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            _guarded()
            return False

        async def _worker() -> None:
            await asyncio.to_thread(_guarded)

        task = loop.create_task(_worker(), name=f"companion:wire-epoch-{label}")
        with self._lock:
            self._epoch_io_tasks.add(task)

        def _cleanup(done: asyncio.Task[Any]) -> None:
            with self._lock:
                self._epoch_io_tasks.discard(done)

        task.add_done_callback(_cleanup)
        return True

    def discard_scope(self, scope: str) -> None:
        """Drop active compaction state and clean persisted SQLite epoch watermarks for *scope*."""
        from companion_v2.conversation.wire_epoch_compaction import WIRE_EPOCH_METADATA_NS
        dropped_epoch_keys: list[str] = []
        with self._lock:
            self._discard_generation += 1
            for key in tuple(self._sessions):
                if matches_conversation_scope(key, scope):
                    del self._sessions[key]
            for key in tuple(self._epoch_watermarks):
                if matches_conversation_scope(key, scope):
                    del self._epoch_watermarks[key]
                    dropped_epoch_keys.append(key)
            for key in tuple(self._epoch_key_versions):
                if matches_conversation_scope(key, scope):
                    self._epoch_key_versions[key] = self._epoch_key_versions.get(key, 0) + 1
                    if key not in dropped_epoch_keys:
                        dropped_epoch_keys.append(key)
            storage = self._storage_runtime
            self.warm_coordinator.discard_scope(scope)
        if storage is not None and callable(getattr(storage, "transaction", None)):
            def _discard_sqlite() -> None:
                from companion_v2.execution.models import digest as _meta_digest
                meta_keys = {f"{WIRE_EPOCH_METADATA_NS}{_meta_digest([k])}" for k in dropped_epoch_keys}
                like_prefix = f"{WIRE_EPOCH_METADATA_NS}%"
                with self._sqlite_io_lock:
                    with storage.transaction() as connection:
                        # Also scan persisted rows so cold-restart scopes not yet hydrated
                        # in self._epoch_watermarks are cleaned cleanly.
                        rows = connection.execute(
                            "SELECT key, value FROM runtime_metadata WHERE key LIKE ?",
                            (like_prefix,),
                        ).fetchall()
                        for row in rows:
                            rkey = row["key"] if isinstance(row, Mapping) or hasattr(row, "keys") else row[0]
                            rval = row["value"] if isinstance(row, Mapping) or hasattr(row, "keys") else row[1]
                            if rkey in meta_keys:
                                continue
                            if isinstance(rval, str) and rval:
                                try:
                                    parsed = json.loads(rval)
                                except Exception:
                                    parsed = None
                                stored_sk = str(parsed.get("session_key") or "").strip() if isinstance(parsed, dict) else ""
                                if stored_sk and matches_conversation_scope(stored_sk, scope):
                                    meta_keys.add(rkey)
                        for mk in meta_keys:
                            connection.execute("DELETE FROM runtime_metadata WHERE key = ?", (mk,))

            self._run_storage_op_off_loop(_discard_sqlite, label="discard_scope")

    def attach_storage_runtime(self, storage_runtime: Any) -> None:
        """Optionally bind a SQLite StorageRuntime for cross-restart Epoch watermark persistence."""
        with self._lock:
            self._storage_runtime = storage_runtime

    def _hydrate_epoch_watermark_sync(self, key: str, storage: Any) -> Any:
        from companion_v2.conversation.wire_epoch_compaction import (
            WIRE_EPOCH_METADATA_NS,
            WireEpochWatermark,
        )
        from companion_v2.execution.models import digest as _meta_digest

        meta_key = f"{WIRE_EPOCH_METADATA_NS}{_meta_digest([key])}"
        row = storage.read_one("SELECT value FROM runtime_metadata WHERE key = ?", (meta_key,))
        if row is not None:
            raw = row["value"] if isinstance(row, Mapping) or hasattr(row, "keys") else row[0]
            if isinstance(raw, str) and raw:
                return WireEpochWatermark.from_dict(json.loads(raw))
        return None

    async def preload_epoch_watermark_async(self, session_key: str) -> Any:
        """Pre-hydrate a session's SQLite Epoch watermark off the asyncio event loop."""
        key = str(session_key or "").strip()
        if not key:
            return None
        with self._lock:
            existing = self._epoch_watermarks.get(key)
            if existing is not None:
                self._epoch_watermarks.move_to_end(key)
                return existing
            storage = self._storage_runtime
        if storage is None or not callable(getattr(storage, "read_one", None)):
            return self.epoch_watermark_for(key)
        try:
            hydrated = await asyncio.to_thread(self._hydrate_epoch_watermark_sync, key, storage)
        except Exception as exc:
            logger.debug(
                "[CompanionV2] wire_epoch 异步预热跳过 key=%s error_type=%s",
                key,
                type(exc).__name__,
            )
            hydrated = None
        from companion_v2.conversation.wire_epoch_compaction import WireEpochWatermark
        with self._lock:
            existing = self._epoch_watermarks.get(key)
            if existing is not None:
                return existing
            wm = hydrated if hydrated is not None else WireEpochWatermark()
            self._epoch_watermarks[key] = wm
            self._epoch_watermarks.move_to_end(key)
            while len(self._epoch_watermarks) > self._max_sessions:
                self._epoch_watermarks.popitem(last=False)
            return wm

    def epoch_watermark_for(self, session_key: str):
        """Return or hydrate the bounded per-session ``WireEpochWatermark``."""
        from companion_v2.conversation.wire_epoch_compaction import WireEpochWatermark
        key = str(session_key or "").strip()
        with self._lock:
            wm = self._epoch_watermarks.get(key)
            if wm is not None:
                self._epoch_watermarks.move_to_end(key)
                return wm
            storage = self._storage_runtime
        hydrated: WireEpochWatermark | None = None
        in_running_loop = False
        try:
            asyncio.get_running_loop()
            in_running_loop = True
        except RuntimeError:
            in_running_loop = False
        if key and storage is not None and callable(getattr(storage, "read_one", None)):
            if in_running_loop:
                # Never block the main asyncio event loop with synchronous SQLite reads;
                # schedule non-blocking background hydration if not preloaded yet.
                def _bg_hydrate() -> None:
                    loaded = self._hydrate_epoch_watermark_sync(key, storage)
                    if loaded is None:
                        return
                    with self._lock:
                        cur = self._epoch_watermarks.get(key)
                        if cur is not None and cur.tool_epoch_end == 0 and cur.image_epoch_end == 0:
                            cur.tool_epoch_end = loaded.tool_epoch_end
                            cur.tool_epoch_prefix_hash = loaded.tool_epoch_prefix_hash
                            cur.tool_epoch_advances = loaded.tool_epoch_advances
                            cur.image_epoch_end = loaded.image_epoch_end
                            cur.image_epoch_prefix_hash = loaded.image_epoch_prefix_hash
                            cur.image_epoch_advances = loaded.image_epoch_advances

                self._run_storage_op_off_loop(_bg_hydrate, label="hydrate_watermark")
            else:
                try:
                    hydrated = self._hydrate_epoch_watermark_sync(key, storage)
                except Exception as exc:
                    logger.debug(
                        "[CompanionV2] wire_epoch 同步读取跳过 key=%s error_type=%s",
                        key,
                        type(exc).__name__,
                    )
                    hydrated = None
        with self._lock:
            existing = self._epoch_watermarks.get(key)
            if existing is not None:
                return existing
            wm = hydrated if hydrated is not None else WireEpochWatermark()
            self._epoch_watermarks[key] = wm
            self._epoch_watermarks.move_to_end(key)
            while len(self._epoch_watermarks) > self._max_sessions:
                self._epoch_watermarks.popitem(last=False)
            return wm

    def persist_epoch_watermark(self, session_key: str, watermark: Any) -> None:
        """Persist updated Epoch watermark to SQLite ``runtime_metadata`` off the event loop."""
        from companion_v2.conversation.wire_epoch_compaction import WIRE_EPOCH_METADATA_NS
        key = str(session_key or "").strip()
        if not key:
            return
        with self._lock:
            storage = self._storage_runtime
            max_rows = max(16, int(self._max_sessions))
            write_ver = self._epoch_key_versions.get(key, 0) + 1
            self._epoch_key_versions[key] = write_ver
            if len(self._epoch_key_versions) > max_rows * 4:
                for stale_k in tuple(self._epoch_key_versions):
                    if stale_k != key and stale_k not in self._epoch_watermarks:
                        self._epoch_key_versions.pop(stale_k, None)
                        if len(self._epoch_key_versions) <= max_rows * 2:
                            break
        if storage is None or not callable(getattr(storage, "transaction", None)):
            return
        from companion_v2.execution.models import digest as _meta_digest
        meta_key = f"{WIRE_EPOCH_METADATA_NS}{_meta_digest([key])}"
        try:
            payload = watermark.to_dict() if hasattr(watermark, "to_dict") else json.loads(watermark.encode_json())
            payload["session_key"] = key
            payload["updated_at"] = round(time.time(), 3)
            encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        except Exception as exc:
            logger.debug("[CompanionV2] wire_epoch 编码跳过 key=%s error_type=%s", key, type(exc).__name__)
            return

        def _persist_sqlite() -> None:
            like_prefix = f"{WIRE_EPOCH_METADATA_NS}%"
            with self._sqlite_io_lock:
                with self._lock:
                    if self._epoch_key_versions.get(key, 0) != write_ver:
                        return
                with storage.transaction() as connection:
                    connection.execute(
                        "INSERT OR REPLACE INTO runtime_metadata (key, value) VALUES (?, ?)",
                        (meta_key, encoded),
                    )
                    rows = connection.execute(
                        "SELECT key, value FROM runtime_metadata WHERE key LIKE ?",
                        (like_prefix,),
                    ).fetchall()
                    if len(rows) > max_rows:
                        scored: list[tuple[float, str]] = []
                        for row in rows:
                            rkey = row["key"] if isinstance(row, Mapping) or hasattr(row, "keys") else row[0]
                            rval = row["value"] if isinstance(row, Mapping) or hasattr(row, "keys") else row[1]
                            ts = 0.0
                            if isinstance(rval, str) and rval:
                                try:
                                    parsed = json.loads(rval)
                                    if isinstance(parsed, dict) and isinstance(parsed.get("updated_at"), (int, float)):
                                        ts = float(parsed["updated_at"])
                                except Exception:
                                    ts = 0.0
                            scored.append((ts, str(rkey)))
                        scored.sort(key=lambda item: (item[0], item[1]))
                        evict_count = len(scored) - max_rows
                        for _, stale_key in scored[:evict_count]:
                            if stale_key != meta_key:
                                connection.execute("DELETE FROM runtime_metadata WHERE key = ?", (stale_key,))

        self._run_storage_op_off_loop(_persist_sqlite, label="persist_watermark")

    def attach_persistent_cas(self, cas_dir: Path | str) -> PersistentToolResultCAS:
        """Bind a durable disk CAS store for cross-restart lossless handle read-back."""
        with self._lock:
            store = PersistentToolResultCAS(
                cas_dir,
                max_payload_chars=self.handle_store.max_payload_chars,
            )
            self.persistent_store = store
            self.handle_store.persistent_store = store
            return store

    def record_group_topic_card(
        self,
        group_key: str,
        evicted_messages: Sequence[Mapping[str, Any]],
    ) -> RollingGroupTopicCard | None:
        return self.group_topic_cards.update(group_key, evicted_messages)

    def get_group_topic_card(self, group_key: str) -> RollingGroupTopicCard | None:
        return self.group_topic_cards.get(group_key)

    def cursor_for(
        self,
        session_key: str,
        config: CompactionConfig,
    ) -> _SessionCompactionCursor:
        sig = (
            config.max_messages,
            config.max_chars,
            config.target_retain_ratio,
            config.min_recent_messages,
            config.summary_role,
            config.max_summary_chars,
            config.mode,
            config.trigger_ratio,
            config.private_max_messages,
            config.private_max_chars,
            config.group_max_messages,
            config.group_max_chars,
            config.provider_id,
        )
        with self._lock:
            cursor = self._sessions.get(session_key)
            if cursor is None or cursor.config_signature != sig:
                cursor = _SessionCompactionCursor(
                    compactor=StepBatchHistoryCompactor(config),
                    config_signature=sig,
                )
                self._sessions[session_key] = cursor
            self._sessions.move_to_end(session_key)
            while len(self._sessions) > self._max_sessions:
                self._sessions.popitem(last=False)
            return cursor

    def get_cursor(self, session_key: str) -> _SessionCompactionCursor | None:
        with self._lock:
            return self._sessions.get(session_key)

    def read_tool_result(
        self,
        handle_id: str,
        *,
        scope: str = "",
        keyword: str = "",
        offset: int = 0,
        limit: int = 1200,
    ) -> dict[str, Any]:
        with self._lock:
            return self.handle_store.read_tool_result(
                handle_id,
                scope=scope,
                keyword=keyword,
                offset=offset,
                limit=limit,
            )


def _tool_text(message):
    content = _value(message, "content")
    if isinstance(content, str):
        return content
    return "\n".join(_value(item, "text") for item in content or ()
                      if _value(item, "type") == "text" and isinstance(_value(item, "text"), str))


def _live_tool(request, name):
    func_tool = _value(request, "func_tool")
    tools = _value(func_tool, "tools", ()) or ()
    found = next(
        (
            tool for tool in tools
            if _value(tool, "name") == name
            and _value(tool, "active", True)
            and callable(getattr(tool, "call", None))
        ),
        None,
    )
    if found is not None:
        return found
    registry = getattr(func_tool, "_deferred_registry", None)
    deferred_map = getattr(registry, "deferred_by_name", None)
    if isinstance(deferred_map, Mapping):
        candidate = deferred_map.get(name)
        if (
            candidate is not None
            and _value(candidate, "active", True)
            and callable(getattr(candidate, "call", None))
        ):
            return candidate
    return None


def _is_tool_authorized_for_request(request, name: str) -> bool:
    """Return True when ``name`` is a static schema-search meta-tool or live on ``request``."""
    if not name:
        return False
    if name in SCHEMA_SEARCH_META_TOOL_NAMES:
        return True
    return _live_tool(request, name) is not None


class CompanionReadToolResultTool(FunctionTool):
    """Event- and session-scoped production tool for reading condensed tool outputs."""

    # Pin directly onto AstrBot's static ``wire_tool_set`` in deferred_tool_search mode
    # so the model can recover any folded payload immediately without an extra tool_search round.
    always_load: bool = True

    def __init__(
        self,
        event: Any,
        *,
        runtime: WireCompactionRuntime,
        session_key: str,
        request: Any = None,
    ) -> None:
        super().__init__(
            name=READ_TOOL_RESULT_TOOL_NAME,
            description=READ_TOOL_RESULT_TOOL_DESCRIPTION,
            parameters=_clone_schema(READ_TOOL_RESULT_TOOL_PARAMETERS),
        )
        self.always_load = True
        self._event = event
        self._runtime = runtime
        self._session_key = str(session_key or "")
        self._request = request
        self._sources = {}

    def bind_source(self, handle, message, call_id, tool_name):
        # Pin references to existing originals for active-request verification;
        # durable CAS / persisted conversation history provides cross-restart recovery.
        entry = self._runtime.handle_store.get(handle, scope=self._session_key)
        if (
            entry is None
            or not call_id
            or not tool_name
            or not _is_tool_authorized_for_request(self._request, tool_name)
        ):
            return False
        if (
            self._runtime.persistent_store is None
            and len(self._sources) >= self._runtime.handle_store.max_handles
        ):
            return False
        previous = self._sources.get(handle)
        if previous and previous[0].sha256 != entry.sha256:
            return False
        if len(self._sources) < self._runtime.handle_store.max_handles or handle in self._sources:
            self._sources[handle] = (entry, message, call_id, tool_name)
        return True

    def _resolve_from_history(self, handle: str) -> StoredToolResult | None:
        """Fallback lookup against unmodified persisted conversation messages / events."""
        candidate_sequences: list[Sequence[Any]] = []
        raw_contexts = _value(self._request, "contexts")
        if isinstance(raw_contexts, Sequence) and not isinstance(raw_contexts, (str, bytes)):
            candidate_sequences.append(raw_contexts)
        loader = getattr(self._runtime, "_history_loader", None)
        if callable(loader):
            try:
                loaded = loader(self._session_key)
                if isinstance(loaded, Sequence) and not isinstance(loaded, (str, bytes)):
                    candidate_sequences.append(loaded)
            except Exception:
                pass
        for seq in candidate_sequences:
            call_info = _resolve_completed_tool_calls(seq)
            for msg in seq:
                if _value(msg, "role") != "tool":
                    continue
                call_id = _value(msg, "tool_call_id") or _value(msg, "call_id")
                resolved_name = _effective_completed_tool_name(msg, call_id, call_info)
                if not resolved_name or resolved_name == READ_TOOL_RESULT_TOOL_NAME:
                    continue
                if not _is_tool_authorized_for_request(self._request, resolved_name):
                    continue
                text = _tool_text(msg)
                if not text or text == MISSING_TOOL_RESULT_TEXT or text.startswith("[condensed"):
                    continue
                if compute_stable_handle_id(text, tool_name=resolved_name, scope=self._session_key) != handle:
                    continue
                digest_hex = hashlib.sha256(text.encode("utf-8", errors="replace")).hexdigest()
                return StoredToolResult(
                    handle_id=handle,
                    tool_name=resolved_name,
                    payload=text,
                    char_count=len(text),
                    sha256=digest_hex,
                    created_at=0.0,
                    expires_at=0.0,
                    scope=self._session_key,
                )
        return None

    def _live_source(self, handle):
        if not _is_companion_turn(self._event):
            return None
        binding = self._event.get_extra(CORE_WIRE_COMPACTION_EXTRA)
        if (
            not isinstance(binding, Mapping)
            or binding.get("reader") is not self
            or binding.get("runtime") is not self._runtime
            or _live_tool(self._request, READ_TOOL_RESULT_TOOL_NAME) is not self
            or _compaction_session_key(self._event, self._request) != self._session_key
        ):
            return None

        source = self._sources.get(handle)
        if source is not None:
            entry, message, call_id, name = source
            if (
                not _is_tool_authorized_for_request(self._request, name)
                or _value(message, "role") != "tool"
                or (_value(message, "tool_call_id") or _value(message, "call_id")) != call_id
            ):
                return None
            text = _tool_text(message)
            if (
                len(text) != entry.char_count
                or text != entry.payload
                or hashlib.sha256(text.encode("utf-8", errors="replace")).hexdigest() != entry.sha256
            ):
                return None
            return entry

        # Cross-restart / compacted-history recovery via durable CAS or persisted history.
        persisted = self._runtime.handle_store.get_persistent(handle, scope=self._session_key)
        if persisted is not None:
            if (
                persisted.scope == self._session_key
                and _is_tool_authorized_for_request(self._request, persisted.tool_name)
                and hashlib.sha256(persisted.payload.encode("utf-8", errors="replace")).hexdigest() == persisted.sha256
            ):
                return persisted
            return None

        return self._resolve_from_history(handle)

    async def call(self, context: Any, **kwargs: Any) -> str:
        native_event = getattr(getattr(context, "context", None), "event", None)
        if native_event is not self._event:
            return json.dumps(
                {
                    "ok": False,
                    "code": "event_mismatch",
                    "error": "tool does not belong to the active turn event",
                    "content": "",
                },
                ensure_ascii=False,
            )
        raw_handle = kwargs.get("handle_id")
        if not isinstance(raw_handle, str) or not raw_handle.strip():
            return json.dumps(
                {
                    "ok": False,
                    "code": "invalid_handle_id",
                    "error": "handle_id must be a non-empty string",
                    "content": "",
                },
                ensure_ascii=False,
            )
        raw_keyword = kwargs.get("keyword", "")
        if raw_keyword is None:
            raw_keyword = ""
        if not isinstance(raw_keyword, str):
            return json.dumps(
                {
                    "ok": False,
                    "code": "invalid_keyword",
                    "error": "keyword must be a string",
                    "content": "",
                },
                ensure_ascii=False,
            )
        raw_offset = kwargs.get("offset", 0)
        if raw_offset is None:
            raw_offset = 0
        if isinstance(raw_offset, bool) or not isinstance(raw_offset, int) or raw_offset < 0:
            return json.dumps(
                {
                    "ok": False,
                    "code": "invalid_offset",
                    "error": "offset must be a non-negative integer",
                    "content": "",
                },
                ensure_ascii=False,
            )
        raw_limit = kwargs.get("limit", 1200)
        if raw_limit is None:
            raw_limit = 1200
        if isinstance(raw_limit, bool) or not isinstance(raw_limit, int) or raw_limit < 1:
            return json.dumps(
                {
                    "ok": False,
                    "code": "invalid_limit",
                    "error": "limit must be a positive integer",
                    "content": "",
                },
                ensure_ascii=False,
            )
        from .core_reply import CORE_REPLY_CONTEXT_EXTRA, is_core_reply_turn_discarded

        handle = raw_handle.strip()
        core = self._event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
        authorize = core.get("_authorize_media_prefetch") if isinstance(core, Mapping) else None
        try:
            if callable(authorize):
                await authorize()
            entry = None if is_core_reply_turn_discarded(self._event) else self._live_source(handle)
        except Exception:
            entry = None
        if entry is None:
            return json.dumps({"ok": False, "code": "handle_not_found_or_expired", "content": ""})
        result = self._runtime.handle_store.read_entry(entry, keyword=raw_keyword, offset=raw_offset, limit=raw_limit)
        return json.dumps(result, ensure_ascii=False)


def _replace_request_toolset(req: Any, tools: list[Any]) -> None:
    ordered = sorted(
        tools,
        key=lambda tool: (
            str(getattr(tool, "name", "") or ""),
            str(getattr(tool, "description", "") or ""),
        ),
    )
    tool_set = getattr(req, "func_tool", None)
    if isinstance(tool_set, ToolSet):
        ts_cls = type(tool_set)
        if all(isinstance(item, FunctionTool) for item in ordered):
            rebuilt = object.__new__(ts_cls)
            object.__setattr__(rebuilt, "tools", ordered)
        else:
            rebuilt = ts_cls(tools=ordered)
        registry = getattr(tool_set, "_deferred_registry", None)
        if registry is not None:
            object.__setattr__(rebuilt, "_deferred_registry", registry)
        req.func_tool = rebuilt
        return
    scoped = shallow_copy(tool_set)
    scoped.tools = ordered
    req.func_tool = scoped


def _strip_read_tool_result_tool(req: Any) -> bool:
    tool_set = getattr(req, "func_tool", None)
    tools = getattr(tool_set, "tools", None)
    if not isinstance(tools, (list, tuple)):
        return False
    kept = [
        tool
        for tool in tools
        if not isinstance(tool, CompanionReadToolResultTool)
        and getattr(tool, "name", None) != READ_TOOL_RESULT_TOOL_NAME
    ]
    if len(kept) == len(tools):
        return False
    _replace_request_toolset(req, kept)
    return True


def _compaction_blocked_for_non_whitelisted_group(event: Any) -> bool:
    """Return True when *event* is a lightweight or non-persistent non-whitelisted group turn.

    - ``admin_split_voice`` (``lightweight_presentation_only=True`` or
      ``allow_companion_prompt_and_tools=False``) must never receive injected
      companion tools (``companion_v2_read_tool_result``) or persist CAS files.
    - ``admin_full_companion`` (``persist_in_group_directory=False``) must not
      write persistent CAS files to ``data_root/tool_result_cas/`` on disk.
    """
    if event is None:
        return False
    getter = getattr(event, "get_extra", None)
    if not callable(getter):
        return False
    try:
        from .core_reply import CORE_REPLY_CONTEXT_EXTRA
        from .group_scope_resolver import get_frozen_group_decision

        core = getter(CORE_REPLY_CONTEXT_EXTRA)
        prepared = core.get("prepared") if isinstance(core, Mapping) else None
        if isinstance(prepared, Mapping) and prepared.get("lightweight_presentation_only") is True:
            return True
        decision = (
            prepared.get("group_capability_decision")
            if isinstance(prepared, Mapping)
            else None
        ) or get_frozen_group_decision(event)
        if decision is not None and (
            getattr(decision, "lightweight_presentation_only", False)
            or not getattr(decision, "allow_companion_prompt_and_tools", True)
            or not getattr(decision, "persist_in_group_directory", True)
        ):
            return True
    except Exception:
        return False
    return False


def inject_read_tool_result_tool(
    event: Any,
    req: Any,
    *,
    runtime: WireCompactionRuntime | None,
    session_key: str,
) -> bool:
    """Register ``companion_v2_read_tool_result`` onto ``req.func_tool`` for managed turns."""
    if _compaction_blocked_for_non_whitelisted_group(event):
        if req is not None:
            _strip_read_tool_result_tool(req)
        return False
    if event is None or req is None or runtime is None or not _is_companion_turn(event):
        return False
    tool_set = getattr(req, "func_tool", None)
    if tool_set is None:
        return False
    raw_tools = getattr(tool_set, "tools", None)
    if not isinstance(raw_tools, (list, tuple)):
        return False
    kept = [
        tool
        for tool in raw_tools
        if not isinstance(tool, CompanionReadToolResultTool)
        and getattr(tool, "name", None) != READ_TOOL_RESULT_TOOL_NAME
    ]
    kept.append(
        CompanionReadToolResultTool(
            event,
            runtime=runtime,
            session_key=session_key,
            request=req,
        )
    )
    _replace_request_toolset(req, kept)
    return True


def _clone_message_update(message: Any, key: str, value: Any) -> Any:
    if isinstance(message, Mapping):
        cloned = dict(message)
        cloned[key] = value
        return cloned
    model_copy = getattr(message, "model_copy", None)
    if callable(model_copy):
        cloned = model_copy(update={key: value})
        private = getattr(message, "__pydantic_private__", None)
        if private:
            cloned.__pydantic_private__ = dict(private)
        return cloned
    return message


def _clone_message_drop(message: Any, key: str) -> Any:
    if isinstance(message, Mapping):
        if key not in message:
            return message
        return {k: v for k, v in message.items() if k != key}
    model_copy = getattr(message, "model_copy", None)
    if callable(model_copy):
        cloned = model_copy(update={key: None})
        private = getattr(message, "__pydantic_private__", None)
        if private:
            cloned.__pydantic_private__ = dict(private)
        return cloned
    return message


def _project_trim_reasoning(
    messages: list[Any],
    *,
    current_prompt=None,
    trim_signed=False,
    keep_recent_turns: int = 0,
) -> tuple[list[Any], int]:
    working: list[Any] | None = None
    trimmed = removed_chars = 0
    current_turn_start = _current_turn_start(messages, current_prompt)
    trim_end = _reasoning_trim_cutoff(messages, current_turn_start, keep_recent_turns)
    for index, message in enumerate(messages[:trim_end]):
        updated, removed, changed = _trim_assistant_reasoning(
            message, trim_signed=trim_signed and current_turn_start < len(messages),
        )
        removed_chars += removed
        if changed:
            if working is None:
                working = list(messages)
            working[index] = updated
            trimmed += 1
    if trimmed:
        logger.info("[CompanionV2] 历史思考裁剪 removed_chars=%s", removed_chars)
    return (working if working is not None else messages), trimmed


def _project_normalize_pc_instructions(messages: list[Any]) -> tuple[list[Any], int]:
    working: list[Any] | None = None
    normalized = 0
    for index, message in enumerate(messages):
        if _value(message, "role") != "assistant":
            continue
        content = _value(message, "content")
        if not isinstance(content, list):
            continue
        updated = []
        msg_changed = False
        for part in content:
            text = _value(part, "text") if _value(part, "type") == "text" else None
            if isinstance(text, str) and "<pc_instr" in text and "```" not in text:
                notes = extract_pc_instructions(text)
                cleaned = strip_pc_instructions(text)
                if len(notes) == 1:
                    cleaned = f"<pc_instr>{notes[0]}</pc_instr>\n" + cleaned.lstrip("\n")
                if cleaned != text:
                    part = _copy_with(part, "text", cleaned)
                    msg_changed = True
            updated.append(part)
        if msg_changed:
            if working is None:
                working = list(messages)
            working[index] = _clone_message_update(message, "content", updated)
            normalized += 1
    return (working if working is not None else messages), normalized


def _project_drop_orphan_tool_batches(messages: list[Any]) -> tuple[list[Any], int]:
    """Non-mutating equivalent of ``repair_tool_call_history`` for unmanaged turns."""
    output: list[Any] = []
    removed = 0
    index = 0
    total = len(messages)
    while index < total:
        message = messages[index]
        role = _value(message, "role")
        tool_calls = _value(message, "tool_calls")
        if not (role == "assistant" and tool_calls):
            output.append(message)
            index += 1
            continue
        end = index + 1
        while end < total and _value(messages[end], "role") == "tool":
            end += 1
        answered = {
            str(_value(part, "tool_call_id"))
            for part in messages[index + 1:end]
            if _value(part, "tool_call_id") is not None
        }
        identifiers = [
            str(_value(call, "id"))
            for call in tool_calls
            if _value(call, "id") is not None
        ]
        if identifiers and set(identifiers) <= answered:
            output.append(message)
            output.extend(messages[index + 1:end])
            index = end
            continue
        removed += 1
        if _has_content(message):
            output.append(_clone_message_drop(message, "tool_calls"))
        index = end
    if not removed:
        return messages, 0
    return output, removed


def _project_drop_undeclared_companion_calls(
    messages: list[Any],
    declared: frozenset[str] | None,
) -> tuple[list[Any], dict[str, Any]]:
    """Copy-on-write equivalent of ``drop_undeclared_companion_calls``."""
    if not messages or declared is None:
        return messages, {}
    dropped = undeclared_companion_calls(messages, declared)
    if not dropped:
        return messages, {}
    names = sorted({item["name"] for item in dropped})
    ids = {item["id"] for item in dropped if isinstance(item.get("id"), str) and item["id"]}
    by_message: dict[int, set[str]] = {}
    for item in dropped:
        by_message.setdefault(id(item["message"]), set()).add(item["name"])
    survivors: list[Any] = []
    results = 0
    emptied = 0
    for message in messages:
        if _value(message, "role") == "tool" and _value(message, "tool_call_id") in ids:
            results += 1
            continue
        wanted = by_message.get(id(message))
        if wanted:
            calls = list(_value(message, "tool_calls") or ())
            kept = [call for call in calls if _call_name(call) not in wanted]
            if len(kept) != len(calls):
                if kept:
                    survivors.append(_clone_message_update(message, "tool_calls", kept))
                    continue
                cloned = _clone_message_drop(message, "tool_calls")
                if not _has_content(cloned):
                    emptied += 1
                    continue
                survivors.append(cloned)
                continue
        survivors.append(message)
    return survivors, {
        "names": names,
        "calls": len(dropped),
        "results": results,
        "emptied": emptied,
    }


def _resolve_declared_tools(req: Any, func_tool: Any) -> frozenset[str] | None:
    if func_tool is not _UNSET:
        wire_declared = declared_tool_names(SimpleNamespace(func_tool=func_tool))
        if wire_declared and (wire_declared & DEFERRED_TOOL_META_NAMES):
            req_declared = declared_tool_names(req)
            if req_declared is not None:
                return wire_declared | req_declared
        return wire_declared
    return declared_tool_names(req)


def _compaction_session_key(event: Any, req: Any) -> str:
    parts: list[str] = []
    umo = getattr(event, "unified_msg_origin", None) if event is not None else None
    if isinstance(umo, str) and umo.strip():
        parts.append(umo.strip())
    conv = getattr(req, "conversation", None) if req is not None else None
    cid = getattr(conv, "cid", None) if conv is not None else None
    if isinstance(cid, str) and cid.strip():
        parts.append(f"cid:{cid.strip()}")
    from .core_reply import CORE_REPLY_CONTEXT_EXTRA
    getter = getattr(event, "get_extra", None)
    core = getter(CORE_REPLY_CONTEXT_EXTRA) if callable(getter) else None
    context = _value(_value(core, "prepared"), "context")
    if key := getattr(context, "key", None):
        parts.append(str(key))
    return "::".join(parts) if parts else f"__ephemeral__:{id(event)}"


def attach_core_reply_wire_compaction(
    event: Any,
    req: Any = None,
    *,
    config: Any = None,
    runtime: WireCompactionRuntime | None = None,
) -> bool:
    """Attach opt-in wire compaction policy during ``on_llm_request`` without mutating ``req.contexts``.

    When ``tool_result_compaction_enabled`` is active on a managed turn with tools
    declared, also registers the session-scoped ``companion_v2_read_tool_result``
    production tool onto ``req.func_tool`` so condensed payloads can be retrieved
    end-to-end on demand.

    Returns ``False`` (and clears any stale binding) when both compaction toggles are
    disabled (default), guaranteeing zero CPU overhead and 100% untouched requests.
    """
    if event is None:
        return False
    from .core_reply_perception import is_group_banter_zero_tool_mode

    setter = getattr(event, "set_extra", None)
    if is_group_banter_zero_tool_mode(event) or _compaction_blocked_for_non_whitelisted_group(event):
        if req is not None:
            _strip_read_tool_result_tool(req)
        if callable(setter):
            try:
                setter(CORE_WIRE_COMPACTION_EXTRA, None)
            except Exception:
                pass
        return False
    settings = parse_runtime_compaction_settings(config, strict=False)
    if not settings.any_enabled:
        if req is not None:
            _strip_read_tool_result_tool(req)
        if callable(setter):
            try:
                setter(CORE_WIRE_COMPACTION_EXTRA, None)
            except Exception:
                pass
        return False
    session_key = _compaction_session_key(event, req)
    binding = {
        "settings": settings,
        "runtime": runtime,
        "session_key": session_key,
    }
    if callable(setter):
        try:
            setter(CORE_WIRE_COMPACTION_EXTRA, binding)
        except Exception:
            return False
    if req is not None:
        if settings.tool_result.enabled and runtime is not None:
            if inject_read_tool_result_tool(event, req, runtime=runtime, session_key=session_key):
                binding["reader"] = _live_tool(req, READ_TOOL_RESULT_TOOL_NAME)
        else:
            _strip_read_tool_result_tool(req)
    return True


def _resolve_compaction_binding(
    event: Any,
    req: Any,
    config: Any,
    compaction_runtime: WireCompactionRuntime | None,
) -> tuple[RuntimeCompactionSettings, WireCompactionRuntime | None, str]:
    from .core_reply_perception import is_group_banter_zero_tool_mode

    if is_group_banter_zero_tool_mode(event) or _compaction_blocked_for_non_whitelisted_group(event):
        return RuntimeCompactionSettings(), None, ""
    attached: dict[str, Any] | None = None
    getter = getattr(event, "get_extra", None) if event is not None else None
    if callable(getter):
        try:
            raw = getter(CORE_WIRE_COMPACTION_EXTRA)
            if isinstance(raw, dict):
                attached = raw
        except Exception:
            attached = None

    if config is not None:
        settings = parse_runtime_compaction_settings(config, strict=False)
    elif attached is not None and isinstance(attached.get("settings"), RuntimeCompactionSettings):
        settings = attached["settings"]
    else:
        settings = RuntimeCompactionSettings()

    runtime = compaction_runtime
    if runtime is None and attached is not None and isinstance(attached.get("runtime"), WireCompactionRuntime):
        runtime = attached["runtime"]
    if not settings.any_enabled and runtime is None:
        return settings, None, ""
    if runtime is None:
        runtime = WireCompactionRuntime()
    if runtime._storage_runtime is None and event is not None and callable(getattr(event, "get_extra", None)):
        try:
            from .core_reply import CORE_REPLY_CONTEXT_EXTRA
            core_state = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
            app_obj = core_state.get("application") if isinstance(core_state, Mapping) else None
            storage_rt = getattr(app_obj, "runtime", None)
            if storage_rt is not None and callable(getattr(storage_rt, "read_one", None)):
                runtime.attach_storage_runtime(storage_rt)
        except Exception:
            pass

    session_key = (
        str(attached.get("session_key") or "").strip()
        if attached is not None and config is None
        else ""
    ) or _compaction_session_key(event, req)
    return settings, runtime, session_key


def _to_compaction_dict(message: Any) -> dict[str, Any]:
    """Project a dict or AstrBot ``Message`` into a canonical dict for compaction analysis."""
    role = str(_value(message, "role") or "")
    raw_content = _value(message, "content")
    if isinstance(raw_content, str) or raw_content is None:
        content: Any = raw_content
    elif isinstance(raw_content, Sequence) and not isinstance(raw_content, (bytes, bytearray)):
        parts: list[Any] = []
        for part in raw_content:
            if isinstance(part, str):
                parts.append(part)
            elif isinstance(part, Mapping):
                parts.append(dict(part))
            else:
                part_type = _value(part, "type")
                part_dict: dict[str, Any] = {}
                if part_type is not None:
                    part_dict["type"] = str(part_type)
                for attr in ("text", "think", "content", "id", "tool_use_id", "tool_call_id", "signature", "encrypted"):
                    val = _value(part, attr)
                    if val is not None:
                        part_dict[attr] = val
                image_url = _value(part, "image_url")
                if image_url is not None:
                    url_val = _value(image_url, "url")
                    if url_val is not None:
                        img_entry: dict[str, Any] = {"url": str(url_val)}
                        tool_res_idx = _value(image_url, "tool_result_index")
                        if tool_res_idx is not None:
                            img_entry["tool_result_index"] = tool_res_idx
                        part_dict["image_url"] = img_entry
                    else:
                        part_dict["image_url"] = str(image_url)
                parts.append(part_dict)
        content = parts
    else:
        content = str(raw_content)

    projected: dict[str, Any] = {"role": role, "content": content}
    name = _value(message, "name")
    if name is not None:
        projected["name"] = str(name)
    tool_call_id = _value(message, "tool_call_id")
    if tool_call_id is not None:
        projected["tool_call_id"] = str(tool_call_id)
    call_id = _value(message, "call_id")
    if call_id is not None:
        projected["call_id"] = str(call_id)
    reasoning_signature = _value(message, "reasoning_signature")
    if reasoning_signature is not None:
        projected["reasoning_signature"] = str(reasoning_signature)
    reasoning_content = _value(message, "reasoning_content")
    if reasoning_content is not None:
        projected["reasoning_content"] = str(reasoning_content)
    legacy_fn_call = _value(message, "function_call")
    if isinstance(legacy_fn_call, Mapping):
        projected["function_call"] = dict(legacy_fn_call)
    legacy_tools_ids = _value(message, "tools_call_id")
    if isinstance(legacy_tools_ids, Sequence) and not isinstance(legacy_tools_ids, (str, bytes)):
        projected["tools_call_id"] = [str(item) for item in legacy_tools_ids]
    legacy_tools_names = _value(message, "tools_call_name")
    if isinstance(legacy_tools_names, Sequence) and not isinstance(legacy_tools_names, (str, bytes)):
        projected["tools_call_name"] = [str(item) for item in legacy_tools_names]
    raw_calls = _value(message, "tool_calls")
    if isinstance(raw_calls, Sequence) and not isinstance(raw_calls, (str, bytes)):
        calls_out: list[dict[str, Any]] = []
        for call in raw_calls:
            cid = _value(call, "id")
            fn = _value(call, "function")
            fn_name = _call_name(call)
            fn_args = _value(fn, "arguments") if fn is not None else _value(call, "arguments")
            call_entry: dict[str, Any] = {
                "type": str(_value(call, "type") or "function"),
                "function": {
                    "name": str(fn_name or ""),
                    "arguments": fn_args if isinstance(fn_args, str) else str(fn_args or ""),
                },
            }
            if cid is not None:
                call_entry["id"] = str(cid)
            calls_out.append(call_entry)
        if calls_out:
            projected["tool_calls"] = calls_out
    if _value(message, "_turn_continuation", False):
        projected["_turn_continuation"] = True
    if _value(message, "_is_begin_dialog", False):
        projected["_is_begin_dialog"] = True
    if _value(message, "_synthetic_source", None) == "begin_dialogs":
        projected["_synthetic_source"] = "begin_dialogs"
    if _value(message, "_no_save", False):
        projected["_no_save"] = True
    if isinstance(message, Mapping) and message.get("_pc_compaction_summary") is True:
        projected["_pc_compaction_summary"] = True
    return projected


def _leading_static_prefix_end(
    messages: Sequence[Any],
    *,
    known_examples: Sequence[tuple[str, str]] = (),
) -> tuple[int, int]:
    """Return ``(leading_system_end, leading_static_end)`` skipping system prompts and static ``begin_dialogs``."""
    from companion_v2.conversation.begin_dialogs_isolation import leading_begin_dialogs_end

    total = len(messages)
    leading_system_end = 0
    while leading_system_end < total:
        msg = messages[leading_system_end]
        if _value(msg, "role") != "system":
            break
        if is_compaction_summary_message(_to_compaction_dict(msg)):
            break
        leading_system_end += 1

    leading_static_end = leading_begin_dialogs_end(
        messages,
        start=leading_system_end,
        known_examples=known_examples,
    )
    return leading_system_end, leading_static_end


def _build_begin_dialogs_boundary_wire_messages(
    begin_dialogs_prefix: Sequence[Any],
    sample_messages: Sequence[Any],
) -> list[Any]:
    """Construct static boundary messages matching the container's message shape safely."""
    if not begin_dialogs_prefix:
        return []
    if ends_with_begin_dialogs_boundary(begin_dialogs_prefix, require_marked=False):
        return []
    boundary_dicts = build_begin_dialogs_boundary_messages(begin_dialogs_prefix)
    if not boundary_dicts:
        return []
    uses_objects = any(not isinstance(msg, Mapping) for msg in sample_messages)
    if uses_objects:
        from astrbot.core.agent.message import Message

        built: list[Any] = []
        for item in boundary_dicts:
            msg = Message(role=item["role"], content=item["content"])
            msg._no_save = True
            if item.get("_turn_continuation"):
                msg._turn_continuation = True
            if hasattr(msg, "_is_begin_dialog"):
                msg._is_begin_dialog = True
            built.append(msg)
        return built
    # Plain dict containers on stock unpatched AstrBot: keep only keys stripped by
    # stock Provider._prepare_messages so unknown keys never leak onto the provider wire.
    return [
        {
            k: v
            for k, v in item.items()
            if k in ("role", "content", "_no_save", "_turn_continuation")
        }
        for item in boundary_dicts
    ]


def ensure_foreground_begin_dialogs_system_prompt(req: Any) -> bool:
    """Idempotently ensure ``req.system_prompt`` frames leading ``begin_dialogs`` on stock AstrBot.

    Read-only with respect to ``req.contexts`` (never mutates ``req.contexts`` in place,
    so AstrBot 4.30 emits zero ``context.rebased(origin="plugin")`` events). Zero-op on
    patched AstrBot Core where ``<begin_dialogs_instructions>`` is already present.
    """
    if req is None:
        return False
    contexts = getattr(req, "contexts", None)
    if not isinstance(contexts, Sequence) or isinstance(contexts, (str, bytes)) or not contexts:
        return False
    leading_system_end, leading_static_end = _leading_static_prefix_end(contexts)
    if leading_static_end <= leading_system_end:
        return False
    raw_sys = getattr(req, "system_prompt", None)
    sys_text = raw_sys if isinstance(raw_sys, str) else ""
    updated = insert_begin_dialogs_system_instruction(sys_text)
    if updated == sys_text:
        return False
    try:
        req.system_prompt = updated
    except Exception:
        return False
    return True


def _project_ensure_begin_dialogs_boundary(
    messages: list[Any],
    *,
    known_examples: Sequence[tuple[str, str]] = (),
) -> tuple[list[Any], int]:
    """Copy-on-write tag synthetic ``begin_dialogs`` and insert static ``[Begin Dialogs End]`` boundary.

    Idempotent zero-op when no leading ``begin_dialogs`` exist or when AstrBot Core
    already inserted the static boundary and ``<begin_dialogs_instructions>``.
    """
    if not isinstance(messages, list) or not messages:
        return messages, 0
    leading_system_end, leading_static_end = _leading_static_prefix_end(
        messages,
        known_examples=known_examples,
    )
    if leading_static_end <= leading_system_end:
        return messages, 0

    bd_prefix = list(messages[leading_system_end:leading_static_end])
    tagged_untagged = False
    for idx, msg in enumerate(bd_prefix):
        if isinstance(msg, Mapping):
            # Stock AstrBot Provider._prepare_messages only strips `_no_save` / `_turn_continuation`
            # on plain dict payloads. Never add unknown private keys to dict wire messages.
            if not msg.get("_no_save") and not msg.get("_is_begin_dialog"):
                bd_prefix[idx] = {**msg, "_no_save": True}
                tagged_untagged = True
        else:
            if not getattr(msg, "_is_begin_dialog", False) and not getattr(msg, "_no_save", False):
                copied = _clone_message_update(msg, "_no_save", True)
                try:
                    setattr(copied, "_is_begin_dialog", True)
                    setattr(copied, "_synthetic_source", "begin_dialogs")
                except Exception:
                    pass
                bd_prefix[idx] = copied
                tagged_untagged = True
    boundary = _build_begin_dialogs_boundary_wire_messages(bd_prefix, messages)
    updated_sys: list[Any] | None = None
    if leading_system_end > 0:
        last_str_sys_idx = -1
        for idx in range(leading_system_end):
            if isinstance(_value(messages[idx], "content"), str):
                last_str_sys_idx = idx
        if last_str_sys_idx != -1:
            sys_msg = messages[last_str_sys_idx]
            raw_sys = _value(sys_msg, "content")
            assert isinstance(raw_sys, str)
            framed_sys = insert_begin_dialogs_system_instruction(raw_sys)
            if framed_sys != raw_sys:
                updated_sys = list(messages[:leading_system_end])
                updated_sys[last_str_sys_idx] = _clone_message_update(sys_msg, "content", framed_sys)

    if not boundary and updated_sys is None and not tagged_untagged:
        return messages, 0

    leading_part = updated_sys if updated_sys is not None else messages[:leading_system_end]
    projected = [
        *leading_part,
        *bd_prefix,
        *boundary,
        *messages[leading_static_end:],
    ]
    return projected, len(boundary)


def _completed_region_bounds(
    messages: list[Any],
    *,
    current_prompt: Any = None,
) -> tuple[int, int]:
    """Return ``(leading_prefix_end, completed_end)`` protecting system prompts, ``begin_dialogs``, and the active turn."""
    total = len(messages)
    _leading_system_end, leading_prefix_end = _leading_static_prefix_end(messages)

    canonical_tail = [_to_compaction_dict(msg) for msg in messages[leading_prefix_end:]]
    # Conservatively require at least one real user turn start (excluding
    # _turn_continuation tool images / steers / reminders and static begin_dialogs)
    # after leading system prompts and begin_dialogs.
    has_user = any(
        str(item.get("role") or "").strip().lower() == "user"
        and not is_compaction_summary_message(item)
        and not is_turn_continuation_message(item)
        and not item.get("_is_begin_dialog")
        and not item.get("_no_save")
        and not is_begin_dialogs_boundary_message(item)
        for item in canonical_tail
    )
    if not has_user:
        return leading_prefix_end, leading_prefix_end

    raw_turn_start = _current_turn_start(messages, current_prompt)
    completed_end = max(leading_prefix_end, min(total, raw_turn_start))
    if completed_end <= leading_prefix_end:
        return leading_prefix_end, leading_prefix_end

    # Never split a complete conversation turn or an atomic tool-call span at the turn boundary.
    rel_target = completed_end - leading_prefix_end
    for span_start, span_end in find_complete_turn_spans(canonical_tail):
        if span_start < rel_target < span_end:
            completed_end = leading_prefix_end + span_start
            break

    return leading_prefix_end, completed_end


def _unwrap_deferred_call(raw_name: str, raw_args: Any) -> tuple[str, Any]:
    """Unwrap ``astrbot_invoke_tool`` / ``companion_tool_search`` proxy calls to target tool name."""
    if raw_name not in PROXY_INVOKE_META_TOOL_NAMES:
        return raw_name, raw_args
    from .core_reply_tools import unwrap_deferred_tool_call

    return unwrap_deferred_tool_call(raw_name, raw_args)


def _resolve_completed_tool_calls(messages: Sequence[Any]) -> dict[str, tuple[str, str]]:
    """Map ``tool_call_id -> (raw_call_name, unwrapped_target_name)`` across assistant tool calls."""
    mapping: dict[str, tuple[str, str]] = {}
    for msg in messages:
        if _value(msg, "role") != "assistant":
            continue
        for call in _value(msg, "tool_calls") or ():
            cid = _value(call, "id")
            raw_name = _call_name(call)
            if not (isinstance(cid, str) and cid and isinstance(raw_name, str) and raw_name):
                continue
            fn = _value(call, "function")
            raw_args = _value(fn, "arguments") if fn is not None else _value(call, "arguments")
            resolved_name, _ = _unwrap_deferred_call(raw_name, raw_args)
            mapping[cid] = (raw_name, str(resolved_name or raw_name).strip())
    return mapping


def _effective_completed_tool_name(
    msg: Any,
    call_id: Any,
    call_info: Mapping[str, tuple[str, str]],
) -> str:
    """Resolve the real tool name for a completed ``role='tool'`` message.

    Unwraps ``astrbot_invoke_tool`` (and ``companion_tool_search`` proxy invocations)
    even when ``msg.name`` carries the outer proxy name.
    """
    msg_name = str(_value(msg, "name") or "").strip()
    raw_call_name, resolved_name = call_info.get(str(call_id), ("", "")) if call_id else ("", "")
    if raw_call_name in PROXY_INVOKE_META_TOOL_NAMES and resolved_name and resolved_name != raw_call_name:
        return resolved_name
    if raw_call_name in SCHEMA_SEARCH_META_TOOL_NAMES or msg_name in SCHEMA_SEARCH_META_TOOL_NAMES:
        return raw_call_name or msg_name
    if msg_name and msg_name not in PROXY_INVOKE_META_TOOL_NAMES:
        return msg_name
    return resolved_name or raw_call_name or msg_name


def _condense_one_completed_text(
    text: str,
    *,
    tool_name: str,
    tool_cfg: ToolCondenserConfig,
    condenser: ToolResultCondenser,
    runtime: WireCompactionRuntime,
    session_key: str,
) -> CondensedToolResult | None:
    if (
        not text
        or text == MISSING_TOOL_RESULT_TEXT
        or text.startswith("[condensed")
    ):
        return None
    max_budget = min(tool_cfg.max_payload_chars, runtime.handle_store.max_payload_chars)
    if len(text) > max_budget:
        return None
    if tool_name in SCHEMA_SEARCH_META_TOOL_NAMES:
        candidate_handle = compute_stable_handle_id(
            text,
            tool_name=tool_name,
            scope=session_key,
        )
        folded_index = condense_tool_search_schema_payload(
            text,
            handle_id=candidate_handle,
            tool_name=tool_name,
            max_chars=tool_cfg.max_condensed_chars,
            lookup_tool_name=READ_TOOL_RESULT_TOOL_NAME,
        )
        if (
            folded_index is not None
            and len(text) > len(folded_index)
            and (len(text) >= _SCHEMA_SEARCH_MIN_FOLD_CHARS or len(text) > tool_cfg.threshold_chars)
        ):
            stored = runtime.handle_store.put(
                text,
                tool_name=tool_name,
                ttl_seconds=tool_cfg.ttl_seconds,
                stable_handle=True,
                scope=session_key,
            )
            return CondensedToolResult(
                condensed=True,
                text=folded_index,
                handle_id=stored.handle_id,
                original_chars=len(text),
                condensed_chars=len(folded_index),
                used_summarizer=False,
            )
    if len(text) <= tool_cfg.threshold_chars:
        return None
    res = condenser.condense_sync(
        text,
        tool_name=tool_name,
        stable_handle=True,
        scope=session_key,
        lookup_tool_name=READ_TOOL_RESULT_TOOL_NAME,
    )
    return res if res.condensed else None


def _wire_message_epoch_fingerprint(msg: Any) -> str:
    """Cheap deterministic fingerprint of a raw message for Epoch watermark verification."""
    role = str(_value(msg, "role") or "")
    call_id = str(_value(msg, "tool_call_id") or _value(msg, "call_id") or "")
    content = _value(msg, "content")
    if isinstance(content, str):
        body = f"s:{len(content)}:{content[:96]}:{content[-48:] if len(content) > 96 else ''}"
    elif isinstance(content, list):
        pieces: list[str] = []
        for part in content[:12]:
            ptype = str(_value(part, "type") or "")
            if ptype == "text":
                t = str(_value(part, "text") or "")
                pieces.append(f"t:{len(t)}:{t[:48]}")
            elif ptype == "image_url" or _value(part, "image_url") is not None:
                iu = _value(part, "image_url")
                url = str(_value(iu, "url") or "") if iu is not None else ""
                pieces.append(f"img:{len(url)}:{url[:32]}:{url[-24:] if len(url) > 32 else ''}")
            else:
                pieces.append(ptype)
        body = "l:" + "|".join(pieces)
    else:
        body = "n"
    return f"{role}|{call_id}|{body}"


def _count_wire_message_images(msg: Any) -> int:
    content = _value(msg, "content")
    if not isinstance(content, list):
        return 0
    count = 0
    for part in content:
        ptype = part.get("type") if isinstance(part, Mapping) else getattr(part, "type", None)
        ptype_val = str(getattr(ptype, "value", ptype) or "").strip().lower()
        if ptype_val == "image_url" or getattr(part, "image_url", None) is not None:
            count += 1
    return count


def _condense_completed_tool_results(
    completed_body: list[Any],
    tool_cfg: ToolCondenserConfig,
    runtime: WireCompactionRuntime,
    *,
    session_key: str,
    reader: CompanionReadToolResultTool | None,
) -> tuple[list[Any], int, int]:
    """Deterministically fold completed-turn tool results backed by lossless handles.

    When ``tool_cfg.epoch_batch_min_chars > 0`` or ``epoch_batch_min_items > 0``,
    uses monotonic Epoch checkpoint batch freezing so newly completed tool
    outputs remain byte-identical (append-only) between checkpoints instead of
    mutating history every turn and busting 100K+ KV-Cache prefixes.
    """
    if reader is None or not tool_cfg.enabled or not completed_body:
        return completed_body, 0, 0
    from companion_v2.conversation.wire_epoch_compaction import (
        WireEpochWatermark,
        resolve_tool_epoch_boundary,
    )

    call_info = _resolve_completed_tool_calls(completed_body)
    working: list[Any] | None = None
    condensed_count = 0
    chars_saved = 0

    # Identify candidate oversized tool messages before choosing the Epoch freeze boundary.
    candidates: list[tuple[int, int]] = []
    for idx, msg in enumerate(completed_body):
        if _value(msg, "role") != "tool":
            continue
        call_id = _value(msg, "tool_call_id") or _value(msg, "call_id")
        tool_name = _effective_completed_tool_name(msg, call_id, call_info)
        if not tool_name or tool_name == READ_TOOL_RESULT_TOOL_NAME:
            continue
        content = _value(msg, "content")
        if isinstance(content, str):
            is_schema_search = (
                tool_name in SCHEMA_SEARCH_META_TOOL_NAMES
                and len(content) >= _SCHEMA_SEARCH_MIN_FOLD_CHARS
            )
            if len(content) > tool_cfg.threshold_chars or is_schema_search:
                candidates.append((idx, len(content)))
        elif isinstance(content, list):
            joined_len = sum(
                len(str(_value(part, "text") or ""))
                for part in content
                if _value(part, "type") == "text" and isinstance(_value(part, "text"), str)
            )
            if joined_len > tool_cfg.threshold_chars:
                candidates.append((idx, joined_len))

    if not candidates:
        return completed_body, 0, 0

    use_epoch = (
        getattr(tool_cfg, "epoch_batch_min_chars", 0) > 0
        or getattr(tool_cfg, "epoch_batch_min_items", 0) > 0
    )
    epoch_advanced = False
    watermark = None
    candidate_wm = None
    if use_epoch:
        fingerprints = [_wire_message_epoch_fingerprint(m) for m in completed_body]
        # Hydrate SQLite watermark OUTSIDE runtime._lock so disk I/O never blocks lock holders,
        # and compute epoch transition on a copy so a failure during condensation never dirties
        # RAM or SQLite watermarks.
        watermark = runtime.epoch_watermark_for(session_key)
        with runtime._lock:
            candidate_wm = WireEpochWatermark.from_dict(watermark.to_dict())
        freeze_end, epoch_advanced = resolve_tool_epoch_boundary(
            fingerprints,
            candidate_indices_and_chars=candidates,
            watermark=candidate_wm,
            min_batch_chars=tool_cfg.epoch_batch_min_chars,
            min_batch_items=tool_cfg.epoch_batch_min_items,
        )
    else:
        freeze_end = len(completed_body)

    if freeze_end <= 0:
        if epoch_advanced and watermark is not None and candidate_wm is not None:
            with runtime._lock:
                watermark.tool_epoch_end = candidate_wm.tool_epoch_end
                watermark.tool_epoch_prefix_hash = candidate_wm.tool_epoch_prefix_hash
                watermark.tool_epoch_advances = candidate_wm.tool_epoch_advances
                reset_snap = WireEpochWatermark.from_dict(watermark.to_dict())
            runtime.persist_epoch_watermark(session_key, reset_snap)
        return completed_body, 0, 0

    persist_snap = None
    with runtime._lock:
        condenser = ToolResultCondenser(tool_cfg, store=runtime.handle_store)
        for idx, msg in enumerate(completed_body):
            if idx >= freeze_end:
                break
            if _value(msg, "role") != "tool":
                continue
            call_id = _value(msg, "tool_call_id") or _value(msg, "call_id")
            tool_name = _effective_completed_tool_name(msg, call_id, call_info)
            if not tool_name or tool_name == READ_TOOL_RESULT_TOOL_NAME:
                continue
            content = _value(msg, "content")

            if isinstance(content, str):
                res = _condense_one_completed_text(
                    content,
                    tool_name=tool_name,
                    tool_cfg=tool_cfg,
                    condenser=condenser,
                    runtime=runtime,
                    session_key=session_key,
                )
                if res is None or not reader.bind_source(res.handle_id, msg, call_id, tool_name):
                    continue
                if working is None:
                    working = list(completed_body)
                working[idx] = _clone_message_update(msg, "content", res.text)
                condensed_count += 1
                chars_saved += max(0, res.original_chars - res.condensed_chars)
                continue

            if isinstance(content, list):
                text_indices = [
                    p_idx
                    for p_idx, part in enumerate(content)
                    if _value(part, "type") == "text" and isinstance(_value(part, "text"), str)
                ]
                if not text_indices:
                    continue
                joined = "\n".join(str(_value(content[p_idx], "text") or "") for p_idx in text_indices)
                res = _condense_one_completed_text(
                    joined,
                    tool_name=tool_name,
                    tool_cfg=tool_cfg,
                    condenser=condenser,
                    runtime=runtime,
                    session_key=session_key,
                )
                if res is None or not reader.bind_source(res.handle_id, msg, call_id, tool_name):
                    continue
                first_text_idx = text_indices[0]
                text_idx_set = set(text_indices)
                rebuilt: list[Any] = []
                for p_idx, part in enumerate(content):
                    if p_idx == first_text_idx:
                        rebuilt.append(_copy_with(part, "text", res.text))
                    elif p_idx in text_idx_set:
                        continue
                    else:
                        rebuilt.append(part)
                if working is None:
                    working = list(completed_body)
                working[idx] = _clone_message_update(msg, "content", rebuilt)
                condensed_count += 1
                chars_saved += max(0, res.original_chars - res.condensed_chars)

        if epoch_advanced and watermark is not None and candidate_wm is not None:
            watermark.tool_epoch_end = candidate_wm.tool_epoch_end
            watermark.tool_epoch_prefix_hash = candidate_wm.tool_epoch_prefix_hash
            watermark.tool_epoch_advances = candidate_wm.tool_epoch_advances
            persist_snap = WireEpochWatermark.from_dict(watermark.to_dict())

    if persist_snap is not None:
        runtime.persist_epoch_watermark(session_key, persist_snap)

    return (working if working is not None else completed_body), condensed_count, chars_saved


def _build_summary_wire_message(
    summary: RollingContextSummary,
    history_cfg: CompactionConfig,
    sample_messages: Sequence[Any],
) -> Any:
    """Construct a dialogue-material message matching the container's message shape (never role='system')."""
    resolved_role = history_cfg.summary_role if history_cfg.summary_role in VALID_SUMMARY_ROLES else "user"
    uses_objects = any(not isinstance(msg, Mapping) for msg in sample_messages)
    if uses_objects:
        from astrbot.core.agent.message import Message

        msg = Message(
            role=resolved_role,
            content=summary.render_text(max_chars=history_cfg.max_summary_chars),
        )
        msg._no_save = True
        return msg
    return {
        "role": resolved_role,
        "content": summary.render_text(max_chars=history_cfg.max_summary_chars),
    }


def _compact_completed_history(
    completed_body: list[Any],
    history_cfg: CompactionConfig,
    runtime: WireCompactionRuntime,
    *,
    session_key: str,
    sample_messages: Sequence[Any],
    is_group: bool = False,
    group_key: str = "",
    allow_sync_compaction: bool = True,
    turn_lock_state: dict[str, Any] | None = None,
) -> tuple[list[Any], int, bool, bool]:
    """Apply KV-cache-friendly completed-turn compaction with atomic double-buffer promotion."""
    if not history_cfg.is_enabled_for_scope(is_group=is_group) or not completed_body:
        return completed_body, 0, False, False

    canonical_body = [_to_compaction_dict(msg) for msg in completed_body]
    scope_cfg = history_cfg.for_extractive_scope(is_group=is_group)

    with runtime._lock:
        cursor = runtime.cursor_for(session_key, scope_cfg)
        # Validate cursor against raw completed prefix so session resets or host
        # llm_compress rebasing cleanly restart compaction without stale summaries.
        if cursor.compacted_through > 0:
            cursor_valid = (
                cursor.compactor.summary is not None
                and cursor.compacted_through <= len(canonical_body)
                and history_prefix_digest(canonical_body, up_to=cursor.compacted_through)
                == cursor.compacted_prefix_hash
            )
            if not cursor_valid:
                cursor.compactor = StepBatchHistoryCompactor(scope_cfg)
                cursor.compacted_through = 0
                cursor.compacted_prefix_hash = ""
                runtime.warm_coordinator.discard_session(session_key, count_stale=True)

        # Promote a double-buffered background warm summary atomically ONLY on Round 1
        # of a turn so multi-tool rounds within the same turn stay 100% byte-locked.
        turn_locked = bool(isinstance(turn_lock_state, dict) and turn_lock_state.get("_compaction_turn_locked"))
        if not turn_locked:
            pending = runtime.warm_coordinator.peek_pending_commit(session_key)
            if pending is not None:
                pending_valid = (
                    pending.config_signature == cursor.config_signature
                    and 0 < pending.compacted_through <= len(canonical_body)
                    and history_prefix_digest(canonical_body, up_to=pending.compacted_through)
                    == pending.compacted_prefix_hash
                )
                if pending_valid:
                    retained_canonical = canonical_body[pending.compacted_through:]
                    retained_original = completed_body[pending.compacted_through:]
                    valid_turn_start = (
                        not retained_canonical
                        or (
                            str(retained_canonical[0].get("role") or "").strip().lower() == "user"
                            and not is_turn_continuation_message(retained_canonical[0])
                        )
                    )
                    pending_valid = (
                        valid_turn_start
                        and validate_tool_span_integrity(retained_canonical)
                        and tool_call_pairing_is_legal(retained_original)
                    )
                if pending_valid:
                    runtime.warm_coordinator.pop_pending_commit(session_key)
                    cursor.compactor.summary = pending.summary
                    cursor.compactor.compaction_count += 1
                    cursor.compacted_through = pending.compacted_through
                    cursor.compacted_prefix_hash = pending.compacted_prefix_hash
                    runtime.warm_coordinator.telemetry.record_applied()
                    if is_group and pending.evicted_canonical:
                        target_group_key = str(group_key or pending.group_key or session_key).strip()
                        if target_group_key:
                            runtime.record_group_topic_card(target_group_key, pending.evicted_canonical)
                    if isinstance(turn_lock_state, dict):
                        turn_lock_state["_compaction_turn_locked"] = True
                    summary_msg = _build_summary_wire_message(pending.summary, scope_cfg, sample_messages)
                    return [summary_msg, *retained_original], len(pending.evicted_canonical), True, True
                # History diverged or config changed while background compaction ran: discard cleanly.
                runtime.warm_coordinator.pop_pending_commit(session_key)
                runtime.warm_coordinator.telemetry.record_stale_discarded()

        if isinstance(turn_lock_state, dict):
            turn_lock_state["_compaction_turn_locked"] = True

        working_canonical = canonical_body[cursor.compacted_through:]
        working_original = completed_body[cursor.compacted_through:]

        # In warm_llm mode with an active async provider, NEVER block the live reply turn
        # with synchronous compaction; serve the current byte-locked view and schedule async
        # compaction right after the reply finishes!
        if not allow_sync_compaction:
            if cursor.compacted_through > 0 and cursor.compactor.summary is not None:
                summary_msg = _build_summary_wire_message(cursor.compactor.summary, scope_cfg, sample_messages)
                return [summary_msg, *working_original], 0, True, False
            return completed_body, 0, False, False

        prev_summary = cursor.compactor.summary
        prev_count = cursor.compactor.compaction_count
        prev_hash = cursor.compactor.last_prefix_hash

        result = cursor.compactor.maybe_compact_sync(working_canonical)
        if result.compacted and result.summary is not None:
            split_idx = result.compacted_count
            retained_canonical = working_canonical[split_idx:]
            retained_original = working_original[split_idx:]
            valid_turn_start = (
                not retained_canonical
                or (
                    str(retained_canonical[0].get("role") or "").strip().lower() == "user"
                    and not is_turn_continuation_message(retained_canonical[0])
                )
            )
            if (
                split_idx <= 0
                or not valid_turn_start
                or not validate_tool_span_integrity(retained_canonical)
                or not tool_call_pairing_is_legal(retained_original)
            ):
                cursor.compactor.summary = prev_summary
                cursor.compactor.compaction_count = prev_count
                cursor.compactor.last_prefix_hash = prev_hash
                if cursor.compacted_through > 0 and prev_summary is not None:
                    summary_msg = _build_summary_wire_message(prev_summary, scope_cfg, sample_messages)
                    return [summary_msg, *working_original], 0, True, False
                return completed_body, 0, False, False

            new_through = cursor.compacted_through + split_idx
            cursor.compacted_through = new_through
            cursor.compacted_prefix_hash = history_prefix_digest(canonical_body, up_to=new_through)
            if is_group and split_idx > 0:
                target_group_key = str(group_key or session_key).strip()
                if target_group_key:
                    runtime.record_group_topic_card(target_group_key, working_canonical[:split_idx])
            summary_msg = _build_summary_wire_message(result.summary, scope_cfg, sample_messages)
            return [summary_msg, *retained_original], result.compacted_count, True, False

        if cursor.compacted_through > 0 and cursor.compactor.summary is not None:
            summary_msg = _build_summary_wire_message(cursor.compactor.summary, scope_cfg, sample_messages)
            return [summary_msg, *working_original], 0, True, False

    return completed_body, 0, False, False


def _project_compact_completed_turns(
    messages: list[Any],
    *,
    settings: RuntimeCompactionSettings,
    runtime: WireCompactionRuntime,
    session_key: str,
    current_prompt: Any = None,
    reader: CompanionReadToolResultTool | None = None,
    is_group: bool = False,
    group_key: str = "",
    allow_sync_history_compaction: bool = True,
    turn_lock_state: dict[str, Any] | None = None,
) -> tuple[list[Any], int, int, int, bool, bool]:
    """Apply opt-in tool-result and step-batch compaction strictly to completed turns."""
    if not settings.any_enabled or not messages:
        return messages, 0, 0, 0, False, False

    leading_system_end, completed_end = _completed_region_bounds(
        messages,
        current_prompt=current_prompt,
    )
    if completed_end <= leading_system_end:
        return messages, 0, 0, 0, False, False

    leading_system = messages[:leading_system_end]
    completed_body = messages[leading_system_end:completed_end]
    active_turn = messages[completed_end:]

    was_legal = tool_call_pairing_is_legal(messages)

    projected_completed, tool_condensed, chars_saved = _condense_completed_tool_results(
        completed_body,
        settings.tool_result,
        runtime,
        session_key=session_key,
        reader=reader,
    )
    projected_completed, history_compacted, summary_active, warm_promoted = _compact_completed_history(
        projected_completed,
        settings.history,
        runtime,
        session_key=session_key,
        sample_messages=messages,
        is_group=is_group,
        group_key=group_key,
        allow_sync_compaction=allow_sync_history_compaction,
        turn_lock_state=turn_lock_state,
    )
    if not tool_condensed and not history_compacted and not summary_active:
        return messages, 0, 0, 0, False, False

    candidate = [*leading_system, *projected_completed, *active_turn]
    if was_legal and not tool_call_pairing_is_legal(candidate):
        logger.warning(
            "[CompanionV2] 出站压缩后工具调用配对复核未通过，已回退未压缩投影 session=%s",
            session_key,
        )
        return messages, 0, 0, 0, False, False
    return candidate, tool_condensed, chars_saved, history_compacted, summary_active, warm_promoted


def _resolve_scope_info(event: Any, session_key: str) -> tuple[bool, str]:
    is_group_turn = False
    topic_group_key = ""
    if event is not None and callable(getattr(event, "get_extra", None)):
        from .core_reply import CORE_REPLY_CONTEXT_EXTRA
        core_extra = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
        prep = core_extra.get("prepared") if isinstance(core_extra, Mapping) else None
        if isinstance(prep, Mapping) and prep.get("channel") == "group":
            is_group_turn = True
            ctx = prep.get("context")
            scope = getattr(ctx, "scope", None)
            topic_group_key = str(
                getattr(scope, "key", "")
                or getattr(ctx, "key", "")
                or getattr(event, "unified_msg_origin", "")
                or session_key
            ).strip()
            return is_group_turn, topic_group_key
    umo = str(getattr(event, "unified_msg_origin", "") or "") if event is not None else ""
    if ":GroupMessage:" in umo:
        return True, umo
    return False, ""


def _resolve_host_context(event: Any, run_context: Any, runner: Any) -> Any:
    from .core_reply import CORE_REPLY_CONTEXT_EXTRA

    getter = getattr(event, "get_extra", None)
    core = getter(CORE_REPLY_CONTEXT_EXTRA) if callable(getter) else None
    for candidate in (
        core.get("_native_context") if isinstance(core, Mapping) else None,
        getattr(getattr(run_context, "context", None), "context", None),
        getattr(run_context, "context", None),
        getattr(runner, "context", None),
        getattr(event, "context", None),
    ):
        if candidate is not None and callable(getattr(candidate, "get_provider_by_id", None)):
            return candidate
    return None


def _response_raw_chunk_text(response: Any) -> str:
    """Return raw streaming chunk text without stripping inter-token whitespace."""
    text = getattr(response, "completion_text", None)
    if isinstance(text, str) and text:
        return text
    chain = getattr(response, "result_chain", None)
    getter = getattr(chain, "get_plain_text", None) if chain is not None else None
    if callable(getter):
        try:
            plain = getter()
            if isinstance(plain, str):
                return plain
        except Exception:
            pass
    return ""


def _response_reply_text(response: Any) -> str:
    return _response_raw_chunk_text(response).strip()


def _clean_optional_str(value: Any) -> str | None:
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def _response_reported_input_tokens(response: Any, runner: Any) -> int:
    usage = getattr(response, "usage", None)
    if usage is not None:
        val = getattr(usage, "input", None) or getattr(usage, "reported_input", None)
        if type(val) is int and val > 0:
            return val
        if isinstance(usage, Mapping):
            raw = usage.get("input") or usage.get("input_tokens") or usage.get("prompt_tokens")
            if type(raw) is int and raw > 0:
                return raw
    ctx_usage = getattr(response, "context_token_usage", None)
    if type(ctx_usage) is int and ctx_usage > 0:
        return ctx_usage
    for attr in ("_last_effective_input_tokens", "_last_reported_input_tokens"):
        val = getattr(runner, attr, None)
        if type(val) is int and val > 0:
            return val
    return 0


def _maybe_capture_and_schedule_warm_compaction(
    *,
    raw_contexts: list[Any],
    projected_messages: list[Any],
    payload: Any,
    final_response: Any,
    streamed_reply_text: str = "",
    streamed_input_tokens: int = 0,
    event: Any,
    req: Any,
    runner: Any,
    run_context: Any,
    provider: Any,
    config: Any,
    compaction_runtime: WireCompactionRuntime | None,
) -> bool:
    """Capture warm-prefix snapshot after a successful reply and schedule async compaction."""
    if (
        not raw_contexts
        or not projected_messages
        or final_response is None
        or provider is None
        or not callable(getattr(provider, "text_chat", None))
        or getattr(final_response, "role", None) != "assistant"
        or getattr(final_response, "tools_call_name", None)
        or getattr(final_response, "tools_call_ids", None)
    ):
        return False

    compaction_settings, active_runtime, session_key = _resolve_compaction_binding(
        event, req, config, compaction_runtime,
    )
    if active_runtime is None:
        return False
    history_cfg = compaction_settings.history
    if history_cfg.mode != "warm_llm":
        return False
    is_group_turn, topic_group_key = _resolve_scope_info(event, session_key)
    if not history_cfg.is_enabled_for_scope(is_group=is_group_turn):
        return False

    reply_text = _response_reply_text(final_response) or streamed_reply_text.strip()
    reported_tokens = _response_reported_input_tokens(final_response, runner) or max(0, int(streamed_input_tokens))
    model_name = (
        payload.get("model")
        if isinstance(payload, Mapping) and isinstance(payload.get("model"), str)
        else getattr(req, "model", None)
    )
    max_context_tokens = resolve_model_max_context_tokens(
        runner=runner,
        provider=provider,
        model=model_name,
    )
    func_tool = (
        payload.get("func_tool")
        if isinstance(payload, Mapping) and "func_tool" in payload
        else getattr(req, "func_tool", None)
    )
    system_prompt = (
        payload.get("system_prompt")
        if isinstance(payload, Mapping) and isinstance(payload.get("system_prompt"), str)
        else getattr(req, "system_prompt", None)
    )
    conv = getattr(req, "conversation", None)
    payload_session_id = _clean_optional_str(
        payload.get("session_id") if isinstance(payload, Mapping) else None
    ) or _clean_optional_str(getattr(req, "session_id", None))
    payload_conversation_id = _clean_optional_str(
        payload.get("conversation_id") if isinstance(payload, Mapping) else None
    ) or _clean_optional_str(getattr(conv, "cid", None))
    payload_persona_id = _clean_optional_str(
        payload.get("persona_id") if isinstance(payload, Mapping) else None
    )
    if payload_persona_id is None and event is not None and callable(getattr(event, "get_extra", None)):
        try:
            payload_persona_id = _clean_optional_str(event.get_extra("_trace_persona_id"))
        except Exception:
            payload_persona_id = None
    if payload_persona_id is None:
        payload_persona_id = _clean_optional_str(getattr(conv, "persona_id", None))

    snapshot = WarmPrefixSnapshot(
        session_key=session_key,
        is_group=is_group_turn,
        group_key=topic_group_key,
        wire_messages=tuple(projected_messages),
        system_prompt=system_prompt,
        func_tool=func_tool,
        model=model_name,
        provider=provider,
        host_context=_resolve_host_context(event, run_context, runner),
        assistant_reply_text=reply_text,
        prompt_tokens=reported_tokens,
        max_context_tokens=max_context_tokens,
        captured_at=active_runtime.warm_coordinator._clock(),
        session_id=payload_session_id,
        conversation_id=payload_conversation_id,
        persona_id=payload_persona_id,
    )
    leading_system_end, completed_end = _completed_region_bounds(
        raw_contexts,
        current_prompt=getattr(req, "prompt", None),
    )
    if completed_end <= leading_system_end:
        return False

    raw_completed_before = [_to_compaction_dict(m) for m in raw_contexts[leading_system_end:completed_end]]
    raw_active_turn = [_to_compaction_dict(m) for m in raw_contexts[completed_end:]]
    raw_completed_after = [*raw_completed_before, *raw_active_turn]
    if reply_text:
        raw_completed_after.append({"role": "assistant", "content": reply_text})

    scope_cfg = history_cfg.for_extractive_scope(is_group=is_group_turn)
    with active_runtime._lock:
        cursor = active_runtime.cursor_for(session_key, scope_cfg)
        if cursor.compacted_through > 0:
            cursor_valid = (
                cursor.compactor.summary is not None
                and cursor.compacted_through <= len(raw_completed_before)
                and history_prefix_digest(raw_completed_before, up_to=cursor.compacted_through)
                == cursor.compacted_prefix_hash
            )
            if not cursor_valid:
                cursor.compactor = StepBatchHistoryCompactor(scope_cfg)
                cursor.compacted_through = 0
                cursor.compacted_prefix_hash = ""
                active_runtime.warm_coordinator.discard_session(session_key, count_stale=True)
        compacted_through = cursor.compacted_through
        previous_summary = cursor.compactor.summary
        config_signature = cursor.config_signature

    working_after = raw_completed_after[compacted_through:]
    effective_tokens = estimate_messages_tokens(
        projected_messages,
        reported_input_tokens=reported_tokens,
    )
    should_trigger, trigger_reason, _ = evaluate_warm_compaction_trigger(
        working_after,
        config=history_cfg,
        is_group=is_group_turn,
        effective_context_tokens=effective_tokens,
        max_context_tokens=max_context_tokens,
    )
    if not should_trigger:
        return False

    manual_chars = history_cfg.manual_max_chars_for_scope(is_group=is_group_turn)
    split_idx = choose_step_batch_split(
        working_after,
        target_retain_ratio=history_cfg.target_retain_ratio,
        min_recent_messages=history_cfg.min_recent_messages,
        max_chars=manual_chars if manual_chars > 0 else None,
        allow_relax_min_recent=(trigger_reason == "model_context_ratio"),
    )
    if split_idx <= 0:
        return False

    # Keep the just-completed turn verbatim in the retained tail so compacted_prefix_hash
    # strictly covers already-persisted history and matches Turn N+1 byte-for-byte!
    max_split_before = len(raw_completed_before) - compacted_through
    if max_split_before <= 0:
        return False
    if split_idx > max_split_before:
        spans = find_complete_turn_spans(working_after)
        valid_cuts = [span_end for _, span_end in spans if 0 < span_end <= max_split_before]
        if not valid_cuts:
            return False
        split_idx = valid_cuts[-1]

    evicted_canonical = working_after[:split_idx]
    retained_canonical = working_after[split_idx:]
    if not evicted_canonical or not retained_canonical:
        return False
    first_retained = retained_canonical[0]
    if (
        str(first_retained.get("role") or "").strip().lower() != "user"
        or is_turn_continuation_message(first_retained)
        or not validate_tool_span_integrity(retained_canonical)
    ):
        return False

    new_through = compacted_through + split_idx
    new_prefix_hash = history_prefix_digest(raw_completed_before, up_to=new_through)
    critical_pressure = effective_tokens >= int(max_context_tokens * CRITICAL_CONTEXT_PRESSURE_RATIO)
    active_runtime.warm_coordinator.record_snapshot(snapshot)
    return active_runtime.warm_coordinator.schedule_compaction(
        snapshot=snapshot,
        config=history_cfg,
        config_signature=config_signature,
        previous_summary=previous_summary,
        evicted_canonical=evicted_canonical,
        retained_canonical=retained_canonical,
        new_compacted_through=new_through,
        new_compacted_prefix_hash=new_prefix_hash,
        trigger_reason=trigger_reason,
        critical_pressure=critical_pressure,
    )


_SEND_MESSAGE_TOOL_NAME = "send_message_to_user"
_TOOL_IMAGE_HEADER_RE = re.compile(
    r"^\[Image from tool '([^']+)', path='([^']+)'[^\]]*\]$"
)
_WINDOWS_DRIVE_PREFIX_RE = re.compile(r"^[A-Za-z]:/")


def _normalize_submitted_image_refs(raw: Any) -> set[str]:
    """Normalize a local path, file URI, or URL into canonical match keys (zero I/O)."""
    if not isinstance(raw, str):
        return set()
    stripped = raw.strip()
    if not stripped or stripped.lower().startswith("data:"):
        return set()
    keys: set[str] = {stripped}
    lowered = stripped.lower()
    if lowered.startswith(("http://", "https://")):
        return keys
    candidate = stripped
    if lowered.startswith("file://"):
        try:
            parsed = urlparse(stripped)
            path_part = unquote(parsed.path or "")
            if parsed.netloc and parsed.netloc.lower() != "localhost":
                candidate = f"//{parsed.netloc}{path_part}"
            elif re.match(r"^/[A-Za-z]:/", path_part):
                candidate = path_part[1:]
            else:
                candidate = path_part
        except Exception:
            candidate = stripped
    slashed = candidate.replace("\\", "/")
    if slashed:
        norm = posixpath.normpath(slashed)
        keys.add(slashed)
        keys.add(norm)
        if _WINDOWS_DRIVE_PREFIX_RE.match(slashed):
            keys.add(slashed.lower())
        if _WINDOWS_DRIVE_PREFIX_RE.match(norm):
            keys.add(norm.lower())
    return keys


def _parse_tool_arguments_mapping(raw_args: Any) -> Mapping[str, Any] | None:
    if isinstance(raw_args, Mapping):
        return raw_args
    if isinstance(raw_args, str):
        stripped = raw_args.strip()
        if not stripped:
            return None
        try:
            parsed = json.loads(stripped)
        except (TypeError, ValueError):
            return None
        return parsed if isinstance(parsed, Mapping) else None
    return None


def _is_submitted_send_result(content: Any) -> bool:
    """Return True when a send_message_to_user tool result represents a submitted send."""
    if isinstance(content, str):
        text = content.strip()
    elif isinstance(content, list):
        pieces = []
        for part in content:
            part_text = _value(part, "text")
            if isinstance(part_text, str) and part_text.strip():
                pieces.append(part_text.strip())
        text = "\n".join(pieces).strip()
    else:
        text = ""
    if not text:
        return False
    lowered = text.lower()
    if lowered.startswith(("error:", "error ", "[error]", "failed to ", "tool execution failed")):
        return False
    if text.startswith("{"):
        try:
            parsed = json.loads(text)
        except (TypeError, ValueError):
            parsed = None
        if isinstance(parsed, Mapping):
            if parsed.get("delivery_status") == "unknown":
                return True
            if parsed.get("ok") is False or parsed.get("error"):
                return False
            status = str(parsed.get("status") or "").strip().lower()
            if status in {"failed", "error", "denied", "blocked"}:
                return False
    return True


def _collect_submitted_image_refs(messages: Sequence[Any]) -> dict[str, int]:
    """Map normalized submitted image refs to the earliest send_message_to_user message index."""
    tool_results_by_id: dict[str, Any] = {}
    for msg in messages:
        if _value(msg, "role") != "tool":
            continue
        cid = _value(msg, "tool_call_id")
        if isinstance(cid, str) and cid:
            tool_results_by_id[cid] = _value(msg, "content")

    submitted: dict[str, int] = {}
    for msg_index, msg in enumerate(messages):
        if _value(msg, "role") != "assistant":
            continue
        for call in _value(msg, "tool_calls") or ():
            cid = _value(call, "id")
            if not isinstance(cid, str) or cid not in tool_results_by_id:
                continue
            if not _is_submitted_send_result(tool_results_by_id[cid]):
                continue
            raw_name = _call_name(call)
            if not isinstance(raw_name, str) or not raw_name:
                continue
            fn = _value(call, "function")
            raw_args = _value(fn, "arguments") if fn is not None else _value(call, "arguments")
            resolved_name, resolved_args = _unwrap_deferred_call(raw_name, raw_args)
            if str(resolved_name or "").strip() != _SEND_MESSAGE_TOOL_NAME:
                continue
            args_map = _parse_tool_arguments_mapping(resolved_args)
            if not isinstance(args_map, Mapping):
                continue
            items = args_map.get("messages")
            if not isinstance(items, Sequence) or isinstance(items, (str, bytes)):
                continue
            for item in items:
                if not isinstance(item, Mapping):
                    continue
                if str(item.get("type") or "").strip().lower() != "image":
                    continue
                for field_name in ("path", "url"):
                    for key in _normalize_submitted_image_refs(item.get(field_name)):
                        prev = submitted.get(key)
                        if prev is None or msg_index > prev:
                            submitted[key] = msg_index
    return submitted


def _extract_wire_image_part_refs(part: Any) -> tuple[bool, str, str, Any]:
    """Return ``(is_image, image_id, image_url, tool_result_index)`` for a wire content part."""
    if _value(part, "type") != "image_url":
        return False, "", "", None
    image_url_obj = _value(part, "image_url")
    if isinstance(image_url_obj, str):
        return True, "", image_url_obj, None
    image_id = str(_value(image_url_obj, "id") or "").strip()
    url = str(_value(image_url_obj, "url") or "").strip()
    tool_result_index = _value(image_url_obj, "tool_result_index")
    return True, image_id, url, tool_result_index


def _project_evict_submitted_generated_images(
    messages: list[Any],
    *,
    start_index: int = 0,
) -> tuple[list[Any], int]:
    """Copy-on-write strip heavy generated image attachments already submitted via send_message_to_user.

    Preserves a compact text receipt in place of the dropped image part so follow-up
    rounds and subsequent turns do not re-encode or re-read multi-megabyte generated
    PNGs that have already been sent. Never mutates *messages* or any nested objects.
    """
    submitted = _collect_submitted_image_refs(messages)
    if not submitted:
        return messages, 0

    from .core_reply_media import _clone_message_content, _clone_part_with_text, _make_text_part

    projected: list[Any] | None = None
    evicted = 0

    for msg_index in range(max(0, start_index), len(messages)):
        message = messages[msg_index]
        role = _value(message, "role")
        if role == "system":
            continue
        content = _value(message, "content")
        if not isinstance(content, list) or not content:
            continue

        new_parts: list[Any] = []
        msg_changed = False
        is_turn_continuation = bool(_value(message, "_turn_continuation"))

        for part in content:
            is_img, image_id, image_url, tool_result_index = _extract_wire_image_part_refs(part)
            if not is_img:
                new_parts.append(part)
                continue

            header_match = None
            if new_parts and _value(new_parts[-1], "type") == "text":
                prev_text = _value(new_parts[-1], "text")
                if isinstance(prev_text, str):
                    header_match = _TOOL_IMAGE_HEADER_RE.match(prev_text.strip())

            is_tool_image = bool(
                header_match is not None
                or tool_result_index is not None
                or role == "tool"
                or is_turn_continuation
            )
            if not is_tool_image:
                new_parts.append(part)
                continue

            candidate_raw_refs: list[str] = []
            if header_match is not None:
                candidate_raw_refs.append(header_match.group(2))
            if image_id:
                candidate_raw_refs.append(image_id)
            if image_url and not image_url.lower().startswith("data:"):
                candidate_raw_refs.append(image_url)

            matched_ref = ""
            for raw_ref in candidate_raw_refs:
                for key in _normalize_submitted_image_refs(raw_ref):
                    send_index = submitted.get(key)
                    if send_index is not None and msg_index < send_index:
                        matched_ref = raw_ref
                        break
                if matched_ref:
                    break

            if not matched_ref:
                new_parts.append(part)
                continue

            if header_match is not None:
                tool_name, header_path = header_match.group(1), header_match.group(2)
                receipt_text = (
                    f"[Image from tool '{tool_name}', path='{header_path}'] "
                    "(已通过 send_message_to_user 提交，原图已折叠)"
                )
                new_parts[-1] = _clone_part_with_text(new_parts[-1], receipt_text)
            else:
                receipt_text = f"[已通过 send_message_to_user 提交图片，原图已折叠: path='{matched_ref}']"
                new_parts.append(_make_text_part(message, receipt_text))
            evicted += 1
            msg_changed = True

        if msg_changed:
            if projected is None:
                projected = list(messages)
            projected[msg_index] = _clone_message_content(message, new_parts)

    return (projected if projected is not None else messages), evicted


def _inject_post_tool_oral_retelling_cue(
    messages: list[Any],
    event: Any,
) -> list[Any]:
    """Record current-turn search/fetch tool names and attach Zone C oral retelling cue copy-on-write.

    Never mutates active-turn ``role == "tool"`` payloads (preserving strict wire
    fidelity for tool results) and triggers only when an explicit non-serious
    conversational posture is active on ``prepared``.
    """
    getter = getattr(event, "get_extra", None)
    if not callable(getter):
        return messages
    try:
        from .core_reply import CORE_REPLY_CONTEXT_EXTRA
        core = getter(CORE_REPLY_CONTEXT_EXTRA)
    except Exception:
        return messages
    if not isinstance(core, dict):
        return messages
    prepared = core.get("prepared")
    if not isinstance(prepared, Mapping):
        return messages

    turn_start = _current_turn_start(messages)
    if turn_start >= len(messages):
        return messages

    # Align posture resolution strictly with core_reply_perception: require an
    # explicit conversational posture (cadence_posture or turn_intent_bundle),
    # and never fire on serious/practical tasks or generic unstyled turns.
    explicit_cadence = str(prepared.get("cadence_posture") or "").strip().lower()
    tb_retell = prepared.get("laya_turn_bundle") or prepared.get("turn_intent_bundle")
    raw_bundle_posture = str(
        getattr(tb_retell, "turn_posture", None)
        or (tb_retell.get("turn_posture") if isinstance(tb_retell, Mapping) else None)
        or ""
    ).strip().lower()
    if explicit_cadence == "practical_task" or raw_bundle_posture == "serious":
        return messages
    if not explicit_cadence and not raw_bundle_posture:
        return messages
    posture = explicit_cadence or "casual_banter"

    from companion_v2.conversation.passive_cadence import (
        TOOL_ORAL_RETELLING_HEADER,
        build_tool_oral_retelling_cue,
    )

    call_id_to_name: dict[str, str] = {}
    tool_names: list[str] = []
    cue = ""
    for idx in range(turn_start, len(messages)):
        msg = messages[idx]
        role = str(_value(msg, "role") or "").strip().lower()
        if role == "assistant":
            raw_calls = _value(msg, "tool_calls")
            if isinstance(raw_calls, Sequence) and not isinstance(raw_calls, (str, bytes)):
                for call in raw_calls:
                    cid = _value(call, "id")
                    cname = _call_name(call)
                    if cid and cname:
                        call_id_to_name[str(cid)] = str(cname)
        elif role == "tool":
            tname = _value(msg, "name")
            if not tname:
                cid = _value(msg, "tool_call_id") or _value(msg, "call_id")
                if cid:
                    tname = call_id_to_name.get(str(cid), "")
            if isinstance(tname, str) and tname.strip():
                clean_tname = tname.strip()
                tool_names.append(clean_tname)
                if not cue:
                    cue = build_tool_oral_retelling_cue(
                        tool_names=(clean_tname,), posture=posture
                    )

    if not tool_names or not cue:
        return messages

    if isinstance(prepared, dict):
        prepared["recent_search_tool_names"] = tuple(dict.fromkeys(tool_names))

    # Deduplicate across the entire current turn (including Zone C perception_parts
    # already injected by core_reply_perception).
    for idx in range(turn_start, len(messages)):
        c_existing = _value(messages[idx], "content")
        if isinstance(c_existing, str) and TOOL_ORAL_RETELLING_HEADER in c_existing:
            return messages
        if isinstance(c_existing, list):
            for part in c_existing:
                if _value(part, "type") == "text":
                    txt = _value(part, "text")
                    if isinstance(txt, str) and TOOL_ORAL_RETELLING_HEADER in txt:
                        return messages

    # Anchor copy-on-write onto the current turn's Zone C user message as a
    # temporary (_no_save) text part, leaving all role=="tool" payloads 100% verbatim.
    # Historical [0..turn_start) stays byte-identical across all tool steps; Request 1->2
    # appends the cue once at turn_start, and subsequent tool steps (Request 2->N)
    # remain byte-identical through the full prefix.
    user_msg = messages[turn_start]
    if str(_value(user_msg, "role") or "").strip().lower() != "user":
        return messages
    content = _value(user_msg, "content")
    if isinstance(content, str):
        new_content: Any = f"{content}\n\n{cue}" if content.strip() else cue
        projected = list(messages)
        projected[turn_start] = _clone_message_update(user_msg, "content", new_content)
        return projected
    if isinstance(content, list):
        from astrbot.core.agent.message import TextPart
        as_dict = isinstance(user_msg, Mapping)
        temp_part = TextPart(text=cue).mark_as_temp()
        projected = list(messages)
        projected[turn_start] = _clone_message_update(
            user_msg,
            "content",
            [*content, temp_part.model_dump() if as_dict else temp_part],
        )
        return projected
    return messages


def project_wire_messages(
    messages: Any,
    *,
    event: Any = None,
    req: Any = None,
    func_tool: Any = _UNSET,
    include_orphan_pairing: bool = True,
    trim_historical_reasoning: bool = True,
    trim_signed_historical_reasoning: bool = False,
    keep_recent_reasoning_turns: int = 0,
    where: str = "wire_projection",
    config: Any = None,
    compaction_runtime: WireCompactionRuntime | None = None,
    layered_image_budget: Any = None,
    preserve_history_images: bool = False,
    warm_async_available: bool = False,
) -> tuple[Any, WireProjectionStats]:
    """Return a provider-safe copy of *messages* without mutating the input list or items."""
    if not isinstance(messages, list) or not messages:
        return messages, WireProjectionStats()

    managed = _is_companion_turn(event) if event is not None else False
    if not managed:
        if not include_orphan_pairing:
            return messages, WireProjectionStats()
        projected, removed = _project_drop_orphan_tool_batches(messages)
        if removed:
            logger.warning(
                "[CompanionV2] 出站投影已清理缺少工具结果的历史轮次 mode=wire_projection where=%s batches=%s",
                where, removed,
            )
        return projected, WireProjectionStats(orphan_batches_removed=removed)

    known_examples: tuple[tuple[str, str], ...] = ()
    try:
        from companion_v2.proactive.cache_sharing import extract_begin_dialogs
        raw_bd_list = None
        if req is not None:
            persona_obj = getattr(req, "persona", None)
            if isinstance(persona_obj, Mapping) and persona_obj.get("begin_dialogs"):
                raw_bd_list = persona_obj.get("begin_dialogs")
            elif getattr(persona_obj, "begin_dialogs", None):
                raw_bd_list = getattr(persona_obj, "begin_dialogs")
            elif getattr(req, "begin_dialogs", None):
                raw_bd_list = getattr(req, "begin_dialogs")
        if isinstance(raw_bd_list, (list, tuple)) and raw_bd_list:
            parsed_bd: list[tuple[str, str]] = []
            for idx, entry in enumerate(raw_bd_list):
                if isinstance(entry, str) and entry.strip():
                    parsed_bd.append(("user" if idx % 2 == 0 else "assistant", entry.strip()))
                elif isinstance(entry, Mapping):
                    r = str(entry.get("role") or "").strip().lower()
                    c = str(entry.get("content") or "").strip()
                    if r in ("user", "assistant") and c:
                        parsed_bd.append((r, c))
                elif isinstance(entry, (list, tuple)) and len(entry) == 2:
                    r = str(entry[0] or "").strip().lower()
                    c = str(entry[1] or "").strip()
                    if r in ("user", "assistant") and c:
                        parsed_bd.append((r, c))
            if parsed_bd:
                known_examples = tuple(parsed_bd)
        if not known_examples:
            sys_source = ""
            if req is not None and isinstance(getattr(req, "system_prompt", None), str):
                sys_source = req.system_prompt
            if not sys_source and event is not None and callable(getattr(event, "get_extra", None)):
                from .core_reply import CORE_REPLY_CONTEXT_EXTRA
                c_state = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
                c_prep = c_state.get("prepared") if isinstance(c_state, Mapping) else None
                if isinstance(c_prep, Mapping):
                    sys_source = str(c_prep.get("instruction") or c_prep.get("prompt_instruction") or "")
            if sys_source:
                _, extracted_examples = extract_begin_dialogs(sys_source)
                if extracted_examples:
                    known_examples = tuple(extracted_examples)
    except Exception:
        known_examples = ()

    working: list[Any] = messages
    working, begin_dialogs_boundary_inserted = _project_ensure_begin_dialogs_boundary(
        working, known_examples=known_examples,
    )
    reasoning_trimmed = 0
    if trim_historical_reasoning:
        working, reasoning_trimmed = _project_trim_reasoning(
            working, current_prompt=getattr(req, "prompt", None),
            trim_signed=trim_signed_historical_reasoning,
            keep_recent_turns=keep_recent_reasoning_turns,
        )
    if reasoning_trimmed:
        logger.info(
            "[CompanionV2] 出站投影已清理历史助手思考 mode=wire_projection where=%s messages=%s event_ref=%s",
            where, reasoning_trimmed, _event_ref(event),
        )

    working, pc_instr_normalized = _project_normalize_pc_instructions(working)
    if pc_instr_normalized:
        logger.info(
            "[CompanionV2] 出站投影已整理历史 Breeze 表演说明 mode=wire_projection where=%s messages=%s event_ref=%s",
            where, pc_instr_normalized, _event_ref(event),
        )

    pairing_filled = 0
    pairing_dropped = 0
    try:
        # Pure-domain copy-on-write cross-provider history sanitizer:
        # relocates interleaved _turn_continuation messages, repairs tool-call
        # pairing, normalizes empty contents, and collapses consecutive
        # pure-text assistant messages without mutating persisted history.
        sanitized_working, legality_report = sanitize_cross_provider_history(
            list(working),
            placeholder=MISSING_TOOL_RESULT_TEXT,
            factory=_factory_for(working),
        )
        if legality_report.changed:
            working = sanitized_working
            pairing_filled = legality_report.filled_tool_results
            pairing_dropped = legality_report.dropped_isolated_tools
            logger.warning(
                "[CompanionV2] 出站投影已修复跨协议历史合规性 mode=wire_projection where=%s "
                "filled=%s dropped_isolated=%s reordered_cont=%s merged_asst=%s "
                "empty_fixed=%s bad_calls=%s event_ref=%s",
                where,
                pairing_filled,
                pairing_dropped,
                legality_report.reordered_continuations,
                legality_report.merged_consecutive_assistants,
                legality_report.sanitized_empty_contents,
                legality_report.stripped_malformed_tool_calls,
                _event_ref(event),
            )
    except Exception:
        logger.warning(
            "[CompanionV2] 出站投影历史工具调用配对复核失败，保留原样继续 where=%s event_ref=%s",
            where, _event_ref(event), exc_info=True,
        )

    declared = _resolve_declared_tools(req, func_tool)
    undeclared_report: dict[str, Any] = {}
    if declared is not None:
        try:
            working, undeclared_report = _project_drop_undeclared_companion_calls(working, declared)
        except Exception:
            logger.warning(
                "[CompanionV2] 出站投影未挂载工具调用清理失败，保留原样继续 where=%s event_ref=%s",
                where, _event_ref(event), exc_info=True,
            )
            undeclared_report = {}
        if undeclared_report:
            turn, reference = turn_identity(event)
            logger.warning(
                "[CompanionV2] 出站投影已移除未挂载陪伴工具调用 mode=wire_projection reason=tool_not_in_request "
                "where=%s tools=%s calls=%s results=%s emptied=%s declared=%s turn=%s event_ref=%s",
                where,
                ",".join(undeclared_report["names"]),
                undeclared_report["calls"],
                undeclared_report["results"],
                undeclared_report["emptied"],
                summarize_names(declared),
                turn,
                reference,
            )

    tool_results_condensed = 0
    tool_result_chars_saved = 0
    history_compacted = 0
    history_summary_active = False
    warm_summary_promoted = False
    compaction_settings, active_runtime, session_key = _resolve_compaction_binding(
        event, req, config, compaction_runtime,
    )
    if compaction_settings.any_enabled and active_runtime is not None:
        reader = _live_tool(req, READ_TOOL_RESULT_TOOL_NAME)
        if isinstance(reader, CompanionReadToolResultTool) and reader._event is event:
            reader._sources.clear()
            if (reader._runtime is not active_runtime or reader._session_key != session_key
                    or _compaction_session_key(event, req) != session_key):
                reader = None
            elif func_tool is not _UNSET:
                wire = SimpleNamespace(func_tool=func_tool)
                if (_live_tool(wire, READ_TOOL_RESULT_TOOL_NAME) is not reader
                        and _live_tool(wire, "astrbot_invoke_tool") is None):
                    reader = None
        else:
            reader = None
        is_group_turn, topic_group_key = _resolve_scope_info(event, session_key)
        turn_lock_state = (
            event.get_extra(CORE_WIRE_PROJECTION_EXTRA)
            if event is not None and callable(getattr(event, "get_extra", None))
            else None
        )
        allow_sync_history = not (
            warm_async_available and compaction_settings.history.mode == "warm_llm"
        )
        try:
            (
                working,
                tool_results_condensed,
                tool_result_chars_saved,
                history_compacted,
                history_summary_active,
                warm_summary_promoted,
            ) = _project_compact_completed_turns(
                working,
                settings=compaction_settings,
                runtime=active_runtime,
                session_key=session_key,
                current_prompt=getattr(req, "prompt", None),
                reader=reader,
                is_group=is_group_turn,
                group_key=topic_group_key,
                allow_sync_history_compaction=allow_sync_history,
                turn_lock_state=turn_lock_state if isinstance(turn_lock_state, dict) else None,
            )
            if tool_results_condensed or history_compacted or warm_summary_promoted:
                logger.info(
                    "[CompanionV2] 出站投影已应用已完成轮次压缩 mode=wire_projection where=%s "
                    "tool_condensed=%s chars_saved=%s history_compacted=%s summary_active=%s "
                    "warm_promoted=%s event_ref=%s",
                    where,
                    tool_results_condensed,
                    tool_result_chars_saved,
                    history_compacted,
                    history_summary_active,
                    warm_summary_promoted,
                    _event_ref(event),
                )
        except Exception:
            logger.warning(
                "[CompanionV2] 出站投影已完成轮次压缩失败，保留原样继续 where=%s event_ref=%s",
                where, _event_ref(event), exc_info=True,
            )
            tool_results_condensed = 0
            tool_result_chars_saved = 0
            history_compacted = 0
            history_summary_active = False
            warm_summary_promoted = False

    # ACP v1 compares the next history prefix to the persisted original.
    # Let ACP budget replay images, and keep our eviction/budget for the live turn.
    image_projection_start = _current_turn_start(working) if preserve_history_images else 0
    submitted_images_evicted = 0
    try:
        working, submitted_images_evicted = _project_evict_submitted_generated_images(
            working, start_index=image_projection_start,
        )
        if submitted_images_evicted:
            logger.info(
                "[CompanionV2] 出站投影已折叠已提交生图附件 mode=wire_projection where=%s "
                "evicted=%s event_ref=%s",
                where,
                submitted_images_evicted,
                _event_ref(event),
            )
    except Exception:
        logger.warning(
            "[CompanionV2] 出站投影已提交生图附件折叠失败，保留原样继续 where=%s event_ref=%s",
            where, _event_ref(event), exc_info=True,
        )
        submitted_images_evicted = 0

    layered_images_decayed = 0
    layered_images_evicted = 0
    layered_captions_stripped = 0
    layered_captions_restored = 0
    try:
        from .core_reply_media import apply_layered_image_budget, parse_layered_image_budget_policy

        layered_policy = (
            parse_layered_image_budget_policy(layered_image_budget, strict=False)
            if layered_image_budget is not None
            else parse_layered_image_budget_policy(config, strict=False)
        )
        # Epoch-checkpoint historical image freezing:
        # When a live compaction_runtime + session_key is active, eliminate per-turn
        # sliding rewrites (including ``layered_start = 0`` on every new image) by
        # freezing older historical images in monotonic batches at Epoch checkpoints.
        # Between checkpoints, [0..image_epoch_end) stays deterministically evicted
        # and [image_epoch_end..N) remains strictly append-only (0 prefix mutation).
        use_image_epoch = (
            layered_policy.enabled
            and active_runtime is not None
            and bool(session_key)
        )
        if use_image_epoch:
            from dataclasses import replace as _dc_replace
            from companion_v2.conversation.wire_epoch_compaction import (
                DEFAULT_IMAGE_EPOCH_HYSTERESIS,
                WireEpochWatermark,
                resolve_image_epoch_boundary,
            )
            current_turn_idx = _current_turn_start(working)
            msg_fps = [_wire_message_epoch_fingerprint(m) for m in working]
            img_counts = [_count_wire_message_images(m) for m in working]
            # Hydrate SQLite watermark OUTSIDE active_runtime._lock (no lock-held disk I/O),
            # and compute epoch transition on a copy so an error during budgeting can never
            # dirty-write RAM or SQLite watermarks.
            effective_total_limit = min(32, layered_policy.total_image_limit)
            wm = active_runtime.epoch_watermark_for(session_key)
            with active_runtime._lock:
                candidate_wm = WireEpochWatermark.from_dict(wm.to_dict())
            img_epoch_end, img_epoch_adv = resolve_image_epoch_boundary(
                msg_fps,
                image_counts_per_msg=img_counts,
                total_image_limit=effective_total_limit,
                watermark=candidate_wm,
                hysteresis=DEFAULT_IMAGE_EPOCH_HYSTERESIS,
                retain_tail_images=min(layered_policy.active_image_limit, effective_total_limit),
                max_freeze_end=current_turn_idx,
            )

            frozen_prefix = working[:img_epoch_end]
            live_tail = working[img_epoch_end:]
            if frozen_prefix:
                frozen_policy = _dc_replace(
                    layered_policy,
                    active_image_limit=0,
                    thumbnail_image_limit=0,
                )
                frozen_budgeted, frozen_stats = apply_layered_image_budget(
                    frozen_prefix, policy=frozen_policy,
                )
            else:
                frozen_budgeted = []
                frozen_stats = None

            # Within the live unfrozen epoch, encode images at a uniform HD tier
            # strictly aligned with effective_total_limit = min(32, total_image_limit)
            # and thumbnail_image_limit=0:
            # - never exceeds LayeredImageBudgetPolicy's 0..32 active_image_limit invariant;
            # - matches resolve_image_epoch_boundary's effective_total_limit so 33..40 configs
            #   do not trigger per-turn eviction jitter between checkpoints;
            # - enforces effective_total_limit even when preserve_history_images=True.
            live_uniform_limit = effective_total_limit
            live_policy = _dc_replace(
                layered_policy,
                active_image_limit=live_uniform_limit,
                thumbnail_image_limit=0,
            )
            live_images = sum(img_counts[img_epoch_end:])
            if preserve_history_images and current_turn_idx > img_epoch_end:
                if live_images > effective_total_limit:
                    # Over budget: budget the entire live_tail by recency so
                    # current-turn user images are always preserved first and
                    # older history images yield before any new image is evicted.
                    live_budgeted, curr_stats = apply_layered_image_budget(
                        live_tail, policy=live_policy,
                    )
                else:
                    live_slice_offset = current_turn_idx - img_epoch_end
                    live_head = live_tail[:live_slice_offset]
                    live_curr, curr_stats = apply_layered_image_budget(
                        live_tail[live_slice_offset:], policy=live_policy,
                    )
                    live_budgeted = live_head + live_curr
            elif live_images > 0:
                live_budgeted, curr_stats = apply_layered_image_budget(
                    live_tail, policy=live_policy,
                )
            else:
                live_budgeted = live_tail
                curr_stats = None

            # Commit watermark in RAM and persist a locked snapshot to SQLite ONLY after budgeting succeeds.
            if img_epoch_adv:
                with active_runtime._lock:
                    wm.image_epoch_end = candidate_wm.image_epoch_end
                    wm.image_epoch_prefix_hash = candidate_wm.image_epoch_prefix_hash
                    wm.image_epoch_advances = candidate_wm.image_epoch_advances
                    persist_snap = WireEpochWatermark.from_dict(wm.to_dict())
                active_runtime.persist_epoch_watermark(session_key, persist_snap)

            working = frozen_budgeted + live_budgeted
            if frozen_stats is not None and frozen_stats.changed:
                layered_images_decayed += frozen_stats.thumbnail_images
                layered_images_evicted += frozen_stats.evicted_images
                layered_captions_stripped += frozen_stats.captions_stripped
                layered_captions_restored += frozen_stats.captions_restored
            if curr_stats is not None and curr_stats.changed:
                layered_images_decayed += curr_stats.thumbnail_images
                layered_images_evicted += curr_stats.evicted_images
                layered_captions_stripped += curr_stats.captions_stripped
                layered_captions_restored += curr_stats.captions_restored
            if layered_images_decayed or layered_images_evicted or layered_captions_stripped or layered_captions_restored:
                logger.info(
                    "[CompanionV2] 出站投影已应用 Epoch 分层视觉预算 mode=wire_projection where=%s "
                    "epoch_end=%s advanced=%s thumb=%s evicted=%s stripped=%s restored=%s event_ref=%s",
                    where,
                    img_epoch_end,
                    img_epoch_adv,
                    layered_images_decayed,
                    layered_images_evicted,
                    layered_captions_stripped,
                    layered_captions_restored,
                    _event_ref(event),
                )
        else:
            layered_start = image_projection_start
            if layered_start > 0 and layered_policy.enabled:
                hist_img_counts = [_count_wire_message_images(m) for m in working[:layered_start]]
                curr_img_counts = [_count_wire_message_images(m) for m in working[layered_start:]]
                total_images_in_history = sum(hist_img_counts) + sum(curr_img_counts)
                total_img_msgs = (
                    sum(1 for c in hist_img_counts if c > 0)
                    + sum(1 for c in curr_img_counts if c > 0)
                )
                if total_images_in_history > layered_policy.total_image_limit and total_img_msgs >= 2:
                    layered_start = 0
            budgeted, img_stats = apply_layered_image_budget(
                working[layered_start:] if layered_start else working, policy=layered_policy,
            )
            working = working[:layered_start] + budgeted if layered_start else budgeted
            if img_stats.changed:
                layered_images_decayed = img_stats.thumbnail_images
                layered_images_evicted = img_stats.evicted_images
                layered_captions_stripped = img_stats.captions_stripped
                layered_captions_restored = img_stats.captions_restored
                logger.info(
                    "[CompanionV2] 出站投影已应用多图分层视觉预算 mode=wire_projection where=%s "
                    "hd=%s thumb=%s evicted=%s stripped=%s restored=%s event_ref=%s",
                    where,
                    img_stats.hd_images,
                    img_stats.thumbnail_images,
                    img_stats.evicted_images,
                    img_stats.captions_stripped,
                    img_stats.captions_restored,
                    _event_ref(event),
                )
    except Exception:
        logger.warning(
            "[CompanionV2] 出站投影多图分层视觉预算失败，保留原样继续 where=%s event_ref=%s",
            where, _event_ref(event), exc_info=True,
        )

    banter_history_sliced = 0
    banter_prompt_blocks_stripped = 0
    if event is not None:
        try:
            from .core_reply_perception import group_banter_zero_tool_wire_config

            banter_wire_cfg = group_banter_zero_tool_wire_config(event)
        except Exception:
            banter_wire_cfg = None
        if isinstance(banter_wire_cfg, Mapping):
            from companion_v2.conversation.group_banter_fast_path import (
                DEFAULT_GROUP_BANTER_FAST_PATH_MAX_TURNS,
                slice_pure_banter_history,
                strip_banter_tool_prompt_blocks,
            )

            sys_end, static_prefix_end = _leading_static_prefix_end(working)
            leading_system = list(working[:sys_end])
            leading_begin_dialogs = list(working[sys_end:static_prefix_end])
            for idx, sys_msg in enumerate(leading_system):
                raw_content = _value(sys_msg, "content")
                if isinstance(raw_content, str):
                    stripped = strip_banter_tool_prompt_blocks(raw_content)
                    if stripped != raw_content:
                        leading_system[idx] = _clone_message_update(sys_msg, "content", stripped)
                        banter_prompt_blocks_stripped += 1
                elif isinstance(raw_content, list):
                    new_parts = []
                    parts_changed = False
                    for part in raw_content:
                        if isinstance(part, Mapping) and part.get("type") == "text" and isinstance(part.get("text"), str):
                            stripped = strip_banter_tool_prompt_blocks(part["text"])
                            if stripped != part["text"]:
                                new_parts.append({**part, "text": stripped})
                                parts_changed = True
                                continue
                        elif getattr(part, "type", None) == "text" and isinstance(getattr(part, "text", None), str):
                            stripped = strip_banter_tool_prompt_blocks(part.text)
                            if stripped != part.text:
                                new_parts.append(_clone_message_update(part, "text", stripped))
                                parts_changed = True
                                continue
                        new_parts.append(part)
                    if parts_changed:
                        leading_system[idx] = _clone_message_update(sys_msg, "content", new_parts)
                        banter_prompt_blocks_stripped += 1

            turn_start = _current_turn_start(working)
            if turn_start < static_prefix_end:
                turn_start = static_prefix_end
            completed_history = working[static_prefix_end:turn_start]
            active_turn = working[turn_start:]
            max_turns = int(banter_wire_cfg.get("max_turns") or DEFAULT_GROUP_BANTER_FAST_PATH_MAX_TURNS)
            sliced_history = slice_pure_banter_history(completed_history, max_turns=max_turns)
            removed_count = max(0, len(completed_history) - len(sliced_history))
            if removed_count or banter_prompt_blocks_stripped:
                banter_history_sliced = removed_count
                working = [*leading_system, *leading_begin_dialogs, *sliced_history, *active_turn]
                logger.info(
                    "[CompanionV2] 出站投影已应用纯聊零工具只读视图 mode=wire_projection where=%s "
                    "history_removed=%s prompt_blocks_stripped=%s event_ref=%s",
                    where,
                    banter_history_sliced,
                    banter_prompt_blocks_stripped,
                    _event_ref(event),
                )

    if event is not None and working:
        working = _inject_post_tool_oral_retelling_cue(working, event)

    stats = WireProjectionStats(
        reasoning_trimmed=reasoning_trimmed,
        pc_instr_normalized=pc_instr_normalized,
        pairing_filled=pairing_filled,
        pairing_dropped_isolated=pairing_dropped,
        undeclared_calls_dropped=int(undeclared_report.get("calls", 0) or 0),
        undeclared_results_dropped=int(undeclared_report.get("results", 0) or 0),
        undeclared_emptied=int(undeclared_report.get("emptied", 0) or 0),
        undeclared_names=tuple(undeclared_report.get("names") or ()),
        tool_results_condensed=tool_results_condensed,
        tool_result_chars_saved=tool_result_chars_saved,
        history_compacted=history_compacted,
        history_summary_active=history_summary_active,
        layered_images_decayed=layered_images_decayed,
        layered_images_evicted=layered_images_evicted,
        layered_captions_stripped=layered_captions_stripped,
        layered_captions_restored=layered_captions_restored,
        banter_history_sliced=banter_history_sliced,
        banter_prompt_blocks_stripped=banter_prompt_blocks_stripped,
        warm_summary_promoted=warm_summary_promoted,
        submitted_images_evicted=submitted_images_evicted,
        begin_dialogs_boundary_inserted=begin_dialogs_boundary_inserted,
    )
    return working, stats


def _record_projection_stats(event: Any, stats: WireProjectionStats) -> None:
    getter = getattr(event, "get_extra", None)
    if not callable(getter):
        return
    try:
        state = getter(CORE_WIRE_PROJECTION_EXTRA)
    except Exception:
        return
    if isinstance(state, dict):
        state["last_stats"] = stats
        state["invocations"] = int(state.get("invocations", 0) or 0) + 1
        if stats.changed:
            state["changed_invocations"] = int(state.get("changed_invocations", 0) or 0) + 1


def _project_anthropic_tools(payload, provider):
    """Only change the current Core attempt, never the registered tools or fallback request."""
    tool_set = payload.get("func_tool") if isinstance(payload, Mapping) else None
    tools = getattr(tool_set, "tools", None)
    if not isinstance(tools, (list, tuple)) or not tools:
        return payload
    from companion_v2.adapters.astrbot.anthropic_compat import anthropic_parameters, is_anthropic_provider

    if not is_anthropic_provider(provider):
        return payload

    projected = None
    for index, tool in enumerate(tools):
        original = getattr(tool, "parameters", None)
        parameters = anthropic_parameters(original, index=index, name=getattr(tool, "name", None))
        if parameters is original:
            continue
        if projected is None:
            projected = list(tools)
        projected[index] = shallow_copy(tool)
        projected[index].parameters = parameters
    if projected is None:
        return payload
    outbound = shallow_copy(tool_set)
    outbound.tools = projected
    return {**payload, "func_tool": outbound}


def _projection_provider(runner, provider):
    """Use the provider for this attempt, including native fallbacks."""
    if provider is not None:
        return provider
    attempt = getattr(runner, "_attempt_provider", None)
    return attempt if attempt is not None else getattr(runner, "provider", None)


def _agy_persisted_user(contexts, run_context) -> dict[str, Any] | None:
    """Snapshot the host's actual user message before projection, excluding tool re-queries."""
    live = getattr(run_context, "messages", None)
    if not contexts or not live or contexts[-1] is not live[-1]:
        return None
    user = contexts[-1]
    if (
        _value(user, "role") != "user"
        or _value(user, "_no_save")
        or _value(user, "_is_begin_dialog")
        or _value(user, "_turn_continuation")
    ):
        return None
    try:
        if isinstance(user, Mapping):
            content = user.get("content")
            if isinstance(content, list):
                content = [deepcopy(part) for part in content if not _value(part, "_no_save")]
        else:
            # AstrBot's history serializer drops temporary parts before their
            # private markers are lost to provider modality conversion.
            from astrbot.core.agent.message import dump_messages

            content = dump_messages([user])[0]["content"]
    except Exception as error:
        logger.debug("[CompanionV2] 跳过 ACP 历史副本 error_type=%s", type(error).__name__)
        return None
    if not content or not isinstance(content, (str, list)):
        return None
    saved = {"role": "user", "content": content}
    return None if is_turn_continuation_message(saved) else saved


def _project_model_perception(messages, event, *, provider, model, payload=None):
    """Keep the transient capability hint aligned across both outbound representations."""
    if not isinstance(messages, list) or not messages:
        return messages, payload
    from .core_reply_perception import current_model_hint

    try:
        hint = current_model_hint(event, provider, model)
    except Exception as error:
        logger.debug("[CompanionV2] 本轮模型感知不可用 error_type=%s", type(error).__name__)
        return messages, payload
    if not hint:
        return messages, payload
    index = _current_turn_start(messages)
    if index == len(messages):
        return messages, payload
    message = messages[index]
    content = _value(message, "content")
    if not isinstance(content, (str, list)):
        return messages, payload
    if payload is None and isinstance(content, str):
        # Older sanitizer-only runners have no provider payload for temporary parts.
        updated = content + "\n" + hint
    else:
        from astrbot.core.agent.message import TextPart

        as_dict = isinstance(message, Mapping)
        if isinstance(content, str):
            content = [{"type": "text", "text": content}] if as_dict else [TextPart(text=content)]
        part = TextPart(text=hint).mark_as_temp()
        updated = [*content, part.model_dump() if as_dict else part]
        if payload is not None:
            # ACP restores private markers from extras after modality conversion.
            # Keep provider JSON clean and never append to the shared request list.
            extras = payload.get("extra_user_content_parts") or []
            payload = {**payload, "extra_user_content_parts": [*extras, part]}
    projected = list(messages)
    projected[index] = _clone_message_update(message, "content", updated)
    return projected, payload


def _pin_read_tool_result_on_runner(runner: Any) -> None:
    """Keep ``companion_v2_read_tool_result`` in static ``pinned_names`` before Round 1."""
    if getattr(runner, "tool_schema_mode", None) != "deferred_tool_search":
        return
    req = getattr(runner, "req", None)
    if _live_tool(req, READ_TOOL_RESULT_TOOL_NAME) is None:
        return
    raw_pinned = getattr(runner, "_deferred_pinned_tools", None)
    pinned: list[str] = []
    if isinstance(raw_pinned, (list, tuple, set, frozenset)):
        for item in raw_pinned:
            if isinstance(item, str) and item.strip() and item.strip() not in pinned:
                pinned.append(item.strip())
    if READ_TOOL_RESULT_TOOL_NAME not in pinned:
        pinned.append(READ_TOOL_RESULT_TOOL_NAME)
        try:
            setattr(runner, "_deferred_pinned_tools", tuple(pinned))
        except Exception:
            return
    existing_session = getattr(runner, "_deferred_tool_session", None)
    if existing_session is not None:
        wire_ts = getattr(existing_session, "wire_tool_set", None)
        getter = getattr(wire_ts, "get_tool", None)
        if callable(getter) and getter(READ_TOOL_RESULT_TOOL_NAME) is None:
            try:
                setattr(runner, "_deferred_tool_session", None)
            except Exception:
                pass


def _callable_accepts_provider_kwarg(fn: Any) -> bool:
    """Return True when *fn* accepts a ``provider`` keyword or ``**kwargs``."""
    try:
        sig = inspect.signature(fn)
    except (TypeError, ValueError):
        return False
    for param in sig.parameters.values():
        if param.kind is inspect.Parameter.VAR_KEYWORD:
            return True
        if param.name == "provider" and param.kind in (
            inspect.Parameter.POSITIONAL_OR_KEYWORD,
            inspect.Parameter.KEYWORD_ONLY,
        ):
            return True
    return False


def install_core_reply_wire_projection(
    event: Any,
    run_context: Any,
    *,
    trim_historical_reasoning: bool = True,
    trim_signed_historical_reasoning: bool = False,
    keep_recent_reasoning_turns: int = 0,
    config: Any = None,
    compaction_runtime: WireCompactionRuntime | None = None,
    layered_image_budget: Any = None,
    thinking_recovery: Any = None,
) -> bool:
    """Install a read-only outbound wire projection wrapper on the active runner.

    Returns ``True`` when the outbound wrapper is active (so callers must NOT mutate
    ``run_context.messages`` in place), or ``False`` when no compatible runner hook
    is available and callers should fall back to legacy repair.
    """
    if event is None or run_context is None:
        return False
    getter = getattr(event, "get_extra", None)
    setter = getattr(event, "set_extra", None)
    existing = getter(CORE_WIRE_PROJECTION_EXTRA) if callable(getter) else None
    if isinstance(existing, dict) and existing.get("run_context") is run_context:
        return True

    try:
        from .core_reply_tool_dispatch import active_core_runner
        runner = active_core_runner(event, run_context)
    except Exception:
        runner = None
    if runner is None:
        return False
    _pin_read_tool_result_on_runner(runner)

    recorded = getattr(runner, "_recorded_responses", None)
    if callable(recorded):
        had_local = "_recorded_responses" in getattr(runner, "__dict__", {})
        old_local = getattr(runner, "__dict__", {}).get("_recorded_responses")

        async def projected_recorded_responses(payload, *, contexts, streaming, **kwargs):
            provider = _projection_provider(runner, kwargs.get("provider"))
            # Earlier AstrBot runners construct the payload inline in _iter_llm_responses.
            if not callable(getattr(runner, "_model_arguments", None)) and callable(getter):
                from .core_reply_tool_dispatch import CORE_TOOL_DISPATCH_EXTRA
                from .core_reply_tool_guard import CORE_TOOL_GUARD_EXTRA, _provider_accepts_tool_choice

                dispatch = getter(CORE_TOOL_DISPATCH_EXTRA)
                if isinstance(dispatch, dict) and dispatch.get("runner") is runner and not dispatch.get("restored"):
                    project = dispatch.get("project_banter_arguments")
                    if callable(project):
                        payload = project(provider, dict(payload), include_model="model" in payload)
                guard = getter(CORE_TOOL_GUARD_EXTRA)
                if (isinstance(guard, dict) and guard.get("runner") is runner and guard.get("group_tool_cap_tripped")
                        and payload.get("func_tool") is not None and _provider_accepts_tool_choice(provider)):
                    payload = {**payload, "tool_choice": "none"}
            func_tool = payload.get("func_tool", _UNSET) if isinstance(payload, Mapping) else _UNSET
            version = getattr(provider, "agy_persisted_user_version", None)
            agy_history = (
                type(version) is int
                and version == 1
                and any(str(payload.get(key) or "").strip() for key in ("session_id", "conversation_id"))
                and _is_companion_turn(event)
            )
            if agy_history and payload.get("prompt") is None and not payload.get("tool_calls_result"):
                saved = _agy_persisted_user(contexts, run_context)
                if saved is not None:
                    payload = {**payload, "agy_persisted_user": saved}
            warm_async_available = False
            settings, bound_runtime, session_key = _resolve_compaction_binding(
                event, getattr(runner, "req", None), config, compaction_runtime,
            )
            if bound_runtime is not None and session_key:
                # Hydrate persisted SQLite epoch watermark off the event loop before
                # synchronous project_wire_messages() runs.
                await bound_runtime.preload_epoch_watermark_async(session_key)
                if callable(getattr(provider, "text_chat", None)) and settings.history.mode == "warm_llm":
                    is_group, _ = _resolve_scope_info(event, session_key)
                    warm_async_available = settings.history.is_enabled_for_scope(is_group=is_group)
            projected, stats = project_wire_messages(
                contexts,
                event=event,
                req=getattr(runner, "req", None),
                trim_historical_reasoning=trim_historical_reasoning,
                trim_signed_historical_reasoning=trim_signed_historical_reasoning,
                keep_recent_reasoning_turns=keep_recent_reasoning_turns,
                func_tool=func_tool,
                where="runner._recorded_responses",
                config=config,
                compaction_runtime=compaction_runtime,
                layered_image_budget=layered_image_budget,
                preserve_history_images=agy_history,
                warm_async_available=warm_async_available,
            )
            if stats.begin_dialogs_boundary_inserted and isinstance(payload, Mapping):
                raw_payload_sys = payload.get("system_prompt")
                if isinstance(raw_payload_sys, str):
                    framed_payload_sys = insert_begin_dialogs_system_instruction(raw_payload_sys)
                    if framed_payload_sys != raw_payload_sys:
                        payload = {**payload, "system_prompt": framed_payload_sys}
            # A fallback attempt deliberately omits the primary request's model override.
            projected, payload = _project_model_perception(
                projected, event, provider=provider, model=payload.get("model"),
                payload=payload,
            )
            try:
                from .core_reply_perception import is_group_banter_zero_tool_mode

                if is_group_banter_zero_tool_mode(event) and isinstance(payload, Mapping):
                    from companion_v2.conversation.group_banter_fast_path import strip_banter_tool_prompt_blocks

                    raw_sys = payload.get("system_prompt")
                    stripped_sys = strip_banter_tool_prompt_blocks(raw_sys) if isinstance(raw_sys, str) else raw_sys
                    if stripped_sys != raw_sys or payload.get("func_tool") is not None:
                        payload = {**payload, "system_prompt": stripped_sys, "func_tool": None}
            except Exception:
                pass
            payload = _project_anthropic_tools(payload, provider)
            _record_projection_stats(event, stats)
            from .core_reply_thinking_recovery import recover_thinking_only_responses
            stream_text_chunks: list[str] = []
            stream_reported_tokens = 0
            async with aclosing(
                recover_thinking_only_responses(
                    recorded,
                    payload,
                    contexts=projected,
                    streaming=streaming,
                    event=event,
                    req=getattr(runner, "req", None),
                    policy=thinking_recovery,
                    **kwargs,
                )
            ) as responses:
                async for response in responses:
                    if not warm_async_available:
                        yield response
                        continue
                    chunk_tokens = _response_reported_input_tokens(response, runner)
                    if chunk_tokens > 0:
                        stream_reported_tokens = chunk_tokens
                    if getattr(response, "is_chunk", False):
                        chunk_txt = _response_raw_chunk_text(response)
                        if chunk_txt:
                            stream_text_chunks.append(chunk_txt)
                        yield response
                        continue
                    # AstrBot closes the iterator as soon as it receives the final frame.
                    try:
                        scheduled = _maybe_capture_and_schedule_warm_compaction(
                            raw_contexts=list(contexts),
                            projected_messages=list(projected),
                            payload=payload,
                            final_response=response,
                            streamed_reply_text="".join(stream_text_chunks),
                            streamed_input_tokens=stream_reported_tokens,
                            event=event,
                            req=getattr(runner, "req", None),
                            runner=runner,
                            run_context=run_context,
                            provider=provider,
                            config=config,
                            compaction_runtime=bound_runtime,
                        )
                        if scheduled:
                            _record_projection_stats(event, replace(stats, warm_compaction_scheduled=True))
                    except Exception:
                        logger.debug(
                            "[CompanionV2] 后台热前缀快照采集或调度跳过 event_ref=%s",
                            _event_ref(event), exc_info=True,
                        )
                    yield response

        setattr(runner, "_recorded_responses", projected_recorded_responses)
        state = {
            "runner": runner,
            "run_context": run_context,
            "method": "_recorded_responses",
            "had_local": had_local,
            "old_local": old_local,
            "wrapper": projected_recorded_responses,
            "invocations": 0,
            "changed_invocations": 0,
            "last_stats": WireProjectionStats(),
        }
        if callable(setter):
            try:
                setter(CORE_WIRE_PROJECTION_EXTRA, state)
            except Exception:
                pass
        return True

    sanitizer = getattr(runner, "_sanitize_contexts_for_provider", None)
    if callable(sanitizer):
        had_local = "_sanitize_contexts_for_provider" in getattr(runner, "__dict__", {})
        old_local = getattr(runner, "__dict__", {}).get("_sanitize_contexts_for_provider")
        resolver = getattr(runner, "_func_tool_for_provider", None)
        had_tool_local = "_func_tool_for_provider" in getattr(runner, "__dict__", {})
        old_tool_local = getattr(runner, "__dict__", {}).get("_func_tool_for_provider")

        def projected_sanitize(contexts, *args, **kwargs):
            projected, stats = project_wire_messages(
                contexts,
                event=event,
                req=getattr(runner, "req", None),
                trim_historical_reasoning=trim_historical_reasoning,
                trim_signed_historical_reasoning=trim_signed_historical_reasoning,
                keep_recent_reasoning_turns=keep_recent_reasoning_turns,
                where="runner._sanitize_contexts_for_provider",
                config=config,
                compaction_runtime=compaction_runtime,
                layered_image_budget=layered_image_budget,
            )
            request_model = getattr(getattr(runner, "req", None), "model", None)
            projected, _ = _project_model_perception(
                projected, event, provider=_projection_provider(runner, kwargs.get("provider")),
                model=kwargs.get("model", args[0] if args else request_model),
            )
            _record_projection_stats(event, stats)
            return sanitizer(projected, *args, **kwargs)

        accepts_provider = callable(resolver) and _callable_accepts_provider_kwarg(resolver)

        def projected_func_tool_for_anthropic(*args, **kwargs):
            # Older hosts send ``_func_tool_for_provider()`` without a payload;
            # only an Anthropic attempt needs detached tool copies.
            provider = kwargs.get("provider", args[0] if args else None)
            if not accepts_provider:
                kwargs.pop("provider", None)
            func_tool = resolver(*args, **kwargs)
            if func_tool is None:
                return None
            return _project_anthropic_tools(
                {"func_tool": func_tool}, _projection_provider(runner, provider),
            )["func_tool"]

        setattr(runner, "_sanitize_contexts_for_provider", projected_sanitize)
        tool_wrapper = None
        if callable(resolver):
            try:
                setattr(runner, "_func_tool_for_provider", projected_func_tool_for_anthropic)
            except Exception:
                if had_local:
                    setattr(runner, "_sanitize_contexts_for_provider", old_local)
                else:
                    delattr(runner, "_sanitize_contexts_for_provider")
                raise
            tool_wrapper = projected_func_tool_for_anthropic
        state = {
            "runner": runner,
            "run_context": run_context,
            "method": "_sanitize_contexts_for_provider",
            "had_local": had_local,
            "old_local": old_local,
            "wrapper": projected_sanitize,
            "tool_method": "_func_tool_for_provider" if tool_wrapper is not None else None,
            "had_tool_local": had_tool_local,
            "old_tool_local": old_tool_local,
            "tool_wrapper": tool_wrapper,
            "invocations": 0,
            "changed_invocations": 0,
            "last_stats": WireProjectionStats(),
        }
        if callable(setter):
            try:
                setter(CORE_WIRE_PROJECTION_EXTRA, state)
            except Exception:
                pass
        return True

    return False


def restore_core_reply_wire_projection(event: Any, run_context: Any = None) -> None:
    """Restore the runner's original outbound method after a turn finishes."""
    getter = getattr(event, "get_extra", None)
    if not callable(getter):
        return
    try:
        state = getter(CORE_WIRE_PROJECTION_EXTRA)
    except Exception:
        return
    if not isinstance(state, dict):
        return
    if run_context is not None and state.get("run_context") is not run_context:
        return
    runner = state.get("runner")
    for method, wrapper, had_local, old_local in (
        (state.get("method"), state.get("wrapper"), state.get("had_local"), state.get("old_local")),
        (state.get("tool_method"), state.get("tool_wrapper"), state.get("had_tool_local"), state.get("old_tool_local")),
    ):
        if runner is None or not isinstance(method, str) or getattr(runner, method, None) is not wrapper:
            continue
        try:
            if had_local:
                setattr(runner, method, old_local)
            else:
                delattr(runner, method)
        except Exception:
            pass
    setter = getattr(event, "set_extra", None)
    if callable(setter):
        try:
            binding = getter(CORE_WIRE_COMPACTION_EXTRA)
            reader = binding.get("reader") if isinstance(binding, Mapping) else None
            if isinstance(reader, CompanionReadToolResultTool):
                reader._sources.clear()
                reader._request = None
            setter(CORE_WIRE_PROJECTION_EXTRA, None)
            setter(CORE_WIRE_COMPACTION_EXTRA, None)
        except Exception:
            pass
