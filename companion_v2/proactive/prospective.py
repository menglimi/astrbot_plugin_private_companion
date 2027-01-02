"""Organic shared relational glossary & unified prospective memory (pure domain).

Zero ``astrbot`` / ``astrbot_host`` imports, zero new SQLite tables, and zero
regex keyword extraction. Unifies:
- **External memory synergy mode**: structured ``open_loops`` (``<= 2`` active
  slots) and ``<core_memory>`` shared idioms/wishes returned by external memory
  linkage, gracefully backward-compatible with legacy payloads.
- **Local standalone mode**: active ``agenda_memos(purpose="open_loop")``, today's
  accepted ``calendar(kind="commitment")`` items, and V2 ``pinned`` / 7-day
  ``playful_seed`` memory atoms.

Deterministic lifecycle state (``soft_miss_count`` fade-out, 7-day trial
``playful_seed`` callback cap, and user dismissals) rides existing
``runtime_metadata`` so planning (``proactive.plan``) stays reliable across both
budget SLMs and flagship models while drafting (``proactive.speak``) keeps an
untouched KV-Cache prefix and pure free-form prose.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime, time, timedelta, timezone
import json
import re
from typing import Any
from zoneinfo import ZoneInfo

from companion_v2.agenda.models import AgendaTarget
from companion_v2.agenda.service import AgendaService, is_promised_callback_memo_id
from companion_v2.conversation.foreground import ContextContribution, ContributionState
from companion_v2.execution.models import TaskError, digest, encode, stamp
from companion_v2.foundation.refs import ScopeKind, ScopeRef, normalize_utc
from companion_v2.memory.models import AtomRef, PLAYFUL_SEED_TTL_DAYS, owner_key as memory_owner_key

from .configuration import GROUP, anchor_window, local_time


PROSPECTIVE_STATE_PREFIX = "prospective.organic_state.v1:"
MAX_STAGE1_PROSPECTIVE_INTENTIONS = 2
MAX_STAGE1_SHARED_IDIOMS = 4
MAX_DRAWER_ITEMS = 24
SOFT_MISS_FADE_THRESHOLD = 2
PLAYFUL_SEED_MAX_CALLBACKS = 1
REENGAGEMENT_WINDOW_HOURS = 72.0
MAX_TRACKED_STATE_ENTRIES = 128
MAX_CUSTOM_ANCHOR_WINDOWS = 6
MAX_CUSTOM_ANCHOR_TEXT_CHARS = 512

_VALID_SOURCES = frozenset({"external_memory", "pc_local"})
_VALID_OWNERS = frozenset({"bot", "user", "both"})
_VALID_RECURRENCES = frozenset({"", "once", "daily", "weekly", "situational"})
_VALID_VIBES = frozenset({"playful_seed", "confirmed"})
_CORE_LINE_PREFIX_RE = re.compile(
    r"^(?:[-*•·]\s*)?"
    r"(?:\[[^\]\n]{1,32}\](?:\s*\([^)\n]{1,64}\))?\s*)*"
)
_GLOSS_TAG_PREFIX_RE = re.compile(
    r"^(?P<tag>暗号|小习惯|小念头|双人默契|默契|约定|仪式)"
    r"(?:\s*[（(]\s*(?P<trial>试探中)\s*[）)])?"
    r"\s*(?:[:：]\s*)?"
)
_TRAILING_GLOSS_HINT_RE = re.compile(
    r"\s*[（(][^()（）\n]*(?:顺口玩梗|可直说|随心情|自然互动|不打卡)[^()（）\n]*[）)]\s*$"
)
_GLOSS_ARROW_RE = re.compile(
    r"^[「『\"'“‘]([^「」『』\"'“”‘’\n]{1,32})[」』\"'”’]\s*(?P<op>↔|<->|->|→|=|＝)\s*([^\n]{1,120})$"
)
_GLOSS_SECTION_MARKER_RE = re.compile(r"\[(?:双人默契|默契|暗号|小习惯|小念头|仪式)\]")
_GLOSS_SINGLE_RE = re.compile(
    r"^[「『\"'“‘]([^「」『』\"'“”‘’\n]{1,60})[」』\"'”’]$"
)
_WINDOW_TOKEN_RE = re.compile(r"([0-2]\d:[0-5]\d-[0-2]\d:[0-5]\d)")
_ANCHOR_LABEL_FORBIDDEN_DELIM_RE = re.compile(r"[,，;；\r\n]")


def external_gloss_synthetic_id(surface_phrase: str, true_meaning: str) -> str:
    """Deterministic synthetic ``core-*`` ID for a ``<core_memory>`` gloss pair."""
    surface = _clean_text(surface_phrase, 32)
    meaning = _clean_text(true_meaning, 120)
    if not surface or not meaning:
        return ""
    return "core-" + digest([surface, meaning])[:12]


def _external_gloss_alt_keys(surface_phrase: str, true_meaning: str) -> tuple[str, ...]:
    syn = external_gloss_synthetic_id(surface_phrase, true_meaning)
    if not syn:
        return ()
    return (syn, f"idiom:external_memory:{syn}")


def _clean_text(value: Any, limit: int = 120) -> str:
    if not isinstance(value, str):
        return ""
    return " ".join(value.split()).strip()[:limit]


def _parse_iso_utc(raw: Any, fallback_tz=timezone.utc) -> datetime | None:
    if isinstance(raw, datetime):
        dt = raw
    elif isinstance(raw, str) and raw.strip():
        text = raw.strip()
        if text.endswith(("Z", "z")):
            text = text[:-1] + "+00:00"
        try:
            dt = datetime.fromisoformat(text)
        except ValueError:
            return None
    else:
        return None
    if dt.tzinfo is None:
        if fallback_tz is None:
            return None
        dt = dt.replace(tzinfo=fallback_tz)
    return normalize_utc(dt, field="prospective timestamp")


def _safe_int(value: Any, default: int = 0, *, minimum: int = 0, maximum: int = 100) -> int:
    if isinstance(value, bool):
        return default
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return default
    return max(minimum, min(maximum, parsed))


def _norm_key(text: str) -> str:
    return "".join(ch.lower() for ch in str(text or "") if not ch.isspace())


@dataclass(frozen=True)
class CustomAnchorWindow:
    """One optional user-configured local anchor window (same-day, never crosses midnight)."""

    anchor_id: str
    label: str
    window: str
    start: time
    end: time


def _validate_custom_anchor_label(raw_label: Any) -> str:
    if raw_label is None:
        return ""
    if not isinstance(raw_label, str):
        raise ValueError("custom anchor window label must be text")
    stripped = raw_label.strip()
    if not stripped:
        return ""
    if (
        stripped.startswith("[")
        or _ANCHOR_LABEL_FORBIDDEN_DELIM_RE.search(stripped)
        or _WINDOW_TOKEN_RE.search(stripped)
    ):
        raise ValueError("custom anchor window label cannot start with '[' or contain delimiters/time ranges")
    cleaned = _clean_text(stripped.strip(" :：-—|"), 24)
    if cleaned.startswith("[") or _WINDOW_TOKEN_RE.search(cleaned):
        raise ValueError("custom anchor window label cannot start with '[' or contain time ranges")
    return cleaned


def parse_custom_anchor_windows(raw_value: Any) -> tuple[CustomAnchorWindow, ...]:
    """Parse optional custom anchor windows (empty default -> ``()``).

    Accepts either:
    - Empty string / ``None`` -> ``()``
    - JSON array of objects ``[{"label": "午茶", "window": "15:30-16:30"}]`` or strings
    - Comma / semicolon / newline separated entries like ``午茶 15:30-16:30, 21:40-22:15``

    Every window is validated with :func:`anchor_window` (same local day,
    ``start < end``, ``HH:MM-HH:MM``).
    """
    if raw_value is None:
        return ()
    if not isinstance(raw_value, str):
        raise ValueError("custom anchor windows must be text")
    text = raw_value.strip()
    if not text:
        return ()
    if len(text) > MAX_CUSTOM_ANCHOR_TEXT_CHARS or any(ord(ch) < 32 and ch not in "\t\n\r" for ch in text):
        raise ValueError("custom anchor windows are too long or contain control characters")

    raw_entries: list[tuple[str, str]] = []
    if text.startswith("["):
        try:
            loaded = json.loads(text)
        except ValueError as error:
            raise ValueError("custom anchor windows JSON is invalid") from error
        if not isinstance(loaded, list):
            raise ValueError("custom anchor windows JSON must be a list")
        for idx, entry in enumerate(loaded):
            if isinstance(entry, str):
                raw_entries.append(("", entry.strip()))
            elif isinstance(entry, Mapping):
                raw_label = entry.get("label") if "label" in entry else entry.get("name")
                label = _validate_custom_anchor_label(raw_label)
                win = str(entry.get("window") or "").strip()
                if not win and entry.get("start") and entry.get("end"):
                    win = f"{str(entry['start']).strip()}-{str(entry['end']).strip()}"
                raw_entries.append((label, win))
            else:
                raise ValueError(f"custom anchor window entry #{idx + 1} is invalid")
    else:
        for chunk in re.split(r"[,，;；\n]+", text):
            piece = chunk.strip()
            if not piece:
                continue
            matches = list(_WINDOW_TOKEN_RE.finditer(piece))
            if len(matches) != 1:
                raise ValueError("custom anchor windows require exactly one HH:MM-HH:MM per entry")
            match = matches[0]
            win = match.group(1)
            prefix = (piece[: match.start()] + " " + piece[match.end() :]).strip(" :：-—|")
            label = _validate_custom_anchor_label(prefix)
            raw_entries.append((label, win))

    if len(raw_entries) > MAX_CUSTOM_ANCHOR_WINDOWS:
        raise ValueError(f"at most {MAX_CUSTOM_ANCHOR_WINDOWS} custom anchor windows are supported")

    parsed: list[CustomAnchorWindow] = []
    seen_windows: set[str] = set()
    for index, (label, win) in enumerate(raw_entries, start=1):
        canonical = anchor_window(win)
        if canonical in seen_windows:
            raise ValueError("duplicate custom anchor window: " + canonical)
        seen_windows.add(canonical)
        start_s, _, end_s = canonical.partition("-")
        effective_label = label or f"自定义时段{index}"
        anchor_id = "custom_anchor_" + digest([effective_label, canonical])[:10]
        parsed.append(
            CustomAnchorWindow(
                anchor_id=anchor_id,
                label=effective_label,
                window=canonical,
                start=local_time(start_s),
                end=local_time(end_s),
            )
        )
    return tuple(parsed)


def format_custom_anchor_windows(raw_value: Any) -> str:
    """Canonical human-readable string for validated custom anchor windows."""
    windows = parse_custom_anchor_windows(raw_value)
    if not windows:
        return ""
    return ", ".join(f"{item.label} {item.window}" for item in windows)


@dataclass(frozen=True)
class SharedIdiomItem:
    """A shared inside joke, private codeword, or standing warm wish/ritual."""

    item_id: str
    source: str  # "external_memory" | "pc_local"
    kind: str  # "shared_idiom" | "playful_seed" | "ritual"
    surface_phrase: str
    true_meaning: str
    note: str = ""
    origin_vibe: str = "confirmed"  # "playful_seed" | "confirmed"
    natural_moment: str = ""
    valid_to: str = ""
    soft_miss_count: int = 0
    atom_id: str = ""
    atom_revision: int = 0
    provider_id: str = ""
    provider_label: str = ""
    target_label: str = ""
    role_label: str = ""
    context_key: str = ""
    synthetic_id: bool = False
    from_open_loop: bool = False

    @property
    def item_key(self) -> str:
        return f"idiom:{self.source}:{self.item_id}"

    def stage1_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "id": self.item_id,
            "kind": self.kind,
            "surface_phrase": self.surface_phrase,
            "true_meaning": self.true_meaning,
            "origin_vibe": self.origin_vibe,
        }
        if self.note:
            payload["note"] = self.note
        if self.natural_moment:
            payload["natural_moment"] = self.natural_moment
        if self.valid_to:
            payload["valid_to"] = self.valid_to
        if self.soft_miss_count > 0:
            payload["soft_miss_count"] = self.soft_miss_count
            payload["gentle_mention_only"] = True
        return payload


@dataclass(frozen=True)
class ProspectiveIntentionView:
    """Unified pure-domain view of a pending future promise, ritual, or commitment."""

    intention_id: str
    source: str  # "external_memory" | "pc_local"
    origin_kind: str  # "external_open_loop" | "pc_memo" | "pc_commitment" | "pc_memory_seed"
    kind: str  # "promise" | "unfinished_topic" | "ritual" | "commitment" | "playful_seed"
    owner: str  # "bot" | "user" | "both"
    topic: str
    surface_phrase: str = ""
    true_meaning: str = ""
    trigger_mode: str = "time_or_cue"  # "time" | "event_cue" | "soft_recurring" | "time_or_cue"
    due_at: str = ""
    recurrence: str = ""
    origin_vibe: str = "confirmed"  # "playful_seed" | "confirmed"
    valid_from: str = ""
    valid_to: str = ""
    supersedes_id: str = ""
    soft_miss_count: int = 0
    memo_id: str = ""
    memo_revision: int = 0
    atom_id: str = ""
    atom_revision: int = 0
    provider_id: str = ""
    provider_label: str = ""
    target_label: str = ""
    role_label: str = ""
    context_key: str = ""
    synthetic_id: bool = False
    from_open_loop: bool = False

    @property
    def item_key(self) -> str:
        return f"intent:{self.origin_kind}:{self.intention_id}"

    def stage1_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "id": self.intention_id,
            "source": self.source,
            "kind": self.kind,
            "owner": self.owner,
            "topic": self.topic,
            "origin_vibe": self.origin_vibe,
        }
        if self.surface_phrase:
            payload["surface_phrase"] = self.surface_phrase
        if self.true_meaning:
            payload["true_meaning"] = self.true_meaning
        if self.due_at:
            payload["due_at"] = self.due_at
        if self.recurrence:
            payload["recurrence"] = self.recurrence
        if self.valid_to:
            payload["valid_to"] = self.valid_to
        if self.soft_miss_count > 0:
            payload["soft_miss_count"] = self.soft_miss_count
            payload["gentle_mention_only"] = True
        return payload


@dataclass(frozen=True)
class ProspectiveCueBundle:
    """Bounded planning-stage prospective & shared-glossary cue payload."""

    intentions: tuple[ProspectiveIntentionView, ...] = ()
    idioms: tuple[SharedIdiomItem, ...] = ()
    external_prospective_received: bool = False

    @property
    def is_empty(self) -> bool:
        return not self.intentions and not self.idioms


# ---------------------------------------------------------------------------
# Deterministic runtime_metadata state (0 new SQLite tables)
# ---------------------------------------------------------------------------

def prospective_state_key(context_or_key: Any) -> str:
    key = context_or_key if isinstance(context_or_key, str) else getattr(context_or_key, "key", "")
    return PROSPECTIVE_STATE_PREFIX + str(key or "")


def _prune_bounded_mapping(entries: Mapping[str, Any], *, limit: int = MAX_TRACKED_STATE_ENTRIES) -> dict[str, Any]:
    if not isinstance(entries, Mapping):
        return {}
    cleaned = {
        str(k): dict(v)
        for k, v in entries.items()
        if isinstance(k, str) and k.strip() and isinstance(v, Mapping)
    }
    if len(cleaned) <= limit:
        return cleaned
    ordered = sorted(
        cleaned.items(),
        key=lambda pair: str(
            pair[1].get("updated_at")
            or pair[1].get("dismissed_at")
            or pair[1].get("last_missed_at")
            or pair[1].get("last_callback_at")
            or ""
        ),
        reverse=True,
    )
    return dict(ordered[:limit])


def _empty_prospective_state() -> dict[str, dict[str, Any]]:
    return {
        "soft_misses": {},
        "dismissed": {},
        "seed_callbacks": {},
        "delivered_activations": {},
    }


def _decode_prospective_state(raw_value: Any) -> dict[str, dict[str, Any]]:
    if not raw_value:
        return _empty_prospective_state()
    try:
        loaded = json.loads(raw_value)
    except (TypeError, ValueError):
        return _empty_prospective_state()
    if not isinstance(loaded, dict):
        return _empty_prospective_state()
    return {
        "soft_misses": _prune_bounded_mapping(loaded.get("soft_misses") or {}),
        "dismissed": _prune_bounded_mapping(loaded.get("dismissed") or {}),
        "seed_callbacks": _prune_bounded_mapping(loaded.get("seed_callbacks") or {}),
        "delivered_activations": _prune_bounded_mapping(loaded.get("delivered_activations") or {}),
    }


def _prospective_state_payload(context_or_key: Any, state: Mapping[str, Any]) -> dict[str, Any]:
    scope_key = ""
    window_key = ""
    if not isinstance(context_or_key, str):
        scope = getattr(context_or_key, "scope", None)
        scope_key = str(getattr(scope, "key", "") or "")
        if scope is not None and getattr(scope, "is_resolved", False) and getattr(scope, "kind", None) in (ScopeKind.PRIVATE, ScopeKind.GROUP):
            try:
                from companion_v2.conversation.reset import ConversationWindow
                window_key = ConversationWindow.from_scope(scope).key
            except (TypeError, ValueError):
                window_key = ""
    return {
        "soft_misses": _prune_bounded_mapping(state.get("soft_misses") or {}),
        "dismissed": _prune_bounded_mapping(state.get("dismissed") or {}),
        "seed_callbacks": _prune_bounded_mapping(state.get("seed_callbacks") or {}),
        "delivered_activations": _prune_bounded_mapping(state.get("delivered_activations") or {}),
        **({"scope_key": scope_key} if scope_key else {}),
        **({"window_key": window_key} if window_key else {}),
    }


def read_prospective_state(runtime: Any, context_or_key: Any) -> dict[str, dict[str, Any]]:
    """Read bounded per-window prospective lifecycle state from ``runtime_metadata``."""
    if runtime is None:
        return _empty_prospective_state()
    key = prospective_state_key(context_or_key)
    if key == PROSPECTIVE_STATE_PREFIX:
        return _empty_prospective_state()
    row = runtime.read_one("SELECT value FROM runtime_metadata WHERE key = ?", (key,))
    return _decode_prospective_state(row["value"] if row is not None else None)


def _save_prospective_state(runtime: Any, context_or_key: Any, state: Mapping[str, Any]) -> None:
    if runtime is None:
        return
    key = prospective_state_key(context_or_key)
    if key == PROSPECTIVE_STATE_PREFIX:
        return
    payload = _prospective_state_payload(context_or_key, state)
    with runtime.transaction() as connection:
        connection.execute(
            """INSERT INTO runtime_metadata(key, value) VALUES (?, ?)
               ON CONFLICT(key) DO UPDATE SET value = excluded.value""",
            (key, encode(payload)),
        )


def _mutate_prospective_state(runtime: Any, context_or_key: Any, mutator: Any) -> Any:
    """Atomically read, mutate, and persist per-window prospective state inside one SQLite transaction."""
    if runtime is None:
        result, _ = mutator(_empty_prospective_state())
        return result
    key = prospective_state_key(context_or_key)
    if key == PROSPECTIVE_STATE_PREFIX:
        result, _ = mutator(_empty_prospective_state())
        return result
    with runtime.transaction() as connection:
        row = connection.execute(
            "SELECT value FROM runtime_metadata WHERE key = ?",
            (key,),
        ).fetchone()
        state = _decode_prospective_state(row["value"] if row is not None else None)
        result, changed = mutator(state)
        if changed:
            payload = _prospective_state_payload(context_or_key, state)
            connection.execute(
                """INSERT INTO runtime_metadata(key, value) VALUES (?, ?)
                   ON CONFLICT(key) DO UPDATE SET value = excluded.value""",
                (key, encode(payload)),
            )
        return result


def effective_soft_miss_count(
    state: Mapping[str, Any],
    item_key: str,
    *,
    external_soft_miss_count: int = 0,
    alt_keys: Sequence[str] = (),
) -> int:
    soft_misses = state.get("soft_misses") if isinstance(state, Mapping) else {}
    best = max(0, int(external_soft_miss_count or 0))
    if isinstance(soft_misses, Mapping):
        for candidate in (item_key, *alt_keys):
            entry = soft_misses.get(candidate)
            if isinstance(entry, Mapping):
                best = max(best, _safe_int(entry.get("count"), 0))
    return best


def is_item_suppressed(
    state: Mapping[str, Any],
    item_key: str,
    *,
    external_soft_miss_count: int = 0,
    origin_vibe: str = "confirmed",
    alt_keys: Sequence[str] = (),
) -> bool:
    """Return True if an item was dismissed, faded by soft misses (>=2), or spent its playful_seed callback."""
    dismissed = state.get("dismissed") if isinstance(state, Mapping) else {}
    if isinstance(dismissed, Mapping):
        for candidate in (item_key, *alt_keys):
            if candidate and candidate in dismissed:
                return True
    misses = effective_soft_miss_count(
        state, item_key, external_soft_miss_count=external_soft_miss_count, alt_keys=alt_keys
    )
    if misses >= SOFT_MISS_FADE_THRESHOLD:
        return True
    if origin_vibe == "playful_seed":
        callbacks = state.get("seed_callbacks") if isinstance(state, Mapping) else {}
        if isinstance(callbacks, Mapping):
            for candidate in (item_key, *alt_keys):
                entry = callbacks.get(candidate)
                if isinstance(entry, Mapping) and _safe_int(entry.get("count"), 0) >= PLAYFUL_SEED_MAX_CALLBACKS:
                    return True
    return False


_PROMOTED_DURABLE_RETENTIONS = frozenset({"durable", "protected"})
_PROMOTED_CONFIRMED_BASES = frozenset({"stable_preference", "direct_fact", "explicit_plan"})


def _is_promoted_confirmed_atom(*, retention: str, discourse_basis: str) -> bool:
    return (
        retention in _PROMOTED_DURABLE_RETENTIONS
        or discourse_basis in _PROMOTED_CONFIRMED_BASES
    )


def _contribution_origin_vibe_for_seed_check(
    runtime: Any,
    context: Any,
    contribution: Any,
    atom_id: str,
    state: Mapping[str, Any],
) -> str:
    """Return ``'playful_seed'`` only when ``atom_id`` has a callback entry AND is still an unpromoted trial seed."""
    callbacks = state.get("seed_callbacks") if isinstance(state, Mapping) else None
    if not isinstance(callbacks, Mapping) or not callbacks:
        return "confirmed"
    candidates = (atom_id, f"idiom:pc_local:{atom_id}", f"intent:pc_memory_seed:{atom_id}")
    if not any(
        isinstance(callbacks.get(k), Mapping) and _safe_int(callbacks[k].get("count"), 0) >= PLAYFUL_SEED_MAX_CALLBACKS
        for k in candidates
    ):
        return "confirmed"
    raw_payload = getattr(contribution, "payload", None)
    if isinstance(raw_payload, str) and raw_payload.strip():
        try:
            doc = json.loads(raw_payload)
        except (TypeError, ValueError):
            doc = None
        if isinstance(doc, Mapping):
            retention = str(doc.get("retention") or "").strip().lower()
            basis = str(doc.get("discourse_basis") or "").strip().lower()
            if _is_promoted_confirmed_atom(retention=retention, discourse_basis=basis):
                return "confirmed"
    if runtime is not None and context is not None:
        try:
            row = runtime.read_one(
                """SELECT
                       json_extract(record_json, '$.proposal.retention') AS retention,
                       json_extract(record_json, '$.proposal.discourse_basis') AS discourse_basis
                   FROM memory_atoms
                   WHERE owner_key = ? AND atom_id = ? AND state = 'active'
                   ORDER BY revision DESC LIMIT 1""",
                (memory_owner_key(context), atom_id),
            )
            if row is not None:
                retention = str(row["retention"] or "").strip().lower()
                basis = str(row["discourse_basis"] or "").strip().lower()
                if _is_promoted_confirmed_atom(retention=retention, discourse_basis=basis):
                    return "confirmed"
        except Exception:
            pass
    return "playful_seed"


def is_memory_atom_suppressed(
    state: Mapping[str, Any],
    atom_id: str,
    *,
    origin_vibe: str = "confirmed",
) -> bool:
    """Return True if a V2 memory atom was dismissed, soft-miss faded, or (if still playful_seed) spent its 1-shot cap."""
    clean_id = _clean_text(atom_id, 160)
    if not clean_id or not isinstance(state, Mapping):
        return False
    return is_item_suppressed(
        state,
        clean_id,
        origin_vibe=origin_vibe,
        alt_keys=(
            f"idiom:pc_local:{clean_id}",
            f"intent:pc_memory_seed:{clean_id}",
        ),
    )


def filter_suppressed_prospective_memory_contributions(
    runtime: Any,
    context: Any,
    contributions: Sequence[Any],
    *,
    at: datetime | None = None,
) -> tuple[Any, ...]:
    """Read-only filter removing suppressed ``pc_memory_seed`` atoms from proactive memory materials.

    Prevents dismissed, Stage-1 retired, soft-miss faded, or 1-shot-exhausted standalone
    V2 ``pinned``/``playful_seed`` atoms from leaking back into Stage-1 ``stage1_memory``
    via ``MemoryContext.contact_capture()`` -> ``select_pinned()``.
    """
    _ = at  # reserved for callers passing timestamp context
    items = tuple(contributions)
    if (
        not items
        or runtime is None
        or context is None
        or getattr(getattr(context, "scope", None), "kind", None) is not ScopeKind.PRIVATE
    ):
        return items
    try:
        state = read_prospective_state(runtime, context)
    except Exception:
        return items
    if not (state.get("dismissed") or state.get("soft_misses") or state.get("seed_callbacks")):
        return items
    if state.get("delivered_activations"):
        try:
            state, _, _ = _apply_reengagement_in_memory(runtime, context, state)
        except Exception:
            pass
    filtered: list[Any] = []
    for contribution in items:
        owner = getattr(contribution, "owner", "")
        cid = str(getattr(contribution, "contribution_id", "") or "")
        if owner == "memory" and cid.startswith("memory:"):
            atom_id = cid.removeprefix("memory:")
            vibe = _contribution_origin_vibe_for_seed_check(
                runtime, context, contribution, atom_id, state,
            )
            if is_memory_atom_suppressed(state, atom_id, origin_vibe=vibe):
                continue
        filtered.append(contribution)
    return tuple(filtered)


def _prune_delivered_activations(
    delivered_activations: dict[str, Any],
    keys: Sequence[str],
    *,
    up_to: datetime | None = None,
) -> bool:
    """Remove pending ``delivered_activations`` entries matching ``keys`` (optionally bounded to ``delivered_at <= up_to``)."""
    key_set = {k for k in keys if k}
    if not key_set or not delivered_activations:
        return False
    removed = False
    for pending_key, entry in list(delivered_activations.items()):
        entry_keys = {pending_key}
        if isinstance(entry, Mapping):
            raw_alts = entry.get("alt_keys")
            if isinstance(raw_alts, (list, tuple)):
                entry_keys.update(_clean_text(ak, 240) for ak in raw_alts if isinstance(ak, str) and ak.strip())
        if not entry_keys.intersection(key_set):
            continue
        if up_to is not None:
            delivered_at = _parse_iso_utc(entry.get("delivered_at")) if isinstance(entry, Mapping) else None
            if delivered_at is not None and delivered_at > up_to:
                continue
        delivered_activations.pop(pending_key, None)
        removed = True
    return removed


def record_soft_miss(
    runtime: Any,
    context_or_key: Any,
    item_key: str,
    *,
    at: datetime,
    reason: str = "window_missed",
    alt_keys: Sequence[str] = (),
    dedup_window_hours: float = 0.0,
) -> dict[str, Any]:
    """Increment ``soft_miss_count`` deterministically; ``>= 2`` softly cools down and fades out.

    When ``dedup_window_hours > 0`` is passed (e.g. from automatic planning window
    skips), repeated ticks inside that same window do not double-count one miss.
    """
    clean_key = _clean_text(item_key, 240)
    if runtime is None or not clean_key:
        return {"item_key": clean_key, "soft_miss_count": 0, "faded": False}
    now = normalize_utc(at, field="soft miss timestamp")
    keys = [k for k in dict.fromkeys((clean_key, *(_clean_text(ak, 240) for ak in alt_keys if ak))) if k]

    def _mutate(state: dict[str, dict[str, Any]]) -> tuple[dict[str, Any], bool]:
        existing_entries = [state["soft_misses"].get(k) for k in keys if isinstance(state["soft_misses"].get(k), Mapping)]
        prev_count = max((_safe_int(e.get("count"), 0) for e in existing_entries), default=0)
        if dedup_window_hours > 0 and existing_entries:
            for e in existing_entries:
                last_dt = _parse_iso_utc(e.get("last_missed_at"))
                if last_dt is not None and (now - last_dt).total_seconds() < dedup_window_hours * 3600.0:
                    return (
                        {
                            "item_key": clean_key,
                            "soft_miss_count": prev_count,
                            "faded": prev_count >= SOFT_MISS_FADE_THRESHOLD,
                            "deduped": True,
                        },
                        False,
                    )
        count = prev_count + 1
        faded = count >= SOFT_MISS_FADE_THRESHOLD
        # Store reversible decay/cooldown strictly in ``soft_misses`` (NEVER permanent
        # ``state["dismissed"]`` erasure), so warm re-engagement via ``reset_soft_miss``
        # can cleanly revive the ritual.
        entry = {
            "count": count,
            "last_missed_at": stamp(now),
            "updated_at": stamp(now),
            "reason": _clean_text(reason, 64) or "window_missed",
            "faded": faded,
            **({"faded_at": stamp(now)} if faded else {}),
        }
        for k in keys:
            state["soft_misses"][k] = entry
        # A new soft-miss proves any earlier delivery at or before ``now`` was not re-engaged;
        # prune stale delivered_activations so a later unrelated user message never resurrects a faded item.
        _prune_delivered_activations(state["delivered_activations"], keys, up_to=now)
        return ({"item_key": clean_key, "soft_miss_count": count, "faded": faded}, True)

    return _mutate_prospective_state(runtime, context_or_key, _mutate)


def apply_stage1_prospective_outcome(
    runtime: Any,
    context: Any,
    bundle: ProspectiveCueBundle | None,
    brief: Mapping[str, Any] | None,
    *,
    at: datetime,
    purpose: str = "",
    candidate_intention_id: str | None = None,
) -> dict[str, Any]:
    """Deterministically apply planning-stage lifecycle updates (retire & targeted soft-miss fade).

    Send-side activation (1-shot ``playful_seed`` callback accounting and
    post-delivery user re-engagement tracking) is returned as ``pending_activation``
    and NEVER committed during Stage 1 — so Stage-2 ``[[PC_SKIP]]``, Persona Judge
    rejections, superseded input aborts, or failed deliveries can never prematurely
    burn a seed or erase soft-miss pressure.
    """
    summary: dict[str, Any] = {
        "retired": [],
        "seed_callbacks": [],
        "soft_missed": [],
        "pending_activation": None,
    }
    if runtime is None or context is None or bundle is None or not isinstance(brief, Mapping):
        return summary

    for raw_id in brief.get("retire_intentions") or ():
        if not isinstance(raw_id, str) or not raw_id.strip():
            continue
        matched = [
            item for item in bundle.intentions
            if item.intention_id == raw_id or item.item_key == raw_id
        ]
        matched_idioms = [
            item for item in bundle.idioms
            if item.item_id == raw_id or item.item_key == raw_id
        ]
        # Allow-list retire_intentions strictly against the active prospective bundle so
        # a hallucinated unrelated pinned_memory atom_id can never be silently dismissed.
        if not matched and not matched_idioms:
            continue
        alt = tuple(
            key
            for item in matched
            for key in (
                item.item_key,
                item.intention_id,
                item.memo_id,
                item.atom_id,
                *(
                    _external_gloss_alt_keys(item.surface_phrase, item.true_meaning)
                    if item.source == "external_memory"
                    else ()
                ),
            )
            if key
        ) + tuple(
            key
            for item in matched_idioms
            for key in (
                item.item_key,
                item.item_id,
                item.atom_id,
                *(
                    _external_gloss_alt_keys(item.surface_phrase, item.true_meaning)
                    if item.source == "external_memory"
                    else ()
                ),
            )
            if key
        )
        dismiss_prospective_item(
            runtime,
            context,
            alt[0] if alt else raw_id,
            at=at,
            reason="stage1_retired",
            alt_keys=(raw_id, *alt),
        )
        summary["retired"].append(raw_id)

    decision = brief.get("decision")
    activated_id = brief.get("activated_intention_id")
    if decision == "send" and isinstance(activated_id, str) and activated_id:
        for item in bundle.intentions:
            if activated_id in (item.intention_id, item.item_key, item.memo_id):
                syn_alts = (
                    _external_gloss_alt_keys(item.surface_phrase, item.true_meaning)
                    if item.source == "external_memory"
                    else ()
                )
                summary["pending_activation"] = {
                    "intention_id": item.intention_id,
                    "item_key": item.item_key,
                    "origin_vibe": item.origin_vibe,
                    "alt_keys": [
                        k for k in dict.fromkeys((
                            item.item_key, item.intention_id, item.memo_id, item.atom_id, activated_id, *syn_alts
                        ))
                        if k
                    ],
                    "has_soft_miss": bool(item.soft_miss_count > 0),
                }
                break
        if summary["pending_activation"] is None:
            for idiom in bundle.idioms:
                if activated_id in (idiom.item_id, idiom.item_key):
                    syn_alts = (
                        _external_gloss_alt_keys(idiom.surface_phrase, idiom.true_meaning)
                        if idiom.source == "external_memory"
                        else ()
                    )
                    summary["pending_activation"] = {
                        "intention_id": idiom.item_id,
                        "item_key": idiom.item_key,
                        "origin_vibe": idiom.origin_vibe,
                        "alt_keys": [
                            k for k in dict.fromkeys((
                                idiom.item_key, idiom.item_id, idiom.atom_id, activated_id, *syn_alts
                            ))
                            if k
                        ],
                        "has_soft_miss": bool(idiom.soft_miss_count > 0),
                    }
                    break
    elif decision == "skip" and purpose in ("greeting", "followup", "reminder", "chat", "care", "affection"):
        skip_reason = str(brief.get("skip_reason") or "")
        # Record soft-miss when a specific recurring intention OR the explicit
        # open-loop candidate (including local pc_memo) was skipped; unrelated skips
        # must NEVER erode or erase other intentions.
        explicit_candidate = candidate_intention_id.strip() if isinstance(candidate_intention_id, str) else ""
        explicit_skipped_id = brief.get("skipped_intention_id").strip() if isinstance(brief.get("skipped_intention_id"), str) else ""
        target_ids = {
            raw.strip()
            for raw in (explicit_candidate, explicit_skipped_id, brief.get("activated_intention_id"))
            if isinstance(raw, str) and raw.strip()
        }
        if target_ids and skip_reason in ("no_natural_opening", "repetitive", "respect_user_boundary", "purpose_mismatch"):
            for item in bundle.intentions:
                item_ids = {k for k in (item.intention_id, item.item_key, item.memo_id) if k}
                if not item_ids.intersection(target_ids):
                    continue
                is_recurring = (
                    item.trigger_mode == "soft_recurring"
                    or item.recurrence in ("daily", "weekly", "situational")
                )
                is_explicit_open_loop = (
                    item.origin_kind in ("pc_memo", "external_open_loop")
                    and bool(
                        (explicit_candidate and explicit_candidate in item_ids)
                        or (explicit_skipped_id and explicit_skipped_id in item_ids)
                    )
                )
                if not (is_recurring or is_explicit_open_loop):
                    continue
                syn_alts = (
                    _external_gloss_alt_keys(item.surface_phrase, item.true_meaning)
                    if item.source == "external_memory"
                    else ()
                )
                res = record_soft_miss(
                    runtime,
                    context,
                    item.item_key,
                    at=at,
                    reason=f"stage1_skip:{skip_reason}",
                    alt_keys=(item.intention_id, item.memo_id, item.atom_id, *syn_alts),
                    dedup_window_hours=12.0,
                )
                summary["soft_missed"].append(res)
    return summary


def commit_delivered_prospective_activation(
    runtime: Any,
    context: Any,
    activation: Mapping[str, Any] | None,
    *,
    at: datetime,
    contact_id: str = "",
) -> dict[str, Any]:
    """Commit prospective activation effects ONLY after confirmed outbound delivery.

    - ``playful_seed`` items consume their 1-shot callback budget here (idempotent per
      ``contact_id`` so multi-part messages never double-count).
    - Non-seed intentions with active ``soft_miss_count`` record a pending re-engagement
      timestamp; ``reset_soft_miss()`` only clears pressure once the user actually replies
      after ``delivered_at`` (via ``reconcile_prospective_reengagement()``).
    """
    summary: dict[str, Any] = {"seed_callbacks": [], "awaiting_reengagement": []}
    if runtime is None or context is None or not isinstance(activation, Mapping):
        return summary
    item_key = _clean_text(activation.get("item_key"), 240)
    intention_id = _clean_text(activation.get("intention_id"), 160)
    if not item_key:
        return summary
    origin_vibe = str(activation.get("origin_vibe") or "confirmed").strip().lower()
    raw_alts = activation.get("alt_keys")
    alt_keys = tuple(
        _clean_text(k, 240)
        for k in (raw_alts if isinstance(raw_alts, (list, tuple)) else ())
        if isinstance(k, str) and k.strip()
    )
    now = normalize_utc(at, field="prospective delivery commit time")
    clean_cid = _clean_text(contact_id, 160)
    keys = [k for k in dict.fromkeys((item_key, *alt_keys)) if k]

    def _mutate(state: dict[str, dict[str, Any]]) -> tuple[dict[str, Any], bool]:
        if origin_vibe == "playful_seed":
            if clean_cid and any(
                isinstance(state["seed_callbacks"].get(k), Mapping)
                and state["seed_callbacks"][k].get("last_contact_id") == clean_cid
                for k in keys
            ):
                return summary, False
            count = max((_safe_int((state["seed_callbacks"].get(k) or {}).get("count"), 0) for k in keys), default=0) + 1
            entry = {
                "count": count,
                "last_callback_at": stamp(now),
                "updated_at": stamp(now),
                **({"last_contact_id": clean_cid} if clean_cid else {}),
            }
            for k in keys:
                state["seed_callbacks"][k] = entry
            summary["seed_callbacks"].append(intention_id or item_key)
            return summary, True

        has_soft_miss = bool(activation.get("has_soft_miss")) or (
            effective_soft_miss_count(state, item_key, alt_keys=alt_keys) > 0
        )
        if has_soft_miss:
            state["delivered_activations"][item_key] = {
                "delivered_at": stamp(now),
                "updated_at": stamp(now),
                "intention_id": intention_id,
                "alt_keys": list(keys),
                **({"contact_id": clean_cid} if clean_cid else {}),
            }
            summary["awaiting_reengagement"].append(item_key)
            return summary, True
        return summary, False

    return _mutate_prospective_state(runtime, context, _mutate)


def _resolve_latest_user_input_at(runtime: Any, context: Any) -> datetime | None:
    try:
        from .linked_group import LinkedProactiveCoordinator, private_window_latest_input

        scope = getattr(context, "scope", None)
        mem_in = private_window_latest_input(runtime, scope) if scope is not None else None
        db_in = LinkedProactiveCoordinator(runtime).member_latest_input_at(context)
        candidates = [dt for dt in (mem_in, db_in) if dt is not None]
        if candidates:
            return max(candidates, key=lambda dt: normalize_utc(dt, field="prospective reengagement time"))
    except Exception:
        return None
    return None


def _apply_reengagement_in_memory(
    runtime: Any,
    context: Any,
    state: Mapping[str, Any],
    *,
    latest_user_input_at: datetime | None = None,
) -> tuple[dict[str, dict[str, Any]], list[str], bool]:
    """Pure read-only projection clearing soft-miss pressure after post-delivery user replies.

    Never opens a write transaction so callers running inside ``runtime.read_snapshot()``
    or read-only HTTP ``GET`` routes can safely project reconciled state without
    ``StorageOpenError``.
    """
    projected: dict[str, dict[str, Any]] = {
        "soft_misses": dict(state.get("soft_misses") or {}),
        "dismissed": dict(state.get("dismissed") or {}),
        "seed_callbacks": dict(state.get("seed_callbacks") or {}),
        "delivered_activations": dict(state.get("delivered_activations") or {}),
    }
    pending = projected["delivered_activations"]
    if not pending:
        return projected, [], False
    user_input_at = latest_user_input_at if latest_user_input_at is not None else _resolve_latest_user_input_at(runtime, context)
    if user_input_at is None:
        return projected, [], False
    user_input_utc = normalize_utc(user_input_at, field="prospective reengagement time")
    revived: list[str] = []
    changed = False
    for item_key, entry in list(pending.items()):
        if not isinstance(entry, Mapping):
            pending.pop(item_key, None)
            changed = True
            continue
        delivered_at = _parse_iso_utc(entry.get("delivered_at"))
        if delivered_at is None:
            pending.pop(item_key, None)
            changed = True
            continue
        if user_input_utc > delivered_at:
            raw_alts = entry.get("alt_keys")
            keys = [
                k for k in dict.fromkeys((
                    item_key,
                    *(_clean_text(ak, 240) for ak in (raw_alts if isinstance(raw_alts, (list, tuple)) else ()) if ak),
                ))
                if k
            ]
            # Defense in depth: if a newer soft-miss occurred after ``delivered_at`` (or the delivery
            # went un-replied past ``REENGAGEMENT_WINDOW_HOURS``), expire the stale pending activation
            # WITHOUT clearing ``soft_misses`` so faded rituals never resurrect.
            superseded_by_later_miss = False
            for k in keys:
                sm_entry = projected["soft_misses"].get(k)
                if isinstance(sm_entry, Mapping):
                    sm_dt = _parse_iso_utc(sm_entry.get("last_missed_at"))
                    if sm_dt is not None and sm_dt > delivered_at:
                        superseded_by_later_miss = True
                        break
            stale_delivery = (user_input_utc - delivered_at).total_seconds() > REENGAGEMENT_WINDOW_HOURS * 3600.0
            if superseded_by_later_miss or stale_delivery:
                pending.pop(item_key, None)
                changed = True
                continue
            for k in keys:
                projected["soft_misses"].pop(k, None)
                dismissed_entry = projected["dismissed"].get(k)
                if isinstance(dismissed_entry, Mapping) and dismissed_entry.get("reason") == "soft_miss_faded":
                    projected["dismissed"].pop(k, None)
            pending.pop(item_key, None)
            revived.append(item_key)
            changed = True
    return projected, revived, changed


def reconcile_prospective_reengagement(
    runtime: Any,
    context: Any,
    *,
    latest_user_input_at: datetime | None = None,
    persist: bool = True,
) -> list[str]:
    """Clear soft-miss pressure once real user input arrives strictly after a delivered activation."""
    if runtime is None or context is None:
        return []
    if not persist:
        state = read_prospective_state(runtime, context)
        _, revived, _ = _apply_reengagement_in_memory(
            runtime, context, state, latest_user_input_at=latest_user_input_at,
        )
        return revived
    resolved_input = latest_user_input_at
    if resolved_input is None:
        if not read_prospective_state(runtime, context)["delivered_activations"]:
            return []
        resolved_input = _resolve_latest_user_input_at(runtime, context)
        if resolved_input is None:
            return []

    def _mutate(state: dict[str, dict[str, Any]]) -> tuple[list[str], bool]:
        projected, revived, changed = _apply_reengagement_in_memory(
            runtime, context, state, latest_user_input_at=resolved_input,
        )
        if changed:
            state["soft_misses"] = projected["soft_misses"]
            state["dismissed"] = projected["dismissed"]
            state["seed_callbacks"] = projected["seed_callbacks"]
            state["delivered_activations"] = projected["delivered_activations"]
        return revived, changed

    return _mutate_prospective_state(runtime, context, _mutate)


def reset_soft_miss(
    runtime: Any,
    context_or_key: Any,
    item_key: str,
    *,
    alt_keys: Sequence[str] = (),
) -> bool:
    """Clear soft-miss pressure and reversible fade cooldown when the user warmly re-engages."""
    clean_key = _clean_text(item_key, 240)
    if runtime is None or not clean_key:
        return False
    keys = [k for k in dict.fromkeys((clean_key, *(_clean_text(ak, 240) for ak in alt_keys if ak))) if k]

    def _mutate(state: dict[str, dict[str, Any]]) -> tuple[bool, bool]:
        changed = False
        for k in keys:
            if k in state["soft_misses"]:
                state["soft_misses"].pop(k, None)
                changed = True
            # Also clean up any legacy soft_miss_faded tombstone while preserving explicit user dismissals.
            dismissed_entry = state["dismissed"].get(k)
            if isinstance(dismissed_entry, Mapping) and dismissed_entry.get("reason") == "soft_miss_faded":
                state["dismissed"].pop(k, None)
                changed = True
        return changed, changed

    return bool(_mutate_prospective_state(runtime, context_or_key, _mutate))


def record_playful_seed_callback(
    runtime: Any,
    context_or_key: Any,
    item_key: str,
    *,
    at: datetime,
    alt_keys: Sequence[str] = (),
    contact_id: str = "",
) -> dict[str, Any]:
    """Record a gentle callback for a 7-day ``playful_seed`` (bounded to ``<= 1``)."""
    clean_key = _clean_text(item_key, 240)
    if runtime is None or not clean_key:
        return {"item_key": clean_key, "callback_count": 0, "exhausted": False}
    now = normalize_utc(at, field="playful seed callback time")
    keys = [k for k in dict.fromkeys((clean_key, *(_clean_text(ak, 240) for ak in alt_keys if ak))) if k]
    clean_cid = _clean_text(contact_id, 160)

    def _mutate(state: dict[str, dict[str, Any]]) -> tuple[dict[str, Any], bool]:
        count = max((_safe_int((state["seed_callbacks"].get(k) or {}).get("count"), 0) for k in keys), default=0) + 1
        entry = {
            "count": count,
            "last_callback_at": stamp(now),
            "updated_at": stamp(now),
            **({"last_contact_id": clean_cid} if clean_cid else {}),
        }
        for k in keys:
            state["seed_callbacks"][k] = entry
        return (
            {
                "item_key": clean_key,
                "callback_count": count,
                "exhausted": count >= PLAYFUL_SEED_MAX_CALLBACKS,
            },
            True,
        )

    return _mutate_prospective_state(runtime, context_or_key, _mutate)


def dismiss_prospective_item(
    runtime: Any,
    context_or_key: Any,
    item_key: str,
    *,
    at: datetime,
    reason: str = "user_dismissed",
    alt_keys: Sequence[str] = (),
) -> dict[str, Any]:
    """Mark one prospective intention or shared idiom gently dismissed/retired."""
    clean_key = _clean_text(item_key, 240)
    if runtime is None or not clean_key:
        return {"item_key": clean_key, "dismissed": False}
    now = normalize_utc(at, field="prospective dismiss time")
    record = {
        "dismissed_at": stamp(now),
        "updated_at": stamp(now),
        "reason": _clean_text(reason, 64) or "user_dismissed",
    }
    keys = [k for k in dict.fromkeys((clean_key, *(_clean_text(k, 240) for k in alt_keys if k))) if k]

    def _mutate(state: dict[str, dict[str, Any]]) -> tuple[dict[str, Any], bool]:
        for key in keys:
            state["dismissed"][key] = record
        _prune_delivered_activations(state["delivered_activations"], keys)
        return ({"item_key": clean_key, "dismissed": True, "dismissed_at": record["dismissed_at"]}, True)

    return _mutate_prospective_state(runtime, context_or_key, _mutate)


# ---------------------------------------------------------------------------
# External Memory Linkage Payload Parsing (Rich Payload + Legacy Fallback)
# ---------------------------------------------------------------------------

def _extract_gloss_pairs_from_text(text: str) -> list[tuple[str, str, str, str]]:
    """Extract explicit structured gloss lines (e.g. ``「去补给」↔ 去超市采购``) from core memory text.

    Returns ``(surface_phrase, true_meaning, kind, origin_vibe)`` tuples.
    Supports both plain arrow notation and structured ``<core_memory>`` lines
    rendered by external memory providers (including ``[双人默契]`` prefixes,
    ``（试探中）`` trial markers, ``小念头：``/``小习惯：`` colons, and trailing
    parenthetical interaction hints).
    """
    if not isinstance(text, str) or not text.strip():
        return []
    found: list[tuple[str, str, str, str]] = []
    for raw_line in re.split(r"\n|</?core_memory>", text, flags=re.IGNORECASE):
        line = raw_line.strip()
        if not line or len(line) > 220 or line.startswith("<"):
            continue
        body = _CORE_LINE_PREFIX_RE.sub("", line).strip()
        if not body:
            continue
        tag = ""
        is_trial = False
        tag_match = _GLOSS_TAG_PREFIX_RE.match(body)
        if tag_match:
            tag = tag_match.group("tag") or ""
            is_trial = bool(tag_match.group("trial"))
            body = body[tag_match.end():].strip()
        body = _TRAILING_GLOSS_HINT_RE.sub("", body).strip()
        if not body:
            continue

        origin_vibe = "playful_seed" if is_trial else "confirmed"
        if is_trial or tag == "小念头":
            kind = "playful_seed"
        elif tag in ("小习惯", "仪式"):
            kind = "ritual"
        else:
            kind = "shared_idiom"

        match = _GLOSS_ARROW_RE.match(body)
        if match:
            op = match.group("op")
            has_glossary_marker = bool(tag) or bool(_GLOSS_SECTION_MARKER_RE.search(line))
            if op not in ("↔", "<->") and not has_glossary_marker:
                continue
            surface = _clean_text(match.group(1), 32)
            raw_meaning = _clean_text(match.group(3), 120)
            # Strip optional outer Chinese/curly quotes when written as 「去补给」↔「去超市采购」 or “去补给”↔“去超市采购”.
            meaning = re.sub(r"^[「『\"'“‘]([^「」『』\"'“”‘’]+)[」』\"'”’]$", r"\1", raw_meaning).strip()
            if surface and meaning and surface != meaning:
                found.append((surface, meaning, kind, origin_vibe))
            continue

        if tag in ("小习惯", "小念头", "仪式"):
            single = _GLOSS_SINGLE_RE.match(body)
            if single:
                phrase = _clean_text(single.group(1), 60)
                if phrase:
                    found.append((phrase[:32], phrase, kind, origin_vibe))
    return found


def _coerce_external_open_loop(
    raw: Mapping[str, Any],
    *,
    now: datetime,
    provider_id: str = "",
    provider_label: str = "",
    target_label: str = "",
    role_label: str = "",
    context_key: str = "",
) -> ProspectiveIntentionView | None:
    if not isinstance(raw, Mapping):
        return None
    status = str(raw.get("status") or "active").strip().lower()
    if status in ("resolved", "completed", "done", "cancelled", "canceled", "retired", "expired", "dismissed"):
        return None
    meta = raw.get("meta") if isinstance(raw.get("meta"), Mapping) else (
        raw.get("metadata") if isinstance(raw.get("metadata"), Mapping) else {}
    )
    meta_status = str(meta.get("status") or "").strip().lower()
    if meta_status in ("resolved", "completed", "done", "cancelled", "canceled", "retired", "expired", "dismissed"):
        return None

    valid_to_raw = raw.get("valid_to") or meta.get("valid_to") or raw.get("expires_at") or meta.get("expires_at") or ""
    valid_to_dt = _parse_iso_utc(valid_to_raw)
    if valid_to_dt is not None and valid_to_dt <= now:
        return None

    topic = _clean_text(raw.get("topic") or raw.get("content") or raw.get("title") or meta.get("topic"), 120)
    surface_phrase = _clean_text(raw.get("surface_phrase") or meta.get("surface_phrase"), 48)
    true_meaning = _clean_text(raw.get("true_meaning") or meta.get("true_meaning"), 120)
    if not topic and surface_phrase:
        topic = f"{surface_phrase}（{true_meaning}）" if true_meaning else surface_phrase
    if not topic:
        return None

    raw_id = _clean_text(raw.get("id") or raw.get("memory_id") or raw.get("loop_id"), 120)
    is_synthetic = not bool(raw_id)
    intention_id = raw_id or ("ext-loop-" + digest([topic, surface_phrase, str(raw.get("due_at") or "")])[:16])

    playful_flag = (
        raw.get("playful_seed") is True
        or meta.get("playful_seed") is True
        or str(raw.get("origin_vibe") or meta.get("origin_vibe") or "").strip().lower() == "playful_seed"
        or str(raw.get("admission") or meta.get("admission") or "").strip().lower() in ("playful_seed", "playful_wish")
    )
    origin_vibe = "playful_seed" if playful_flag else "confirmed"

    raw_kind = str(raw.get("kind") or meta.get("kind") or "promise").strip().lower()
    if raw_kind in ("ritual", "habit", "standing_ritual"):
        kind = "ritual"
    elif raw_kind in ("playful_seed", "playful_wish") or origin_vibe == "playful_seed":
        kind = "playful_seed"
    elif raw_kind in ("commitment", "appointment"):
        kind = "commitment"
    elif raw_kind in ("unfinished_topic", "todo"):
        kind = "unfinished_topic"
    else:
        kind = "promise"

    raw_owner = str(raw.get("owner") or meta.get("owner") or "both").strip().lower()
    owner = raw_owner if raw_owner in _VALID_OWNERS else "both"

    due_at = _clean_text(raw.get("due_at") or meta.get("due_at") or raw.get("trigger_hint") or meta.get("trigger_hint"), 64)
    raw_rec = str(raw.get("recurrence") or meta.get("recurrence") or "").strip().lower()
    recurrence = raw_rec if raw_rec in _VALID_RECURRENCES else ""
    trigger_mode = "soft_recurring" if recurrence in ("daily", "weekly", "situational") or kind == "ritual" else (
        "time" if due_at else "time_or_cue"
    )
    soft_miss = _safe_int(
        raw.get("soft_miss_count") if raw.get("soft_miss_count") is not None else meta.get("soft_miss_count"),
        0,
    )
    supersedes_id = _clean_text(raw.get("supersedes_id") or meta.get("supersedes_id"), 120)
    valid_from = _clean_text(raw.get("valid_from") or meta.get("valid_from") or raw.get("occurred_at"), 40)

    return ProspectiveIntentionView(
        intention_id=intention_id,
        source="external_memory",
        origin_kind="external_open_loop",
        kind=kind,
        owner=owner,
        topic=topic,
        surface_phrase=surface_phrase,
        true_meaning=true_meaning,
        trigger_mode=trigger_mode,
        due_at=due_at,
        recurrence=recurrence,
        origin_vibe=origin_vibe,
        valid_from=valid_from,
        valid_to=stamp(valid_to_dt) if valid_to_dt is not None else _clean_text(valid_to_raw, 40),
        supersedes_id=supersedes_id,
        soft_miss_count=soft_miss,
        provider_id=provider_id,
        provider_label=provider_label,
        target_label=target_label,
        role_label=role_label,
        context_key=context_key,
        synthetic_id=is_synthetic,
    )


def _coerce_external_idiom(
    raw: Mapping[str, Any],
    *,
    now: datetime,
    provider_id: str = "",
    provider_label: str = "",
    target_label: str = "",
    role_label: str = "",
    context_key: str = "",
) -> SharedIdiomItem | None:
    if not isinstance(raw, Mapping):
        return None
    meta = raw.get("meta") if isinstance(raw.get("meta"), Mapping) else (
        raw.get("metadata") if isinstance(raw.get("metadata"), Mapping) else {}
    )
    valid_to_raw = raw.get("valid_to") or meta.get("valid_to") or ""
    valid_to_dt = _parse_iso_utc(valid_to_raw)
    if valid_to_dt is not None and valid_to_dt <= now:
        return None
    surface = _clean_text(raw.get("surface_phrase") or meta.get("surface_phrase") or raw.get("phrase"), 48)
    meaning = _clean_text(raw.get("true_meaning") or meta.get("true_meaning") or raw.get("meaning"), 120)
    if not surface or not meaning:
        return None
    playful = (
        raw.get("playful_seed") is True
        or meta.get("playful_seed") is True
        or str(raw.get("origin_vibe") or meta.get("origin_vibe") or "").strip().lower() == "playful_seed"
    )
    raw_kind = str(raw.get("kind") or meta.get("kind") or meta.get("cue_kind") or "").strip().lower()
    kind = "playful_seed" if playful or raw_kind == "playful_seed" else (
        "ritual" if raw_kind in ("ritual", "standing_ritual", "habit") else "shared_idiom"
    )
    raw_id = _clean_text(raw.get("id") or raw.get("memory_id"), 120)
    is_synthetic = not bool(raw_id)
    item_id = raw_id or ("ext-idiom-" + digest([surface, meaning])[:14])
    return SharedIdiomItem(
        item_id=item_id,
        source="external_memory",
        kind=kind,
        surface_phrase=surface,
        true_meaning=meaning,
        note=_clean_text(raw.get("note") or meta.get("note"), 120),
        origin_vibe="playful_seed" if kind == "playful_seed" else "confirmed",
        natural_moment=_clean_text(raw.get("natural_moment") or meta.get("natural_moment") or raw.get("due_at"), 48),
        valid_to=stamp(valid_to_dt) if valid_to_dt is not None else _clean_text(valid_to_raw, 40),
        soft_miss_count=_safe_int(
            raw.get("soft_miss_count") if raw.get("soft_miss_count") is not None else meta.get("soft_miss_count"),
            0,
        ),
        provider_id=provider_id,
        provider_label=provider_label,
        target_label=target_label,
        role_label=role_label,
        context_key=context_key,
        synthetic_id=is_synthetic,
    )


def extract_external_prospective(
    raw_payload: Mapping[str, Any] | None,
    *,
    now: datetime,
    target_label: str = "",
    role_label: str = "",
    context_key: str = "",
) -> tuple[tuple[ProspectiveIntentionView, ...], tuple[SharedIdiomItem, ...]]:
    """Extract active external-memory ``open_loops`` and shared idioms with full legacy fallback."""
    if not isinstance(raw_payload, Mapping):
        return (), ()
    current = normalize_utc(now, field="external prospective time")
    provider_id = _clean_text(raw_payload.get("provider_id"), 64)
    provider_label = _clean_text(
        raw_payload.get("provider_label") or raw_payload.get("display_name"), 48
    )
    intentions: list[ProspectiveIntentionView] = []
    idioms: list[SharedIdiomItem] = []

    # 1. Explicit top-level structured open_loops (additive linkage contract).
    raw_loops = raw_payload.get("open_loops")
    if isinstance(raw_loops, (list, tuple)):
        for entry in raw_loops:
            parsed = _coerce_external_open_loop(
                entry, now=current, provider_id=provider_id, provider_label=provider_label,
                target_label=target_label, role_label=role_label, context_key=context_key
            )
            if parsed is not None:
                intentions.append(parsed)
                if parsed.surface_phrase and parsed.true_meaning:
                    idioms.append(
                        SharedIdiomItem(
                            item_id=parsed.intention_id,
                            source="external_memory",
                            kind="playful_seed" if parsed.origin_vibe == "playful_seed" else (
                                "ritual" if parsed.kind == "ritual" else "shared_idiom"
                            ),
                            surface_phrase=parsed.surface_phrase,
                            true_meaning=parsed.true_meaning,
                            note=parsed.topic if parsed.topic != parsed.surface_phrase else "",
                            origin_vibe=parsed.origin_vibe,
                            natural_moment=parsed.due_at,
                            valid_to=parsed.valid_to,
                            soft_miss_count=parsed.soft_miss_count,
                            provider_id=provider_id,
                            provider_label=provider_label,
                            target_label=target_label,
                            role_label=role_label,
                            context_key=context_key,
                            synthetic_id=parsed.synthetic_id,
                            from_open_loop=True,
                        )
                    )

    # 2. Explicit top-level shared_idioms / relational_glossary (if supplied).
    for field_name in ("shared_idioms", "relational_glossary"):
        raw_glossary = raw_payload.get(field_name)
        if isinstance(raw_glossary, (list, tuple)):
            for entry in raw_glossary:
                idiom = _coerce_external_idiom(
                    entry, now=current, provider_id=provider_id, provider_label=provider_label,
                    target_label=target_label, role_label=role_label, context_key=context_key
                )
                if idiom is not None:
                    idioms.append(idiom)

    # 3. Item-level structured metadata & core-memory gloss lines (100% backward-compatible!).
    raw_items = raw_payload.get("items")
    if isinstance(raw_items, (list, tuple)):
        for item in raw_items:
            if not isinstance(item, Mapping):
                continue
            item_kind = str(item.get("kind") or "").strip().lower()
            meta = item.get("meta") if isinstance(item.get("meta"), Mapping) else (
                item.get("metadata") if isinstance(item.get("metadata"), Mapping) else {}
            )
            is_item_loop = item_kind in ("open_loop", "promise", "ritual", "playful_seed") or meta.get("is_open_loop") is True
            parsed_item_loop = None
            if is_item_loop:
                parsed_item_loop = _coerce_external_open_loop(
                    item, now=current, provider_id=provider_id, provider_label=provider_label,
                    target_label=target_label, role_label=role_label, context_key=context_key
                )
                if parsed_item_loop is not None:
                    intentions.append(parsed_item_loop)
            if (
                (item.get("surface_phrase") or item.get("phrase") or meta.get("surface_phrase") or meta.get("phrase"))
                and (item.get("true_meaning") or item.get("meaning") or meta.get("true_meaning") or meta.get("meaning"))
            ):
                idiom = _coerce_external_idiom(
                    item, now=current, provider_id=provider_id, provider_label=provider_label,
                    target_label=target_label, role_label=role_label, context_key=context_key
                )
                if idiom is not None:
                    idioms.append(
                        replace(idiom, from_open_loop=True) if parsed_item_loop is not None else idiom
                    )
            content = item.get("content")
            if isinstance(content, str) and (
                "<core_memory>" in content.lower()
                or "core-memory" in content.lower()
                or "core_memory" in str(item.get("id") or "").lower()
                or "core_memory" in str(item.get("source") or "").lower()
                or "[双人默契]" in content
                or "↔" in content
            ):
                for surface, meaning, gloss_kind, gloss_vibe in _extract_gloss_pairs_from_text(content):
                    idioms.append(
                        SharedIdiomItem(
                            item_id=external_gloss_synthetic_id(surface, meaning),
                            source="external_memory",
                            kind=gloss_kind,
                            surface_phrase=surface,
                            true_meaning=meaning,
                            origin_vibe=gloss_vibe,
                            provider_id=provider_id,
                            provider_label=provider_label,
                            target_label=target_label,
                            role_label=role_label,
                            context_key=context_key,
                            synthetic_id=True,
                        )
                    )

    return tuple(intentions), tuple(idioms)


# ---------------------------------------------------------------------------
# Local Standalone Collection (Memos + Accepted Commitments + V2 Pinned/Seed Memory)
# ---------------------------------------------------------------------------

def _collect_standalone_memos(
    runtime: Any,
    context: Any,
    *,
    at: datetime,
    target_label: str = "",
    role_label: str = "",
) -> list[ProspectiveIntentionView]:
    if runtime is None or context is None or getattr(getattr(context, "scope", None), "kind", None) is not ScopeKind.PRIVATE:
        return []
    try:
        agenda = AgendaService(runtime)
        target = AgendaTarget(context.scope, context.role_binding.role, context.actor.subject)
        result = agenda.list_memos(
            context.actor, target=target, observed_at=at, limit=20, state="active", purpose="open_loop"
        )
        if result.failure is not None:
            return []
        memos = result.unwrap()
    except Exception:
        return []

    collected: list[ProspectiveIntentionView] = []
    for memo in memos:
        if memo.expired(at):
            continue
        if is_promised_callback_memo_id(memo.memo_id):
            continue
        title = _clean_text(memo.title, 80)
        body = _clean_text(memo.body, 120)
        topic = title if not body or body == title else f"{title}：{body}"
        due_str = ""
        if memo.schedule is not None:
            try:
                due_dt = memo.schedule.at(memo.sequence)
                if due_dt is not None:
                    due_str = stamp(due_dt)
            except Exception:
                due_str = ""
        collected.append(
            ProspectiveIntentionView(
                intention_id=memo.memo_id,
                source="pc_local",
                origin_kind="pc_memo",
                kind="unfinished_topic",
                owner="both",
                topic=topic[:120],
                trigger_mode="time" if due_str else "time_or_cue",
                due_at=due_str,
                origin_vibe="confirmed",
                valid_from=stamp(memo.created_at) if memo.created_at else "",
                valid_to=stamp(memo.expires_at) if memo.expires_at else "",
                memo_id=memo.memo_id,
                memo_revision=memo.revision,
                target_label=target_label,
                role_label=role_label,
                context_key=context.key,
            )
        )
    return collected


def _collect_standalone_commitments(
    calendar: Any,
    context: Any,
    *,
    at: datetime,
    timezone_name: str = "Asia/Shanghai",
    target_label: str = "",
    role_label: str = "",
) -> list[ProspectiveIntentionView]:
    if calendar is None or context is None:
        return []
    try:
        zone = ZoneInfo(timezone_name)
    except Exception:
        zone = timezone.utc
    local_date = at.astimezone(zone).date()
    start = datetime.combine(local_date, time.min, tzinfo=zone)
    end = datetime.combine(local_date + timedelta(days=1), time.min, tzinfo=zone)
    try:
        page = calendar.occurrences(context, start=start, end=end, kinds=("commitment",))
    except Exception:
        return []

    collected: list[ProspectiveIntentionView] = []
    for item in page.get("items") or ():
        if not isinstance(item, Mapping) or item.get("state") != "accepted":
            continue
        try:
            end_dt = datetime.fromisoformat(str(item["end"]))
            start_dt = datetime.fromisoformat(str(item["start"]))
            if end_dt <= at:
                continue
        except (KeyError, TypeError, ValueError):
            continue
        title = _clean_text(item.get("title"), 80)
        detail = _clean_text(item.get("detail"), 80)
        if not title:
            continue
        topic = f"{title}（{detail}）" if detail and detail != title else title
        due_label = f"{local_date.isoformat()} {start_dt.astimezone(zone).strftime('%H:%M')}"
        collected.append(
            ProspectiveIntentionView(
                intention_id=str(item.get("id") or digest([title, due_label])[:16]),
                source="pc_local",
                origin_kind="pc_commitment",
                kind="commitment",
                owner="both",
                topic=topic[:120],
                trigger_mode="time",
                due_at=due_label,
                origin_vibe="confirmed",
                valid_from=str(item.get("start") or ""),
                valid_to=str(item.get("end") or ""),
                target_label=target_label,
                role_label=role_label,
                context_key=context.key,
            )
        )
    return collected


def _collect_standalone_memory_glosses(
    runtime: Any,
    context: Any,
    *,
    at: datetime,
    target_label: str = "",
    role_label: str = "",
    memory_context: Any = None,
    memory: Any = None,
) -> tuple[list[ProspectiveIntentionView], list[SharedIdiomItem]]:
    """Read standalone V2 ``pinned`` shared idioms & 7-day ``playful_seed`` wishes.

    Enforces V2 memory governance (``delegated()``, ``memory.enabled``,
    ``automatic_context``, ``MemoryWriter.read()`` source/evidence revocation,
    ``memory_guards``, ``valid_from``/``valid_to``, private audience, and
    ``session`` scope) whenever ``memory_context`` or ``memory`` is supplied,
    and baseline audience/validity/session guards in raw-runtime fallback mode.
    """
    if runtime is None or context is None or getattr(getattr(context, "scope", None), "kind", None) is not ScopeKind.PRIVATE:
        return [], []
    audience = getattr(context, "audience", None)
    actor = getattr(context, "actor", None)
    if (
        audience is not None
        and actor is not None
        and getattr(audience, "recipients", None) != (getattr(actor, "subject", None),)
    ):
        return [], []

    resolved_mc = memory_context if memory_context is not None else getattr(memory, "context", None)
    resolved_writer = getattr(memory, "writer", None) or getattr(getattr(memory_context, "memory", None), "writer", None)
    if resolved_mc is not None:
        delegated_fn = getattr(resolved_mc, "delegated", None)
        if callable(delegated_fn):
            try:
                if delegated_fn(context):
                    return [], []
            except Exception:
                return [], []
    if resolved_writer is not None:
        try:
            resolved_writer.access.check(context, at=at)
            policy = resolved_writer.access.policy_for(context)
            if not getattr(policy, "enabled", True) or not getattr(policy, "automatic_context", True):
                return [], []
        except Exception:
            return [], []

    try:
        owner = memory_owner_key(context)
        rows = runtime.read_all(
            """SELECT atom_id, revision, scope_json, record_json FROM memory_atoms
               WHERE owner_key = ? AND state = 'active'
                 AND (
                   json_extract(record_json, '$.proposal.context_mode') = 'pinned'
                   OR json_extract(record_json, '$.proposal.discourse_basis') = 'playful_seed'
                   OR json_extract(record_json, '$.proposal.qualifiers.cue_kind') IN ('shared_idiom', 'ritual', 'playful_seed')
                 )
               ORDER BY updated_at DESC, atom_id DESC
               LIMIT 32""",
            (owner,),
        )
    except Exception:
        return [], []

    intentions: list[ProspectiveIntentionView] = []
    idioms: list[SharedIdiomItem] = []
    for row in rows:
        try:
            doc = json.loads(row["record_json"])
        except (TypeError, ValueError):
            continue
        if not isinstance(doc, Mapping) or doc.get("forgotten"):
            continue
        proposal = doc.get("proposal")
        if not isinstance(proposal, Mapping):
            continue
        valid_from_dt = _parse_iso_utc(proposal.get("valid_from"))
        if valid_from_dt is not None and valid_from_dt > at:
            continue
        valid_to_raw = proposal.get("valid_to")
        valid_to_dt = _parse_iso_utc(valid_to_raw)
        if valid_to_dt is not None and valid_to_dt <= at:
            continue
        retention = str(proposal.get("retention") or "").strip().lower()
        if retention == "session":
            try:
                raw_scope = row["scope_json"]
                row_scope = ScopeRef.restore(raw_scope if isinstance(raw_scope, dict) else json.loads(raw_scope))
            except Exception:
                continue
            if row_scope != context.scope:
                continue
        atom_id = str(row["atom_id"])
        atom_rev = int(row["revision"])
        if resolved_writer is not None:
            try:
                read_outcome = resolved_writer.read(context, AtomRef(atom_id, atom_rev), at=at)
                if not getattr(read_outcome, "is_success", False):
                    continue
            except Exception:
                continue
        qualifiers = proposal.get("qualifiers") if isinstance(proposal.get("qualifiers"), Mapping) else {}
        discourse_basis = str(proposal.get("discourse_basis") or "").strip().lower()
        cue_kind = str(qualifiers.get("cue_kind") or "").strip().lower()
        surface = _clean_text(qualifiers.get("surface_phrase"), 48)
        meaning = _clean_text(qualifiers.get("true_meaning"), 120)
        natural_moment = _clean_text(qualifiers.get("natural_moment") or qualifiers.get("due_at"), 48)
        predicate = _clean_text(proposal.get("predicate"), 64)
        obj = _clean_text(proposal.get("object"), 120)
        representation = _clean_text(proposal.get("representation"), 120)

        promoted_confirmed = _is_promoted_confirmed_atom(
            retention=retention, discourse_basis=discourse_basis,
        )
        is_playful = (
            discourse_basis == "playful_seed"
            or (cue_kind == "playful_seed" and not promoted_confirmed)
        )
        is_idiom = bool(surface and meaning) or cue_kind in ("shared_idiom", "ritual", "playful_seed")
        if not is_idiom and not is_playful:
            # Check explicit structured gloss notation inside pinned representation/object
            pairs = _extract_gloss_pairs_from_text(representation) or _extract_gloss_pairs_from_text(obj)
            if pairs:
                surface, meaning, inferred_kind, inferred_vibe = pairs[0]
                cue_kind = inferred_kind
                is_idiom = True
                if inferred_vibe == "playful_seed" and not promoted_confirmed:
                    is_playful = True

        if not is_idiom and not is_playful:
            continue

        effective_surface = surface or obj or predicate
        effective_meaning = meaning or representation or obj
        if is_playful:
            item_kind = "playful_seed"
        elif cue_kind in ("ritual", "standing_ritual", "habit") or (
            cue_kind == "playful_seed"
            and promoted_confirmed
            and (not surface or not meaning or surface == meaning or bool(natural_moment))
        ):
            item_kind = "ritual"
        else:
            item_kind = "shared_idiom"
        origin_vibe = "playful_seed" if is_playful else "confirmed"

        idioms.append(
            SharedIdiomItem(
                item_id=atom_id,
                source="pc_local",
                kind=item_kind,
                surface_phrase=effective_surface,
                true_meaning=effective_meaning,
                note=representation if representation and representation != effective_meaning else "",
                origin_vibe=origin_vibe,
                natural_moment=natural_moment,
                valid_to=stamp(valid_to_dt) if valid_to_dt is not None else "",
                atom_id=atom_id,
                atom_revision=atom_rev,
                target_label=target_label,
                role_label=role_label,
                context_key=context.key,
            )
        )
        if is_playful or item_kind == "ritual":
            topic = representation or (
                f"{effective_surface}（{effective_meaning}）"
                if effective_surface and effective_meaning and effective_surface != effective_meaning
                else effective_surface
            )
            intentions.append(
                ProspectiveIntentionView(
                    intention_id=atom_id,
                    source="pc_local",
                    origin_kind="pc_memory_seed",
                    kind="playful_seed" if is_playful else "ritual",
                    owner="both",
                    topic=topic[:120],
                    surface_phrase=surface,
                    true_meaning=meaning,
                    trigger_mode="soft_recurring",
                    due_at=natural_moment,
                    recurrence="situational" if is_playful else "daily",
                    origin_vibe=origin_vibe,
                    valid_to=stamp(valid_to_dt) if valid_to_dt is not None else "",
                    atom_id=atom_id,
                    atom_revision=atom_rev,
                    target_label=target_label,
                    role_label=role_label,
                    context_key=context.key,
                )
            )

    return intentions, idioms


def collect_standalone_prospective(
    runtime: Any,
    context: Any,
    *,
    at: datetime,
    calendar: Any = None,
    timezone_name: str = "Asia/Shanghai",
    target_label: str = "",
    role_label: str = "",
    memory_context: Any = None,
    memory: Any = None,
) -> tuple[tuple[ProspectiveIntentionView, ...], tuple[SharedIdiomItem, ...]]:
    """Collect local standalone open-loop memos, today's accepted commitments, and pinned/seed idioms."""
    current = normalize_utc(at, field="standalone prospective time")
    memos = _collect_standalone_memos(runtime, context, at=current, target_label=target_label, role_label=role_label)
    commitments = _collect_standalone_commitments(
        calendar, context, at=current, timezone_name=timezone_name, target_label=target_label, role_label=role_label
    )
    mem_intents, mem_idioms = _collect_standalone_memory_glosses(
        runtime,
        context,
        at=current,
        target_label=target_label,
        role_label=role_label,
        memory_context=memory_context,
        memory=memory,
    )
    return tuple(commitments + memos + mem_intents), tuple(mem_idioms)


