"""Dashboard API for inspecting/editing AstrBot conversation history with 30-snapshot rollback.

Operates on AstrBot's native ``conversation_manager`` while acquiring
``session_lock_manager`` around every write, enforcing mandatory optimistic
concurrency via canonical history SHA-256 hashes on all mutations and rollbacks,
preserving multimodal content blocks, and automatically recording a bounded
30-entry timestamped snapshot ring in an isolated SQLite database under ``data_root``.
"""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timezone
import hashlib
import inspect
import json
import logging
from pathlib import Path
import re
import sqlite3
import threading
from typing import Any
from uuid import uuid4
import weakref

from astrbot.api.web import request
from companion_v2.execution.models import TaskError
from companion_v2.foundation.outcome import Outcome

from .management_identity import current_request_username, require_controller_management_operator


logger = logging.getLogger(__name__)

PREFIX = "/astrbot_plugin_private_companion/context-editor"
MAX_SNAPSHOTS_PER_CONVERSATION = 30
MAX_MESSAGES_PER_CONVERSATION = 5000
MAX_HISTORY_BYTES = 16 * 1024 * 1024
MAX_REQUEST_BYTES = 2 * 1024 * 1024
MAX_TEXT_CONTENT_CHARS = 200_000
MAX_MULTIMODAL_PARTS = 64
MAX_MULTIMODAL_CONTENT_BYTES = 200_000
VALID_ROLES = frozenset({"user", "assistant", "system", "tool"})
ALLOWED_CONTENT_PART_TYPES = frozenset({"text", "image_url", "image", "audio", "input_audio", "video", "file"})
_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
SNAPSHOT_DB_FILENAME = "context_editor_snapshots.sqlite3"


def _outcome_response(outcome):
    try:
        from .web_api import outcome_response
        return outcome_response(outcome)
    except ImportError:
        if outcome.is_success:
            return {"status": "ok", "data": outcome.value}
        return {"status": "error", "data": {"code": outcome.failure.code, "reason": outcome.failure.reason}}


def _utc_now_iso(controller: Any = None) -> str:
    now_fn = getattr(controller, "now", None)
    if callable(now_fn):
        current = now_fn()
        if isinstance(current, datetime):
            if current.tzinfo is None:
                current = current.replace(tzinfo=timezone.utc)
            return current.astimezone(timezone.utc).isoformat()
    return datetime.now(timezone.utc).isoformat()


def _strict_json_loads(raw: bytes) -> Any:
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("duplicate field")
            result[key] = value
        return result

    def reject_nonfinite(_value):
        raise ValueError("nonfinite number")

    return json.loads(
        raw.decode("utf-8"),
        object_pairs_hook=unique,
        parse_constant=reject_nonfinite,
    )


def normalize_history_list(raw_history: Any) -> list[dict[str, Any]]:
    """Normalize AstrBot conversation.history (JSON string or list) into a list of dicts."""
    parsed = raw_history
    if isinstance(raw_history, str):
        text = raw_history.strip()
        if not text:
            return []
        try:
            parsed = json.loads(text)
        except ValueError as error:
            raise TaskError("context_history_corrupt", "conversation history JSON could not be parsed") from error
    if parsed is None:
        return []
    if not isinstance(parsed, list):
        raise TaskError("context_history_corrupt", "conversation history must be a list of messages")
    result: list[dict[str, Any]] = []
    for item in parsed:
        if isinstance(item, dict):
            result.append(dict(item))
        elif hasattr(item, "model_dump") and callable(item.model_dump):
            dumped = item.model_dump()
            if isinstance(dumped, dict):
                result.append(dumped)
        elif hasattr(item, "__dict__"):
            result.append(dict(vars(item)))
    return result


def serialize_history(messages: list[dict[str, Any]]) -> str:
    """Serialize messages canonically while enforcing size and count bounds."""
    if len(messages) > MAX_MESSAGES_PER_CONVERSATION:
        raise TaskError(
            "context_history_too_large",
            f"conversation exceeds maximum {MAX_MESSAGES_PER_CONVERSATION} messages",
        )
    encoded = json.dumps(messages, ensure_ascii=False, separators=(",", ":"))
    if len(encoded.encode("utf-8")) > MAX_HISTORY_BYTES:
        raise TaskError("context_history_too_large", "conversation history exceeds 16 MB limit")
    return encoded


