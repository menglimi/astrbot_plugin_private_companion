"""Pure-domain proactive vitality & diagnostic telemetry projection.

Builds a stable, read-only JSON snapshot summarizing:
- Three-window daily budget reservoir (morning/afternoon/evening + rollover)
- Live cooldown countdown, active pacing reason, and unanswered streak
- Two-stage emotional afterglow state machine stage & persona style
- Rolling 24h vitality health metrics (send/skip/judge/voice/poke/short-fragment ratios)
- Last 10 proactive trigger/skip events (strictly sanitized, zero raw message PII)

Pure domain module: strictly zero AstrBot host imports.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timedelta, timezone
import json
import sqlite3
from typing import Any
from zoneinfo import ZoneInfo

from companion_v2.execution.models import TaskError, digest, stamp
from companion_v2.foundation.refs import normalize_utc
from companion_v2.role_work.soul_compiled_card import SoulCardCache, persona_fingerprint
from companion_v2.role_work.soul_profile import PersonaSoulProfileStore, soul_owner_key
from companion_v2.storage.runtime import StorageOpenError

from .afterglow import (
    AfterglowStateStore,
    afterglow_stage_of,
    analyze_persona_proactive_profile,
    dedupe_contexts,
)
from .budget import ContactBudget
from .configuration import GROUP, local_time, pause_time
from .rhythm import ContactRhythm


PROACTIVE_VITALITY_SCHEMA = "companion.proactive-vitality.v1"
RECENT_EVENTS_LIMIT = 10
HEALTH_LOOKBACK_HOURS = 24
SHORT_FRAGMENT_MAX_CHARS = 15

_DELIVERY_STATE_PRIORITY: dict[str, int] = {
    "delivered": 7,
    "accepted": 6,
    "dispatched": 5,
    "pending": 4,
    "unknown": 3,
    "failed": 2,
    "cancelled": 1,
}
_ALL_DELIVERY_STATES = tuple(_DELIVERY_STATE_PRIORITY.keys())

_ORIGIN_TRIGGER_PRIORITY: tuple[tuple[str, str], ...] = (
    ("reminder_voice_event", "reminder_voice"),
    ("official_alert_event", "official_alert"),
    ("official_alert_pending", "official_alert"),
    ("followup_event", "afterglow_followup"),
    ("micro_continuation_event", "micro_continuation"),
    ("burst_event", "burst"),
    ("morning_event", "morning"),
    ("greeting_event", "greeting"),
    ("calendar_event", "calendar"),
    ("open_loop_event", "open_loop"),
    ("relationship_event", "relationship"),
    ("activity_event", "activity"),
    ("journal_event", "journal"),
    ("growth_event", "growth"),
    ("meal_event", "meal"),
    ("weather_change_event", "weather_change"),
    ("weather_event", "weather"),
    ("news_event", "news"),
    ("date_event", "date"),
    ("health_event", "health"),
    ("balance_event", "balance"),
    ("screen_event", "screen"),
    ("reminiscence_event", "reminiscence"),
    ("reality_location_event", "reality_location"),
    ("external_extension_event", "external_extension"),
)


def _trigger_kind_from_origin(origin: Any) -> str:
    if not isinstance(origin, Mapping):
        return "ordinary_slot"
    stage = afterglow_stage_of(origin)
    if stage == 1:
        return "afterglow_stage1"
    if stage == 2:
        return "afterglow_stage2"
    cal = origin.get("calendar_event")
    if isinstance(cal, Mapping):
        phase = str(cal.get("phase") or "upcoming")
        return f"calendar:{phase}"
    for key, label in _ORIGIN_TRIGGER_PRIORITY:
        if key in origin:
            return label
    return "ordinary_slot"


def _parse_iso_utc(raw: Any) -> datetime | None:
    if not isinstance(raw, str) or not raw.strip():
        return None
    try:
        dt = datetime.fromisoformat(raw)
        if dt.tzinfo is None:
            return dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except ValueError:
        return None


def _rate(numerator: int, denominator: int) -> float:
    if denominator <= 0:
        return 0.0
    return round(numerator / denominator, 4)


def _safe_role_id(context: Any) -> str:
    role_ref = getattr(getattr(context, "role_binding", None), "role", None)
    return str(getattr(role_ref, "subject_id", "") or "")


def _safe_zoneinfo(tz_name: Any) -> ZoneInfo | timezone:
    try:
        return ZoneInfo(str(tz_name or "UTC"))
    except Exception:
        return timezone.utc


def _afterglow_stage_terminated(
    runtime, context, state, *, owner_key: str = "", group_contexts: tuple[Any, ...] = (),
) -> bool:
    """True when this stage's deterministic proactive task already ended in skip, drop, failure, or cancellation."""
    if runtime is None or state is None:
        return False
    contexts = dedupe_contexts(group_contexts, context)
    seed_keys = [k for k in dict.fromkeys((owner_key, getattr(context, "key", ""))) if k]
    for ctx in contexts:
        scope = getattr(ctx, "scope", None)
        scope_key = getattr(scope, "key", None)
        ckey = getattr(ctx, "key", None)
        if not scope_key or not ckey:
            continue
        for opp_seed in dict.fromkeys((*seed_keys, ckey)):
            opp_id = f"afterglow-s{state.stage}-" + digest([opp_seed, state.anchor_id, state.stage])
            task_id = "contact-task-" + digest([scope_key, opp_id])
            task_row = runtime.read_one(
                "SELECT state FROM execution_tasks WHERE task_id = ? LIMIT 1",
                (task_id,),
            )
            if task_row is not None and str(task_row["state"] or "") in ("failed", "cancelled"):
                return True
            row = runtime.read_one(
                "SELECT record_json FROM proactive_contacts WHERE task_id = ? LIMIT 1",
                (task_id,),
            )
            if row is None:
                continue
            try:
                doc = json.loads(row["record_json"])
            except (TypeError, ValueError):
                continue
            if not isinstance(doc, dict):
                continue
            if doc.get("decision") == "skip":
                return True
            judge = doc.get("judge")
            if isinstance(judge, dict) and judge.get("decision") == "drop":
                return True
    return False


