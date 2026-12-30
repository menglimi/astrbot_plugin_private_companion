"""Three-tier safe expression prereview classification and 7-day rollback audit log.

Pure domain module (zero AstrBot / host dependencies, zero static semantic wordlists):
- Tier A (``auto_adopt_trial``): corroborated human ``conversation_input`` surface habits
  passing ``is_low_risk_light_habit_for_auto_trial`` with ``is_persona_roleplay_echo=False``.
- Tier B (``auto_filter``): persona roleplay echoes, non-human/self sources, or duplicates.
- Tier C (``manual_review``): all remaining candidates requiring human judgement.
- ``PrereviewAuditLog`` records every auto-adopt, auto-filter, and batch decision with a
  7-day retention window so operators can roll back any recent batch or auto decision in
  one click inside a single SQLite transaction.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
import json
from typing import Any

from companion_v2.execution.models import digest, encode, stamp

from .clean_source import is_low_risk_light_habit_for_auto_trial


AUDIT_KEY_PREFIX = "expression.prereview_audit.v1:"
AUDIT_RETENTION_DAYS = 7
MAX_AUDIT_ENTRIES_PER_SCOPE = 200
PREREVIEW_MODES = ("manual", "batch_assisted", "safe_auto_trial")
DEFAULT_PREREVIEW_MODE = "manual"


@dataclass(frozen=True)
class PrereviewDecision:
    tier: str  # "A" | "B" | "C"
    action: str  # "auto_adopt_trial" | "auto_filter" | "manual_review"
    reason: str


def classify_candidate_tier(
    signal: Any,
    *,
    source_kind: str = "conversation_input",
    min_confidence: float = 0.82,
    is_duplicate: bool = False,
) -> PrereviewDecision:
    """Classify one candidate expression rule into Tier A / B / C with zero wordlists."""
    if source_kind != "conversation_input":
        return PrereviewDecision("B", "auto_filter", "non_human_source_blocked")
    if bool(getattr(signal, "is_persona_roleplay_echo", False)):
        return PrereviewDecision("B", "auto_filter", "persona_roleplay_echo")
    if is_duplicate:
        return PrereviewDecision("B", "auto_filter", "duplicate_expression")
    if is_low_risk_light_habit_for_auto_trial(signal, min_confidence=min_confidence):
        return PrereviewDecision("A", "auto_adopt_trial", "corroborated_low_risk_habit")
    return PrereviewDecision("C", "manual_review", "requires_human_review")


class PrereviewAuditLog:
    """Bounded 7-day audit ledger for expression prereview & batch decisions."""

    def __init__(self, runtime):
        self.runtime = runtime

    @staticmethod
    def key(owner_key: str, scope_key: str) -> str:
        return f"{AUDIT_KEY_PREFIX}{owner_key}:{scope_key}"

    @staticmethod
    def _parse_entries(raw: str | None) -> list[dict[str, Any]]:
        if not raw:
            return []
        try:
            parsed = json.loads(raw)
        except (TypeError, ValueError):
            return []
        if not isinstance(parsed, list):
            return []
        return [item for item in parsed if isinstance(item, dict) and isinstance(item.get("audit_id"), str)]

    @staticmethod
    def _prune(entries: list[dict[str, Any]], *, at: datetime, days: int = AUDIT_RETENTION_DAYS) -> list[dict[str, Any]]:
        cutoff = stamp(at - timedelta(days=max(1, int(days))))
        kept = [item for item in entries if str(item.get("created_at") or "") >= cutoff]
        if len(kept) > MAX_AUDIT_ENTRIES_PER_SCOPE:
            kept = kept[-MAX_AUDIT_ENTRIES_PER_SCOPE:]
        return kept

    def _read_scope(self, owner_key: str, scope_key: str, *, connection=None) -> list[dict[str, Any]]:
        k = self.key(owner_key, scope_key)
        if connection is not None:
            row = connection.execute("SELECT value FROM runtime_metadata WHERE key = ?", (k,)).fetchone()
        else:
            row = self.runtime.read_one("SELECT value FROM runtime_metadata WHERE key = ?", (k,))
        return self._parse_entries(row["value"] if row is not None else None)

    def _write_scope(self, owner_key: str, scope_key: str, entries: list[dict[str, Any]], *, connection=None) -> None:
        k = self.key(owner_key, scope_key)
        payload = encode(entries)
        if connection is not None:
            connection.execute(
                "INSERT INTO runtime_metadata(key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (k, payload),
            )
            return
        with self.runtime.transaction() as conn:
            conn.execute(
                "INSERT INTO runtime_metadata(key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (k, payload),
            )

    def record_many(
        self,
        owner_key: str,
        entries_by_scope: dict[str, list[dict[str, Any]]],
        *,
        at: datetime,
        connection=None,
    ) -> list[dict[str, Any]]:
        """Persist multiple audit entries with at most one read+write per affected scope."""
        created_at = stamp(at)
        expires_at = stamp(at + timedelta(days=AUDIT_RETENTION_DAYS))
        created: list[dict[str, Any]] = []
        for scope_key, items in entries_by_scope.items():
            if not items:
                continue
            entries = self._prune(self._read_scope(owner_key, scope_key, connection=connection), at=at)
            next_seq = max((int(e.get("seq") or 0) for e in entries), default=0)
            for item in items:
                next_seq += 1
                audit_id = "audit:" + digest([
                    owner_key, scope_key, item["signal_id"], item["previous_state"],
                    item["next_state"], item["actor"], created_at, next_seq,
                ])[:24]
                entry = {
                    "audit_id": audit_id,
                    "seq": next_seq,
                    "signal_id": str(item["signal_id"]),
                    "scope_key": str(scope_key),
                    "previous_state": str(item["previous_state"]),
                    "next_state": str(item["next_state"]),
                    "tier": str(item["tier"]),
                    "actor": str(item["actor"]),
                    "reason": str(item["reason"]),
                    "summary": str(item.get("summary") or "")[:160],
                    "created_at": created_at,
                    "expires_at": expires_at,
                    "rolled_back": False,
                    "rolled_back_at": None,
                    "rolled_back_by": None,
                }
                entries.append(entry)
                created.append(entry)
            entries = self._prune(entries, at=at)
            self._write_scope(owner_key, scope_key, entries, connection=connection)
        return created

    def record(
        self,
        owner_key: str,
        scope_key: str,
        *,
        signal_id: str,
        previous_state: str,
        next_state: str,
        tier: str,
        actor: str,
        reason: str,
        at: datetime,
        summary: str = "",
        connection=None,
    ) -> dict[str, Any]:
        return self.record_many(
            owner_key,
            {
                scope_key: [{
                    "signal_id": signal_id,
                    "previous_state": previous_state,
                    "next_state": next_state,
                    "tier": tier,
                    "actor": actor,
                    "reason": reason,
                    "summary": summary,
                }],
            },
            at=at,
            connection=connection,
        )[0]

    def list_recent(
        self,
        owner_key: str,
        scope_keys: tuple[str, ...] | list[str],
        *,
        at: datetime,
        days: int = AUDIT_RETENTION_DAYS,
        connection=None,
    ) -> list[dict[str, Any]]:
        cutoff = stamp(at - timedelta(days=max(1, min(int(days), AUDIT_RETENTION_DAYS))))
        combined: list[tuple[int, dict[str, Any]]] = []
        order_idx = 0
        for scope_key in scope_keys:
            for item in self._read_scope(owner_key, scope_key, connection=connection):
                if str(item.get("created_at") or "") >= cutoff:
                    combined.append((order_idx, item))
                    order_idx += 1
        combined.sort(
            key=lambda pair: (
                str(pair[1].get("created_at") or ""),
                int(pair[1].get("seq") or 0),
                pair[0],
                str(pair[1].get("audit_id") or ""),
            ),
            reverse=True,
        )
        return [item for _, item in combined]

    def mark_rolled_back(
        self,
        owner_key: str,
        scope_keys: tuple[str, ...] | list[str],
        audit_ids: set[str],
        *,
        at: datetime,
        actor: str,
        connection,
    ) -> list[dict[str, Any]]:
        updated: list[dict[str, Any]] = []
        rolled_at = stamp(at)
        for scope_key in scope_keys:
            entries = self._prune(self._read_scope(owner_key, scope_key, connection=connection), at=at)
            touched = False
            for item in entries:
                if item.get("audit_id") in audit_ids and not item.get("rolled_back"):
                    item["rolled_back"] = True
                    item["rolled_back_at"] = rolled_at
                    item["rolled_back_by"] = str(actor)
                    updated.append(dict(item))
                    touched = True
            if touched:
                self._write_scope(owner_key, scope_key, entries, connection=connection)
        return updated


__all__ = [
    "AUDIT_RETENTION_DAYS",
    "DEFAULT_PREREVIEW_MODE",
    "PREREVIEW_MODES",
    "PrereviewAuditLog",
    "PrereviewDecision",
    "classify_candidate_tier",
]
