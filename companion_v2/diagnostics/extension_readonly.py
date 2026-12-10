"""Bounded, privacy-safe read-only projections for third-party extensions.

External plugins must not import internal V2 tables or run raw SQL against
``proactive_contacts`` / ``background_deliveries``.  This pure ``companion_v2``
module computes strictly bounded, non-PII snapshots inside a read-only SQLite
snapshot so host facades can expose stable contracts without leaking private
chat transcripts, raw message bodies, or write authority.
"""

from __future__ import annotations

from collections.abc import Mapping
from contextlib import nullcontext
from datetime import datetime, timedelta, timezone
import json
from typing import Any

from companion_v2.conversation.native_turns import foreground_busy
from companion_v2.execution.models import stamp
from companion_v2.foundation.refs import RoleOwnerRef, normalize_utc
from companion_v2.proactive.configuration import PURPOSES
from companion_v2.role_profile.context import ConversationRoleProfileContext
from companion_v2.role_work.models import RoleActivityState
from companion_v2.role_work.state.continuity import (
    continuity_snapshot,
    read_recent_self_utterances,
)
from companion_v2.sources.dependencies import validation_batch


READONLY_CONTEXT_API_VERSION = "companion.readonly-context.v1"
ROLE_CONTEXT_SNAPSHOT_SCHEMA = "companion.role-context-snapshot.v1"
PROACTIVE_CONTACT_STATUS_SCHEMA = "companion.proactive-contact-status.v1"

_TERMINAL_DELIVERY_FAILURES = frozenset({"failed", "cancelled", "expired", "dead_letter"})
_ROLE_STATE_TEXT_FIELDS = (
    "hunger", "hunger_level", "health", "health_level",
    "sleep", "sleep_level", "busy", "busy_level",
    "location", "room_category", "outing_kind", "presence", "online_mode",
)
_SLEEP_EXECUTION_FIELDS = (
    "state", "kind", "timezone", "started_at", "planned_wake_at", "ended_at",
    "slept_minutes", "target_minutes", "awake_minutes",
    "sleep_pressure", "sleep_debt_minutes", "wake_until",
)
_ROLE_PROFILE_CAPS = (
    ("name", 40),
    ("occupation", 80),
    ("personality", 140),
    ("daily_habits", 140),
    ("hobbies", 140),
    ("scenes", 100),
    ("boundaries", 100),
    ("worldview_adaptation", 40),
)


def _clean_text(value: Any, *, limit: int) -> str:
    if not isinstance(value, str):
        return ""
    return " ".join(value.split()).strip()[:limit]


def _sanitize_life_lease(lease: Mapping[str, Any]) -> dict[str, Any] | None:
    activity = _clean_text(lease.get("activity"), limit=80)
    if not activity:
        return None
    out: dict[str, Any] = {"activity": activity}
    for key in ("locked_until", "updated_at"):
        val = _clean_text(lease.get(key), limit=64)
        if val:
            out[key] = val
    scope_kind = _clean_text(lease.get("source_scope"), limit=16)
    if scope_kind:
        out["source_scope"] = scope_kind
    rem = lease.get("remaining_minutes")
    if type(rem) is int and rem >= 0:
        out["remaining_minutes"] = rem
    return out


def _valid_token(value: Any, *, max_len: int = 160) -> str:
    if type(value) is not str:
        return ""
    text = value.strip()
    if not text or len(text) > max_len or any(ord(ch) < 32 or ord(ch) == 127 for ch in text):
        return ""
    return text