def _read_afterglow_section(
    runtime,
    context,
    *,
    at: datetime,
    last_input_at: datetime | None = None,
    role_instruction: str = "",
    soul_card: Any = None,
    group_contexts: tuple[Any, ...] = (),
) -> dict[str, Any]:
    role_id = _safe_role_id(context)
    resolved_card = soul_card
    if resolved_card is None and role_instruction:
        try:
            resolved_card = SoulCardCache(runtime).get(
                persona_fingerprint(role_instruction), owner_key=role_id,
            )
        except (StorageOpenError, sqlite3.Error):
            raise
        except (AttributeError, TypeError, ValueError):
            resolved_card = None
    stored_profile = None
    if resolved_card is None:
        try:
            stored_profile = PersonaSoulProfileStore(runtime).get(soul_owner_key(context=context))
        except (StorageOpenError, sqlite3.Error):
            raise
        except (AttributeError, TypeError, ValueError):
            stored_profile = None
    profile = analyze_persona_proactive_profile(
        role_instruction, soul_card=resolved_card, soul_profile=stored_profile,
    )

    member_contexts = dedupe_contexts(group_contexts, context)
    resolved = AfterglowStateStore(runtime).live_for_group(
        member_contexts, at=at, last_input_at=last_input_at, clear_dead=False,
    )
    owner_key, state = resolved if resolved is not None else ("", None)
    if state is not None and _afterglow_stage_terminated(
        runtime, context, state, owner_key=owner_key, group_contexts=member_contexts,
    ):
        state = None
    if state is None:
        return {
            "active": False,
            "stage": 0,
            "signal": "none",
            "anchor_kind": "",
            "anchor_at": None,
            "opened_at": None,
            "expires_at": None,
            "stage1_delivered_at": None,
            "has_anchor_excerpt": False,
            "anchor_excerpt_chars": 0,
            "persona_style": profile.style,
            "prefers_pre_poke": profile.prefers_pre_poke,
        }
    return {
        "active": True,
        "stage": state.stage,
        "signal": state.signal,
        "anchor_kind": state.anchor_kind,
        "anchor_at": state.anchor_at,
        "opened_at": state.opened_at,
        "expires_at": state.expires_at,
        "stage1_delivered_at": state.stage1_delivered_at or None,
        # Strictly zero raw message PII: report only presence & char count.
        "has_anchor_excerpt": bool(state.anchor_excerpt),
        "anchor_excerpt_chars": len(state.anchor_excerpt),
        "persona_style": profile.style,
        "prefers_pre_poke": profile.prefers_pre_poke,
    }


