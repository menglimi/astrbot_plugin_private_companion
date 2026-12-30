"""Window-local contact allowances and projections of actual model usage."""

from datetime import datetime, time, timedelta, timezone

from companion_v2.delivery.history import UNRESOLVED_LOOKBACK
from companion_v2.execution.models import TaskError, stamp
from companion_v2.foundation.refs import normalize_utc
from companion_v2.model_gateway.models import RELEASE_RECEIPT_PREFIX

from .budget_reservoir import (
    ReservoirSnapshot,
    evaluate_reservoir,
    reservoir_active_for,
    safe_zoneinfo,
    window_id_for_hour,
)


DIAGNOSTIC_TASK_PREFIX = "contact-diagnostic-task-"
_ACTIVE_TASK_STATES = "'created', 'admitted', 'running', 'retry_scheduled', 'cancelling'"
_COUNTED_DECISION_CALL_STATES = "'dispatched', 'generated', 'unknown', 'discarded'"
# Burst continuations belong to their origin round so a 2-3 bubble burst never
# double-charges the daily delivery allowance.
_ROUND_QUOTA_KEY_SQL = (
    "COALESCE("
    "NULLIF(json_extract(c.record_json, '$.burst_round_origin_id'), ''), "
    "NULLIF(json_extract(c.record_json, '$.automatic_origin.burst_event.origin_contact_id'), ''), "
    "c.contact_id)"
)
_ROUTED_ROUND_QUOTA_KEY_SQL = (
    "COALESCE("
    "NULLIF(json_extract(c.record_json, '$.burst_round_origin_id'), ''), "
    "NULLIF(json_extract(c.record_json, '$.automatic_origin.burst_event.origin_contact_id'), ''), "
    "json_extract(m.value, '$.logical_key'))"
)
_DIRECT_ROUND_KEY_C2_SQL = (
    "COALESCE("
    "NULLIF(json_extract(c2.record_json, '$.burst_round_origin_id'), ''), "
    "NULLIF(json_extract(c2.record_json, '$.automatic_origin.burst_event.origin_contact_id'), ''), "
    "c2.contact_id)"
)


def local_day_start(at, timezone_name):
    zone = safe_zoneinfo(timezone_name)
    local = normalize_utc(at, field="contact budget time").astimezone(zone)
    return datetime.combine(local.date(), time.min, tzinfo=zone).astimezone(timezone.utc)


