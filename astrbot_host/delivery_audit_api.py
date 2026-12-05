"""Read-only Delivery Audit Ledger over existing companion SQLite tables.

Queries ``conversation_native_turns``, ``conversation_native_sends``,
``background_deliveries``, and ``inbound_no_replies`` with ZERO new database
tables, projecting a unified chronological timeline with normalized status,
kind, scope, reason code, and latency metrics.
"""

from __future__ import annotations

import asyncio
from datetime import datetime
import json
import logging
from typing import Any

from astrbot.api.web import request
from companion_v2.execution.models import TaskError
from companion_v2.foundation.outcome import Outcome

from .management_identity import current_request_username, require_controller_management_operator


logger = logging.getLogger(__name__)

PREFIX = "/astrbot_plugin_private_companion/delivery-audit"
VALID_STATUSES = frozenset({"all", "sent", "skipped", "failed", "queued"})
VALID_KINDS = frozenset({"all", "inbound", "outbound", "proactive", "background"})
MAX_LIMIT = 500

# Bounded subquery query: cap recent turns first before LEFT JOINing sends so
# large production SQLite databases avoid full-table join + group scans.
_BOUNDED_NATIVE_TURNS_JOIN_SQL = """SELECT t.turn_id, t.context_key, t.observed_at, t.generation_state,
       t.phase_at, t.last_sent_at, t.scope_kind,
       COUNT(s.observation_id) AS send_count,
       MAX(s.sent_at) AS max_sent_at
FROM (
    SELECT rowid, turn_id, context_key, observed_at, generation_state,
           phase_at, last_sent_at, scope_kind
    FROM conversation_native_turns
    ORDER BY observed_at DESC, rowid DESC
    LIMIT ?
) t
LEFT JOIN conversation_native_sends s ON s.turn_id = t.turn_id
GROUP BY t.turn_id
ORDER BY t.observed_at DESC, t.rowid DESC"""


def _outcome_response(outcome):
    try:
        from .web_api import outcome_response
        return outcome_response(outcome)
    except ImportError:
        if outcome.is_success:
            return {"status": "ok", "data": outcome.value}
        return {"status": "error", "data": {"code": outcome.failure.code, "reason": outcome.failure.reason}}


def _parse_iso_ms(start_iso: str | None, end_iso: str | None) -> int | None:
    if not start_iso or not end_iso:
        return None
    try:
        start = datetime.fromisoformat(str(start_iso).replace("Z", "+00:00"))
        end = datetime.fromisoformat(str(end_iso).replace("Z", "+00:00"))
        delta_ms = int(round((end - start).total_seconds() * 1000))
        return max(0, delta_ms)
    except (ValueError, TypeError):
        return None


def _table_exists(runtime: Any, table_name: str) -> bool:
    try:
        row = runtime.read_one(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
            (table_name,),
        )
        return row is not None
    except Exception:
        return False


def _normalize_native_turn_status(generation_state: str, has_send: bool) -> tuple[str, str]:
    state = (generation_state or "").strip().lower()
    if state == "completed":
        if has_send:
            return "sent", "native_reply_sent"
        return "skipped", "completed_without_send"
    if state == "absorbed":
        return "skipped", "merged_into_newer_turn"
    if state == "failed":
        return "failed", "native_generation_failed"
    if state in ("prepared", "running"):
        return "queued", f"turn_{state}"
    return "queued", state or "unknown"


def _normalize_background_status(state: str, reason: str) -> tuple[str, str]:
    norm = (state or "").strip().lower()
    clean_reason = str(reason or "").strip()
    if norm in ("delivered", "accepted"):
        return "sent", clean_reason or norm
    if norm == "cancelled":
        return "skipped", clean_reason or "cancelled"
    if norm in ("failed", "unknown"):
        return "failed", clean_reason or norm
    if norm in ("pending", "dispatched"):
        return "queued", clean_reason or norm
    return "queued", clean_reason or norm or "unknown"


def _scope_kind_from_origin(origin_key: str, request_json: str = "") -> str:
    lowered = str(origin_key or "").lower()
    if ":group:" in lowered or "group" in lowered:
        return "group"
    if ":private:" in lowered or "private" in lowered:
        return "private"
    if request_json:
        try:
            doc = json.loads(request_json)
            if isinstance(doc, dict):
                scope = doc.get("scope") or doc.get("scope_kind")
                if isinstance(scope, dict):
                    kind = str(scope.get("kind") or "").lower()
                    if kind in ("private", "group", "system"):
                        return kind
                elif isinstance(scope, str) and scope.lower() in ("private", "group", "system"):
                    return scope.lower()
        except ValueError:
            pass
    return "private"


