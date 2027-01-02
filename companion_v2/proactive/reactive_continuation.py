"""Pure-domain Reactive-Prefix Multi-Turn Continuation for proactive messages.

Zero ``astrbot`` or ``astrbot_host`` imports.

Architecture:
- **Stage 1 (``proactive.plan``)**: Compact structured JSON handles gating,
  evidence grounding, dedup, cadence/micro-hook, and optional ``media_plan``
  — stopping skipped opportunities before invoking the flagship main model.
- **Stage 2 (``proactive.speak``)**: Calls the main chat model in pure free-form
  prose (``output_format="proactive_prose"``, ``response_format="text"``, ZERO
  JSON box, ZERO forced Anthropic ``tool_choice``), sharing the foreground
  ``[tools + full system/profile + begin_dialogs + real multi-turn history]``
  prefix + an ephemeral ``<= 350``-char natural Chinese ``<proactive_moment>``
  user tail (NEVER written to persistent chat history).
- **Graceful degradation**: When no foreground snapshot exists yet (fresh user,
  restart, or non-AstrBot host), seamlessly synthesizes the unified prefix from
  persona + full ``【角色稳定档案】`` + ``begin_dialogs`` + stored private
  history without synthetic silence markers.
- **Strict safety routing**: ``official_alert_event``, ``balance_event``, and
  administrator diagnostic/preview routes always stay on structured
  ``legacy_json``.
"""

from __future__ import annotations

import asyncio
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime, timezone
import hashlib
import json
import logging
import math
import re
import threading
from typing import Any
from zoneinfo import ZoneInfo

from companion_v2.conversation.foreground import PromptRequest, SealedForegroundContext
from companion_v2.conversation.segment_control import LLM_SEGMENT_MARKER
from companion_v2.conversation.text_processing import (
    strip_internal_expression_protocol,
    strip_paired_control_blocks,
)
from companion_v2.conversation.voice_markup import (
    VOICE_PROTOCOL_GT,
    VOICE_PROTOCOL_LT,
    VOICE_TAG_NAME_PATTERN,
    extract_pc_instructions,
    strip_turn_instructions,
)
from companion_v2.conversation.voice_reply import (
    VoiceReplyPolicy,
    separate_spoken,
    strip_voice_markup,
)
from companion_v2.execution.models import digest, stamp
from companion_v2.role_profile.task_reference import merge_role_profile_into_prefix

from .cache_sharing import (
    MAX_PERSONA_EXAMPLE_TURNS,
    MAX_SHARED_SYSTEM_PREFIX_CHARS,
    _is_reset_invalidated,
    _normalize_dedup_text,
    _strip_proactive_marker,
    _window_reset_at,
    extract_begin_dialogs,
    normalize_multi_turn_messages,
    persona_sha256,
    role_id_for,
    role_revision_for,
    sanitize_foreground_prefix,
    scope_key_for,
    window_key_for,
)
from .cadence import POSTURE_LABELS

# Canonical source owner identifiers (kept inline to avoid circular imports with
# balance_events / official_alert_events -> conversation.messages -> proactive.configuration).
BALANCE_SOURCE_OWNER = "proactive.service_balance"
OFFICIAL_ALERT_SOURCE_OWNER = "proactive.official_weather_alert"


logger = logging.getLogger(__name__)

COMPOSE_PROTOCOLS = ("reactive_continuation_v2", "legacy_json")
DEFAULT_COMPOSE_PROTOCOL = "legacy_json"
PROACTIVE_PROSE_OUTPUT_FORMAT = "proactive_prose"

REACTIVE_PREFIX_METADATA_NS = "reactive_prefix:v1:"
MAX_REACTIVE_HISTORY_TURNS = 64
MAX_REACTIVE_HISTORY_CHARS = 48_000
MAX_REACTIVE_TOOLS = 128
# Keep the previous total description budget, shared across the whole prefix.
MAX_REACTIVE_DESCRIPTION_CHARS = MAX_REACTIVE_TOOLS * 1024
MAX_PROACTIVE_MOMENT_CHARS = 350
SKIP_SENTINEL_TOKEN = "[[PC_SKIP]]"

LEGACY_ONLY_ORIGINS = frozenset({"official_alert_event", "balance_event"})
LEGACY_ONLY_SOURCE_OWNERS = frozenset({OFFICIAL_ALERT_SOURCE_OWNER, BALANCE_SOURCE_OWNER})

_SKIP_TOKEN_RE = re.compile(
    r"(?:\[\[|［［)\s*PC[\s._-]*SKIP\s*(?:\]\]|］］)"
    r"|<\s*p[\s._-]*c{1,2}[\s._-]*skip\b[^<>]*?/?>",
    re.IGNORECASE,
)
_PROACTIVE_MOMENT_LT = r"(?:<|＜|&lt;|&#0*60;|&#x0*3c;)"
_PROACTIVE_MOMENT_GT = r"(?:>|＞|&gt;|&#0*62;|&#x0*3e;)"
_PROACTIVE_MOMENT_ATTRS = r"(?:\s+(?:(?!>|＞|&gt;|&#0*62;|&#x0*3e;)[^<>＞])*?)?"
_PROACTIVE_MOMENT_PAIRED_RE = re.compile(
    rf"{_PROACTIVE_MOMENT_LT}\s*proactive_moment\b{_PROACTIVE_MOMENT_ATTRS}{_PROACTIVE_MOMENT_GT}"
    rf"[\s\S]*?"
    rf"{_PROACTIVE_MOMENT_LT}\s*/\s*proactive_moment\s*{_PROACTIVE_MOMENT_GT}",
    re.IGNORECASE,
)
_PROACTIVE_MOMENT_TAG_RE = re.compile(
    rf"{_PROACTIVE_MOMENT_LT}\s*/?\s*proactive_moment\b{_PROACTIVE_MOMENT_ATTRS}{_PROACTIVE_MOMENT_GT}",
    re.IGNORECASE,
)
_THINK_TAG_RE = re.compile(
    rf"{_PROACTIVE_MOMENT_LT}\s*(?P<close>/)?\s*(?:thinking|think)(?=\s|/|(?:>|＞|&gt;|&#0*62;|&#x0*3e;))"
    rf"(?P<attrs>(?:(?!>|＞|&gt;|&#0*62;|&#x0*3e;)[^<>＞])*?)(?:(?P<self_close>/)\s*)?{_PROACTIVE_MOMENT_GT}",
    re.IGNORECASE,
)
_PC_TTS_SPAN_RE = re.compile(
    rf"{VOICE_PROTOCOL_LT}\s*{VOICE_TAG_NAME_PATTERN}(?=\s|{VOICE_PROTOCOL_GT})[^<>＞]*?{VOICE_PROTOCOL_GT}"
    rf"([\s\S]*?)"
    rf"{VOICE_PROTOCOL_LT}\s*/\s*{VOICE_TAG_NAME_PATTERN}\s*{VOICE_PROTOCOL_GT}",
    re.IGNORECASE,
)
_WHITESPACE_COLLAPSE_RE = re.compile(r"\s+")
_LANGUAGE_LABELS = {"zh": "中文", "ja": "日语", "en": "英语"}
# Natural IM breath anchors by posture (soft guidance only — never hard-truncate text).
POSTURE_BREATH_ANCHORS = {
    "gentle_call": "短探头3-12字，轻唤称呼或半句留白",
    "drop_fragment": "日常碎片5-22字，能停在半句就不成段",
    "light_question": "日常碎片5-22字，轻巧一问零压力",
    "afterglow_rejoin": "轻倾诉10-35字，带体温软化或轻嗔回扣",
    "tiny_choice_ask": "轻倾诉10-35字，随手抛个小主意",
    "share_thought": "轻倾诉10-35字，轻松说完一个活念头",
}
DEFAULT_BREATH_ANCHOR = "日常碎片5-22字，随口自然开口"


def normalize_compose_protocol(value: Any) -> str:
    """Validate and normalize ``proactive.contact.compose_protocol``."""
    raw = str(value or "").strip().lower()
    if raw not in COMPOSE_PROTOCOLS:
        raise ValueError("compose_protocol must be reactive_continuation_v2 or legacy_json")
    return raw


def should_use_reactive_continuation(
    *,
    compose_protocol: str | None,
    administrator_test: bool = False,
    source_origin: Mapping[str, Any] | None = None,
    records: Sequence[Any] = (),
) -> bool:
    """Strict safety routing: alerts, balance notices, and admin diagnostics stay on legacy_json."""
    if str(compose_protocol or "").strip().lower() != "reactive_continuation_v2":
        return False
    if administrator_test:
        return False
    if isinstance(source_origin, Mapping):
        if any(key in source_origin for key in LEGACY_ONLY_ORIGINS):
            return False
        if source_origin.get("_diagnostic") is not None:
            return False
    elif isinstance(source_origin, str) and source_origin:
        if any(key in source_origin for key in LEGACY_ONLY_ORIGINS) or "_diagnostic" in source_origin:
            return False
    for record in records or ():
        ref = getattr(record, "reference", None)
        owner = getattr(ref, "owner", None)
        if owner in LEGACY_ONLY_SOURCE_OWNERS:
            return False
    return True