def _quiet_hours_state(preferences, at: datetime) -> tuple[bool, datetime | None]:
    """Return ``(in_quiet_hours, quiet_end_utc)`` for the active local timezone."""
    values = preferences.values
    if not values.get("quiet_enabled"):
        return False, None
    try:
        zone = ZoneInfo(str(values.get("quiet_timezone") or "UTC"))
        start = local_time(values["quiet_start"])
        end = local_time(values["quiet_end"])
    except Exception:
        return False, None
    local_now = at.astimezone(zone)
    now_t = local_now.time()
    in_quiet = start == end or (start <= now_t < end if start < end else now_t >= start or now_t < end)
    if not in_quiet:
        return False, None
    if start == end:
        return True, None
    end_date = local_now.date() if now_t < end else (local_now.date() + timedelta(days=1))
    return True, datetime.combine(end_date, end, tzinfo=zone).astimezone(timezone.utc)


def _member_reset_info(runtime, ctx) -> tuple[int, str]:
    """Return ``(background_sequence, reset_at_iso)`` for one window context."""
    scope = getattr(ctx, "scope", None)
    if runtime is None or scope is None:
        return 0, ""
    from companion_v2.conversation.reset import boundary

    try:
        saved = boundary(runtime, scope)
    except (StorageOpenError, sqlite3.Error, TaskError):
        raise
    except (AttributeError, TypeError, ValueError):
        return 0, ""
    if not isinstance(saved, Mapping):
        return 0, ""
    return int(saved.get("background_sequence") or 0), str(saved.get("reset_at") or "")


def _latest_real_delivery_at(
    runtime, member_contexts: tuple[Any, ...], *, at: datetime,
) -> datetime | None:
    """Latest confirmed non-admin delivery strictly after each window's ``/reset`` watermark."""
    now_iso = stamp(at)
    latest: datetime | None = None
    seen: set[str] = set()
    for ctx in member_contexts:
        key = getattr(ctx, "key", None)
        if not key or key in seen:
            continue
        seen.add(key)
        reset_seq, reset_at = _member_reset_info(runtime, ctx)
        row = runtime.read_one(
            """SELECT d.delivered_at
               FROM background_deliveries d
               JOIN proactive_contacts c
                 ON c.contact_id = json_extract(d.request_json, '$.source_ref')
               WHERE d.origin_key = ?
                 AND c.origin_key = ?
                 AND d.owner = 'proactive.contact'
                 AND d.state = 'delivered'
                 AND d.rowid > ?
                 AND d.delivered_at > ?
                 AND d.delivered_at <= ?
                 AND COALESCE(json_extract(c.record_json, '$.administrator_test'), 0) = 0
               ORDER BY d.delivered_at DESC LIMIT 1""",
            (key, key, reset_seq, reset_at, now_iso),
        )
        cand = _parse_iso_utc(row["delivered_at"]) if row is not None else None
        if cand is not None and (latest is None or cand > latest):
            latest = cand
    return latest


def _latest_skip_and_defer(
    runtime, member_contexts: tuple[Any, ...], *, at: datetime,
) -> tuple[datetime | None, datetime | None, datetime | None]:
    """Return ``(last_skip_at, latest_defer_created_at, latest_defer_until)`` post-``/reset``."""
    now_iso = stamp(at)
    last_skip_at: datetime | None = None
    defer_created_at: datetime | None = None
    defer_until: datetime | None = None
    seen: set[str] = set()
    for ctx in member_contexts:
        key = getattr(ctx, "key", None)
        if not key or key in seen:
            continue
        seen.add(key)
        _, reset_at = _member_reset_info(runtime, ctx)
        skip_row = runtime.read_one(
            """SELECT created_at
               FROM proactive_contacts
               WHERE origin_key = ?
                 AND created_at > ?
                 AND created_at <= ?
                 AND COALESCE(json_extract(record_json, '$.administrator_test'), 0) = 0
                 AND json_extract(record_json, '$.decision') = 'skip'
                 AND COALESCE(json_extract(record_json, '$.transient_model_failure'), 0) = 0
               ORDER BY created_at DESC, contact_id DESC LIMIT 1""",
            (key, reset_at, now_iso),
        )
        if skip_row is not None:
            cand = _parse_iso_utc(skip_row["created_at"])
            if cand is not None and (last_skip_at is None or cand > last_skip_at):
                last_skip_at = cand
        defer_row = runtime.read_one(
            """SELECT created_at, json_extract(record_json, '$.defer_until') AS defer_until
               FROM proactive_contacts
               WHERE origin_key = ?
                 AND created_at > ?
                 AND created_at <= ?
                 AND COALESCE(json_extract(record_json, '$.administrator_test'), 0) = 0
                 AND json_extract(record_json, '$.decision') = 'skip'
                 AND COALESCE(json_extract(record_json, '$.transient_model_failure'), 0) = 0
                 AND json_extract(record_json, '$.defer_until') IS NOT NULL
               ORDER BY created_at DESC, contact_id DESC LIMIT 1""",
            (key, reset_at, now_iso),
        )
        if defer_row is not None:
            d_created = _parse_iso_utc(defer_row["created_at"])
            d_until = _parse_iso_utc(defer_row["defer_until"])
            if d_created is not None and d_until is not None and (
                defer_created_at is None or d_created > defer_created_at
            ):
                defer_until = d_until
                defer_created_at = d_created
    return last_skip_at, defer_created_at, defer_until


