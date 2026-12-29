"""Lossless Zone C state-fingerprint delta slimming for ``<companion_v2_context>``.

Slow-changing contextual sections (``role_state``, ``life``, ``awareness``,
``relationship``, ``expression_style``, ``public_reading``, ``world_location``,
``expression_guidance``, and static ``environment`` route/modality metadata)
frequently stay byte-identical across consecutive turns in the same conversation
window while occupying 1,500-4,000+ uncached tail tokens per turn.

This module implements an I-frame / P-frame state-fingerprint delta tracker:

* Turn 1 (or any session switch / history truncation / periodic keyframe refresh)
  emits the complete Zone C payload verbatim (I-frame) and records per-section
  canonical SHA-256 fingerprints and normalized snapshots.
* Subsequent turns within the same active continuity window (P-frames):
  - Byte-identical slow sections omit repeated prose/JSON shells and emit a
    compact lossless reference (``unchanged_since``, 8-hex ``fp``, and a terse
    scalar fact summary when applicable).
  - Partially changed slow sections emit only the recursive key-level JSON delta
    (falling back to full emission whenever the delta would not yield meaningful
    savings).
  - Sections removed since the baseline are explicitly reported; newly appearing
    sections are emitted in full.
  - Per-turn dynamic inputs (``private_reply_context``, ``conversation``,
    ``recall_query``, ``memory``, ``sent_messages``, ``environment.request_contents``,
    etc.) are never delta-elided.

All state is stored in a bounded LRU cache on the application object and never
mutates ``system_prompt`` or persisted conversation history.
"""

from __future__ import annotations

from collections import OrderedDict
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import threading
from typing import Any

from .core_reply_extra_slimmer import format_schedule_entry

# Slow-changing section titles inside details["companion_background"]["sections"].
DELTA_ELIGIBLE_BACKGROUND_TITLES: frozenset[str] = frozenset({
    "角色当前状态",
    "角色生活",
    "角色近期阅读书目",
    "跨窗口在场",
    "其他窗口近况",
    "窗口在场",
    "相处背景",
    "表达习惯参考",
})

# Volatile envelope timestamp keys ignored during semantic equality fingerprinting.
_VOLATILE_FINGERPRINT_KEYS: frozenset[str] = frozenset({
    "captured_at",
    "context_at",
    "observed_at",
    "recorded_at",
    "projected_at",
    "evaluated_at",
    "snapshot_at",
})

_DEFAULT_MAX_WINDOWS = 256
_DEFAULT_MAX_DELTA_STREAK = 6
_DEFAULT_MAX_DELTA_AGE_SECONDS = 1800.0
_DEFAULT_ROLE_STATE_REPEAT_TTL_SECONDS = 1800.0
_DEFAULT_ROLE_STATE_REPEAT_THRESHOLD = 2
_DELTA_SAVINGS_RATIO_THRESHOLD = 0.72
_ROLE_STATE_SECTION_TITLE = "角色当前状态"

ROLE_STATE_UNCHANGED_ANTI_REPEAT_NOTE = (
    "持续状态与上轮相同，仅作背景参考，勿在回复中重复复述。"
)

_ROLE_STATE_VOLATILE_KEYS: frozenset[str] = _VOLATILE_FINGERPRINT_KEYS | frozenset({
    "state_age_minutes",
    "recent_turn_clock",
    "awake_minutes",
    "slept_minutes",
    "minutes_until_wake",
    "elapsed_minutes",
    "remaining_minutes",
})
_ROLE_STATE_NON_SOMATIC_KEYS: frozenset[str] = frozenset({
    "calendar",
    "schedule",
    "schedule_items",
    "schedule_summary",
    "today_schedule",
    "today_remaining",
    "title",
    "instruction",
    "repeat_note",
})
_ROLE_STATE_SIGNAL_KEYS: frozenset[str] = frozenset({
    "revision",
    "embodied_prose",
    "values",
    "mood",
    "energy",
    "sleep",
    "hunger",
    "health",
    "busy",
    "cycle",
    "narrative",
})


def _strip_volatile_for_fingerprint(
    value: Any,
    *,
    ignored_keys: frozenset[str] = _VOLATILE_FINGERPRINT_KEYS,
) -> Any:
    if isinstance(value, Mapping):
        return {
            str(k): _strip_volatile_for_fingerprint(v, ignored_keys=ignored_keys)
            for k, v in value.items()
            if str(k) not in ignored_keys
        }
    if isinstance(value, list):
        return [_strip_volatile_for_fingerprint(item, ignored_keys=ignored_keys) for item in value]
    if isinstance(value, tuple):
        return [_strip_volatile_for_fingerprint(item, ignored_keys=ignored_keys) for item in value]
    return value


def canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
        default=str,
    )


def canonical_fingerprint(value: Any) -> str:
    normalized = _strip_volatile_for_fingerprint(value)
    return hashlib.sha256(canonical_json(normalized).encode("utf-8")).hexdigest()


def _extract_role_state_core(details: Mapping[str, Any]) -> tuple[Mapping[str, Any] | None, Mapping[str, Any] | None]:
    """Return ``(content, core)`` for the ``role_state`` section, or ``(None, None)``."""
    bg = details.get("companion_background")
    sections = bg.get("sections") if isinstance(bg, Mapping) else None
    if not isinstance(sections, (list, tuple)):
        return None, None
    target_section = next(
        (sec for sec in sections if isinstance(sec, Mapping) and sec.get("title") == _ROLE_STATE_SECTION_TITLE),
        None,
    )
    if target_section is None:
        return None, None

    content: Mapping[str, Any] | None = None
    materials = target_section.get("materials")
    if isinstance(materials, (list, tuple)):
        content = next(
            (
                mat["content"]
                for mat in materials
                if isinstance(mat, Mapping)
                and str(mat.get("kind") or "").strip() == "role_state"
                and isinstance(mat.get("content"), Mapping)
            ),
            None,
        )
        if content is None:
            content = next(
                (
                    mat["content"]
                    for mat in materials
                    if isinstance(mat, Mapping)
                    and str(mat.get("kind") or "").strip() not in ("role_schedule", "role_state_intensity", "activity_source_reference")
                    and isinstance(mat.get("content"), Mapping)
                ),
                None,
            )
    elif any(k in target_section for k in ("simulation", "values", "embodied_prose", "mood", "energy", "revision")):
        content = target_section

    if not isinstance(content, Mapping):
        return None, None
    sim = content.get("simulation")
    core = sim if isinstance(sim, Mapping) else content
    if not isinstance(sim, Mapping) and not any(k in core for k in _ROLE_STATE_SIGNAL_KEYS):
        return None, None
    return content, core


def _extract_role_state_token(details: Mapping[str, Any]) -> str | None:
    """Extract a stable identity token for ``role_state`` with zero DB queries.

    Prefers monotonic integer ``revision > 0`` (qualified by active sleep/stale
    transitions so wake-up shifts before refresh are treated as fresh), falling
    back to a canonical SHA-256 fingerprint of the somatic state payload.
    Returns ``None`` when no role-state somatic payload is present.
    """
    content, core = _extract_role_state_core(details)
    if content is None or core is None:
        return None
    sim = content.get("simulation")

    raw_rev = core.get("revision")
    if raw_rev is None and core is not content:
        raw_rev = content.get("revision")
    if type(raw_rev) is int and raw_rev > 0:
        sleep_exec = core.get("sleep_execution")
        if isinstance(sleep_exec, Mapping):
            sleep_state = str(sleep_exec.get("state") or "").strip()
            stale = bool(sleep_exec.get("pre_bedtime_state_stale"))
            if sleep_state in ("sleeping", "interrupted") or stale:
                return f"rev:{raw_rev}:sleep:{sleep_state or 'unknown'}:{int(stale)}"
        return f"rev:{raw_rev}"

    raw_somatic = (
        sim
        if isinstance(sim, Mapping)
        else {k: v for k, v in core.items() if str(k) not in _ROLE_STATE_NON_SOMATIC_KEYS}
    )
    stable_core = _strip_volatile_for_fingerprint(raw_somatic, ignored_keys=_ROLE_STATE_VOLATILE_KEYS)
    if not stable_core:
        return None
    digest = hashlib.sha256(canonical_json(stable_core).encode("utf-8")).hexdigest()[:16]
    return f"fp:{digest}"


def _role_state_is_active_sleep(details: Mapping[str, Any]) -> bool:
    """True when the role-state payload carries an active sleeping or interrupted receipt."""
    _content, core = _extract_role_state_core(details)
    if core is None:
        return False
    sleep_exec = core.get("sleep_execution")
    if not isinstance(sleep_exec, Mapping):
        return False
    return str(sleep_exec.get("state") or "").strip().lower() in ("sleeping", "interrupted")


def _extract_role_state_semantic_token(details: Mapping[str, Any]) -> str | None:
    """Extract a semantic state signature resilient to minor maintenance prose rewrites.

    Tracks coarse structural state dimensions (``sleep_execution.state``,
    interrupted awake-duration band, ``sleep_level``, ``busy_level``, coarse
    ``energy`` bucket, ``room_category``, ``outing_kind``, and ``world_location``
    room) while excluding free-text ``presence`` wording drift so periodic
    maintenance refreshes that remain in the exact same sleep/room state do not
    re-trigger full somatic prose injection. Falls back to ``_extract_role_state_token``.
    """
    content, core = _extract_role_state_core(details)
    if content is None or core is None:
        return None
    vals = core.get("values") if isinstance(core.get("values"), Mapping) else core
    sig: dict[str, str] = {}
    sleep_exec = core.get("sleep_execution")
    if isinstance(sleep_exec, Mapping):
        sleep_state = str(sleep_exec.get("state") or "").strip().lower()
        if sleep_state:
            sig["sleep_state"] = sleep_state
            if sleep_state == "interrupted":
                awake_minutes = sleep_exec.get("awake_minutes")
                if type(awake_minutes) is int and awake_minutes >= 0:
                    if awake_minutes <= 5:
                        sig["sleep_awake_band"] = "fresh"
                    elif awake_minutes <= 20:
                        sig["sleep_awake_band"] = "waking"
                    else:
                        sig["sleep_awake_band"] = "awake_long"
    if isinstance(vals, Mapping):
        for key in ("sleep_level", "busy_level", "room_category", "outing_kind"):
            val = vals.get(key)
            if isinstance(val, str) and val.strip():
                sig[key] = " ".join(val.split())[:48]
        energy = vals.get("energy")
        if type(energy) is int:
            sig["energy_bucket"] = "low" if energy < 40 else ("mid" if energy < 70 else "high")
    world_loc = details.get("world_location")
    if isinstance(world_loc, Mapping):
        room = world_loc.get("room") or world_loc.get("location")
        if isinstance(room, str) and room.strip():
            sig.setdefault("room", " ".join(room.split())[:36])
    if sig:
        return "sem:" + hashlib.sha256(canonical_json(sig).encode("utf-8")).hexdigest()[:16]
    return _extract_role_state_token(details)