def history_hash(messages: list[dict[str, Any]]) -> str:
    """Compute canonical SHA-256 hex digest for optimistic concurrency checks."""
    canonical = json.dumps(messages, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def extract_message_text(message: dict[str, Any]) -> str:
    """Extract displayable text from a message content string or multimodal parts list."""
    content = message.get("content", "")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        chunks = []
        for part in content:
            if isinstance(part, dict):
                if part.get("type") == "text":
                    chunks.append(str(part.get("text") or ""))
                elif "text" in part:
                    chunks.append(str(part.get("text") or ""))
                elif part.get("type"):
                    chunks.append(f"[{part.get('type')}]")
            elif isinstance(part, str):
                chunks.append(part)
        return "\n".join(c for c in chunks if c)
    return str(content or "")


def extract_editable_text(message: dict[str, Any]) -> tuple[str, list[str]]:
    """Return editable text chunks and the list of non-text media block types."""
    content = message.get("content", "")
    if isinstance(content, str):
        return content, []
    if isinstance(content, list):
        text_chunks: list[str] = []
        media_types: list[str] = []
        for part in content:
            if isinstance(part, dict):
                part_type = str(part.get("type") or "").strip().lower()
                if part_type == "text" or ("text" in part and not part_type):
                    text_chunks.append(str(part.get("text") or ""))
                elif part_type:
                    media_types.append(part_type)
            elif isinstance(part, str):
                text_chunks.append(part)
        return "\n".join(text_chunks), media_types
    return str(content or ""), []


def _validate_multimodal_part(part: Any) -> dict[str, Any]:
    """Validate one multimodal content block against the strict schema whitelist."""
    if type(part) is not dict:
        raise TaskError("context_editor_invalid_content", "each multimodal content block must be an object")
    part_type = part.get("type")
    if type(part_type) is not str or part_type.strip().lower() not in ALLOWED_CONTENT_PART_TYPES:
        raise TaskError("context_editor_invalid_content", "unsupported multimodal content block type")
    norm_type = part_type.strip().lower()
    if norm_type == "text":
        if type(part.get("text")) is not str:
            raise TaskError("context_editor_invalid_content", "text content block requires a string text field")
    elif norm_type == "image_url":
        img = part.get("image_url")
        if type(img) is str:
            if not img.strip():
                raise TaskError("context_editor_invalid_content", "image_url must be non-empty")
        elif type(img) is dict:
            if type(img.get("url")) is not str or not img["url"].strip():
                raise TaskError("context_editor_invalid_content", "image_url object requires a non-empty url string")
        else:
            raise TaskError("context_editor_invalid_content", "image_url block requires a url string or object")
    elif norm_type == "input_audio":
        if type(part.get("input_audio")) is not dict:
            raise TaskError("context_editor_invalid_content", "input_audio block requires an object payload")
    cleaned = dict(part)
    cleaned["type"] = norm_type
    return cleaned


def _validate_content_value(content: Any) -> str | list[dict[str, Any]]:
    if isinstance(content, str):
        if len(content) > MAX_TEXT_CONTENT_CHARS:
            raise TaskError("context_editor_invalid_content", "message content is too long")
        return content
    if isinstance(content, list):
        if len(content) > MAX_MULTIMODAL_PARTS:
            raise TaskError(
                "context_editor_invalid_content",
                f"multimodal content exceeds maximum {MAX_MULTIMODAL_PARTS} blocks",
            )
        validated_parts = [_validate_multimodal_part(part) for part in content]
        try:
            encoded_bytes = len(json.dumps(validated_parts, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
        except (TypeError, ValueError) as error:
            raise TaskError("context_editor_invalid_content", "multimodal content is not JSON serializable") from error
        if encoded_bytes > MAX_MULTIMODAL_CONTENT_BYTES:
            raise TaskError("context_editor_invalid_content", "multimodal content exceeds 200 KB size limit")
        return validated_parts
    raise TaskError("context_editor_invalid_content", "message content must be text or content parts list")


def _validate_message_payload(role: Any, content: Any) -> dict[str, Any]:
    if type(role) is not str or role.strip().lower() not in VALID_ROLES:
        raise TaskError("context_editor_invalid_role", "role must be one of user, assistant, system, tool")
    validated_content = _validate_content_value(content)
    return {"role": role.strip().lower(), "content": validated_content}


def _merge_multimodal_text_edit(existing_parts: list[Any], new_text: str) -> list[dict[str, Any]]:
    """Update only text block(s) inside a multimodal message while preserving all media blocks."""
    validated_text = _validate_content_value(new_text)
    assert isinstance(validated_text, str)
    updated: list[dict[str, Any]] = []
    replaced_text = False
    for part in existing_parts:
        if isinstance(part, dict):
            part_type = str(part.get("type") or "").strip().lower()
            if part_type == "text" or ("text" in part and not part_type):
                if not replaced_text:
                    if validated_text != "":
                        updated.append({**part, "type": "text", "text": validated_text})
                    replaced_text = True
                # Collapse any secondary text blocks into the first updated text block.
                continue
            updated.append(dict(part))
        elif isinstance(part, str):
            if not replaced_text:
                if validated_text != "":
                    updated.append({"type": "text", "text": validated_text})
                replaced_text = True
    if not replaced_text and validated_text != "":
        updated.insert(0, {"type": "text", "text": validated_text})
    return updated


def _require_expected_hash(doc: dict[str, Any], current_hash: str) -> None:
    """Enforce mandatory 64-char hex ``expected_hash`` optimistic lock on all writes & rollbacks."""
    raw = doc.get("expected_hash")
    if type(raw) is not str:
        raise TaskError(
            "context_editor_conflict",
            "expected_hash is required for write operations; refresh and try again",
        )
    candidate = raw.strip().lower()
    if not _HEX64_RE.fullmatch(candidate) or candidate != current_hash.lower():
        raise TaskError(
            "context_editor_conflict",
            "conversation history changed since last read; refresh and try again",
        )


async def _maybe_await(value: Any) -> Any:
    if inspect.isawaitable(value):
        return await value
    return value


@asynccontextmanager
async def acquire_session_lock(controller: Any, umo: str):
    """Safely acquire AstrBot's live ``session_lock_manager`` for ``umo`` with bounded fallbacks."""
    context = getattr(controller, "context", None)
    conv_mgr = getattr(context, "conversation_manager", None) if context is not None else None
    lock_mgr = (
        getattr(context, "session_lock_manager", None)
        or getattr(conv_mgr, "session_lock_manager", None)
    )
    if lock_mgr is None:
        try:
            from astrbot.core.utils.session_lock import session_lock_manager as live_lock_mgr

            lock_mgr = live_lock_mgr
        except Exception:
            lock_mgr = None

    if lock_mgr is not None:
        acquire_fn = getattr(lock_mgr, "acquire_lock", None)
        if callable(acquire_fn):
            cm = acquire_fn(umo)
            if hasattr(cm, "__aenter__") and hasattr(cm, "__aexit__"):
                async with cm:
                    yield
                return
            lock_obj = await _maybe_await(cm)
            if hasattr(lock_obj, "__aenter__") and hasattr(lock_obj, "__aexit__"):
                async with lock_obj:
                    yield
                return
        get_lock = getattr(lock_mgr, "get_lock", None)
        if callable(get_lock):
            lock_obj = await _maybe_await(get_lock(umo))
            if hasattr(lock_obj, "__aenter__") and hasattr(lock_obj, "__aexit__"):
                async with lock_obj:
                    yield
                return

    locks = getattr(controller, "_context_editor_fallback_locks", None)
    if not isinstance(locks, weakref.WeakValueDictionary):
        locks = weakref.WeakValueDictionary()
        try:
            setattr(controller, "_context_editor_fallback_locks", locks)
        except AttributeError:
            pass
    fallback = locks.get(umo)
    if fallback is None:
        fallback = asyncio.Lock()
        locks[umo] = fallback
    async with fallback:
        yield


class ContextSnapshotStore:
    """Bounded 30-snapshot-per-conversation rollback ring backed by SQLite."""

    def __init__(self, db_path: Path, *, max_snapshots: int = MAX_SNAPSHOTS_PER_CONVERSATION) -> None:
        self.db_path = Path(db_path)
        self.max_snapshots = max(1, int(max_snapshots))
        self._lock = threading.Lock()
        self._conn: sqlite3.Connection | None = None

    def _connection(self) -> sqlite3.Connection:
        if self._conn is not None:
            return self._conn
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(
            str(self.db_path),
            timeout=15.0,
            isolation_level=None,
            check_same_thread=False,
        )
        try:
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA synchronous=NORMAL")
            conn.execute(
                """CREATE TABLE IF NOT EXISTS context_editor_snapshots (
                    snapshot_id TEXT PRIMARY KEY,
                    umo TEXT NOT NULL,
                    conversation_id TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    operator TEXT NOT NULL DEFAULT '',
                    action TEXT NOT NULL DEFAULT 'edit',
                    note TEXT NOT NULL DEFAULT '',
                    message_count INTEGER NOT NULL DEFAULT 0,
                    history_hash TEXT NOT NULL DEFAULT '',
                    history_json TEXT NOT NULL
                )"""
            )
            conn.execute(
                """CREATE INDEX IF NOT EXISTS idx_ctx_snap_scope_time
                   ON context_editor_snapshots(umo, conversation_id, created_at DESC)"""
            )
            self._conn = conn
            return conn
        except Exception:
            conn.close()
            raise

    def close(self) -> None:
        with self._lock:
            if self._conn is not None:
                try:
                    self._conn.close()
                finally:
                    self._conn = None

    def save_snapshot(
        self,
        *,
        umo: str,
        conversation_id: str,
        messages: list[dict[str, Any]],
        created_at: str,
        operator: str = "",
        action: str = "edit",
        note: str = "",
    ) -> dict[str, Any]:
        """Persist one snapshot atomically and enforce the 30-snapshot cap per conversation."""
        snapshot_id = uuid4().hex[:16]
        encoded = serialize_history(messages)
        digest_hex = history_hash(messages)
        with self._lock:
            conn = self._connection()
            try:
                conn.execute("BEGIN IMMEDIATE")
                conn.execute(
                    """INSERT INTO context_editor_snapshots (
                        snapshot_id, umo, conversation_id, created_at, operator,
                        action, note, message_count, history_hash, history_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        snapshot_id,
                        umo,
                        conversation_id,
                        created_at,
                        operator[:128],
                        action[:32],
                        note[:256],
                        len(messages),
                        digest_hex,
                        encoded,
                    ),
                )
                conn.execute(
                    """DELETE FROM context_editor_snapshots
                       WHERE umo = ? AND conversation_id = ?
                         AND rowid NOT IN (
                             SELECT rowid FROM context_editor_snapshots
                             WHERE umo = ? AND conversation_id = ?
                             ORDER BY created_at DESC, rowid DESC
                             LIMIT ?
                         )""",
                    (umo, conversation_id, umo, conversation_id, self.max_snapshots),
                )
                conn.execute("COMMIT")
            except Exception:
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
                raise
        return {
            "snapshot_id": snapshot_id,
            "umo": umo,
            "conversation_id": conversation_id,
            "created_at": created_at,
            "operator": operator[:128],
            "action": action[:32],
            "note": note[:256],
            "message_count": len(messages),
            "history_hash": digest_hex,
            "history_hash_short": digest_hex[:12],
        }

    def list_snapshots(self, umo: str, conversation_id: str) -> list[dict[str, Any]]:
        """List up to ``max_snapshots`` newest-first metadata rows for one conversation."""
        with self._lock:
            conn = self._connection()
            rows = conn.execute(
                """SELECT snapshot_id, umo, conversation_id, created_at, operator,
                          action, note, message_count, history_hash
                   FROM context_editor_snapshots
                   WHERE umo = ? AND conversation_id = ?
                   ORDER BY created_at DESC, rowid DESC
                   LIMIT ?""",
                (umo, conversation_id, self.max_snapshots),
            ).fetchall()
        return [
            {
                "snapshot_id": row["snapshot_id"],
                "umo": row["umo"],
                "conversation_id": row["conversation_id"],
                "created_at": row["created_at"],
                "operator": row["operator"],
                "action": row["action"],
                "note": row["note"],
                "message_count": int(row["message_count"]),
                "history_hash": row["history_hash"],
                "history_hash_short": str(row["history_hash"])[:12],
            }
            for row in rows
        ]

    def load_snapshot(self, umo: str, conversation_id: str, snapshot_id: str) -> dict[str, Any] | None:
        """Load one full snapshot including its messages list."""
        with self._lock:
            conn = self._connection()
            row = conn.execute(
                """SELECT snapshot_id, umo, conversation_id, created_at, operator,
                          action, note, message_count, history_hash, history_json
                   FROM context_editor_snapshots
                   WHERE umo = ? AND conversation_id = ? AND snapshot_id = ?""",
                (umo, conversation_id, snapshot_id),
            ).fetchone()
        if row is None:
            return None
        messages = normalize_history_list(row["history_json"])
        return {
            "snapshot_id": row["snapshot_id"],
            "umo": row["umo"],
            "conversation_id": row["conversation_id"],
            "created_at": row["created_at"],
            "operator": row["operator"],
            "action": row["action"],
            "note": row["note"],
            "message_count": int(row["message_count"]),
            "history_hash": row["history_hash"],
            "messages": messages,
        }

    def counts_by_conversation(self) -> dict[tuple[str, str], int]:
        """Return snapshot count map keyed by ``(umo, conversation_id)``."""
        with self._lock:
            conn = self._connection()
            rows = conn.execute(
                """SELECT umo, conversation_id, COUNT(*) AS cnt
                   FROM context_editor_snapshots
                   GROUP BY umo, conversation_id"""
            ).fetchall()
        return {(row["umo"], row["conversation_id"]): int(row["cnt"]) for row in rows}


def snapshot_store_for(controller: Any) -> ContextSnapshotStore:
    """Resolve or lazily construct the controller's SQLite snapshot store."""
    existing = getattr(controller, "_context_snapshot_store", None)
    if isinstance(existing, ContextSnapshotStore):
        return existing
    data_root = getattr(controller, "data_root", None)
    if data_root is None:
        runtime = getattr(controller, "runtime", None)
        db_attr = getattr(runtime, "database_path", None) or getattr(runtime, "path", None)
        if db_attr is not None:
            data_root = Path(db_attr).parent
    if data_root is None:
        raise TaskError("context_snapshot_storage_unavailable", "plugin data directory is unavailable")
    store = ContextSnapshotStore(Path(data_root) / SNAPSHOT_DB_FILENAME)
    try:
        setattr(controller, "_context_snapshot_store", store)
    except AttributeError:
        pass
    return store


def _summarize_conversations_sync(raw_entries: list[tuple[str, Any]]) -> list[dict[str, Any]]:
    """Normalize conversation metadata & message counts off the asyncio event loop."""
    seen: dict[tuple[str, str], dict[str, Any]] = {}
    for fallback_umo, conv in raw_entries:
        if conv is None:
            continue
        cid = str(getattr(conv, "cid", "") or getattr(conv, "conversation_id", "") or "").strip()
        if not cid:
            continue
        conv_umo = str(
            getattr(conv, "user_id", "")
            or getattr(conv, "unified_msg_origin", "")
            or fallback_umo
            or ""
        ).strip()
        if not conv_umo:
            continue
        raw_hist = getattr(conv, "history", "[]")
        try:
            if isinstance(raw_hist, list):
                msg_count = len(raw_hist)
            else:
                msg_count = len(normalize_history_list(raw_hist))
        except TaskError:
            msg_count = 0
        seen[(conv_umo, cid)] = {
            "umo": conv_umo,
            "cid": cid,
            "title": str(getattr(conv, "title", "") or cid),
            "persona_id": str(getattr(conv, "persona_id", "") or ""),
            "message_count": msg_count,
            "updated_at": str(getattr(conv, "updated_at", "") or getattr(conv, "created_at", "") or ""),
        }
    return sorted(seen.values(), key=lambda row: (row["updated_at"], row["umo"], row["cid"]), reverse=True)


async def list_host_conversations(controller: Any) -> list[dict[str, Any]]:
    """Collect active and persisted AstrBot conversations from ``conversation_manager``."""
    context = getattr(controller, "context", None)
    conv_mgr = getattr(context, "conversation_manager", None) if context is not None else None
    if conv_mgr is None:
        return []

    raw_entries: list[tuple[str, Any]] = []
    get_convs = getattr(conv_mgr, "get_conversations", None)
    get_curr = getattr(conv_mgr, "get_curr_conversation_id", None)
    get_conv = getattr(conv_mgr, "get_conversation", None)

    if callable(get_convs):
        try:
            all_convs = await _maybe_await(get_convs())
            if isinstance(all_convs, list):
                for conv in all_convs:
                    raw_entries.append(("", conv))
        except (TypeError, Exception):
            pass

    session_map = getattr(conv_mgr, "session_conversations", None)
    umo_candidates: list[str] = []
    if isinstance(session_map, dict):
        umo_candidates.extend(str(k) for k in session_map.keys() if isinstance(k, str) and k)

    settings = getattr(controller, "settings", None)
    for target in getattr(settings, "all_targets", ()) or ():
        umo = getattr(target, "unified_msg_origin", None) or getattr(target, "umo", None)
        if isinstance(umo, str) and umo and umo not in umo_candidates:
            umo_candidates.append(umo)

    for umo in umo_candidates:
        convs = []
        if callable(get_convs):
            try:
                loaded = await _maybe_await(get_convs(umo))
                if isinstance(loaded, list):
                    convs = loaded
            except Exception:
                convs = []
        if not convs and callable(get_curr) and callable(get_conv):
            try:
                cid = await _maybe_await(get_curr(umo))
                if isinstance(cid, str) and cid:
                    conv = await _maybe_await(get_conv(umo, cid, create_if_not_exists=False))
                    if conv is not None:
                        convs = [conv]
            except TypeError:
                try:
                    cid = await _maybe_await(get_curr(umo))
                    if isinstance(cid, str) and cid:
                        conv = await _maybe_await(get_conv(umo, cid))
                        if conv is not None:
                            convs = [conv]
                except Exception:
                    pass
            except Exception:
                pass
        for conv in convs:
            raw_entries.append((umo, conv))

    return await asyncio.to_thread(_summarize_conversations_sync, raw_entries)


async def load_host_history(controller: Any, umo: str, cid: str = "") -> tuple[str, list[dict[str, Any]], Any]:
    """Read raw conversation history from AstrBot's ``conversation_manager``."""
    context = getattr(controller, "context", None)
    conv_mgr = getattr(context, "conversation_manager", None) if context is not None else None
    if conv_mgr is None:
        raise TaskError("conversation_manager_unavailable", "AstrBot conversation manager is unavailable")
    resolved_cid = cid.strip() if isinstance(cid, str) else ""
    if not resolved_cid:
        get_curr = getattr(conv_mgr, "get_curr_conversation_id", None)
        if callable(get_curr):
            found = await _maybe_await(get_curr(umo))
            if isinstance(found, str):
                resolved_cid = found.strip()
    if not resolved_cid:
        raise TaskError("conversation_not_found", "no active conversation found for this session")
    get_conv = getattr(conv_mgr, "get_conversation", None)
    if not callable(get_conv):
        raise TaskError("conversation_manager_unavailable", "conversation lookup is unavailable")
    try:
        conv = await _maybe_await(get_conv(umo, resolved_cid, create_if_not_exists=False))
    except TypeError:
        conv = await _maybe_await(get_conv(umo, resolved_cid))
    if conv is None:
        raise TaskError("conversation_not_found", "selected conversation does not exist")
    messages = await asyncio.to_thread(normalize_history_list, getattr(conv, "history", "[]"))
    return resolved_cid, messages, conv


async def persist_host_history(controller: Any, umo: str, cid: str, messages: list[dict[str, Any]], conv: Any) -> None:
    """Persist updated messages back to AstrBot's ``conversation_manager``."""
    context = getattr(controller, "context", None)
    conv_mgr = getattr(context, "conversation_manager", None) if context is not None else None
    if conv_mgr is None:
        raise TaskError("conversation_manager_unavailable", "AstrBot conversation manager is unavailable")
    encoded = await asyncio.to_thread(serialize_history, messages)
    history_list = [dict(item) for item in messages]
    updater = getattr(conv_mgr, "update_conversation", None)
    if callable(updater):
        try:
            sig = inspect.signature(updater)
            if "history" in sig.parameters:
                await _maybe_await(updater(umo, cid, history=history_list))
                return
            if len(sig.parameters) >= 3:
                await _maybe_await(updater(umo, cid, history_list))
                return
        except TypeError:
            await _maybe_await(updater(umo, cid, history=history_list))
            return
    if conv is not None and hasattr(conv, "history"):
        conv.history = history_list if isinstance(conv.history, list) else encoded
        return
    raise TaskError("conversation_update_unavailable", "conversation manager does not support updating history")


class ContextEditorWebAPI:
    """Authenticated Dashboard Web API for visual conversation history CRUD & rollback."""

    def __init__(self, controller: Any) -> None:
        self.controller = controller

    def routes(self):
        return [
            (PREFIX + "/conversations", self.conversations, ["GET"], "List conversations for context editor"),
            (PREFIX + "/history", self.history, ["GET"], "Inspect and search conversation messages"),
            (PREFIX + "/edit", self.edit_message, ["POST"], "Edit one conversation message with snapshot backup"),
            (PREFIX + "/insert", self.insert_message, ["POST"], "Insert one conversation message with snapshot backup"),
            (PREFIX + "/delete", self.delete_messages, ["POST"], "Delete conversation message(s) with snapshot backup"),
            (PREFIX + "/snapshots", self.snapshots, ["GET"], "List up to 30 rollback snapshots for a conversation"),
            (PREFIX + "/rollback", self.rollback, ["POST"], "Rollback conversation history to a saved snapshot"),
        ]

    def _require_operator_sync(self, username: Any) -> str:
        require_controller_management_operator(self.controller, username)
        if getattr(self.controller, "_terminated", False):
            raise TaskError("staging_host_terminated", "plugin is stopped")
        return str(username or "").strip()

    async def _require_operator(self) -> str:
        username = current_request_username(request)
        return await asyncio.to_thread(self._require_operator_sync, username)

    async def _parse_body(self) -> dict[str, Any]:
        raw = await request.body()
        if len(raw) > MAX_REQUEST_BYTES:
            raise ValueError("request too large")
        doc = _strict_json_loads(raw) if raw and raw.strip() else {}
        if type(doc) is not dict:
            raise ValueError("JSON object required")
        return doc

    def _format_messages(
        self,
        messages: list[dict[str, Any]],
        *,
        query_text: str = "",
        role_filter: str = "",
        offset: int = 0,
        limit: int = 100,
    ) -> tuple[list[dict[str, Any]], int]:
        needle = query_text.strip().casefold()
        role_norm = role_filter.strip().lower()
        matched: list[dict[str, Any]] = []
        for idx, msg in enumerate(messages):
            role = str(msg.get("role") or "user").strip().lower()
            if role_norm and role_norm != "all" and role != role_norm:
                continue
            text = extract_message_text(msg)
            if needle and needle not in text.casefold() and needle not in role:
                continue
            editable_text, media_types = extract_editable_text(msg)
            matched.append({
                "index": idx,
                "role": role,
                "content": text,
                "editable_text": editable_text,
                "raw_content_is_list": isinstance(msg.get("content"), list),
                "media_part_types": media_types,
                "chars": len(text),
                "timestamp": str(msg.get("timestamp") or msg.get("created_at") or ""),
            })
        total_matched = len(matched)
        sliced = matched[max(0, offset): max(0, offset) + max(1, min(limit, 500))]
        return sliced, total_matched

    async def conversations(self):
        try:
            await self._require_operator()
            items = await list_host_conversations(self.controller)
            try:
                counts = await asyncio.to_thread(snapshot_store_for(self.controller).counts_by_conversation)
            except TaskError:
                counts = {}
            for item in items:
                item["snapshot_count"] = counts.get((item["umo"], item["cid"]), 0)
            return {"status": "ok", "data": {"conversations": items, "max_snapshots": MAX_SNAPSHOTS_PER_CONVERSATION}}
        except TaskError as error:
            return _outcome_response(Outcome.failed(error.code, str(error)))

    async def history(self):
        try:
            await self._require_operator()
            q = request.query
            umo = str(q.get("umo") or "").strip()
            cid = str(q.get("cid") or "").strip()
            if not umo:
                raise TaskError("context_editor_umo_required", "select a conversation session first")
            search = str(q.get("q") or "")
            role_filter = str(q.get("role") or "")
            offset = int(q.get("offset") or 0)
            limit = int(q.get("limit") or 100)
            resolved_cid, messages, conv = await load_host_history(self.controller, umo, cid)
            filtered, matched_total = await asyncio.to_thread(
                self._format_messages,
                messages,
                query_text=search,
                role_filter=role_filter,
                offset=offset,
                limit=limit,
            )
            snaps = await asyncio.to_thread(
                snapshot_store_for(self.controller).list_snapshots, umo, resolved_cid,
            )
            digest_hex = await asyncio.to_thread(history_hash, messages)
            return {
                "status": "ok",
                "data": {
                    "umo": umo,
                    "cid": resolved_cid,
                    "title": str(getattr(conv, "title", "") or resolved_cid),
                    "total_messages": len(messages),
                    "matched_messages": matched_total,
                    "offset": max(0, offset),
                    "limit": max(1, min(limit, 500)),
                    "history_hash": digest_hex,
                    "history_hash_short": digest_hex[:12],
                    "messages": filtered,
                    "snapshots": snaps,
                    "max_snapshots": MAX_SNAPSHOTS_PER_CONVERSATION,
                },
            }
        except TaskError as error:
            return _outcome_response(Outcome.failed(error.code, str(error)))
        except (ValueError, TypeError):
            return _outcome_response(Outcome.failed("context_editor_request_invalid", "invalid query parameters"))

    async def _mutate(self, *, action: str, mutator):
        try:
            operator = await self._require_operator()
            doc = await self._parse_body()
            umo = str(doc.get("umo") or "").strip()
            cid = str(doc.get("cid") or "").strip()
            if not umo:
                raise TaskError("context_editor_umo_required", "umo is required")

            async with acquire_session_lock(self.controller, umo):
                resolved_cid, messages, conv = await load_host_history(self.controller, umo, cid)
                current_hash = await asyncio.to_thread(history_hash, messages)
                _require_expected_hash(doc, current_hash)

                next_messages, note = mutator(doc, list(messages))
                await asyncio.to_thread(serialize_history, next_messages)

                store = snapshot_store_for(self.controller)
                snapshot = await asyncio.to_thread(
                    store.save_snapshot,
                    umo=umo,
                    conversation_id=resolved_cid,
                    messages=messages,
                    created_at=_utc_now_iso(self.controller),
                    operator=operator,
                    action=action,
                    note=note,
                )
                await persist_host_history(self.controller, umo, resolved_cid, next_messages, conv)
                snaps = await asyncio.to_thread(store.list_snapshots, umo, resolved_cid)
                new_hash = await asyncio.to_thread(history_hash, next_messages)
                return {
                    "status": "ok",
                    "data": {
                        "umo": umo,
                        "cid": resolved_cid,
                        "action": action,
                        "total_messages": len(next_messages),
                        "history_hash": new_hash,
                        "history_hash_short": new_hash[:12],
                        "saved_snapshot": snapshot,
                        "snapshots": snaps,
                        "max_snapshots": MAX_SNAPSHOTS_PER_CONVERSATION,
                    },
                }
        except TaskError as error:
            return _outcome_response(Outcome.failed(error.code, str(error)))
        except (ValueError, TypeError, UnicodeError, KeyError):
            return _outcome_response(Outcome.failed("context_editor_request_invalid", "invalid context edit request"))

    async def edit_message(self):
        def mutate(doc: dict[str, Any], messages: list[dict[str, Any]]):
            idx = doc.get("index")
            if type(idx) is not int or not (0 <= idx < len(messages)):
                raise TaskError("context_editor_index_out_of_range", "message index out of range")
            existing = messages[idx]
            role = doc.get("role", existing.get("role", "user"))
            content = doc.get("content")
            preserve_multimodal = doc.get("preserve_multimodal", True) is not False
            existing_content = existing.get("content")

            if isinstance(existing_content, list) and isinstance(content, str) and preserve_multimodal:
                validated_role = _validate_message_payload(role, content)["role"]
                merged_parts = _merge_multimodal_text_edit(existing_content, content)
                validated_content = _validate_content_value(merged_parts)
                updated = dict(existing)
                updated["role"] = validated_role
                updated["content"] = validated_content
                messages[idx] = updated
                return messages, f"编辑第 {idx + 1} 条消息 ({validated_role} · 保留媒体块)"

            validated = _validate_message_payload(role, content)
            updated = dict(existing)
            updated["role"] = validated["role"]
            updated["content"] = validated["content"]
            messages[idx] = updated
            return messages, f"编辑第 {idx + 1} 条消息 ({validated['role']})"

        return await self._mutate(action="edit", mutator=mutate)

    async def insert_message(self):
        def mutate(doc: dict[str, Any], messages: list[dict[str, Any]]):
            validated = _validate_message_payload(doc.get("role", "user"), doc.get("content", ""))
            raw_index = doc.get("index")
            if raw_index is None:
                idx = len(messages)
            elif type(raw_index) is int and 0 <= raw_index <= len(messages):
                idx = raw_index
            else:
                raise TaskError("context_editor_index_out_of_range", "insert index out of range")
            messages.insert(idx, validated)
            return messages, f"在第 {idx + 1} 位插入 {validated['role']} 消息"

        return await self._mutate(action="insert", mutator=mutate)

    async def delete_messages(self):
        def mutate(doc: dict[str, Any], messages: list[dict[str, Any]]):
            indices = doc.get("indices")
            if indices is None and "index" in doc:
                indices = [doc["index"]]
            if not isinstance(indices, list) or not indices:
                raise TaskError("context_editor_index_out_of_range", "select at least one message index to delete")
            unique_indices = sorted(set(indices))
            if any(type(i) is not int or not (0 <= i < len(messages)) for i in unique_indices):
                raise TaskError("context_editor_index_out_of_range", "message index out of range")
            for idx in reversed(unique_indices):
                messages.pop(idx)
            return messages, f"删除 {len(unique_indices)} 条消息"

        return await self._mutate(action="delete", mutator=mutate)

    async def snapshots(self):
        try:
            await self._require_operator()
            q = request.query
            umo = str(q.get("umo") or "").strip()
            cid = str(q.get("cid") or "").strip()
            if not umo:
                raise TaskError("context_editor_umo_required", "umo is required")
            if not cid:
                cid, _, _ = await load_host_history(self.controller, umo, "")
            items = await asyncio.to_thread(snapshot_store_for(self.controller).list_snapshots, umo, cid)
            return {
                "status": "ok",
                "data": {
                    "umo": umo,
                    "cid": cid,
                    "snapshots": items,
                    "max_snapshots": MAX_SNAPSHOTS_PER_CONVERSATION,
                },
            }
        except TaskError as error:
            return _outcome_response(Outcome.failed(error.code, str(error)))

    async def rollback(self):
        try:
            operator = await self._require_operator()
            doc = await self._parse_body()
            umo = str(doc.get("umo") or "").strip()
            cid = str(doc.get("cid") or "").strip()
            snapshot_id = str(doc.get("snapshot_id") or "").strip()
            if not umo or not snapshot_id:
                raise TaskError("context_editor_request_invalid", "umo and snapshot_id are required")

            async with acquire_session_lock(self.controller, umo):
                resolved_cid, current_messages, conv = await load_host_history(self.controller, umo, cid)
                current_hash = await asyncio.to_thread(history_hash, current_messages)
                _require_expected_hash(doc, current_hash)

                store = snapshot_store_for(self.controller)
                target_snap = await asyncio.to_thread(store.load_snapshot, umo, resolved_cid, snapshot_id)
                if target_snap is None:
                    raise TaskError("context_snapshot_not_found", "requested snapshot does not exist")

                # Preserve pre-rollback state so even a rollback can be undone.
                backup_snap = await asyncio.to_thread(
                    store.save_snapshot,
                    umo=umo,
                    conversation_id=resolved_cid,
                    messages=current_messages,
                    created_at=_utc_now_iso(self.controller),
                    operator=operator,
                    action="pre_rollback",
                    note=f"回滚至快照 {snapshot_id[:8]} 前自动备份",
                )
                restored = target_snap["messages"]
                await persist_host_history(self.controller, umo, resolved_cid, restored, conv)
                snaps = await asyncio.to_thread(store.list_snapshots, umo, resolved_cid)
                new_hash = await asyncio.to_thread(history_hash, restored)
                return {
                    "status": "ok",
                    "data": {
                        "umo": umo,
                        "cid": resolved_cid,
                        "rolled_back_to": snapshot_id,
                        "pre_rollback_snapshot": backup_snap,
                        "total_messages": len(restored),
                        "history_hash": new_hash,
                        "history_hash_short": new_hash[:12],
                        "snapshots": snaps,
                        "max_snapshots": MAX_SNAPSHOTS_PER_CONVERSATION,
                    },
                }
        except TaskError as error:
            return _outcome_response(Outcome.failed(error.code, str(error)))
        except (ValueError, TypeError, UnicodeError, KeyError):
            return _outcome_response(Outcome.failed("context_editor_request_invalid", "invalid rollback request"))