def _read_cooldown_section(
    runtime,
    context,
    preferences,
    *,
    at: datetime,
    rhythm: ContactRhythm,
    reservoir_dict: Mapping[str, Any],
    history: Any = None,
    schedule: Any = None,
    group_contexts: tuple[Any, ...] = (),
    coordinator: Any = None,
    role_instruction: str = "",
) -> tuple[dict[str, Any], datetime | None]:
    preset_name, _ = rhythm.tier(preferences)
    member_contexts = group_contexts if len(group_contexts) > 1 else (context,)
    interaction = None
    if history is not None:
        try:
            if coordinator is not None and len(member_contexts) > 1:
                interaction = coordinator.group_interaction(
                    context, member_contexts, at=at, history=history, action=GROUP,
                )
            else:
                interaction = history.interaction(context, at, action=GROUP)
        except (StorageOpenError, sqlite3.Error):
            raise
        except (TaskError, AttributeError, TypeError, ValueError):
            interaction = None
    unanswered_rounds = int(
        interaction.get("unanswered_rounds_since_last_input", interaction.get("contacts_since_last_input", 0))
    ) if isinstance(interaction, Mapping) else 0
    last_input_at = _parse_iso_utc(interaction.get("last_input_at")) if isinstance(interaction, Mapping) else None

    base_sec = rhythm.base_interval_seconds(preferences)
    effective_sec = rhythm.interval_seconds(preferences, unanswered=unanswered_rounds)
    contacts_obj = getattr(schedule, "contacts", None) if schedule is not None else None
    soul_enabled_fn = getattr(contacts_obj, "is_soul_profile_enabled", None)
    soul_for_fn = getattr(contacts_obj, "soul_profile_for", None)
    if unanswered_rounds > 0 and callable(soul_enabled_fn) and callable(soul_for_fn):
        try:
            if soul_enabled_fn(context):
                sp = soul_for_fn(context, role_instruction)
                local_hour = at.astimezone(_safe_zoneinfo(preferences.values.get("quiet_timezone", "UTC"))).hour
                cadence_mult = (
                    sp.unanswered_cadence_multiplier() * sp.night_cadence_multiplier(local_hour)
                )
                effective_sec = max(60, round(effective_sec * cadence_mult))
        except (StorageOpenError, sqlite3.Error):
            raise
        except (AttributeError, TypeError, ValueError):
            pass
    skip_sec = rhythm.skip_cooldown_seconds(preferences)
    last_contact = (
        coordinator.group_last_contact(member_contexts, rhythm=rhythm)
        if coordinator is not None and len(member_contexts) > 1
        else rhythm.last_contact(context)
    )
    # Strictly use confirmed non-admin post-/reset delivery timestamp — NEVER fall back to
    # skip / transient_model_failure / administrator_test created_at or pre-/reset rows!
    last_contact_at = _latest_real_delivery_at(runtime, member_contexts, at=at)
    last_skip_at, defer_created_at, last_defer_until = _latest_skip_and_defer(runtime, member_contexts, at=at)

    active = False
    reason = "none"
    next_eligible: datetime | None = None

    global_pause_until = pause_time(preferences.values.get("pause_until"))
    in_quiet, quiet_end_at = _quiet_hours_state(preferences, at)

    if preferences.master_disabled():
        active, reason = True, "disabled"
    elif preferences.automatic_reason():
        active, reason = True, str(preferences.automatic_reason())
    elif getattr(preferences, "paused_by_agreement", False):
        active, reason = True, "proactive_paused"
    elif preferences.unanswered_paused(unanswered_rounds):
        active, reason = True, "unanswered_pause"
    else:
        blockers: list[tuple[datetime, str]] = []
        indefinite_reason: str | None = None
        if global_pause_until is not None and at < global_pause_until:
            blockers.append((global_pause_until, "proactive_paused"))
        if in_quiet:
            if quiet_end_at is not None and quiet_end_at > at:
                blockers.append((quiet_end_at, "proactive_quiet_hours"))
            else:
                indefinite_reason = "proactive_quiet_hours"
        closing = rhythm.closing_hold(preferences, at, interaction=interaction, last_contact=last_contact)
        if closing is not None and closing > at:
            blockers.append((closing, "closing_silence"))
        # New user input after last delivery / skip clears proactive cooldown immediately.
        if last_contact_at is not None and (last_input_at is None or last_input_at <= last_contact_at):
            cand_until = last_contact_at + timedelta(seconds=effective_sec)
            if cand_until > at:
                blockers.append((cand_until, "post_contact_cooldown"))
        # Ignore historical skips superseded by either a newer user input or a newer send.
        if (
            last_skip_at is not None
            and (last_input_at is None or last_input_at <= last_skip_at)
            and (last_contact_at is None or last_skip_at >= last_contact_at)
        ):
            cand_skip = last_skip_at + timedelta(seconds=skip_sec)
            if cand_skip > at:
                blockers.append((cand_skip, "skip_cooldown"))
        # Explicit Stage-1 deferral stays active until defer_until or fresh user input
        # (even if an urgent reminder was delivered in the meantime), matching service.py.
        if (
            last_defer_until is not None
            and defer_created_at is not None
            and (last_input_at is None or last_input_at <= defer_created_at)
            and last_defer_until > at
        ):
            blockers.append((last_defer_until, "skip_cooldown"))
        if not reservoir_dict.get("allowed", True):
            res_reason = str(reservoir_dict.get("reason") or "reservoir_reserved")
            res_next = _parse_iso_utc(reservoir_dict.get("next_window_at"))
            if res_next is not None and res_next > at:
                blockers.append((res_next, res_reason))
            elif not blockers and indefinite_reason is None:
                indefinite_reason = res_reason

        if indefinite_reason is not None:
            active, reason, next_eligible = True, indefinite_reason, None
        elif blockers:
            # Take the latest active blocker so a short delivery cooldown never hides
            # a longer quiet window, pause, closing silence, or reservoir reservation.
            next_eligible, reason = max(blockers, key=lambda pair: pair[0])
            active = True

    remaining_seconds = max(0, int((next_eligible - at).total_seconds())) if next_eligible is not None else 0
    scheduler_diag = None
    if schedule is not None and callable(getattr(schedule, "diagnostic_for", None)):
        try:
            scheduler_diag = schedule.diagnostic_for(context, at=at)
        except (StorageOpenError, sqlite3.Error):
            raise
        except (TaskError, AttributeError, TypeError, ValueError):
            scheduler_diag = None

    return (
        {
            "active": active,
            "remaining_seconds": remaining_seconds,
            "reason": reason,
            "next_eligible_at": stamp(next_eligible) if next_eligible is not None else None,
            "base_interval_seconds": base_sec,
            "effective_interval_seconds": effective_sec,
            "skip_cooldown_seconds": skip_sec,
            "unanswered_rounds": unanswered_rounds,
            "intensity_preset": preset_name,
            "last_contact_at": stamp(last_contact_at) if last_contact_at is not None else None,
            "last_user_input_at": stamp(last_input_at) if last_input_at is not None else None,
            "scheduler": scheduler_diag,
        },
        last_input_at,
    )


