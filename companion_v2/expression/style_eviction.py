"""Pin-lock metadata and soft-archive auto-eviction for adopted expression rules.

When an expression pool reaches ``active_signal_limit``, new candidates should
not stall learning forever if older, unused, low-scoring rules occupy slots.
Auto-eviction always soft-archives rules to ``state = 'retired'`` (reversible
from the review center, never hard-deleted) and strictly honours a three-layer
protection shield:

1. Explicit operator pin lock (``pinned = True``).
2. Positive feedback immunity (``positive_count > negative_count``).
3. Newbie grace period (created or decided within ``NEWBIE_SHIELD_DAYS``).
"""

from __future__ import annotations

from datetime import datetime, timedelta
import json

from companion_v2.execution.models import digest, encode, stamp

from . import feedback as style_feedback
from . import rule_details, style_rotation
from .window_scope import SAMPLE_CHANGED, rule_reason


PIN_PREFIX = "expression.rule-pin:"
RETIRE_PREFIX = "expression.rule-retire:"
AUTO_EVICT_ACTOR = "system:auto_evict"
NEWBIE_SHIELD_DAYS = 14
DORMANT_DAYS = 30
_READ_BATCH_SIZE = 400
_GHOST_CLEANUP_CAP = 32


def _read_metadata_many(runtime, prefix, signal_ids, *, connection=None):
    keys = {prefix + digest(signal_id): signal_id for signal_id in signal_ids}
    if not keys:
        return {}
    key_list = list(keys)
    result = {}
    for start in range(0, len(key_list), _READ_BATCH_SIZE):
        batch = key_list[start:start + _READ_BATCH_SIZE]
        sql = "SELECT key, value FROM runtime_metadata WHERE key IN (" + ",".join("?" * len(batch)) + ")"
        rows = (
            connection.execute(sql, tuple(batch)).fetchall()
            if connection is not None
            else runtime.read_all(sql, tuple(batch))
        )
        for row in rows:
            try:
                value = json.loads(row["value"])
            except (TypeError, ValueError):
                continue
            if isinstance(value, dict):
                result[keys[row["key"]]] = value
    return result


def read_pins_many(runtime, signal_ids, *, connection=None) -> set[str]:
    """Return the subset of ``signal_ids`` currently pinned by an operator."""
    docs = _read_metadata_many(runtime, PIN_PREFIX, signal_ids, connection=connection)
    return {
        signal_id
        for signal_id, doc in docs.items()
        if doc.get("signal_id") == signal_id and doc.get("pinned") is True
    }


def read_pin(runtime, signal_id, *, connection=None) -> dict | None:
    key = PIN_PREFIX + digest(signal_id)
    row = (
        connection.execute("SELECT value FROM runtime_metadata WHERE key = ?", (key,)).fetchone()
        if connection is not None
        else runtime.read_one("SELECT value FROM runtime_metadata WHERE key = ?", (key,))
    )
    if row is None:
        return None
    try:
        doc = json.loads(row["value"])
    except (TypeError, ValueError):
        return None
    return doc if isinstance(doc, dict) and doc.get("signal_id") == signal_id else None


def is_pinned(runtime, signal_id, *, connection=None) -> bool:
    doc = read_pin(runtime, signal_id, connection=connection)
    return bool(doc is not None and doc.get("pinned") is True)


def set_pin(runtime, signal_id, *, pinned: bool, at, actor: str, operation_key: str, connection=None):
    """Persist or remove a pin lock for ``signal_id``."""
    key = PIN_PREFIX + digest(signal_id)
    value = {
        "signal_id": signal_id,
        "pinned": bool(pinned),
        "updated_at": stamp(at),
        "updated_by": actor,
        "operation_key": operation_key,
    }
    payload = encode(value)
    if connection is not None:
        connection.execute(
            "INSERT INTO runtime_metadata(key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, payload),
        )
    else:
        with runtime.transaction() as active:
            active.execute(
                "INSERT INTO runtime_metadata(key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, payload),
            )
    return value


def clear_pin(runtime, signal_id, *, connection=None) -> None:
    key = PIN_PREFIX + digest(signal_id)
    if connection is not None:
        connection.execute("DELETE FROM runtime_metadata WHERE key = ?", (key,))
    else:
        with runtime.transaction() as active:
            active.execute("DELETE FROM runtime_metadata WHERE key = ?", (key,))


