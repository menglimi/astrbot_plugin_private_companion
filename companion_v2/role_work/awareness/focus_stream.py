"""Short-lived role state. Conversational material belongs to its exact source window.

Unbound legacy entries are left on disk to expire. Only the awareness service
can authorize stored summaries for a prompt.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import json
from typing import Any

from companion_v2.execution.models import digest, encode, stamp
from companion_v2.foundation.refs import ScopeKind

from .models import owner_key as role_owner_key, role_ref


FOCUS_STREAM_VERSION = "role.awareness.focus-stream.v1"
FOCUS_STREAM_PREFIX = FOCUS_STREAM_VERSION + ":"
FOCUS_STREAM_TTL_MINUTES = 30
FOCUS_STREAM_MAX_ENTRIES = 8
FOCUS_STREAM_MAX_SUMMARY_CHARS = 80
FOCUS_STREAM_MAX_MOOD_CHARS = 24
FOCUS_STREAM_MAX_HOOK_CHARS = 80
FOCUS_STREAM_MAX_PROMPT_CHARS = 220
FOCUS_STREAM_VISIBILITIES = frozenset({"private_pair", "group_public", "public"})


def _compact_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _clean_text(value: Any, *, limit: int) -> str:
    if not isinstance(value, str):
        return ""
    compact = " ".join(value.split()).strip()
    if len(compact) <= limit:
        return compact
    if limit <= 1:
        return compact[: max(0, limit)]
    return compact[: limit - 1].rstrip() + "…"


def _parse_utc(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=timezone.utc)


def _context_subject_id(context: Any) -> str:
    actor = getattr(context, "actor", None)
    subject = getattr(actor, "subject", None)
    sid = getattr(subject, "subject_id", "")
    if isinstance(sid, str) and sid.strip():
        return sid.strip()
    return ""


def _context_group_id(context: Any) -> str:
    scope = getattr(context, "scope", None)
    if getattr(scope, "kind", None) is ScopeKind.GROUP:
        gid = getattr(scope, "native_scope_id", "")
        return str(gid or "").strip()
    return ""


def _context_scope_digest(context: Any) -> str:
    # TaskContext.key includes the authenticated actor, both bindings and audience.
    return str(getattr(context, "key", "") or "")


def _context_sender_id(context: Any) -> str:
    actor = getattr(context, "actor", None)
    principal = getattr(actor, "principal", None)
    sender = getattr(principal, "native_account_id", "")
    return str(sender or "").strip()


def _group_scope_digest(context: Any) -> str:
    """Group+role+binding-revision scope key shared across speakers in the SAME group."""
    scope = getattr(context, "scope", None)
    binding = getattr(context, "role_binding", None)
    role = getattr(getattr(binding, "role", None), "subject_id", "")
    if getattr(scope, "kind", None) is not ScopeKind.GROUP or not role:
        return ""
    return "grp:" + digest([
        "focus-stream-group.v1",
        str(getattr(scope, "installation_id", "")),
        str(getattr(scope, "platform", "")),
        str(getattr(scope, "bot_id", "")),
        str(getattr(scope, "account_id", "")),
        str(getattr(scope, "native_scope_id", "")),
        str(role),
        str(getattr(binding, "revision", 0)),
    ])


@dataclass(frozen=True)
class FocusStreamEntry:
    """One bounded rolling consciousness entry (<= 80 chars summary & hook)."""

    at: str
    visibility: str
    origin_scope_key: str
    summary: str
    active_mood: str = ""
    unresolved_hook: str = ""
    origin_subject_id: str = ""
    origin_group_id: str = ""
    origin_sender_id: str = ""
    source: dict | None = None
    content_hash: str = ""
    trigger_id: str = ""

    def __post_init__(self) -> None:
        if self.visibility not in FOCUS_STREAM_VISIBILITIES:
            raise ValueError(f"invalid focus stream visibility: {self.visibility!r}")
        if _parse_utc(self.at) is None:
            raise ValueError("focus stream entry requires valid ISO timestamp")
        cleaned_summary = _clean_text(self.summary, limit=FOCUS_STREAM_MAX_SUMMARY_CHARS)
        if not cleaned_summary:
            raise ValueError("focus stream entry requires non-empty summary")
        object.__setattr__(self, "summary", cleaned_summary)
        object.__setattr__(self, "active_mood", _clean_text(self.active_mood, limit=FOCUS_STREAM_MAX_MOOD_CHARS))
        object.__setattr__(self, "unresolved_hook", _clean_text(self.unresolved_hook, limit=FOCUS_STREAM_MAX_HOOK_CHARS))
        object.__setattr__(self, "origin_scope_key", str(self.origin_scope_key or "").strip()[:128])
        object.__setattr__(self, "origin_subject_id", str(self.origin_subject_id or "").strip()[:128])
        object.__setattr__(self, "origin_group_id", str(self.origin_group_id or "").strip()[:128])
        object.__setattr__(self, "origin_sender_id", str(self.origin_sender_id or "").strip()[:128])

    def to_dict(self) -> dict[str, Any]:
        return {
            "at": self.at,
            "visibility": self.visibility,
            "origin_scope_key": self.origin_scope_key,
            "origin_subject_id": self.origin_subject_id,
            "origin_group_id": self.origin_group_id,
            "origin_sender_id": self.origin_sender_id,
            "source": self.source,
            "content_hash": self.content_hash,
            "trigger_id": self.trigger_id,
            "summary": self.summary,
            "active_mood": self.active_mood,
            "unresolved_hook": self.unresolved_hook,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> "FocusStreamEntry | None":
        if not isinstance(raw, Mapping):
            return None
        try:
            return cls(
                at=str(raw.get("at") or ""),
                visibility=str(raw.get("visibility") or ""),
                origin_scope_key=str(raw.get("origin_scope_key") or ""),
                origin_subject_id=str(raw.get("origin_subject_id") or ""),
                origin_group_id=str(raw.get("origin_group_id") or ""),
                origin_sender_id=str(raw.get("origin_sender_id") or ""),
                source=raw.get("source") if isinstance(raw.get("source"), dict) else None,
                content_hash=str(raw.get("content_hash") or ""),
                trigger_id=str(raw.get("trigger_id") or ""),
                summary=str(raw.get("summary") or ""),
                active_mood=str(raw.get("active_mood") or ""),
                unresolved_hook=str(raw.get("unresolved_hook") or ""),
            )
        except (TypeError, ValueError):
            return None

    @classmethod
    def from_context(
        cls,
        context: Any,
        *,
        at: datetime,
        summary: str,
        active_mood: str = "",
        unresolved_hook: str = "",
        visibility: str | None = None,
        source=None,
        content_hash: str = "",
        trigger_id: str = "",
    ) -> "FocusStreamEntry":
        scope = getattr(context, "scope", None)
        kind = getattr(scope, "kind", None)
        if visibility is None:
            resolved_vis = "group_public" if kind is ScopeKind.GROUP else "private_pair"
        else:
            resolved_vis = str(visibility).strip().lower()
        if resolved_vis == "public":
            resolved_scope_key = role_owner_key(context)
        elif resolved_vis == "group_public":
            resolved_scope_key = _group_scope_digest(context) or _context_scope_digest(context)
        else:
            resolved_scope_key = _context_scope_digest(context)
        return cls(
            at=stamp(at),
            visibility=resolved_vis,
            origin_scope_key=resolved_scope_key,
            source=json.loads(encode(source)) if source is not None else None,
            content_hash=content_hash,
            trigger_id=trigger_id,
            origin_subject_id=_context_subject_id(context) if resolved_vis == "private_pair" else "",
            origin_group_id=_context_group_id(context) if resolved_vis == "group_public" else "",
            origin_sender_id=_context_sender_id(context) if resolved_vis in ("group_public", "private_pair") else "",
            summary=summary,
            active_mood=active_mood,
            unresolved_hook=unresolved_hook,
        )


def prune_focus_entries(
    entries: Sequence[FocusStreamEntry | Mapping[str, Any]],
    *,
    at: datetime,
    ttl_minutes: int = FOCUS_STREAM_TTL_MINUTES,
    max_entries: int = FOCUS_STREAM_MAX_ENTRIES,
) -> tuple[FocusStreamEntry, ...]:
    """Keep only valid entries within ``ttl_minutes`` (default 30m), capped to ``max_entries`` (8)."""
    now = _parse_utc(at)
    if now is None:
        return ()
    cutoff = now - timedelta(minutes=max(1, int(ttl_minutes)))
    future_grace = now + timedelta(minutes=2)
    valid: list[tuple[datetime, FocusStreamEntry]] = []
    for item in entries:
        entry = item if isinstance(item, FocusStreamEntry) else FocusStreamEntry.from_dict(item)
        if entry is None:
            continue
        ts = _parse_utc(entry.at)
        if ts is None or ts < cutoff or ts > future_grace:
            continue
        valid.append((ts, entry))
    valid.sort(key=lambda pair: pair[0])
    kept = valid[-max(1, int(max_entries)) :]
    return tuple(entry for _, entry in kept)


def _entry_allowed_for_target(entry: FocusStreamEntry, target_context: Any) -> bool:
    scope = getattr(target_context, "scope", None)
    if getattr(scope, "kind", None) not in (ScopeKind.GROUP, ScopeKind.PRIVATE):
        return False
    if entry.visibility == "public":
        return entry.origin_scope_key == role_owner_key(target_context)
    if not entry.origin_scope_key:
        return False
    if scope.kind is ScopeKind.GROUP:
        if entry.visibility != "group_public" or not entry.origin_group_id:
            return False
        if entry.origin_group_id != _context_group_id(target_context):
            return False
        group_digest = _group_scope_digest(target_context)
        return entry.origin_scope_key in (group_digest, _context_scope_digest(target_context))
    if entry.origin_scope_key != _context_scope_digest(target_context):
        return False
    return bool(entry.visibility == "private_pair" and entry.origin_subject_id
                and entry.origin_subject_id == _context_subject_id(target_context))


def project_focus_stream(
    target_context: Any,
    entries: Sequence[FocusStreamEntry | Mapping[str, Any]],
    *,
    at: datetime,
    ttl_minutes: int = FOCUS_STREAM_TTL_MINUTES,
    max_entries: int = 4,
    max_chars: int = FOCUS_STREAM_MAX_PROMPT_CHARS,
) -> dict[str, Any] | None:
    """Project L3-filtered focus stream entries into compact JSON payload <= ``max_chars`` (220)."""
    now = _parse_utc(at)
    if now is None:
        return None
    pruned = prune_focus_entries(entries, at=now, ttl_minutes=ttl_minutes, max_entries=FOCUS_STREAM_MAX_ENTRIES)
    if not pruned:
        return None

    allowed = [entry for entry in pruned if _entry_allowed_for_target(entry, target_context)]
    if not allowed:
        return None

    # Most recent entries first, bounded by max_entries.
    recent_first = list(reversed(allowed))[: max(1, int(max_entries))]
    budget = max(64, int(max_chars))
    projected_items: list[dict[str, Any]] = []
    for entry in recent_first:
        ts = _parse_utc(entry.at)
        mins_ago = max(0, int((now - ts).total_seconds() // 60)) if ts is not None else 0
        # Map visibility to clean audience label without exposing internal IDs.
        channel_tag = "group" if entry.visibility == "group_public" else (
            "self" if entry.visibility == "public" else "private"
        )
        item: dict[str, Any] = {
            "m": mins_ago,
            "c": channel_tag,
            "s": entry.summary,
        }
        if entry.active_mood:
            item["mood"] = entry.active_mood
        if entry.unresolved_hook:
            item["hook"] = entry.unresolved_hook
        projected_items.append(item)

    payload: dict[str, Any] = {"focus": projected_items}
    while payload["focus"] and len(_compact_json(payload)) > budget:
        # First drop optional hook/mood from oldest kept item, then trim summary or drop oldest.
        tail = payload["focus"][-1]
        if "hook" in tail:
            tail.pop("hook", None)
            continue
        if "mood" in tail:
            tail.pop("mood", None)
            continue
        if len(payload["focus"]) > 1:
            payload["focus"].pop()
            continue
        # Single item still exceeds budget -> shrink summary cleanly so it always fits <= budget.
        overhead = len(_compact_json({"focus": [{**tail, "s": ""}]}))
        avail = max(4, budget - overhead - 1)
        tail["s"] = _clean_text(tail["s"], limit=avail)
        if len(_compact_json(payload)) > budget:
            return None
        break
    return payload if payload["focus"] else None


def render_focus_stream_json(
    target_context: Any,
    entries: Sequence[FocusStreamEntry | Mapping[str, Any]],
    *,
    at: datetime,
    ttl_minutes: int = FOCUS_STREAM_TTL_MINUTES,
    max_entries: int = 4,
    max_chars: int = FOCUS_STREAM_MAX_PROMPT_CHARS,
) -> str:
    """Render L3-filtered focus stream as a compact JSON string strictly <= ``max_chars``."""
    projected = project_focus_stream(
        target_context,
        entries,
        at=at,
        ttl_minutes=ttl_minutes,
        max_entries=max_entries,
        max_chars=max_chars,
    )
    if projected is None:
        return ""
    return _compact_json(projected)


class FocusStreamStore:
    """Per-role bounded rolling consciousness stream backed by ``runtime_metadata``."""

    def __init__(self, runtime: Any) -> None:
        self.runtime = runtime

    @staticmethod
    def key(context: Any) -> str:
        return FOCUS_STREAM_PREFIX + role_owner_key(context)

    def _decode(self, raw_value: Any, context: Any) -> list[FocusStreamEntry]:
        try:
            doc = json.loads(raw_value)
        except (TypeError, ValueError):
            return []
        if (
            not isinstance(doc, Mapping)
            or doc.get("version") != FOCUS_STREAM_VERSION
            or doc.get("role") != role_ref(context)
            or not isinstance(doc.get("entries"), list)
        ):
            return []
        out: list[FocusStreamEntry] = []
        for item in doc["entries"]:
            parsed = FocusStreamEntry.from_dict(item)
            if parsed is not None:
                out.append(parsed)
        return out

    def read_entries(self, context: Any, *, at: datetime | None = None) -> tuple[FocusStreamEntry, ...]:
        if self.runtime is None or not callable(getattr(self.runtime, "read_one", None)):
            return ()
        row = self.runtime.read_one(
            "SELECT value FROM runtime_metadata WHERE key = ?",
            (self.key(context),),
        )
        if row is None:
            return ()
        entries = self._decode(row["value"], context)
        if at is not None:
            return prune_focus_entries(entries, at=at)
        return tuple(entries[-FOCUS_STREAM_MAX_ENTRIES:])

    def append(
        self,
        context: Any,
        *,
        at: datetime,
        summary: str,
        active_mood: str = "",
        unresolved_hook: str = "",
        visibility: str | None = None,
        source=None,
        content_hash: str = "",
        trigger_id: str = "",
        connection: Any = None,
    ) -> FocusStreamEntry:
        """Append one rolling consciousness entry and prune expired/overflow items."""
        entry = FocusStreamEntry.from_context(
            context,
            at=at,
            summary=summary,
            active_mood=active_mood,
            unresolved_hook=unresolved_hook,
            visibility=visibility,
            source=source,
            content_hash=content_hash,
            trigger_id=trigger_id,
        )
        storage_key = self.key(context)

        def _write(conn: Any) -> None:
            row = conn.execute(
                "SELECT value FROM runtime_metadata WHERE key = ?",
                (storage_key,),
            ).fetchone()
            existing = self._decode(row["value"], context) if row is not None else []
            pruned = prune_focus_entries((*existing, entry), at=at)
            doc = {
                "version": FOCUS_STREAM_VERSION,
                "role": role_ref(context),
                "entries": [item.to_dict() for item in pruned],
                "updated_at": stamp(at),
            }
            conn.execute(
                """INSERT INTO runtime_metadata(key, value) VALUES (?, ?)
                   ON CONFLICT(key) DO UPDATE SET value = excluded.value""",
                (storage_key, encode(doc)),
            )

        if connection is not None:
            _write(connection)
        else:
            with self.runtime.transaction() as active_conn:
                _write(active_conn)
        return entry

    def project(
        self,
        context: Any,
        *,
        at: datetime,
        max_entries: int = 4,
        max_chars: int = FOCUS_STREAM_MAX_PROMPT_CHARS,
    ) -> dict[str, Any] | None:
        entries = self.read_entries(context, at=at)
        return project_focus_stream(
            context,
            entries,
            at=at,
            max_entries=max_entries,
            max_chars=max_chars,
        )


__all__ = [
    "FOCUS_STREAM_MAX_ENTRIES",
    "FOCUS_STREAM_MAX_HOOK_CHARS",
    "FOCUS_STREAM_MAX_MOOD_CHARS",
    "FOCUS_STREAM_MAX_PROMPT_CHARS",
    "FOCUS_STREAM_MAX_SUMMARY_CHARS",
    "FOCUS_STREAM_PREFIX",
    "FOCUS_STREAM_TTL_MINUTES",
    "FOCUS_STREAM_VERSION",
    "FOCUS_STREAM_VISIBILITIES",
    "FocusStreamEntry",
    "FocusStreamStore",
    "project_focus_stream",
    "prune_focus_entries",
    "render_focus_stream_json",
]