class ContactBudget:
    def __init__(self, runtime):
        self.runtime = runtime

    def _decision_usage(self, context, preferences, at, *, exclude_task_id=""):
        timezone_name = preferences.values["quiet_timezone"]
        local = normalize_utc(at, field="contact budget time").astimezone(safe_zoneinfo(timezone_name))
        cutoff = stamp(local_day_start(at, timezone_name))
        task_filter = "t.task_id != ? AND t.task_id NOT LIKE ? AND "
        task_values = (exclude_task_id, DIAGNOSTIC_TASK_PREFIX + "%")

        def read(where, values):
            call_query = f"""SELECT
                    COUNT(CASE WHEN c.state IN ({_COUNTED_DECISION_CALL_STATES})
                        AND COALESCE(c.started_at, c.finished_at, r.created_at) >= ? THEN 1 END) AS calls,
                    COUNT(CASE WHEN c.state = 'reserved' THEN 1 END) AS reserved_calls
                FROM model_calls c
                JOIN model_requests r ON r.task_id = c.task_id
                JOIN execution_tasks t ON t.task_id = c.task_id
                WHERE (t.kind = 'proactive.plan' OR (t.kind = 'proactive.compose'
                    AND NOT EXISTS (SELECT 1 FROM execution_tasks p WHERE p.task_id = t.task_id || '-plan')))
                    AND {task_filter}{where}"""
            row = self.runtime.read_one(call_query, (cutoff, *task_values, *values))
            pending_query = f"""SELECT COUNT(*) FROM execution_tasks t
                WHERE (t.kind = 'proactive.plan' OR (t.kind = 'proactive.compose'
                    AND NOT EXISTS (SELECT 1 FROM execution_tasks p WHERE p.task_id = t.task_id || '-plan')))
                    AND t.state IN ({_ACTIVE_TASK_STATES})
                    AND {task_filter}{where}
                    AND NOT EXISTS (SELECT 1 FROM model_calls c WHERE c.task_id = t.task_id
                        AND c.state IN ('reserved', 'dispatched', 'generated', 'unknown', 'discarded'))"""
            pending_tasks = self.runtime.read_one(pending_query, (*task_values, *values))[0]
            calls = row["calls"]
            pending = row["reserved_calls"] + pending_tasks
            return {"used": calls + pending, "calls": calls, "pending": pending,
                    "date": local.date().isoformat(), "timezone": timezone_name}

        return read("t.origin_key = ?", (context.key,))

    def attempt_usage(self, context, preferences, at):
        """Report decision calls and pending work; this count is informational only."""
        return {"session": self._decision_usage(context, preferences, at)}

    def _session_delivery_counts(self, context, preferences, at, *, exclude_contact_id="", exclude_round_id=""):
        """Unified delivery quota accounting across direct and cross-account routed deliveries.

        Unresolved wire effects (``dispatched`` / ``accepted`` / ``unknown``) only hold
        quota within ``UNRESOLVED_LOOKBACK`` (6h) so historical stuck ``unknown`` rows
        never permanently exhaust future days' allowance.
        """
        timezone_name = preferences.values["quiet_timezone"]
        now_utc = normalize_utc(at, field="contact budget time")
        cutoff = stamp(local_day_start(now_utc, timezone_name))
        unresolved_cutoff = stamp(now_utc - UNRESOLVED_LOOKBACK)
        earliest = min(cutoff, unresolved_cutoff)
        excluded_round = str(exclude_round_id or "").strip()
        direct = self.runtime.read_one(
            f"""WITH recent_d AS (
                SELECT state, delivered_at, dispatched_at,
                       json_extract(request_json, '$.source_ref') AS source_ref
                FROM background_deliveries
                WHERE origin_key = ? AND owner = 'proactive.contact'
                  AND state = 'delivered' AND delivered_at >= ?
                UNION ALL
                SELECT state, delivered_at, dispatched_at,
                       json_extract(request_json, '$.source_ref') AS source_ref
                FROM background_deliveries
                WHERE origin_key = ? AND owner = 'proactive.contact'
                  AND state IN ('pending', 'dispatched', 'accepted', 'unknown')
            )
            SELECT
                COUNT(DISTINCT CASE
                    WHEN (d.state = 'pending' AND c.created_at >= ?)
                      OR (d.state IN ('dispatched', 'accepted', 'unknown')
                          AND COALESCE(d.dispatched_at, c.created_at) >= ?)
                      OR (d.state = 'delivered' AND d.delivered_at >= ?)
                    THEN {_ROUND_QUOTA_KEY_SQL} END) AS occupied,
                COUNT(DISTINCT CASE
                    WHEN d.state = 'delivered' AND d.delivered_at >= ?
                    THEN {_ROUND_QUOTA_KEY_SQL} END) AS delivered,
                COUNT(DISTINCT CASE
                    WHEN (d.state = 'pending' AND c.created_at >= ?)
                      OR (d.state IN ('dispatched', 'accepted', 'unknown')
                          AND COALESCE(d.dispatched_at, c.created_at) >= ?)
                    THEN {_ROUND_QUOTA_KEY_SQL} END) AS unresolved
            FROM recent_d d
            JOIN proactive_contacts c ON c.contact_id = d.source_ref
            WHERE c.origin_key = ? AND c.contact_id != ?
                AND (? = '' OR {_ROUND_QUOTA_KEY_SQL} != ?)
                AND COALESCE(json_extract(c.record_json, '$.administrator_test'), 0) = 0
                AND (c.created_at >= ? OR d.delivered_at >= ? OR d.dispatched_at >= ?)""",
            (
                context.key, cutoff,
                context.key,
                cutoff, unresolved_cutoff, cutoff,
                cutoff,
                cutoff, unresolved_cutoff,
                context.key, exclude_contact_id,
                excluded_round, excluded_round,
                earliest, cutoff, unresolved_cutoff,
            ),
        )
        routed = self.runtime.read_one(
            f"""SELECT
                COUNT(DISTINCT CASE
                    WHEN (json_extract(m.value, '$.state') IN ('dispatching', 'accepted', 'unknown')
                          AND json_extract(m.value, '$.at') >= ?)
                      OR (json_extract(m.value, '$.state') = 'delivered'
                          AND json_extract(m.value, '$.at') >= ?)
                    THEN {_ROUTED_ROUND_QUOTA_KEY_SQL} END) AS occupied,
                COUNT(DISTINCT CASE
                    WHEN json_extract(m.value, '$.state') = 'delivered'
                         AND json_extract(m.value, '$.at') >= ?
                    THEN {_ROUTED_ROUND_QUOTA_KEY_SQL} END) AS delivered,
                COUNT(DISTINCT CASE
                    WHEN json_extract(m.value, '$.state') IN ('dispatching', 'accepted', 'unknown')
                         AND json_extract(m.value, '$.at') >= ?
                    THEN {_ROUTED_ROUND_QUOTA_KEY_SQL} END) AS unresolved
            FROM runtime_metadata m
            LEFT JOIN proactive_contacts c
              ON c.contact_id = json_extract(m.value, '$.logical_key')
            WHERE m.key >= 'account-link-delivery:' AND m.key < 'account-link-delivery;'
                AND json_valid(m.value)
                AND json_extract(m.value, '$.target_key') = ?
                AND json_extract(m.value, '$.at') >= ?
                AND json_extract(m.value, '$.source_key') != ?
                AND json_extract(m.value, '$.logical_key') != ?
                AND (? = '' OR {_ROUTED_ROUND_QUOTA_KEY_SQL} != ?)
                AND COALESCE(json_extract(c.record_json, '$.administrator_test'), 0) = 0
                AND NOT EXISTS (
                    SELECT 1 FROM background_deliveries d2
                    JOIN proactive_contacts c2
                      ON c2.contact_id = json_extract(d2.request_json, '$.source_ref')
                    WHERE d2.origin_key = ? AND c2.origin_key = ? AND d2.owner = 'proactive.contact'
                      AND d2.state = 'delivered' AND d2.delivered_at >= ?
                      AND c2.contact_id != ?
                      AND COALESCE(json_extract(c2.record_json, '$.administrator_test'), 0) = 0
                      AND {_DIRECT_ROUND_KEY_C2_SQL} = {_ROUTED_ROUND_QUOTA_KEY_SQL}
                )
                AND NOT EXISTS (
                    SELECT 1 FROM background_deliveries d2
                    JOIN proactive_contacts c2
                      ON c2.contact_id = json_extract(d2.request_json, '$.source_ref')
                    WHERE d2.origin_key = ? AND c2.origin_key = ? AND d2.owner = 'proactive.contact'
                      AND d2.state IN ('pending', 'dispatched', 'accepted', 'unknown')
                      AND c2.contact_id != ?
                      AND COALESCE(json_extract(c2.record_json, '$.administrator_test'), 0) = 0
                      AND (
                          (d2.state = 'pending' AND c2.created_at >= ?)
                          OR (d2.state IN ('dispatched', 'accepted', 'unknown')
                              AND COALESCE(d2.dispatched_at, c2.created_at) >= ?)
                      )
                      AND {_DIRECT_ROUND_KEY_C2_SQL} = {_ROUTED_ROUND_QUOTA_KEY_SQL}
                )""",
            (
                unresolved_cutoff, cutoff,
                cutoff,
                unresolved_cutoff,
                context.key, earliest, context.key, exclude_contact_id,
                excluded_round, excluded_round,
                context.key, context.key, cutoff, exclude_contact_id,
                context.key, context.key, exclude_contact_id, cutoff, unresolved_cutoff,
            ),
        )
        occupied = int(direct["occupied"] or 0) + int(routed["occupied"] or 0)
        delivered = int(direct["delivered"] or 0) + int(routed["delivered"] or 0)
        # Keep delivered and unresolved mutually exclusive per round so a burst round
        # with one delivered bubble and one pending bubble satisfies delivered + unresolved == occupied.
        unresolved = max(0, occupied - delivered)
        return occupied, delivered, unresolved

    def delivery_usage(self, context, preferences, at):
        """Separate today's delivered contacts from unresolved delivery reservations."""
        timezone_name = preferences.values["quiet_timezone"]
        occupied, delivered, unresolved = self._session_delivery_counts(context, preferences, at)
        limit = preferences.values["max_contacts_24h"]
        local_date = normalize_utc(at, field="contact budget time").astimezone(
            safe_zoneinfo(timezone_name)
        ).date().isoformat()
        return {"session": {
            "used": occupied,
            "limit": limit,
            "actual": delivered,
            "delivered": delivered,
            "reserved": unresolved,
            "occupied": occupied,
            "unresolved": unresolved,
            "date": local_date,
            "timezone": timezone_name,
        }}

    def rhythm_snapshot(self, context, preferences, at):
        """Summarize confirmed contact timing for the generation prompt, without message content."""
        timezone_name = preferences.values["quiet_timezone"]
        now_utc = normalize_utc(at, field="contact rhythm time")
        local_at = now_utc.astimezone(safe_zoneinfo(timezone_name))
        now = stamp(now_utc)
        day_start = stamp(local_day_start(now_utc, timezone_name))
        recent_start = stamp(now_utc - timedelta(hours=4))
        earliest = min(day_start, recent_start)
        row = self.runtime.read_one(f"""SELECT
                COUNT(DISTINCT CASE WHEN d.delivered_at >= ? THEN {_ROUND_QUOTA_KEY_SQL} END) AS delivered_today,
                COUNT(DISTINCT CASE WHEN d.delivered_at >= ? THEN {_ROUND_QUOTA_KEY_SQL} END) AS delivered_recently
            FROM proactive_contacts c
            JOIN background_deliveries d ON json_extract(d.request_json, '$.source_ref') = c.contact_id
            WHERE d.origin_key = ? AND c.origin_key = ? AND d.owner = 'proactive.contact' AND d.state = 'delivered'
                AND d.delivered_at <= ?
                AND COALESCE(json_extract(c.record_json, '$.administrator_test'), 0) = 0
                AND d.delivered_at >= ?""",
            (day_start, recent_start, context.key, context.key, now, earliest))
        routed_row = self.runtime.read_one(
            f"""SELECT
                COUNT(DISTINCT CASE WHEN json_extract(m.value, '$.at') >= ?
                    THEN {_ROUTED_ROUND_QUOTA_KEY_SQL} END) AS delivered_today,
                COUNT(DISTINCT CASE WHEN json_extract(m.value, '$.at') >= ?
                    THEN {_ROUTED_ROUND_QUOTA_KEY_SQL} END) AS delivered_recently,
                MAX(json_extract(m.value, '$.at')) AS latest_at
            FROM runtime_metadata m
            LEFT JOIN proactive_contacts c
              ON c.contact_id = json_extract(m.value, '$.logical_key')
            WHERE m.key >= 'account-link-delivery:' AND m.key < 'account-link-delivery;'
                AND json_valid(m.value)
                AND json_extract(m.value, '$.target_key') = ?
                AND json_extract(m.value, '$.at') >= ?
                AND json_extract(m.value, '$.at') <= ?
                AND json_extract(m.value, '$.source_key') != ?
                AND json_extract(m.value, '$.state') = 'delivered'
                AND COALESCE(json_extract(c.record_json, '$.administrator_test'), 0) = 0
                AND NOT EXISTS (
                    SELECT 1 FROM proactive_contacts c2
                    JOIN background_deliveries d2
                      ON json_extract(d2.request_json, '$.source_ref') = c2.contact_id
                    WHERE d2.origin_key = ? AND c2.origin_key = ? AND d2.owner = 'proactive.contact'
                      AND d2.state = 'delivered' AND d2.delivered_at >= ? AND d2.delivered_at <= ?
                      AND COALESCE(json_extract(c2.record_json, '$.administrator_test'), 0) = 0
                      AND {_DIRECT_ROUND_KEY_C2_SQL} = {_ROUTED_ROUND_QUOTA_KEY_SQL}
                )""",
            (day_start, recent_start, context.key, earliest, now, context.key, context.key, context.key, earliest, now),
        )
        latest = self.runtime.read_one("""SELECT d.delivered_at, json_extract(c.record_json, '$.purpose') AS purpose
            FROM proactive_contacts c
            JOIN background_deliveries d ON json_extract(d.request_json, '$.source_ref') = c.contact_id
            WHERE d.origin_key = ? AND c.origin_key = ? AND d.owner = 'proactive.contact' AND d.state = 'delivered'
                AND d.delivered_at <= ?
                AND COALESCE(json_extract(c.record_json, '$.administrator_test'), 0) = 0
            ORDER BY d.delivered_at DESC LIMIT 1""", (context.key, context.key, now))
        elapsed = None
        last_purpose = None
        latest_at = latest[0] if latest is not None else None
        if latest is not None and isinstance(latest["purpose"], str) and latest["purpose"]:
            last_purpose = latest["purpose"]
        routed_latest_at = routed_row["latest_at"] if routed_row is not None else None
        if isinstance(routed_latest_at, str) and routed_latest_at:
            if latest_at is None or routed_latest_at > latest_at:
                latest_at = routed_latest_at
        if latest_at is not None:
            elapsed = max(0, int((now_utc
                                  - datetime.fromisoformat(latest_at).astimezone(timezone.utc)
                                  ).total_seconds() // 60))
        recent_purposes_rows = self.runtime.read_all("""SELECT json_extract(c.record_json, '$.purpose') AS purpose
            FROM proactive_contacts c
            JOIN background_deliveries d ON json_extract(d.request_json, '$.source_ref') = c.contact_id
            WHERE d.origin_key = ? AND c.origin_key = ? AND d.owner = 'proactive.contact' AND d.state = 'delivered'
                AND d.delivered_at >= ? AND d.delivered_at <= ?
                AND COALESCE(json_extract(c.record_json, '$.administrator_test'), 0) = 0
            ORDER BY d.delivered_at DESC LIMIT 6""", (context.key, context.key, day_start, now))
        recent_purposes = []
        for item in recent_purposes_rows:
            purpose = item["purpose"]
            if isinstance(purpose, str) and purpose and purpose not in recent_purposes:
                recent_purposes.append(purpose)
        delivered_today = int(row["delivered_today"] or 0) + int((routed_row["delivered_today"] or 0) if routed_row else 0)
        delivered_recently = int(row["delivered_recently"] or 0) + int((routed_row["delivered_recently"] or 0) if routed_row else 0)
        snapshot = {"local_time": local_at.strftime("%H:%M"),
                    "delivered_today": delivered_today,
                    "daily_maximum": preferences.values["max_contacts_24h"],
                    "delivered_last_4_hours": delivered_recently,
                    "minutes_since_last_delivery": elapsed}
        if last_purpose is not None:
            snapshot["last_delivered_purpose"] = last_purpose
        if recent_purposes:
            snapshot["recent_purposes_today"] = recent_purposes
        return snapshot

    def model_usage(self, context, preferences, at):
        """Provider usage for this local day; local Laya decisions have no monetary ledger."""
        timezone_name = preferences.values["quiet_timezone"]
        cutoff = stamp(local_day_start(at, timezone_name))
        base = """SELECT
                COUNT(CASE WHEN c.state IN ('dispatched', 'generated', 'unknown', 'discarded') THEN 1 END) AS calls,
                COUNT(CASE WHEN c.state = 'reserved' THEN 1 END) AS pending_reservations,
                COUNT(CASE WHEN c.state = 'unknown' THEN 1 END) AS unknown_calls,
                COUNT(CASE WHEN c.actual_tokens IS NOT NULL THEN 1 END) AS confirmed_calls,
                SUM(COALESCE(c.actual_tokens, 0)) AS tokens,
                SUM(COALESCE(c.actual_cost, 0)) AS cost_microusd,
                COUNT(c.actual_cost) AS cost_samples,
                SUM(CASE WHEN c.actual_tokens IS NULL AND c.state IN ('reserved', 'dispatched', 'unknown')
                         AND COALESCE(c.receipt_ref, '') NOT LIKE ?
                         THEN c.reserved_tokens ELSE 0 END) AS held_tokens,
                SUM(CASE WHEN c.actual_cost IS NULL AND c.state IN ('reserved', 'dispatched', 'unknown')
                         AND COALESCE(c.receipt_ref, '') NOT LIKE ?
                         THEN c.reserved_cost ELSE 0 END) AS held_cost_microusd,
                AVG(c.latency_ms) AS avg_latency_ms
            FROM model_calls c
            JOIN model_requests r ON r.task_id = c.task_id
            JOIN execution_tasks t ON t.task_id = c.task_id
            WHERE t.kind IN ('proactive.plan', 'proactive.compose', 'proactive.judge')
                AND COALESCE(c.started_at, c.finished_at, r.created_at) >= ? AND """

        row = self.runtime.read_one(base + "t.origin_key = ?",
            (RELEASE_RECEIPT_PREFIX + "%", RELEASE_RECEIPT_PREFIX + "%", cutoff, context.key))
        return {"session": {"calls": row["calls"], "pending_reservations": row["pending_reservations"],
                    "unknown_calls": row["unknown_calls"], "confirmed_calls": row["confirmed_calls"],
                    "tokens": row["tokens"],
                    "cost_microusd": row["cost_microusd"] if row["cost_samples"] else None,
                    "held_tokens": row["held_tokens"], "held_cost_microusd": row["held_cost_microusd"],
                    "avg_latency_ms": round(row["avg_latency_ms"]) if row["avg_latency_ms"] is not None else None,
                    "date": normalize_utc(at, field="contact budget time").astimezone(safe_zoneinfo(timezone_name)).date().isoformat(),
                    "timezone": timezone_name}}

    def usage_summary(self, context, preferences, at):
        """Report model decisions, real model usage, and delivery quota independently."""
        timezone_name = preferences.values["quiet_timezone"]
        return {"period": "local_day",
                "date": normalize_utc(at, field="contact budget time").astimezone(safe_zoneinfo(timezone_name)).date().isoformat(),
                "timezone": timezone_name,
                "decisions": self.attempt_usage(context, preferences, at),
                "deliveries": self.delivery_usage(context, preferences, at),
                "model": self.model_usage(context, preferences, at)}

    def _group_delivery_counts(self, contexts, preferences, at, *, exclude_contact_id="", exclude_round_id=""):
        """Group-wide daily delivery quota across all linked member origin_keys (deduplicated by round)."""
        origin_keys = sorted({ctx.key for ctx in contexts if getattr(ctx, "key", None)})
        if not origin_keys:
            return 0, 0, 0
        if len(origin_keys) == 1:
            return self._session_delivery_counts(
                contexts[0], preferences, at,
                exclude_contact_id=exclude_contact_id, exclude_round_id=exclude_round_id,
            )
        timezone_name = preferences.values["quiet_timezone"]
        now_utc = normalize_utc(at, field="contact budget time")
        cutoff = stamp(local_day_start(now_utc, timezone_name))
        unresolved_cutoff = stamp(now_utc - UNRESOLVED_LOOKBACK)
        earliest = min(cutoff, unresolved_cutoff)
        excluded_round = str(exclude_round_id or "").strip()
        marks = ",".join("?" for _ in origin_keys)
        direct = self.runtime.read_one(
            f"""WITH recent_d AS (
                SELECT state, delivered_at, dispatched_at,
                       json_extract(request_json, '$.source_ref') AS source_ref
                FROM background_deliveries
                WHERE origin_key IN ({marks}) AND owner = 'proactive.contact'
                  AND state = 'delivered' AND delivered_at >= ?
                UNION ALL
                SELECT state, delivered_at, dispatched_at,
                       json_extract(request_json, '$.source_ref') AS source_ref
                FROM background_deliveries
                WHERE origin_key IN ({marks}) AND owner = 'proactive.contact'
                  AND state IN ('pending', 'dispatched', 'accepted', 'unknown')
            )
            SELECT
                COUNT(DISTINCT CASE
                    WHEN (d.state = 'pending' AND c.created_at >= ?)
                      OR (d.state IN ('dispatched', 'accepted', 'unknown')
                          AND COALESCE(d.dispatched_at, c.created_at) >= ?)
                      OR (d.state = 'delivered' AND d.delivered_at >= ?)
                    THEN {_ROUND_QUOTA_KEY_SQL} END) AS occupied,
                COUNT(DISTINCT CASE
                    WHEN d.state = 'delivered' AND d.delivered_at >= ?
                    THEN {_ROUND_QUOTA_KEY_SQL} END) AS delivered,
                COUNT(DISTINCT CASE
                    WHEN (d.state = 'pending' AND c.created_at >= ?)
                      OR (d.state IN ('dispatched', 'accepted', 'unknown')
                          AND COALESCE(d.dispatched_at, c.created_at) >= ?)
                    THEN {_ROUND_QUOTA_KEY_SQL} END) AS unresolved
            FROM recent_d d
            JOIN proactive_contacts c ON c.contact_id = d.source_ref
            WHERE c.origin_key IN ({marks}) AND c.contact_id != ?
                AND (? = '' OR {_ROUND_QUOTA_KEY_SQL} != ?)
                AND COALESCE(json_extract(c.record_json, '$.administrator_test'), 0) = 0
                AND (c.created_at >= ? OR d.delivered_at >= ? OR d.dispatched_at >= ?)""",
            (
                *origin_keys, cutoff,
                *origin_keys,
                cutoff, unresolved_cutoff, cutoff,
                cutoff,
                cutoff, unresolved_cutoff,
                *origin_keys, exclude_contact_id,
                excluded_round, excluded_round,
                earliest, cutoff, unresolved_cutoff,
            ),
        )
        # Also include any routed delivery whose source_key was outside this key list
        # without double-counting rounds already present in direct deliveries.
        routed = self.runtime.read_one(
            f"""SELECT
                COUNT(DISTINCT CASE
                    WHEN (json_extract(m.value, '$.state') IN ('dispatching', 'accepted', 'unknown')
                          AND json_extract(m.value, '$.at') >= ?)
                      OR (json_extract(m.value, '$.state') = 'delivered'
                          AND json_extract(m.value, '$.at') >= ?)
                    THEN {_ROUTED_ROUND_QUOTA_KEY_SQL} END) AS occupied,
                COUNT(DISTINCT CASE
                    WHEN json_extract(m.value, '$.state') = 'delivered'
                         AND json_extract(m.value, '$.at') >= ?
                    THEN {_ROUTED_ROUND_QUOTA_KEY_SQL} END) AS delivered,
                COUNT(DISTINCT CASE
                    WHEN json_extract(m.value, '$.state') IN ('dispatching', 'accepted', 'unknown')
                         AND json_extract(m.value, '$.at') >= ?
                    THEN {_ROUTED_ROUND_QUOTA_KEY_SQL} END) AS unresolved
            FROM runtime_metadata m
            LEFT JOIN proactive_contacts c
              ON c.contact_id = json_extract(m.value, '$.logical_key')
            WHERE m.key >= 'account-link-delivery:' AND m.key < 'account-link-delivery;'
                AND json_valid(m.value)
                AND json_extract(m.value, '$.target_key') IN ({marks})
                AND json_extract(m.value, '$.source_key') NOT IN ({marks})
                AND json_extract(m.value, '$.at') >= ?
                AND json_extract(m.value, '$.logical_key') != ?
                AND (? = '' OR {_ROUTED_ROUND_QUOTA_KEY_SQL} != ?)
                AND COALESCE(json_extract(c.record_json, '$.administrator_test'), 0) = 0
                AND NOT EXISTS (
                    SELECT 1 FROM background_deliveries d2
                    JOIN proactive_contacts c2
                      ON c2.contact_id = json_extract(d2.request_json, '$.source_ref')
                    WHERE d2.origin_key IN ({marks}) AND c2.origin_key IN ({marks}) AND d2.owner = 'proactive.contact'
                      AND d2.state = 'delivered' AND d2.delivered_at >= ?
                      AND c2.contact_id != ?
                      AND COALESCE(json_extract(c2.record_json, '$.administrator_test'), 0) = 0
                      AND {_DIRECT_ROUND_KEY_C2_SQL} = {_ROUTED_ROUND_QUOTA_KEY_SQL}
                )
                AND NOT EXISTS (
                    SELECT 1 FROM background_deliveries d2
                    JOIN proactive_contacts c2
                      ON c2.contact_id = json_extract(d2.request_json, '$.source_ref')
                    WHERE d2.origin_key IN ({marks}) AND c2.origin_key IN ({marks}) AND d2.owner = 'proactive.contact'
                      AND d2.state IN ('pending', 'dispatched', 'accepted', 'unknown')
                      AND c2.contact_id != ?
                      AND COALESCE(json_extract(c2.record_json, '$.administrator_test'), 0) = 0
                      AND (
                          (d2.state = 'pending' AND c2.created_at >= ?)
                          OR (d2.state IN ('dispatched', 'accepted', 'unknown')
                              AND COALESCE(d2.dispatched_at, c2.created_at) >= ?)
                      )
                      AND {_DIRECT_ROUND_KEY_C2_SQL} = {_ROUTED_ROUND_QUOTA_KEY_SQL}
                )""",
            (
                unresolved_cutoff, cutoff,
                cutoff,
                unresolved_cutoff,
                *origin_keys, *origin_keys, earliest, exclude_contact_id,
                excluded_round, excluded_round,
                *origin_keys, *origin_keys, cutoff, exclude_contact_id,
                *origin_keys, *origin_keys, exclude_contact_id, cutoff, unresolved_cutoff,
            ),
        )
        occupied = int(direct["occupied"] or 0) + int(routed["occupied"] or 0)
        delivered = int(direct["delivered"] or 0) + int(routed["delivered"] or 0)
        unresolved = max(0, occupied - delivered)
        return occupied, delivered, unresolved

    def group_contacts(self, contexts, preferences, at, *, exclude_contact_id="", exclude_round_id=""):
        """Enforce the daily contact delivery allowance across an entire linked account group."""
        occupied, _, _ = self._group_delivery_counts(
            tuple(contexts), preferences, at,
            exclude_contact_id=exclude_contact_id, exclude_round_id=exclude_round_id,
        )
        if occupied >= preferences.values["max_contacts_24h"]:
            raise TaskError("contact_delivery_budget", "contact delivery allowance is exhausted")

    def contacts(self, context, preferences, at, *, exclude_contact_id="", exclude_round_id=""):
        # Pending drafts reserve a place. Unresolved wire effects reserve a
        # place only within UNRESOLVED_LOOKBACK so historical stuck unknowns
        # cannot permanently consume future days' delivery allowance.
        occupied, _, _ = self._session_delivery_counts(
            context, preferences, at,
            exclude_contact_id=exclude_contact_id, exclude_round_id=exclude_round_id,
        )
        if occupied >= preferences.values["max_contacts_24h"]:
            raise TaskError("contact_delivery_budget", "contact delivery allowance is exhausted")

    def _bucket_window_rows(self, rows, *, day_start_utc, zone, now_utc):
        """Bucket round-deduplicated rows into today's morning/afternoon/evening pools.

        Carryover unresolved deliveries from before ``day_start_utc`` (within the
        6h ``UNRESOLVED_LOOKBACK`` across midnight) are attributed to today's
        ``morning`` pool rather than polluting today's ``evening`` golden pool.
        """
        counts = {"morning": 0, "afternoon": 0, "evening": 0}
        delivered = 0
        unresolved = 0
        for row in rows:
            raw_at = row["event_at"]
            try:
                event_dt = datetime.fromisoformat(raw_at)
                if event_dt.tzinfo is None:
                    event_dt = event_dt.replace(tzinfo=timezone.utc)
                else:
                    event_dt = event_dt.astimezone(timezone.utc)
            except (TypeError, ValueError):
                event_dt = now_utc
            wid = "morning" if event_dt < day_start_utc else window_id_for_hour(event_dt.astimezone(zone).hour)
            counts[wid] += 1
            if row["is_delivered"]:
                delivered += 1
            elif row["is_unresolved"]:
                unresolved += 1
        return counts, delivered, unresolved

    def _window_delivery_counts_for_keys(self, origin_keys, preferences, at, *, exclude_contact_id=""):
        """Unified round-deduplicated window bucketing for 1 or N linked account origin_keys."""
        keys = sorted({str(k) for k in origin_keys if k})
        if not keys:
            return {"morning": 0, "afternoon": 0, "evening": 0}, 0, 0
        timezone_name = preferences.values["quiet_timezone"]
        zone = safe_zoneinfo(timezone_name)
        now_utc = normalize_utc(at, field="contact budget time")
        day_start_utc = local_day_start(now_utc, timezone_name)
        cutoff = stamp(day_start_utc)
        unresolved_cutoff = stamp(now_utc - UNRESOLVED_LOOKBACK)
        earliest = min(cutoff, unresolved_cutoff)
        marks = ",".join("?" for _ in keys)
        direct_rows = self.runtime.read_all(
            f"""WITH recent_d AS (
                SELECT state, delivered_at, dispatched_at,
                       json_extract(request_json, '$.source_ref') AS source_ref
                FROM background_deliveries
                WHERE origin_key IN ({marks}) AND owner = 'proactive.contact'
                  AND state = 'delivered' AND delivered_at >= ?
                UNION ALL
                SELECT state, delivered_at, dispatched_at,
                       json_extract(request_json, '$.source_ref') AS source_ref
                FROM background_deliveries
                WHERE origin_key IN ({marks}) AND owner = 'proactive.contact'
                  AND state IN ('pending', 'dispatched', 'accepted', 'unknown')
            )
            SELECT
                {_ROUND_QUOTA_KEY_SQL} AS round_key,
                MIN(CASE
                    WHEN d.state = 'delivered' AND d.delivered_at >= ? THEN d.delivered_at
                    WHEN d.state IN ('dispatched', 'accepted', 'unknown')
                         AND COALESCE(d.dispatched_at, c.created_at) >= ?
                    THEN COALESCE(d.dispatched_at, c.created_at)
                    WHEN d.state = 'pending' AND c.created_at >= ? THEN c.created_at
                END) AS event_at,
                MAX(CASE WHEN d.state = 'delivered' AND d.delivered_at >= ? THEN 1 ELSE 0 END) AS is_delivered,
                MAX(CASE
                    WHEN (d.state = 'pending' AND c.created_at >= ?)
                      OR (d.state IN ('dispatched', 'accepted', 'unknown')
                          AND COALESCE(d.dispatched_at, c.created_at) >= ?)
                    THEN 1 ELSE 0 END) AS is_unresolved
            FROM recent_d d
            JOIN proactive_contacts c ON c.contact_id = d.source_ref
            WHERE c.origin_key IN ({marks}) AND c.contact_id != ?
              AND COALESCE(json_extract(c.record_json, '$.administrator_test'), 0) = 0
              AND (c.created_at >= ? OR d.delivered_at >= ? OR d.dispatched_at >= ?)
            GROUP BY round_key
            HAVING event_at IS NOT NULL""",
            (
                *keys, cutoff,
                *keys,
                cutoff, unresolved_cutoff, cutoff,
                cutoff,
                cutoff, unresolved_cutoff,
                *keys, exclude_contact_id,
                earliest, cutoff, unresolved_cutoff,
            ),
        )
        routed_rows = self.runtime.read_all(
            f"""SELECT
                    COALESCE(
                        NULLIF(json_extract(c.record_json, '$.burst_round_origin_id'), ''),
                        NULLIF(json_extract(c.record_json, '$.automatic_origin.burst_event.origin_contact_id'), ''),
                        json_extract(m.value, '$.logical_key')
                    ) AS round_key,
                    MIN(CASE
                        WHEN json_extract(m.value, '$.state') = 'delivered'
                             AND json_extract(m.value, '$.at') >= ? THEN json_extract(m.value, '$.at')
                        WHEN json_extract(m.value, '$.state') IN ('dispatching', 'accepted', 'unknown')
                             AND json_extract(m.value, '$.at') >= ? THEN json_extract(m.value, '$.at')
                    END) AS event_at,
                    MAX(CASE WHEN json_extract(m.value, '$.state') = 'delivered'
                             AND json_extract(m.value, '$.at') >= ? THEN 1 ELSE 0 END) AS is_delivered,
                    MAX(CASE WHEN json_extract(m.value, '$.state') IN ('dispatching', 'accepted', 'unknown')
                             AND json_extract(m.value, '$.at') >= ? THEN 1 ELSE 0 END) AS is_unresolved
               FROM runtime_metadata m
               LEFT JOIN proactive_contacts c
                 ON c.contact_id = json_extract(m.value, '$.logical_key')
               WHERE m.key >= 'account-link-delivery:' AND m.key < 'account-link-delivery;'
                 AND json_valid(m.value)
                 AND json_extract(m.value, '$.target_key') IN ({marks})
                 AND json_extract(m.value, '$.source_key') NOT IN ({marks})
                 AND json_extract(m.value, '$.at') >= ?
                 AND json_extract(m.value, '$.logical_key') != ?
                 AND COALESCE(json_extract(c.record_json, '$.administrator_test'), 0) = 0
               GROUP BY round_key
               HAVING event_at IS NOT NULL""",
            (
                cutoff, unresolved_cutoff, cutoff, unresolved_cutoff,
                *keys, *keys, earliest, exclude_contact_id,
            ),
        )
        # Deduplicate direct + routed rows by round_key (keeping earliest event_at)
        # so a burst round touching both direct and routed ledgers is never double-counted.
        merged_by_round: dict[str, dict] = {}
        for row in (*direct_rows, *routed_rows):
            rk = str(row["round_key"] or "").strip()
            if not rk:
                continue
            ev_at = str(row["event_at"] or "")
            is_del = bool(row["is_delivered"])
            is_unres = bool(row["is_unresolved"])
            prev = merged_by_round.get(rk)
            if prev is None:
                merged_by_round[rk] = {
                    "round_key": rk,
                    "event_at": ev_at,
                    "is_delivered": 1 if is_del else 0,
                    "is_unresolved": 1 if is_unres else 0,
                }
            else:
                if ev_at and (not prev["event_at"] or ev_at < prev["event_at"]):
                    prev["event_at"] = ev_at
                if is_del:
                    prev["is_delivered"] = 1
                if is_unres:
                    prev["is_unresolved"] = 1
        return self._bucket_window_rows(
            merged_by_round.values(), day_start_utc=day_start_utc, zone=zone, now_utc=now_utc,
        )

    def _session_window_delivery_counts(self, context, preferences, at, *, exclude_contact_id=""):
        """Bucket today's round-deduplicated deliveries into morning/afternoon/evening windows."""
        return self._window_delivery_counts_for_keys(
            (context.key,), preferences, at, exclude_contact_id=exclude_contact_id,
        )

    def reservoir_snapshot(self, context, preferences, at, *, exclude_contact_id="") -> ReservoirSnapshot:
        """Return the three-window budget reservoir snapshot for this local day."""
        counts, delivered, unresolved = self._session_window_delivery_counts(
            context, preferences, at, exclude_contact_id=exclude_contact_id,
        )
        enforced, passthrough_reason = reservoir_active_for(preferences)
        return evaluate_reservoir(
            preferences.values["max_contacts_24h"],
            counts,
            at=at,
            timezone_name=preferences.values["quiet_timezone"],
            delivered=delivered,
            unresolved=unresolved,
            enforced_override=enforced,
            passthrough_reason=passthrough_reason,
        )

    def group_reservoir_snapshot(self, contexts, preferences, at, *, exclude_contact_id="") -> ReservoirSnapshot:
        """Group-wide three-window reservoir snapshot across all linked account members."""
        origin_keys = [ctx.key for ctx in contexts if getattr(ctx, "key", None)]
        counts, delivered, unresolved = self._window_delivery_counts_for_keys(
            origin_keys, preferences, at, exclude_contact_id=exclude_contact_id,
        )
        enforced, passthrough_reason = reservoir_active_for(preferences)
        return evaluate_reservoir(
            preferences.values["max_contacts_24h"],
            counts,
            at=at,
            timezone_name=preferences.values["quiet_timezone"],
            delivered=delivered,
            unresolved=unresolved,
            enforced_override=enforced,
            passthrough_reason=passthrough_reason,
        )

    def reservoir_allows(self, context, preferences, at, *, exclude_contact_id="") -> tuple[bool, ReservoirSnapshot]:
        """Return ``(allowed, snapshot)`` for voluntary slots under the time-of-day reservoir."""
        snapshot = self.reservoir_snapshot(context, preferences, at, exclude_contact_id=exclude_contact_id)
        return snapshot.allowed, snapshot

    def group_reservoir_allows(self, contexts, preferences, at, *, exclude_contact_id="") -> tuple[bool, ReservoirSnapshot]:
        """Return ``(allowed, snapshot)`` across all linked account members."""
        snapshot = self.group_reservoir_snapshot(contexts, preferences, at, exclude_contact_id=exclude_contact_id)
        return snapshot.allowed, snapshot