def read_retire_reasons_many(runtime, signal_ids, *, connection=None) -> dict[str, dict]:
    """Batch-read soft-archive reason metadata keyed by signal_id."""
    docs = _read_metadata_many(runtime, RETIRE_PREFIX, signal_ids, connection=connection)
    return {
        signal_id: doc
        for signal_id, doc in docs.items()
        if doc.get("signal_id") == signal_id and isinstance(doc.get("reason"), str) and doc["reason"]
    }


def write_retire_reason(runtime, signal_id, *, reason: str, at, actor: str, connection=None) -> None:
    key = RETIRE_PREFIX + digest(signal_id)
    payload = encode({
        "signal_id": signal_id,
        "reason": str(reason),
        "retired_at": stamp(at),
        "retired_by": str(actor),
    })
    if connection is not None:
        connection.execute(
            "INSERT INTO runtime_metadata(key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, payload),
        )
    else:
        with runtime.transaction() as active:
            active.execute(
                "INSERT INTO runtime_metadata(key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, payload),
            )


def clear_retire_reason(runtime, signal_id, *, connection=None) -> None:
    key = RETIRE_PREFIX + digest(signal_id)
    if connection is not None:
        connection.execute("DELETE FROM runtime_metadata WHERE key = ?", (key,))
    else:
        with runtime.transaction() as active:
            active.execute("DELETE FROM runtime_metadata WHERE key = ?", (key,))


def _parse_iso(value):
    if type(value) is not str or not value.strip():
        return None
    try:
        dt = datetime.fromisoformat(value)
    except ValueError:
        return None
    return dt if dt.tzinfo is not None and dt.utcoffset() is not None else None


def _anchor_timestamp(row) -> tuple[datetime | None, str]:
    created = _parse_iso(row["created_at"])
    decided = _parse_iso(row["decided_at"])
    candidates = [dt for dt in (created, decided) if dt is not None]
    if not candidates:
        return None, str(row["created_at"] or "")
    latest = max(candidates)
    return latest, stamp(latest)


def _load_adopted_family_rows(runtime, owner_key, family_keys, *, connection=None):
    keys = tuple(family_keys)
    if not keys:
        return []
    placeholders = ",".join("?" for _ in keys)
    sql = f"""SELECT s.signal_id, s.scope_key, s.confidence, s.created_at, s.decided_at,
                     s.decided_by, s.evidence_json, r.sample_json
              FROM expression_style_signals s
              JOIN expression_style_runs r ON r.run_id = s.run_id
              WHERE s.owner_key = ? AND s.scope_key IN ({placeholders})
                AND s.state = 'adopted'"""
    params = (owner_key, *keys)
    return (
        connection.execute(sql, params).fetchall()
        if connection is not None
        else runtime.read_all(sql, params)
    )


def _partition_adopted_rows(runtime, context, owner_key, family_keys, *, samples=None, at, connection=None):
    """Split adopted rows into (evictable_injectable, unreadable_ghosts)."""
    rows = _load_adopted_family_rows(runtime, owner_key, family_keys, connection=connection)
    if not rows:
        return [], []
    key_set = frozenset(family_keys)
    cache = {"evidence": {}, "private_available": {}, "family_keys": key_set}
    injectable_rows = []
    ghost_rows = []
    for row in rows:
        try:
            window = json.loads(row["sample_json"])
            handles = json.loads(row["evidence_json"])
        except (TypeError, ValueError):
            ghost_rows.append(row)
            continue
        reason = rule_reason(
            context, row["scope_key"], window, handles,
            samples=samples, at=at, family_keys=key_set, _cache=cache,
        )
        if reason is None:
            injectable_rows.append(row)
        elif reason == SAMPLE_CHANGED:
            ghost_rows.append(row)

    if not injectable_rows:
        return [], ghost_rows

    signal_ids = [row["signal_id"] for row in injectable_rows]
    pinned_ids = read_pins_many(runtime, signal_ids, connection=connection)
    forms_by_id = rule_details.read_many(runtime, signal_ids)
    rotation_by_scope = style_rotation.usage_many(runtime, owner_key, family_keys)
    usage_map: dict[str, tuple[int, datetime | None]] = {}
    for scope_key in family_keys:
        for sid, (inj, last_dt) in rotation_by_scope.get(scope_key, {}).items():
            prev_inj, prev_dt = usage_map.get(sid, (0, None))
            latest_dt = max((dt for dt in (prev_dt, last_dt) if dt is not None), default=None)
            usage_map[sid] = (prev_inj + inj, latest_dt)
    feedback_map: dict[str, dict] = {}
    for scope_key in family_keys:
        feedback_map.update(style_feedback.usage(runtime, owner_key, scope_key))

    shield_cutoff = at - timedelta(days=NEWBIE_SHIELD_DAYS)
    dormant_cutoff = at - timedelta(days=DORMANT_DAYS)
    scored = []
    for row in injectable_rows:
        sid = row["signal_id"]
        # Layer 1: explicit operator pin lock
        if sid in pinned_ids:
            continue
        fb = feedback_map.get(sid, {})
        legacy = rule_details.legacy_counts(forms_by_id.get(sid))
        pos = int(fb.get("positive_count", 0) or 0) + int(legacy.get("positive_feedback", 0) or 0)
        neg = int(fb.get("negative_count", 0) or 0) + int(legacy.get("negative_feedback", 0) or 0)
        # Layer 2: positive feedback immunity
        if pos > neg:
            continue
        anchor_dt, anchor_iso = _anchor_timestamp(row)
        # Layer 3: 14-day newbie grace period
        if anchor_dt is not None and anchor_dt > shield_cutoff:
            continue

        injections, last_injected = usage_map.get(sid, (0, None))
        injections += int(legacy.get("use_count", 0) or 0)
        neg_tier = 0 if neg > pos else 1
        if injections <= 0:
            dormancy_tier = 0
        elif last_injected is None or last_injected <= dormant_cutoff:
            dormancy_tier = 1
        else:
            dormancy_tier = 2
        confidence = float(row["confidence"]) if row["confidence"] is not None else 0.0
        sort_key = (neg_tier, dormancy_tier, injections, confidence, anchor_iso, sid)
        scored.append((sort_key, row))

    scored.sort(key=lambda item: item[0])
    return [row for _, row in scored], ghost_rows