def sanitize_tool_definitions(raw_tools: Any) -> tuple[dict[str, Any], ...]:
    """Normalize read-only foreground tool schemas into bounded deterministic dicts."""
    if not raw_tools or not isinstance(raw_tools, (list, tuple)):
        return ()
    cleaned: list[dict[str, Any]] = []
    seen: set[str] = set()
    remaining_chars = MAX_REACTIVE_DESCRIPTION_CHARS
    for item in raw_tools:
        if not isinstance(item, Mapping):
            continue
        source = item.get("function") if isinstance(item.get("function"), Mapping) and not item.get("name") else item
        name = source.get("name")
        if not isinstance(name, str) or not name.strip() or len(name.strip()) > 128:
            continue
        norm_name = name.strip()
        if norm_name in seen:
            continue
        description = source.get("description", "")
        if not isinstance(description, str):
            description = str(description or "")
        # Even one truncated description changes the prefix for every later
        # declaration. If the complete set cannot fit, omit the cache-only tools.
        remaining_chars -= len(description)
        if len(cleaned) >= MAX_REACTIVE_TOOLS or remaining_chars < 0:
            return ()
        params = source.get("parameters")
        if not isinstance(params, Mapping):
            params = {"type": "object", "properties": {}}
        try:
            # Ensure strictly JSON-serializable without NaN or host objects.
            serialized_params = json.loads(json.dumps(params, ensure_ascii=False, allow_nan=False))
        except (TypeError, ValueError):
            serialized_params = {"type": "object", "properties": {}}
        if not isinstance(serialized_params, dict):
            serialized_params = {"type": "object", "properties": {}}
        seen.add(norm_name)
        cleaned.append({
            "name": norm_name,
            "description": description,
            "parameters": serialized_params,
        })
    return tuple(cleaned)