def _mark_role_state_somatic_elided(details: dict[str, Any]) -> dict[str, Any]:
    """Mark the ``role_state`` section to elide unchanged somatic prose without pink-elephant text."""
    bg = details.get("companion_background")
    if not isinstance(bg, Mapping):
        return details
    sections = bg.get("sections")
    if not isinstance(sections, (list, tuple)):
        return details
    changed = False
    new_sections: list[Any] = []
    for sec in sections:
        if isinstance(sec, Mapping) and sec.get("title") == _ROLE_STATE_SECTION_TITLE and not changed:
            sec_copy = dict(sec)
            sec_copy["elide_somatic"] = True
            sec_copy.pop("repeat_note", None)
            new_sections.append(sec_copy)
            changed = True
        else:
            new_sections.append(sec)
    if not changed:
        return details
    out = dict(details)
    new_bg = dict(bg)
    new_bg["sections"] = new_sections
    out["companion_background"] = new_bg
    return out


def _annotate_role_state_repeat(
    details: dict[str, Any],
    *,
    note: str = ROLE_STATE_UNCHANGED_ANTI_REPEAT_NOTE,
) -> dict[str, Any]:
    """Attach *note* to the ``role_state`` section on a shallow copy without mutating *details*."""
    if not note:
        return details
    bg = details.get("companion_background")
    if not isinstance(bg, Mapping):
        return details
    sections = bg.get("sections")
    if not isinstance(sections, (list, tuple)):
        return details
    changed = False
    new_sections: list[Any] = []
    for sec in sections:
        if isinstance(sec, Mapping) and sec.get("title") == _ROLE_STATE_SECTION_TITLE and not changed:
            sec_copy = dict(sec)
            sec_copy["repeat_note"] = note
            new_sections.append(sec_copy)
            changed = True
        else:
            new_sections.append(sec)
    if not changed:
        return details
    out = dict(details)
    new_bg = dict(bg)
    new_bg["sections"] = new_sections
    out["companion_background"] = new_bg
    return out


def _reset_window_key_for_scope(scope: Any) -> str:
    """Derive the in-memory ConversationWindow reset key for *scope* without DB access."""
    if scope is None:
        return ""
    try:
        from companion_v2.conversation.reset import ConversationWindow

        return ConversationWindow.from_scope(scope).key
    except Exception:
        return ""


# Sections that carry compact live scalar cues (e.g. mood/energy/room) inside unchanged anchors.
_LIVE_ANCHOR_SECTIONS: frozenset[str] = frozenset({
    "角色当前状态",
    "world_location",
})


def _extract_compact_facts(value: Any, *, max_items: int = 6, max_val_chars: int = 96) -> dict[str, Any]:
    """Extract compact scalar/somatic cues without truncating or dropping embodied_prose."""
    facts: dict[str, Any] = {}
    embodied_cap = max(int(max_val_chars), 160)

    def _fit_text(raw: Any, limit: int) -> Any | None:
        if isinstance(raw, bool) or not isinstance(raw, (str, int, float)):
            return None
        if isinstance(raw, (int, float)):
            return raw
        text = " ".join(raw.split()).strip()
        if not text:
            return None
        if len(text) <= limit:
            return raw.strip()
        return text[: max(1, limit - 1)].rstrip("，,、；; ") + "…"

    def _visit(node: Any, prefix: str = "") -> None:
        if len(facts) >= max_items:
            return
        if isinstance(node, Mapping):
            # Prefer embodied_prose and simulation containers first so somatic prose is never lost.
            for preferred in (
                "embodied_prose",
                "simulation",
                "values",
                "state",
                "current",
                "room",
                "location",
                "activity",
                "mood",
                "energy",
            ):
                if preferred in node and len(facts) < max_items:
                    child = node[preferred]
                    cap = embodied_cap if preferred == "embodied_prose" else max_val_chars
                    fitted = _fit_text(child, cap)
                    if fitted is not None:
                        if preferred not in facts or preferred == "embodied_prose":
                            facts[preferred] = fitted
                    elif isinstance(child, Mapping):
                        _visit(child, preferred)
            for key, child in node.items():
                if len(facts) >= max_items:
                    return
                key_str = str(key)
                if key_str in _VOLATILE_FINGERPRINT_KEYS or key_str in ("instruction", "title", "kind", "ref"):
                    continue
                cap = embodied_cap if key_str == "embodied_prose" else max_val_chars
                fitted = _fit_text(child, cap)
                if fitted is not None:
                    if key_str not in facts:
                        facts[key_str] = fitted
                elif isinstance(child, Mapping) and key_str in ("content", "simulation", "values", "state"):
                    _visit(child, key_str)
                elif isinstance(child, list) and key_str in ("materials", "items"):
                    _visit(child, key_str)
        elif isinstance(node, list):
            for item in node[:3]:
                if len(facts) >= max_items:
                    break
                if isinstance(item, Mapping):
                    _visit(item, prefix)

    _visit(value)
    return facts


def compute_json_delta(baseline: Any, current: Any) -> tuple[Any, bool]:
    """Compute a recursive lossless diff between *baseline* and *current*.

    Returns ``(delta, is_smaller)`` where ``is_smaller`` is ``True`` only when
    encoding the delta is materially smaller than emitting *current* in full.
    """
    if not isinstance(baseline, Mapping) or not isinstance(current, Mapping):
        return current, False

    def _diff_mapping(old: Mapping[str, Any], new: Mapping[str, Any]) -> dict[str, Any]:
        changes: dict[str, Any] = {}
        for key, new_val in new.items():
            if str(key) in _VOLATILE_FINGERPRINT_KEYS:
                continue
            if key not in old:
                changes[key] = new_val
                continue
            old_val = old[key]
            if canonical_fingerprint(old_val) == canonical_fingerprint(new_val):
                continue
            if isinstance(old_val, Mapping) and isinstance(new_val, Mapping):
                nested = _diff_mapping(old_val, new_val)
                if nested:
                    changes[key] = nested
            else:
                changes[key] = new_val
        removed = [
            key for key in old
            if key not in new and str(key) not in _VOLATILE_FINGERPRINT_KEYS
        ]
        if removed:
            changes["_removed_keys"] = sorted(str(k) for k in removed)
        return changes

    delta = _diff_mapping(baseline, current)
    if not delta:
        return {}, True
    full_len = len(canonical_json(current))
    delta_len = len(canonical_json(delta))
    if full_len <= 0 or delta_len >= int(full_len * _DELTA_SAVINGS_RATIO_THRESHOLD):
        return current, False
    return delta, True


@dataclass
class _WindowBaseline:
    """Per-window Zone C I-frame snapshot used for subsequent P-frame delta slimming."""

    conversation_cid: str
    local_day: str
    keyframe_turn_ref: str
    keyframe_at: datetime
    keyframe_hhmm: str
    last_host_len: int
    delta_streak: int
    # title -> (sha256, normalized_section_dict, compact_facts)
    bg_sections: dict[str, tuple[str, dict[str, Any], dict[str, Any]]]
    # top-level slow keys ("expression_guidance", "world_location", "environment_static")
    top_fields: dict[str, tuple[str, Any, dict[str, Any]]]
    reset_window_key: str = ""


_IN_FLOW_TEMPORAL_ELISION_MAX_GAP_SECONDS = 20 * 60.0


@dataclass
class _RoleStateRepeatState:
    """Per-window bounded tracker for consecutive unchanged role_state injections."""

    conversation_cid: str
    local_day: str
    state_token: str
    last_turn_ref: str
    last_seen_at: datetime
    last_host_len: int
    streak: int = 1
    reset_window_key: str = ""
    semantic_token: str = ""


@dataclass
class _TemporalFlowState:
    """Per-window bounded tracker for in-flow temporal header elision."""

    local_day: str
    period: str
    last_turn_ref: str
    last_seen_at: datetime
    reset_window_key: str = ""


