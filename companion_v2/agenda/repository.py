"""Agenda rows share the V2 transaction and operation authority."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta
import json
import sqlite3

from companion_v2.storage.runtime import StorageRuntime, table_exists

from .models import (AgendaError, AgendaTarget, Memo, Reminder, Schedule, encode, fingerprint,
                     open_item_expiry, restore_identity, stamp)


OPEN_LOOP_FOLLOWUP_LEASE = timedelta(minutes=5)
OPEN_LOOP_DELIVERY_LEASE = timedelta(minutes=30)
_OPEN_LOOP_LEASE_PREFIX = "open-loop-followup-lease:"


def _open_loop_lease_key(memo_id: str) -> str:
    return _OPEN_LOOP_LEASE_PREFIX + str(memo_id)


class AgendaRepository:
    def __init__(self, runtime: StorageRuntime) -> None:
        self.runtime = runtime

    def memo(self, memo_id: str) -> Memo | None:
        row = self.runtime.read_one("SELECT * FROM agenda_memos WHERE memo_id = ?", (memo_id,))
        if row is None:
            return None
        data = json.loads(row["record_json"])
        created_at = datetime.fromisoformat(row["created_at"])
        purpose = data.get("purpose", "note")
        schedule = Schedule.restore(data.get("schedule"))
        expires_at = data.get("expires_at")
        if expires_at is not None:
            expires_at = datetime.fromisoformat(expires_at)
        elif purpose == "open_loop":
            expires_at = open_item_expiry(created_at, schedule, data.get("sequence", 0))
        activity = self.runtime.read_one("SELECT * FROM agenda_open_loop_activity WHERE memo_id = ?", (memo_id,))
        return Memo(memo_id, AgendaTarget.restore(json.loads(row["target_json"])), row["revision"], row["state"],
                    data["title"], data["body"], bool(row["pinned"]), schedule,
                    data["sequence"], data["completion_count"], restore_identity(data["creator"]),
                    data.get("content_revision", 1), purpose, expires_at, created_at,
                    datetime.fromisoformat(activity["last_context_at"]) if activity and activity["last_context_at"] else None,
                    datetime.fromisoformat(activity["last_followup_at"]) if activity and activity["last_followup_at"] else None,
                    activity["context_count"] if activity else 0,
                    activity["followup_count"] if activity else 0)

    def reminder(self, reminder_id: str) -> Reminder | None:
        row = self.runtime.read_one("SELECT * FROM agenda_reminders WHERE reminder_id = ?", (reminder_id,))
        if row is None:
            return None
        data = json.loads(row["record_json"])
        raw_speaker = data.get("trigger_on_speaker_id")
        speaker_id = str(raw_speaker).strip() if isinstance(raw_speaker, str) and raw_speaker.strip() else None
        return Reminder(reminder_id, AgendaTarget.restore(json.loads(row["target_json"])), row["revision"], row["state"],
                        row["memo_id"], data["message"], Schedule.restore(data["schedule"]),
                        restore_identity(data["requester"]), data["role_binding_revision"],
                        data["authorization_action"], data["sequence"],
                        trigger_on_speaker_id=speaker_id)

    def list_speaker_arrival_reminders(self, target_key: str, speaker_id: str) -> tuple[Reminder, ...]:
        """Return active reminders for ``target_key`` awaiting exact verified ``speaker_id``."""
        cleaned = str(speaker_id or "").strip()
        if not cleaned:
            return ()
        rows = self.runtime.read_all(
            """SELECT reminder_id FROM agenda_reminders
               WHERE target_key = ? AND state = 'active'
                 AND json_extract(record_json, '$.trigger_on_speaker_id') = ?
               ORDER BY created_at ASC, reminder_id ASC""",
            (target_key, cleaned),
        )
        found: list[Reminder] = []
        for row in rows:
            item = self.reminder(row["reminder_id"])
            if item is not None and item.state == "active" and item.trigger_on_speaker_id == cleaned:
                found.append(item)
        return tuple(found)

    def linked_reminder(self, memo_id: str) -> Reminder | None:
        row = self.runtime.read_one("SELECT reminder_id FROM agenda_reminders WHERE memo_id = ?", (memo_id,))
        return self.reminder(row["reminder_id"]) if row else None

    def claim_open_loop_context(
        self, memo_id: str, *, at: datetime, cooldown: timedelta, max_count: int, force: bool = False,
    ) -> bool:
        cutoff = stamp(at - cooldown)
        timestamp = stamp(at)
        with self.runtime.transaction() as connection:
            row = connection.execute("SELECT last_context_at, context_count FROM agenda_open_loop_activity WHERE memo_id = ?",
                                     (memo_id,)).fetchone()
            if row is not None and row["last_context_at"] == timestamp:
                return True
            if row is not None and row["context_count"] >= max_count:
                return False
            if (not force and row is not None and row["last_context_at"] is not None
                    and row["last_context_at"] > cutoff):
                return False
            connection.execute("""INSERT INTO agenda_open_loop_activity
                (memo_id, last_context_at, context_count, last_followup_at, followup_count, updated_at)
                VALUES (?, ?, 1, NULL, 0, ?)
                ON CONFLICT(memo_id) DO UPDATE SET last_context_at = excluded.last_context_at,
                    context_count = agenda_open_loop_activity.context_count + 1,
                    updated_at = excluded.updated_at""", (memo_id, timestamp, timestamp))
            return True

    def open_loop_followup_leased(self, memo_id: str, *, at: datetime) -> bool:
        row = self.runtime.read_one(
            "SELECT value FROM runtime_metadata WHERE key = ?",
            (_open_loop_lease_key(memo_id),),
        )
        return row is not None and isinstance(row["value"], str) and row["value"] > stamp(at)

    def claim_open_loop_followup(
        self,
        memo_id: str,
        *,
        at: datetime,
        lease: timedelta = OPEN_LOOP_FOLLOWUP_LEASE,
    ) -> bool:
        now_stamp = stamp(at)
        lease_until = stamp(at + lease)
        lease_key = _open_loop_lease_key(memo_id)
        with self.runtime.transaction() as connection:
            row = connection.execute(
                "SELECT followup_count FROM agenda_open_loop_activity WHERE memo_id = ?",
                (memo_id,),
            ).fetchone()
            if row is not None and row["followup_count"] > 0:
                return False
            existing = connection.execute(
                "SELECT value FROM runtime_metadata WHERE key = ?",
                (lease_key,),
            ).fetchone()
            if existing is not None and isinstance(existing["value"], str) and existing["value"] > now_stamp:
                return False
            connection.execute(
                "INSERT OR REPLACE INTO runtime_metadata (key, value) VALUES (?, ?)",
                (lease_key, lease_until),
            )
            return True

    def renew_open_loop_followup_lease(
        self,
        memo_id: str,
        *,
        at: datetime,
        lease: timedelta = OPEN_LOOP_DELIVERY_LEASE,
        connection=None,
    ) -> None:
        lease_key = _open_loop_lease_key(memo_id)
        lease_until = stamp(at + lease)
        if connection is not None:
            connection.execute(
                "INSERT OR REPLACE INTO runtime_metadata (key, value) VALUES (?, ?)",
                (lease_key, lease_until),
            )
            return
        with self.runtime.transaction() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO runtime_metadata (key, value) VALUES (?, ?)",
                (lease_key, lease_until),
            )

    def release_open_loop_followup(self, memo_id: str, *, connection=None) -> None:
        lease_key = _open_loop_lease_key(memo_id)
        if connection is not None:
            connection.execute("DELETE FROM runtime_metadata WHERE key = ?", (lease_key,))
            return
        with self.runtime.transaction() as conn:
            conn.execute("DELETE FROM runtime_metadata WHERE key = ?", (lease_key,))

    def record_open_loop_followup_delivery(self, memo_id: str, *, at: datetime) -> bool:
        """Finalize follow-up accounting only when the message actually reached the user.

        The scheduler takes a short lease while selecting a candidate so a crash,
        skip, or cancellation never burns ``followup_count``. Only a confirmed
        delivery marks ``followup_count = 1`` and opens the reply-review window.
        """
        timestamp = stamp(at)
        lease_key = _open_loop_lease_key(memo_id)
        with self.runtime.transaction() as connection:
            exists = connection.execute(
                "SELECT 1 FROM agenda_memos WHERE memo_id = ?",
                (memo_id,),
            ).fetchone()
            if exists is None:
                connection.execute("DELETE FROM runtime_metadata WHERE key = ?", (lease_key,))
                return False
            connection.execute(
                """INSERT INTO agenda_open_loop_activity
                    (memo_id, last_context_at, context_count, last_followup_at, followup_count, updated_at)
                   VALUES (?, NULL, 0, ?, 1, ?)
                   ON CONFLICT(memo_id) DO UPDATE SET
                       last_followup_at = excluded.last_followup_at,
                       followup_count = CASE
                           WHEN agenda_open_loop_activity.followup_count > 0
                               THEN agenda_open_loop_activity.followup_count
                           ELSE 1
                       END,
                       updated_at = excluded.updated_at""",
                (memo_id, timestamp, timestamp),
            )
            connection.execute("DELETE FROM runtime_metadata WHERE key = ?", (lease_key,))
            return True

    def claim_open_loop_review(self, memo_id: str, *, at: datetime) -> bool:
        """Record one model-facing review after a delivered follow-up.

        A review is not an ordinary open-item surfacing: it must not consume
        the three-context lifetime cap, but it still records ``last_context_at``
        so the same delivered follow-up is not injected into every later turn.
        """
        timestamp = stamp(at)
        with self.runtime.transaction() as connection:
            row = connection.execute(
                """SELECT last_context_at, last_followup_at, followup_count
                   FROM agenda_open_loop_activity WHERE memo_id = ?""", (memo_id,)).fetchone()
            if row is None or not row["last_followup_at"] or row["followup_count"] <= 0:
                return False
            if row["last_context_at"] == timestamp:
                return True
            if row["last_context_at"] is not None and row["last_context_at"] >= row["last_followup_at"]:
                return False
            connection.execute(
                """UPDATE agenda_open_loop_activity
                   SET last_context_at = ?, updated_at = ?
                   WHERE memo_id = ?""", (timestamp, timestamp, memo_id))
            return True
    def save_memo(self, memo: Memo, *, expected_revision: int, now: datetime) -> None:
        with self.runtime.transaction() as connection:
            if expected_revision == 0:
                connection.execute("INSERT INTO agenda_memos VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", (
                    memo.memo_id, memo.target.key, encode(memo.target), memo.revision, memo.state,
                    int(memo.pinned), encode(memo), stamp(now), stamp(now),
                ))
            else:
                result = connection.execute(
                    "UPDATE agenda_memos SET revision = ?, state = ?, pinned = ?, record_json = ?, updated_at = ? WHERE memo_id = ? AND revision = ?",
                    (memo.revision, memo.state, int(memo.pinned), encode(memo), stamp(now), memo.memo_id, expected_revision),
                )
                if result.rowcount != 1:
                    raise AgendaError("agenda_revision_conflict", "memo changed before commit")

    def save_reminder(self, reminder: Reminder, *, expected_revision: int, now: datetime) -> None:
        with self.runtime.transaction() as connection:
            if expected_revision == 0:
                connection.execute("INSERT INTO agenda_reminders VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", (
                    reminder.reminder_id, reminder.target.key, encode(reminder.target), reminder.memo_id,
                    reminder.revision, reminder.state, encode(reminder), stamp(now), stamp(now),
                ))
            else:
                result = connection.execute(
                    "UPDATE agenda_reminders SET revision = ?, state = ?, record_json = ?, updated_at = ? WHERE reminder_id = ? AND revision = ?",
                    (reminder.revision, reminder.state, encode(reminder), stamp(now), reminder.reminder_id, expected_revision),
                )
                if result.rowcount != 1:
                    raise AgendaError("agenda_revision_conflict", "reminder changed before commit")

    def schedule(self, reminder: Reminder, *, sequence: int, now: datetime) -> str | None:
        due = reminder.schedule.at(sequence)
        if due is None:
            return None
        occurrence_id = fingerprint([reminder.reminder_id, reminder.revision, sequence])
        with self.runtime.transaction() as connection:
            connection.execute(
                """INSERT INTO agenda_occurrences VALUES (?, ?, ?, ?, ?, 'scheduled', 1, NULL, NULL, ?)
                   ON CONFLICT(occurrence_id) DO NOTHING""",
                (occurrence_id, reminder.reminder_id, reminder.revision, sequence, stamp(due), stamp(now)),
            )
        return occurrence_id

    def replace_schedule(self, reminder: Reminder, *, previous_revision: int, now: datetime) -> None:
        with self.runtime.transaction() as connection:
            self.save_reminder(reminder, expected_revision=previous_revision, now=now)
            # Prepared data remains as historical evidence but no longer authorizes handoff.
            connection.execute(
                """UPDATE agenda_occurrences SET state = 'cancelled', revision = revision + 1, updated_at = ?
                   WHERE reminder_id = ? AND state != 'cancelled'""", (stamp(now), reminder.reminder_id),
            )
            if table_exists(self.runtime, "agenda_reminder_followups"):
                connection.execute(
                    """UPDATE agenda_reminder_followups
                       SET state = 'cancelled_by_user', next_followup_at = NULL, updated_at = ?
                       WHERE reminder_id = ? AND state IN ('pending_initial', 'active')""",
                    (stamp(now), reminder.reminder_id),
                )
            if table_exists(self.runtime, "agenda_dispatch_attempts"):
                connection.execute(
                    """DELETE FROM agenda_dispatch_attempts
                       WHERE occurrence_id IN (
                           SELECT occurrence_id FROM agenda_occurrences WHERE reminder_id = ?
                       )""",
                    (reminder.reminder_id,),
                )
            if reminder.state == "active":
                self.schedule(reminder, sequence=reminder.sequence, now=now)

    def sync_memo(self, memo: Memo, *, now: datetime) -> Reminder | None:
        reminder = self.linked_reminder(memo.memo_id)
        if reminder is None or reminder.state != "active":
            return reminder
        updated = replace(reminder, revision=reminder.revision + 1, sequence=memo.sequence,
                          schedule=memo.schedule or reminder.schedule,
                          state="active" if memo.state == "active" and memo.schedule is not None else "cancelled")
        self.replace_schedule(updated, previous_revision=reminder.revision, now=now)
        return updated

    def invalidate_memo_content(self, memo_id: str, *, now: datetime) -> None:
        """Rebuild the same unsubmitted preparation; editing prose does not create another appointment."""
        with self.runtime.transaction() as connection:
            connection.execute(
                """UPDATE agenda_occurrences SET state = 'scheduled', revision = revision + 1,
                   memo_revision = NULL, prepared_json = NULL, updated_at = ?
                   WHERE reminder_id IN (SELECT reminder_id FROM agenda_reminders WHERE memo_id = ? AND state = 'active')
                   AND state IN ('accepted', 'prepared')""", (stamp(now), memo_id),
            )

    def erase_memo_preparations(self, memo_id: str) -> None:
        with self.runtime.transaction() as connection:
            connection.execute(
                """UPDATE agenda_occurrences SET prepared_json = NULL
                   WHERE reminder_id IN (SELECT reminder_id FROM agenda_reminders WHERE memo_id = ?)""", (memo_id,),
            )

    def occurrence(self, occurrence_id: str) -> sqlite3.Row | None:
        return self.runtime.read_one("SELECT * FROM agenda_occurrences WHERE occurrence_id = ?", (occurrence_id,))
