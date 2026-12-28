"""Capture native image references in background or on an explicit tool need."""

import asyncio
import base64
import binascii
from collections import OrderedDict
from collections.abc import Callable, Mapping, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field, replace
import hashlib
import io
import json
import logging
import math
import os
from pathlib import Path
import re
import sqlite3
import tempfile
import threading
from typing import Any
from urllib.parse import unquote, urlparse
from uuid import uuid4

from astrbot.core.message.components import Image, Plain, Reply
from astrbot.core.utils.quoted_message.chain_parser import OneBotPayloadParser
from astrbot.core.utils.quoted_message.image_resolver import ImageResolver
from astrbot.core.utils.quoted_message.onebot_client import OneBotClient

from companion_v2.adapters.astrbot.history import fetch_onebot_history_record, parse_signed_int
from companion_v2.adapters.astrbot.native import NativeImageLocator, event_account_id, event_platform_name
from companion_v2.adapters.astrbot.quotes import (
    align_raw_image_segments,
    image_locator,
    is_qq_sticker_segment,
)
from companion_v2.conversation.media.generated import IMAGE_ACTIONS
from companion_v2.conversation.media.models import (
    CapturedImage,
    ImageConversationEvent,
    MAX_IMAGE_BYTES,
    MAX_INPUT_IMAGES,
)
from companion_v2.conversation.native_tool_sources import native_input_images
from companion_v2.execution.models import TaskContext, TaskError, digest, encode, require
from companion_v2.foundation.refs import ScopeKind, SourceRef, VersionRef
from companion_v2.sources.governance import bind
from companion_v2.sources.models import GovernanceState, SourceRecord

from .media import inspect_image, load_native_image, public_url
from .core_reply_followup_guard import (
    record_followup_quoted_image_hashes,
    record_followup_quoted_message_ids,
)


logger = logging.getLogger(__name__)
QUOTED_IMAGE_OWNER = "conversation.native_quoted_attachments"
_BARE_MD5_IMAGE_RE = re.compile(
    r"^\{?([0-9a-fA-F]{8})-?([0-9a-fA-F]{4})-?([0-9a-fA-F]{4})-?([0-9a-fA-F]{4})-?([0-9a-fA-F]{12})\}?"
    r"(?:\.[a-zA-Z0-9]{1,8})?$"
)
_MIME_EXTENSIONS = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/webp": ".webp",
    "image/gif": ".gif",
}
_IMAGE_FILE_EXTENSIONS = frozenset({
    ".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".apng",
})
_PLACEHOLDER_IMAGE_TEXTS = frozenset({
    "[图片]", "[image]", "[动画表情]", "[表情]", "[sticker]", "[商城表情]", "[超级表情]",
})
_CQ_SEGMENT_RE = re.compile(r"\[CQ:(image|mface),([^\]]+)\]", re.IGNORECASE)
_LOCAL_MD5_SEARCH_LIMIT = 32
_REACTION_DELIVERY_SEARCH_LIMIT = 64
_REACTION_CATALOG_SCAN_LIMIT = 512
_REACTION_MD5_CACHE_MAX = 2048
_REACTION_MD5_CACHE_LOCK = threading.RLock()
_REACTION_MD5_CACHE: OrderedDict[tuple[str, int], str] = OrderedDict()

# Tier 4: Bounded per-session outbound bot image ring cache (covers external
# plugins such as nai_image / pic_toolbox, stickers, and proactive/core sends).
_BOT_OUTBOUND_IMAGE_SESSIONS_MAX = 256
_BOT_OUTBOUND_IMAGES_PER_SESSION = 32
_BOT_OUTBOUND_IMAGE_GLOBAL_BYTES_MAX = 48 * 1024 * 1024
_BOT_OUTBOUND_IMAGE_LOCK = threading.RLock()


@dataclass(frozen=True, slots=True)
class _OutboundCachedImage:
    md5: str
    mime_type: str
    content: bytes | None = field(repr=False)
    local_path: str | None = None


_BOT_OUTBOUND_IMAGE_CACHE: OrderedDict[str, OrderedDict[str, _OutboundCachedImage]] = OrderedDict()
_BOT_OUTBOUND_IMAGE_UMO_INDEX: OrderedDict[str, set[str]] = OrderedDict()
_BOT_OUTBOUND_IMAGE_TOTAL_BYTES = 0


@dataclass(frozen=True)
class _LocalRecoveredImage:
    position: int
    image: CapturedImage


@dataclass(frozen=True)
class _OneBotRawImageSegment:
    kind: str  # "image" | "mface" | "file"
    url: str = ""
    file_ref: str = ""
    file_id: str = ""
    base64_data: str = ""
    md5: str | None = None
    is_sticker: bool = False


@dataclass(frozen=True)
class _PendingQuotedImage:
    slot_index: int
    component: Any
    effective_ref: str
    expired_http_url: str
    bare_md5: str | None
    file_ref: str


def extract_bare_image_md5(value) -> str | None:
    """Extract a 32-char lowercase hex MD5 from a bare OneBot image filename.

    Strictly rejects paths, URLs, and arbitrary strings so only unresolved
    protocol filenames (e.g. ``fb3f...d1.png`` or ``{UUID}.jpg``) qualify.
    """
    if type(value) is not str:
        return None
    stripped = value.strip()
    if not stripped or "/" in stripped or "\\" in stripped or ":" in stripped:
        return None
    match = _BARE_MD5_IMAGE_RE.fullmatch(stripped)
    if match is None:
        return None
    return "".join(match.groups()).lower()


def _find_native_generated_image_by_md5(application, context, target_md5: str, at):
    runtime = getattr(application, "runtime", None)
    messages = getattr(application, "messages", None)
    external = getattr(getattr(application, "tools", None), "external", None)
    if runtime is None or messages is None or external is None:
        return None
    from companion_v2.conversation.external_tools import _SourceAccess
    from companion_v2.conversation.messages import source_from_document
    from companion_v2.conversation.native_tool_media import read_native_images
    from companion_v2.conversation.native_tool_results import PREFIX, PREFIX_END, operation_row

    actions = tuple(sorted(IMAGE_ACTIONS))
    try:
        rows = runtime.read_all(
            """SELECT json_extract(m.value, '$.invocation_id') AS invocation_id
               FROM runtime_metadata m
               JOIN execution_tasks t ON t.task_id = json_extract(m.value, '$.task_id')
               WHERE m.key >= ? AND m.key < ?
                 AND json_extract(m.value, '$.origin_key') = ?
                 AND json_extract(m.value, '$.action') IN (?,?,?)
                 AND json_extract(m.value, '$.state') = 'succeeded'
                 AND t.state = 'succeeded'
               ORDER BY t.created_at DESC, invocation_id DESC
               LIMIT ?""",
            (PREFIX, PREFIX_END, context.key, *actions, _LOCAL_MD5_SEARCH_LIMIT),
        )
    except Exception:
        return None
    for selected in rows:
        invocation_id = selected["invocation_id"]
        if not isinstance(invocation_id, str) or not invocation_id:
            continue
        try:
            row = operation_row(runtime, invocation_id)
            if (row is None or row.get("origin_key") != context.key
                    or row.get("state") != "succeeded"
                    or row.get("action") not in IMAGE_ACTIONS
                    or not row.get("images") or not row.get("result_source_json")):
                continue
            provider = external.providers.get(row["action"])
            if provider is None:
                continue
            parent = source_from_document(json.loads(row["result_source_json"]))
            if parent.scope != context.scope:
                continue
            capability = provider.descriptor.binding.capability
            authorizer = _SourceAccess(external, provider.descriptor, context)
            parent_source = require(messages.sources.read(
                parent, resolved=context.actor, capability=capability,
                observed_at=at, authorizer=authorizer))
            if (parent_source.state is not GovernanceState.ACTIVE
                    or parent_source.audience != context.audience
                    or digest(parent_source) != row.get("result_hash")):
                continue
            captured_images = read_native_images(
                messages, context, parent, row["action"], row["images"],
                capability=capability, authorizer=authorizer, at=at)
            for captured in captured_images:
                if hashlib.md5(captured.content).hexdigest().lower() == target_md5:
                    return captured
        except Exception:
            continue
    return None


def _find_batch_generated_image_by_md5(application, context, target_md5: str, at):
    runtime = getattr(application, "runtime", None)
    messages = getattr(application, "messages", None)
    generated_images = getattr(messages, "generated_images", None)
    if runtime is None or generated_images is None:
        return None
    import base64

    actions = tuple(sorted(IMAGE_ACTIONS))
    try:
        rows = runtime.read_all(
            """SELECT i.*
               FROM extension_tool_invocations i
               JOIN conversation_batches b ON b.batch_id = i.batch_id
               WHERE b.origin_key = ? AND b.state = 'ready'
                 AND i.action IN (?,?,?) AND i.state = 'succeeded'
               ORDER BY i.created_at DESC, i.invocation_id DESC
               LIMIT ?""",
            (context.key, *actions, _LOCAL_MD5_SEARCH_LIMIT),
        )
    except Exception:
        return None
    for row in rows:
        try:
            if generated_images.rejected(row) is not None:
                continue
            batch_images = generated_images.read_batch(row["batch_id"], context, at)
            parent = generated_images.reference(row, context)
            for item in batch_images:
                if (item.parent.source_id != parent.source_id
                        or item.source.scope != context.scope
                        or item.parent.scope != context.scope):
                    continue
                raw = base64.b64decode(item.data_base64, validate=True)
                if hashlib.md5(raw).hexdigest().lower() == target_md5:
                    return CapturedImage(item.descriptor, raw)
        except Exception:
            continue
    return None


def find_session_generated_image_by_md5(application, context, target_md5: str) -> CapturedImage | None:
    """Find a governed generated image in the exact same context/scope/audience by MD5."""
    if application is None or not isinstance(context, TaskContext):
        return None
    if not isinstance(target_md5, str) or len(target_md5) != 32:
        return None
    normalized = target_md5.lower()
    tasks = getattr(application, "tasks", None)
    at = tasks.now() if tasks is not None and callable(getattr(tasks, "now", None)) else None
    if at is None:
        return None
    matched = _find_native_generated_image_by_md5(application, context, normalized, at)
    if matched is not None:
        return matched
    return _find_batch_generated_image_by_md5(application, context, normalized, at)


