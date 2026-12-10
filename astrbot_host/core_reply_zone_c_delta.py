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
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import threading
from typing import Any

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
_DELTA_SAVINGS_RATIO_THRESHOLD = 0.72


def _strip_volatile_for_fingerprint(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {
            str(k): _strip_volatile_for_fingerprint(v)
            for k, v in value.items()
            if str(k) not in _VOLATILE_FINGERPRINT_KEYS
        }
    if isinstance(value, list):
        return [_strip_volatile_for_fingerprint(item) for item in value]
    if isinstance(value, tuple):
        return [_strip_volatile_for_fingerprint(item) for item in value]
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


# Sections that carry compact live scalar cues (e.g. mood/energy/room) inside unchanged anchors.
_LIVE_ANCHOR_SECTIONS: frozenset[str] = frozenset({
    "角色当前状态",
    "world_location",
})


def _extract_compact_facts(value: Any, *, max_items: int = 4, max_val_chars: int = 24) -> dict[str, Any]:
    """Extract a tiny scalar key-fact anchor so P-frame turns retain direct scalar cues."""
    facts: dict[str, Any] = {}

    def _visit(node: Any, prefix: str = "") -> None:
        if len(facts) >= max_items:
            return
        if isinstance(node, Mapping):
            # Prefer well-known compact state containers first.
            for preferred in ("values", "state", "current", "room", "location", "activity", "mood", "energy"):
                if preferred in node and len(facts) < max_items:
                    child = node[preferred]
                    key = f"{prefix}.{preferred}" if prefix else preferred
                    if isinstance(child, (str, int, float, bool)) and not isinstance(child, bool):
                        text = str(child).strip()
                        if text and len(text) <= max_val_chars:
                            facts[preferred] = child
                    elif isinstance(child, Mapping):
                        _visit(child, preferred)
            for key, child in node.items():
                if len(facts) >= max_items:
                    return
                key_str = str(key)
                if key_str in _VOLATILE_FINGERPRINT_KEYS or key_str in ("instruction", "title", "kind", "ref"):
                    continue
                if isinstance(child, (str, int, float)) and not isinstance(child, bool):
                    text = str(child).strip()
                    if text and len(text) <= max_val_chars and key_str not in facts:
                        facts[key_str] = child
                elif isinstance(child, Mapping) and key_str in ("content", "values", "state"):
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


class ZoneCStateFingerprintTracker:
    """Thread-safe bounded LRU tracker for lossless Zone C state-fingerprint deltas."""

    def __init__(
        self,
        *,
        max_windows: int = _DEFAULT_MAX_WINDOWS,
        max_delta_streak: int = _DEFAULT_MAX_DELTA_STREAK,
        max_delta_age_seconds: float = _DEFAULT_MAX_DELTA_AGE_SECONDS,
    ) -> None:
        self._max_windows = max(1, int(max_windows))
        self._max_delta_streak = max(1, int(max_delta_streak))
        self._max_delta_age_seconds = max(60.0, float(max_delta_age_seconds))
        self._entries: OrderedDict[str, _WindowBaseline] = OrderedDict()
        self._lock = threading.Lock()

    def invalidate(self, window_key: str | None = None) -> int:
        with self._lock:
            if window_key is None:
                count = len(self._entries)
                self._entries.clear()
                return count
            return 1 if self._entries.pop(window_key, None) is not None else 0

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
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        """Apply lossless I-frame / P-frame state-fingerprint delta slimming to *details*.

        Returns ``(projected_details, metrics)``. Never mutates the input *details* in place
        when returning a slimmed copy.
        """
        if not window_key or not isinstance(details, dict) or not details:
            return details, {"mode": "bypass", "saved_chars": 0}

        current_now = now if isinstance(now, datetime) else datetime.now(timezone.utc)
        hhmm, local_day = self._local_hhmm_and_day(details, current_now)
        bg_now, top_now = self._extract_slow_snapshot(details)
        if not bg_now and not top_now:
            return details, {"mode": "no_slow_sections", "saved_chars": 0}

        with self._lock:
            baseline = self._entries.get(window_key)
            if baseline is not None:
                self._entries.move_to_end(window_key)

            # Idempotent re-invocation on the exact same I-frame turn keeps full output.
            if baseline is not None and baseline.keyframe_turn_ref == turn_ref:
                baseline.bg_sections = bg_now
                baseline.top_fields = top_now
                baseline.last_host_len = host_history_len
                return details, {"mode": "keyframe_repeat", "saved_chars": 0}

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
                )
                while len(self._entries) > self._max_windows:
                    self._entries.popitem(last=False)
                return details, {"mode": "keyframe", "saved_chars": 0}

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

        slimmed_chars = len(canonical_json(slimmed))
        saved_chars = max(0, original_chars - slimmed_chars)
        if saved_chars <= 0:
            return details, {"mode": "delta_no_savings", "saved_chars": 0}
        return slimmed, {
            "mode": "delta",
            "original_chars": original_chars,
            "slimmed_chars": slimmed_chars,
            "saved_chars": saved_chars,
            "reduction_pct": round((saved_chars / original_chars) * 100.0, 2) if original_chars else 0.0,
            "unchanged_count": unchanged_count,
            "delta_sections": delta_sections,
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


def invalidate_zone_c_delta_tracker(application: Any, window_key: str | None = None) -> int:
    tracker = getattr(application, "_zone_c_state_delta_tracker", None)
    if not isinstance(tracker, ZoneCStateFingerprintTracker):
        return 0
    return tracker.invalidate(window_key)


def apply_zone_c_state_delta(
    details: dict[str, Any],
    *,
    event: Any,
    request: Any,
    prepared: Mapping[str, Any] | None,
    application: Any,
    now: datetime | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Hook-friendly wrapper that slims *details* via the application's delta tracker."""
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
    return tracker.slim_details(
        details,
        window_key=window_key,
        conversation_cid=cid,
        turn_ref=turn_ref,
        host_history_len=host_len,
        now=now,
    )