# ---------------------------------------------------------------------------
# Unified Planning-Stage Bundle Builder (Bounded <= 2 Intentions, <= 4 Idioms)
# ---------------------------------------------------------------------------

def _intention_priority(item: ProspectiveIntentionView, *, local_date: str) -> tuple[int, int, int, str]:
    """Higher priority first (sorted ascending by tuple)."""
    due_today = 0 if (item.due_at and local_date and local_date in item.due_at) else 1
    source_rank = 0 if item.source == "external_memory" else 1
    kind_rank = {
        "commitment": 0,
        "promise": 1,
        "playful_seed": 2,
        "ritual": 3,
        "unfinished_topic": 4,
    }.get(item.kind, 5)
    return (due_today, kind_rank, source_rank, item.intention_id)


def build_stage1_prospective_bundle(
    runtime: Any,
    context: Any,
    *,
    at: datetime,
    external_payload: Mapping[str, Any] | None = None,
    calendar: Any = None,
    timezone_name: str = "Asia/Shanghai",
    max_intentions: int = MAX_STAGE1_PROSPECTIVE_INTENTIONS,
    max_idioms: int = MAX_STAGE1_SHARED_IDIOMS,
    memory_context: Any = None,
    memory: Any = None,
) -> ProspectiveCueBundle:
    """Unify external-memory and local standalone prospective intentions & shared idioms for planning only.

    Strictly read-only (never opens a write transaction so it is safe inside
    ``runtime.read_snapshot()`` and read-only HTTP ``GET`` routes).
    """
    current = normalize_utc(at, field="prospective bundle time")
    raw_state = read_prospective_state(runtime, context)
    state, _, _ = _apply_reengagement_in_memory(runtime, context, raw_state)
    ext_intents, ext_idioms = extract_external_prospective(
        external_payload, now=current, context_key=getattr(context, "key", "")
    )
    local_intents, local_idioms = collect_standalone_prospective(
        runtime,
        context,
        at=current,
        calendar=calendar,
        timezone_name=timezone_name,
        memory_context=memory_context,
        memory=memory,
    )

    superseded_ids = {
        item.supersedes_id
        for item in (*ext_intents, *local_intents)
        if item.supersedes_id
    }

    try:
        local_date = current.astimezone(ZoneInfo(timezone_name)).date().isoformat()
    except Exception:
        local_date = current.date().isoformat()

    filtered_intents: list[ProspectiveIntentionView] = []
    seen_intent_keys: set[str] = set()
    for item in sorted((*ext_intents, *local_intents), key=lambda entry: _intention_priority(entry, local_date=local_date)):
        if item.intention_id in superseded_ids:
            continue
        syn_alts = (
            _external_gloss_alt_keys(item.surface_phrase, item.true_meaning)
            if item.source == "external_memory"
            else ()
        )
        alt_keys = (item.intention_id, item.memo_id, item.atom_id, *syn_alts)
        if is_item_suppressed(
            state,
            item.item_key,
            external_soft_miss_count=item.soft_miss_count,
            origin_vibe=item.origin_vibe,
            alt_keys=alt_keys,
        ):
            continue
        dedup_sig = _norm_key(item.surface_phrase or item.topic)
        if not dedup_sig or dedup_sig in seen_intent_keys:
            continue
        seen_intent_keys.add(dedup_sig)
        eff_miss = effective_soft_miss_count(
            state, item.item_key, external_soft_miss_count=item.soft_miss_count, alt_keys=alt_keys
        )
        filtered_intents.append(replace(item, soft_miss_count=eff_miss))
        if len(filtered_intents) >= max(0, int(max_intentions)):
            break

    filtered_idioms: list[SharedIdiomItem] = []
    seen_idiom_keys: set[str] = set()
    for item in (*ext_idioms, *local_idioms):
        syn_alts = (
            _external_gloss_alt_keys(item.surface_phrase, item.true_meaning)
            if item.source == "external_memory"
            else ()
        )
        alt_keys = (item.item_id, item.atom_id, *syn_alts)
        if is_item_suppressed(
            state,
            item.item_key,
            external_soft_miss_count=item.soft_miss_count,
            origin_vibe=item.origin_vibe,
            alt_keys=alt_keys,
        ):
            continue
        dedup_sig = _norm_key(item.surface_phrase)
        if not dedup_sig or dedup_sig in seen_idiom_keys:
            continue
        seen_idiom_keys.add(dedup_sig)
        eff_miss = effective_soft_miss_count(
            state, item.item_key, external_soft_miss_count=item.soft_miss_count, alt_keys=alt_keys
        )
        filtered_idioms.append(replace(item, soft_miss_count=eff_miss))
        if len(filtered_idioms) >= max(0, int(max_idioms)):
            break

    # Check before filtering: a dismissed entry still confirms provider support.
    received = bool(ext_intents or ext_idioms) or (
        isinstance(external_payload, Mapping) and any(
            isinstance(external_payload.get(key), (tuple, list))
            for key in ("open_loops", "shared_idioms", "relational_glossary")
        )
    )
    return ProspectiveCueBundle(
        intentions=tuple(filtered_intents), idioms=tuple(filtered_idioms),
        external_prospective_received=received,
    )