def _sniff_image_mime(raw: bytes) -> str | None:
    """Fast header-only MIME check for outbound send hot paths (zero PIL overhead)."""
    if not isinstance(raw, (bytes, bytearray)) or len(raw) < 12:
        return None
    if raw[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if raw[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if raw[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return "image/webp"
    return None


def _file_uri_to_local_path(value: str) -> str | None:
    if not isinstance(value, str):
        return None
    stripped = value.strip()
    if not stripped.lower().startswith("file://"):
        return None
    try:
        parsed = urlparse(stripped)
        raw_path = unquote(parsed.path or "")
        if parsed.netloc and parsed.netloc.lower() != "localhost":
            raw_path = f"//{parsed.netloc}{raw_path}"
        elif re.match(r"^/[A-Za-z]:/", raw_path):
            raw_path = raw_path[1:]
        return raw_path or None
    except Exception:
        return None


def _existing_local_file_path(value: Any) -> Path | None:
    if type(value) is not str:
        return None
    stripped = value.strip()
    if not stripped or stripped.startswith(("http://", "https://", "base64://", "data:")):
        return None
    if stripped.lower().startswith("file://"):
        stripped = _file_uri_to_local_path(stripped) or ""
        if not stripped:
            return None
    try:
        candidate = Path(stripped)
        if candidate.is_file():
            return candidate
    except (OSError, ValueError):
        return None
    return None


def _apply_path_mappings(ref: str, mappings: Sequence[str]) -> str:
    """Apply AstrBot ``platform_settings.path_mapping`` rules to a container/remote local path."""
    if not isinstance(ref, str) or not ref.strip() or not mappings:
        return ref
    raw = ref.strip()
    if raw.startswith(("http://", "https://", "base64://", "data:")):
        return raw
    current = _file_uri_to_local_path(raw) if raw.lower().startswith("file://") else raw
    if not current:
        return raw
    for mapping in mappings:
        if not isinstance(mapping, str) or not mapping.strip():
            continue
        item = mapping.strip()
        drive_source = re.fullmatch(r"([A-Za-z]:[^:]+):(.+)", item)
        drive_target = re.fullmatch(r"(.+):([A-Za-z]:.+)", item)
        if drive_source:
            from_, to_ = drive_source.groups()
        elif drive_target:
            from_, to_ = drive_target.groups()
        else:
            from_, sep, to_ = item.partition(":")
            if not sep:
                continue
        from_ = from_.rstrip("/\\")
        to_ = to_.rstrip("/\\")
        if not from_ or not to_:
            continue
        if (current == from_
                or current.startswith(from_ + "/")
                or current.startswith(from_ + "\\")):
            current = to_ + current[len(from_):]
    return current


def _read_host_path_mappings(event: Any, native_context: Any = None) -> tuple[str, ...]:
    """Read ``platform_settings.path_mapping`` from AstrBot config without hard coupling."""
    contexts: list[Any] = []
    if native_context is not None:
        contexts.append(native_context)
    getter = getattr(event, "get_extra", None)
    if callable(getter):
        try:
            from .core_reply import CORE_REPLY_CONTEXT_EXTRA
            state = getter(CORE_REPLY_CONTEXT_EXTRA)
            if isinstance(state, Mapping) and state.get("astrbot_context") is not None:
                ctx = state.get("astrbot_context")
                if ctx not in contexts:
                    contexts.append(ctx)
        except Exception:
            pass
    umo = str(getattr(event, "unified_msg_origin", "") or "").strip() or None
    for ctx in contexts:
        cfg = None
        get_config = getattr(ctx, "get_config", None)
        if callable(get_config):
            try:
                cfg = get_config(umo=umo) if umo else get_config()
            except TypeError:
                try:
                    cfg = get_config()
                except Exception:
                    cfg = None
            except Exception:
                cfg = None
        if not isinstance(cfg, Mapping):
            acm = getattr(ctx, "astrbot_config_mgr", None)
            if acm is not None:
                cfg = getattr(acm, "default_conf", None)
        if not isinstance(cfg, Mapping):
            cfg = getattr(ctx, "astrbot_config", None)
        if isinstance(cfg, Mapping):
            ps = cfg.get("platform_settings")
            if isinstance(ps, Mapping):
                raw_mappings = ps.get("path_mapping")
                if isinstance(raw_mappings, (list, tuple)):
                    cleaned = tuple(str(m).strip() for m in raw_mappings if isinstance(m, str) and m.strip())
                    if cleaned:
                        return cleaned
    return ()


def _load_local_image_bytes(path: Path) -> CapturedImage | None:
    """Read and validate a local image file by real magic bytes (accepts extensionless cache files)."""
    try:
        if not path.is_file():
            return None
        size = path.stat().st_size
        if size <= 0 or size > MAX_IMAGE_BYTES:
            return None
        with path.open("rb") as stream:
            raw = stream.read(MAX_IMAGE_BYTES + 1)
        if not raw or len(raw) > MAX_IMAGE_BYTES:
            return None
        return inspect_image(raw, 0)
    except Exception:
        return None


def _decode_base64_image_bytes(value: str) -> CapturedImage | None:
    """Decode ``base64://``, ``data:image/...;base64,``, or raw base64 into a verified image."""
    if not isinstance(value, str):
        return None
    stripped = value.strip()
    if not stripped:
        return None
    payload = stripped
    lowered = stripped.lower()
    if lowered.startswith("base64://"):
        payload = stripped[len("base64://"):].strip()
    elif lowered.startswith("data:image/"):
        comma = stripped.find(",")
        if comma <= 0 or ";base64" not in lowered[:comma]:
            return None
        payload = stripped[comma + 1:].strip()
    max_b64_len = (MAX_IMAGE_BYTES + 2) // 3 * 4 + 256
    if not payload or len(payload) > max_b64_len:
        return None
    try:
        raw = base64.b64decode(payload, validate=False)
    except (binascii.Error, ValueError):
        return None
    if not raw or len(raw) > MAX_IMAGE_BYTES:
        return None
    try:
        return inspect_image(raw, 0)
    except Exception:
        return None


# ---------------------------------------------------------------------------
# Tier 4: Bounded per-session outbound bot image LRU cache
# ---------------------------------------------------------------------------

def _outbound_scope_key_from_target(target: Any, installation_id: str | None) -> str | None:
    if target is None or not isinstance(installation_id, str) or not installation_id.strip():
        return None
    platform_id = str(getattr(target, "platform_id", "") or "").strip()
    bot_id = str(getattr(target, "bot_id", "") or "").strip()
    account_id = str(getattr(target, "account_id", "") or "").strip()
    group_id = str(getattr(target, "group_id", "") or "").strip()
    participant_id = str(getattr(target, "participant_id", "") or "").strip()
    if group_id:
        kind_val, native_scope = "group", group_id
    elif participant_id:
        kind_val, native_scope = "private", participant_id
    else:
        return None
    if not all((platform_id, bot_id, account_id, native_scope)):
        return None
    return "|".join((installation_id.strip(), platform_id, bot_id, account_id, kind_val, native_scope))


def _resolve_outbound_scope_key(
    event: Any = None,
    *,
    state: Mapping[str, Any] | None = None,
    scope: Any = None,
    target: Any = None,
    installation_id: str | None = None,
) -> tuple[str | None, str]:
    from .core_reply import CORE_REPLY_CONTEXT_EXTRA, core_reply_recall_scope_key

    umo = str(getattr(event, "unified_msg_origin", "") or "").strip() if event is not None else ""
    if scope is not None:
        key = core_reply_recall_scope_key(scope)
        if key:
            return key, umo
    if state is None and event is not None:
        getter = getattr(event, "get_extra", None)
        if callable(getter):
            try:
                extra = getter(CORE_REPLY_CONTEXT_EXTRA)
                if isinstance(extra, Mapping):
                    state = extra
            except Exception:
                state = None
    if isinstance(state, Mapping):
        prepared = state.get("prepared")
        if isinstance(prepared, Mapping):
            ctx = prepared.get("context")
            key = core_reply_recall_scope_key(getattr(ctx, "scope", None)) or core_reply_recall_scope_key(prepared.get("scope_key"))
            if key:
                return key, umo
    if target is not None:
        key = _outbound_scope_key_from_target(target, installation_id)
        if key:
            return key, umo
    if umo:
        return f"umo:{umo}", umo
    return None, ""


def _extract_outbound_component_bytes(component: Any) -> tuple[bytes, str, str | None] | None:
    """Snapshot an outbound Image/_OneBotEmojiImage component with zero network I/O."""
    cls_name = type(component).__name__
    ctype_name = getattr(getattr(component, "type", None), "name", None)
    if not (isinstance(component, Image) or ctype_name == "Image" or cls_name in ("Image", "_OneBotEmojiImage")):
        return None
    raw: bytes | None = None
    local_path: str | None = None
    for attr in ("file", "url", "path"):
        val = getattr(component, attr, None)
        if not isinstance(val, str):
            continue
        stripped = val.strip()
        if not stripped:
            continue
        lowered = stripped.lower()
        if lowered.startswith("base64://"):
            payload = stripped[len("base64://"):].strip()
            if payload and len(payload) <= (MAX_IMAGE_BYTES + 2) // 3 * 4 + 256:
                try:
                    raw = base64.b64decode(payload, validate=False)
                except (binascii.Error, ValueError):
                    raw = None
            if raw:
                break
        elif lowered.startswith("data:image/"):
            comma = stripped.find(",")
            if comma > 0 and ";base64" in lowered[:comma]:
                payload = stripped[comma + 1:].strip()
                if payload and len(payload) <= (MAX_IMAGE_BYTES + 2) // 3 * 4 + 256:
                    try:
                        raw = base64.b64decode(payload, validate=False)
                    except (binascii.Error, ValueError):
                        raw = None
            if raw:
                break
        elif not lowered.startswith(("http://", "https://")):
            local = _existing_local_file_path(stripped)
            if local is not None:
                try:
                    size = local.stat().st_size
                    if 0 < size <= MAX_IMAGE_BYTES:
                        raw = local.read_bytes()
                        local_path = str(local)
                        break
                except OSError:
                    continue
    if not raw or len(raw) > MAX_IMAGE_BYTES:
        return None
    mime = _sniff_image_mime(raw)
    if mime is None:
        return None
    return raw, mime, local_path


def _evict_outbound_cache_unlocked() -> None:
    global _BOT_OUTBOUND_IMAGE_TOTAL_BYTES
    while len(_BOT_OUTBOUND_IMAGE_CACHE) > _BOT_OUTBOUND_IMAGE_SESSIONS_MAX:
        old_key, old_bucket = _BOT_OUTBOUND_IMAGE_CACHE.popitem(last=False)
        for item in old_bucket.values():
            if item.content is not None:
                _BOT_OUTBOUND_IMAGE_TOTAL_BYTES = max(0, _BOT_OUTBOUND_IMAGE_TOTAL_BYTES - len(item.content))
        for umo_keys in list(_BOT_OUTBOUND_IMAGE_UMO_INDEX.values()):
            umo_keys.discard(old_key)
    while _BOT_OUTBOUND_IMAGE_TOTAL_BYTES > _BOT_OUTBOUND_IMAGE_GLOBAL_BYTES_MAX and _BOT_OUTBOUND_IMAGE_CACHE:
        oldest_key, oldest_bucket = next(iter(_BOT_OUTBOUND_IMAGE_CACHE.items()))
        if not oldest_bucket:
            _BOT_OUTBOUND_IMAGE_CACHE.pop(oldest_key, None)
            continue
        _old_md5, old_entry = oldest_bucket.popitem(last=False)
        if old_entry.content is not None:
            _BOT_OUTBOUND_IMAGE_TOTAL_BYTES = max(0, _BOT_OUTBOUND_IMAGE_TOTAL_BYTES - len(old_entry.content))
        if not oldest_bucket:
            _BOT_OUTBOUND_IMAGE_CACHE.pop(oldest_key, None)
            for umo_keys in list(_BOT_OUTBOUND_IMAGE_UMO_INDEX.values()):
                umo_keys.discard(oldest_key)


def record_outbound_bot_images(
    event: Any,
    message: Any,
    *,
    state: Mapping[str, Any] | None = None,
    scope: Any = None,
) -> int:
    """Record bot-sent images into the bounded same-session LRU (Tier 4 recovery)."""
    global _BOT_OUTBOUND_IMAGE_TOTAL_BYTES
    if message is None:
        return 0
    scope_key, umo = _resolve_outbound_scope_key(event, state=state, scope=scope)
    if not scope_key:
        return 0
    chain = getattr(message, "chain", None)
    if isinstance(chain, (list, tuple)):
        components = chain
    elif isinstance(message, (list, tuple)):
        components = message
    else:
        components = (message,)
    recorded = 0
    for comp in components:
        snap = _extract_outbound_component_bytes(comp)
        if snap is None:
            continue
        raw, mime, local_path = snap
        md5_hex = hashlib.md5(raw).hexdigest().lower()
        entry = _OutboundCachedImage(md5=md5_hex, mime_type=mime, content=raw, local_path=local_path)
        with _BOT_OUTBOUND_IMAGE_LOCK:
            bucket = _BOT_OUTBOUND_IMAGE_CACHE.get(scope_key)
            if bucket is None:
                bucket = OrderedDict()
                _BOT_OUTBOUND_IMAGE_CACHE[scope_key] = bucket
            else:
                _BOT_OUTBOUND_IMAGE_CACHE.move_to_end(scope_key)
            prev = bucket.pop(md5_hex, None)
            if prev is not None and prev.content is not None:
                _BOT_OUTBOUND_IMAGE_TOTAL_BYTES = max(0, _BOT_OUTBOUND_IMAGE_TOTAL_BYTES - len(prev.content))
            bucket[md5_hex] = entry
            _BOT_OUTBOUND_IMAGE_TOTAL_BYTES += len(raw)
            while len(bucket) > _BOT_OUTBOUND_IMAGES_PER_SESSION:
                _ev_md5, ev_entry = bucket.popitem(last=False)
                if ev_entry.content is not None:
                    _BOT_OUTBOUND_IMAGE_TOTAL_BYTES = max(0, _BOT_OUTBOUND_IMAGE_TOTAL_BYTES - len(ev_entry.content))
            if umo:
                keys = _BOT_OUTBOUND_IMAGE_UMO_INDEX.get(umo)
                if keys is None:
                    keys = set()
                    _BOT_OUTBOUND_IMAGE_UMO_INDEX[umo] = keys
                else:
                    _BOT_OUTBOUND_IMAGE_UMO_INDEX.move_to_end(umo)
                keys.add(scope_key)
                while len(_BOT_OUTBOUND_IMAGE_UMO_INDEX) > _BOT_OUTBOUND_IMAGE_SESSIONS_MAX:
                    _BOT_OUTBOUND_IMAGE_UMO_INDEX.popitem(last=False)
            _evict_outbound_cache_unlocked()
        recorded += 1
    return recorded


def find_session_outbound_image_by_md5(
    context: Any,
    target_md5: str,
    *,
    event: Any = None,
) -> CapturedImage | None:
    """Find a recently sent bot image in the exact same session LRU by 128-bit MD5."""
    from .core_reply import _scope_matches_umo, core_reply_recall_scope_key

    if not isinstance(context, TaskContext) or not isinstance(target_md5, str) or len(target_md5) != 32:
        return None
    normalized = target_md5.lower()
    scope_key = core_reply_recall_scope_key(context.scope)
    candidate_keys: list[str] = []
    if scope_key:
        candidate_keys.append(scope_key)
    umo = str(getattr(event, "unified_msg_origin", "") or "").strip() if event is not None else ""
    if umo and _scope_matches_umo(context.scope, umo):
        umo_key = f"umo:{umo}"
        if umo_key not in candidate_keys:
            candidate_keys.append(umo_key)
    entry: _OutboundCachedImage | None = None
    with _BOT_OUTBOUND_IMAGE_LOCK:
        for key in candidate_keys:
            bucket = _BOT_OUTBOUND_IMAGE_CACHE.get(key)
            if bucket is None:
                continue
            hit = bucket.get(normalized)
            if hit is not None:
                bucket.move_to_end(normalized)
                _BOT_OUTBOUND_IMAGE_CACHE.move_to_end(key)
                entry = hit
                break
    if entry is None:
        return None
    raw = entry.content
    if raw is None and entry.local_path:
        path = _existing_local_file_path(entry.local_path)
        if path is not None:
            try:
                if 0 < path.stat().st_size <= MAX_IMAGE_BYTES:
                    raw = path.read_bytes()
            except OSError:
                raw = None
    if not raw or hashlib.md5(raw).hexdigest().lower() != normalized:
        return None
    try:
        return inspect_image(raw, 0)
    except Exception:
        return None


def clear_session_bot_sent_images(
    scope_or_key: Any = None,
    *,
    target: Any = None,
    event: Any = None,
    installation_id: str | None = None,
) -> int:
    """Clear the Tier 4 outbound image LRU for a reset conversation session."""
    global _BOT_OUTBOUND_IMAGE_TOTAL_BYTES
    from .core_reply import _scope_matches_umo, core_reply_recall_scope_key

    keys_to_clear: set[str] = set()
    if scope_or_key is not None:
        resolved = core_reply_recall_scope_key(scope_or_key)
        if resolved:
            keys_to_clear.add(resolved)
    if target is not None:
        resolved = _outbound_scope_key_from_target(target, installation_id)
        if resolved:
            keys_to_clear.add(resolved)
    umo = str(getattr(event, "unified_msg_origin", "") or "").strip() if event is not None else ""
    if umo:
        keys_to_clear.add(f"umo:{umo}")
    removed = 0
    with _BOT_OUTBOUND_IMAGE_LOCK:
        if umo:
            indexed = _BOT_OUTBOUND_IMAGE_UMO_INDEX.pop(umo, None)
            if indexed:
                keys_to_clear.update(indexed)
            for existing_key in tuple(_BOT_OUTBOUND_IMAGE_CACHE.keys()):
                if existing_key != f"umo:{umo}" and _scope_matches_umo(existing_key, umo):
                    keys_to_clear.add(existing_key)
        for key in keys_to_clear:
            bucket = _BOT_OUTBOUND_IMAGE_CACHE.pop(key, None)
            if bucket is None:
                continue
            removed += len(bucket)
            for item in bucket.values():
                if item.content is not None:
                    _BOT_OUTBOUND_IMAGE_TOTAL_BYTES = max(0, _BOT_OUTBOUND_IMAGE_TOTAL_BYTES - len(item.content))
            for umo_keys in list(_BOT_OUTBOUND_IMAGE_UMO_INDEX.values()):
                umo_keys.discard(key)
    return removed


# ---------------------------------------------------------------------------
# Tier 2: Bot self-sent reaction sticker local MD5 exact recovery
# ---------------------------------------------------------------------------

def _reaction_md5_cache_get(cache_key: tuple[str, int]) -> str | None:
    with _REACTION_MD5_CACHE_LOCK:
        val = _REACTION_MD5_CACHE.get(cache_key)
        if val is not None:
            _REACTION_MD5_CACHE.move_to_end(cache_key)
        return val


def _reaction_md5_cache_put(cache_key: tuple[str, int], md5_hex: str) -> None:
    with _REACTION_MD5_CACHE_LOCK:
        _REACTION_MD5_CACHE[cache_key] = md5_hex
        _REACTION_MD5_CACHE.move_to_end(cache_key)
        while len(_REACTION_MD5_CACHE) > _REACTION_MD5_CACHE_MAX:
            _REACTION_MD5_CACHE.popitem(last=False)


def _resolve_semantic_service(application: Any):
    if application is None:
        return None
    return (
        getattr(application, "semantic", None)
        or getattr(application, "semantics", None)
        or getattr(getattr(application, "tools", None), "semantic", None)
    )


def _match_reaction_item_md5(
    store: Any,
    row_owner: str,
    row_id: str,
    row_rev: int,
    payload_raw: str | Mapping[str, Any],
    target_md5: str,
) -> CapturedImage | None:
    sha_key = row_id
    try:
        payload = json.loads(payload_raw) if isinstance(payload_raw, str) else payload_raw
        if isinstance(payload, Mapping):
            desc = payload.get("descriptor")
            if isinstance(desc, Mapping) and isinstance(desc.get("content_hash"), str) and desc["content_hash"]:
                sha_key = desc["content_hash"]
    except Exception:
        pass
    cache_key = (str(sha_key), int(row_rev))
    cached_md5 = _reaction_md5_cache_get(cache_key)
    if cached_md5 is not None and cached_md5 != target_md5:
        return None
    try:
        loaded = store.get(row_owner, "reaction", row_id, include_content=True)
    except Exception:
        return None
    raw = loaded.get("content") if isinstance(loaded, Mapping) else None
    if isinstance(raw, (bytearray, memoryview)):
        raw = bytes(raw)
    if not isinstance(raw, bytes) or not raw or len(raw) > MAX_IMAGE_BYTES:
        return None
    actual_md5 = hashlib.md5(raw).hexdigest().lower()
    _reaction_md5_cache_put(cache_key, actual_md5)
    if actual_md5 != target_md5:
        return None
    try:
        return inspect_image(raw, 0)
    except Exception:
        return None


def find_session_reaction_image_by_md5(
    application,
    context,
    target_md5: str,
    *,
    allow_role_catalog_fallback: bool = False,
) -> CapturedImage | None:
    """Find a bot-sent reaction sticker in ``semantic.store`` by exact 128-bit MD5.

    Checks recent deliveries strictly scoped to ``(scope_owner, actor)`` (and
    same-group ``scope_owner`` in group chats) first. Only when
    ``allow_role_catalog_fallback=True`` (after OneBot scope verification) does
    it scan this role's ``uses`` and enabled ``items`` using the in-process
    ``(sha256, revision) -> md5`` cache.
    """
    if application is None or not isinstance(context, TaskContext):
        return None
    if not isinstance(target_md5, str) or len(target_md5) != 32:
        return None
    normalized = target_md5.lower()
    semantic = _resolve_semantic_service(application)
    store = getattr(semantic, "store", None)
    if store is None or not callable(getattr(store, "db", None)):
        return None

    from companion_v2.expression.reaction_preferences import ReactionPreferences
    from companion_v2.expression.semantic_service import SemanticService

    owner_fn = getattr(semantic, "owner", None)
    scope_owner = owner_fn(context) if callable(owner_fn) else SemanticService.owner(context)
    reaction_owner_fn = getattr(semantic, "reaction_owner", None)
    catalog_owner = reaction_owner_fn(context) if callable(reaction_owner_fn) else SemanticService.reaction_owner(context)
    prefs = getattr(semantic, "reaction_preferences", None)
    actor_fn = getattr(prefs, "actor", None)
    actor = actor_fn(context) if callable(actor_fn) else ReactionPreferences.actor(context)

    item_owners = tuple(dict.fromkeys(o for o in (catalog_owner, scope_owner) if isinstance(o, str) and o))
    if not item_owners:
        return None

    checked_keys: set[tuple[str, str]] = set()
    delivery_ids: list[str] = []
    seen_delivery_ids: set[str] = set()
    use_ids: list[str] = []
    catalog_rows: list[tuple[str, str, int, Any]] = []

    try:
        with store.db(read_only=True) as db:
            # 1) Exact (scope_owner, actor) recent deliveries (LIMIT 64).
            try:
                rows = db.execute(
                    "SELECT id FROM reaction_deliveries WHERE owner=? AND actor=? ORDER BY delivered_at DESC LIMIT ?",
                    (scope_owner, actor, _REACTION_DELIVERY_SEARCH_LIMIT),
                ).fetchall()
                for row in rows:
                    rid = str(row["id"] or "").strip()
                    if rid and rid not in seen_delivery_ids:
                        seen_delivery_ids.add(rid)
                        delivery_ids.append(rid)
            except sqlite3.Error:
                pass

            # 2) Same-group deliveries to any member in this exact group scope_owner.
            if context.scope.kind is ScopeKind.GROUP:
                try:
                    rows = db.execute(
                        "SELECT id FROM reaction_deliveries WHERE owner=? ORDER BY delivered_at DESC LIMIT ?",
                        (scope_owner, _REACTION_DELIVERY_SEARCH_LIMIT),
                    ).fetchall()
                    for row in rows:
                        rid = str(row["id"] or "").strip()
                        if rid and rid not in seen_delivery_ids:
                            seen_delivery_ids.add(rid)
                            delivery_ids.append(rid)
                except sqlite3.Error:
                    pass

            def _fetch_item_meta(item_id: str, *, require_enabled: bool) -> list[tuple[str, str, int, Any]]:
                out: list[tuple[str, str, int, Any]] = []
                enabled_clause = " AND enabled=1" if require_enabled else ""
                for own in item_owners:
                    if (own, item_id) in checked_keys:
                        continue
                    try:
                        item_row = db.execute(
                            f"SELECT owner, id, revision, payload FROM items "
                            f"WHERE owner=? AND kind='reaction' AND id=?{enabled_clause}",
                            (own, item_id),
                        ).fetchone()
                    except sqlite3.Error:
                        continue
                    if item_row is not None:
                        out.append((item_row["owner"], item_row["id"], int(item_row["revision"]), item_row["payload"]))
                return out

            delivery_meta: list[tuple[str, str, int, Any]] = []
            for rid in delivery_ids:
                delivery_meta.extend(_fetch_item_meta(rid, require_enabled=False))

            if allow_role_catalog_fallback:
                seen_use_ids: set[str] = set()
                for own in item_owners:
                    try:
                        rows = db.execute(
                            "SELECT id FROM uses WHERE owner=? ORDER BY used_at DESC LIMIT ?",
                            (own, _REACTION_DELIVERY_SEARCH_LIMIT),
                        ).fetchall()
                        for row in rows:
                            rid = str(row["id"] or "").strip()
                            if rid and rid not in seen_delivery_ids and rid not in seen_use_ids:
                                seen_use_ids.add(rid)
                                use_ids.append(rid)
                    except sqlite3.Error:
                        continue
                for rid in use_ids:
                    catalog_rows.extend(_fetch_item_meta(rid, require_enabled=True))
                for own in item_owners:
                    try:
                        rows = db.execute(
                            "SELECT owner, id, revision, payload FROM items "
                            "WHERE owner=? AND kind='reaction' AND enabled=1 "
                            "ORDER BY rowid DESC LIMIT ?",
                            (own, _REACTION_CATALOG_SCAN_LIMIT),
                        ).fetchall()
                        for r in rows:
                            catalog_rows.append((r["owner"], r["id"], int(r["revision"]), r["payload"]))
                    except sqlite3.Error:
                        continue
    except Exception:
        return None

    for row_owner, row_id, row_rev, payload_raw in delivery_meta:
        key = (row_owner, row_id)
        if key in checked_keys:
            continue
        checked_keys.add(key)
        matched = _match_reaction_item_md5(store, row_owner, row_id, row_rev, payload_raw, normalized)
        if matched is not None:
            return matched

    if allow_role_catalog_fallback:
        for row_owner, row_id, row_rev, payload_raw in catalog_rows:
            key = (row_owner, row_id)
            if key in checked_keys:
                continue
            checked_keys.add(key)
            matched = _match_reaction_item_md5(store, row_owner, row_id, row_rev, payload_raw, normalized)
            if matched is not None:
                return matched
    return None


def find_session_bot_sent_image_by_md5(
    application,
    context,
    target_md5: str,
    *,
    allow_role_catalog_fallback: bool = False,
    event: Any = None,
) -> CapturedImage | None:
    """Shared Tiers 2/3/4 local MD5 lookup for bot-sent images in this exact session.

    Order:
      - Tier 2: Semantic reaction stickers (``reaction_deliveries`` -> optional verified role catalog)
      - Tier 3: Governed generated images (``IMAGE_ACTIONS`` in same ``context.key``/scope/audience)
      - Tier 4: Bounded per-session outbound bot image LRU cache
    """
    if not isinstance(context, TaskContext) or not isinstance(target_md5, str) or len(target_md5) != 32:
        return None
    normalized = target_md5.lower()
    if application is not None:
        matched = find_session_reaction_image_by_md5(
            application,
            context,
            normalized,
            allow_role_catalog_fallback=allow_role_catalog_fallback,
        )
        if matched is not None:
            return matched
        matched = find_session_generated_image_by_md5(application, context, normalized)
        if matched is not None:
            return matched
    return find_session_outbound_image_by_md5(context, normalized, event=event)


def _materialize_temp_quoted_image(captured: CapturedImage) -> Path:
    try:
        from astrbot.core.utils.astrbot_path import get_astrbot_temp_path
        root = Path(get_astrbot_temp_path()) / "companion_quoted_recovery"
    except Exception:
        root = Path(tempfile.gettempdir()) / "companion_quoted_recovery"
    root.mkdir(parents=True, exist_ok=True)
    suffix = _MIME_EXTENSIONS.get(captured.descriptor.mime_type, ".png")
    path = root / f"quoted_{captured.descriptor.content_hash[:16]}_{uuid4().hex[:8]}{suffix}"
    path.write_bytes(captured.content)
    return path


def _track_and_materialize_quoted_image(event: Any, captured: CapturedImage) -> str:
    temp_path = _materialize_temp_quoted_image(captured)
    path_str = str(temp_path)
    tracker = getattr(event, "track_temporary_local_file", None)
    if callable(tracker):
        tracker(path_str)
    content_hash = getattr(getattr(captured, "descriptor", None), "content_hash", None)
    if isinstance(content_hash, str) and content_hash:
        record_followup_quoted_image_hashes(event, sha256s=(content_hash,))
    return path_str


def _image_component_needs_recovery(component) -> str | None:
    """Return bare MD5 when an embedded Reply Image has no resolvable URL or local file."""
    detail = _inspect_image_component_for_recovery(component, slot_index=0)
    return detail.bare_md5 if detail is not None else None


def _inspect_image_component_for_recovery(component, *, slot_index: int) -> _PendingQuotedImage | None:
    """Return pending recovery info if an embedded Reply Image is NOT already localized.

    Zero-RPC fast path: existing local files (including ``file://`` URIs) and
    inline ``base64://`` / ``data:image/`` payloads return ``None`` immediately.
    Bare MD5 filenames, container paths missing on host, and ``http(s)://`` URLs
    that survived ``PreProcessStage`` (e.g. expired QQ rkey) trigger recovery.
    """
    url = str(getattr(component, "url", None) or "").strip()
    file_ref = str(getattr(component, "file", None) or "").strip()
    path_ref = str(getattr(component, "path", None) or "").strip()
    effective = url or file_ref or path_ref
    if not effective:
        return None
    lowered = effective.lower()
    if lowered.startswith(("base64://", "data:image/")):
        return None
    if _existing_local_file_path(effective) is not None:
        return None
    expired_http = effective if lowered.startswith(("http://", "https://")) else ""
    bare_md5 = extract_bare_image_md5(file_ref) or extract_bare_image_md5(url) or extract_bare_image_md5(path_ref)
    return _PendingQuotedImage(
        slot_index=slot_index,
        component=component,
        effective_ref=effective,
        expired_http_url=expired_http,
        bare_md5=bare_md5,
        file_ref=file_ref or path_ref,
    )


def _reply_chain_missing_images(chain: Any) -> bool:
    """True when ``Reply.chain`` is empty or carries only image/sticker placeholders.

    Ordinary pure-text replies (e.g. ``[Plain("你好")]``) return ``False`` so
    they incur zero OneBot RPC overhead. Empty chains caused by vanilla
    ``aiocqhttp`` silently dropping ``mface`` segments return ``True``.
    """
    if not chain:
        return True
    has_image = any(isinstance(item, Image) for item in chain)
    if has_image:
        return False
    for item in chain:
        if isinstance(item, Plain) or type(item).__name__ == "Plain":
            text = str(getattr(item, "text", "") or "").strip()
            if not text:
                continue
            if text.lower() in _PLACEHOLDER_IMAGE_TEXTS:
                continue
            return False
        # Non-Plain, non-Image components (e.g. Record, Video, File, At) mean
        # the host populated a real non-image reply; do not trigger image RPC.
        return False
    return True


# ---------------------------------------------------------------------------
# Tier 1: Universal OneBot self-healing (signed-int IDs, self_id, mface, base64, path_mapping)
# ---------------------------------------------------------------------------

def _onebot_routing_params(event: Any) -> dict[str, Any]:
    msg_obj = getattr(event, "message_obj", None)
    self_id = getattr(msg_obj, "self_id", None)
    if self_id in (None, "", 0, "0"):
        raw_msg = getattr(msg_obj, "raw_message", None)
        if isinstance(raw_msg, Mapping):
            self_id = raw_msg.get("self_id")
    if self_id not in (None, "", 0, "0"):
        return {"self_id": self_id}
    return {}


def _is_onebot_action_ok(result: Any) -> bool:
    if not isinstance(result, Mapping):
        return False
    status = str(result.get("status") or "").strip().lower()
    if status == "failed":
        return False
    retcode = result.get("retcode")
    if retcode is not None and retcode not in (0, "0"):
        return False
    return True


def _unwrap_onebot_data(result: Any) -> dict[str, Any] | None:
    if not _is_onebot_action_ok(result):
        return None
    if "data" in result:
        data = result.get("data")
        return dict(data) if isinstance(data, Mapping) else None
    return dict(result)


async def _onebot_call_with_routing(
    call_action: Callable[..., Any],
    event: Any,
    action: str,
    params: dict[str, Any],
    *,
    timeout: float = 10.0,
) -> Any:
    routing = _onebot_routing_params(event)
    merged = {**routing, **params} if routing and "self_id" not in params else dict(params)
    try:
        return await asyncio.wait_for(call_action(action, **merged), timeout=timeout)
    except TypeError:
        if routing and "self_id" not in params:
            return await asyncio.wait_for(call_action(action, **params), timeout=timeout)
        raise


async def _onebot_get_msg(
    call_action: Callable[..., Any] | None,
    event: Any,
    message_id: str | int,
    *,
    timeout: float = 10.0,
) -> dict[str, Any] | None:
    """Call OneBot ``get_msg`` with signed-int (including negative) ID & ``self_id`` routing."""
    if not callable(call_action):
        return None
    message_id_str = str(message_id).strip()
    if not message_id_str:
        return None
    signed = parse_signed_int(message_id_str)
    if signed is not None:
        params_list: list[dict[str, Any]] = [
            {"message_id": signed},
            {"message_id": message_id_str},
            {"id": signed},
            {"id": message_id_str},
        ]
    else:
        params_list = [
            {"message_id": message_id_str},
            {"id": message_id_str},
        ]
    for params in params_list:
        try:
            response = await _onebot_call_with_routing(call_action, event, "get_msg", params, timeout=timeout)
        except asyncio.TimeoutError:
            raise
        except Exception:
            continue
        data = _unwrap_onebot_data(response)
        if data and any(k in data for k in ("message", "message_id", "sender", "raw_message")):
            return data
    return None


def _looks_like_image_filename(name: Any) -> bool:
    if not isinstance(name, str) or not name.strip():
        return False
    clean = name.strip().split("?", 1)[0].split("#", 1)[0]
    _, ext = os.path.splitext(clean.lower())
    return ext in _IMAGE_FILE_EXTENSIONS


def _unescape_cq_value(value: str) -> str:
    return (
        value.replace("&amp;", "&")
        .replace("&#91;", "[")
        .replace("&#93;", "]")
        .replace("&#44;", ",")
    )


def _extract_onebot_raw_image_segments(
    raw: Mapping[str, Any],
    *,
    max_items: int = MAX_INPUT_IMAGES,
) -> tuple[_OneBotRawImageSegment, ...]:
    """Extract ``image``, ``mface``, and image-like ``file`` segments from verified OneBot ``raw``."""
    if not isinstance(raw, Mapping):
        return ()
    limit = max(1, int(max_items))
    segments: list[_OneBotRawImageSegment] = []
    parts = raw.get("message")
    if isinstance(parts, list):
        for seg in parts:
            if not isinstance(seg, Mapping):
                continue
            seg_type = str(seg.get("type") or "").strip().lower()
            data = seg.get("data")
            if not isinstance(data, Mapping):
                continue
            if seg_type == "image":
                url = str(data.get("url") or "").strip()
                file_ref = str(data.get("file") or "").strip()
                file_id = str(data.get("file_id") or "").strip()
                b64 = str(data.get("base64") or "").strip()
                md5_hex = (
                    extract_bare_image_md5(file_ref)
                    or extract_bare_image_md5(file_id)
                    or extract_bare_image_md5(url)
                )
                if any((url, file_ref, file_id, b64)):
                    segments.append(_OneBotRawImageSegment(
                        kind="image",
                        url=url,
                        file_ref=file_ref,
                        file_id=file_id,
                        base64_data=b64,
                        md5=md5_hex,
                        is_sticker=is_qq_sticker_segment(None, seg),
                    ))
            elif seg_type == "mface":
                url = str(data.get("url") or "").strip()
                file_ref = str(data.get("file") or "").strip()
                md5_hex = extract_bare_image_md5(file_ref) or extract_bare_image_md5(url)
                if url or file_ref:
                    segments.append(_OneBotRawImageSegment(
                        kind="mface",
                        url=url,
                        file_ref=file_ref,
                        md5=md5_hex,
                        is_sticker=True,
                    ))
            elif seg_type == "file":
                file_name = data.get("name") or data.get("file_name") or data.get("file") or ""
                url = str(data.get("url") or "").strip()
                file_ref = str(data.get("file") or "").strip()
                file_id = str(data.get("file_id") or "").strip()
                if _looks_like_image_filename(file_name) or _looks_like_image_filename(url):
                    segments.append(_OneBotRawImageSegment(
                        kind="file",
                        url=url,
                        file_ref=file_ref,
                        file_id=file_id,
                        md5=extract_bare_image_md5(file_ref) or extract_bare_image_md5(file_id),
                    ))
            if len(segments) >= limit:
                break
    elif isinstance(parts, str) and "[CQ:" in parts:
        for match in _CQ_SEGMENT_RE.finditer(parts):
            seg_type = match.group(1).lower()
            kv_pairs = {}
            for chunk in match.group(2).split(","):
                k, sep, v = chunk.partition("=")
                if sep:
                    kv_pairs[k.strip()] = _unescape_cq_value(v.strip())
            url = kv_pairs.get("url", "")
            file_ref = kv_pairs.get("file", "")
            file_id = kv_pairs.get("file_id", "")
            if url or file_ref or file_id:
                segments.append(_OneBotRawImageSegment(
                    kind=seg_type,
                    url=url,
                    file_ref=file_ref,
                    file_id=file_id,
                    md5=extract_bare_image_md5(file_ref) or extract_bare_image_md5(file_id) or extract_bare_image_md5(url),
                    is_sticker=is_qq_sticker_segment(None, {"type": seg_type, "data": kv_pairs}),
                ))
            if len(segments) >= limit:
                break
    if not segments:
        try:
            fallback_refs = OneBotPayloadParser().parse_get_msg_payload(dict(raw)).get("image_refs") or ()
        except Exception:
            fallback_refs = ()
        for ref in fallback_refs[:limit]:
            if not isinstance(ref, str) or not ref.strip():
                continue
            cleaned = ref.strip()
            is_url = cleaned.lower().startswith(("http://", "https://"))
            is_b64 = cleaned.lower().startswith(("base64://", "data:image/"))
            segments.append(_OneBotRawImageSegment(
                kind="image",
                url=cleaned if is_url else "",
                file_ref="" if (is_url or is_b64) else cleaned,
                base64_data=cleaned if is_b64 else "",
                md5=extract_bare_image_md5(cleaned),
            ))
    return tuple(segments[:limit])


async def _fetch_image_from_url_safe(url: str, *, timeout: float = 10.0) -> CapturedImage | None:
    if not isinstance(url, str) or not url.strip():
        return None
    cleaned = url.strip()
    if not cleaned.lower().startswith(("http://", "https://")):
        return None
    try:
        return await asyncio.wait_for(load_native_image(NativeImageLocator(0, cleaned)), timeout=timeout)
    except Exception:
        return None


async def _resolve_onebot_image_ref(
    call_action: Callable[..., Any] | None,
    event: Any,
    ref: str,
    *,
    path_mappings: Sequence[str] = (),
    skip_url: str = "",
) -> CapturedImage | None:
    """Resolve one OneBot image ref via path_mapping / ``get_image`` / ``get_file`` (supports base64, url, local)."""
    if not isinstance(ref, str) or not ref.strip():
        return None
    cleaned = ref.strip()
    lowered = cleaned.lower()
    if lowered.startswith(("base64://", "data:image/")):
        return await asyncio.to_thread(_decode_base64_image_bytes, cleaned)
    mapped = _apply_path_mappings(cleaned, path_mappings)
    local_path = _existing_local_file_path(mapped)
    if local_path is not None:
        loaded = await asyncio.to_thread(_load_local_image_bytes, local_path)
        if loaded is not None:
            return loaded
    if not callable(call_action):
        return None

    candidates = [cleaned]
    base_name, ext = os.path.splitext(cleaned)
    if ext and base_name and ext.lower() in _IMAGE_FILE_EXTENSIONS and base_name not in candidates:
        candidates.append(base_name)

    actions: list[tuple[str, dict[str, Any]]] = []
    for cand in candidates:
        actions.extend((
            ("get_image", {"file": cand}),
            ("get_image", {"file_id": cand}),
            ("get_file", {"file": cand}),
            ("get_file", {"file_id": cand}),
        ))

    for action, params in actions:
        try:
            resp = await _onebot_call_with_routing(call_action, event, action, params, timeout=8.0)
        except Exception:
            continue
        data = _unwrap_onebot_data(resp)
        if not data:
            continue
        b64_val = data.get("base64")
        if isinstance(b64_val, str) and b64_val.strip():
            decoded = await asyncio.to_thread(_decode_base64_image_bytes, b64_val)
            if decoded is not None:
                return decoded
        file_val = data.get("file")
        if isinstance(file_val, str) and file_val.strip():
            f_stripped = file_val.strip()
            f_lower = f_stripped.lower()
            if f_lower.startswith(("base64://", "data:image/")):
                decoded = await asyncio.to_thread(_decode_base64_image_bytes, f_stripped)
                if decoded is not None:
                    return decoded
            elif f_lower.startswith(("http://", "https://")):
                if f_stripped != skip_url:
                    fetched = await _fetch_image_from_url_safe(f_stripped)
                    if fetched is not None:
                        return fetched
            else:
                mapped_file = _apply_path_mappings(f_stripped, path_mappings)
                local_file = _existing_local_file_path(mapped_file)
                if local_file is not None:
                    loaded = await asyncio.to_thread(_load_local_image_bytes, local_file)
                    if loaded is not None:
                        return loaded
        url_val = data.get("url")
        if isinstance(url_val, str) and url_val.strip():
            u_stripped = url_val.strip()
            u_lower = u_stripped.lower()
            if u_lower.startswith(("http://", "https://")):
                if u_stripped != skip_url:
                    fetched = await _fetch_image_from_url_safe(u_stripped)
                    if fetched is not None:
                        return fetched
            elif u_lower.startswith(("base64://", "data:image/")):
                decoded = await asyncio.to_thread(_decode_base64_image_bytes, u_stripped)
                if decoded is not None:
                    return decoded
            else:
                mapped_url = _apply_path_mappings(u_stripped, path_mappings)
                local_url = _existing_local_file_path(mapped_url)
                if local_url is not None:
                    loaded = await asyncio.to_thread(_load_local_image_bytes, local_url)
                    if loaded is not None:
                        return loaded
    return None


async def _verify_onebot_quote_raw(
    call_action: Callable[..., Any],
    event: Any,
    context: TaskContext,
    reply_id: str,
    expected_sender: str | None,
) -> tuple[dict[str, Any] | None, str | None, bool, bool]:
    """Fetch and scope-verify one quoted OneBot message.

    Returns ``(verified_raw, verified_sender, scope_verified, scope_mismatch)``.
    Preserves private-chat peer ownership checks via ``get_friend_msg_history``.
    """
    try:
        raw = await _onebot_get_msg(call_action, event, reply_id, timeout=10.0)
    except Exception:
        return None, expected_sender, False, False
    if not isinstance(raw, dict):
        return None, expected_sender, False, False

    raw_sender_obj = raw.get("sender")
    sender = _identifier(raw_sender_obj.get("user_id") if isinstance(raw_sender_obj, Mapping) else None)
    if sender is None:
        sender = _identifier(raw.get("user_id"))
    try:
        _quote_sender(context, sender)
    except TaskError:
        return None, sender, False, True

    expected_kind = context.scope.kind.value
    if expected_kind == "private" and sender == context.scope.account_id:
        # Early definite mismatch if get_msg itself names a different recipient.
        if raw.get("target_id") is not None and _identifier(raw["target_id"]) != context.scope.native_scope_id:
            return None, sender, False, True
        peer_int = parse_signed_int(context.scope.native_scope_id)
        msg_int = parse_signed_int(reply_id)
        primary_params = {
            "self_id": context.scope.account_id,
            "user_id": context.scope.native_scope_id,
            "message_seq": reply_id,
            "count": 1,
            "reverse_order": False,
            "parse_mult_msg": True,
        }
        fallback_params = {
            "self_id": context.scope.account_id,
            "user_id": peer_int if peer_int is not None else context.scope.native_scope_id,
            "message_id": msg_int if msg_int is not None else reply_id,
            "count": 1,
            "reverse_order": False,
        }

        async def _call_history(action: str, params: dict[str, Any]):
            return await _onebot_call_with_routing(call_action, event, action, params, timeout=10.0)

        try:
            record, records = await fetch_onebot_history_record(
                _call_history,
                "get_friend_msg_history",
                expected_message_id=reply_id,
                primary_params=primary_params,
                fallback_params=fallback_params,
            )
        except Exception:
            return None, sender, False, False
        if not isinstance(record, dict):
            # If the backend answered with a history list containing other messages
            # (none matching reply_id), reject as a peer ownership mismatch.
            if isinstance(records, list) and len(records) > 0:
                return None, sender, False, True
            return None, sender, False, False
        raw = record

    raw_sender_uid = _identifier(
        raw.get("sender", {}).get("user_id") if isinstance(raw.get("sender"), Mapping) else None
    )
    if (
        _identifier(raw.get("message_id")) != reply_id
        or (raw.get("message_type") is not None and raw.get("message_type") != expected_kind)
        or (raw.get("self_id") is not None and _identifier(raw["self_id"]) != context.scope.account_id)
        or (expected_kind == "group" and _identifier(raw.get("group_id")) != context.scope.native_scope_id)
        or (expected_kind == "private" and raw.get("group_id") not in (None, "", 0, "0"))
        or (
            expected_kind == "private"
            and sender == context.scope.account_id
            and raw.get("target_id") is not None
            and _identifier(raw["target_id"]) != context.scope.native_scope_id
        )
        or raw.get("anonymous") is not None
        or raw.get("sub_type") == "anonymous"
        or (raw_sender_uid is not None and raw_sender_uid != sender)
        or (raw.get("user_id") is not None and _identifier(raw["user_id"]) != sender)
        or (expected_sender is not None and expected_sender != sender)
    ):
        return None, sender, False, True
    return raw, sender, True, False


async def _recover_one_raw_segment_tier1(
    call_action: Callable[..., Any] | None,
    event: Any,
    seg: _OneBotRawImageSegment | None,
    *,
    path_mappings: Sequence[str] = (),
    expired_http_url: str = "",
    fallback_file_ref: str = "",
) -> CapturedImage | None:
    """Attempt Tier 1 recovery for one image / ``mface`` segment."""
    # 1) Direct base64 payload on the raw segment.
    if seg is not None and seg.base64_data:
        decoded = await asyncio.to_thread(_decode_base64_image_bytes, seg.base64_data)
        if decoded is not None:
            return decoded
    # 2) Direct path-mapped local file on the raw segment.
    if seg is not None and seg.file_ref:
        mapped = _apply_path_mappings(seg.file_ref, path_mappings)
        local = _existing_local_file_path(mapped)
        if local is not None:
            loaded = await asyncio.to_thread(_load_local_image_bytes, local)
            if loaded is not None:
                return loaded
    # 3) Fresh URL from get_msg (e.g. mface.data.url or refreshed rkey URL).
    if seg is not None and seg.url and seg.url != expired_http_url:
        fetched = await _fetch_image_from_url_safe(seg.url)
        if fetched is not None:
            return fetched
    # 4) OneBot get_image / get_file on raw file_ref / file_id / component file_ref.
    lookup_refs: list[str] = []
    for candidate in (
        seg.file_ref if seg is not None else "",
        seg.file_id if seg is not None else "",
        fallback_file_ref,
    ):
        cleaned = (candidate or "").strip()
        if cleaned and not cleaned.lower().startswith(("http://", "https://")) and cleaned not in lookup_refs:
            lookup_refs.append(cleaned)
    for ref in lookup_refs:
        resolved = await _resolve_onebot_image_ref(
            call_action, event, ref, path_mappings=path_mappings, skip_url=expired_http_url,
        )
        if resolved is not None:
            return resolved
    # 5) Last Tier-1 check: attempt downloading the original URL once (covers
    #    post-handoff followups or adapters that bypassed PreProcessStage).
    retry_url = expired_http_url or (seg.url if seg is not None else "")
    if retry_url:
        fetched = await _fetch_image_from_url_safe(retry_url)
        if fetched is not None:
            return fetched
    return None


def _match_raw_segment_for_pending(
    pending: _PendingQuotedImage,
    raw_segments: Sequence[_OneBotRawImageSegment],
) -> _OneBotRawImageSegment | None:
    if not raw_segments:
        return None
    if pending.bare_md5:
        for seg in raw_segments:
            if seg.md5 == pending.bare_md5:
                return seg
    if pending.file_ref:
        for seg in raw_segments:
            if seg.file_ref == pending.file_ref or seg.file_id == pending.file_ref:
                return seg
    if 0 <= pending.slot_index < len(raw_segments):
        return raw_segments[pending.slot_index]
    return None


async def _repair_reply_components(
    event: Any,
    reply_parts: Sequence[Any],
    *,
    context: TaskContext,
    original_event_id: str,
    application: Any,
    path_mappings: Sequence[str],
    track_event: Any = None,
) -> tuple[int, int, int]:
    """Repair a list of ``Reply`` components in-place. Returns ``(total, tier1_count, local_md5_count)``."""
    owner_event = track_event if track_event is not None else event
    call_action = (
        None
        if event_platform_name(event) == "telegram"
        else OneBotClient._resolve_call_action(event)
    )
    recalls = getattr(getattr(application, "messages", None), "recalls", None)
    repaired_total = 0
    tier1_count = 0
    local_md5_count = 0

    def _record_tier5_caption_fallback(caption_text: str) -> None:
        if not caption_text or owner_event is None:
            return
        from .group_vision_runtime import QUOTED_CAPTION_FALLBACKS_EXTRA
        getter = getattr(owner_event, "get_extra", None)
        setter = getattr(owner_event, "set_extra", None)
        if not (callable(getter) and callable(setter)):
            return
        existing = getter(QUOTED_CAPTION_FALLBACKS_EXTRA)
        bucket = list(existing) if isinstance(existing, (list, tuple)) else []
        if caption_text not in bucket:
            bucket.append(caption_text)
            setter(QUOTED_CAPTION_FALLBACKS_EXTRA, bucket)

    def _lookup_tier5_media(msg_id: str, md5_hex: str | None = None, slot_idx: int | None = None):
        if getattr(getattr(context, "scope", None), "kind", None) is not ScopeKind.GROUP:
            return ()
        vision_cache = getattr(application, "vision_cache", None)
        if vision_cache is None:
            return ()
        tables_exist = getattr(vision_cache, "_tables_exist", None)
        if callable(tables_exist) and not tables_exist():
            return ()
        try:
            now_fn = getattr(getattr(application, "tasks", None), "now", None)
            now_at = now_fn() if callable(now_fn) else None
            return vision_cache.lookup_recoverable_media(
                context,
                message_id=msg_id,
                md5=md5_hex or "",
                slot_index=slot_idx,
                at=now_at,
            )
        except Exception:
            return ()

    for part in reply_parts:
        if not isinstance(part, Reply):
            continue
        reply_id = _identifier(part.id)
        if reply_id is None or reply_id == original_event_id:
            continue
        reply_sender = _identifier(part.sender_id)
        if reply_sender is not None:
            try:
                _quote_sender(context, reply_sender)
            except TaskError:
                continue
            if recalls is not None:
                try:
                    recalls.check(context.scope, reply_id, reply_sender)
                except TaskError:
                    continue

        chain = list(part.chain) if part.chain else []
        pending_images: list[_PendingQuotedImage] = []
        img_slot = 0
        for item in chain:
            if isinstance(item, Image):
                pending = _inspect_image_component_for_recovery(item, slot_index=img_slot)
                if pending is not None:
                    pending_images.append(pending)
                img_slot += 1
        missing_images = _reply_chain_missing_images(chain)

        # Precision trigger (zero wasted RPCs): already-localized images and pure-text replies skip in O(1).
        if not pending_images and not missing_images:
            continue

        # Step 0: Zero-RPC host path_mapping check on pending Reply.chain images.
        remaining_pending: list[_PendingQuotedImage] = []
        if path_mappings and pending_images:
            for pending in pending_images:
                recovered_local = None
                for candidate in (pending.effective_ref, pending.file_ref):
                    if not candidate or candidate.lower().startswith(("http://", "https://")):
                        continue
                    mapped = _apply_path_mappings(candidate, path_mappings)
                    local = _existing_local_file_path(mapped)
                    if local is not None:
                        recovered_local = await asyncio.to_thread(_load_local_image_bytes, local)
                        if recovered_local is not None:
                            break
                if recovered_local is not None:
                    path_str = await asyncio.to_thread(_track_and_materialize_quoted_image, owner_event, recovered_local)
                    pending.component.file = path_str
                    pending.component.path = path_str
                    pending.component.url = path_str
                    repaired_total += 1
                    tier1_count += 1
                else:
                    remaining_pending.append(pending)
            pending_images = remaining_pending
            if not pending_images and not missing_images:
                continue

        # Step 1 (Tier 1): Universal OneBot self-healing via get_msg / mface / get_image / get_file.
        verified_raw: dict[str, Any] | None = None
        verified_sender: str | None = reply_sender
        scope_verified = False
        scope_mismatch = False
        raw_segments: tuple[_OneBotRawImageSegment, ...] = ()

        if call_action is not None:
            verified_raw, verified_sender, scope_verified, scope_mismatch = await _verify_onebot_quote_raw(
                call_action, event, context, reply_id, reply_sender,
            )
            if scope_mismatch:
                continue
            effective_sender = verified_sender or reply_sender
            if effective_sender is not None and recalls is not None:
                try:
                    recalls.check(context.scope, reply_id, effective_sender)
                except TaskError:
                    continue
            if verified_raw is not None:
                raw_segments = _extract_onebot_raw_image_segments(verified_raw)
                record_followup_quoted_message_ids(event, (reply_id,))
                record_followup_quoted_image_hashes(event, md5s=(seg.md5 for seg in raw_segments))
        else:
            effective_sender = reply_sender

        # Case A: Empty / placeholder Reply.chain (e.g. vanilla aiocqhttp dropped mface or expired group photo).
        if missing_images and raw_segments:
            new_components: list[Any] = []
            for seg_idx, seg in enumerate(raw_segments[:MAX_INPUT_IMAGES]):
                recovered = await _recover_one_raw_segment_tier1(
                    call_action, event, seg, path_mappings=path_mappings,
                )
                used_local_md5 = False
                if (
                    recovered is None
                    and effective_sender == context.scope.account_id
                    and seg.md5 is not None
                ):
                    if recalls is not None:
                        try:
                            recalls.check(context.scope, reply_id, effective_sender)
                        except TaskError:
                            break
                    recovered = await asyncio.to_thread(
                        find_session_bot_sent_image_by_md5,
                        application,
                        context,
                        seg.md5,
                        allow_role_catalog_fallback=scope_verified,
                        event=event,
                    )
                    used_local_md5 = recovered is not None
                # Tier 5: Inbound group old-image self-healing (any sender, local WebP cache + 30d caption fallback).
                if recovered is None and not scope_mismatch:
                    tier5_assets = await asyncio.to_thread(_lookup_tier5_media, reply_id, seg.md5, seg_idx)
                    for asset in tier5_assets:
                        if asset.thumb_exists and asset.thumb_path:
                            recovered = await asyncio.to_thread(_load_local_image_bytes, Path(asset.thumb_path))
                            if recovered is not None:
                                used_local_md5 = True
                                break
                        if asset.caption_status == "ready" and asset.caption:
                            _record_tier5_caption_fallback(asset.caption)
                if recovered is not None:
                    path_str = await asyncio.to_thread(_track_and_materialize_quoted_image, owner_event, recovered)
                    new_components.append(Image(file=path_str, path=path_str, url=path_str))
                    repaired_total += 1
                    if used_local_md5:
                        local_md5_count += 1
                    else:
                        tier1_count += 1
            if new_components:
                if part.chain is None or not isinstance(part.chain, list):
                    part.chain = list(chain)
                part.chain.extend(new_components)
        elif missing_images and not scope_mismatch:
            # Tier 5 zero-RPC fallback when OneBot get_msg failed / expired completely.
            tier5_assets = await asyncio.to_thread(_lookup_tier5_media, reply_id, None, None)
            new_components = []
            for asset in tier5_assets[:MAX_INPUT_IMAGES]:
                if asset.thumb_exists and asset.thumb_path:
                    recovered = await asyncio.to_thread(_load_local_image_bytes, Path(asset.thumb_path))
                    if recovered is not None:
                        path_str = await asyncio.to_thread(_track_and_materialize_quoted_image, owner_event, recovered)
                        new_components.append(Image(file=path_str, path=path_str, url=path_str))
                        repaired_total += 1
                        local_md5_count += 1
                        continue
                if asset.caption_status == "ready" and asset.caption:
                    _record_tier5_caption_fallback(asset.caption)
            if new_components:
                if part.chain is None or not isinstance(part.chain, list):
                    part.chain = list(chain)
                part.chain.extend(new_components)

        # Case B: Reply.chain had one or more unresolved Image components.
        still_pending: list[tuple[_PendingQuotedImage, str | None]] = []
        for pending in pending_images:
            matched_seg = _match_raw_segment_for_pending(pending, raw_segments)
            recovered = None
            if call_action is not None and (verified_raw is not None or not (
                context.scope.kind is ScopeKind.PRIVATE and effective_sender == context.scope.account_id
            )):
                recovered = await _recover_one_raw_segment_tier1(
                    call_action,
                    event,
                    matched_seg,
                    path_mappings=path_mappings,
                    expired_http_url=pending.expired_http_url,
                    fallback_file_ref=pending.file_ref,
                )
            if recovered is not None:
                path_str = await asyncio.to_thread(_track_and_materialize_quoted_image, owner_event, recovered)
                pending.component.file = path_str
                pending.component.path = path_str
                pending.component.url = path_str
                repaired_total += 1
                tier1_count += 1
            else:
                md5_hex = pending.bare_md5 or (matched_seg.md5 if matched_seg is not None else None)
                still_pending.append((pending, md5_hex))

        # Step 2 (Tiers 2 / 3 / 4): Bot self-sent exact 128-bit MD5 local recovery.
        unresolved_after_bot: list[tuple[_PendingQuotedImage, str | None]] = []
        if still_pending and effective_sender == context.scope.account_id and not scope_mismatch:
            if recalls is not None:
                try:
                    recalls.check(context.scope, reply_id, effective_sender)
                except TaskError:
                    continue
            for pending, md5_hex in still_pending:
                recovered = None
                if md5_hex is not None:
                    recovered = await asyncio.to_thread(
                        find_session_bot_sent_image_by_md5,
                        application,
                        context,
                        md5_hex,
                        allow_role_catalog_fallback=scope_verified,
                        event=event,
                    )
                if recovered is None:
                    unresolved_after_bot.append((pending, md5_hex))
                    continue
                path_str = await asyncio.to_thread(_track_and_materialize_quoted_image, owner_event, recovered)
                pending.component.file = path_str
                pending.component.path = path_str
                pending.component.url = path_str
                repaired_total += 1
                local_md5_count += 1
        else:
            unresolved_after_bot = list(still_pending)

        # Step 3 (Tier 5): Inbound group old-image self-healing (ANY sender) from companion WebP pool.
        if unresolved_after_bot and not scope_mismatch:
            for pending, md5_hex in unresolved_after_bot:
                tier5_assets = await asyncio.to_thread(
                    _lookup_tier5_media,
                    reply_id,
                    md5_hex,
                    getattr(pending, "slot_index", None),
                )
                if not tier5_assets:
                    tier5_assets = await asyncio.to_thread(_lookup_tier5_media, reply_id, md5_hex, None)
                recovered = None
                for asset in tier5_assets:
                    if asset.thumb_exists and asset.thumb_path:
                        recovered = await asyncio.to_thread(_load_local_image_bytes, Path(asset.thumb_path))
                        if recovered is not None:
                            break
                    if asset.caption_status == "ready" and asset.caption:
                        _record_tier5_caption_fallback(asset.caption)
                if recovered is None:
                    continue
                path_str = await asyncio.to_thread(_track_and_materialize_quoted_image, owner_event, recovered)
                pending.component.file = path_str
                pending.component.path = path_str
                pending.component.url = path_str
                repaired_total += 1
                local_md5_count += 1

    return repaired_total, tier1_count, local_md5_count


async def repair_quoted_images_for_core_llm(
    event,
    prepared,
    *,
    application,
    native_context=None,
    target_replies: Sequence[Any] | None = None,
) -> int:
    """Universal 4-tier quoted image self-healing before AstrBot Core reads ``Reply.chain``.

    Materializes every repaired image into an ``event.track_temporary_local_file``
    temp file (with extension matching real detected MIME type) and rewrites
    ``item.file = item.path = item.url = temp_path``, completely bypassing
    vanilla AstrBot Core's ``main_agent/request.py`` fallback starvation bug:

      - Precision trigger (0 RPC for already-localized images and plain-text replies)
      - Tier 1: Universal OneBot self-healing (negative signed-int IDs, ``self_id``,
        ``get_msg``/``get_image``/``get_file``, ``base64``, host ``path_mapping``,
        and ``mface`` recovery)
      - Tier 2: Bot self-sent reaction stickers in ``semantic.store`` by exact 128-bit MD5
      - Tier 3: Bot self-sent governed generated images (``IMAGE_ACTIONS``) by exact MD5
      - Tier 4: Same-session bounded outbound bot image LRU cache by exact MD5
    """
    if application is None or not isinstance(prepared, Mapping):
        return 0
    context = prepared.get("context")
    original = prepared.get("native_input")
    if not isinstance(context, TaskContext) or original is None:
        return 0
    path_mappings = _read_host_path_mappings(event, native_context=native_context)
    if target_replies is not None:
        parts = tuple(target_replies)
    else:
        parts = tuple(getattr(getattr(event, "message_obj", None), "message", None) or ())

    repaired, tier1_count, local_md5_count = await _repair_reply_components(
        event,
        parts,
        context=context,
        original_event_id=original.event_id,
        application=application,
        path_mappings=path_mappings,
        track_event=event,
    )

    # Also repair absorbed group multitarget slot Reply chains so both Core
    # context and image.edit locators stay consistent across folded group slots.
    if target_replies is None:
        getter = getattr(event, "get_extra", None)
        if callable(getter):
            try:
                from .core_reply_followup_guard import GROUP_MULTITARGET_EXTRA
                mt_bundle = getter(GROUP_MULTITARGET_EXTRA)
            except Exception:
                mt_bundle = None
            if isinstance(mt_bundle, Mapping):
                repaired_slot_events: set[int] = set()
                for slot in (mt_bundle.get("slots") or ()):
                    if not isinstance(slot, Mapping) or slot.get("recalled"):
                        continue
                    slot_locators = slot.get("image_locators") or ()
                    updated_locators = list(slot_locators)
                    slot_changed = False
                    for loc_idx, loc in enumerate(slot_locators):
                        if not isinstance(loc, _QuotedImages):
                            continue
                        slot_ev = loc.event
                        if slot_ev is None or slot_ev is event or id(slot_ev) in repaired_slot_events:
                            continue
                        slot_parts = tuple(getattr(getattr(slot_ev, "message_obj", None), "message", None) or ())
                        matching_replies = tuple(
                            p for p in slot_parts
                            if isinstance(p, Reply) and _identifier(p.id) == loc.message_id
                        )
                        if not matching_replies:
                            continue
                        repaired_slot_events.add(id(slot_ev))
                        slot_rep, slot_t1, slot_md5 = await _repair_reply_components(
                            slot_ev,
                            matching_replies,
                            context=context,
                            original_event_id=original.event_id,
                            application=application,
                            path_mappings=path_mappings,
                            track_event=event,
                        )
                        if slot_rep > 0:
                            repaired += slot_rep
                            tier1_count += slot_t1
                            local_md5_count += slot_md5
                            refreshed_embedded = tuple(
                                image_locator(i, item.file, item.url, is_sticker=is_qq_sticker_segment(item, None))
                                for i, item in enumerate(matching_replies[0].chain or ())
                                if isinstance(item, Image)
                            )
                            if refreshed_embedded:
                                updated_locators[loc_idx] = replace(loc, images=refreshed_embedded)
                                slot_changed = True
                    if slot_changed and isinstance(slot, dict):
                        slot["image_locators"] = tuple(updated_locators)

    if repaired:
        logger.info(
            "[CompanionV2] 已补齐引用图片用于本轮视觉上下文 count=%d tier1=%d local_md5=%d",
            repaired,
            tier1_count,
            local_md5_count,
        )
    return repaired


async def repair_quoted_bot_generated_images(event, prepared, *, application, native_context=None) -> int:
    """Backwards-compatible alias for :func:`repair_quoted_images_for_core_llm`."""
    return await repair_quoted_images_for_core_llm(
        event,
        prepared,
        application=application,
        native_context=native_context,
    )


def _identifier(value):
    if type(value) not in (str, int):
        return None
    value = str(value).strip()
    return value if value and value != "0" and len(value) <= 1024 else None


@dataclass(frozen=True)
class _QuotedImages:
    position: int
    message_id: str
    sender_id: str | None
    sent_at: int | None
    images: tuple
    event: object = field(repr=False, compare=False)
    client: object = field(repr=False, compare=False)

    @property
    def needs_lookup(self):
        # Telegram delivers the quoted message itself; there is no lookup to make.
        return self.client is not None and (
            not self.images or self.sender_id is None or self.needs_resolved_images)

    @property
    def needs_resolved_images(self):
        for image in self.images:
            if image.locator.startswith("base64://"):
                continue
            try:
                public_url(image.locator)
            except TaskError:
                return True
        return False


def direct_image_locators(locators):
    """Keep the direct attachments and drop every quoted reference.

    ``frozen_image_locators`` freezes attachments and quotes in one sequence so
    that explicit image tools keep AstrBot's component order.  Passive reaction
    collection must never read a quote: the model may not have seen that image
    at all, and a quote that still needs a lookup would otherwise take the
    sender's own attachment down with it.
    """
    return tuple(item for item in locators if not isinstance(item, _QuotedImages))


def recent_bare_image_locators(event) -> tuple[NativeImageLocator, ...]:
    """Return candidate locators from ``RecentBareImageCache`` attached to ``event``."""
    from .group_debounce import RECENT_BARE_IMAGE_EXTRA

    getter = getattr(event, "get_extra", None)
    payload = getter(RECENT_BARE_IMAGE_EXTRA) if callable(getter) else None
    if not isinstance(payload, dict):
        return ()
    raw_locators = payload.get("locators")
    if not isinstance(raw_locators, (list, tuple)):
        return ()
    normalized = []
    for item in raw_locators:
        if isinstance(item, NativeImageLocator) and not item.is_sticker:
            normalized.append(replace(item, position=len(normalized)))
            if len(normalized) >= MAX_INPUT_IMAGES:
                break
    return tuple(normalized)


async def attach_recent_bare_images_to_request(event, request, *, source_recalled=None) -> int:
    """Attach the latest same-speaker photo as temporary multimodal context.

    Load through the native image path before handing bytes to AstrBot.
    """
    from astrbot.core.agent.message import ImageURLPart, TextPart
    from companion_v2.conversation.native_tool_media import native_image_data
    from .group_debounce import RECENT_BARE_IMAGE_EXTRA

    if event is None or request is None:
        return 0
    getter = getattr(event, "get_extra", None)
    payload = getter(RECENT_BARE_IMAGE_EXTRA) if callable(getter) else None
    if not isinstance(payload, dict):
        return 0
    locators = recent_bare_image_locators(event)
    if not locators:
        return 0
    parts = getattr(request, "extra_user_content_parts", None)
    if parts is None:
        parts = []
        request.extra_user_content_parts = parts
    if not isinstance(parts, list):
        return 0

    image_id = "companion-recent-bare-image:0"
    if any(isinstance(part, ImageURLPart) and part.image_url.id == image_id for part in parts):
        return 0
    loaded = await load_native_image(locators[-1])
    if getter(RECENT_BARE_IMAGE_EXTRA) is not payload:
        return 0
    if source_recalled is not None and await source_recalled(payload["message_ids"][-1]):
        return 0
    url = f"data:{loaded.descriptor.mime_type};base64,{native_image_data(loaded)}"
    parts.append(ImageURLPart(image_url=ImageURLPart.ImageURL(url=url, id=image_id)).mark_as_temp())
    age_seconds = max(1, round(float(payload.get("age_seconds") or 1.0)))
    parts.append(TextPart(text=(
        f"[近期附图上下文] 当前发言人约 {age_seconds} 秒前发过这张图。"
        "本轮需要看图时可直接查看，改图时可用 reference_indices=[0]。"
    )).mark_as_temp())
    return 1


def frozen_image_locators(event, *, include_recent=False, include_multitarget=True):
    """Freeze current attachments and quotes, in AstrBot's attachment order."""
    images, quotes = [], []
    seen_quote_ids: set[str] = set()
    msg_obj = getattr(event, "message_obj", None)
    parts = tuple(getattr(msg_obj, "message", ()) or ())
    direct_image_count = sum(1 for part in parts if type(part) is Image)
    raw_image_segments = align_raw_image_segments(
        getattr(msg_obj, "raw_message", None), direct_image_count,
    )
    raw_image_idx = 0
    for position, part in enumerate(parts):
        if type(part) is Image:
            raw_seg = raw_image_segments[raw_image_idx] if raw_image_idx < len(raw_image_segments) else None
            raw_image_idx += 1
            images.append(image_locator(
                position, part.file, part.url,
                is_sticker=is_qq_sticker_segment(part, raw_seg),
            ))
        elif type(part) is Reply:
            identifier = _identifier(part.id)
            if identifier is None:
                continue
            raw_chain = tuple(part.chain or ())
            embedded = tuple(
                image_locator(index, item.file, item.url, is_sticker=is_qq_sticker_segment(item, None))
                for index, item in enumerate(raw_chain) if type(item) is Image
            )
            sender, client = _identifier(part.sender_id), None
            platform = event_platform_name(event)
            if platform == "discord":
                if not embedded:
                    continue
                if sender == str(event.client.user.id):
                    sender = event_account_id(event)
            elif platform != "telegram":
                if raw_chain and not embedded:
                    # Host already populated Reply.chain with zero Image components;
                    # do not fabricate a phantom image quote for pure-text replies.
                    continue
                client = OneBotClient(event)
            elif not embedded:
                continue
            elif sender == event.client.token.partition(":")[0]:
                # The route names this bot by its platform instance, not by its public Telegram ID.
                sender = event_account_id(event)
            # AstrBot's Telegram quote carries the receive time, not when the original was sent.
            quotes.append(_QuotedImages(position, identifier, sender,
                part.time if client is not None and type(part.time) is int and part.time > 0 else None,
                embedded, event, client))
            seen_quote_ids.add(identifier)
    if include_multitarget:
        getter = getattr(event, "get_extra", None)
        if callable(getter):
            try:
                from .core_reply_followup_guard import GROUP_MULTITARGET_EXTRA
                mt_bundle = getter(GROUP_MULTITARGET_EXTRA)
            except Exception:
                mt_bundle = None
            if isinstance(mt_bundle, dict) or hasattr(mt_bundle, "get"):
                next_pos = max(
                    (getattr(item, "position", -1) for item in (*images, *quotes)),
                    default=-1,
                ) + 1
                for slot in (mt_bundle.get("slots") or ()):
                    if not hasattr(slot, "get") or slot.get("recalled"):
                        continue
                    for loc in (slot.get("image_locators") or ()):
                        if not isinstance(loc, _QuotedImages):
                            continue
                        if loc.message_id in seen_quote_ids:
                            continue
                        seen_quote_ids.add(loc.message_id)
                        quotes.append(replace(loc, position=next_pos))
                        next_pos += 1
    if images or quotes:
        return (*images, *quotes)
    # When this message carries neither direct images nor replies, expose any
    # same-speaker unconsumed bare images captured within the 45s window.
    return recent_bare_image_locators(event) if include_recent else ()


def _quote_sender(context, sender):
    if (sender is None or context.scope.kind is ScopeKind.PRIVATE
            and sender not in (context.scope.native_scope_id, context.scope.account_id)):
        raise TaskError("host_quote_scope_mismatch", "quoted sender does not belong to this conversation")


def _raw_message_image_md5s(raw) -> tuple[str | None, ...]:
    """Return per-image-segment bare MD5s from a verified OneBot message payload."""
    if not isinstance(raw, dict):
        return ()
    parts = raw.get("message")
    if not isinstance(parts, list):
        return ()
    result = []
    for seg in parts:
        if not isinstance(seg, dict) or seg.get("type") != "image":
            continue
        data = seg.get("data")
        if not isinstance(data, dict):
            continue
        md5_hex = extract_bare_image_md5(data.get("file")) or extract_bare_image_md5(data.get("file_id"))
        result.append(md5_hex)
    return tuple(result)


async def _quoted_images(quote, context, check, *, app=None):
    try:
        return await _resolve_quoted_images(quote, context, check, app=app)
    except TaskError:
        raise
    except asyncio.TimeoutError:
        raise TaskError("host_quote_timeout", "quoted image lookup did not complete in time") from None
    except Exception:
        raise TaskError("host_quote_unavailable", "original quoted images could not be verified") from None


async def _resolve_quoted_images(quote, context, check, *, app=None):
    sender, sent_at, images = quote.sender_id, quote.sent_at, quote.images
    resolve_from_original = not images or quote.needs_resolved_images
    fallback_md5s: tuple[str | None, ...] = ()
    if quote.needs_lookup:
        await check()
        if OneBotClient._resolve_call_action(quote.event) != quote.client._call_action:
            raise TaskError("host_quote_account_changed", "the original quote connection changed")
        raw = await _onebot_get_msg(quote.client._call_action, quote.event, quote.message_id, timeout=10.0)
        if not isinstance(raw, dict):
            raise TaskError("host_quote_unavailable", "the referenced message could not be read")
        raw_sender_obj = raw.get("sender")
        sender = _identifier(raw_sender_obj.get("user_id") if isinstance(raw_sender_obj, Mapping) else None)
        if sender is None:
            sender = _identifier(raw.get("user_id"))
        _quote_sender(context, sender)
        if context.scope.kind is ScopeKind.PRIVATE and sender == context.scope.account_id:
            # Outgoing get_msg.user_id identifies the bot, not the recipient.
            # Confirm this exact message in the original peer's scoped history,
            # supporting both NapCat (message_seq) and SnowLuma (message_id).
            peer_int = parse_signed_int(context.scope.native_scope_id)
            msg_int = parse_signed_int(quote.message_id)
            primary_params = {
                "self_id": context.scope.account_id,
                "user_id": context.scope.native_scope_id,
                "message_seq": quote.message_id,
                "count": 1,
                "reverse_order": False,
                "parse_mult_msg": True,
            }
            fallback_params = {
                "self_id": context.scope.account_id,
                "user_id": peer_int if peer_int is not None else context.scope.native_scope_id,
                "message_id": msg_int if msg_int is not None else quote.message_id,
                "count": 1,
                "reverse_order": False,
            }

            async def _call_history(action, params):
                return await asyncio.wait_for(quote.client.call(action, params), timeout=10)

            record, _records = await fetch_onebot_history_record(
                _call_history,
                "get_friend_msg_history",
                expected_message_id=quote.message_id,
                primary_params=primary_params,
                fallback_params=fallback_params,
            )
            if not isinstance(record, dict):
                raise TaskError("host_quote_scope_mismatch", "the outgoing quote has no original peer binding")
            raw = record
        expected_kind = context.scope.kind.value
        if (_identifier(raw.get("message_id")) != quote.message_id
                or raw.get("message_type") != expected_kind
                or raw.get("self_id") is not None and _identifier(raw["self_id"]) != context.scope.account_id
                or expected_kind == "group" and _identifier(raw.get("group_id")) != context.scope.native_scope_id
                or expected_kind == "private" and raw.get("group_id") not in (None, "", 0, "0")
                or (expected_kind == "private" and sender == context.scope.account_id
                    and raw.get("target_id") is not None
                    and _identifier(raw["target_id"]) != context.scope.native_scope_id)
                or raw.get("anonymous") is not None or raw.get("sub_type") == "anonymous"
                or _identifier(raw.get("sender", {}).get("user_id")) != sender
                or raw.get("user_id") is not None and _identifier(raw["user_id"]) != sender
                or quote.sender_id is not None and quote.sender_id != sender):
            raise TaskError("host_quote_scope_mismatch", "quote is not the requested message in the original route")
        if OneBotClient._resolve_call_action(quote.event) != quote.client._call_action:
            raise TaskError("host_quote_account_changed", "the original quote connection changed")
        await check()
        raw_segments = _extract_onebot_raw_image_segments(raw, max_items=MAX_INPUT_IMAGES + 1)
        if len(raw_segments) > MAX_INPUT_IMAGES:
            raise TaskError("host_image_limit", "quoted images exceed the image intake budget")
        fallback_md5s = tuple(seg.md5 for seg in raw_segments)
        record_followup_quoted_message_ids(quote.event, (quote.message_id,))
        record_followup_quoted_image_hashes(quote.event, md5s=fallback_md5s)
        if resolve_from_original:
            raw_references = [
                seg.url or seg.file_ref or seg.file_id or seg.base64_data
                for seg in raw_segments
                if (seg.url or seg.file_ref or seg.file_id or seg.base64_data)
            ]
            resolved = await ImageResolver(quote.event, quote.client).resolve_for_llm(raw_references)
            if len(resolved) >= len(raw_references) and len(raw_references) == len(raw_segments):
                images = tuple(
                    NativeImageLocator(
                        index,
                        value,
                        host_resolved=True,
                        is_sticker=(raw_segments[index].is_sticker if index < len(raw_segments) else False),
                    )
                    for index, value in enumerate(resolved)
                )
            else:
                path_mappings = _read_host_path_mappings(quote.event)
                raw_set = set(raw_references)
                resolved_set = set(resolved)
                extra_resolved_iter = iter(item for item in resolved if item not in raw_set)
                rebuilt = []
                recall_checked = False
                for seg in raw_segments:
                    primary_ref = seg.url or seg.file_ref or seg.file_id or seg.base64_data
                    if primary_ref and primary_ref in resolved_set:
                        rebuilt.append(NativeImageLocator(len(rebuilt), primary_ref, host_resolved=True, is_sticker=seg.is_sticker))
                        continue
                    if seg.base64_data:
                        if seg.base64_data.lower().startswith("base64://"):
                            rebuilt.append(NativeImageLocator(len(rebuilt), seg.base64_data, host_resolved=True, is_sticker=seg.is_sticker))
                            continue
                        decoded = await asyncio.to_thread(_decode_base64_image_bytes, seg.base64_data)
                        if decoded is not None:
                            rebuilt.append(_LocalRecoveredImage(len(rebuilt), decoded))
                            continue
                    lookup_ref = seg.file_ref or seg.file_id or seg.url
                    resolved_img = None
                    if lookup_ref:
                        resolved_img = await _resolve_onebot_image_ref(
                            quote.client._call_action,
                            quote.event,
                            lookup_ref,
                            path_mappings=path_mappings,
                        )
                    if resolved_img is not None:
                        rebuilt.append(_LocalRecoveredImage(len(rebuilt), resolved_img))
                        continue
                    if (
                        sender == context.scope.account_id
                        and app is not None
                        and seg.md5 is not None
                    ):
                        if not recall_checked:
                            app.messages.recalls.check(context.scope, quote.message_id, sender)
                            recall_checked = True
                        recovered = await asyncio.to_thread(
                            find_session_bot_sent_image_by_md5,
                            app,
                            context,
                            seg.md5,
                            allow_role_catalog_fallback=True,
                            event=quote.event,
                        )
                        if recovered is not None:
                            rebuilt.append(_LocalRecoveredImage(len(rebuilt), recovered))
                            continue
                    next_resolved = next(extra_resolved_iter, None)
                    if next_resolved is not None:
                        rebuilt.append(NativeImageLocator(len(rebuilt), next_resolved, host_resolved=True, is_sticker=seg.is_sticker))
                images = tuple(rebuilt)
        sent_at = raw.get("time") if type(raw.get("time")) is int and raw["time"] > 0 else sent_at
    _quote_sender(context, sender)
    recovered_hashes = tuple(
        item.image.descriptor.content_hash
        for item in images
        if isinstance(item, _LocalRecoveredImage)
        and isinstance(getattr(getattr(item.image, "descriptor", None), "content_hash", None), str)
    )
    if recovered_hashes:
        record_followup_quoted_image_hashes(quote.event, sha256s=recovered_hashes)
    return images, {"origin": "quoted_message", "original_message_id": quote.message_id,
                    "original_sender": sender, "sent_at_unix": sent_at, "component_position": quote.position}, fallback_md5s


def bind_native_quoted_image_sources(application):
    """Keep stored quote attribution and withdrawals valid at every source read."""
    guard = getattr(application, "_native_quoted_image_guard", None)
    if guard is not None and not guard.closed:
        return guard

    def validate(record, at):
        document = json.loads(record.payload)
        context = TaskContext.restore(document["context"])
        if (record.reference.owner != QUOTED_IMAGE_OWNER or record.reference.scope != context.scope
                or record.audience != context.audience or record.content_hash != digest(record.payload)
                or record.reference.source_id != "core-attachments-" + digest([context.key, document["event_id"]])
                or len(document["images"]) != len(document["image_sources"])):
            raise TaskError("native_image_context_changed", "the original native quote attribution changed")
        require(application.tasks.check_context_access(context, action="conversation.reply", observed_at=at))
        application.messages.recalls.check(context.scope, document["event_id"], context.actor.principal.native_account_id)
        for source in document["image_sources"]:
            if source["origin"] == "quoted_message":
                _quote_sender(context, source["original_sender"])
                application.messages.recalls.check(context.scope, source["original_message_id"], source["original_sender"])

    guard = bind(application.runtime, QUOTED_IMAGE_OWNER, validate)
    application._native_quoted_image_guard = guard
    return guard


async def prepare_native_input_images(session, wrapper):
    if not session.image_locators:
        return
    async def authorize():
        await session.authorize(wrapper)
        from .group_debounce import RECENT_BARE_IMAGE_EXTRA
        payload = session.event.get_extra(RECENT_BARE_IMAGE_EXTRA)
        if payload:
            recalls = session.application.messages.recalls
            message_id = payload["message_ids"][-1]
            sender_id = session.prepared["native_input"].principal.native_account_id
            await asyncio.to_thread(recalls.check, session.context.scope, message_id, sender_id)
    await _capture_native_images(session.application, session.prepared, session.image_locators,
                                 turn_id=session.turn_id, authorize_async=authorize)


async def capture_native_input_images(application, prepared, image_locators, *, authorize):
    """Capture an admitted input asynchronously, including all SQL and checks."""
    # Reply-id lookup belongs to the model's explicit image tool need. Passive
    # collection must not duplicate core get_msg parsing or publish half a turn.
    # A quote that still needs a lookup only disqualifies itself: the sender's
    # own attachments are already frozen and stay collectable on their own.
    locators = direct_image_locators(image_locators)
    if not locators:
        return None
    return await _capture_native_images(application, prepared, locators,
        turn_id=prepared.get("turn_id") or "core-reply:" + digest([prepared["context"].key, prepared["event_id"]]),
        authorize_sync=authorize)


async def _capture_native_images(app, prepared, locators, *, turn_id, authorize_sync=None, authorize_async=None):
    if not locators:
        return None
    context, original = prepared["context"], prepared.get("native_input")
    if (original is None or original.principal != context.actor.principal or original.route.scope != context.scope
            or original.role != context.role_binding.role or original.recipients != context.audience):
        raise TaskError("native_image_context_changed", "native images require their original verified input")

    async def check():
        if authorize_async is not None:
            await authorize_async()
        if authorize_sync is not None:
            await asyncio.to_thread(authorize_sync)

    bind_native_quoted_image_sources(app)
    await check()
    previous = await asyncio.to_thread(native_input_images, app.messages, context, turn_id, optional=True)
    if previous is not None:
        await asyncio.to_thread(app.messages._read_source, previous.source, context, previous.capability, app.tasks.now())
        return previous
    images, provenance = [], []
    for locator in locators:
        fallback_md5s: tuple[str | None, ...] = ()
        if isinstance(locator, _QuotedImages):
            if locator.message_id == original.event_id:
                raise TaskError("quote_original_cycle", "an input cannot quote itself")
            references, attribution, fallback_md5s = await _quoted_images(locator, context, check, app=app)
            app.messages.recalls.check(context.scope, attribution["original_message_id"], attribution["original_sender"])
        else:
            references, attribution = (locator,), {"origin": "attachment", "component_position": locator.position}
        if len(images) + len(references) > MAX_INPUT_IMAGES:
            raise TaskError("host_image_limit", "native attachments exceed the image intake budget")
        for ref_idx, item in enumerate(references):
            if isinstance(item, _LocalRecoveredImage):
                loaded = await asyncio.to_thread(inspect_image, item.image.content, len(images))
            else:
                try:
                    loaded = await load_native_image(replace(item, position=len(images)))
                except TaskError as error:
                    if (error.code == "host_image_fetch_failed"
                            and attribution.get("origin") == "quoted_message"
                            and attribution.get("original_sender") == context.scope.account_id
                            and ref_idx < len(fallback_md5s)
                            and fallback_md5s[ref_idx] is not None):
                        recovered = await asyncio.to_thread(
                            find_session_bot_sent_image_by_md5,
                            app,
                            context,
                            fallback_md5s[ref_idx],
                            allow_role_catalog_fallback=True,
                            event=getattr(locator, "event", None),
                        )
                        if recovered is not None:
                            loaded = await asyncio.to_thread(inspect_image, recovered.content, len(images))
                        else:
                            raise
                    else:
                        raise
            images.append(loaded)
            provenance.append({**attribution, "quoted_by": original.principal.native_account_id,
                               "position": len(provenance)})
    if not images:
        return None
    images = tuple(images)
    await check()
    identifier = "core-attachments-" + digest([context.key, original.event_id])
    quoted = any(source["origin"] == "quoted_message" for source in provenance)
    reference = SourceRef(identifier, QUOTED_IMAGE_OWNER if quoted else "conversation.native_attachments", context.scope,
                          VersionRef(identifier, 1), original.at)
    payload = encode({"kind": "native_image_input", "text": original.text,
                      "images": [image.descriptor for image in images], "image_sources": provenance,
                      "event_id": original.event_id, "context": context})
    event = ImageConversationEvent(original.event_id, original.principal, original.route.scope, reference,
        "text", digest(payload), original.at, images=tuple(image.descriptor for image in images))
    document = {"context_key": context.key, "event_json": encode(event), "event_hash": digest(event),
                "turn_id": turn_id}

    def publish():
        if authorize_sync is not None:
            authorize_sync()
        with app.runtime.transaction() as connection:
            previous = native_input_images(app.messages, context, turn_id, optional=True)
            if previous is not None:
                return previous
            app.messages.recalls.check(context.scope, original.event_id, original.principal.native_account_id)
            require(app.messages.sources.publish(SourceRecord(reference, context.audience, digest(payload), payload),
                                                 observed_at=app.tasks.now()))
            app.messages.images.publish(context, event, images)
            connection.execute("INSERT INTO runtime_metadata(key, value) VALUES (?, ?) ON CONFLICT(key) DO NOTHING",
                               ("astrbot.core-input-images." + digest(turn_id), encode(document)))
        return native_input_images(app.messages, context, turn_id)

    return await asyncio.to_thread(publish)


# ---------------------------------------------------------------------------
# Layered historical multi-image visual budget:
# - Active tier (most recent 3 images): HD up to 640px (configurable up to 1024px)
# - Thumbnail tier (4th-6th historical images): downscaled to 128px
# - Evicted tier (beyond 6-image quota): degraded to lossless text description
# - Strict image/text mutual exclusion + deferred lazy PIL/Base64 encoding
# ---------------------------------------------------------------------------

DEFAULT_LAYERED_IMAGE_ACTIVE_LIMIT = 3
DEFAULT_LAYERED_IMAGE_THUMBNAIL_LIMIT = 3
DEFAULT_LAYERED_IMAGE_ACTIVE_MAX_EDGE = 640
MIN_LAYERED_IMAGE_ACTIVE_MAX_EDGE = 256
MAX_LAYERED_IMAGE_ACTIVE_MAX_EDGE = 1024
DEFAULT_LAYERED_IMAGE_THUMBNAIL_MAX_EDGE = 128
MIN_LAYERED_IMAGE_THUMBNAIL_MAX_EDGE = 64
MAX_LAYERED_IMAGE_THUMBNAIL_MAX_EDGE = 256
DEFERRED_IMAGE_URI_PREFIX = "pc-deferred-image://"
_DATA_IMAGE_URI_RE = re.compile(
    r"^data:(image/[a-zA-Z0-9.+-]+);base64,([A-Za-z0-9+/=\r\n]+)$",
    re.IGNORECASE,
)
_INLINE_IMAGE_PLACEHOLDER_RE = re.compile(
    r"(?:\[图片(?:\s*\d+)?(?:\s*[:：]\s*[^\]\r\n]*)?\]|【图片(?:\s*\d+)?(?:\s*[:：]\s*[^】\r\n]*)?】)"
)
_LAYERED_ENCODE_CACHE_MAX = 256
VISUAL_BYTE_CACHE_MAX_BYTES = 64 * 1024 * 1024  # 64 MiB bounded LRU byte budget


class VisualByteCache:
    """Thread-safe 64 MiB byte-bounded LRU cache for encoded wire images."""

    def __init__(
        self,
        *,
        max_bytes: int = VISUAL_BYTE_CACHE_MAX_BYTES,
        max_entries: int = _LAYERED_ENCODE_CACHE_MAX,
    ) -> None:
        self.max_bytes = max(1024, int(max_bytes))
        self.max_entries = max(1, int(max_entries))
        self._lock = threading.RLock()
        self._entries: OrderedDict[tuple[str, int], tuple[tuple[str, int, int, int], int]] = OrderedDict()
        self._current_bytes = 0
        self._hits = 0
        self._misses = 0
        self._evictions = 0

    @staticmethod
    def _estimate_entry_bytes(value: tuple[str, int, int, int]) -> int:
        data_url, _w, _h, raw_bytes = value
        return max(len(data_url.encode("ascii", errors="ignore")), max(0, int(raw_bytes)))

    @property
    def current_bytes(self) -> int:
        with self._lock:
            return self._current_bytes

    def get(self, key: tuple[str, int], default=None):
        with self._lock:
            item = self._entries.get(key)
            if item is None:
                self._misses += 1
                return default
            self._hits += 1
            self._entries.move_to_end(key)
            return item[0]

    def __setitem__(self, key: tuple[str, int], value: tuple[str, int, int, int]) -> None:
        size = self._estimate_entry_bytes(value)
        with self._lock:
            existing = self._entries.pop(key, None)
            if existing is not None:
                self._current_bytes -= existing[1]
            if size > self.max_bytes:
                return
            self._entries[key] = (value, size)
            self._current_bytes += size
            self._entries.move_to_end(key)
            while (
                len(self._entries) > self.max_entries
                or self._current_bytes > self.max_bytes
            ) and self._entries:
                _, (_, evicted_size) = self._entries.popitem(last=False)
                self._current_bytes = max(0, self._current_bytes - evicted_size)
                self._evictions += 1

    def move_to_end(self, key: tuple[str, int]) -> None:
        with self._lock:
            if key in self._entries:
                self._entries.move_to_end(key)

    def popitem(self, last: bool = True):
        with self._lock:
            key, (val, size) = self._entries.popitem(last=last)
            self._current_bytes = max(0, self._current_bytes - size)
            self._evictions += 1
            return key, val

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()
            self._current_bytes = 0

    def __len__(self) -> int:
        with self._lock:
            return len(self._entries)

    def update_max_bytes(self, max_bytes: int) -> None:
        """Hot-resize byte budget from 5-tier performance tuning, evicting LRU tail if needed."""
        new_cap = max(1024, int(max_bytes))
        with self._lock:
            self.max_bytes = new_cap
            while self._current_bytes > self.max_bytes and self._entries:
                _, (_, evicted_size) = self._entries.popitem(last=False)
                self._current_bytes = max(0, self._current_bytes - evicted_size)
                self._evictions += 1

    def stats(self) -> dict[str, int]:
        with self._lock:
            return {
                "entries": len(self._entries),
                "current_bytes": self._current_bytes,
                "max_bytes": self.max_bytes,
                "max_entries": self.max_entries,
                "hits": self._hits,
                "misses": self._misses,
                "evictions": self._evictions,
            }


_LAYERED_ENCODE_CACHE = VisualByteCache()


def resize_visual_byte_cache_mb(cache_mb: int) -> int:
    """Resize the process-wide LRU visual byte cache in megabytes (returns new max_bytes)."""
    max_bytes = max(1, int(cache_mb)) * 1024 * 1024
    _LAYERED_ENCODE_CACHE.update_max_bytes(max_bytes)
    return max_bytes


def clear_visual_byte_cache() -> None:
    """Clear the process-wide 64 MiB LRU visual byte cache."""
    _LAYERED_ENCODE_CACHE.clear()


def visual_byte_cache_stats() -> dict[str, int]:
    """Return telemetry for the process-wide 64 MiB LRU visual byte cache."""
    return _LAYERED_ENCODE_CACHE.stats()


@dataclass(frozen=True)
class LayeredImageBudgetPolicy:
    """Configuration for tiered multi-image decay, mutual exclusion, and lazy encoding."""

    enabled: bool = True
    active_image_limit: int = DEFAULT_LAYERED_IMAGE_ACTIVE_LIMIT
    thumbnail_image_limit: int = DEFAULT_LAYERED_IMAGE_THUMBNAIL_LIMIT
    active_max_edge: int = DEFAULT_LAYERED_IMAGE_ACTIVE_MAX_EDGE
    thumbnail_max_edge: int = DEFAULT_LAYERED_IMAGE_THUMBNAIL_MAX_EDGE

    def __post_init__(self) -> None:
        if type(self.enabled) is not bool:
            raise ValueError("layered_image_decay_enabled must be a boolean")
        if type(self.active_image_limit) is not int or not 0 <= self.active_image_limit <= 32:
            raise ValueError("active_image_limit must be an integer in 0..32")
        if type(self.thumbnail_image_limit) is not int or not 0 <= self.thumbnail_image_limit <= 32:
            raise ValueError("thumbnail_image_limit must be an integer in 0..32")
        if (
            type(self.active_max_edge) is not int
            or not MIN_LAYERED_IMAGE_ACTIVE_MAX_EDGE <= self.active_max_edge <= MAX_LAYERED_IMAGE_ACTIVE_MAX_EDGE
        ):
            raise ValueError(
                f"layered_image_active_max_edge must be an integer in "
                f"{MIN_LAYERED_IMAGE_ACTIVE_MAX_EDGE}..{MAX_LAYERED_IMAGE_ACTIVE_MAX_EDGE}"
            )
        if (
            type(self.thumbnail_max_edge) is not int
            or not MIN_LAYERED_IMAGE_THUMBNAIL_MAX_EDGE <= self.thumbnail_max_edge <= MAX_LAYERED_IMAGE_THUMBNAIL_MAX_EDGE
        ):
            raise ValueError(
                f"thumbnail_max_edge must be an integer in "
                f"{MIN_LAYERED_IMAGE_THUMBNAIL_MAX_EDGE}..{MAX_LAYERED_IMAGE_THUMBNAIL_MAX_EDGE}"
            )

    @property
    def total_image_limit(self) -> int:
        return self.active_image_limit + self.thumbnail_image_limit


def parse_layered_image_budget_policy(
    config: Any = None,
    *,
    strict: bool = False,
) -> LayeredImageBudgetPolicy:
    """Parse ``media.layered_image_decay_enabled`` and active edge cap from plugin config."""
    if isinstance(config, LayeredImageBudgetPolicy):
        return config
    if type(config) is bool:
        return LayeredImageBudgetPolicy(enabled=config)
    if not isinstance(config, Mapping):
        return LayeredImageBudgetPolicy()
    media = config.get("media")
    if media is None:
        return LayeredImageBudgetPolicy()
    if not isinstance(media, Mapping):
        if strict:
            raise ValueError("media config section must be a mapping")
        return LayeredImageBudgetPolicy()

    raw_enabled = media.get("layered_image_decay_enabled", True)
    raw_active_edge = media.get("layered_image_active_max_edge", DEFAULT_LAYERED_IMAGE_ACTIVE_MAX_EDGE)
    if strict:
        if type(raw_enabled) is not bool:
            raise ValueError("media.layered_image_decay_enabled must be a boolean")
        if type(raw_active_edge) is not int:
            raise ValueError("media.layered_image_active_max_edge must be an integer")
        return LayeredImageBudgetPolicy(
            enabled=raw_enabled,
            active_max_edge=raw_active_edge,
        )

    enabled = raw_enabled if type(raw_enabled) is bool else True
    active_edge = (
        raw_active_edge
        if (
            type(raw_active_edge) is int
            and MIN_LAYERED_IMAGE_ACTIVE_MAX_EDGE <= raw_active_edge <= MAX_LAYERED_IMAGE_ACTIVE_MAX_EDGE
        )
        else DEFAULT_LAYERED_IMAGE_ACTIVE_MAX_EDGE
    )
    return LayeredImageBudgetPolicy(enabled=enabled, active_max_edge=active_edge)


@dataclass(frozen=True, slots=True)
class DeferredImagePlaceholder:
    """Lightweight placeholder deferring PIL resize & Base64 encoding until budget selection."""

    image_id: str
    source: bytes | Path | Callable[[], bytes] = field(repr=False)
    mime_type: str = "image/jpeg"
    description: str = ""
    width: int | None = None
    height: int | None = None
    uri: str = ""

    def load_bytes(self) -> bytes:
        src = self.source
        if isinstance(src, (bytes, bytearray)):
            return bytes(src)
        if isinstance(src, Path):
            return src.read_bytes()
        if callable(src):
            data = src()
            if not isinstance(data, (bytes, bytearray)):
                raise TypeError("deferred image loader must return bytes")
            return bytes(data)
        raise TypeError("unsupported deferred image source")


class DeferredImageRegistry:
    """Per-request registry mapping lightweight ``pc-deferred-image://`` URIs to placeholders."""

    def __init__(self) -> None:
        self._items: dict[str, DeferredImagePlaceholder] = {}

    def register(
        self,
        source: bytes | Path | Callable[[], bytes],
        *,
        image_id: str = "",
        mime_type: str = "image/jpeg",
        description: str = "",
        width: int | None = None,
        height: int | None = None,
    ) -> str:
        token = uuid4().hex
        uri = f"{DEFERRED_IMAGE_URI_PREFIX}{token}"
        self._items[uri] = DeferredImagePlaceholder(
            image_id=image_id or token,
            source=source,
            mime_type=mime_type,
            description=description,
            width=width,
            height=height,
            uri=uri,
        )
        return uri

    def get(self, uri: str) -> DeferredImagePlaceholder | None:
        return self._items.get(uri)

    def __len__(self) -> int:
        return len(self._items)


_ACTIVE_DEFERRED_IMAGE_REGISTRY: ContextVar[DeferredImageRegistry | None] = ContextVar(
    "_companion_v2_deferred_image_registry",
    default=None,
)


@contextmanager
def deferred_image_scope(registry: DeferredImageRegistry | None = None):
    """Bind a :class:`DeferredImageRegistry` for the current request/projection scope."""
    active = registry if registry is not None else DeferredImageRegistry()
    token = _ACTIVE_DEFERRED_IMAGE_REGISTRY.set(active)
    try:
        yield active
    finally:
        _ACTIVE_DEFERRED_IMAGE_REGISTRY.reset(token)


@dataclass(frozen=True)
class LayeredImageBudgetStats:
    """Observability metrics for one layered multi-image budget pass."""

    total_images: int = 0
    hd_images: int = 0
    thumbnail_images: int = 0
    evicted_images: int = 0
    captions_stripped: int = 0
    captions_restored: int = 0
    pil_downscale_calls: int = 0
    pil_encode_calls: int = 0
    evicted_pil_encode_calls: int = 0
    lazy_loads_performed: int = 0
    lazy_loads_skipped: int = 0
    output_image_bytes: int = 0
    estimated_tokens_after: int = 0
    changed: bool = False


def estimate_visual_tokens(width: int, height: int) -> int:
    """Estimate vision tokens using the standard 512px tile budget (85 + 170 * tiles)."""
    if width <= 0 or height <= 0:
        return 0
    tiles_x = max(1, math.ceil(width / 512))
    tiles_y = max(1, math.ceil(height / 512))
    return 85 + 170 * tiles_x * tiles_y


def strip_redundant_image_captions(
    text: str,
    *,
    keep_indices: frozenset[int] = frozenset(),
) -> tuple[str, int]:
    """Strip inline ``[图片：...]`` placeholders except those explicitly retained by index."""
    if not text or ("图片" not in text):
        return text, 0
    matches = list(_INLINE_IMAGE_PLACEHOLDER_RE.finditer(text))
    if not matches:
        return text, 0
    pieces: list[str] = []
    cursor = 0
    stripped = 0
    for idx, match in enumerate(matches):
        pieces.append(text[cursor:match.start()])
        if idx in keep_indices:
            pieces.append(match.group(0))
        else:
            stripped += 1
        cursor = match.end()
    pieces.append(text[cursor:])
    if not stripped:
        return text, 0
    raw = "".join(pieces)
    lines = [re.sub(r"[ \t]{2,}", " ", line).strip() for line in raw.splitlines()]
    collapsed: list[str] = []
    for line in lines:
        if line:
            collapsed.append(line)
        elif collapsed and collapsed[-1] != "":
            collapsed.append("")
    while collapsed and collapsed[-1] == "":
        collapsed.pop()
    return "\n".join(collapsed), stripped


def format_evicted_image_caption(description: str = "") -> str:
    """Format a lossless text placeholder for an image evicted beyond the visual quota."""
    cleaned = " ".join(str(description or "").split()).strip()
    if not cleaned:
        return "[图片]"
    if cleaned.startswith(("[图片", "【图片")):
        return cleaned
    return f"[图片：{cleaned}]"


def _msg_attr(obj: Any, name: str, default: Any = None) -> Any:
    if isinstance(obj, Mapping):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _clone_part_with_text(part: Any, text: str) -> Any:
    if isinstance(part, Mapping):
        cloned = dict(part)
        cloned["text"] = text
        return cloned
    model_copy = getattr(part, "model_copy", None)
    if callable(model_copy):
        cloned = model_copy(update={"text": text})
        private = getattr(part, "__pydantic_private__", None)
        if private:
            cloned.__pydantic_private__ = dict(private)
        return cloned
    return part


def _make_text_part(sample_message: Any, text: str) -> Any:
    if isinstance(sample_message, Mapping):
        return {"type": "text", "text": text}
    from astrbot.core.agent.message import TextPart

    return TextPart(text=text)


def _make_image_part(sample_message: Any, original_part: Any, data_url: str, *, image_id: str | None = None) -> Any:
    if isinstance(sample_message, Mapping):
        if isinstance(original_part, Mapping):
            img_obj = original_part.get("image_url")
            updated_img = dict(img_obj) if isinstance(img_obj, Mapping) else {}
            updated_img["url"] = data_url
            if image_id and "id" not in updated_img:
                updated_img["id"] = image_id
            cloned = dict(original_part)
            cloned["type"] = "image_url"
            cloned["image_url"] = updated_img
            return cloned
        entry: dict[str, Any] = {"url": data_url}
        if image_id:
            entry["id"] = image_id
        return {"type": "image_url", "image_url": entry}

    from astrbot.core.agent.message import ImageURLPart

    if isinstance(original_part, ImageURLPart):
        updated_inner = original_part.image_url.model_copy(update={"url": data_url})
        cloned = original_part.model_copy(update={"image_url": updated_inner})
        private = getattr(original_part, "__pydantic_private__", None)
        if private:
            cloned.__pydantic_private__ = dict(private)
        return cloned
    return ImageURLPart(image_url=ImageURLPart.ImageURL(url=data_url, id=image_id or None))


def _clone_message_content(message: Any, content: Any) -> Any:
    if isinstance(message, Mapping):
        cloned = dict(message)
        cloned["content"] = content
        return cloned
    model_copy = getattr(message, "model_copy", None)
    if callable(model_copy):
        cloned = model_copy(update={"content": content})
        private = getattr(message, "__pydantic_private__", None)
        if private:
            cloned.__pydantic_private__ = dict(private)
        return cloned
    return message


def _extract_image_part_info(
    part: Any,
    registry: DeferredImageRegistry | None,
) -> tuple[bool, str, DeferredImagePlaceholder | None, str]:
    """Identify an image content part and return ``(is_image, url, placeholder, description)``."""
    if isinstance(part, DeferredImagePlaceholder):
        return True, part.uri, part, part.description
    if _msg_attr(part, "type") != "image_url":
        return False, "", None, ""
    image_url = _msg_attr(part, "image_url")
    if isinstance(image_url, str):
        url = image_url
        desc = str(_msg_attr(part, "description", "") or _msg_attr(part, "caption", "") or "")
    else:
        url = str(_msg_attr(image_url, "url", "") or "")
        desc = str(
            _msg_attr(part, "description", "")
            or _msg_attr(part, "caption", "")
            or _msg_attr(image_url, "description", "")
            or _msg_attr(image_url, "caption", "")
            or ""
        )
    placeholder = None
    if url.startswith(DEFERRED_IMAGE_URI_PREFIX) and registry is not None:
        placeholder = registry.get(url)
        if placeholder is not None and not desc:
            desc = placeholder.description
    return True, url, placeholder, desc


def _compress_image_bytes_for_budget(raw: bytes, max_dimension: int) -> tuple[bytes, str]:
    """Reuse the existing Pillow downscaler in ``core_reply_image_review_gate``."""
    from .core_reply_image_review_gate import _maybe_downscale

    return _maybe_downscale(raw, max_dimension)


def _probe_image_size(raw: bytes) -> tuple[int, int] | None:
    try:
        from PIL import Image as PILImage

        with PILImage.open(io.BytesIO(raw)) as img:
            return int(img.size[0]), int(img.size[1])
    except Exception:
        return None


def _decode_data_uri(uri: str) -> tuple[bytes, str] | None:
    match = _DATA_IMAGE_URI_RE.fullmatch(uri.strip())
    if match is None:
        return None
    mime = match.group(1).lower()
    payload = match.group(2)
    try:
        return base64.b64decode(payload, validate=False), mime
    except Exception:
        return None


def _materialize_retained_image(
    *,
    url: str,
    placeholder: DeferredImagePlaceholder | None,
    max_edge: int,
    use_cache: bool,
) -> tuple[str, int, int, int, bool, bool, bool]:
    """Materialize one retained image at ``max_edge`` (0 = no downscale).

    Returns ``(data_url, width, height, byte_count, did_downscale_call, did_pil_encode, did_lazy_load)``.
    """
    did_lazy_load = False
    raw: bytes | None = None
    mime = "image/jpeg"
    known_dims: tuple[int, int] | None = None
    original_data_url: str | None = None

    if placeholder is not None:
        raw = placeholder.load_bytes()
        did_lazy_load = True
        mime = placeholder.mime_type or mime
        if (
            type(placeholder.width) is int
            and type(placeholder.height) is int
            and placeholder.width > 0
            and placeholder.height > 0
        ):
            known_dims = (placeholder.width, placeholder.height)
    else:
        decoded = _decode_data_uri(url)
        if decoded is None:
            # Remote http(s) URL or non-data URI: keep as-is without blocking network I/O.
            est_edge = max_edge if max_edge > 0 else DEFAULT_LAYERED_IMAGE_ACTIVE_MAX_EDGE
            return url, est_edge, est_edge, len(url.encode("utf-8")), False, False, False
        raw, mime = decoded
        original_data_url = url

    # Fast zero-loss path: active/original image with known dimensions already within cap.
    if max_edge <= 0 or (known_dims is not None and max(known_dims) <= max_edge):
        if known_dims is None:
            known_dims = _probe_image_size(raw) or (max_edge or 640, max_edge or 640)
        if original_data_url is not None:
            return original_data_url, known_dims[0], known_dims[1], len(raw), False, False, did_lazy_load
        encoded_b64 = base64.b64encode(raw).decode("ascii")
        data_url = f"data:{mime};base64,{encoded_b64}"
        return data_url, known_dims[0], known_dims[1], len(raw), False, False, did_lazy_load

    digest_key = (hashlib.sha256(raw).hexdigest(), max_edge)
    if use_cache:
        cached = _LAYERED_ENCODE_CACHE.get(digest_key)
        if cached is not None:
            _LAYERED_ENCODE_CACHE.move_to_end(digest_key)
            c_url, c_w, c_h, c_bytes = cached
            return c_url, c_w, c_h, c_bytes, False, False, did_lazy_load

    scaled_bytes, scaled_mime = _compress_image_bytes_for_budget(raw, max_edge)
    did_pil_encode = scaled_bytes is not raw
    if not did_pil_encode and original_data_url is not None:
        dims = known_dims or _probe_image_size(raw) or (max_edge, max_edge)
        result = (original_data_url, dims[0], dims[1], len(raw))
    else:
        dims = (
            known_dims
            if (not did_pil_encode and known_dims is not None)
            else (_probe_image_size(scaled_bytes) or (max_edge, max_edge))
        )
        encoded_b64 = base64.b64encode(scaled_bytes).decode("ascii")
        result = (f"data:{scaled_mime};base64,{encoded_b64}", dims[0], dims[1], len(scaled_bytes))

    if use_cache:
        _LAYERED_ENCODE_CACHE[digest_key] = result

    return result[0], result[1], result[2], result[3], True, did_pil_encode, did_lazy_load


@dataclass(frozen=True, slots=True)
class _PlannedImageSlot:
    msg_index: int
    part_index: int
    slot_in_message: int
    url: str
    placeholder: DeferredImagePlaceholder | None
    description: str
    tier: str  # "hd" | "thumbnail" | "evicted" | "passthrough"
    max_edge: int


def apply_layered_image_budget(
    messages: Sequence[Any],
    *,
    policy: LayeredImageBudgetPolicy | Mapping[str, Any] | bool | None = None,
    registry: DeferredImageRegistry | None = None,
    use_cache: bool = True,
) -> tuple[list[Any], LayeredImageBudgetStats]:
    """Apply copy-on-write tiered resolution decay, mutual exclusion, and lazy encoding.

    Never mutates ``messages`` or any contained message/part objects.
    Evicted images beyond the visual quota (default > 6) are NEVER loaded,
    decoded, resized, or Base64-encoded (0 PIL encode calls).
    """
    if not isinstance(messages, Sequence) or isinstance(messages, (str, bytes)) or not messages:
        return list(messages) if isinstance(messages, Sequence) and not isinstance(messages, (str, bytes)) else [], LayeredImageBudgetStats()

    resolved_policy = parse_layered_image_budget_policy(policy, strict=False)
    active_registry = registry if registry is not None else _ACTIVE_DEFERRED_IMAGE_REGISTRY.get()

    # Phase 1: Pure metadata scan across all non-system messages (ZERO PIL / ZERO I/O).
    discovered: list[tuple[int, int, int, str, DeferredImagePlaceholder | None, str]] = []
    has_deferred = False
    for msg_index, message in enumerate(messages):
        if _msg_attr(message, "role") == "system":
            continue
        content = _msg_attr(message, "content")
        if not isinstance(content, list):
            continue
        slot_in_msg = 0
        for part_index, part in enumerate(content):
            is_img, url, placeholder, desc = _extract_image_part_info(part, active_registry)
            if not is_img:
                continue
            if placeholder is not None:
                has_deferred = True
            discovered.append((msg_index, part_index, slot_in_msg, url, placeholder, desc))
            slot_in_msg += 1

    if not discovered:
        return list(messages), LayeredImageBudgetStats()

    if not resolved_policy.enabled and not has_deferred:
        return list(messages), LayeredImageBudgetStats(total_images=len(discovered))

    # Assign recency ranks from newest image (rank=1) backwards to oldest.
    total_images = len(discovered)
    by_message: dict[int, list[_PlannedImageSlot]] = {}
    hd_count = 0
    thumb_count = 0
    evicted_count = 0
    lazy_loads_skipped = 0

    for order_idx, (msg_index, part_index, slot_in_msg, url, placeholder, desc) in enumerate(discovered):
        recency_rank = total_images - order_idx
        if not resolved_policy.enabled:
            tier = "passthrough"
            max_edge = 0
        elif recency_rank <= resolved_policy.active_image_limit:
            tier = "hd"
            max_edge = resolved_policy.active_max_edge
            hd_count += 1
        elif recency_rank <= resolved_policy.total_image_limit:
            tier = "thumbnail"
            max_edge = resolved_policy.thumbnail_max_edge
            thumb_count += 1
        else:
            tier = "evicted"
            max_edge = 0
            evicted_count += 1
            if placeholder is not None:
                lazy_loads_skipped += 1
        by_message.setdefault(msg_index, []).append(
            _PlannedImageSlot(
                msg_index=msg_index,
                part_index=part_index,
                slot_in_message=slot_in_msg,
                url=url,
                placeholder=placeholder,
                description=desc,
                tier=tier,
                max_edge=max_edge,
            )
        )

    # Phase 2: Copy-on-write materialization & strict image/text mutual exclusion.
    projected = list(messages)
    captions_stripped = 0
    captions_restored = 0
    pil_downscale_calls = 0
    pil_encode_calls = 0
    lazy_loads_performed = 0
    output_image_bytes = 0
    estimated_tokens_after = 0
    any_changed = False

    for msg_index, msg_slots in by_message.items():
        message = messages[msg_index]
        content = _msg_attr(message, "content")
        assert isinstance(content, list)
        slot_by_part_index = {slot.part_index: slot for slot in msg_slots}
        evicted_slot_indices = frozenset(
            slot.slot_in_message for slot in msg_slots if slot.tier == "evicted"
        )
        evicted_slots = [slot for slot in msg_slots if slot.tier == "evicted"]
        kept_slots = [slot for slot in msg_slots if slot.tier != "evicted"]

        # Count inline [图片：...] placeholders across all text parts of this message.
        inline_placeholder_count = 0
        for part in content:
            if _msg_attr(part, "type") == "text":
                part_text = _msg_attr(part, "text")
                if isinstance(part_text, str) and "图片" in part_text:
                    inline_placeholder_count += len(_INLINE_IMAGE_PLACEHOLDER_RE.findall(part_text))

        new_parts: list[Any] = []
        msg_changed = False
        inline_cursor = 0

        for part_index, part in enumerate(content):
            slot = slot_by_part_index.get(part_index)
            if slot is not None:
                if slot.tier == "evicted":
                    # Evicted: remove image part without loading or touching PIL!
                    msg_changed = True
                    continue
                (
                    materialized_url,
                    out_w,
                    out_h,
                    out_bytes,
                    did_downscale,
                    did_encode,
                    did_lazy,
                ) = _materialize_retained_image(
                    url=slot.url,
                    placeholder=slot.placeholder,
                    max_edge=slot.max_edge,
                    use_cache=use_cache,
                )
                if did_downscale:
                    pil_downscale_calls += 1
                if did_encode:
                    pil_encode_calls += 1
                if did_lazy:
                    lazy_loads_performed += 1
                output_image_bytes += out_bytes
                estimated_tokens_after += estimate_visual_tokens(out_w, out_h)

                if slot.placeholder is not None or materialized_url != slot.url:
                    image_id = slot.placeholder.image_id if slot.placeholder is not None else None
                    new_parts.append(_make_image_part(message, part, materialized_url, image_id=image_id))
                    msg_changed = True
                else:
                    new_parts.append(part)
                continue

            if resolved_policy.enabled and kept_slots and _msg_attr(part, "type") == "text":
                part_text = _msg_attr(part, "text")
                if isinstance(part_text, str) and "图片" in part_text:
                    local_matches = len(_INLINE_IMAGE_PLACEHOLDER_RE.findall(part_text))
                    if local_matches:
                        local_keep = frozenset(
                            local_idx
                            for local_idx in range(local_matches)
                            if (inline_cursor + local_idx) in evicted_slot_indices
                            or (inline_cursor + local_idx) >= len(msg_slots)
                        )
                        inline_cursor += local_matches
                        cleaned_text, stripped_here = strip_redundant_image_captions(
                            part_text, keep_indices=local_keep,
                        )
                        if stripped_here:
                            captions_stripped += stripped_here
                            msg_changed = True
                            if cleaned_text:
                                new_parts.append(_clone_part_with_text(part, cleaned_text))
                            continue
            new_parts.append(part)

        # Ensure every evicted image has a lossless text description on the wire.
        if evicted_slots:
            retained_inline_for_evicted = sum(
                1 for idx in range(inline_placeholder_count) if idx in evicted_slot_indices
            )
            if retained_inline_for_evicted >= len(evicted_slots):
                captions_restored += len(evicted_slots)
            else:
                captions_restored += retained_inline_for_evicted
                missing_slots = [
                    slot
                    for slot in evicted_slots
                    if slot.slot_in_message >= inline_placeholder_count
                ]
                if not missing_slots:
                    missing_slots = evicted_slots[retained_inline_for_evicted:]
                restored_lines = [format_evicted_image_caption(slot.description) for slot in missing_slots]
                if restored_lines:
                    restored_block = "\n".join(restored_lines)
                    captions_restored += len(restored_lines)
                    merged = False
                    for idx in range(len(new_parts) - 1, -1, -1):
                        if _msg_attr(new_parts[idx], "type") == "text":
                            existing_text = str(_msg_attr(new_parts[idx], "text") or "")
                            combined = f"{existing_text}\n{restored_block}" if existing_text.strip() else restored_block
                            new_parts[idx] = _clone_part_with_text(new_parts[idx], combined)
                            merged = True
                            break
                    if not merged:
                        new_parts.insert(0, _make_text_part(message, restored_block))
                    msg_changed = True

        if not new_parts:
            fallback_text = (
                "\n".join(format_evicted_image_caption(s.description) for s in evicted_slots)
                if evicted_slots
                else "[图片]"
            )
            new_parts.append(_make_text_part(message, fallback_text))
            msg_changed = True

        if msg_changed:
            projected[msg_index] = _clone_message_content(message, new_parts)
            any_changed = True

    stats = LayeredImageBudgetStats(
        total_images=total_images,
        hd_images=hd_count,
        thumbnail_images=thumb_count,
        evicted_images=evicted_count,
        captions_stripped=captions_stripped,
        captions_restored=captions_restored,
        pil_downscale_calls=pil_downscale_calls,
        pil_encode_calls=pil_encode_calls,
        evicted_pil_encode_calls=0,
        lazy_loads_performed=lazy_loads_performed,
        lazy_loads_skipped=lazy_loads_skipped,
        output_image_bytes=output_image_bytes,
        estimated_tokens_after=estimated_tokens_after,
        changed=any_changed,
    )
    return projected, stats