class ZoneCStateFingerprintTracker:
    """Thread-safe bounded LRU tracker for lossless Zone C state-fingerprint deltas."""

    def __init__(
        self,
        *,
        max_windows: int = _DEFAULT_MAX_WINDOWS,
        max_delta_streak: int = _DEFAULT_MAX_DELTA_STREAK,
        max_delta_age_seconds: float = _DEFAULT_MAX_DELTA_AGE_SECONDS,
        role_state_repeat_ttl_seconds: float = _DEFAULT_ROLE_STATE_REPEAT_TTL_SECONDS,
        role_state_repeat_threshold: int = _DEFAULT_ROLE_STATE_REPEAT_THRESHOLD,
    ) -> None:
        self._max_windows = max(1, int(max_windows))
        self._max_delta_streak = max(1, int(max_delta_streak))
        self._max_delta_age_seconds = max(60.0, float(max_delta_age_seconds))
        self._role_state_repeat_ttl_seconds = max(60.0, float(role_state_repeat_ttl_seconds))
        self._role_state_repeat_threshold = max(2, int(role_state_repeat_threshold))
        self._entries: OrderedDict[str, _WindowBaseline] = OrderedDict()
        self._role_state_entries: OrderedDict[str, _RoleStateRepeatState] = OrderedDict()
        self._temporal_entries: OrderedDict[str, _TemporalFlowState] = OrderedDict()
        self._lock = threading.Lock()

    def invalidate(self, window_key: str | None = None) -> int:
        with self._lock:
            if window_key is None:
                count = len(set(self._entries) | set(self._role_state_entries))
                self._entries.clear()
                self._role_state_entries.clear()
                self._temporal_entries.clear()
                return count
            removed_delta = self._entries.pop(window_key, None) is not None
            removed_role = self._role_state_entries.pop(window_key, None) is not None
            self._temporal_entries.pop(window_key, None)
            return 1 if (removed_delta or removed_role) else 0

    def invalidate_window(self, window: Any) -> int:
        """Invalidate cached baseline and role-state repeat entries matching a reset window."""
        target_key = getattr(window, "key", None)
        if not isinstance(target_key, str) or not target_key:
            return 0
        with self._lock:
            matched = {
                wkey
                for wkey, entry in self._entries.items()
                if entry.reset_window_key == target_key
            } | {
                wkey
                for wkey, entry in self._role_state_entries.items()
                if entry.reset_window_key == target_key
            }
            for wkey in matched:
                self._entries.pop(wkey, None)
                self._role_state_entries.pop(wkey, None)
                self._temporal_entries.pop(wkey, None)
            return len(matched)

    def _prune_expired_role_state_locked(self, current_now: datetime) -> None:
        while self._role_state_entries:
            oldest_key, oldest_entry = next(iter(self._role_state_entries.items()))
            if (current_now - oldest_entry.last_seen_at).total_seconds() > self._role_state_repeat_ttl_seconds:
                self._role_state_entries.pop(oldest_key, None)
            else:
                break
        while len(self._role_state_entries) > self._max_windows:
            self._role_state_entries.popitem(last=False)

    def observe_role_state(
        self,
        details: Mapping[str, Any],
        *,
        window_key: str,
        conversation_cid: str,
        turn_ref: str,
        host_history_len: int,
        local_day: str,
        now: datetime,
        reset_window_key: str = "",
        use_semantic_token: bool = False,
        preserve_across_reset: bool = False,
    ) -> tuple[int, bool]:
        """Track consecutive turns seeing the same unchanged ``role_state`` in a window.

        Returns ``(streak, should_annotate)``. Idempotent for same-turn retries,
        and resets immediately on new ``revision``/fingerprint (or semantic state
        change when ``use_semantic_token=True``), cid change, day rollover, or
        TTL expiry.
        """
        state_token = _extract_role_state_token(details)
        semantic_token = _extract_role_state_semantic_token(details) if use_semantic_token else ""
        with self._lock:
            self._prune_expired_role_state_locked(now)
            if state_token is None:
                self._role_state_entries.pop(window_key, None)
                return 0, False

            existing = self._role_state_entries.get(window_key)
            reset_needed = True
            if existing is not None:
                self._role_state_entries.move_to_end(window_key)
                age = (now - existing.last_seen_at).total_seconds()
                same_state = (
                    (use_semantic_token and bool(semantic_token) and existing.semantic_token == semantic_token)
                    or existing.state_token == state_token
                )
                history_reset = (not preserve_across_reset) and host_history_len < existing.last_host_len
                cid_changed = (not preserve_across_reset) and existing.conversation_cid != conversation_cid
                reset_needed = (
                    cid_changed
                    or existing.local_day != local_day
                    or not same_state
                    or history_reset
                    or age > self._role_state_repeat_ttl_seconds
                    or age < -5.0
                )

            if reset_needed:
                self._role_state_entries[window_key] = _RoleStateRepeatState(
                    conversation_cid=conversation_cid,
                    local_day=local_day,
                    state_token=state_token,
                    last_turn_ref=turn_ref,
                    last_seen_at=now,
                    last_host_len=host_history_len,
                    streak=1,
                    reset_window_key=reset_window_key,
                    semantic_token=semantic_token,
                )
                self._prune_expired_role_state_locked(now)
                return 1, False

            assert existing is not None
            if existing.last_turn_ref != turn_ref:
                existing.streak += 1
                existing.last_turn_ref = turn_ref
            existing.state_token = state_token
            if semantic_token:
                existing.semantic_token = semantic_token
            existing.conversation_cid = conversation_cid
            existing.last_seen_at = now
            existing.last_host_len = host_history_len
            if reset_window_key and not existing.reset_window_key:
                existing.reset_window_key = reset_window_key
            return existing.streak, existing.streak >= self._role_state_repeat_threshold

    def observe_temporal_flow(
        self,
        details: Mapping[str, Any],
        *,
        window_key: str,
        turn_ref: str,
        local_day: str,
        now: datetime,
        reset_window_key: str = "",
        temporal_query_active: bool = False,
    ) -> bool:
        """Return True when Zone C ``[此刻时空]`` can be cleanly elided on an in-flow turn."""
        if temporal_query_active:
            return False
        conv = details.get("conversation") if isinstance(details.get("conversation"), Mapping) else {}
        clock = conv.get("local_calendar_context") or conv.get("current_local_time")
        period = str(clock.get("period") or "").strip() if isinstance(clock, Mapping) else ""
        personal_dates = conv.get("personal_date_context")
        has_personal_dates = isinstance(personal_dates, Mapping) and bool(
            personal_dates.get("entries") or personal_dates.get("auto_anniversaries")
        )
        gap = conv.get("interaction_gap")
        gap_non_flow = False
        if isinstance(gap, Mapping):
            band = str(gap.get("band") or "").strip().lower()
            mins = gap.get("elapsed_minutes")
            days = gap.get("days_apart")
            if band in ("overnight", "same_day_pause"):
                gap_non_flow = True
            elif isinstance(days, int) and days >= 1:
                gap_non_flow = True
            elif isinstance(mins, (int, float)) and float(mins) >= 20.0:
                gap_non_flow = True

        with self._lock:
            existing = self._temporal_entries.get(window_key)
            can_elide = False
            if existing is not None:
                self._temporal_entries.move_to_end(window_key)
                age = (now - existing.last_seen_at).total_seconds()
                if (
                    existing.local_day == local_day
                    and existing.period == period
                    and -5.0 <= age <= _IN_FLOW_TEMPORAL_ELISION_MAX_GAP_SECONDS
                    and not has_personal_dates
                    and not gap_non_flow
                ):
                    can_elide = True
                if existing.last_turn_ref != turn_ref:
                    existing.local_day = local_day
                    existing.period = period
                    existing.last_turn_ref = turn_ref
                    existing.last_seen_at = now
                if reset_window_key and not existing.reset_window_key:
                    existing.reset_window_key = reset_window_key
            else:
                self._temporal_entries[window_key] = _TemporalFlowState(
                    local_day=local_day,
                    period=period,
                    last_turn_ref=turn_ref,
                    last_seen_at=now,
                    reset_window_key=reset_window_key,
                )
                while len(self._temporal_entries) > self._max_windows:
                    self._temporal_entries.popitem(last=False)
            return can_elide

    def _local_hhmm_and_day(self, details: Mapping[str, Any], now: datetime) -> tuple[str, str]:
        conv = details.get("conversation")
        if isinstance(conv, Mapping):
            clock = conv.get("current_local_time") or conv.get("local_calendar_context")
            if isinstance(clock, Mapping):
                iso_val = clock.get("iso") or clock.get("local_iso") or clock.get("datetime")
                if isinstance(iso_val, str) and len(iso_val) >= 16:
                    try:
                        parsed = datetime.fromisoformat(iso_val)
                        return parsed.strftime("%H:%M"), parsed.date().isoformat()
                    except ValueError:
                        pass
                day = clock.get("date") or clock.get("local_date")
                hm = clock.get("time") or clock.get("hhmm")
                if isinstance(day, str) and day and isinstance(hm, str) and len(hm) >= 5:
                    return hm[:5], day
        local_dt = now.astimezone() if now.tzinfo is not None else now.replace(tzinfo=timezone.utc)
        return local_dt.strftime("%H:%M"), local_dt.date().isoformat()

    def _extract_slow_snapshot(
        self,
        details: Mapping[str, Any],
    ) -> tuple[dict[str, tuple[str, dict[str, Any], dict[str, Any]]], dict[str, tuple[str, Any, dict[str, Any]]]]:
        bg_sections: dict[str, tuple[str, dict[str, Any], dict[str, Any]]] = {}
        bg = details.get("companion_background")
        if isinstance(bg, Mapping) and isinstance(bg.get("sections"), list):
            for section in bg["sections"]:
                if not isinstance(section, Mapping):
                    continue
                title = section.get("title")
                if not isinstance(title, str) or title not in DELTA_ELIGIBLE_BACKGROUND_TITLES:
                    continue
                sec_dict = dict(section)
                fp = canonical_fingerprint(sec_dict)
                facts = _extract_compact_facts(sec_dict)
                bg_sections[title] = (fp, sec_dict, facts)

        top_fields: dict[str, tuple[str, Any, dict[str, Any]]] = {}
        for key in ("expression_guidance", "world_location"):
            if key in details and details[key]:
                val = details[key]
                top_fields[key] = (
                    canonical_fingerprint(val),
                    val,
                    _extract_compact_facts(val) if isinstance(val, Mapping) else {},
                )

        env = details.get("environment")
        if isinstance(env, Mapping):
            static_env = {k: v for k, v in env.items() if k != "request_contents"}
            if static_env:
                top_fields["environment_static"] = (
                    canonical_fingerprint(static_env),
                    static_env,
                    {},
                )
        return bg_sections, top_fields

    def slim_details(
        self,
        details: dict[str, Any],
        *,
        window_key: str,
        conversation_cid: str,
        turn_ref: str,
        host_history_len: int,
        now: datetime | None = None,
        persisted_in_history: bool = False,
        pinned_zone_b_titles: frozenset[str] = frozenset(),
        pinned_zone_b_fingerprints: Mapping[str, str] | None = None,
        reset_window_key: str = "",
        elide_in_flow_temporal: bool = False,
        elide_repeated_somatic: bool = False,
        temporal_query_active: bool = False,
        preserve_across_reset: bool | None = None,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        """Slim details only when a prior Zone C frame is actually persisted in history."""
        if not window_key or not isinstance(details, dict) or not details:
            return details, {"mode": "bypass", "saved_chars": 0}

        current_now = now if isinstance(now, datetime) else datetime.now(timezone.utc)
        original_chars = len(canonical_json(details))
        if pinned_zone_b_titles:
            details = strip_pinned_zone_b_sections(
                details,
                pinned_titles=pinned_zone_b_titles,
                pinned_fingerprints=pinned_zone_b_fingerprints,
            )
        hhmm, local_day = self._local_hhmm_and_day(details, current_now)
        effective_preserve_across_reset = (
            bool(elide_repeated_somatic)
            if preserve_across_reset is None
            else bool(preserve_across_reset)
        )
        role_state_streak, role_state_repeated = self.observe_role_state(
            details,
            window_key=window_key,
            conversation_cid=conversation_cid,
            turn_ref=turn_ref,
            host_history_len=host_history_len,
            local_day=local_day,
            now=current_now,
            reset_window_key=reset_window_key,
            use_semantic_token=bool(elide_repeated_somatic),
            preserve_across_reset=effective_preserve_across_reset,
        )
        temporal_elided = (
            self.observe_temporal_flow(
                details,
                window_key=window_key,
                turn_ref=turn_ref,
                local_day=local_day,
                now=current_now,
                reset_window_key=reset_window_key,
                temporal_query_active=temporal_query_active,
            )
            if elide_in_flow_temporal
            else False
        )
        somatic_elided = bool(role_state_repeated and elide_repeated_somatic)
        apply_repeat_note = bool(role_state_repeated and not elide_repeated_somatic)
        if not persisted_in_history:
            if somatic_elided:
                out_details = _mark_role_state_somatic_elided(details)
            elif apply_repeat_note:
                out_details = _annotate_role_state_repeat(details)
            else:
                out_details = details
            slimmed_chars = len(canonical_json(out_details))
            saved_chars = max(0, original_chars - slimmed_chars)
            return out_details, {
                "mode": "ephemeral_full",
                "original_chars": original_chars,
                "slimmed_chars": slimmed_chars,
                "saved_chars": saved_chars,
                "ghost_hashes_emitted": 0,
                "role_state_repeat_streak": role_state_streak,
                "role_state_anti_repeat_applied": role_state_repeated,
                "role_state_somatic_elided": somatic_elided,
                "temporal_elided": temporal_elided,
            }
        bg_now, top_now = self._extract_slow_snapshot(details)
        if not bg_now and not top_now:
            out_details = _annotate_role_state_repeat(details) if role_state_repeated else details
            return out_details, {
                "mode": "no_slow_sections",
                "saved_chars": 0,
                "role_state_repeat_streak": role_state_streak,
                "role_state_anti_repeat_applied": role_state_repeated,
            }

        with self._lock:
            baseline = self._entries.get(window_key)
            if baseline is not None:
                self._entries.move_to_end(window_key)

            # Idempotent re-invocation on the exact same I-frame turn keeps full output.
            if baseline is not None and baseline.keyframe_turn_ref == turn_ref:
                baseline.bg_sections = bg_now
                baseline.top_fields = top_now
                baseline.last_host_len = host_history_len
                if reset_window_key and not baseline.reset_window_key:
                    baseline.reset_window_key = reset_window_key
                out_details = _annotate_role_state_repeat(details) if role_state_repeated else details
                return out_details, {
                    "mode": "keyframe_repeat",
                    "saved_chars": 0,
                    "role_state_repeat_streak": role_state_streak,
                    "role_state_anti_repeat_applied": role_state_repeated,
                }

            needs_keyframe = (
                baseline is None
                or baseline.conversation_cid != conversation_cid
                or baseline.local_day != local_day
                or host_history_len < baseline.last_host_len
                or baseline.delta_streak >= self._max_delta_streak
                or (current_now - baseline.keyframe_at).total_seconds() > self._max_delta_age_seconds
                or (current_now - baseline.keyframe_at).total_seconds() < -5.0
            )
            if needs_keyframe:
                self._entries[window_key] = _WindowBaseline(
                    conversation_cid=conversation_cid,
                    local_day=local_day,
                    keyframe_turn_ref=turn_ref,
                    keyframe_at=current_now,
                    keyframe_hhmm=hhmm,
                    last_host_len=host_history_len,
                    delta_streak=0,
                    bg_sections=bg_now,
                    top_fields=top_now,
                    reset_window_key=reset_window_key,
                )
                while len(self._entries) > self._max_windows:
                    self._entries.popitem(last=False)
                out_details = _annotate_role_state_repeat(details) if role_state_repeated else details
                return out_details, {
                    "mode": "keyframe",
                    "saved_chars": 0,
                    "role_state_repeat_streak": role_state_streak,
                    "role_state_anti_repeat_applied": role_state_repeated,
                }

            assert baseline is not None
            baseline_hhmm = baseline.keyframe_hhmm
            base_bg = dict(baseline.bg_sections)
            base_top = dict(baseline.top_fields)
            baseline.delta_streak += 1
            baseline.last_host_len = host_history_len

        # Build P-frame delta copy outside the lock.
        original_chars = len(canonical_json(details))
        slimmed = dict(details)
        unchanged_map: dict[str, Any] = {}
        removed_titles: list[str] = []
        delta_sections = 0
        unchanged_count = 0

        bg = details.get("companion_background")
        if isinstance(bg, Mapping) and isinstance(bg.get("sections"), list):
            new_sections: list[Any] = []
            seen_slow_titles: set[str] = set()
            for section in bg["sections"]:
                if not isinstance(section, Mapping):
                    new_sections.append(section)
                    continue
                title = section.get("title")
                if not isinstance(title, str) or title not in DELTA_ELIGIBLE_BACKGROUND_TITLES:
                    new_sections.append(section)
                    continue
                seen_slow_titles.add(title)
                cur_fp, cur_dict, cur_facts = bg_now[title]
                base_entry = base_bg.get(title)
                if base_entry is None:
                    # Newly appeared slow section -> emit in full (zero info loss).
                    new_sections.append(section)
                    continue
                base_fp, base_dict, base_facts = base_entry
                if cur_fp == base_fp:
                    if title in _LIVE_ANCHOR_SECTIONS and base_facts:
                        unchanged_map[title] = {"fp": cur_fp[:8], **base_facts}
                    else:
                        unchanged_map[title] = cur_fp[:8]
                    unchanged_count += 1
                    continue
                # Partially changed -> emit compact field-level delta when smaller.
                delta_obj, is_smaller = compute_json_delta(base_dict, cur_dict)
                if is_smaller and delta_obj:
                    new_sections.append({
                        "title": title,
                        "delta_since": baseline_hhmm,
                        "fp": cur_fp[:8],
                        "changes": delta_obj,
                    })
                    delta_sections += 1
                else:
                    new_sections.append(section)

            for base_title in sorted(base_bg):
                if base_title not in seen_slow_titles:
                    removed_titles.append(base_title)

            updated_bg = dict(bg)
            if new_sections:
                updated_bg["sections"] = new_sections
            else:
                updated_bg.pop("sections", None)
            if updated_bg:
                slimmed["companion_background"] = updated_bg
            else:
                slimmed.pop("companion_background", None)

        # Top-level slow keys: expression_guidance, world_location
        for key in ("expression_guidance", "world_location"):
            if key in top_now and key in base_top:
                cur_fp, cur_val, _ = top_now[key]
                base_fp, base_val, base_facts = base_top[key]
                if cur_fp == base_fp:
                    slimmed.pop(key, None)
                    if key in _LIVE_ANCHOR_SECTIONS and base_facts:
                        unchanged_map[key] = {"fp": cur_fp[:8], **base_facts}
                    else:
                        unchanged_map[key] = cur_fp[:8]
                    unchanged_count += 1
                elif isinstance(base_val, Mapping) and isinstance(cur_val, Mapping):
                    delta_obj, is_smaller = compute_json_delta(base_val, cur_val)
                    if is_smaller and delta_obj:
                        slimmed[key] = {
                            "delta_since": baseline_hhmm,
                            "fp": cur_fp[:8],
                            "changes": delta_obj,
                        }
                        delta_sections += 1
            elif key in base_top and key not in top_now:
                removed_titles.append(key)

        # Static environment metadata (keep per-turn request_contents verbatim).
        env = details.get("environment")
        if (
            isinstance(env, Mapping)
            and "environment_static" in top_now
            and "environment_static" in base_top
            and top_now["environment_static"][0] == base_top["environment_static"][0]
        ):
            compact_env: dict[str, Any] = {"static_unchanged_since": baseline_hhmm}
            if "request_contents" in env:
                compact_env["request_contents"] = env["request_contents"]
            slimmed["environment"] = compact_env
            unchanged_count += 1

        if unchanged_map:
            slimmed["state_unchanged"] = {"since": baseline_hhmm, "refs": unchanged_map}
        if removed_titles:
            slimmed["state_removed_since_baseline"] = removed_titles

        slimmed_base_chars = len(canonical_json(slimmed))
        if slimmed_base_chars >= original_chars:
            out_details = _annotate_role_state_repeat(details) if role_state_repeated else details
            return out_details, {
                "mode": "delta_no_savings",
                "saved_chars": 0,
                "role_state_repeat_streak": role_state_streak,
                "role_state_anti_repeat_applied": role_state_repeated,
            }

        if role_state_repeated:
            if _ROLE_STATE_SECTION_TITLE in unchanged_map:
                existing_ref = unchanged_map[_ROLE_STATE_SECTION_TITLE]
                if isinstance(existing_ref, dict):
                    unchanged_map[_ROLE_STATE_SECTION_TITLE] = {
                        **existing_ref,
                        "repeat_note": ROLE_STATE_UNCHANGED_ANTI_REPEAT_NOTE,
                    }
                else:
                    unchanged_map[_ROLE_STATE_SECTION_TITLE] = {
                        "fp": existing_ref,
                        "repeat_note": ROLE_STATE_UNCHANGED_ANTI_REPEAT_NOTE,
                    }
            else:
                slimmed = _annotate_role_state_repeat(slimmed)

        slimmed_chars = len(canonical_json(slimmed))
        saved_chars = max(0, original_chars - slimmed_chars)
        return slimmed, {
            "mode": "delta",
            "original_chars": original_chars,
            "slimmed_chars": slimmed_chars,
            "saved_chars": saved_chars,
            "reduction_pct": round((saved_chars / original_chars) * 100.0, 2) if original_chars else 0.0,
            "unchanged_count": unchanged_count,
            "delta_sections": delta_sections,
            "role_state_repeat_streak": role_state_streak,
            "role_state_anti_repeat_applied": role_state_repeated,
        }


def ensure_zone_c_delta_tracker(application: Any) -> ZoneCStateFingerprintTracker | None:
    if application is None:
        return None
    tracker = getattr(application, "_zone_c_state_delta_tracker", None)
    if isinstance(tracker, ZoneCStateFingerprintTracker):
        return tracker
    tracker = ZoneCStateFingerprintTracker()
    try:
        setattr(application, "_zone_c_state_delta_tracker", tracker)
    except Exception:
        return None
    return tracker


def invalidate_zone_c_delta_tracker(
    application: Any,
    window_key: str | None = None,
    *,
    window: Any = None,
) -> int:
    tracker = getattr(application, "_zone_c_state_delta_tracker", None)
    if not isinstance(tracker, ZoneCStateFingerprintTracker):
        return 0
    if window is not None:
        return tracker.invalidate_window(window)
    return tracker.invalidate(window_key)


COMPANION_SCENE_PREFIX = "<companion_scene>\n"
COMPANION_SCENE_SUFFIX = "\n</companion_scene>"

# lexicon-guard: allow(A_PROTOCOL, reason="Exact internal Zone B pinned section title keys")
ZONE_B_PINNABLE_TITLES: frozenset[str] = frozenset({
    "角色生活",
    "角色近期阅读书目",
    "相处背景",
    "群公共记忆",
})

# lexicon-guard: allow(A_PROTOCOL, reason="Exact internal Zone C memory and group section title keys")
_SCENE_MEMORY_SECTION_TITLES: tuple[str, ...] = (
    "当前私聊记忆",
    "迁入的历史资料",
    "角色知识资料",
    "本窗口成员资料",
    "当前相识资料",
)
# lexicon-guard: allow(A_PROTOCOL, reason="Exact internal Zone C group section title keys")
_SCENE_GROUP_SECTION_TITLES: tuple[str, ...] = (
    "当前群聊发言者",
    "群聊参与参考",
    "群成员与近期互动",
    "群公共记忆",
    "当前发言者的私聊上下文摘要",
)


def history_contains_zone_c_frame(contexts: Any) -> bool:
    """Return True only when ``request.contexts`` actually persisted a prior Zone C frame."""
    if not isinstance(contexts, (list, tuple)) or not contexts:
        return False
    for msg in contexts:
        content = msg.get("content") if isinstance(msg, Mapping) else getattr(msg, "content", None)
        if isinstance(content, str):
            if "<companion_v2_context>" in content or "<companion_scene>" in content:
                return True
        elif isinstance(content, (list, tuple)):
            for part in content:
                text = part.get("text") if isinstance(part, Mapping) else getattr(part, "text", None)
                if isinstance(text, str) and (
                    "<companion_v2_context>" in text or "<companion_scene>" in text
                ):
                    return True
    return False


def compute_zone_b_section_fingerprints(
    sections: Any,
    *,
    titles: frozenset[str] = ZONE_B_PINNABLE_TITLES,
) -> dict[str, str]:
    """Compute instruction-independent canonical fingerprints for Zone B pinnable sections."""
    fps: dict[str, str] = {}
    if not isinstance(sections, (list, tuple)):
        return fps
    for sec in sections:
        if not isinstance(sec, Mapping):
            continue
        title = sec.get("title")
        if isinstance(title, str) and title in titles:
            contents = _extract_material_contents(sec)
            if contents:
                fps[title] = canonical_fingerprint(contents)
    return fps


def strip_pinned_zone_b_sections(
    details: Mapping[str, Any],
    *,
    pinned_titles: frozenset[str] = ZONE_B_PINNABLE_TITLES,
    pinned_fingerprints: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Omit slow background sections from Zone C once they are pinned in Zone B ``system_prompt``.

    When *pinned_fingerprints* is supplied, only sections whose canonical material
    fingerprint still matches the Turn-1 pinned snapshot are stripped; any mid-day
    update stays in Zone C as a live delta without mutating ``system_prompt``.
    """
    if not isinstance(details, Mapping) or not pinned_titles:
        return dict(details) if isinstance(details, Mapping) else details  # type: ignore[return-value]
    out = dict(details)
    bg = out.get("companion_background")
    if isinstance(bg, Mapping) and isinstance(bg.get("sections"), list):
        kept = []
        for sec in bg["sections"]:
            if isinstance(sec, Mapping) and sec.get("title") in pinned_titles:
                title = str(sec["title"])
                if isinstance(pinned_fingerprints, Mapping):
                    pinned_fp = pinned_fingerprints.get(title)
                    if not pinned_fp:
                        kept.append(sec)
                        continue
                    live_contents = _extract_material_contents(sec)
                    if live_contents and canonical_fingerprint(live_contents) != pinned_fp:
                        kept.append(sec)
                        continue
                continue
            kept.append(sec)
        if len(kept) != len(bg["sections"]):
            new_bg = dict(bg)
            if kept:
                new_bg["sections"] = kept
            else:
                new_bg.pop("sections", None)
            if new_bg:
                out["companion_background"] = new_bg
            else:
                out.pop("companion_background", None)
    conv = out.get("conversation")
    if isinstance(conv, Mapping) and "today_outfit" in conv and "角色生活" in pinned_titles:
        strip_outfit = True
        if isinstance(pinned_fingerprints, Mapping) and "__today_outfit__" in pinned_fingerprints:
            strip_outfit = canonical_fingerprint(conv.get("today_outfit")) == pinned_fingerprints["__today_outfit__"]
        if strip_outfit:
            new_conv = {k: v for k, v in conv.items() if k != "today_outfit"}
            if new_conv:
                out["conversation"] = new_conv
            else:
                out.pop("conversation", None)
    return out


def _short_text(value: Any, limit: int = 80) -> str:
    text = " ".join(str(value or "").split()).strip()
    if not text:
        return ""
    if len(text) <= limit:
        return text
    return text[: max(1, limit - 1)].rstrip("，,、；; ") + "…"


def _format_gap_phrase(gap: Any) -> str:
    if not isinstance(gap, Mapping):
        return ""
    days = gap.get("days_apart")
    mins = gap.get("elapsed_minutes")
    if isinstance(days, int) and days >= 1:
        return f"隔了 {days} 天"
    if isinstance(mins, (int, float)):
        mins_int = int(mins)
        if mins_int <= 0:
            return "刚刚"
        if mins_int < 60:
            return f"距上轮 {mins_int} 分钟"
        hours = mins_int // 60
        rem = mins_int % 60
        return f"距上轮 {hours} 小时" + (f" {rem} 分钟" if rem else "")
    return ""


def _extract_material_contents(section: Mapping[str, Any]) -> list[Any]:
    out: list[Any] = []
    mats = section.get("materials")
    if isinstance(mats, (list, tuple)):
        for mat in mats:
            if isinstance(mat, Mapping) and "content" in mat:
                out.append(mat["content"])
            else:
                out.append(mat)
    elif isinstance(section.get("text"), str) and section["text"].strip():
        out.append(section["text"].strip())
    return out


_SCENE_MAX_SCHEDULE_ITEMS = 12


def _scene_schedule_labels(values: Any) -> Iterator[str]:
    if isinstance(values, str):
        values = values.replace("\n", "；").replace(";", "；").split("；", _SCENE_MAX_SCHEDULE_ITEMS)
    elif not isinstance(values, (list, tuple)):
        return
    for item in values:
        if isinstance(item, Mapping):
            yield format_schedule_entry(item)
        elif isinstance(item, str):
            yield _short_text(item, 48)


def _scene_material_schedule(content: Mapping[str, Any]) -> Iterator[str]:
    calendar = content.get("calendar")
    containers = (calendar, content) if isinstance(calendar, Mapping) else (content,)
    for container in containers:
        for key in ("items", "schedule", "schedule_items", "today_schedule", "today_remaining"):
            yield from _scene_schedule_labels(container.get(key))
    for container in containers:
        summary = container.get("schedule_summary")
        if isinstance(summary, str):
            prefix, separator, tail = summary.partition("：")
            yield from _scene_schedule_labels(tail if separator and prefix.startswith("其余 ") else summary)


def _safe_scene_text(value: Any, limit: int) -> str:
    return _short_text(value, limit).replace("<", r"\u003c")


def _normalize_ref_roles(raw_roles: Any) -> tuple[str, ...]:
    if not isinstance(raw_roles, (list, tuple)):
        return ()
    out: list[str] = []
    for item in raw_roles:
        text = str(item.value if hasattr(item, "value") else item).strip()
        if text and text not in out:
            out.append(text)
    return tuple(out)


def _render_scene_image_references(img_mat: Mapping[str, Any]) -> list[str]:
    """Render ``image_reference_material`` as a dedicated ``[生图参考]`` block.

    Preserves ``base_identity`` and every ``co_character`` entry with full
    ``id`` / ``roles`` / ``subject_*`` / ``outfit_lock`` / ``label`` metadata
    so ``<companion_scene>`` turns never truncate associated characters or
    evict reference guidance under ``cue_bits[:4]``.
    """
    raw_refs = img_mat.get("references")
    refs = [r for r in (raw_refs or ()) if isinstance(r, Mapping) and str(r.get("id") or "").strip()]
    daily_photo = img_mat.get("daily_outfit_photo")
    daily_photo_id = str(daily_photo.get("id") or "").strip() if isinstance(daily_photo, Mapping) else ""
    daily_outfit = img_mat.get("daily_outfit")
    daily_outfit_name = _safe_scene_text(
        daily_outfit.get("name") if isinstance(daily_outfit, Mapping) else daily_outfit, 32
    )

    if not refs and not daily_outfit_name:
        return []

    base_entry: Mapping[str, Any] | None = None
    fallback_identity: Mapping[str, Any] | None = None
    co_entries: list[Mapping[str, Any]] = []
    daily_photo_entries: list[Mapping[str, Any]] = []
    other_entries: list[Mapping[str, Any]] = []

    for ref in refs:
        ref_id = str(ref.get("id") or "").strip()
        roles = _normalize_ref_roles(ref.get("roles"))
        usage = ref.get("usage") if isinstance(ref.get("usage"), Mapping) else {}
        is_co = "co_character" in roles
        is_main_id = "identity" in roles and not is_co
        if daily_photo_id and ref_id == daily_photo_id:
            daily_photo_entries.append(ref)
        elif is_main_id and usage.get("base_identity") is True and base_entry is None:
            base_entry = ref
        elif is_co:
            co_entries.append(ref)
        else:
            if is_main_id and fallback_identity is None:
                fallback_identity = ref
            other_entries.append(ref)

    if base_entry is None and fallback_identity is not None:
        base_entry = fallback_identity
        other_entries = [ref for ref in other_entries if ref is not fallback_identity]

    def _format_featured(prefix: str, ref: Mapping[str, Any], *, label_limit: int) -> str:
        ref_id = str(ref.get("id") or "").strip()
        roles = _normalize_ref_roles(ref.get("roles"))
        usage = ref.get("usage") if isinstance(ref.get("usage"), Mapping) else {}
        parts = [f"{prefix}: {ref_id}"]
        if roles:
            parts.append("roles=" + ",".join(roles))
        subject_name = _safe_scene_text(usage.get("subject_name"), 40)
        relation = _safe_scene_text(usage.get("subject_relation"), 40)
        aliases = [
            a for a in (_safe_scene_text(x, 24) for x in (usage.get("subject_aliases") or ()))
            if a
        ][:8]
        if subject_name or relation or aliases:
            meta: list[str] = []
            if relation:
                meta.append(relation)
            if aliases:
                meta.append("别名:" + "/".join(aliases))
            if subject_name and meta:
                parts.append(f"subject={subject_name}({', '.join(meta)})")
            elif subject_name:
                parts.append(f"subject={subject_name}")
            else:
                parts.append(f"subject=({', '.join(meta)})")
        outfit_lock = str(usage.get("outfit_lock") or "").strip()
        if outfit_lock in ("request", "reference"):
            parts.append(f"outfit_lock={outfit_lock}")
        scenes = [s for s in (_safe_scene_text(x, 24) for x in (usage.get("scenes") or ())) if s][:3]
        if scenes:
            parts.append("scenes=" + "/".join(scenes))
        label = _safe_scene_text(ref.get("label"), label_limit)
        if label:
            parts.append(f"label={label}")
        return "- " + " | ".join(parts)

    out_lines = ["[生图参考]"]
    if base_entry is not None:
        out_lines.append(_format_featured("主身份(base_identity)", base_entry, label_limit=48))
    for co_ref in co_entries:
        out_lines.append(_format_featured("关联人物(co_character)", co_ref, label_limit=64))
    for dp_ref in daily_photo_entries:
        out_lines.append(_format_featured("今日穿搭图", dp_ref, label_limit=32))

    compact_items: list[str] = []
    budget = 1400
    used_chars = 0
    for ref in other_entries[:20]:
        ref_id = str(ref.get("id") or "").strip()
        roles = _normalize_ref_roles(ref.get("roles"))
        usage = ref.get("usage") if isinstance(ref.get("usage"), Mapping) else {}
        role_str = ",".join(roles) if roles else "ref"
        label = _safe_scene_text(ref.get("label"), 36)
        item_parts = [ref_id, role_str]
        if label:
            item_parts.append(label)
        if str(usage.get("outfit_lock") or "").strip() == "reference":
            item_parts.append("lock=reference")
        scenes = [s for s in (_safe_scene_text(x, 18) for x in (usage.get("scenes") or ())) if s][:2]
        if scenes:
            item_parts.append("场景:" + "/".join(scenes))
        pref_scene = _safe_scene_text(usage.get("preferred_scene"), 32)
        if pref_scene:
            item_parts.append("预设:" + pref_scene)
        entry = "|".join(item_parts)
        if compact_items and used_chars + len(entry) + 1 > budget:
            break
        compact_items.append(entry)
        used_chars += len(entry) + 1
    if compact_items:
        omitted = len(other_entries) - len(compact_items)
        suffix = f"（另余{omitted}项）" if omitted > 0 else ""
        out_lines.append("- 其他素材: " + "；".join(compact_items) + suffix)
    if daily_outfit_name:
        outfit_asset = (
            str(daily_outfit.get("asset_id") or "").strip()
            if isinstance(daily_outfit, Mapping)
            else ""
        )
        out_lines.append(
            f"- 今日穿搭: {daily_outfit_name}" + (f" (asset_id={outfit_asset})" if outfit_asset else "")
        )
    return out_lines


def render_companion_scene(
    details: Mapping[str, Any],
    *,
    reply_temperature_hint: str = "",
    turn_notes: Mapping[str, str] | None = None,
    elide_temporal: bool = False,
    elide_somatic: bool = False,
) -> str:
    """Render per-turn dynamic Zone C facts as a crisp natural-Chinese ``<companion_scene>`` sketch."""
    if not isinstance(details, Mapping):
        return ""

    lines: list[str] = []

    # 1. [此刻时空] (omitted on in-flow turns when elide_temporal=True to avoid clock-hour priming)
    conv = details.get("conversation") if isinstance(details.get("conversation"), Mapping) else {}
    clock = conv.get("local_calendar_context") or conv.get("current_local_time")
    time_bits: list[str] = []
    if not elide_temporal and isinstance(clock, Mapping):
        date_str = _short_text(clock.get("local_date") or clock.get("date"), 16)
        weekday = _short_text(clock.get("weekday"), 10)
        hm = _short_text(clock.get("local_time") or clock.get("time"), 10)
        if not (date_str and hm) and isinstance(clock.get("iso"), str):
            iso_raw = clock["iso"].strip()
            if "T" in iso_raw:
                date_str = date_str or iso_raw.split("T", 1)[0]
                hm = hm or iso_raw.split("T", 1)[1][:5]
        period = _short_text(clock.get("period"), 10)
        head = " ".join(part for part in (date_str, weekday, hm, period) if part)
        if head:
            time_bits.append(head)
        extras: list[str] = []
        tz_name = _short_text(clock.get("timezone"), 32)
        if tz_name:
            extras.append(tz_name)
        for cal_key in ("holiday_name", "fixed_gregorian_holiday", "solar_term", "lunar_date"):
            cal_val = clock.get(cal_key)
            if isinstance(cal_val, str) and cal_val.strip():
                extras.append(_short_text(cal_val, 20))
            elif isinstance(cal_val, Mapping):
                label = _short_text(cal_val.get("name") or cal_val.get("label") or cal_val.get("display"), 20)
                if label:
                    extras.append(label)
        gap_str = _format_gap_phrase(conv.get("interaction_gap"))
        if gap_str:
            extras.append(gap_str)
        if extras:
            time_bits.append("（" + "｜".join(extras) + "）")
    personal_dates = conv.get("personal_date_context")
    if not elide_temporal and isinstance(personal_dates, Mapping):
        p_entries = personal_dates.get("entries") or ()
        anniv = personal_dates.get("auto_anniversaries") or ()
        date_notes: list[str] = []
        for item in (*p_entries[:2], *anniv[:2]):
            if isinstance(item, Mapping):
                lbl = _short_text(item.get("label") or item.get("title") or item.get("kind"), 28)
                if lbl:
                    date_notes.append(lbl)
        if date_notes:
            time_bits.append("｜纪念日：" + "、".join(date_notes))
    if time_bits:
        lines.append("[此刻时空] " + "".join(time_bits))

    # Index companion_background sections cleanly.
    sections_by_title: dict[str, list[Any]] = {}
    role_state_repeat_note = ""
    role_state_elide_somatic = bool(elide_somatic)
    other_bg_bits: list[str] = []
    bg = details.get("companion_background")
    if isinstance(bg, Mapping):
        raw_sections = bg.get("sections")
        if isinstance(raw_sections, (list, tuple)):
            for sec in raw_sections:
                if not isinstance(sec, Mapping):
                    continue
                title = str(sec.get("title") or "").strip()
                if title == _ROLE_STATE_SECTION_TITLE:
                    if sec.get("elide_somatic") is True:
                        role_state_elide_somatic = True
                    elif not role_state_repeat_note:
                        role_state_repeat_note = _short_text(sec.get("repeat_note"), 64)
                contents = _extract_material_contents(sec)
                if title:
                    sections_by_title.setdefault(title, []).extend(contents)
                else:
                    for item in contents:
                        snippet = _short_text(item, 80)
                        if snippet:
                            other_bg_bits.append(snippet)
        additional = _short_text(bg.get("additional_guidance"), 90)
        if additional:
            other_bg_bits.append(additional)
    elif isinstance(bg, str) and bg.strip():
        other_bg_bits.append(_short_text(bg, 120))

    # 2. [身心体感]
    somatic_bits: list[str] = []
    sched_bits: list[str] = []
    for content in sections_by_title.pop("角色当前状态", ()):
        if isinstance(content, Mapping):
            sim = content.get("simulation") if isinstance(content.get("simulation"), Mapping) else content
            prose = _short_text(sim.get("embodied_prose") or content.get("embodied_prose"), 120)
            if prose:
                somatic_bits.append(prose)
            else:
                vals = sim.get("values") if isinstance(sim.get("values"), Mapping) else sim
                if isinstance(vals, Mapping):
                    mood_v = vals.get("mood")
                    mood_txt = (
                        _short_text(mood_v.get("description"), 48)
                        if isinstance(mood_v, Mapping)
                        else _short_text(mood_v, 48)
                    )
                    if mood_txt:
                        somatic_bits.append(mood_txt)
                    for v_key in ("sleep", "busy", "hunger", "health", "cycle"):
                        v_txt = _short_text(vals.get(v_key), 40)
                        if v_txt and v_txt not in somatic_bits:
                            somatic_bits.append(v_txt)
                    energy = vals.get("energy")
                    if isinstance(energy, (int, float)) and not isinstance(energy, bool) and not somatic_bits:
                        somatic_bits.append(f"精力 {int(energy)}")
                narrative = _short_text(content.get("narrative") or sim.get("narrative"), 64)
                if narrative and narrative not in somatic_bits:
                    somatic_bits.append(narrative)
            sched_bits.extend(_scene_material_schedule(content))
        elif isinstance(content, str):
            txt = _short_text(content, 80)
            if txt:
                somatic_bits.append(txt)

    for title in ("角色日程", "今日日程"):
        for content in sections_by_title.pop(title, ()):
            if isinstance(content, Mapping):
                sched_bits.extend(_scene_material_schedule(content))
            else:
                sched_bits.extend(_scene_schedule_labels(content))

    loc_cues: list[str] = []
    for loc_key in ("world_location", "extension_context"):
        loc_obj = details.get(loc_key)
        if isinstance(loc_obj, Mapping):
            room = _short_text(loc_obj.get("room") or loc_obj.get("location") or loc_obj.get("summary"), 36)
            if room and room not in loc_cues:
                loc_cues.append(room)
    for cw in sections_by_title.pop("跨窗口在场", ()):
        if isinstance(cw, Mapping):
            cw_txt = _short_text(cw.get("summary") or cw.get("activity") or cw.get("room"), 36)
            if cw_txt and cw_txt not in loc_cues:
                loc_cues.append(cw_txt)
    if role_state_elide_somatic:
        # Elide unchanged somatic prose completely (no pink-elephant negative suffix).
        if loc_cues:
            lines.append("[当前在场] " + "｜".join(loc_cues[:3]))
    elif somatic_bits or loc_cues:
        base_somatic = "，".join(somatic_bits[:3])
        suffix_parts: list[str] = []
        if loc_cues:
            suffix_parts.append("｜".join(loc_cues[:3]))
        if role_state_repeat_note and somatic_bits:
            note_clean = role_state_repeat_note.rstrip("。.")
            if note_clean:
                suffix_parts.append(note_clean)
        if suffix_parts:
            joined_suffix = "；".join(suffix_parts)
            base_somatic = f"{base_somatic}（{joined_suffix}）" if base_somatic else joined_suffix
        lines.append("[身心体感] " + base_somatic)
    schedule = list(dict.fromkeys(label for label in sched_bits if label))[:_SCENE_MAX_SCHEDULE_ITEMS]
    if schedule:
        lines.append("[今日日程] " + "；".join(schedule))

    # 3. [情绪底色]
    temp_clean = str(reply_temperature_hint or "").strip()
    if temp_clean:
        for prefix in ("【本轮情绪底色】", "[情绪底色]"):
            if temp_clean.startswith(prefix):
                temp_clean = temp_clean[len(prefix):].strip()
        if temp_clean:
            lines.append("[情绪底色] " + temp_clean)

    # 4. Fallback slow background only if NOT already pinned in Zone B.
    slow_fallback: list[str] = []
    if isinstance(conv.get("today_outfit"), (Mapping, str)):
        o_val = conv["today_outfit"]
        o_txt = _short_text(o_val.get("name") or o_val.get("summary") if isinstance(o_val, Mapping) else o_val, 36)
        if o_txt:
            slow_fallback.append(f"穿搭：{o_txt}")
    for slow_title in ("角色生活", "角色近期阅读书目", "相处背景"):
        for content in sections_by_title.pop(slow_title, ()):
            if isinstance(content, Mapping):
                piece = _short_text(
                    content.get("summary") or content.get("title") or content.get("description") or content.get("text"),
                    48,
                )
                if not piece and isinstance(content.get("activities"), list):
                    for act in content["activities"][:2]:
                        if isinstance(act, Mapping):
                            sub = _short_text(act.get("title") or act.get("description") or act.get("reflection"), 36)
                            if sub:
                                slow_fallback.append(sub)
                elif piece:
                    slow_fallback.append(piece)
            elif isinstance(content, str):
                piece = _short_text(content, 48)
                if piece:
                    slow_fallback.append(piece)
    if slow_fallback:
        lines.append("[生活背景] " + "；".join(slow_fallback[:3]))

    # 5. [相关记忆] / [群聊现场]
    mem_bits: list[str] = []
    for mem_title in _SCENE_MEMORY_SECTION_TITLES:
        for content in sections_by_title.pop(mem_title, ()):
            if isinstance(content, Mapping):
                for m_key in ("summary", "text", "content", "fact", "display_name", "address_name"):
                    m_txt = _short_text(content.get(m_key), 56)
                    if m_txt and m_txt not in mem_bits:
                        mem_bits.append(m_txt)
                        break
                items = content.get("items") or content.get("memories")
                if isinstance(items, list):
                    for it in items[:2]:
                        if isinstance(it, Mapping):
                            sub = _short_text(it.get("summary") or it.get("text") or it.get("content"), 52)
                            if sub and sub not in mem_bits:
                                mem_bits.append(sub)
            elif isinstance(content, str):
                sub = _short_text(content, 56)
                if sub and sub not in mem_bits:
                    mem_bits.append(sub)

    prc = details.get("private_reply_context")
    if isinstance(prc, Mapping):
        for bucket in ("before_input", "after_input"):
            entries = prc.get(bucket)
            if isinstance(entries, list):
                for entry in entries[-2:]:
                    if isinstance(entry, Mapping) and not entry.get("text_in_host_history"):
                        t_txt = _short_text(entry.get("text"), 48)
                        if t_txt:
                            mem_bits.append(t_txt)

    for cont_title in ("本窗口已发送的主动消息与提醒", "当前未完成事项", "本窗口主动灵感清单"):
        for content in sections_by_title.pop(cont_title, ()):
            if isinstance(content, Mapping) and not content.get("text_in_private_reply_context"):
                c_txt = _short_text(content.get("text") or content.get("summary") or content.get("title"), 48)
                if c_txt and c_txt not in mem_bits:
                    mem_bits.append(c_txt)

    for live_key in ("location_context", "phone_context", "health_context", "desktop_presence", "screen_context"):
        live_val = conv.get(live_key)
        if isinstance(live_val, Mapping):
            if live_val.get("stale") is True or live_val.get("online") is False:
                continue
            l_txt = _short_text(
                live_val.get("summary") or live_val.get("scene") or live_val.get("label") or live_val.get("app_name"),
                48,
            )
            if l_txt:
                mem_bits.append(l_txt)

    group_bits: list[str] = []
    gp_hint = details.get("group_participation_hint")
    if isinstance(gp_hint, Mapping):
        r_lbl = _short_text(gp_hint.get("reason_label") or gp_hint.get("reason"), 32)
        if r_lbl:
            group_bits.append(r_lbl)
    elif isinstance(gp_hint, str) and gp_hint.strip():
        group_bits.append(_short_text(gp_hint, 64))
    for g_title in _SCENE_GROUP_SECTION_TITLES:
        for content in sections_by_title.pop(g_title, ()):
            if isinstance(content, Mapping):
                # Tool references must survive the short scene summary intact.
                if g_title == "群聊参与参考" and content.get("behavior"):
                    behavior = canonical_json(content["behavior"]).replace("<", r"\u003c")
                    lines.append("[群聊互动习惯] behavior=" + behavior)
                mention_obj = content.get("mention") if g_title == "群聊参与参考" else None
                if isinstance(mention_obj, Mapping) and mention_obj.get("mentioned") is True:
                    m_tag = "纯 @ 你（无正文）" if mention_obj.get("bare_mention") is True else "@ 你并附正文"
                    if m_tag not in group_bits:
                        group_bits.insert(0, m_tag)
                spk = content.get("speaker_id")
                if spk:
                    group_bits.append(f"发言者 id={spk}")
                else:
                    g_txt = _short_text(
                        content.get("summary") or content.get("text") or content.get("reason"),
                        48,
                    )
                    if g_txt and g_txt not in group_bits:
                        group_bits.append(g_txt)
            elif isinstance(content, str):
                g_txt = _short_text(content, 56)
                if g_txt and g_txt not in group_bits:
                    group_bits.append(g_txt)

    if group_bits:
        lines.append("[群聊现场] " + "｜".join(group_bits[:4]))
    if mem_bits:
        lines.append("[相关记忆] " + "；".join(mem_bits[:4]))

    # The model names follow the guidance, beyond the generic background snippet limit.
    for summary in sections_by_title.pop("当前模型", ()):
        if isinstance(summary, str):
            lines.append(summary)

    # Remaining custom sections (if any).
    for rem_title, rem_contents in sections_by_title.items():
        if rem_title == "表达习惯参考":
            continue
        for item in rem_contents[:1]:
            snippet = _short_text(
                item.get("summary") or item.get("text") if isinstance(item, Mapping) else item,
                56,
            )
            if snippet:
                other_bg_bits.append(f"{rem_title}：{snippet}")

    # 6. [表现提示]
    cue_bits: list[str] = []
    orig_msg = details.get("original_current_message")
    if isinstance(orig_msg, Mapping) and orig_msg.get("text"):
        cue_bits.append("完整原句：" + _short_text(orig_msg["text"], 64))
    if details.get("emoji_expression"):
        cue_bits.append("对方发来表情包传递情绪")
    recall_q = details.get("recall_query")
    if isinstance(recall_q, Mapping):
        r_inst = _short_text(recall_q.get("instruction"), 64)
        if r_inst:
            cue_bits.append(r_inst)
        for ent in (recall_q.get("entries") or ())[:3]:
            if isinstance(ent, Mapping):
                cue_bits.append(f"{ent.get('author', '')}撤回：{_short_text(ent.get('text'), 40)}")
    for expr_c in sections_by_title.get("表达习惯参考", ())[:2]:
        if isinstance(expr_c, Mapping):
            rule_txt = _short_text(expr_c.get("rule") or expr_c.get("expression") or expr_c.get("text"), 44)
            if rule_txt:
                cue_bits.append(f"口吻默契：{rule_txt}")
    for g_key in ("expression_guidance", "reply_format_guidance"):
        g_val = details.get(g_key)
        if isinstance(g_val, str) and g_val.strip():
            cue_bits.append(_short_text(g_val, 80))
    img_mat = details.get("image_reference_material")
    img_ref_lines = _render_scene_image_references(img_mat) if isinstance(img_mat, Mapping) else []
    anim = details.get("astrbot_animated_image_understanding")
    if isinstance(anim, Mapping) and anim.get("state"):
        cue_bits.append("含动图多帧画面")
    if isinstance(turn_notes, Mapping):
        for note_val in turn_notes.values():
            if isinstance(note_val, str) and note_val.strip():
                cue_bits.append(_short_text(note_val, 90))
    cue_bits.extend(other_bg_bits[:2])
    if cue_bits:
        lines.append("[表现提示] " + "；".join(cue_bits[:4]))
    if img_ref_lines:
        lines.extend(img_ref_lines)

    env = details.get("environment")
    if isinstance(env, Mapping):
        req_c = env.get("request_contents")
        video_st = req_c.get("video") if isinstance(req_c, Mapping) else None
        if isinstance(video_st, str) and video_st and video_st != "absent":
            lines.append(f"[媒体输入] 视频状态：{video_st}")

    current_inputs = prc.get("current_inputs") if isinstance(prc, Mapping) else None
    if isinstance(current_inputs, list):
        current_texts = [
            text for entry in current_inputs
            if isinstance(entry, Mapping) and isinstance(text := entry.get("text"), str) and text.strip()
        ]
        if current_texts:
            # Quote the original messages so their line breaks and tags stay inside the input.
            quoted = canonical_json(current_texts).replace("<", r"\u003c")
            lines.append("[当前输入] " + quoted)

    if not lines:
        return ""
    return COMPANION_SCENE_PREFIX + "\n".join(lines) + COMPANION_SCENE_SUFFIX


def apply_zone_c_state_delta(
    details: dict[str, Any],
    *,
    event: Any,
    request: Any,
    prepared: Mapping[str, Any] | None,
    application: Any,
    now: datetime | None = None,
    persisted_in_history: bool | None = None,
    pinned_zone_b_titles: frozenset[str] = frozenset(),
    pinned_zone_b_fingerprints: Mapping[str, str] | None = None,
    elide_in_flow_temporal: bool | None = None,
    elide_repeated_somatic: bool | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Hook-friendly wrapper that slims *details* without ghost hashes on ephemeral turns."""
    if application is None or not isinstance(prepared, Mapping) or not isinstance(details, dict):
        return details, {"mode": "bypass", "saved_chars": 0}
    context = prepared.get("context")
    window_key = str(
        getattr(context, "key", "")
        or getattr(getattr(context, "scope", None), "conversation_id", "")
        or getattr(event, "unified_msg_origin", "")
        or ""
    ).strip()
    if not window_key:
        return details, {"mode": "bypass", "saved_chars": 0}
    tracker = ensure_zone_c_delta_tracker(application)
    if tracker is None:
        return details, {"mode": "bypass", "saved_chars": 0}
    conversation = getattr(request, "conversation", None)
    cid = str(getattr(conversation, "cid", "") or getattr(getattr(context, "scope", None), "conversation_id", "") or "")
    turn_ref = str(prepared.get("turn_id") or prepared.get("event_ref") or f"req:{id(request)}")
    contexts = getattr(request, "contexts", None)
    host_len = len(contexts) if isinstance(contexts, (list, tuple)) else 0
    effective_persisted = (
        bool(persisted_in_history)
        if persisted_in_history is not None
        else history_contains_zone_c_frame(contexts)
    )
    reset_window_key = _reset_window_key_for_scope(getattr(context, "scope", None))
    is_group_channel = str(prepared.get("channel") or "").strip().lower() == "group"
    pres = prepared.get("presentation_settings") if isinstance(prepared.get("presentation_settings"), Mapping) else {}
    group_elision_enabled = bool(pres.get("group_zone_c_temporal_elision_enabled", False))
    resolved_elide_temporal = (
        bool(elide_in_flow_temporal)
        if elide_in_flow_temporal is not None
        else (is_group_channel and group_elision_enabled)
    )
    if elide_repeated_somatic is not None:
        resolved_elide_somatic = bool(elide_repeated_somatic)
    elif is_group_channel:
        resolved_elide_somatic = group_elision_enabled
    else:
        private_toggle = pres.get("private_zone_c_somatic_elision_enabled")
        if type(private_toggle) is not bool:
            private_toggle = pres.get("zone_c_somatic_elision_enabled")
        if type(private_toggle) is bool:
            resolved_elide_somatic = private_toggle
        else:
            resolved_elide_somatic = group_elision_enabled or _role_state_is_active_sleep(details)
    bundle = prepared.get("laya_turn_bundle") or prepared.get("turn_intent_bundle")
    temporal_scope = str(getattr(bundle, "temporal_recall_scope", "") or "").strip().lower()
    if not temporal_scope and isinstance(bundle, Mapping):
        temporal_scope = str(bundle.get("temporal_recall_scope") or "").strip().lower()
    temporal_query_active = bool(temporal_scope and temporal_scope != "none")
    return tracker.slim_details(
        details,
        window_key=window_key,
        conversation_cid=cid,
        turn_ref=turn_ref,
        host_history_len=host_len,
        now=now,
        persisted_in_history=effective_persisted,
        pinned_zone_b_titles=pinned_zone_b_titles,
        pinned_zone_b_fingerprints=pinned_zone_b_fingerprints,
        reset_window_key=reset_window_key,
        elide_in_flow_temporal=resolved_elide_temporal,
        elide_repeated_somatic=resolved_elide_somatic,
        temporal_query_active=temporal_query_active,
        preserve_across_reset=bool(is_group_channel and resolved_elide_somatic),
    )


def format_proactive_scene_slot(
    details: Mapping[str, Any] | None,
    *,
    max_items: int = 2,
    max_chars: int = 160,
) -> str:
    """Format the dedicated ``[刚发的主动消息]`` slot for ``<companion_scene>``."""
    if not isinstance(details, Mapping):
        return ""
    raw_items = details.get("recent_proactive_messages")
    entries: list[tuple[str, str]] = []
    if isinstance(raw_items, list):
        for item in raw_items[-max(1, int(max_items)):]:
            if not isinstance(item, Mapping):
                continue
            text = str(item.get("text") or "").strip()
            if not text:
                continue
            if len(text) > max_chars:
                text = text[: max(1, max_chars - 1)].rstrip() + "…"
            sent_local = str(item.get("sent_local") or item.get("sent_at") or "").strip()
            hhmm = sent_local[-5:] if len(sent_local) >= 5 else sent_local
            entries.append((hhmm, text))
    if not entries:
        timeline = details.get("private_reply_context")
        before = timeline.get("before_input") if isinstance(timeline, Mapping) else None
        if isinstance(before, list):
            for item in reversed(before):
                if not isinstance(item, Mapping):
                    continue
                if "sent_ref" in item:
                    text = str(item.get("text") or "").strip()
                    if text:
                        if len(text) > max_chars:
                            text = text[: max(1, max_chars - 1)].rstrip() + "…"
                        stamp_raw = str(item.get("at") or "")
                        hhmm = stamp_raw[11:16] if len(stamp_raw) >= 16 and "T" in stamp_raw else stamp_raw[:16]
                        entries.append((hhmm, text))
                    continue
                if item.get("speaker") == "user":
                    break
            entries.reverse()
            entries = entries[-max(1, int(max_items)):]
    if not entries:
        return ""
    lines = ["[刚发的主动消息]"]
    for hhmm, text in entries:
        lines.append(f"- ({hhmm}) {text}" if hhmm else f"- {text}")
    return "\n".join(lines)


def format_interaction_gap_phrase(
    gap: Mapping[str, Any] | None,
    *,
    current_period: str = "",
) -> str:
    """Format ``interaction_gap`` for ``[此刻时空]`` without conflating proactive wait with expiry."""
    if not isinstance(gap, Mapping):
        return ""
    elapsed_minutes = gap.get("elapsed_minutes")
    if not isinstance(elapsed_minutes, int) or elapsed_minutes < 0:
        return ""
    days_apart = int(gap.get("days_apart") or 0)
    thread_state = str(gap.get("thread_state") or "").strip()
    if elapsed_minutes < 60:
        dur = f"{elapsed_minutes}分钟"
    elif elapsed_minutes < 24 * 60:
        hours, rem = divmod(elapsed_minutes, 60)
        dur = f"{hours}小时" if rem == 0 else f"{hours}小时{rem}分钟"
    else:
        days = max(1, days_apart or (elapsed_minutes // (24 * 60)))
        dur = f"{days}天"
    period_prefix = f"{current_period}，" if isinstance(current_period, str) and current_period.strip() else ""
    if thread_state == "awaiting_reply_to_proactive":
        sent_local = str(gap.get("last_proactive_sent_local") or "").strip()
        sent_part = f"（发于 {sent_local}）" if sent_local else ""
        return f"{period_prefix}距你上次主动发消息{sent_part}已过{dur}，期间没有其他插话，对方正回复你这条主动开场。"
    band = str(gap.get("band") or "in_flow")
    if band == "in_flow":
        return f"{period_prefix}距上一句对话约{dur}，处于连贯交流中。"
    if band == "same_day_pause":
        return f"{period_prefix}距上次对话已隔{dur}。"
    if band == "overnight":
        return f"{period_prefix}距上次对话已隔夜（约{dur}）。"
    return f"{period_prefix}距上次对话已隔{dur}。"