def has_evictable_capacity(runtime, context, owner_key, family_keys, *, samples=None, at, connection=None) -> bool:
    """Return True if at least one injectable adopted rule can be soft-archived."""
    evictable, _ = _partition_adopted_rows(
        runtime, context, owner_key, family_keys,
        samples=samples, at=at, connection=connection,
    )
    return bool(evictable)


def retire_lowest_utility(
    connection,
    runtime,
    context,
    owner_key,
    family_keys,
    *,
    needed: int,
    samples=None,
    at,
    operation_key: str,
) -> list[str]:
    """Soft-archive up to ``needed`` lowest-utility unshielded adopted rules.

    Returns the list of injectable signal IDs retired (each freeing one active
    capacity slot). Unreadable ``SAMPLE_CHANGED`` ghosts are opportunistically
    soft-archived as well, without inflating the active-slot count freed.
    """
    if needed <= 0:
        return []
    evictable, ghosts = _partition_adopted_rows(
        runtime, context, owner_key, family_keys,
        samples=samples, at=at, connection=connection,
    )
    now_stamp = stamp(at)
    # Opportunistic hygiene: archive already-unreadable ghost rows first.
    for ghost in ghosts[:_GHOST_CLEANUP_CAP]:
        sid = ghost["signal_id"]
        decision_key = digest([AUTO_EVICT_ACTOR, operation_key, sid, "ghost"])
        changed = connection.execute(
            """UPDATE expression_style_signals
               SET state = 'retired', decided_at = ?, decided_by = ?, decision_key = ?
               WHERE signal_id = ? AND owner_key = ? AND scope_key = ? AND state = 'adopted'""",
            (now_stamp, AUTO_EVICT_ACTOR, decision_key, sid, owner_key, ghost["scope_key"]),
        )
        if changed.rowcount == 1:
            write_retire_reason(
                runtime, sid, reason="unreadable_ghost", at=at, actor=AUTO_EVICT_ACTOR, connection=connection,
            )

    retired_ids: list[str] = []
    for row in evictable[:needed]:
        sid = row["signal_id"]
        decision_key = digest([AUTO_EVICT_ACTOR, operation_key, sid, "capacity"])
        changed = connection.execute(
            """UPDATE expression_style_signals
               SET state = 'retired', decided_at = ?, decided_by = ?, decision_key = ?
               WHERE signal_id = ? AND owner_key = ? AND scope_key = ? AND state = 'adopted'""",
            (now_stamp, AUTO_EVICT_ACTOR, decision_key, sid, owner_key, row["scope_key"]),
        )
        if changed.rowcount == 1:
            write_retire_reason(
                runtime, sid, reason="capacity_auto_evict", at=at, actor=AUTO_EVICT_ACTOR, connection=connection,
            )
            retired_ids.append(sid)
    return retired_ids