def query_delivery_audit(
    runtime: Any,
    *,
    scope: str = "all",
    kind: str = "all",
    status: str = "all",
    q: str = "",
    limit: int = 100,
    offset: int = 0,
) -> dict[str, Any]:
    """Build a unified, strictly read-only audit ledger from existing companion SQLite tables."""
    if runtime is None:
        return {
            "items": [],
            "total": 0,
            "offset": 0,
            "limit": limit,
            "scopes": [],
            "summary": {
                "total": 0,
                "sent": 0,
                "skipped": 0,
                "failed": 0,
                "queued": 0,
                "avg_latency_ms": None,
                "p95_latency_ms": None,
            },
        }

    records: list[dict[str, Any]] = []
    fetch_cap = min(max(limit + offset + 200, 400), 1500)

    # 1. Native conversation turns (+ optional send timestamp via pre-bounded subquery)
    if _table_exists(runtime, "conversation_native_turns"):
        has_sends_table = _table_exists(runtime, "conversation_native_sends")
        if has_sends_table:
            rows = runtime.read_all(_BOUNDED_NATIVE_TURNS_JOIN_SQL, (fetch_cap,))
        else:
            rows = runtime.read_all(
                """SELECT turn_id, context_key, observed_at, generation_state,
                          phase_at, last_sent_at, scope_kind,
                          0 AS send_count, NULL AS max_sent_at
                   FROM conversation_native_turns
                   ORDER BY observed_at DESC, rowid DESC
                   LIMIT ?""",
                (fetch_cap,),
            )
        for row in rows:
            sent_at = row["last_sent_at"] or row["max_sent_at"]
            has_send = bool(sent_at) or int(row["send_count"] or 0) > 0
            norm_status, reason_code = _normalize_native_turn_status(row["generation_state"], has_send)
            entry_kind = "outbound" if has_send else "inbound"
            end_ts = sent_at or row["phase_at"]
            latency_ms = _parse_iso_ms(row["observed_at"], end_ts)
            scope_kind = str(row["scope_kind"] or "").strip().lower() or _scope_kind_from_origin(row["context_key"])
            records.append({
                "id": f"turn:{row['turn_id']}",
                "source_table": "conversation_native_turns",
                "timestamp": str(sent_at or row["observed_at"] or ""),
                "started_at": str(row["observed_at"] or ""),
                "completed_at": str(end_ts or ""),
                "scope_kind": scope_kind,
                "scope_key": str(row["context_key"] or ""),
                "kind": entry_kind,
                "owner": "conversation.reply",
                "status": norm_status,
                "raw_state": str(row["generation_state"] or ""),
                "reason_code": reason_code,
                "latency_ms": latency_ms,
                "send_count": int(row["send_count"] or (1 if has_send else 0)),
            })

    # 2. Background & proactive deliveries
    if _table_exists(runtime, "background_deliveries"):
        rows = runtime.read_all(
            """SELECT delivery_id, owner, origin_key, request_json, state,
                      dispatched_at, delivered_at, reason, platform_ref, receipt_ref
               FROM background_deliveries
               ORDER BY COALESCE(delivered_at, dispatched_at, '') DESC, rowid DESC
               LIMIT ?""",
            (fetch_cap,),
        )
        for row in rows:
            owner = str(row["owner"] or "")
            entry_kind = "proactive" if owner.startswith("proactive") else "background"
            norm_status, reason_code = _normalize_background_status(row["state"], row["reason"])
            latency_ms = _parse_iso_ms(row["dispatched_at"], row["delivered_at"])
            scope_kind = _scope_kind_from_origin(row["origin_key"], row["request_json"])
            timestamp = str(row["delivered_at"] or row["dispatched_at"] or "")
            records.append({
                "id": f"delivery:{row['delivery_id']}",
                "source_table": "background_deliveries",
                "timestamp": timestamp,
                "started_at": str(row["dispatched_at"] or ""),
                "completed_at": str(row["delivered_at"] or ""),
                "scope_kind": scope_kind,
                "scope_key": str(row["origin_key"] or ""),
                "kind": entry_kind,
                "owner": owner,
                "status": norm_status,
                "raw_state": str(row["state"] or ""),
                "reason_code": reason_code,
                "latency_ms": latency_ms,
                "platform_ref": str(row["platform_ref"] or ""),
            })

    # 3. Suppressed / skipped inbound attempts
    if _table_exists(runtime, "inbound_no_replies"):
        rows = runtime.read_all(
            """SELECT event_ref, origin_key, channel, reason_code, observed_at, code
               FROM inbound_no_replies
               ORDER BY observed_at DESC, rowid DESC
               LIMIT ?""",
            (fetch_cap,),
        )
        for row in rows:
            channel = str(row["channel"] or "unknown").strip().lower()
            scope_kind = channel if channel in ("private", "group") else "unknown"
            reason_code = str(row["reason_code"] or row["code"] or "inbound_suppressed")
            is_failure = reason_code.endswith("_failed") or reason_code.endswith("_error")
            records.append({
                "id": f"inbound:{row['event_ref']}",
                "source_table": "inbound_no_replies",
                "timestamp": str(row["observed_at"] or ""),
                "started_at": str(row["observed_at"] or ""),
                "completed_at": str(row["observed_at"] or ""),
                "scope_kind": scope_kind,
                "scope_key": str(row["origin_key"] or ""),
                "kind": "inbound",
                "owner": "inbound.intake",
                "status": "failed" if is_failure else "skipped",
                "raw_state": "no_reply",
                "reason_code": reason_code,
                "latency_ms": 0,
            })

    # Sort newest first deterministically
    records.sort(key=lambda item: (item["timestamp"], item["id"]), reverse=True)

    # Available scope keys for UI filter dropdown
    scope_set = sorted({item["scope_key"] for item in records if item.get("scope_key")})

    # Apply filters
    scope_norm = (scope or "all").strip()
    kind_norm = (kind or "all").strip().lower()
    status_norm = (status or "all").strip().lower()
    needle = (q or "").strip().casefold()

    filtered = []
    for item in records:
        if scope_norm and scope_norm != "all":
            if scope_norm in ("private", "group", "system", "unknown"):
                if item["scope_kind"] != scope_norm:
                    continue
            elif item["scope_key"] != scope_norm:
                continue
        if kind_norm and kind_norm != "all" and item["kind"] != kind_norm:
            continue
        if status_norm and status_norm != "all" and item["status"] != status_norm:
            continue
        if needle:
            haystack = " ".join(
                (
                    item["id"],
                    item["owner"],
                    item["scope_key"],
                    item["reason_code"],
                    item["raw_state"],
                    item["kind"],
                )
            ).casefold()
            if needle not in haystack:
                continue
        filtered.append(item)

    counts = {"sent": 0, "skipped": 0, "failed": 0, "queued": 0}
    latencies: list[int] = []
    for item in filtered:
        st = item["status"]
        if st in counts:
            counts[st] += 1
        if isinstance(item.get("latency_ms"), int) and item["latency_ms"] >= 0:
            latencies.append(item["latency_ms"])

    avg_latency = int(round(sum(latencies) / len(latencies))) if latencies else None
    p95_latency = None
    if latencies:
        sorted_lat = sorted(latencies)
        p95_idx = min(len(sorted_lat) - 1, int(round(0.95 * (len(sorted_lat) - 1))))
        p95_latency = sorted_lat[p95_idx]

    bounded_limit = max(1, min(int(limit), MAX_LIMIT))
    bounded_offset = max(0, int(offset))
    page = filtered[bounded_offset: bounded_offset + bounded_limit]

    return {
        "items": page,
        "total": len(filtered),
        "offset": bounded_offset,
        "limit": bounded_limit,
        "scopes": scope_set[:100],
        "summary": {
            "total": len(filtered),
            **counts,
            "avg_latency_ms": avg_latency,
            "p95_latency_ms": p95_latency,
        },
    }