def _batch_delivery_states(
    runtime, origin_keys: str | tuple[str, ...] | list[str], contact_ids: list[str],
) -> dict[str, str]:
    """Batch-fetch deterministic delivery states in bounded 400-ID chunks using indexed lookup."""
    unique_ids = sorted({str(cid) for cid in contact_ids if cid})
    if not unique_ids:
        return {}
    if isinstance(origin_keys, str):
        keys = (origin_keys,) if origin_keys else ()
    else:
        keys = tuple(sorted({str(k) for k in origin_keys if k}))
    if not keys:
        return {}
    state_marks = ",".join("?" for _ in _ALL_DELIVERY_STATES)
    key_marks = ",".join("?" for _ in keys)
    best: dict[str, tuple[int, str, str]] = {}
    in_chunk = 400
    for start in range(0, len(unique_ids), in_chunk):
        chunk = unique_ids[start:start + in_chunk]
        id_marks = ",".join("?" for _ in chunk)
        rows = runtime.read_all(
            f"""SELECT json_extract(request_json, '$.source_ref') AS contact_id,
                       state,
                       COALESCE(delivered_at, dispatched_at, '') AS ts
                FROM background_deliveries
                WHERE owner = 'proactive.contact'
                  AND state IN ({state_marks})
                  AND json_extract(request_json, '$.source_ref') IN ({id_marks})
                  AND origin_key IN ({key_marks})""",
            (*_ALL_DELIVERY_STATES, *chunk, *keys),
        )
        for row in rows:
            cid = row["contact_id"]
            st = str(row["state"] or "")
            ts = str(row["ts"] or "")
            rank = (_DELIVERY_STATE_PRIORITY.get(st, 0), ts, st)
            prev = best.get(cid)
            if prev is None or rank > prev:
                best[cid] = rank
    return {cid: val[2] for cid, val in best.items()}