def compute_reactive_static_fingerprint(
    *,
    system_prompt: str,
    begin_dialogs: Sequence[tuple[str, str]] = (),
    tool_definitions: Sequence[Mapping[str, Any]] = (),
) -> str:
    """Compute a stable SHA-256 fingerprint over only the static foreground prefix (excluding rolling history)."""
    payload = json.dumps(
        {
            "tools": list(tool_definitions),
            "system": system_prompt,
            "begin_dialogs": [[r, t] for r, t in begin_dialogs],
        },
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def compute_reactive_prefix_fingerprint(
    *,
    system_prompt: str,
    begin_dialogs: Sequence[tuple[str, str]] = (),
    history_turns: Sequence[tuple[str, str]] = (),
    tool_definitions: Sequence[Mapping[str, Any]] = (),
) -> str:
    """Compute a stable SHA-256 fingerprint over the full foreground reactive prefix."""
    payload = json.dumps(
        {
            "tools": list(tool_definitions),
            "system": system_prompt,
            "begin_dialogs": [[r, t] for r, t in begin_dialogs],
            "history": [[r, t] for r, t in history_turns],
        },
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _normalize_reactive_turns(
    turns: Any,
    *,
    max_turns: int = MAX_REACTIVE_HISTORY_TURNS,
    max_chars: int = MAX_REACTIVE_HISTORY_CHARS,
) -> tuple[tuple[str, str], ...]:
    """Normalize real user/assistant turns without inserting synthetic silence markers."""
    base = normalize_multi_turn_messages(turns, max_turns=max_turns)
    if not base or max_chars <= 0:
        return base
    kept_rev: list[tuple[str, str]] = []
    remaining = int(max_chars)
    for role, text in reversed(base):
        if remaining <= 0:
            break
        if len(text) > remaining:
            if not kept_rev and remaining > 1:
                kept_rev.append((role, text[: remaining - 1].rstrip() + "…"))
            break
        kept_rev.append((role, text))
        remaining -= len(text)
    return tuple(reversed(kept_rev))


@dataclass(frozen=True)
class ReactivePrefixSnapshot:
    """Read-only foreground private turn prefix snapshot for KV-Cache-aligned continuation."""

    system_prompt: str
    begin_dialogs: tuple[tuple[str, str], ...]
    history_turns: tuple[tuple[str, str], ...]
    tool_definitions: tuple[dict[str, Any], ...]
    prefix_fingerprint: str
    captured_at: str
    scope_key: str
    role_id: str
    persona_sha256: str
    window_key: str = ""
    role_revision: str = ""
    reset_watermark: str = ""
    prompt_cache_key: str = ""
    static_fingerprint: str = ""
    local_day: str = ""
    prompt_cache_key_explicit: bool = True
    provider_id: str = ""


class ReactivePrefixStore:
    """Per-window + per-role + per-persona-hash store of foreground reactive prefix snapshots.

    Mirrors ``ForegroundPrefixCache`` isolation & lifecycle invariants:
    - Strictly keyed by ``(scope_key, role_id, persona_sha256)``.
    - Immediately invalidated on role switch, persona edit, or ``/reset``.
    - Zero SQLite writes when ``prefix_fingerprint`` is unchanged.
    - Managed off-loop persistence drained cleanly on ``close()``.
    """

    def __init__(self, runtime: Any = None) -> None:
        self.runtime = runtime
        self._lock = threading.RLock()
        self._by_scope: dict[str, ReactivePrefixSnapshot] = {}
        self._scopes_by_window: dict[str, set[str]] = {}
        self._invalidated_windows: dict[str, str] = {}
        self._persisted_static: dict[str, tuple[str, str, str, bool, str]] = {}
        self._persist_tasks: set[asyncio.Task[Any]] = set()
        self._closing = False
        self._closed = False

    @staticmethod
    def _meta_key(scope_key: str) -> str:
        return REACTIVE_PREFIX_METADATA_NS + digest(scope_key)

    @staticmethod
    def _resolve_persona_hash(
        *,
        role_instruction: str | None = None,
        persona_hash: str | None = None,
    ) -> str:
        if isinstance(persona_hash, str) and persona_hash.strip():
            return persona_hash.strip()
        return persona_sha256(role_instruction)

    def _matches(
        self,
        snapshot: ReactivePrefixSnapshot,
        *,
        scope_key: str,
        role_id: str,
        expected_persona_hash: str,
    ) -> bool:
        if snapshot.scope_key != scope_key or snapshot.role_id != role_id:
            return False
        if not snapshot.role_id or not snapshot.persona_sha256:
            return False
        if expected_persona_hash and snapshot.persona_sha256 != expected_persona_hash:
            return False
        return True

    def _evict_scope_locked(self, scope_key: str) -> ReactivePrefixSnapshot | None:
        removed = self._by_scope.pop(scope_key, None)
        self._persisted_static.pop(scope_key, None)
        if removed is not None and removed.window_key:
            bucket = self._scopes_by_window.get(removed.window_key)
            if bucket is not None:
                bucket.discard(scope_key)
                if not bucket:
                    self._scopes_by_window.pop(removed.window_key, None)
        return removed

    def get_cached(
        self,
        context: Any,
        *,
        role_instruction: str | None = None,
        persona_hash: str | None = None,
    ) -> ReactivePrefixSnapshot | None:
        scope_key = scope_key_for(context)
        role_id = role_id_for(context)
        if not scope_key or not role_id:
            return None
        expected_p_hash = self._resolve_persona_hash(
            role_instruction=role_instruction,
            persona_hash=persona_hash,
        )
        with self._lock:
            hit = self._by_scope.get(scope_key)
            if hit is None:
                return None
            if not self._matches(
                hit,
                scope_key=scope_key,
                role_id=role_id,
                expected_persona_hash=expected_p_hash,
            ):
                if expected_p_hash and hit.persona_sha256 != expected_p_hash:
                    self._evict_scope_locked(scope_key)
                return None
            w_reset = self._invalidated_windows.get(hit.window_key, "") if hit.window_key else ""
            if _is_reset_invalidated(hit, w_reset):
                self._evict_scope_locked(scope_key)
                return None
            return hit

    def record(
        self,
        context: Any,
        *,
        system_prompt: str,
        role_instruction: str | None = None,
        persona_hash: str | None = None,
        begin_dialogs: Sequence[tuple[str, str]] | None = None,
        history_turns: Sequence[tuple[str, str]] = (),
        tool_definitions: Sequence[Mapping[str, Any]] = (),
        prompt_cache_key: str = "",
        prompt_cache_key_explicit: bool = True,
        provider_id: str = "",
        at: datetime | None = None,
        timezone_name: str = "",
        persist: bool = True,
    ) -> ReactivePrefixSnapshot | None:
        """Capture a read-only foreground reactive prefix snapshot."""
        if not isinstance(system_prompt, str):
            return None
        # AstrBot sends the original whitespace, including leading newlines.
        clean_sys = system_prompt[:MAX_SHARED_SYSTEM_PREFIX_CHARS]
        if not clean_sys.strip():
            return None
        scope_key = scope_key_for(context)
        role_id = role_id_for(context)
        if not scope_key or not role_id:
            return None
        role_rev = role_revision_for(context)
        w_key = window_key_for(context)
        p_hash = self._resolve_persona_hash(
            role_instruction=role_instruction,
            persona_hash=persona_hash,
        ) or persona_sha256(clean_sys)
        if not p_hash:
            return None

        if begin_dialogs is not None:
            resolved_dialogs = normalize_multi_turn_messages(
                begin_dialogs, max_turns=MAX_PERSONA_EXAMPLE_TURNS,
            )
        elif isinstance(role_instruction, str) and role_instruction:
            _, resolved_dialogs = extract_begin_dialogs(role_instruction, preserve_split_marker=True)
        else:
            resolved_dialogs = ()

        resolved_history = _normalize_reactive_turns(history_turns)
        resolved_tools = sanitize_tool_definitions(tool_definitions)
        cache_key_str = str(prompt_cache_key or "").strip()[:128]
        cache_key_explicit = bool(prompt_cache_key_explicit) if cache_key_str else True
        provider_id_str = str(provider_id or "").strip()[:128]
        static_fp = compute_reactive_static_fingerprint(
            system_prompt=clean_sys,
            begin_dialogs=resolved_dialogs,
            tool_definitions=resolved_tools,
        )
        fingerprint = compute_reactive_prefix_fingerprint(
            system_prompt=clean_sys,
            begin_dialogs=resolved_dialogs,
            history_turns=resolved_history,
            tool_definitions=resolved_tools,
        )
        ref_at = at or datetime.now(timezone.utc)
        captured_at = stamp(ref_at)
        db_reset_at = _window_reset_at(self.runtime, context) if persist else ""

        with self._lock:
            reset_watermark = db_reset_at or (self._invalidated_windows.get(w_key, "") if w_key else "")
            if db_reset_at and w_key:
                self._invalidated_windows[w_key] = db_reset_at
            existing = self._by_scope.get(scope_key)
            if (
                existing is not None
                and existing.prefix_fingerprint == fingerprint
                and existing.role_id == role_id
                and existing.persona_sha256 == p_hash
                and existing.prompt_cache_key == cache_key_str
                and existing.prompt_cache_key_explicit == cache_key_explicit
                and existing.provider_id == provider_id_str
                and not _is_reset_invalidated(existing, reset_watermark)
                and not self._is_rolled_over_local_day(
                    existing.captured_at, at=ref_at, timezone_name=timezone_name,
                )
            ):
                return existing
            snapshot = ReactivePrefixSnapshot(
                system_prompt=clean_sys,
                begin_dialogs=resolved_dialogs,
                history_turns=resolved_history,
                tool_definitions=resolved_tools,
                prefix_fingerprint=fingerprint,
                captured_at=captured_at,
                scope_key=scope_key,
                role_id=role_id,
                persona_sha256=p_hash,
                window_key=w_key,
                role_revision=role_rev,
                reset_watermark=reset_watermark,
                prompt_cache_key=cache_key_str,
                static_fingerprint=static_fp,
                local_day=self._local_day_key(captured_at, timezone_name),
                prompt_cache_key_explicit=cache_key_explicit,
                provider_id=provider_id_str,
            )
            self._by_scope[scope_key] = snapshot
            if w_key:
                self._scopes_by_window.setdefault(w_key, set()).add(scope_key)

        if persist:
            self.persist_snapshot(snapshot)
        return snapshot

    @staticmethod
    def _local_day_key(captured_at: str, timezone_name: str = "") -> str:
        if not captured_at:
            return ""
        try:
            dt = datetime.fromisoformat(str(captured_at).strip().replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            tz = ZoneInfo(timezone_name) if timezone_name else timezone.utc
            return dt.astimezone(tz).date().isoformat()
        except Exception:
            return str(captured_at)[:10]

    @classmethod
    def _persist_marker(
        cls,
        snapshot: ReactivePrefixSnapshot,
        *,
        timezone_name: str = "",
    ) -> tuple[str, str, str, bool, str]:
        static_fp = snapshot.static_fingerprint or compute_reactive_static_fingerprint(
            system_prompt=snapshot.system_prompt,
            begin_dialogs=snapshot.begin_dialogs,
            tool_definitions=snapshot.tool_definitions,
        )
        return (
            static_fp,
            snapshot.prompt_cache_key,
            snapshot.local_day or cls._local_day_key(snapshot.captured_at, timezone_name),
            bool(snapshot.prompt_cache_key_explicit),
            str(snapshot.provider_id or ""),
        )

    def needs_persist(self, snapshot: ReactivePrefixSnapshot, *, timezone_name: str = "") -> bool:
        """True when static prefix, prompt_cache_key, or local calendar day changed."""
        marker = self._persist_marker(snapshot, timezone_name=timezone_name)
        with self._lock:
            return self._persisted_static.get(snapshot.scope_key) != marker

    def persist_snapshot(self, snapshot: ReactivePrefixSnapshot) -> bool:
        if self._closed or self.runtime is None or not snapshot.scope_key or not snapshot.role_id:
            return False
        w_key = snapshot.window_key
        db_reset_at = _window_reset_at(self.runtime, w_key) if w_key else ""
        with self._lock:
            if db_reset_at and w_key:
                self._invalidated_windows[w_key] = db_reset_at
            effective_reset = db_reset_at or (self._invalidated_windows.get(w_key, "") if w_key else "")
            if _is_reset_invalidated(snapshot, effective_reset):
                self._persisted_static.pop(snapshot.scope_key, None)
                return False
        meta_key = self._meta_key(snapshot.scope_key)
        marker = self._persist_marker(snapshot)
        static_fp = marker[0]
        # Persist ONLY the static foreground prefix (system_prompt, begin_dialogs,
        # tool_definitions, prompt_cache_key). Rolling history_turns stays strictly
        # in-memory so restarts never splice stale Turn-1 history before fresh dialogue.
        # Nested parameter order is part of the prompt. Preserve it just as
        # the two fingerprints above do, including across a plugin reload.
        payload = json.dumps({
            "version": 1,
            "system_prompt": snapshot.system_prompt,
            "begin_dialogs": [[r, t] for r, t in snapshot.begin_dialogs],
            "history_turns": [],
            "tool_definitions": list(snapshot.tool_definitions),
            "prefix_fingerprint": compute_reactive_prefix_fingerprint(
                system_prompt=snapshot.system_prompt,
                begin_dialogs=snapshot.begin_dialogs,
                history_turns=(),
                tool_definitions=snapshot.tool_definitions,
            ),
            "static_fingerprint": static_fp,
            "captured_at": snapshot.captured_at,
            "scope_key": snapshot.scope_key,
            "role_id": snapshot.role_id,
            "role_revision": snapshot.role_revision,
            "persona_sha256": snapshot.persona_sha256,
            "window_key": snapshot.window_key,
            "reset_watermark": snapshot.reset_watermark,
            "prompt_cache_key": snapshot.prompt_cache_key,
            "prompt_cache_key_explicit": bool(snapshot.prompt_cache_key_explicit),
            "provider_id": str(snapshot.provider_id or ""),
        }, separators=(",", ":"), allow_nan=False)
        try:
            with self.runtime.transaction() as connection:
                connection.execute(
                    """INSERT INTO runtime_metadata(key, value) VALUES (?, ?)
                       ON CONFLICT(key) DO UPDATE SET value = excluded.value""",
                    (meta_key, payload),
                )
            with self._lock:
                latest_reset = self._invalidated_windows.get(w_key, "") if w_key else ""
                if _is_reset_invalidated(snapshot, latest_reset):
                    self._persisted_static.pop(snapshot.scope_key, None)
                    return False
                self._persisted_static[snapshot.scope_key] = marker
            return True
        except Exception as error:
            with self._lock:
                self._persisted_static.pop(snapshot.scope_key, None)
            logger.warning(
                "[CompanionV2] 前台续写前缀快照落盘失败 error_type=%s",
                type(error).__name__,
            )
            return False

    def schedule_persist(
        self,
        snapshot: ReactivePrefixSnapshot,
        *,
        submit: Any = None,
        timezone_name: str = "",
    ) -> asyncio.Task[Any] | None:
        if self._closing or self._closed or self.runtime is None or not snapshot.scope_key:
            return None
        marker = self._persist_marker(snapshot, timezone_name=timezone_name)
        with self._lock:
            self._persisted_static[snapshot.scope_key] = marker
        if callable(submit):
            try:
                return submit(lambda s=snapshot, c=self: c.persist_snapshot(s))
            except Exception as error:
                with self._lock:
                    self._persisted_static.pop(snapshot.scope_key, None)
                logger.warning(
                    "[CompanionV2] 前台续写前缀快照投递观察队列失败 error_type=%s",
                    type(error).__name__,
                )
                return None

        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            self.persist_snapshot(snapshot)
            return None
        if loop.is_closed():
            return None

        async def _persist() -> None:
            if self._closed:
                return
            try:
                await asyncio.to_thread(self.persist_snapshot, snapshot)
            except asyncio.CancelledError:
                raise
            except Exception as error:
                logger.warning(
                    "[CompanionV2] 前台续写前缀快照异步落盘异常 error_type=%s",
                    type(error).__name__,
                )

        task = loop.create_task(_persist(), name="companion:reactive-prefix-persist")
        with self._lock:
            self._persist_tasks.add(task)

        def _on_done(done_task: asyncio.Task[Any]) -> None:
            with self._lock:
                self._persist_tasks.discard(done_task)
            if done_task.cancelled():
                return
            exc = done_task.exception()
            if exc is not None:
                logger.warning(
                    "[CompanionV2] 前台续写前缀快照持久化任务失败 error_type=%s",
                    type(exc).__name__,
                )

        task.add_done_callback(_on_done)
        return task

    async def close(self, *, timeout: float = 1.0) -> None:
        with self._lock:
            self._closing = True
            pending = tuple(task for task in self._persist_tasks if not task.done())
        if not pending:
            with self._lock:
                self._closed = True
                self._persist_tasks.clear()
            return
        try:
            _, still_pending = await asyncio.wait(pending, timeout=max(0.0, float(timeout)))
            if still_pending:
                for task in still_pending:
                    task.cancel()
                await asyncio.gather(*still_pending, return_exceptions=True)
        finally:
            with self._lock:
                self._closed = True
                self._persist_tasks.clear()

    def _load_persisted(self, scope_key: str) -> ReactivePrefixSnapshot | None:
        if self.runtime is None or not scope_key:
            return None
        try:
            row = self.runtime.read_one(
                "SELECT value FROM runtime_metadata WHERE key = ?",
                (self._meta_key(scope_key),),
            )
        except Exception:
            return None
        if row is None:
            return None
        try:
            data = json.loads(row["value"])
            if not isinstance(data, dict):
                return None
            sys_prompt = str(data.get("system_prompt") or "")
            role_id = str(data.get("role_id") or "").strip()
            p_hash = str(data.get("persona_sha256") or "").strip()
            stored_scope = str(data.get("scope_key") or "").strip()
            if not sys_prompt.strip() or not role_id or not p_hash or stored_scope != scope_key:
                return None
            dialogs = normalize_multi_turn_messages(
                data.get("begin_dialogs") or (), max_turns=MAX_PERSONA_EXAMPLE_TURNS,
            )
            # Always discard persisted history_turns on cold load (including legacy rows)
            # so process restarts populate fresh stored dialogue instead of stale Turn-1 turns.
            history: tuple[tuple[str, str], ...] = ()
            tools = sanitize_tool_definitions(data.get("tool_definitions") or ())
            static_fp = compute_reactive_static_fingerprint(
                system_prompt=sys_prompt,
                begin_dialogs=dialogs,
                tool_definitions=tools,
            )
            fingerprint = compute_reactive_prefix_fingerprint(
                system_prompt=sys_prompt,
                begin_dialogs=dialogs,
                history_turns=history,
                tool_definitions=tools,
            )
            captured_at_str = str(data.get("captured_at") or "")
            return ReactivePrefixSnapshot(
                system_prompt=sys_prompt,
                begin_dialogs=dialogs,
                history_turns=history,
                tool_definitions=tools,
                prefix_fingerprint=fingerprint,
                captured_at=captured_at_str,
                scope_key=stored_scope,
                role_id=role_id,
                persona_sha256=p_hash,
                window_key=str(data.get("window_key") or ""),
                role_revision=str(data.get("role_revision") or ""),
                reset_watermark=str(data.get("reset_watermark") or ""),
                prompt_cache_key=str(data.get("prompt_cache_key") or ""),
                static_fingerprint=static_fp,
                local_day=self._local_day_key(captured_at_str),
                prompt_cache_key_explicit=(
                    bool(data["prompt_cache_key_explicit"])
                    if "prompt_cache_key_explicit" in data
                    else False
                ),
                provider_id=str(data.get("provider_id") or "")[:128],
            )
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _is_rolled_over_local_day(
        captured_at: str,
        *,
        at: datetime | None,
        timezone_name: str = "",
    ) -> bool:
        """True when ``captured_at`` belongs to an earlier local calendar day than ``at``."""
        if at is None or not captured_at:
            return False
        try:
            cap_dt = datetime.fromisoformat(str(captured_at).strip().replace("Z", "+00:00"))
            if cap_dt.tzinfo is None:
                cap_dt = cap_dt.replace(tzinfo=timezone.utc)
            ref_dt = at.replace(tzinfo=timezone.utc) if at.tzinfo is None else at
            tz = ZoneInfo(timezone_name) if timezone_name else timezone.utc
            return cap_dt.astimezone(tz).date() != ref_dt.astimezone(tz).date()
        except Exception:
            return False

    def get(
        self,
        context: Any,
        *,
        role_instruction: str | None = None,
        persona_hash: str | None = None,
        at: datetime | None = None,
        timezone_name: str = "",
    ) -> ReactivePrefixSnapshot | None:
        scope_key = scope_key_for(context)
        role_id = role_id_for(context)
        if not scope_key or not role_id:
            return None
        expected_p_hash = self._resolve_persona_hash(
            role_instruction=role_instruction,
            persona_hash=persona_hash,
        )
        db_reset_at = _window_reset_at(self.runtime, context)
        w_key = window_key_for(context)

        with self._lock:
            if db_reset_at and w_key:
                self._invalidated_windows[w_key] = db_reset_at
            effective_reset = db_reset_at or (self._invalidated_windows.get(w_key, "") if w_key else "")
            hit = self._by_scope.get(scope_key)
            if hit is not None:
                if (
                    self._matches(
                        hit,
                        scope_key=scope_key,
                        role_id=role_id,
                        expected_persona_hash=expected_p_hash,
                    )
                    and not _is_reset_invalidated(hit, effective_reset)
                    and not self._is_rolled_over_local_day(
                        hit.captured_at, at=at, timezone_name=timezone_name,
                    )
                ):
                    return hit
                self._evict_scope_locked(scope_key)

        persisted = self._load_persisted(scope_key)
        if persisted is None:
            return None
        if not self._matches(
            persisted,
            scope_key=scope_key,
            role_id=role_id,
            expected_persona_hash=expected_p_hash,
        ):
            return None
        if self._is_rolled_over_local_day(
            persisted.captured_at, at=at, timezone_name=timezone_name,
        ):
            return None
        with self._lock:
            effective_reset = db_reset_at or (
                self._invalidated_windows.get(persisted.window_key or w_key, "")
                if (persisted.window_key or w_key)
                else ""
            )
            if _is_reset_invalidated(persisted, effective_reset):
                return None
            self._by_scope[scope_key] = persisted
            self._persisted_static[scope_key] = self._persist_marker(
                persisted, timezone_name=timezone_name,
            )
            if persisted.window_key:
                self._scopes_by_window.setdefault(persisted.window_key, set()).add(scope_key)
            return persisted

    def invalidate_window(self, window_or_context: Any, *, reset_at: str = "") -> int:
        w_key = window_key_for(window_or_context)
        if not w_key:
            return 0
        removed = 0
        with self._lock:
            if reset_at:
                self._invalidated_windows[w_key] = reset_at
            scopes = tuple(self._scopes_by_window.pop(w_key, ()))
            for scope_key in scopes:
                self._persisted_static.pop(scope_key, None)
                if self._by_scope.pop(scope_key, None) is not None:
                    removed += 1
            for scope_key, snap in tuple(self._by_scope.items()):
                if snap.window_key == w_key:
                    self._persisted_static.pop(scope_key, None)
                    self._by_scope.pop(scope_key, None)
                    removed += 1
        if self.runtime is not None and not self._closed:
            try:
                with self.runtime.transaction() as connection:
                    rows = connection.execute(
                        "SELECT key, value FROM runtime_metadata WHERE key >= ? AND key < ?",
                        (REACTIVE_PREFIX_METADATA_NS, REACTIVE_PREFIX_METADATA_NS[:-1] + ";"),
                    ).fetchall()
                    to_delete = []
                    evicted_scopes = []
                    for row in rows:
                        try:
                            data = json.loads(row["value"])
                        except (TypeError, ValueError):
                            continue
                        if isinstance(data, dict) and data.get("window_key") == w_key:
                            to_delete.append(str(row["key"]))
                            if isinstance(data.get("scope_key"), str) and data["scope_key"]:
                                evicted_scopes.append(data["scope_key"])
                    if to_delete:
                        placeholders = ",".join("?" for _ in to_delete)
                        connection.execute(
                            f"DELETE FROM runtime_metadata WHERE key IN ({placeholders})",
                            tuple(to_delete),
                        )
                        removed += len(to_delete)
                        with self._lock:
                            for sk in evicted_scopes:
                                self._persisted_static.pop(sk, None)
            except Exception as error:
                logger.warning(
                    "[CompanionV2] 前台续写前缀快照按窗口失效失败 error_type=%s",
                    type(error).__name__,
                )
        return removed

    def invalidate_role(self, role_id: str) -> int:
        cleaned = str(role_id or "").strip()
        if not cleaned:
            return 0
        removed = 0
        with self._lock:
            for scope_key, snap in tuple(self._by_scope.items()):
                if snap.role_id == cleaned:
                    self._evict_scope_locked(scope_key)
                    removed += 1
        if self.runtime is not None and not self._closed:
            try:
                with self.runtime.transaction() as connection:
                    rows = connection.execute(
                        "SELECT key, value FROM runtime_metadata WHERE key >= ? AND key < ?",
                        (REACTIVE_PREFIX_METADATA_NS, REACTIVE_PREFIX_METADATA_NS[:-1] + ";"),
                    ).fetchall()
                    to_delete = []
                    evicted_scopes = []
                    for row in rows:
                        try:
                            data = json.loads(row["value"])
                        except (TypeError, ValueError):
                            continue
                        if isinstance(data, dict) and data.get("role_id") == cleaned:
                            to_delete.append(str(row["key"]))
                            if isinstance(data.get("scope_key"), str) and data["scope_key"]:
                                evicted_scopes.append(data["scope_key"])
                    if to_delete:
                        placeholders = ",".join("?" for _ in to_delete)
                        connection.execute(
                            f"DELETE FROM runtime_metadata WHERE key IN ({placeholders})",
                            tuple(to_delete),
                        )
                        removed += len(to_delete)
                        with self._lock:
                            for sk in evicted_scopes:
                                self._persisted_static.pop(sk, None)
            except Exception:
                pass
        return removed


def _parse_iso_epoch(raw: str) -> float | None:
    text = str(raw or "").strip()
    if not text:
        return None
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.timestamp()
    except ValueError:
        return None


def _extract_plain_history_turns(
    dialogue: Sequence[Any] = (),
    history: Sequence[Any] = (),
    *,
    last_reply: Mapping[str, Any] | None = None,
) -> tuple[tuple[str, str], ...]:
    """Build real user/assistant turns without injecting synthetic silence-marker text."""
    raw_items: list[tuple[str, int, int, str, str]] = []
    seq = 0
    for item in dialogue or ():
        if not isinstance(item, Mapping):
            continue
        sub = item.get("messages") if isinstance(item.get("messages"), list) else (item,)
        for msg in sub:
            if not isinstance(msg, Mapping):
                continue
            role = msg.get("role")
            if role not in ("user", "assistant"):
                continue
            raw_text = str(msg.get("text") or msg.get("content") or "").strip()
            if not raw_text:
                continue
            clean_text = _strip_proactive_marker(raw_text) if role == "assistant" else raw_text
            if not clean_text:
                continue
            ts = str(msg.get("received_at") or msg.get("delivered_at") or item.get("delivered_at") or "")
            raw_items.append((ts, 0, seq, role, clean_text))
            seq += 1
    if isinstance(last_reply, Mapping):
        sub = last_reply.get("messages") if isinstance(last_reply.get("messages"), list) else (last_reply,)
        for msg in sub:
            if not isinstance(msg, Mapping):
                continue
            raw_text = str(msg.get("text") or msg.get("content") or "").strip()
            if not raw_text:
                continue
            clean_text = _strip_proactive_marker(raw_text)
            if not clean_text:
                continue
            ts = str(msg.get("delivered_at") or msg.get("sent_at") or last_reply.get("delivered_at") or "")
            raw_items.append((ts, 0, seq, "assistant", clean_text))
            seq += 1
    for item in history or ():
        if not isinstance(item, Mapping):
            continue
        sub = item.get("messages") if isinstance(item.get("messages"), list) else (item,)
        for msg in sub:
            if not isinstance(msg, Mapping):
                continue
            raw_text = str(msg.get("text") or msg.get("content") or "").strip()
            if not raw_text:
                continue
            clean_text = _strip_proactive_marker(raw_text)
            if not clean_text:
                continue
            ts = str(msg.get("delivered_at") or item.get("delivered_at") or "")
            raw_items.append((ts, 1, seq, "assistant", clean_text))
            seq += 1
    if not raw_items:
        return ()
    if any(ev[0] for ev in raw_items):
        def _sort_key(ev: tuple[str, int, int, str, str]) -> tuple[int, float, str, int, int]:
            epoch = _parse_iso_epoch(ev[0])
            if epoch is not None:
                return (0, epoch, "", ev[1], ev[2])
            if ev[0]:
                return (1, 0.0, ev[0], ev[1], ev[2])
            return (2, 0.0, "", ev[1], ev[2])

        raw_items.sort(key=_sort_key)
    turns: list[tuple[str, str]] = []
    seen_norms: set[tuple[str, str]] = set()
    for _ts, _prio, _seq, role, text in raw_items:
        norm = _normalize_dedup_text(text)
        if not norm:
            continue
        if (role, norm) in seen_norms and turns and turns[-1][0] == role:
            continue
        seen_norms.add((role, norm))
        turns.append((role, text))
    return _normalize_reactive_turns(turns)


def _format_gap_cn(minutes: int | float | None) -> str:
    if minutes is None or isinstance(minutes, bool):
        return ""
    total = max(0, int(round(float(minutes))))
    if total < 2:
        return "刚刚聊过"
    if total < 60:
        return f"距上次聊完 {total} 分钟"
    hours, rem = divmod(total, 60)
    if hours < 24:
        return f"距上次聊完 {hours} 小时{rem} 分" if rem else f"距上次聊完 {hours} 小时"
    days = hours // 24
    return f"距上次聊完 {days} 天"


def _compact_scene_line(
    role_state: Mapping[str, Any] | None,
    plan_facts: Sequence[str] = (),
    *,
    emotional_spill_hint: str = "",
    external_scene_hint: str = "",
    news_hint: str = "",
) -> str:
    """Build concise live scene/evidence/warmth context without letting generic state crowd out evidence or warmth."""
    parts: list[str] = []
    for fact in plan_facts or ():
        if isinstance(fact, str) and fact.strip():
            parts.append(_WHITESPACE_COLLAPSE_RE.sub(" ", fact.strip())[:44])
            if len(parts) >= 2:
                break
    for extra, limit in (
        (news_hint, 36),
        (emotional_spill_hint, 44),
        (external_scene_hint, 48),
    ):
        if isinstance(extra, str) and extra.strip():
            parts.append(_WHITESPACE_COLLAPSE_RE.sub(" ", extra.strip())[:limit])
    if isinstance(role_state, Mapping) and len(parts) < 3:
        for key in ("location", "busy", "mood"):
            val = role_state.get(key)
            if isinstance(val, str) and val.strip():
                parts.append(val.strip()[:24])
                if len(parts) >= 4:
                    break
    return "；".join(dict.fromkeys(parts))[:96]


@dataclass(frozen=True)
class ResolvedReactivePrefix:
    """Unified prefix resolved from a live foreground snapshot or synthesized gracefully."""

    system_prompt: str
    begin_dialogs: tuple[tuple[str, str], ...]
    history_turns: tuple[tuple[str, str], ...]
    tool_definitions: tuple[dict[str, Any], ...]
    prefix_fingerprint: str
    source: str  # "foreground_snapshot" | "synthesized_fallback"
    prompt_cache_key: str = ""
    prompt_cache_key_explicit: bool = True
    provider_id: str = ""


class ReactiveContinuationBuilder:
    """Builds KV-Cache-aligned Stage 2 ``proactive.speak`` requests & ephemeral tails."""

    @staticmethod
    def resolve_prefix(
        *,
        snapshot: ReactivePrefixSnapshot | None,
        role_instruction: str,
        role_profile_block: str = "",
        dialogue: Sequence[Any] = (),
        history: Sequence[Any] = (),
        last_reply: Mapping[str, Any] | None = None,
    ) -> ResolvedReactivePrefix:
        """Reuse live foreground prefix when present, else synthesize cleanly without data loss."""
        if snapshot is not None and snapshot.system_prompt.strip():
            sys_prompt = snapshot.system_prompt
            if role_profile_block:
                sys_prompt = merge_role_profile_into_prefix(sys_prompt, role_profile_block)
            dialogs = snapshot.begin_dialogs
            if not dialogs and role_instruction:
                _, dialogs = extract_begin_dialogs(role_instruction, preserve_split_marker=True)
            turns = list(snapshot.history_turns)
            # Append only genuinely newer confirmed turns not already in the snapshot tail,
            # preserving earlier prefix bytes 100% intact for KV-Cache reuse.
            stored_tail = _extract_plain_history_turns(dialogue, history, last_reply=last_reply)
            if stored_tail:
                if not turns:
                    turns.extend(stored_tail)
                else:
                    tail_slice = list(stored_tail[-6:])
                    turn_keys = [(r, _normalize_dedup_text(t)) for r, t in turns]
                    tail_keys = [(r, _normalize_dedup_text(t)) for r, t in tail_slice]
                    overlap = 0
                    max_k = min(len(turn_keys), len(tail_keys))
                    for k in range(max_k, 0, -1):
                        if turn_keys[-k:] == tail_keys[:k]:
                            overlap = k
                            break
                    if overlap > 0:
                        turns.extend(tail_slice[overlap:])
                    else:
                        recent_window = turn_keys[-12:]
                        if not (tail_keys and all(key in recent_window for key in tail_keys)):
                            last_match = -1
                            near_window = turn_keys[-4:]
                            for idx, key in enumerate(tail_keys):
                                if key in near_window:
                                    last_match = idx
                            turns.extend(tail_slice[last_match + 1:])
            final_turns = _normalize_reactive_turns(turns)
            fp = compute_reactive_prefix_fingerprint(
                system_prompt=sys_prompt,
                begin_dialogs=dialogs,
                history_turns=final_turns,
                tool_definitions=snapshot.tool_definitions,
            )
            return ResolvedReactivePrefix(
                system_prompt=sys_prompt,
                begin_dialogs=dialogs,
                history_turns=final_turns,
                tool_definitions=snapshot.tool_definitions,
                prefix_fingerprint=fp,
                source="foreground_snapshot",
                prompt_cache_key=snapshot.prompt_cache_key,
                prompt_cache_key_explicit=bool(snapshot.prompt_cache_key_explicit),
                provider_id=str(snapshot.provider_id or ""),
            )

        # Graceful degradation (fresh user / restart / non-AstrBot host):
        # synthesize a unified prefix from persona + full role profile + begin_dialogs + real history.
        raw_body, dialogs = extract_begin_dialogs(role_instruction, preserve_split_marker=True)
        clean_base = sanitize_foreground_prefix(raw_body) or raw_body.strip() or role_instruction.strip()
        if role_profile_block:
            clean_base = merge_role_profile_into_prefix(clean_base, role_profile_block)
        final_turns = _extract_plain_history_turns(dialogue, history, last_reply=last_reply)
        fp = compute_reactive_prefix_fingerprint(
            system_prompt=clean_base,
            begin_dialogs=dialogs,
            history_turns=final_turns,
            tool_definitions=(),
        )
        return ResolvedReactivePrefix(
            system_prompt=clean_base,
            begin_dialogs=dialogs,
            history_turns=final_turns,
            tool_definitions=(),
            prefix_fingerprint=fp,
            source="synthesized_fallback",
            prompt_cache_key="",
        )

    @staticmethod
    def build_proactive_moment_tail(
        *,
        local_weekday: str = "",
        local_time: str = "",
        minutes_since_latest_dialogue: int | float | None = None,
        crossed_overnight: bool = False,
        crossed_local_day: bool = False,
        dialogue_gap_band: str = "",
        role_local_time: str = "",
        role_period: str = "",
        angle: str = "",
        thought_summary: str = "",
        role_state: Mapping[str, Any] | None = None,
        facts: Sequence[str] = (),
        avoid: Sequence[str] = (),
        posture: str | None = None,
        body_chars_limit: int = 0,
        voice_available: bool = False,
        always_voice: bool = False,
        voice_language: str = "zh",
        allow_split: bool = True,
        afterglow: bool = False,
        arc_hint: str = "",
        emotional_spill_hint: str = "",
        external_scene_hint: str = "",
        news_hint: str = "",
        max_chars: int = MAX_PROACTIVE_MOMENT_CHARS,
    ) -> str:
        """Render the ephemeral ``<= 350``-char natural Chinese ``<proactive_moment>`` user tail.

        Budget priority guarantees that safety-critical user veto boundaries
        (``avoid``) are ALWAYS reserved ahead of optional scene decoration or
        posture hints so vetoes (e.g. ``"先别去"``) can never be truncated away.
        """
        budget = max(120, min(MAX_PROACTIVE_MOMENT_CHARS, int(max_chars)))

        # Line 1 (Priority 1): time, relative dialogue gap, and overnight boundary marker.
        clock_bits = " ".join(bit for bit in (local_weekday.strip(), local_time.strip()) if bit)
        gap_note = _format_gap_cn(minutes_since_latest_dialogue)
        band = str(dialogue_gap_band or "").strip().lower()
        effective_overnight = bool(crossed_overnight or band in ("overnight", "overnight_reset"))
        time_line = f"此刻 {clock_bits}" if clock_bits else "此刻"
        boundary_note = (
            "已跨夜"
            if effective_overnight
            else (
                "已跨日"
                if crossed_local_day and not gap_note
                else ("隔较久" if band == "long" and not gap_note else "")
            )
        )
        gap_parts = [part for part in (gap_note, boundary_note) if part]
        if gap_parts:
            time_line += f"（{'·'.join(gap_parts)}）"
        if role_local_time:
            role_clock = f"{role_period}{role_local_time}".strip()
            time_line += f"，你当地时间 {role_clock}"
        time_line += "。"

        # Line 2 (Priority 2 — HARD PROTECTED): user veto / avoid boundaries (up to 3 x 36 chars).
        clean_avoid = [
            _WHITESPACE_COLLAPSE_RE.sub(" ", item.strip())[:36]
            for item in (avoid or ())
            if isinstance(item, str) and item.strip()
        ][:3]
        avoid_line = ("避开：" + "、".join(clean_avoid) + "。") if clean_avoid else ""

        # Line 3 (Priority 3): micro-hook / angle.
        hook_text = (angle or thought_summary or "").strip()
        hook_text = _WHITESPACE_COLLAPSE_RE.sub(" ", hook_text)[:88]
        hook_line = f"切口：{hook_text}。" if hook_text else ""

        # Line 4 (Priority 4): concise facts / news / micro-arc / emotional afterglow / CEP v2 scene / live role state.
        clean_arc = _WHITESPACE_COLLAPSE_RE.sub(" ", str(arc_hint or "").strip())[:48]
        effective_facts = list(facts or ())
        if clean_arc:
            effective_facts.insert(0, f"顺接刚才念头「{clean_arc}」可自然推进或补刀，别原地复述")
        scene = _compact_scene_line(
            role_state,
            effective_facts,
            emotional_spill_hint=emotional_spill_hint,
            external_scene_hint=external_scene_hint,
            news_hint=news_hint,
        )
        scene_line = f"线索：{scene}。" if scene else ""

        # Line 5 (Priority 5 — lowest optional decoration): posture breath anchor (soft guidance, zero hard truncation).
        style_bits: list[str] = []
        if posture and posture in POSTURE_BREATH_ANCHORS:
            label = POSTURE_LABELS.get(posture, posture)
            style_bits.append(f"{label}（{POSTURE_BREATH_ANCHORS[posture]}）")
        elif posture and posture in POSTURE_LABELS:
            style_bits.append(f"姿态：{POSTURE_LABELS[posture]}（{DEFAULT_BREATH_ANCHOR}）")
        elif afterglow:
            style_bits.append(f"顺着刚才余温轻接（{POSTURE_BREATH_ANCHORS['afterglow_rejoin']}）")
        else:
            style_bits.append(DEFAULT_BREATH_ANCHOR)
        if isinstance(body_chars_limit, int) and 0 < body_chars_limit <= 60:
            style_bits.append(f"约{body_chars_limit}字内")
        style_line = "；".join(style_bits) + "。" if style_bits else ""

        # Closing output instruction (ALWAYS preserved in full!).
        lang_label = _LANGUAGE_LABELS.get(str(voice_language or "zh").strip().lower(), "中文")
        if voice_available and always_voice:
            if lang_label != "中文":
                voice_hint = f"，请带<pc_tts>{lang_label}口语</pc_tts>"
            else:
                voice_hint = "，本轮请发语音"
        elif voice_available:
            voice_hint = f"或<pc_tts>{lang_label}口语</pc_tts>" if lang_label != "中文" else "或<pc_tts>语音</pc_tts>"
        else:
            voice_hint = ""
        split_hint = "可自然分气泡" if allow_split else "单条发出"
        closing = f"像平时私聊自然开口（{split_hint}{voice_hint}），别输出JSON；不想说只回{SKIP_SENTINEL_TOKEN}。"

        open_tag = "<proactive_moment>\n"
        close_tag = "\n</proactive_moment>"
        fixed_overhead = len(open_tag) + len(close_tag) + len(closing) + 1
        body_budget = max(0, budget - fixed_overhead)

        # Allocate budget in strict safety-first priority:
        #   1. avoid_line (HARD RESERVED FIRST — even under ultra-tight max_chars=120!)
        #   2. time_line -> 3. hook_line -> 4. scene_line -> 5. style_line
        selected: dict[str, str] = {}
        used = 0

        def _cost(line_text: str) -> int:
            return len(line_text) + (1 if selected else 0)

        # 1. Hard-reserve avoid_line FIRST so user vetoes NEVER truncate under any budget!
        if avoid_line and body_budget > 0:
            if len(avoid_line) <= body_budget:
                selected["avoid"] = avoid_line
                used = len(avoid_line)
            elif body_budget >= 6:
                selected["avoid"] = avoid_line[: body_budget - 2].rstrip("，；、 ") + "…。"
                used = len(selected["avoid"])
            else:
                selected["avoid"] = avoid_line[:body_budget]
                used = len(selected["avoid"])

        # 2. Pack time_line into remaining budget without ever crowding out avoid_line.
        if time_line and body_budget > used:
            needed = _cost(time_line)
            if used + needed <= body_budget:
                selected["time"] = time_line
                used += needed
            else:
                remain = body_budget - used - (1 if selected else 0)
                if remain >= 12:
                    selected["time"] = time_line[: remain - 2].rstrip("，；、 ") + "。"
                    used += len(selected["time"]) + (1 if len(selected) > 1 else 0)

        # 3-5. Pack remaining lines into leftover budget without ever touching reserved avoid_line.
        for slot_key, candidate in (
            ("hook", hook_line),
            ("scene", scene_line),
            ("style", style_line),
        ):
            if not candidate:
                continue
            needed = _cost(candidate)
            if used + needed <= body_budget:
                selected[slot_key] = candidate
                used += needed
            else:
                remain = body_budget - used - (1 if selected else 0)
                if remain >= 14:
                    clipped = candidate[: remain - 2].rstrip("，；、 ") + "…。"
                    selected[slot_key] = clipped
                    used += len(clipped) + (1 if len(selected) > 1 else 0)

        # Emit in natural reading order (time -> hook -> avoid -> scene -> style).
        # If total somehow still exceeds budget, drop lowest-priority lines first (NEVER avoid!).
        drop_order = ("style", "scene", "hook", "time")
        while True:
            body_lines = [
                selected[key]
                for key in ("time", "hook", "avoid", "scene", "style")
                if key in selected
            ]
            inner = "\n".join((*body_lines, closing))
            rendered = f"{open_tag}{inner}{close_tag}"
            if len(rendered) <= budget:
                return rendered
            dropped = False
            for drop_key in drop_order:
                if drop_key in selected:
                    selected.pop(drop_key)
                    dropped = True
                    break
            if not dropped:
                break
        # Final fallback when budget is smaller than tags + closing + avoid_line itself:
        avail = max(0, budget - len(open_tag) - len(close_tag) - len(closing) - 1)
        avoid_only = selected.get("avoid", "")
        if avoid_only and avail > 0:
            compact_body = avoid_only[:avail].rstrip()
        else:
            compact_body = ""
        inner = f"{compact_body}\n{closing}" if compact_body else closing
        rendered = f"{open_tag}{inner}{close_tag}"
        return rendered[:budget]

    @classmethod
    def build_speak_request(
        cls,
        base: PromptRequest,
        *,
        prefix: ResolvedReactivePrefix,
        moment_tail: str,
    ) -> PromptRequest:
        """Assemble the pure free-form Stage 2 ``PromptRequest`` (``output_format='proactive_prose'``).

        Preserves adopted ``expression_style_rule`` materials on ``request.context`` for
        non-wire consumers (``expression_context.stage_request`` and post-generation
        ``expression_review.review``) while ``build_wire`` ignores ``context.materials``
        on ``proactive_prose`` so wire messages remain byte-identical for KV-cache hits.
        """
        preserved_materials = tuple(
            material
            for material in base.context.materials
            if getattr(material, "purpose", None) == "expression_style_rule"
        )
        return replace(
            base,
            context=SealedForegroundContext(preserved_materials, (), ()),
            instruction="",
            user_instruction=moment_tail,
            output_format=PROACTIVE_PROSE_OUTPUT_FORMAT,
            response_format="text",
            response_schema_json=None,
            shared_system_prefix=prefix.system_prompt,
            persona_examples=prefix.begin_dialogs,
            multi_turn_history=prefix.history_turns,
            prefix_tool_definitions=prefix.tool_definitions,
            prefix_cache_key=prefix.prompt_cache_key,
            prefix_cache_key_explicit=bool(prefix.prompt_cache_key_explicit),
            prefix_cache_provider_id=str(prefix.provider_id or ""),
        )


def _extract_pc_tts_script(raw_text: str) -> str:
    parts = [
        _WHITESPACE_COLLAPSE_RE.sub(" ", match.group(1)).strip()
        for match in _PC_TTS_SPAN_RE.finditer(raw_text)
        if match.group(1) and match.group(1).strip()
    ]
    return " ".join(parts).strip()


def _coerce_confidence(raw: Any, default: float) -> float:
    fallback = float(default) if isinstance(default, (int, float)) and not isinstance(default, bool) and math.isfinite(default) else 0.85
    if isinstance(raw, bool) or raw is None:
        return fallback
    try:
        val = float(raw)
    except (TypeError, ValueError):
        return fallback
    if not math.isfinite(val):
        return fallback
    return max(0.0, min(1.0, val))


def _policy_for_inline_voice_tags(voice_policy: Any) -> Any:
    """Return a VoiceReplyPolicy with ``uses_model_tags=True`` for ``<pc_tts>`` separation.

    Proactive Stage 2 may request ``<pc_tts>`` blocks for foreign-language speech
    even when foreground voice settings use ``generation_mode='plain'`` +
    ``trigger_mode='always'`` + ``foreign_text_mode='translation'``. Enabling tag
    parsing when ``<pc_tts>`` spans are present ensures foreign speech is cleanly
    separated into ``voice_text`` without leaking into visible Chinese text.
    """
    if voice_policy is None:
        return None
    if getattr(voice_policy, "uses_model_tags", False):
        return voice_policy
    try:
        return replace(voice_policy, generation_mode="model_tag")
    except TypeError:
        lang = str(getattr(voice_policy, "language", "zh") or "zh").strip().lower()
        ftm = str(getattr(voice_policy, "foreign_text_mode", "original") or "original").strip().lower()
        scope = str(getattr(voice_policy, "conversion_scope", "full") or "full").strip().lower()
        if lang in ("zh", "ja", "en") and ftm in ("original", "translation", "bilingual") and scope in ("full", "partial"):
            return VoiceReplyPolicy(
                generation_mode="model_tag",
                language=lang,
                foreign_text_mode=ftm,
                conversion_scope=scope,
            )
        return None


def _strip_reasoning_traces(text: str) -> str:
    """Strip paired, orphan-closing, and unclosed ``<think>``/``<thinking>`` blocks.

    - Paired ``<think>...</think>`` / ``<thinking>...</thinking>`` blocks are removed.
    - Any orphan closing ``</think>`` / ``</thinking>`` discards untagged leading
      reasoning up through the closer so relay-stripped openers never leak.
    - Any unclosed opening ``<think>`` / ``<thinking>`` truncates the trailing tail
      so truncated reasoning degrades safely to empty (``decision='skip'``).
    """
    if not text or not _THINK_TAG_RE.search(text):
        return text
    out: list[str] = []
    cursor = 0
    in_think = False
    for match in _THINK_TAG_RE.finditer(text):
        is_close = bool(match.group("close"))
        is_self_close = bool(match.group("self_close")) and not is_close
        if is_self_close:
            if not in_think:
                out.append(text[cursor:match.start()])
                cursor = match.end()
            continue
        if is_close:
            if in_think:
                in_think = False
                cursor = match.end()
            else:
                out.clear()
                cursor = match.end()
        else:
            if not in_think:
                out.append(text[cursor:match.start()])
                in_think = True
    if not in_think:
        out.append(text[cursor:])
    return "".join(out)


def _clean_prose_hidden_blocks(text: str) -> str:
    cleaned = _strip_reasoning_traces(text)
    cleaned = strip_paired_control_blocks(
        cleaned,
        exclude=("tts", "pc_instr", "pc_reply"),
        preserve_code_spans=False,
    )
    cleaned = _PROACTIVE_MOMENT_PAIRED_RE.sub("", cleaned)
    return _PROACTIVE_MOMENT_TAG_RE.sub("", cleaned).strip()


def _try_unwrap_accidental_json(text: str, *, confidence: float) -> tuple[str, dict[str, Any] | None]:
    """Unwrap an accidental JSON envelope (``{"decision": ..., "text": ...}``) if present."""
    json_candidate = text
    if json_candidate.startswith("```") and json_candidate.endswith("```"):
        fenced = re.match(r"^```(?:json)?\s*\r?\n([\s\S]*?)\r?\n?```$", json_candidate, re.IGNORECASE)
        if fenced:
            json_candidate = fenced.group(1).strip()
    if not (json_candidate.startswith("{") and json_candidate.endswith("}")):
        return text, None
    try:
        maybe_json = json.loads(json_candidate)
    except ValueError:
        return text, None
    if not (isinstance(maybe_json, dict) and ("text" in maybe_json or "decision" in maybe_json)):
        return text, None
    if str(maybe_json.get("decision") or "").strip().lower() == "skip":
        reason = str(maybe_json.get("skip_reason") or "no_natural_opening").strip().lower()
        return "", {
            "decision": "skip",
            "text": "",
            "decision_confidence": _coerce_confidence(maybe_json.get("decision_confidence"), confidence),
            "skip_reason": reason or "no_natural_opening",
        }
    inner_text = maybe_json.get("text")
    if not isinstance(inner_text, str) or not inner_text.strip():
        return "", {
            "decision": "skip",
            "text": "",
            "decision_confidence": _coerce_confidence(maybe_json.get("decision_confidence"), confidence),
            "skip_reason": str(maybe_json.get("skip_reason") or "no_natural_opening").strip().lower() or "no_natural_opening",
        }
    return inner_text.strip(), None


def parse_proactive_prose_output(
    raw_text: str,
    *,
    confidence: float = 0.85,
    media_plan: Mapping[str, Any] | None = None,
    voice_policy: Any = None,
    always_voice: bool = False,
    voice_allowed: bool = True,
) -> tuple[dict[str, Any], str]:
    """Parse Stage 2 free-form prose into the canonical proactive decision dict + voice instructions.

    Handles:
    - ``[[PC_SKIP]]`` / ``<pc_skip/>`` self-skip sentinel.
    - Native ``<<PRIVATE_COMPANION_SPLIT>>`` multi-bubble markers (preserved for segmentation).
    - Native ``<pc_tts>...</pc_tts>`` and ``<pc_instr>...</pc_instr>`` voice markup.
    - Pure-domain voice and internal expression markup cleanup (zero residual protocol tags).
    - Stage 1 ``media_plan`` merging (voice / poke / reaction_intent / image_prompt).
    - Defensive unwrap if a model accidentally emitted JSON despite ``response_format='text'``.
    """
    if not isinstance(raw_text, str) or not raw_text.strip():
        return (
            {
                "decision": "skip",
                "text": "",
                "decision_confidence": float(confidence),
                "skip_reason": "no_natural_opening",
            },
            "",
        )

    stripped = raw_text.strip()

    # 1. If the whole output is already a JSON envelope (e.g. accidental JSON whose
    # inner "text" contains reasoning tags), unwrap it before stripping reasoning so
    # an orphan </think> inside the JSON string cannot truncate the outer JSON braces.
    unwrapped, early_skip = _try_unwrap_accidental_json(stripped, confidence=confidence)
    if early_skip is not None:
        return early_skip, ""
    was_direct_json = unwrapped != stripped
    stripped = _clean_prose_hidden_blocks(unwrapped)

    # Otherwise, handle leading <think>...</think> / untagged </think> followed by
    # an accidental JSON envelope, then re-strip hidden blocks from the unwrapped text.
    if not was_direct_json:
        unwrapped_after, skip_after = _try_unwrap_accidental_json(stripped, confidence=confidence)
        if skip_after is not None:
            return skip_after, ""
        if unwrapped_after != stripped:
            stripped = _clean_prose_hidden_blocks(unwrapped_after)

    # 2. Explicit [[PC_SKIP]] / <pc_skip/> self-skip sentinel: ANY occurrence
    # unconditionally aborts sending so accompanying model rationale never leaks!
    if _SKIP_TOKEN_RE.search(stripped):
        return (
            {
                "decision": "skip",
                "text": "",
                "decision_confidence": float(confidence),
                "skip_reason": "no_natural_opening",
            },
            "",
        )

    # 3. Extract optional <pc_instr> voice direction & <pc_tts> speech spans.
    voice_instructions = ""
    try:
        extracted_instr_tuple = extract_pc_instructions(stripped)
        if extracted_instr_tuple:
            voice_instructions = "\n".join(extracted_instr_tuple).strip()[:500]
            stripped = strip_turn_instructions(stripped)
    except Exception:
        pass

    inline_tts_script = _extract_pc_tts_script(stripped)
    tag_policy = (
        _policy_for_inline_voice_tags(voice_policy)
        if voice_policy is not None and (getattr(voice_policy, "uses_model_tags", False) or inline_tts_script)
        else None
    )
    if tag_policy is not None:
        try:
            visible_after_voice, spoken_spans = separate_spoken(stripped, tag_policy)
            if spoken_spans:
                span_text = " ".join(str(speech).strip() for _, speech in spoken_spans if str(speech).strip()).strip()
                if span_text:
                    inline_tts_script = span_text
            stripped = visible_after_voice
        except Exception:
            pass

    # 4. Strip echoed <proactive_moment> blocks/tags (literal, fullwidth, HTML-escaped)
    # and residual voice/internal expression markup while preserving <<PRIVATE_COMPANION_SPLIT>>.
    cleaned_moment = _PROACTIVE_MOMENT_PAIRED_RE.sub("", stripped)
    cleaned_moment = _PROACTIVE_MOMENT_TAG_RE.sub("", cleaned_moment)
    visible = strip_voice_markup(strip_internal_expression_protocol(cleaned_moment))
    visible = _PROACTIVE_MOMENT_PAIRED_RE.sub("", visible)
    visible = _PROACTIVE_MOMENT_TAG_RE.sub("", visible).strip()

    # If the model wrapped a foreign-language-only message in <pc_tts> and translation stripped visible text,
    # fall back cleanly to the spoken text so we never drop an intentional send.
    if not visible and inline_tts_script:
        visible = inline_tts_script

    if not visible:
        return (
            {
                "decision": "skip",
                "text": "",
                "decision_confidence": float(confidence),
                "skip_reason": "no_natural_opening",
            },
            "",
        )

    decision: dict[str, Any] = {
        "decision": "send",
        "text": visible,
        "decision_confidence": float(confidence),
    }

    # 5. Merge Stage 1 media_plan + inline <pc_tts> + voice_reply.mode="always".
    plan_media = media_plan if isinstance(media_plan, Mapping) else {}
    if not voice_allowed:
        voice_instructions = ""
        wants_voice = False
    else:
        wants_voice = bool(
            always_voice
            or inline_tts_script
            or plan_media.get("voice") is True
        )
    if wants_voice:
        decision["voice_intent"] = True
        if inline_tts_script:
            decision["voice_text"] = inline_tts_script[:2000]
    if plan_media.get("poke") is True:
        decision["poke_intent"] = True
    reaction = plan_media.get("reaction_intent")
    if isinstance(reaction, str) and reaction.strip():
        decision["reaction_intent"] = reaction.strip()[:300]
    image_prompt = plan_media.get("image_prompt")
    if isinstance(image_prompt, str) and image_prompt.strip():
        decision["image_prompt"] = image_prompt.strip()[:500]
    if type(plan_media.get("visual_worthy")) is bool:
        decision["visual_worthy"] = plan_media["visual_worthy"]
    subject_mode = plan_media.get("image_subject_mode")
    if subject_mode in ("character", "scene_only"):
        decision["image_subject_mode"] = subject_mode

    return decision, voice_instructions


__all__ = [
    "COMPOSE_PROTOCOLS",
    "DEFAULT_COMPOSE_PROTOCOL",
    "LEGACY_ONLY_ORIGINS",
    "LEGACY_ONLY_SOURCE_OWNERS",
    "MAX_PROACTIVE_MOMENT_CHARS",
    "MAX_REACTIVE_HISTORY_CHARS",
    "MAX_REACTIVE_HISTORY_TURNS",
    "MAX_REACTIVE_TOOLS",
    "PROACTIVE_PROSE_OUTPUT_FORMAT",
    "REACTIVE_PREFIX_METADATA_NS",
    "ReactiveContinuationBuilder",
    "ReactivePrefixSnapshot",
    "ReactivePrefixStore",
    "ResolvedReactivePrefix",
    "SKIP_SENTINEL_TOKEN",
    "compute_reactive_prefix_fingerprint",
    "compute_reactive_static_fingerprint",
    "normalize_compose_protocol",
    "parse_proactive_prose_output",
    "sanitize_tool_definitions",
    "should_use_reactive_continuation",
]