class DeliveryAuditWebAPI:
    """Authenticated read-only Dashboard API for the Delivery Audit Ledger."""

    def __init__(self, controller: Any) -> None:
        self.controller = controller

    def routes(self):
        return [
            (PREFIX, self.timeline, ["GET"], "Read unified delivery audit ledger"),
        ]

    def _require_operator_sync(self, username: Any) -> str:
        require_controller_management_operator(self.controller, username)
        if getattr(self.controller, "_terminated", False):
            raise TaskError("staging_host_terminated", "plugin is stopped")
        return str(username or "").strip()

    async def _require_operator(self) -> str:
        username = current_request_username(request)
        return await asyncio.to_thread(self._require_operator_sync, username)

    def _runtime(self):
        controller = self.controller
        if getattr(controller, "_terminated", False):
            raise TaskError("staging_host_terminated", "plugin is stopped")
        runtime = getattr(controller, "runtime", None)
        if runtime is None:
            session = getattr(controller, "session", None) or getattr(controller, "last_session", None)
            runtime = getattr(getattr(session, "application", None), "runtime", None)
        return runtime

    async def timeline(self):
        try:
            await self._require_operator()
            q = request.query
            scope = str(q.get("scope") or "all").strip()
            kind = str(q.get("kind") or "all").strip().lower()
            status = str(q.get("status") or "all").strip().lower()
            search = str(q.get("q") or "")
            limit = int(q.get("limit") or 100)
            offset = int(q.get("offset") or 0)
            if kind not in VALID_KINDS:
                raise ValueError("invalid kind filter")
            if status not in VALID_STATUSES:
                raise ValueError("invalid status filter")
            runtime = self._runtime()
            data = await asyncio.to_thread(
                query_delivery_audit,
                runtime,
                scope=scope,
                kind=kind,
                status=status,
                q=search,
                limit=limit,
                offset=offset,
            )
            return {"status": "ok", "data": data}
        except TaskError as error:
            return _outcome_response(Outcome.failed(error.code, str(error)))
        except (ValueError, TypeError):
            return _outcome_response(Outcome.failed("delivery_audit_request_invalid", "invalid delivery audit query"))