def _parse_iso_utc(raw: Any) -> datetime | None:
    if not isinstance(raw, str) or not raw.strip():
        return None
    try:
        parsed = datetime.fromisoformat(raw.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _readonly_context(runtime: Any):
    if runtime is None:
        return nullcontext(None)
    ro = getattr(runtime, "read_only_snapshot", None)
    if callable(ro):
        return ro()
    snap = getattr(runtime, "read_snapshot", None)
    if callable(snap):
        return snap()
    return nullcontext(None)


def unavailable_proactive_contact_status(
    contact_id: Any = "",
    *,
    status: str = "unavailable",
    reason: str = "companion_unavailable",
) -> dict[str, Any]:
    cid = _valid_token(contact_id)
    normalized_status = status if status in {
        "pending", "delivered", "skipped", "failed", "not_found", "unavailable",
    } else "unavailable"
    return {
        "schema": PROACTIVE_CONTACT_STATUS_SCHEMA,
        "contact_id": cid,
        "status": normalized_status,
        "delivered": False,
        "reason": _clean_text(reason, limit=120) or normalized_status,
        "delivery_state": "",
        "judge_decision": "",
        "delivered_at": None,
    }


def read_proactive_contact_status(
    runtime: Any,
    *,
    origin_key: str,
    contact_id: str,
) -> dict[str, Any]:
    """Read bounded delivery status for one proactive contact scoped to ``origin_key``.

    Never returns message bodies, raw payloads, or records owned by another origin.
    """
    cid = _valid_token(contact_id)
    origin = _valid_token(origin_key, max_len=256)
    if not cid:
        return unavailable_proactive_contact_status("", status="not_found", reason="invalid_contact_id")
    if runtime is None or not origin:
        return unavailable_proactive_contact_status(cid, status="unavailable", reason="runtime_unavailable")

    try:
        with _readonly_context(runtime) as connection:
            if connection is None or not callable(getattr(connection, "execute", None)):
                return unavailable_proactive_contact_status(cid, status="unavailable", reason="runtime_unavailable")
            row = connection.execute(
                "SELECT origin_key, record_json FROM proactive_contacts WHERE contact_id = ?",
                (cid,),
            ).fetchone()
            if row is None or str(row["origin_key"] or "") != origin:
                return unavailable_proactive_contact_status(cid, status="not_found", reason="contact_not_found")
            deliveries = connection.execute(
                """SELECT state, reason, delivered_at FROM background_deliveries
                   WHERE owner = 'proactive.contact'
                     AND origin_key = ?
                     AND json_extract(request_json, '$.source_ref') = ?
                   ORDER BY rowid ASC""",
                (origin, cid),
            ).fetchall()
    except Exception:
        return unavailable_proactive_contact_status(cid, status="unavailable", reason="storage_read_failed")

    doc: dict[str, Any] = {}
    raw_json = row["record_json"]
    if isinstance(raw_json, str) and raw_json.strip():
        try:
            parsed = json.loads(raw_json)
            if isinstance(parsed, dict):
                doc = parsed
        except ValueError:
            doc = {}
    elif isinstance(raw_json, Mapping):
        doc = dict(raw_json)

    decision_val = _clean_text(doc.get("decision"), limit=40).lower()
    judge_obj = doc.get("judge") if isinstance(doc.get("judge"), Mapping) else {}
    judge_decision = _clean_text(judge_obj.get("decision"), limit=40)
    judge_state = _clean_text(judge_obj.get("state"), limit=40).lower()

    if decision_val == "skip" or (judge_state == "resolved" and judge_obj.get("allowed") is False):
        skip_reason = (
            _clean_text(doc.get("skip_reason"), limit=120)
            or _clean_text(judge_obj.get("reason"), limit=120)
            or "companion_skipped"
        )
        return {
            "schema": PROACTIVE_CONTACT_STATUS_SCHEMA,
            "contact_id": cid,
            "status": "skipped",
            "delivered": False,
            "reason": skip_reason,
            "delivery_state": "skipped",
            "judge_decision": judge_decision or "drop",
            "delivered_at": None,
        }

    if deliveries:
        states = [_clean_text(item["state"], limit=40).lower() for item in deliveries]
        for item, state in zip(deliveries, states):
            if state == "delivered":
                delivered_at = _clean_text(item["delivered_at"], limit=64) or None
                return {
                    "schema": PROACTIVE_CONTACT_STATUS_SCHEMA,
                    "contact_id": cid,
                    "status": "delivered",
                    "delivered": True,
                    "reason": "delivered",
                    "delivery_state": "delivered",
                    "judge_decision": judge_decision or "send",
                    "delivered_at": delivered_at,
                }
        if all(state in _TERMINAL_DELIVERY_FAILURES for state in states):
            fail_reason = next(
                (_clean_text(item["reason"], limit=120) for item in deliveries if _clean_text(item["reason"], limit=120)),
                states[-1] or "failed",
            )
            return {
                "schema": PROACTIVE_CONTACT_STATUS_SCHEMA,
                "contact_id": cid,
                "status": "failed",
                "delivered": False,
                "reason": fail_reason,
                "delivery_state": states[-1],
                "judge_decision": judge_decision,
                "delivered_at": None,
            }
        last_state = states[-1] or "pending"
    else:
        last_state = "pending"

    return {
        "schema": PROACTIVE_CONTACT_STATUS_SCHEMA,
        "contact_id": cid,
        "status": "pending",
        "delivered": False,
        "reason": "pending",
        "delivery_state": last_state,
        "judge_decision": judge_decision,
        "delivered_at": None,
    }


def read_role_context_snapshot(
    application: Any,
    context: Any,
    *,
    purpose: str = "chat",
    now: datetime | None = None,
) -> dict[str, Any]:
    """Read a privacy-safe, bounded snapshot of role state and proactive policy.

    Intentionally excludes raw private chat transcripts, raw persona instructions,
    and host objects so external extensions can evaluate role readiness without
    touching internal V2 services or SQLite tables directly.
    """
    if isinstance(now, datetime):
        at = normalize_utc(now, field="role context snapshot time")
    else:
        app_now = getattr(application, "now", None)
        resolved_now = app_now() if callable(app_now) else datetime.now(timezone.utc)
        at = normalize_utc(resolved_now, field="role context snapshot time")

    requested_purpose = _clean_text(purpose, limit=32).lower() or "chat"
    effective_purpose = requested_purpose if requested_purpose in PURPOSES else "chat"
    runtime = getattr(application, "runtime", None)

    result: dict[str, Any] = {
        "schema": ROLE_CONTEXT_SNAPSHOT_SCHEMA,
        "captured_at": stamp(at),
        "timezone": "Asia/Shanghai",
        "role_state": {"state": "unknown"},
        "sleep_execution": None,
        "life_lease": None,
        "schedule_mode": "orchestrated",
        "calendar_items": [],
        "active_activities": [],
        "recent_life": [],
        "role_profile": {},
        "recent_self_utterances": [],
        "proactive_status": {
            "purpose": effective_purpose,
            "foreground_busy": False,
            "proactive_denied": False,
            "proactive_policy_reason": "",
            "quiet_hours_active": False,
            "quiet_window": "",
            "daily_used": 0,
            "daily_limit": 0,
            "last_input_at": None,
            "minutes_since_last_user_msg": None,
            "unanswered_proactive_count": 0,
            "unanswered_paused": False,
            "share_channel_available": True,
        },
    }

    with _readonly_context(runtime):
        vb_ctx = validation_batch(runtime, at) if runtime is not None else nullcontext()
        with vb_ctx:
            # 1. Role state, sleep execution, and life lease
            role_state_svc = getattr(application, "role_state", None)
            state_settings: Mapping[str, Any] = {}
            if role_state_svc is not None:
                settings_fn = getattr(role_state_svc, "settings", None)
                if callable(settings_fn):
                    try:
                        raw_settings = settings_fn(context)
                        if isinstance(raw_settings, tuple) and raw_settings:
                            if isinstance(raw_settings[0], Mapping):
                                state_settings = raw_settings[0]
                        elif isinstance(raw_settings, Mapping):
                            state_settings = raw_settings
                    except Exception:
                        pass

                read_fn = getattr(role_state_svc, "read", None)
                if callable(read_fn):
                    raw_state = None
                    try:
                        raw_state = read_fn(context, at=at, injection=True)
                    except TypeError:
                        try:
                            raw_state = read_fn(context, at=at)
                        except Exception:
                            raw_state = None
                    except Exception:
                        raw_state = None

                    if isinstance(raw_state, Mapping):
                        rs_out: dict[str, Any] = {
                            "state": _clean_text(raw_state.get("state"), limit=40) or "unknown",
                            "revision": int(raw_state.get("revision") or 0)
                            if type(raw_state.get("revision")) is int else 0,
                        }
                        upd_str = _clean_text(raw_state.get("updated_at"), limit=64)
                        if upd_str:
                            rs_out["updated_at"] = upd_str
                            upd_dt = _parse_iso_utc(upd_str)
                            if upd_dt is not None:
                                rs_out["age_minutes"] = max(0, int(round((at - upd_dt).total_seconds() / 60.0)))

                        values = raw_state.get("values")
                        if isinstance(values, Mapping):
                            if type(values.get("energy")) is int:
                                rs_out["energy"] = values["energy"]
                            for field_name in _ROLE_STATE_TEXT_FIELDS:
                                val = _clean_text(values.get(field_name), limit=120)
                                if val:
                                    rs_out[field_name] = val
                            mood_val = values.get("mood")
                            if isinstance(mood_val, str) and mood_val.strip():
                                rs_out["mood"] = _clean_text(mood_val, limit=120)
                            elif isinstance(mood_val, Mapping):
                                desc = _clean_text(mood_val.get("description"), limit=120)
                                if desc:
                                    rs_out["mood"] = desc
                                axes = mood_val.get("axes")
                                if isinstance(axes, Mapping) and axes:
                                    rs_out["mood_axes"] = {
                                        str(k)[:32]: round(float(v), 2)
                                        for k, v in axes.items()
                                        if isinstance(v, (int, float)) and not isinstance(v, bool)
                                    }
                            conds = []
                            for item in values.get("conditions") or ():
                                if isinstance(item, Mapping):
                                    text = _clean_text(item.get("text"), limit=120)
                                    if text:
                                        conds.append({
                                            "kind": _clean_text(item.get("kind"), limit=32) or "other",
                                            "text": text,
                                        })
                                    if len(conds) >= 4:
                                        break
                            if conds:
                                rs_out["conditions"] = conds
                        result["role_state"] = rs_out

                        sleep_exec = raw_state.get("sleep_execution")
                        if isinstance(sleep_exec, Mapping):
                            result["sleep_execution"] = {
                                key: sleep_exec[key]
                                for key in _SLEEP_EXECUTION_FIELDS
                                if key in sleep_exec
                            }
                            sleep_tz = _clean_text(sleep_exec.get("timezone"), limit=64)
                            if sleep_tz:
                                result["timezone"] = sleep_tz

                        lease = raw_state.get("life_lease") or raw_state.get("active_episode")
                        if isinstance(lease, Mapping) and lease.get("activity"):
                            result["life_lease"] = _sanitize_life_lease(lease)

            if result["life_lease"] is None and runtime is not None:
                try:
                    cont = continuity_snapshot(runtime, context, now=at)
                    lease = cont.get("life_lease") or cont.get("active_episode")
                    if isinstance(lease, Mapping) and lease.get("activity"):
                        result["life_lease"] = _sanitize_life_lease(lease)
                except Exception:
                    pass

            # 2. Calendar occurrences (bounded)
            schedule_mode = _clean_text(state_settings.get("schedule_simulation_mode"), limit=32) or "orchestrated"
            result["schedule_mode"] = schedule_mode
            calendar_svc = getattr(application, "calendar", None)
            cal_enabled = state_settings.get("calendar_enabled", True) if state_settings else True
            if calendar_svc is not None and cal_enabled and callable(getattr(calendar_svc, "occurrences", None)):
                if schedule_mode == "continuous":
                    cal_start, cal_end = at - timedelta(hours=1), at + timedelta(hours=12)
                else:
                    cal_start, cal_end = at - timedelta(hours=2), at + timedelta(hours=4)
                try:
                    occ = calendar_svc.occurrences(context, start=cal_start, end=cal_end)
                    raw_items = occ.get("items", ()) if isinstance(occ, Mapping) else ()
                    parsed_cal: list[dict[str, Any]] = []
                    for item in raw_items:
                        if not isinstance(item, Mapping):
                            continue
                        kind = _clean_text(item.get("kind"), limit=32)
                        state_v = _clean_text(item.get("state"), limit=32)
                        if state_v == "cancelled":
                            continue
                        if kind in ("role_plan", "commitment") and state_v != "accepted":
                            continue
                        planning = item.get("planning") if isinstance(item.get("planning"), Mapping) else {}
                        entry: dict[str, Any] = {
                            "id": _clean_text(item.get("id"), limit=64),
                            "kind": kind,
                            "state": state_v,
                            "title": _clean_text(item.get("title"), limit=100),
                            "start": _clean_text(item.get("start"), limit=64),
                            "end": _clean_text(item.get("end"), limit=64),
                        }
                        detail = _clean_text(item.get("detail"), limit=120)
                        if detail:
                            entry["detail"] = detail
                        presence = _clean_text(item.get("presence"), limit=16)
                        if presence:
                            entry["presence"] = presence
                        interruptibility = _clean_text(planning.get("interruptibility"), limit=32)
                        if interruptibility:
                            entry["interruptibility"] = interruptibility
                        if planning.get("fixed") is True:
                            entry["fixed"] = True
                        parsed_cal.append(entry)
                        if len(parsed_cal) >= 10:
                            break
                    result["calendar_items"] = parsed_cal
                except Exception:
                    pass

            # 3. Active window + role-wide activities & bounded recent life highlights
            seen_act_ids: set[str] = set()
            active_acts: list[dict[str, Any]] = []
            if role_state_svc is not None and callable(getattr(role_state_svc, "activity_context", None)):
                try:
                    act_ctx = role_state_svc.activity_context(context)
                    for item in (act_ctx.get("items") or ()) if isinstance(act_ctx, Mapping) else ():
                        if not isinstance(item, Mapping):
                            continue
                        st = _clean_text(item.get("state"), limit=24).lower()
                        if st not in ("active", "paused"):
                            continue
                        aid = _clean_text(item.get("id"), limit=64)
                        if aid and aid in seen_act_ids:
                            continue
                        if aid:
                            seen_act_ids.add(aid)
                        active_acts.append({
                            "id": aid,
                            "state": st,
                            "kind": _clean_text(item.get("kind"), limit=32) or "activity",
                            "description": _clean_text(item.get("description"), limit=120),
                            "started_at": _clean_text(item.get("started_at"), limit=64),
                            "due_at": _clean_text(item.get("due_at"), limit=64) or None,
                            "scope_origin": "window",
                        })
                except Exception:
                    pass

            role_life_svc = getattr(application, "role_life", None)
            if role_life_svc is not None and callable(getattr(role_life_svc, "recent_activities_for_role", None)):
                try:
                    scope = getattr(context, "scope", None)
                    role_obj = getattr(getattr(context, "role_binding", None), "role", None)
                    if scope is not None and role_obj is not None:
                        owner = RoleOwnerRef(scope.installation_id, scope.bot_id, role_obj.subject_id)
                        role_acts = role_life_svc.recent_activities_for_role(
                            owner, state=RoleActivityState.ACTIVE,
                            since=at - timedelta(hours=24), limit=8,
                        )
                        for act in role_acts or ():
                            aid = _clean_text(getattr(act, "activity_id", ""), limit=64)
                            if aid and aid in seen_act_ids:
                                continue
                            if aid:
                                seen_act_ids.add(aid)
                            work = getattr(act, "work", None)
                            due = getattr(work, "due_at", None) if work is not None else None
                            active_acts.append({
                                "id": aid,
                                "state": _clean_text(getattr(getattr(act, "state", None), "value", "active"), limit=24),
                                "kind": _clean_text(getattr(work, "kind", None), limit=32) or "activity",
                                "description": _clean_text(getattr(act, "description", ""), limit=120),
                                "started_at": (
                                    stamp(act.started_at)
                                    if isinstance(getattr(act, "started_at", None), datetime) else ""
                                ),
                                "due_at": stamp(due) if isinstance(due, datetime) else None,
                                "scope_origin": "role",
                            })
                except Exception:
                    pass
            result["active_activities"] = active_acts[:6]

            life_ctx_svc = getattr(application, "life_context", None)
            if life_ctx_svc is not None and callable(getattr(life_ctx_svc, "candidates", None)):
                try:
                    cand = life_ctx_svc.candidates(context, at)
                    recent_items: list[dict[str, Any]] = []
                    for variants in getattr(cand, "variants", ())[:4]:
                        if not variants:
                            continue
                        raw_payload = getattr(variants[0], "payload", "")
                        try:
                            p_obj = json.loads(raw_payload)
                        except Exception:
                            continue
                        if not isinstance(p_obj, Mapping):
                            continue
                        entry = {"kind": _clean_text(p_obj.get("kind"), limit=32)}
                        for key in ("state", "description", "summary", "local_date"):
                            val = _clean_text(p_obj.get(key), limit=120)
                            if val:
                                entry[key] = val
                        if len(entry) > 1:
                            recent_items.append(entry)
                        if len(recent_items) >= 3:
                            break
                    result["recent_life"] = recent_items
                except Exception:
                    pass

            # 4. Proactive policy, quiet hours, budget, recency (NO raw user messages)
            pstat = result["proactive_status"]
            if runtime is not None:
                try:
                    pstat["foreground_busy"] = bool(foreground_busy(runtime, context, at=at, role_wide=True))
                except TypeError:
                    try:
                        pstat["foreground_busy"] = bool(foreground_busy(runtime, context, at=at))
                    except Exception:
                        pass
                except Exception:
                    pass
                if not pstat["foreground_busy"]:
                    ext_busy_fn = (
                        getattr(application, "has_external_busy_lease", None)
                        or getattr(runtime, "has_external_busy_lease", None)
                    )
                    if callable(ext_busy_fn):
                        try:
                            if ext_busy_fn(context):
                                pstat["foreground_busy"] = True
                        except Exception:
                            pass

            proactive_svc = getattr(application, "proactive", None)
            prefs = None
            if proactive_svc is not None:
                denied_fn = getattr(proactive_svc, "proactive_denied", None)
                if callable(denied_fn):
                    try:
                        pstat["proactive_denied"] = bool(denied_fn(context, at=at))
                    except TypeError:
                        try:
                            pstat["proactive_denied"] = bool(denied_fn(context))
                        except Exception:
                            pass
                    except Exception:
                        pass

                prefs_svc = getattr(proactive_svc, "preferences", None)
                if prefs_svc is not None and callable(getattr(prefs_svc, "read", None)):
                    try:
                        prefs_out = prefs_svc.read(context, observed_at=at)
                        if getattr(prefs_out, "is_success", False):
                            prefs = prefs_out.unwrap()
                        elif not hasattr(prefs_out, "is_success") and prefs_out is not None:
                            prefs = prefs_out
                    except Exception:
                        pass

                if prefs is not None:
                    pvals = getattr(prefs, "values", {}) or {}
                    q_tz = _clean_text(pvals.get("quiet_timezone"), limit=64)
                    if q_tz:
                        result["timezone"] = q_tz
                    if pvals.get("quiet_enabled"):
                        qs = _clean_text(pvals.get("quiet_start"), limit=16)
                        qe = _clean_text(pvals.get("quiet_end"), limit=16)
                        if qs and qe:
                            pstat["quiet_window"] = f"{qs}-{qe}"

                    reason_fn = getattr(prefs, "reason", None)
                    purpose_reason = ""
                    if callable(reason_fn):
                        try:
                            purpose_reason = _clean_text(reason_fn(effective_purpose), limit=80)
                        except Exception:
                            purpose_reason = ""

                    if purpose_reason == "proactive_quiet_hours":
                        pstat["quiet_hours_active"] = True
                    if purpose_reason:
                        pstat["proactive_policy_reason"] = purpose_reason
                    else:
                        master_fn = getattr(prefs, "master_disabled", None)
                        auto_fn = getattr(prefs, "automatic_reason", None)
                        if callable(master_fn) and master_fn():
                            pstat["proactive_policy_reason"] = "proactive_disabled"
                        elif callable(auto_fn):
                            auto_r = _clean_text(auto_fn(), limit=80)
                            if auto_r:
                                pstat["proactive_policy_reason"] = auto_r

                    budget_svc = getattr(proactive_svc, "budget", None)
                    if budget_svc is not None and callable(getattr(budget_svc, "delivery_usage", None)):
                        try:
                            usage_doc = budget_svc.delivery_usage(context, prefs, at)
                            sess_doc = usage_doc.get("session", {}) if isinstance(usage_doc, Mapping) else {}
                            pstat["daily_used"] = max(0, int(sess_doc.get("used") or 0))
                            pstat["daily_limit"] = max(0, int(sess_doc.get("limit") or 0))
                        except Exception:
                            pass

            bg_hist = getattr(application, "background_history", None) or (
                getattr(proactive_svc, "history", None) if proactive_svc is not None else None
            )
            if bg_hist is not None and callable(getattr(bg_hist, "interaction", None)):
                try:
                    inter = bg_hist.interaction(context, at, action="proactive.contact")
                    if isinstance(inter, Mapping):
                        last_in = _clean_text(inter.get("last_input_at"), limit=64)
                        if last_in:
                            pstat["last_input_at"] = last_in
                            in_dt = _parse_iso_utc(last_in)
                            if in_dt is not None:
                                pstat["minutes_since_last_user_msg"] = max(
                                    0, int(round((at - in_dt).total_seconds() / 60.0))
                                )
                        unanswered = max(0, int(inter.get("contacts_since_last_input") or 0))
                        pstat["unanswered_proactive_count"] = unanswered
                        if prefs is not None and callable(getattr(prefs, "unanswered_paused", None)):
                            pstat["unanswered_paused"] = bool(prefs.unanswered_paused(unanswered))
                except Exception:
                    pass

            pstat["share_channel_available"] = not (
                pstat["proactive_denied"]
                or bool(pstat["proactive_policy_reason"])
                or pstat["quiet_hours_active"]
                or pstat["unanswered_paused"]
                or (pstat["daily_limit"] > 0 and pstat["daily_used"] >= pstat["daily_limit"])
            )

            # 5. Redacted self-utterances (character's own replies only) & structured role profile
            if runtime is not None:
                try:
                    utterances = read_recent_self_utterances(runtime, context, now=at, limit=4)
                    result["recent_self_utterances"] = [
                        {
                            "at": _clean_text(u.get("at"), limit=64),
                            "scope_kind": _clean_text(u.get("scope_kind"), limit=16) or "private",
                            "text": _clean_text(u.get("text"), limit=120),
                        }
                        for u in (utterances or ())
                        if isinstance(u, Mapping) and _clean_text(u.get("text"), limit=120)
                    ]
                except Exception:
                    pass

                try:
                    prof_snap = ConversationRoleProfileContext(runtime).capture(context, at)
                    fields = prof_snap.get("fields", {}) if isinstance(prof_snap, Mapping) else {}
                    if isinstance(fields, Mapping):
                        compact_profile: dict[str, str] = {}
                        for key, cap in _ROLE_PROFILE_CAPS:
                            val = _clean_text(fields.get(key), limit=cap)
                            if val:
                                compact_profile[key] = val
                        result["role_profile"] = compact_profile
                except Exception:
                    pass

    return result


__all__ = [
    "PROACTIVE_CONTACT_STATUS_SCHEMA",
    "READONLY_CONTEXT_API_VERSION",
    "ROLE_CONTEXT_SNAPSHOT_SCHEMA",
    "read_proactive_contact_status",
    "read_role_context_snapshot",
    "unavailable_proactive_contact_status",
]
