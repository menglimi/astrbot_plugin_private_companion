"""Window-local contact allowances and projections of actual model usage."""

from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from companion_v2.delivery.history import UNRESOLVED_LOOKBACK
from companion_v2.execution.models import TaskError, stamp
from companion_v2.foundation.refs import normalize_utc
from companion_v2.model_gateway.models import RELEASE_RECEIPT_PREFIX


DIAGNOSTIC_TASK_PREFIX = "contact-diagnostic-task-"
_ACTIVE_TASK_STATES = "'created', 'admitted', 'running', 'retry_scheduled', 'cancelling'"
_COUNTED_DECISION_CALL_STATES = "'dispatched', 'generated', 'unknown', 'discarded'"


def local_day_start(at, timezone_name):
    zone = ZoneInfo(timezone_name)
    local = normalize_utc(at, field="contact budget time").astimezone(zone)
    return datetime.combine(local.date(), time.min, tzinfo=zone).astimezone(timezone.utc)


class ContactBudget:
    def __init__(self, runtime):
        self.runtime = runtime

    def _decision_usage(self, context, preferences, at, *, exclude_task_id=""):
        timezone_name = preferences.values["quiet_timezone"]
        local = normalize_utc(at, field="contact budget time").astimezone(ZoneInfo(timezone_name))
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

    def _session_delivery_counts(self, context, preferences, at, *, exclude_contact_id=""):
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
        direct = self.runtime.read_one(
            """WITH recent_d AS (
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
                    THEN c.contact_id END) AS occupied,
                COUNT(DISTINCT CASE
                    WHEN d.state = 'delivered' AND d.delivered_at >= ?
                    THEN c.contact_id END) AS delivered,
                COUNT(DISTINCT CASE
                    WHEN (d.state = 'pending' AND c.created_at >= ?)
                      OR (d.state IN ('dispatched', 'accepted', 'unknown')
                          AND COALESCE(d.dispatched_at, c.created_at) >= ?)
                    THEN c.contact_id END) AS unresolved
            FROM recent_d d
            JOIN proactive_contacts c ON c.contact_id = d.source_ref
            WHERE c.origin_key = ? AND c.contact_id != ?
                AND COALESCE(json_extract(c.record_json, '$.administrator_test'), 0) = 0
                AND (c.created_at >= ? OR d.delivered_at >= ? OR d.dispatched_at >= ?)""",
            (
                context.key, cutoff,
                context.key,
                cutoff, unresolved_cutoff, cutoff,
                cutoff,
                cutoff, unresolved_cutoff,
                context.key, exclude_contact_id,
                earliest, cutoff, unresolved_cutoff,
            ),
        )
        routed = self.runtime.read_one(
            """SELECT
                COUNT(DISTINCT CASE
                    WHEN (json_extract(value, '$.state') IN ('dispatching', 'accepted', 'unknown')
                          AND json_extract(value, '$.at') >= ?)
                      OR (json_extract(value, '$.state') = 'delivered'
                          AND json_extract(value, '$.at') >= ?)
                    THEN json_extract(value, '$.logical_key') END) AS occupied,
                COUNT(DISTINCT CASE
                    WHEN json_extract(value, '$.state') = 'delivered'
                         AND json_extract(value, '$.at') >= ?
                    THEN json_extract(value, '$.logical_key') END) AS delivered,
                COUNT(DISTINCT CASE
                    WHEN json_extract(value, '$.state') IN ('dispatching', 'accepted', 'unknown')
                         AND json_extract(value, '$.at') >= ?
                    THEN json_extract(value, '$.logical_key') END) AS unresolved
            FROM runtime_metadata
            WHERE key >= 'account-link-delivery:' AND key < 'account-link-delivery;'
                AND json_valid(value)
                AND json_extract(value, '$.target_key') = ?
                AND json_extract(value, '$.at') >= ?
                AND json_extract(value, '$.source_key') != ?
                AND json_extract(value, '$.logical_key') != ?
                AND NOT EXISTS (SELECT 1 FROM proactive_contacts c
                    WHERE c.contact_id = json_extract(runtime_metadata.value, '$.logical_key')
                    AND COALESCE(json_extract(c.record_json, '$.administrator_test'), 0) = 1)""",
            (
                unresolved_cutoff, cutoff,
                cutoff,
                unresolved_cutoff,
                context.key, earliest, context.key, exclude_contact_id,
            ),
        )
        return (
            int(direct["occupied"] or 0) + int(routed["occupied"] or 0),
            int(direct["delivered"] or 0) + int(routed["delivered"] or 0),
            int(direct["unresolved"] or 0) + int(routed["unresolved"] or 0),
        )

    def delivery_usage(self, context, preferences, at):
        """Separate today's delivered contacts from unresolved delivery reservations."""
        timezone_name = preferences.values["quiet_timezone"]
        occupied, delivered, unresolved = self._session_delivery_counts(context, preferences, at)
        limit = preferences.values["max_contacts_24h"]
        local_date = normalize_utc(at, field="contact budget time").astimezone(
            ZoneInfo(timezone_name)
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
        local_at = now_utc.astimezone(ZoneInfo(timezone_name))
        now = stamp(now_utc)
        day_start = stamp(local_day_start(now_utc, timezone_name))
        recent_start = stamp(now_utc - timedelta(hours=4))
        earliest = min(day_start, recent_start)
        row = self.runtime.read_one("""SELECT
                COUNT(DISTINCT CASE WHEN d.delivered_at >= ? THEN c.contact_id END) AS delivered_today,
                COUNT(DISTINCT CASE WHEN d.delivered_at >= ? THEN c.contact_id END) AS delivered_recently
            FROM proactive_contacts c
            JOIN background_deliveries d ON json_extract(d.request_json, '$.source_ref') = c.contact_id
            WHERE c.origin_key = ? AND d.owner = 'proactive.contact' AND d.state = 'delivered'
                AND d.delivered_at <= ?
                AND COALESCE(json_extract(c.record_json, '$.administrator_test'), 0) = 0
                AND d.delivered_at >= ?""",
            (day_start, recent_start, context.key, now, earliest))
        routed_row = self.runtime.read_one(
            """SELECT
                COUNT(DISTINCT CASE WHEN json_extract(value, '$.at') >= ?
                    THEN json_extract(value, '$.logical_key') END) AS delivered_today,
                COUNT(DISTINCT CASE WHEN json_extract(value, '$.at') >= ?
                    THEN json_extract(value, '$.logical_key') END) AS delivered_recently,
                MAX(json_extract(value, '$.at')) AS latest_at
            FROM runtime_metadata
            WHERE key >= 'account-link-delivery:' AND key < 'account-link-delivery;'
                AND json_valid(value)
                AND json_extract(value, '$.target_key') = ?
                AND json_extract(value, '$.at') >= ?
                AND json_extract(value, '$.at') <= ?
                AND json_extract(value, '$.source_key') != ?
                AND json_extract(value, '$.state') = 'delivered'
                AND NOT EXISTS (SELECT 1 FROM proactive_contacts c
                    WHERE c.contact_id = json_extract(runtime_metadata.value, '$.logical_key')
                    AND COALESCE(json_extract(c.record_json, '$.administrator_test'), 0) = 1)""",
            (day_start, recent_start, context.key, earliest, now, context.key),
        )
        latest = self.runtime.read_one("""SELECT d.delivered_at, json_extract(c.record_json, '$.purpose') AS purpose
            FROM proactive_contacts c
            JOIN background_deliveries d ON json_extract(d.request_json, '$.source_ref') = c.contact_id
            WHERE c.origin_key = ? AND d.owner = 'proactive.contact' AND d.state = 'delivered'
                AND d.delivered_at <= ?
                AND COALESCE(json_extract(c.record_json, '$.administrator_test'), 0) = 0
            ORDER BY d.delivered_at DESC LIMIT 1""", (context.key, now))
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
            WHERE c.origin_key = ? AND d.owner = 'proactive.contact' AND d.state = 'delivered'
                AND d.delivered_at >= ? AND d.delivered_at <= ?
                AND COALESCE(json_extract(c.record_json, '$.administrator_test'), 0) = 0
            ORDER BY d.delivered_at DESC LIMIT 6""", (context.key, day_start, now))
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
                    "date": normalize_utc(at, field="contact budget time").astimezone(ZoneInfo(timezone_name)).date().isoformat(),
                    "timezone": timezone_name}}

    def usage_summary(self, context, preferences, at):
        """Report model decisions, real model usage, and delivery quota independently."""
        timezone_name = preferences.values["quiet_timezone"]
        return {"period": "local_day",
                "date": normalize_utc(at, field="contact budget time").astimezone(ZoneInfo(timezone_name)).date().isoformat(),
                "timezone": timezone_name,
                "decisions": self.attempt_usage(context, preferences, at),
                "deliveries": self.delivery_usage(context, preferences, at),
                "model": self.model_usage(context, preferences, at)}

    def _group_delivery_counts(self, contexts, preferences, at, *, exclude_contact_id=""):
        """Group-wide daily delivery quota across all linked member origin_keys (deduplicated by contact_id)."""
        origin_keys = sorted({ctx.key for ctx in contexts if getattr(ctx, "key", None)})
        if not origin_keys:
            return 0, 0, 0
        if len(origin_keys) == 1:
            return self._session_delivery_counts(contexts[0], preferences, at, exclude_contact_id=exclude_contact_id)
        timezone_name = preferences.values["quiet_timezone"]
        now_utc = normalize_utc(at, field="contact budget time")
        cutoff = stamp(local_day_start(now_utc, timezone_name))
        unresolved_cutoff = stamp(now_utc - UNRESOLVED_LOOKBACK)
        earliest = min(cutoff, unresolved_cutoff)
        marks = ",".join("?" for _ in origin_keys)
        direct = self.runtime.read_one(
            f"""SELECT
                COUNT(DISTINCT CASE
                    WHEN (d.state = 'pending' AND c.created_at >= ?)
                      OR (d.state IN ('dispatched', 'accepted', 'unknown')
                          AND COALESCE(d.dispatched_at, c.created_at) >= ?)
                      OR (d.state = 'delivered' AND d.delivered_at >= ?)
                    THEN c.contact_id END) AS occupied,
                COUNT(DISTINCT CASE
                    WHEN d.state = 'delivered' AND d.delivered_at >= ?
                    THEN c.contact_id END) AS delivered,
                COUNT(DISTINCT CASE
                    WHEN (d.state = 'pending' AND c.created_at >= ?)
                      OR (d.state IN ('dispatched', 'accepted', 'unknown')
                          AND COALESCE(d.dispatched_at, c.created_at) >= ?)
                    THEN c.contact_id END) AS unresolved
            FROM proactive_contacts c
            JOIN background_deliveries d ON json_extract(d.request_json, '$.source_ref') = c.contact_id
            WHERE c.origin_key IN ({marks}) AND d.owner = 'proactive.contact' AND c.contact_id != ?
                AND COALESCE(json_extract(c.record_json, '$.administrator_test'), 0) = 0
                AND (c.created_at >= ? OR d.delivered_at >= ? OR d.dispatched_at >= ?)""",
            (
                cutoff, unresolved_cutoff, cutoff,
                cutoff,
                cutoff, unresolved_cutoff,
                *origin_keys, exclude_contact_id,
                earliest, cutoff, unresolved_cutoff,
            ),
        )
        # Also include any routed delivery whose source_key was outside this key list
        # (e.g. a sibling that was temporarily unresolvable) without double-counting
        # deliveries whose source_key is already in origin_keys.
        routed = self.runtime.read_one(
            f"""SELECT
                COUNT(DISTINCT CASE
                    WHEN (json_extract(value, '$.state') IN ('dispatching', 'accepted', 'unknown')
                          AND json_extract(value, '$.at') >= ?)
                      OR (json_extract(value, '$.state') = 'delivered'
                          AND json_extract(value, '$.at') >= ?)
                    THEN json_extract(value, '$.logical_key') END) AS occupied,
                COUNT(DISTINCT CASE
                    WHEN json_extract(value, '$.state') = 'delivered'
                         AND json_extract(value, '$.at') >= ?
                    THEN json_extract(value, '$.logical_key') END) AS delivered,
                COUNT(DISTINCT CASE
                    WHEN json_extract(value, '$.state') IN ('dispatching', 'accepted', 'unknown')
                         AND json_extract(value, '$.at') >= ?
                    THEN json_extract(value, '$.logical_key') END) AS unresolved
            FROM runtime_metadata
            WHERE key >= 'account-link-delivery:' AND key < 'account-link-delivery;'
                AND json_valid(value)
                AND json_extract(value, '$.target_key') IN ({marks})
                AND json_extract(value, '$.source_key') NOT IN ({marks})
                AND json_extract(value, '$.at') >= ?
                AND json_extract(value, '$.logical_key') != ?
                AND NOT EXISTS (SELECT 1 FROM proactive_contacts c
                    WHERE c.contact_id = json_extract(runtime_metadata.value, '$.logical_key')
                    AND COALESCE(json_extract(c.record_json, '$.administrator_test'), 0) = 1)""",
            (
                unresolved_cutoff, cutoff,
                cutoff,
                unresolved_cutoff,
                *origin_keys, *origin_keys, earliest, exclude_contact_id,
            ),
        )
        return (
            int(direct["occupied"] or 0) + int(routed["occupied"] or 0),
            int(direct["delivered"] or 0) + int(routed["delivered"] or 0),
            int(direct["unresolved"] or 0) + int(routed["unresolved"] or 0),
        )

    def group_contacts(self, contexts, preferences, at, *, exclude_contact_id=""):
        """Enforce the daily contact delivery allowance across an entire linked account group."""
        occupied, _, _ = self._group_delivery_counts(
            tuple(contexts), preferences, at, exclude_contact_id=exclude_contact_id,
        )
        if occupied >= preferences.values["max_contacts_24h"]:
            raise TaskError("contact_delivery_budget", "contact delivery allowance is exhausted")

    def contacts(self, context, preferences, at, *, exclude_contact_id=""):
        # Pending drafts reserve a place. Unresolved wire effects reserve a
        # place only within UNRESOLVED_LOOKBACK so historical stuck unknowns
        # cannot permanently consume future days' delivery allowance.
        occupied, _, _ = self._session_delivery_counts(
            context, preferences, at, exclude_contact_id=exclude_contact_id,
        )
        if occupied >= preferences.values["max_contacts_24h"]:
            raise TaskError("contact_delivery_budget", "contact delivery allowance is exhausted")