def format_stage1_prospective_contribution(bundle: ProspectiveCueBundle | None) -> ContextContribution | None:
    """Build a compact planning-stage ``ContextContribution`` (zero drafting-prefix impact)."""
    if bundle is None or bundle.is_empty:
        return None
    doc: dict[str, Any] = {
        "meaning": "organic_prospective_and_shared_glossary_stage1_only",
        "playful_dual_meaning_note": (
            "暗号与小习惯是两人共同懂的默契：你同时知道表面俏皮话与真实含义，"
            "按此刻心情自由选择直说或眨眼玩梗；不打卡不催促，近聊已兑现或对方已叫停则跳过并写入 avoid。"
        ),
    }
    if bundle.intentions:
        doc["prospective_intentions"] = [item.stage1_dict() for item in bundle.intentions]
    if bundle.idioms:
        doc["shared_glossary"] = [item.stage1_dict() for item in bundle.idioms]
    payload = json.dumps(doc, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return ContextContribution(
        "prospective:cues:" + digest(payload),
        GROUP,
        "prospective_cues",
        ContributionState.READY,
        payload,
    )


# ---------------------------------------------------------------------------
# WebUI Projection ("双人默契与前瞻小约定")
# ---------------------------------------------------------------------------

_SOURCE_LABELS = {
    "external_memory": "外部记忆",
    "pc_local": "陪伴本地",
}
_KIND_LABELS = {
    "shared_idiom": "双人默契",
    "playful_seed": "试探小念头",
    "ritual": "双人默契",
    "promise": "待兑现约定",
    "commitment": "待兑现约定",
    "unfinished_topic": "待兑现约定",
}


def project_drawer_items(
    bundle: ProspectiveCueBundle,
    *,
    target_label: str = "",
    role_label: str = "",
    context_key: str = "",
) -> list[dict[str, Any]]:
    """Project a ``ProspectiveCueBundle`` into serene WebUI drawer cards."""
    cards: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    for idiom in bundle.idioms:
        card_id = f"idiom:{idiom.source}:{idiom.item_id}"
        if card_id in seen_ids:
            continue
        seen_ids.add(card_id)
        soft_kind = "playful_seed" if idiom.origin_vibe == "playful_seed" or idiom.kind == "playful_seed" else "shared_idiom"
        source_label = idiom.provider_label or _SOURCE_LABELS.get(idiom.source, "陪伴本地")
        cards.append(
            {
                "id": idiom.item_id,
                "item_key": idiom.item_key,
                "source": idiom.source,
                "provider_id": idiom.provider_id,
                "source_label": source_label,
                "kind": soft_kind,
                "kind_label": _KIND_LABELS.get(soft_kind, "双人默契"),
                "origin_kind": "external_idiom" if idiom.source == "external_memory" else "pc_memory_seed",
                "title": idiom.surface_phrase,
                "surface_phrase": idiom.surface_phrase,
                "true_meaning": idiom.true_meaning,
                "detail": idiom.note or idiom.true_meaning,
                "trigger_hint": idiom.natural_moment or ("7 天试探窗口" if soft_kind == "playful_seed" else ""),
                "valid_to": idiom.valid_to,
                "soft_miss_count": idiom.soft_miss_count,
                "atom_id": idiom.atom_id,
                "atom_revision": idiom.atom_revision,
                "memo_id": "",
                "memo_revision": 0,
                "target_label": idiom.target_label or target_label,
                "role_label": idiom.role_label or role_label,
                "context_key": idiom.context_key or context_key,
                "synthetic_id": bool(idiom.synthetic_id),
                "has_external_open_loop": bool(idiom.source == "external_memory" and idiom.from_open_loop),
            }
        )

    for intent in bundle.intentions:
        # Avoid duplicate card when the exact same atom_id or surface_phrase already appeared as an idiom.
        if intent.atom_id and f"idiom:{intent.source}:{intent.atom_id}" in seen_ids:
            continue
        if intent.intention_id and f"idiom:{intent.source}:{intent.intention_id}" in seen_ids:
            continue
        card_id = f"intent:{intent.origin_kind}:{intent.intention_id}"
        if card_id in seen_ids:
            continue
        seen_ids.add(card_id)
        soft_kind = (
            "playful_seed"
            if intent.origin_vibe == "playful_seed" or intent.kind == "playful_seed"
            else ("shared_idiom" if intent.kind == "ritual" else "promise")
        )
        source_label = intent.provider_label or _SOURCE_LABELS.get(intent.source, "陪伴本地")
        cards.append(
            {
                "id": intent.intention_id,
                "item_key": intent.item_key,
                "source": intent.source,
                "provider_id": intent.provider_id,
                "source_label": source_label,
                "kind": soft_kind,
                "kind_label": _KIND_LABELS.get(soft_kind, "待兑现约定"),
                "origin_kind": intent.origin_kind,
                "title": intent.topic,
                "surface_phrase": intent.surface_phrase,
                "true_meaning": intent.true_meaning,
                "detail": intent.true_meaning if intent.surface_phrase else "",
                "trigger_hint": intent.due_at or ("7 天试探窗口" if soft_kind == "playful_seed" else ""),
                "valid_to": intent.valid_to,
                "soft_miss_count": intent.soft_miss_count,
                "atom_id": intent.atom_id,
                "atom_revision": intent.atom_revision,
                "memo_id": intent.memo_id,
                "memo_revision": intent.memo_revision,
                "target_label": intent.target_label or target_label,
                "role_label": intent.role_label or role_label,
                "context_key": intent.context_key or context_key,
                "synthetic_id": bool(intent.synthetic_id),
                "has_external_open_loop": bool(intent.source == "external_memory" and intent.origin_kind == "external_open_loop"),
            }
        )

    return cards[:MAX_DRAWER_ITEMS]


__all__ = [
    "CustomAnchorWindow",
    "MAX_CUSTOM_ANCHOR_TEXT_CHARS",
    "MAX_CUSTOM_ANCHOR_WINDOWS",
    "MAX_DRAWER_ITEMS",
    "MAX_STAGE1_PROSPECTIVE_INTENTIONS",
    "MAX_STAGE1_SHARED_IDIOMS",
    "PLAYFUL_SEED_MAX_CALLBACKS",
    "PLAYFUL_SEED_TTL_DAYS",
    "PROSPECTIVE_STATE_PREFIX",
    "ProspectiveCueBundle",
    "ProspectiveIntentionView",
    "SOFT_MISS_FADE_THRESHOLD",
    "SharedIdiomItem",
    "apply_stage1_prospective_outcome",
    "build_stage1_prospective_bundle",
    "collect_standalone_prospective",
    "commit_delivered_prospective_activation",
    "dismiss_prospective_item",
    "effective_soft_miss_count",
    "external_gloss_synthetic_id",
    "extract_external_prospective",
    "filter_suppressed_prospective_memory_contributions",
    "format_custom_anchor_windows",
    "format_stage1_prospective_contribution",
    "is_item_suppressed",
    "is_memory_atom_suppressed",
    "parse_custom_anchor_windows",
    "project_drawer_items",
    "prospective_state_key",
    "read_prospective_state",
    "reconcile_prospective_reengagement",
    "record_playful_seed_callback",
    "record_soft_miss",
    "reset_soft_miss",
]