def _read_health_and_recent_events(
    runtime,
    context,
    *,
    at: datetime,
    timezone_name: str,
    recent_limit: int = RECENT_EVENTS_LIMIT,
    lookback_hours: int = HEALTH_LOOKBACK_HOURS,
    origin_keys: tuple[str, ...] | None = None,
    member_contexts: tuple[Any, ...] | None = None,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    zone = _safe_zoneinfo(timezone_name)
    cutoff = stamp(at - timedelta(hours=lookback_hours))
    limit_n = max(1, int(recent_limit))

    reset_by_key: dict[str, str] = {}
    if member_contexts:
        for ctx in member_contexts:
            key = getattr(ctx, "key", None)
            if key and key not in reset_by_key:
                _, reset_at = _member_reset_info(runtime, ctx)
                reset_by_key[key] = reset_at
    if origin_keys:
        for k in origin_keys:
            ks = str(k)
            if ks and ks not in reset_by_key:
                if ks == getattr(context, "key", None):
                    _, reset_at = _member_reset_info(runtime, context)
                    reset_by_key[ks] = reset_at
                else:
                    reset_by_key[ks] = ""
    if not reset_by_key:
        _, reset_at = _member_reset_info(runtime, context)
        reset_by_key[context.key] = reset_at
    keys = tuple(sorted(reset_by_key))

    now_iso = stamp(at)
    window_rows: list[Any] = []
    recent_candidates: list[Any] = []
    for okey in keys:
        reset_at = reset_by_key[okey]
        if reset_at and reset_at >= cutoff:
            member_rows = runtime.read_all(
                """SELECT contact_id, origin_key, created_at, body, record_json
                   FROM proactive_contacts
                   WHERE origin_key = ?
                     AND created_at > ?
                     AND created_at <= ?
                     AND COALESCE(json_extract(record_json, '$.administrator_test'), 0) = 0
                   ORDER BY created_at DESC, contact_id DESC""",
                (okey, reset_at, now_iso),
            )
        else:
            member_rows = runtime.read_all(
                """SELECT contact_id, origin_key, created_at, body, record_json
                   FROM proactive_contacts
                   WHERE origin_key = ?
                     AND created_at >= ?
                     AND created_at <= ?
                     AND COALESCE(json_extract(record_json, '$.administrator_test'), 0) = 0
                   ORDER BY created_at DESC, contact_id DESC""",
                (okey, cutoff, now_iso),
            )
        window_rows.extend(member_rows)

        # Per-origin_key LIMIT uses proactive_contacts_origin_recent_idx directly
        # without temp B-tree sorting across IN (...) keys.
        member_recent = runtime.read_all(
            """SELECT contact_id, origin_key, created_at, body, record_json
               FROM proactive_contacts
               WHERE origin_key = ?
                 AND created_at > ?
                 AND created_at <= ?
                 AND COALESCE(json_extract(record_json, '$.administrator_test'), 0) = 0
               ORDER BY created_at DESC, contact_id DESC LIMIT ?""",
            (okey, reset_at, now_iso, limit_n),
        )
        recent_candidates.extend(member_recent)

    recent_candidates.sort(key=lambda r: (str(r["created_at"] or ""), str(r["contact_id"] or "")), reverse=True)
    recent_rows = recent_candidates[:limit_n]
    all_cids = [r["contact_id"] for r in window_rows] + [r["contact_id"] for r in recent_rows]
    delivery_states = _batch_delivery_states(runtime, keys, all_cids)

    total_attempts = 0
    sent_count = 0
    delivered_count = 0
    skip_count = 0
    model_skip_count = 0
    transient_model_skip_count = 0
    judge_drop_count = 0
    short_fragment_count = 0
    voice_count = 0
    poke_count = 0
    afterglow_activations = 0
    micro_continuation_count = 0
    role_plan_count = 0

    schedule_attempts = schedule_repeats = 0
    schedule_purposes = {"morning", "meal", "goodnight", "calendar", "schedule", "routine"}
    previous_purpose = {}
    for row in window_rows:
        try:
            doc = json.loads(row["record_json"])
        except (TypeError, ValueError):
            continue
        if not isinstance(doc, dict):
            continue
        total_attempts += 1
        decision = str(doc.get("decision") or "")
        origin = doc.get("automatic_origin")
        trigger_kind = _trigger_kind_from_origin(origin)
        if trigger_kind in ("afterglow_stage1", "afterglow_stage2", "afterglow_followup"):
            afterglow_activations += 1
        elif trigger_kind == "micro_continuation":
            micro_continuation_count += 1
        elif trigger_kind == "calendar:role_plan_finished":
            role_plan_count += 1

        judge = doc.get("judge") if isinstance(doc.get("judge"), dict) else {}
        if judge.get("decision") == "drop":
            judge_drop_count += 1

        purpose = doc.get("purpose")
        origin_key = row["origin_key"]
        if decision == "send" and judge.get("decision") != "drop" and str(purpose) in schedule_purposes:
            schedule_attempts += 1
            if previous_purpose.get(origin_key) == purpose:
                schedule_repeats += 1
            previous_purpose[origin_key] = purpose
        else:
            previous_purpose.pop(origin_key, None)

        if decision == "send":
            sent_count += 1
            if delivery_states.get(row["contact_id"]) == "delivered":
                delivered_count += 1
            visible_chars = len("".join(str(row["body"] or "").split()))
            if 0 < visible_chars <= SHORT_FRAGMENT_MAX_CHARS:
                short_fragment_count += 1
            if doc.get("voice") is not None:
                voice_count += 1
            if doc.get("poke") is not None:
                poke_count += 1
        elif decision == "skip":
            skip_count += 1
            if doc.get("transient_model_failure"):
                transient_model_skip_count += 1
            if doc.get("model_skip_reason"):
                model_skip_count += 1

    health_metrics = {
        "window_hours": lookback_hours,
        "total_attempts": total_attempts,
        "sent_count": sent_count,
        "delivered_count": delivered_count,
        "skip_count": skip_count,
        "model_skip_count": model_skip_count,
        "transient_model_skip_count": transient_model_skip_count,
        "judge_drop_count": judge_drop_count,
        "send_rate": _rate(sent_count, total_attempts),
        "schedule_anchor_repeat_rate": _rate(schedule_repeats, schedule_attempts) if schedule_attempts else None,
        "model_skip_rate": _rate(model_skip_count, total_attempts),
        "judge_drop_rate": _rate(judge_drop_count, total_attempts),
        "short_fragment_ratio": _rate(short_fragment_count, sent_count),
        "voice_attach_rate": _rate(voice_count, sent_count),
        "poke_attach_rate": _rate(poke_count, sent_count),
        "afterglow_activations": afterglow_activations,
        "micro_continuation_count": micro_continuation_count,
        "role_plan_count": role_plan_count,
    }

    recent_events: list[dict[str, Any]] = []
    for row in recent_rows:
        try:
            doc = json.loads(row["record_json"])
        except (TypeError, ValueError):
            continue
        if not isinstance(doc, dict):
            continue
        created_dt = _parse_iso_utc(row["created_at"])
        local_time_str = created_dt.astimezone(zone).strftime("%H:%M") if created_dt is not None else ""
        cadence_doc = doc.get("cadence") if isinstance(doc.get("cadence"), dict) else {}
        judge_doc = doc.get("judge") if isinstance(doc.get("judge"), dict) else {}
        visible_chars = len("".join(str(row["body"] or "").split()))
        recent_events.append({
            "contact_id": row["contact_id"],
            "created_at": row["created_at"],
            "local_time": local_time_str,
            "purpose": str(doc.get("purpose") or ""),
            "decision": str(doc.get("decision") or ""),
            "skip_reason": doc.get("skip_reason"),
            "model_skip_reason": doc.get("model_skip_reason"),
            "transient_model_failure": bool(doc.get("transient_model_failure", False)),
            "trigger_kind": _trigger_kind_from_origin(doc.get("automatic_origin")),
            "posture": cadence_doc.get("posture"),
            "body_chars": visible_chars,
            "has_voice": doc.get("voice") is not None,
            "has_poke": doc.get("poke") is not None,
            "judge_decision": judge_doc.get("decision"),
            "judge_score": judge_doc.get("score"),
            "delivery_state": delivery_states.get(row["contact_id"]),
            "compose_protocol": str(doc.get("compose_protocol") or ""),
        })

    return health_metrics, recent_events


def build_proactive_vitality_snapshot(
    runtime,
    context,
    preferences,
    *,
    at: datetime,
    budget: ContactBudget | None = None,
    rhythm: ContactRhythm | None = None,
    history: Any = None,
    schedule: Any = None,
    role_instruction: str = "",
    soul_card: Any = None,
    recent_limit: int = RECENT_EVENTS_LIMIT,
    lookback_hours: int = HEALTH_LOOKBACK_HOURS,
) -> dict[str, Any]:
    """Assemble the complete read-only proactive vitality snapshot for one private window."""
    now_utc = normalize_utc(at, field="vitality observation time")
    tz_name = str(preferences.values.get("quiet_timezone") or "UTC")
    local = now_utc.astimezone(_safe_zoneinfo(tz_name))
    budget_obj = budget if budget is not None else ContactBudget(runtime)
    rhythm_obj = rhythm if rhythm is not None else ContactRhythm(runtime)

    coordinator = None
    group_contexts: tuple[Any, ...] = (context,)
    if schedule is not None and callable(getattr(schedule, "resolve_linked_group_contexts", None)):
        try:
            coordinator, group_contexts = schedule.resolve_linked_group_contexts(context)
        except (StorageOpenError, sqlite3.Error):
            raise
        except (TaskError, AttributeError, TypeError, ValueError):
            coordinator = None
            group_contexts = (context,)

    reservoir = (
        budget_obj.group_reservoir_snapshot(group_contexts, preferences, now_utc)
        if len(group_contexts) > 1
        else budget_obj.reservoir_snapshot(context, preferences, now_utc)
    )
    reservoir_dict = reservoir.to_dict()
    cooldown, last_input_at = _read_cooldown_section(
        runtime,
        context,
        preferences,
        at=now_utc,
        rhythm=rhythm_obj,
        reservoir_dict=reservoir_dict,
        history=history,
        schedule=schedule,
        group_contexts=group_contexts,
        coordinator=coordinator,
        role_instruction=role_instruction,
    )
    afterglow = _read_afterglow_section(
        runtime,
        context,
        at=now_utc,
        last_input_at=last_input_at,
        role_instruction=role_instruction,
        soul_card=soul_card,
        group_contexts=group_contexts,
    )
    scope_origin_keys = (
        tuple(sorted({c.key for c in group_contexts if getattr(c, "key", None)})) or (context.key,)
    )
    health_metrics, recent_events = _read_health_and_recent_events(
        runtime,
        context,
        at=now_utc,
        timezone_name=tz_name,
        recent_limit=recent_limit,
        lookback_hours=lookback_hours,
        origin_keys=scope_origin_keys,
        member_contexts=group_contexts,
    )
    return {
        "schema": PROACTIVE_VITALITY_SCHEMA,
        "connected": True,
        "observed_at": stamp(now_utc),
        "local_date": local.date().isoformat(),
        "local_time": local.strftime("%H:%M"),
        "timezone": tz_name,
        "role_id": _safe_role_id(context),
        "context_key": context.key,
        "budget_reservoir": reservoir_dict,
        "cooldown": cooldown,
        "afterglow": afterglow,
        "health_metrics": health_metrics,
        "recent_events": recent_events,
    }
