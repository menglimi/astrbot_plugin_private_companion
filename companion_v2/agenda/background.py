"""Bounded reminder planning, resilient retry/catchup, and original-source validation."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
import json
import logging
from zoneinfo import ZoneInfo

from companion_v2.delivery.history import HistoricalText
from companion_v2.delivery.service import DeliveryRequest
from companion_v2.execution.models import TaskContext, TaskError, digest, encode, require, stamp
from companion_v2.execution.service import outcome
from companion_v2.foundation.refs import AudienceRef, ScopeKind, normalize_utc
from companion_v2.identity_policy.models import RoleBinding
from companion_v2.storage.runtime import table_exists

from .models import AgendaError, Frequency
from .recovery import (
    ATTEMPTS_TABLE,
    clear_retry_attempt,
    earliest_retry_wake,
    format_late_static_message,
    get_retry_attempt,
    record_dispatch_notice,
    record_retry_attempt,
    release_retry_hold_for_error,
)


logger = logging.getLogger(__name__)

OWNER = "agenda.reminder"
CURSOR_KEY = "agenda.background.cursor.v1"

RETRYABLE_DISPATCH_ERRORS = frozenset({
    "task_queue_full",
    "task_lane_full",
    "proactive_lane_busy",
    "host_account_offline",
    "host_connection_changed",
    "platform_circuit_open",
    "proactive_platform_cooldown",
    "delivery_temporarily_unavailable",
    "model_rate_limited",
    "model_timeout",
    "worker_error",
})

NON_CONTINUING_BLOCK_ERRORS = frozenset({
    "role_binding_changed",
    "role_binding_missing",
    "binding_rebound",
    "authorization_revoked",
    "authorization_missing",
    "authorization_denied",
    "permission_denied",
    "occurrence_superseded",
    "agenda_object_not_found",
    "reminder_private_route_required",
    "private_task_required",
    "group_action_unavailable",
    "task_context_mismatch",
    "scope_unresolved",
    "scope_installation_mismatch",
    "calendar_disabled",
    "calendar_source_revoked",
    "calendar_record_cancelled",
    "calendar_record_unavailable",
    "source_revoked",
})

_SILENT_BLOCK_NOTICE_ERRORS = frozenset({
    "occurrence_superseded",
    "agenda_object_not_found",
    "reminder_private_route_required",
    "preparation_unavailable",
})


@dataclass(frozen=True)
class AgendaDispatchPolicy:
    # Tier 1: on-time delivery window (default 5 minutes).
    lateness_seconds: int = 300
    # Tier 2: late catchup window (default 2 hours; 0 enforces strict on-time only).
    late_catchup_seconds: int = 7200
    scan_size: int = 16
    max_retry_attempts: int = 4
    retry_backoff_seconds: tuple[int, ...] = (15, 45, 120, 300)
    notice_ttl_seconds: int = 86400
    # Built-in night quiet guard (start_hour, end_hour) in the reminder's local timezone
    # applied only to Tier 2 late catchup of daytime reminders.
    late_catchup_quiet_hours: tuple[int, int] | None = (23, 7)

    def __post_init__(self):
        if type(self.lateness_seconds) is not int or not 1 <= self.lateness_seconds <= 3600:
            raise ValueError("reminder lateness must be between one second and one hour")
        if type(self.late_catchup_seconds) is not int or not 0 <= self.late_catchup_seconds <= 21600:
            raise ValueError("reminder late catchup window must be between zero and six hours")
        if type(self.scan_size) is not int or not 1 <= self.scan_size <= 32:
            raise ValueError("reminder scans must be bounded")
        if type(self.max_retry_attempts) is not int or not 1 <= self.max_retry_attempts <= 8:
            raise ValueError("reminder retry attempts must be between one and eight")
        if (not isinstance(self.retry_backoff_seconds, tuple) or not self.retry_backoff_seconds
                or any(type(v) is not int or not 1 <= v <= 3600 for v in self.retry_backoff_seconds)):
            raise ValueError("reminder retry backoff delays must be positive bounded integers")
        if type(self.notice_ttl_seconds) is not int or not 60 <= self.notice_ttl_seconds <= 604800:
            raise ValueError("reminder notice TTL must be between one minute and seven days")
        if self.late_catchup_quiet_hours is not None:
            if (not isinstance(self.late_catchup_quiet_hours, tuple)
                    or len(self.late_catchup_quiet_hours) != 2
                    or any(type(h) is not int or not 0 <= h <= 23 for h in self.late_catchup_quiet_hours)
                    or self.late_catchup_quiet_hours[0] == self.late_catchup_quiet_hours[1]):
                raise ValueError("late catchup quiet hours must be None or two distinct hours in 0..23")

    @property
    def effective_window_seconds(self) -> int:
        return max(self.lateness_seconds, self.late_catchup_seconds)


class AgendaBackground:
    def __init__(
        self,
        agenda,
        tasks,
        delivery,
        *,
        policy=AgendaDispatchPolicy(),
        calendar=None,
        reminder_voice=None,
        proactive_preferences=None,
    ):
        if agenda.runtime is not tasks.runtime or delivery.tasks is not tasks:
            raise ValueError("reminder planning must share the original runtime and task supervisor")
        self.agenda, self.tasks, self.delivery = agenda, tasks, delivery
        self.runtime, self.policy = agenda.runtime, policy
        self.calendar = calendar
        self.reminder_voice = reminder_voice
        self.proactive_preferences = proactive_preferences
        self._connection_available = None

    def bind_connection_gate(self, available):
        """Keep unstarted reminders pending while their account is offline."""
        self._connection_available = available

    def collect_speaker_arrival_reminders(
        self,
        *,
        target,
        speaker_id: str,
        observed_at: datetime,
        mark_triggered: bool = False,
    ):
        """Surface active speaker-arrival reminders when that exact verified speaker posts."""
        return self.agenda.match_speaker_arrival_reminders(
            target=target,
            speaker_id=speaker_id,
            observed_at=observed_at,
            mark_triggered=mark_triggered,
        )

    @staticmethod
    def _context(reminder, *, role_binding_revision=None):
        target = reminder.target
        if target.scope.kind is not ScopeKind.PRIVATE or not target.scope.is_resolved or reminder.requester.subject != target.owner:
            raise TaskError("reminder_private_route_required", "reminder needs its original recipient's complete private route")
        revision = reminder.role_binding_revision if role_binding_revision is None else role_binding_revision
        return TaskContext(reminder.requester, RoleBinding(target.scope, target.role, revision),
            AudienceRef(target.scope, (target.owner,)))

    def _resolve_context(self, reminder, now: datetime) -> TaskContext:
        """Build a TaskContext adopting continuous same-role revision increments safely."""
        target = reminder.target
        if target.scope.kind is not ScopeKind.PRIVATE or not target.scope.is_resolved or reminder.requester.subject != target.owner:
            raise TaskError("reminder_private_route_required", "reminder needs its original recipient's complete private route")
        binding = require(self.agenda.identity.resolve_role(target.scope, observed_at=now))
        if binding is None or binding.role != target.role:
            raise TaskError("role_binding_changed", "original reminder role is no longer bound")
        if binding.revision != reminder.role_binding_revision:
            if not self.agenda.identity.is_continuous_same_role(
                target.scope,
                target.role,
                since_revision=reminder.role_binding_revision,
                observed_at=now,
            ):
                raise TaskError("role_binding_changed", "original reminder role binding is no longer current")
        return self._context(reminder, role_binding_revision=binding.revision)

    @staticmethod
    def _resolve_static_delivery_text(reminder, preparation, request) -> str:
        if request.payload_hash == digest(preparation.message):
            return preparation.message
        if request.not_before > preparation.due_at:
            late_text = format_late_static_message(
                reminder, preparation.due_at, preparation.message, queued_at=request.not_before,
            )
            if request.payload_hash == digest(late_text):
                return late_text
        raise TaskError("reminder_preparation_changed", "delivery must retain its exact original reminder preparation")

    @outcome
    def delivery_text(self, request, at):
        with self.runtime.read_snapshot():
            preparation = require(self.agenda.validate_preparation(request.logical_key, observed_at=at))
            row = self.agenda.repository.occurrence(request.logical_key)
            reminder = self.agenda.repository.reminder(preparation.reminder_id)
            if self.calendar is not None:
                self.calendar.validate_reminder(request.context, reminder.reminder_id, at)
            requested_rev = request.context.role_binding.revision
            expected_context = self._context(reminder, role_binding_revision=requested_rev)
            continuous_role = (
                requested_rev == reminder.role_binding_revision
                or self.agenda.identity.is_continuous_same_role(
                    reminder.target.scope,
                    reminder.target.role,
                    since_revision=reminder.role_binding_revision,
                    observed_at=at,
                )
            )
            if (request.owner != OWNER or request.context != expected_context or not continuous_role
                    or request.source_ref != encode([row["occurrence_id"], row["revision"], digest(preparation)])):
                raise TaskError("reminder_preparation_changed", "delivery must retain its exact original reminder preparation")
            return self._resolve_static_delivery_text(reminder, preparation, request)

    def prefetch_history(self, requests, context, at):
        """Batch-load reminder occurrences and definitions for historical reads."""
        from companion_v2.sources.dependencies import active_validation_batch
        from .models import AgendaTarget, Reminder, Schedule
        from .repository import restore_identity

        batch = active_validation_batch(self.runtime, at)
        if batch is None or not batch.active or not requests:
            return
        occ_map = batch.extras.setdefault("agenda.occurrences", {})
        occ_loaded = batch.extras.setdefault("agenda.occurrences_loaded", set())
        missing_occ = tuple(dict.fromkeys(
            req.logical_key for req in requests
            if req.owner == OWNER and isinstance(req.logical_key, str) and req.logical_key not in occ_loaded
        ))
        loaded_occ = []
        if missing_occ:
            for start in range(0, len(missing_occ), 400):
                chunk = missing_occ[start:start + 400]
                marks = ",".join("?" for _ in chunk)
                for row in self.runtime.read_all(
                    f"SELECT * FROM agenda_occurrences WHERE occurrence_id IN ({marks})",
                    chunk,
                ):
                    occ_map[row["occurrence_id"]] = row
                    loaded_occ.append(row)
            occ_loaded.update(missing_occ)
        if not loaded_occ:
            return
        rem_map = batch.extras.setdefault("agenda.reminders", {})
        rem_loaded = batch.extras.setdefault("agenda.reminders_loaded", set())
        missing_rem = []
        for row in loaded_occ:
            if not row["prepared_json"]:
                continue
            try:
                prep = self.agenda._preparation(row["prepared_json"])
            except Exception:
                continue
            if prep.reminder_id not in rem_loaded:
                missing_rem.append(prep.reminder_id)
        if missing_rem:
            unique_rem = tuple(dict.fromkeys(missing_rem))
            for start in range(0, len(unique_rem), 400):
                chunk = unique_rem[start:start + 400]
                marks = ",".join("?" for _ in chunk)
                for row in self.runtime.read_all(
                    f"SELECT * FROM agenda_reminders WHERE reminder_id IN ({marks})",
                    chunk,
                ):
                    data = json.loads(row["record_json"])
                    rem_map[row["reminder_id"]] = Reminder(
                        row["reminder_id"], AgendaTarget.restore(json.loads(row["target_json"])),
                        row["revision"], row["state"], row["memo_id"], data["message"],
                        Schedule.restore(data["schedule"]), restore_identity(data["requester"]),
                        data["role_binding_revision"], data["authorization_action"], data["sequence"],
                    )
            rem_loaded.update(unique_rem)

    @outcome
    def history_text(self, request, at):
        """Read immutable sealed preparation for an already-delivered reminder.

        Completed, dismissed, or rescheduled reminders retain their sealed
        ``prepared_json`` snapshot while explicitly deleted memos erase it;
        live active/calendar state must never retroactively erase delivered history.
        """
        from companion_v2.sources.dependencies import active_validation_batch

        with self.runtime.read_snapshot():
            if request.owner != OWNER:
                raise TaskError("reminder_preparation_changed", "delivery must retain its original reminder owner")
            batch = active_validation_batch(self.runtime, at)
            if (batch is not None and batch.active
                    and request.logical_key in batch.extras.get("agenda.occurrences_loaded", ())):
                row = batch.extras.get("agenda.occurrences", {}).get(request.logical_key)
            else:
                row = self.agenda.repository.occurrence(request.logical_key)
            if row is None or not row["prepared_json"]:
                raise TaskError("reminder_preparation_unavailable", "original reminder preparation is unavailable")
            try:
                preparation = self.agenda._preparation(row["prepared_json"])
                source_parts = json.loads(request.source_ref)
            except (TypeError, ValueError, KeyError) as error:
                raise TaskError("reminder_preparation_changed", "original reminder preparation metadata is invalid") from error
            if (batch is not None and batch.active
                    and preparation.reminder_id in batch.extras.get("agenda.reminders_loaded", ())):
                reminder = batch.extras.get("agenda.reminders", {}).get(preparation.reminder_id)
            else:
                reminder = self.agenda.repository.reminder(preparation.reminder_id)
            if reminder is None:
                raise TaskError("reminder_preparation_changed", "delivery must retain its original reminder recipient")
            requested_rev = request.context.role_binding.revision
            expected_context = self._context(reminder, role_binding_revision=requested_rev)
            if request.context != expected_context or requested_rev < reminder.role_binding_revision:
                raise TaskError("reminder_preparation_changed", "delivery must retain its original reminder recipient")
            if (not isinstance(source_parts, list) or len(source_parts) != 3
                    or source_parts[0] != row["occurrence_id"]
                    or type(source_parts[1]) is not int
                    or not 1 <= source_parts[1] <= row["revision"]
                    or source_parts[2] != digest(preparation)):
                raise TaskError("reminder_preparation_changed", "delivery must retain its exact original reminder preparation")
            return HistoricalText(self._resolve_static_delivery_text(reminder, preparation, request))

    def _preferences_reader(self):
        if self.proactive_preferences is not None:
            return self.proactive_preferences
        contacts = getattr(self.reminder_voice, "contacts", None)
        return getattr(contacts, "preferences", None)

    def _is_quiet_instant(self, context: TaskContext, reminder, instant: datetime) -> bool:
        """True when ``instant`` falls inside user quiet hours, active role sleep, or built-in late-night hours."""
        instant_utc = normalize_utc(instant, field="quiet check instant")
        prefs_reader = self._preferences_reader()
        if prefs_reader is not None:
            try:
                pref_outcome = prefs_reader.read(context, observed_at=instant_utc)
                if pref_outcome.is_success:
                    values = pref_outcome.unwrap().values
                    if values.get("quiet_enabled"):
                        from companion_v2.proactive.configuration import local_time
                        local_t = instant_utc.astimezone(ZoneInfo(values["quiet_timezone"])).time()
                        start, end = local_time(values["quiet_start"]), local_time(values["quiet_end"])
                        if start == end or (start <= local_t < end if start < end else local_t >= start or local_t < end):
                            return True
            except Exception:
                pass

        try:
            from companion_v2.role_work.life import rest_gate
            settings = rest_gate.read_settings(self.runtime, context)
            if settings.enable_rest_reply_simulation:
                sleep = rest_gate.sleep_context(self.runtime, context, now=instant_utc, settings=settings)
            else:
                sleep = rest_gate.active_sleep_execution(self.runtime, context, now=instant_utc)
            if sleep.get("resting"):
                grace = rest_gate.awake_grace(rest_gate.document(self.runtime, context), now=instant_utc)
                grace_key = rest_gate.sleep_grace_key(sleep)
                if not (grace.get("active") and grace_key is not None and grace.get("sleep") == grace_key):
                    return True
        except Exception:
            pass

        quiet_hours = self.policy.late_catchup_quiet_hours
        if quiet_hours is not None:
            start_hour, end_hour = quiet_hours
            local_hour = instant_utc.astimezone(reminder.schedule.zone()).hour
            if start_hour < end_hour:
                if start_hour <= local_hour < end_hour:
                    return True
            elif local_hour >= start_hour or local_hour < end_hour:
                return True
        return False

    def _is_night_quiet_blocked(self, context: TaskContext, reminder, *, due_at: datetime, now: datetime) -> bool:
        """Prevent waking users at night with a late-catchup reminder originally scheduled for daytime."""
        return self._is_quiet_instant(context, reminder, now) and not self._is_quiet_instant(context, reminder, due_at)

    def _record(self, row, state, reason, *, delivery_id=None, next_sequence=None, now=None):
        observed = stamp(now or self.tasks.now())
        with self.runtime.transaction() as connection:
            clear_retry_attempt(self.runtime, row["occurrence_id"], connection=connection)
            connection.execute("""INSERT INTO agenda_dispatches
                (occurrence_id, occurrence_revision, state, delivery_id, reason, next_sequence, observed_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)""", (row["occurrence_id"], row["revision"], state,
                delivery_id, reason, next_sequence, observed))

    def _schedule_next_recurrence(self, row, reminder, cutoff: datetime, *, now: datetime) -> tuple[int | None, str | None]:
        try:
            next_sequence = reminder.schedule.first_at_or_after(cutoff, minimum=row["sequence"] + 1)
            if next_sequence is not None:
                self.agenda.repository.schedule(reminder, sequence=next_sequence, now=now)
            return next_sequence, None
        except AgendaError as error:
            if error.code not in ("schedule_needs_resolution", "schedule_out_of_range"):
                raise
            return None, error.code

    def _skip(self, row, reminder, memo, cutoff, *, reason="missed_deadline", now=None):
        now = now or self.tasks.now()
        next_sequence = None
        if memo is not None:
            if reason == "missed_deadline":
                reason = "missed_awaiting_memo_completion"
        else:
            next_sequence, schedule_error = self._schedule_next_recurrence(row, reminder, cutoff, now=now)
            if schedule_error is not None:
                reason = schedule_error
        self._record(row, "skipped", reason, next_sequence=next_sequence, now=now)
        due_at = datetime.fromisoformat(row["due_at"])
        late_seconds = max(0, int((now - due_at).total_seconds()))
        logger.warning(
            "V2 agenda reminder skipped occurrence=%s reminder=%s reason=%s late_seconds=%d next_sequence=%s",
            row["occurrence_id"][:16], row["reminder_id"][:32], reason, late_seconds, next_sequence,
        )
        notice_kind = "missed_quiet_hours" if reason == "missed_quiet_hours" else "missed_deadline"
        if reminder is not None:
            record_dispatch_notice(
                self.runtime,
                occurrence_id=row["occurrence_id"],
                reminder_id=reminder.reminder_id,
                target=reminder.target,
                kind=notice_kind,
                reason_code=reason,
                due_at=due_at,
                now=now,
                ttl_seconds=self.policy.notice_ttl_seconds,
            )

    def _record_blocked(self, row, reason: str, *, now: datetime | None = None, attempt_count: int = 1) -> None:
        now = now or self.tasks.now()
        reminder = self.agenda.repository.reminder(row["reminder_id"])
        due_at = datetime.fromisoformat(row["due_at"])
        next_sequence = None
        if (reminder is not None
                and reminder.state == "active"
                and reminder.revision == row["reminder_revision"]
                and reminder.memo_id is None
                and reminder.schedule.frequency is not Frequency.ONCE
                and reason not in NON_CONTINUING_BLOCK_ERRORS):
            catchup_cutoff = now - timedelta(seconds=self.policy.effective_window_seconds)
            lower = max(catchup_cutoff, due_at) + timedelta(microseconds=1)
            next_sequence, _ = self._schedule_next_recurrence(row, reminder, lower, now=now)
        self._record(row, "blocked", reason, next_sequence=next_sequence, now=now)
        late_seconds = max(0, int((now - due_at).total_seconds()))
        logger.warning(
            "V2 agenda reminder blocked occurrence=%s reminder=%s reason=%s attempt_count=%d late_seconds=%d next_sequence=%s",
            row["occurrence_id"][:16], row["reminder_id"][:32], reason, attempt_count, late_seconds, next_sequence,
        )
        if reminder is not None and reason not in _SILENT_BLOCK_NOTICE_ERRORS:
            record_dispatch_notice(
                self.runtime,
                occurrence_id=row["occurrence_id"],
                reminder_id=reminder.reminder_id,
                target=reminder.target,
                kind="blocked",
                reason_code=reason,
                due_at=due_at,
                now=now,
                ttl_seconds=self.policy.notice_ttl_seconds,
            )

    def _delivery_deadline(self, due_at: datetime, now: datetime) -> tuple[datetime, bool]:
        on_time_deadline = due_at + timedelta(seconds=self.policy.lateness_seconds)
        catchup_deadline = due_at + timedelta(seconds=self.policy.effective_window_seconds)
        if now < on_time_deadline:
            return on_time_deadline, False
        return min(now + timedelta(seconds=self.policy.lateness_seconds), catchup_deadline), True

    def _advance_one(self, identifier):
        now = self.tasks.now()
        try:
            row, reminder, memo = self.agenda._current_occurrence(identifier, now)
        except AgendaError as error:
            raise TaskError(error.code, str(error)) from error
        context = self._resolve_context(reminder, now)
        require(self.tasks.authorize_context(context, action="reminder.deliver", observed_at=now))
        due_at = datetime.fromisoformat(row["due_at"])
        effective_window = self.policy.effective_window_seconds
        catchup_cutoff = now - timedelta(seconds=effective_window)
        if due_at <= catchup_cutoff:
            # Strictly after the catchup deadline boundary, so a skipped period cannot be re-enqueued.
            self._skip(row, reminder, memo, catchup_cutoff + timedelta(microseconds=1), reason="missed_deadline", now=now)
            return
        deadline, is_late_catchup = self._delivery_deadline(due_at, now)
        if is_late_catchup and self._is_night_quiet_blocked(context, reminder, due_at=due_at, now=now):
            lower = max(catchup_cutoff, due_at) + timedelta(microseconds=1)
            self._skip(row, reminder, memo, lower, reason="missed_quiet_hours", now=now)
            return
        if self._connection_available is not None and not self._connection_available(context):
            return
        claim = require(self.agenda.accept_due(identifier, observed_at=now))
        prepared = require(self.agenda.prepare_local(claim, observed_at=now))
        row = self.agenda.repository.occurrence(identifier)
        late_minutes = (
            max(1, int(round((now - prepared.due_at).total_seconds() / 60.0)))
            if is_late_catchup else 0
        )
        if (self.reminder_voice is not None
                and self.reminder_voice.is_enabled(context, now)):
            if self.calendar is not None:
                self.calendar.validate_reminder(context, reminder.reminder_id, now)
            if self.reminder_voice.can_voice(context, now):
                clear_retry_attempt(self.runtime, identifier)
                self.reminder_voice.register_due(
                    context, row=row, reminder=reminder, prepared=prepared, at=now,
                    expires_at=deadline, late_minutes=late_minutes,
                )
                return
        text = (
            format_late_static_message(reminder, prepared.due_at, prepared.message, queued_at=now)
            if is_late_catchup else prepared.message
        )
        request = DeliveryRequest(
            OWNER, identifier, context,
            encode([identifier, row["revision"], digest(prepared)]),
            digest(text), now, deadline,
        )
        require(self.delivery.queue(request))
        self._record(
            row, "queued",
            "late_catchup_registered" if is_late_catchup else "task_registered",
            delivery_id=request.delivery_id,
            now=now,
        )

    def queue_static_fallback(self, identifier, *, at=None, allow_replace_failed_voice: bool = False) -> bool:
        """Queue legacy static delivery if persona voicing failed within the catchup window."""
        now = at or self.tasks.now()
        with self.runtime.transaction() as connection:
            existing_dispatch = connection.execute(
                "SELECT * FROM agenda_dispatches WHERE occurrence_id = ?", (identifier,)
            ).fetchone()
            replacing_voice = False
            if existing_dispatch is not None:
                if not allow_replace_failed_voice:
                    return False
                if existing_dispatch["state"] != "queued" or existing_dispatch["reason"] != "persona_voiced":
                    return False
                prior_delivery = (
                    connection.execute(
                        "SELECT state FROM background_deliveries WHERE delivery_id = ?",
                        (existing_dispatch["delivery_id"],),
                    ).fetchone()
                    if existing_dispatch["delivery_id"] else None
                )
                if prior_delivery is None or prior_delivery["state"] not in ("failed", "cancelled", "expired", "dead_letter"):
                    return False
                replacing_voice = True
            row = self.agenda.repository.occurrence(identifier)
            if row is None:
                return False
            prepared_outcome = self.agenda.validate_preparation(identifier, observed_at=now)
            if prepared_outcome.failure is not None:
                return False
            prepared = prepared_outcome.unwrap()
            reminder = self.agenda.repository.reminder(prepared.reminder_id)
            if reminder is None:
                return False
            try:
                context = self._resolve_context(reminder, now)
            except TaskError:
                return False
            if self.calendar is not None:
                try:
                    self.calendar.validate_reminder(context, reminder.reminder_id, now)
                except TaskError:
                    return False
            if not self.tasks.authorize_context(context, action="reminder.deliver", observed_at=now).is_success:
                return False
            catchup_deadline = prepared.due_at + timedelta(seconds=self.policy.effective_window_seconds)
            if now >= catchup_deadline:
                if not replacing_voice:
                    self._record_skipped_undispatched(row, reminder, reason="missed_deadline", now=now)
                return False
            deadline, is_late_catchup = self._delivery_deadline(prepared.due_at, now)
            if is_late_catchup and self._is_night_quiet_blocked(context, reminder, due_at=prepared.due_at, now=now):
                if not replacing_voice:
                    self._record_skipped_undispatched(row, reminder, reason="missed_quiet_hours", now=now)
                return False
            text = (
                format_late_static_message(reminder, prepared.due_at, prepared.message, queued_at=now)
                if is_late_catchup else prepared.message
            )
            request = DeliveryRequest(
                OWNER, identifier, context,
                encode([identifier, row["revision"], digest(prepared)]),
                digest(text), now, deadline,
            )
            require(self.delivery.queue(request))
            clear_retry_attempt(self.runtime, identifier, connection=connection)
            if replacing_voice:
                connection.execute(
                    """UPDATE agenda_dispatches
                       SET delivery_id = ?, reason = 'persona_voice_fallback', observed_at = ?
                       WHERE occurrence_id = ?""",
                    (request.delivery_id, stamp(now), identifier),
                )
            else:
                self._record(row, "queued", "persona_voice_fallback", delivery_id=request.delivery_id, now=now)
            return True

    def _record_skipped_undispatched(self, row, reminder, *, reason: str, now: datetime) -> None:
        due_at = datetime.fromisoformat(row["due_at"])
        next_sequence = None
        if (reminder is not None
                and reminder.state == "active"
                and reminder.revision == row["reminder_revision"]
                and reminder.memo_id is None
                and reminder.schedule.frequency is not Frequency.ONCE):
            catchup_cutoff = now - timedelta(seconds=self.policy.effective_window_seconds)
            lower = max(catchup_cutoff, due_at) + timedelta(microseconds=1)
            next_sequence, _ = self._schedule_next_recurrence(row, reminder, lower, now=now)
        self._record(row, "skipped", reason, next_sequence=next_sequence, now=now)
        late_seconds = max(0, int((now - due_at).total_seconds()))
        logger.warning(
            "V2 agenda reminder skipped occurrence=%s reminder=%s reason=%s late_seconds=%d next_sequence=%s",
            row["occurrence_id"][:16], row["reminder_id"][:32], reason, late_seconds, next_sequence,
        )
        if reminder is not None:
            notice_kind = "missed_quiet_hours" if reason == "missed_quiet_hours" else "missed_deadline"
            record_dispatch_notice(
                self.runtime,
                occurrence_id=row["occurrence_id"],
                reminder_id=reminder.reminder_id,
                target=reminder.target,
                kind=notice_kind,
                reason_code=reason,
                due_at=due_at,
                now=now,
                ttl_seconds=self.policy.notice_ttl_seconds,
            )

    def record_missed_deadline_if_undispatched(self, identifier, *, at=None, reason: str = "missed_deadline") -> None:
        """Record a skipped dispatch when a pending persona-voiced occurrence misses its deadline."""
        now = at or self.tasks.now()
        with self.runtime.transaction() as connection:
            if connection.execute(
                "SELECT 1 FROM agenda_dispatches WHERE occurrence_id = ?", (identifier,)
            ).fetchone() is not None:
                return
            row = self.agenda.repository.occurrence(identifier)
            if row is not None:
                reminder = self.agenda.repository.reminder(row["reminder_id"])
                self._record_skipped_undispatched(row, reminder, reason=reason, now=now)

    def record_blocked_if_undispatched(self, identifier, *, reason: str, at=None) -> None:
        """Record a terminal blocked dispatch when persona-voiced planning hits a non-user block."""
        now = at or self.tasks.now()
        with self.runtime.transaction() as connection:
            if connection.execute(
                "SELECT 1 FROM agenda_dispatches WHERE occurrence_id = ?", (identifier,)
            ).fetchone() is not None:
                return
            row = self.agenda.repository.occurrence(identifier)
            if row is not None:
                self._record_blocked(row, reason, now=now, attempt_count=1)

    def on_delivery_terminal_failure(self, request: DeliveryRequest, *, reason: str, at=None) -> None:
        """Log and persist a user-visible notice when a queued static reminder fails terminally."""
        if request.owner != OWNER:
            return
        now = normalize_utc(at or self.tasks.now(), field="delivery terminal failure time")
        occurrence_id = request.logical_key
        row = self.agenda.repository.occurrence(occurrence_id)
        if row is None:
            return
        reminder = self.agenda.repository.reminder(row["reminder_id"])
        if (reminder is None
                or reminder.state != "active"
                or reminder.revision != row["reminder_revision"]
                or reason in _SILENT_BLOCK_NOTICE_ERRORS):
            return
        if reminder.memo_id:
            memo = self.agenda.repository.memo(reminder.memo_id)
            if memo is None or memo.state != "active" or memo.sequence != row["sequence"]:
                return
        effective_reason = str(reason or "delivery_failed")
        due_at = datetime.fromisoformat(row["due_at"])
        with self.runtime.transaction() as connection:
            connection.execute(
                """UPDATE agenda_dispatches
                   SET reason = ?, observed_at = ?
                   WHERE occurrence_id = ? AND state = 'queued' AND delivery_id = ?""",
                (effective_reason, stamp(now), occurrence_id, request.delivery_id),
            )
            record_dispatch_notice(
                self.runtime,
                occurrence_id=occurrence_id,
                reminder_id=reminder.reminder_id,
                target=reminder.target,
                kind="delivery_failed",
                reason_code=effective_reason,
                due_at=due_at,
                now=now,
                ttl_seconds=self.policy.notice_ttl_seconds,
                connection=connection,
            )
        logger.warning(
            "V2 agenda reminder delivery failed occurrence=%s reminder=%s delivery=%s reason=%s",
            occurrence_id[:16], reminder.reminder_id[:32], request.delivery_id[:20], effective_reason,
        )

    def release_queue_pressure(self, *, at=None) -> int:
        """Immediately wake reminders waiting only on ``task_queue_full`` once capacity opens."""
        return release_retry_hold_for_error(self.runtime, "task_queue_full", now=at or self.tasks.now())

    def next_wake(self) -> datetime | None:
        """Earliest scheduled retry wakeup for transiently deferred reminders."""
        return earliest_retry_wake(self.runtime)

    @outcome
    def advance(self):
        """One persisted scan page. The cursor advances even past denied or full-queue rows."""
        with self.runtime.transaction() as connection:
            require(self.tasks.check_generation())
            now = self.tasks.now()
            now_stamp = stamp(now)
            saved = connection.execute("SELECT value FROM runtime_metadata WHERE key = ?", (CURSOR_KEY,)).fetchone()
            cursor = tuple(json.loads(saved["value"])) if saved else ("", "")
            followup_clause = (
                " AND NOT EXISTS (SELECT 1 FROM agenda_reminder_followups f WHERE f.occurrence_id = o.occurrence_id)"
                if self.reminder_voice is not None and table_exists(self.runtime, "agenda_reminder_followups")
                else ""
            )
            has_attempts = table_exists(self.runtime, ATTEMPTS_TABLE)
            retry_clause = (
                f" AND NOT EXISTS (SELECT 1 FROM {ATTEMPTS_TABLE} a WHERE a.occurrence_id = o.occurrence_id AND a.next_retry_at > ?)"
                if has_attempts else ""
            )
            params = [now_stamp, *cursor]
            if has_attempts:
                params.append(now_stamp)
            params.append(self.policy.scan_size + 1)
            rows = connection.execute(f"""SELECT o.* FROM agenda_occurrences o
                WHERE o.state IN ('scheduled', 'accepted', 'prepared') AND o.due_at <= ?
                AND (o.due_at, o.occurrence_id) > (?, ?)
                AND NOT EXISTS (SELECT 1 FROM agenda_dispatches d WHERE d.occurrence_id = o.occurrence_id)
                {followup_clause}
                {retry_clause}
                ORDER BY o.due_at, o.occurrence_id LIMIT ?""",
                tuple(params)).fetchall()
            page, more = rows[:self.policy.scan_size], len(rows) > self.policy.scan_size
            for row in page:
                try:
                    # Failed queue admission must also roll back preparation and recurrence advancement.
                    with self.runtime.transaction():
                        self._advance_one(row["occurrence_id"])
                except TaskError as error:
                    if error.code in ("supervisor_generation_conflict", "supervisor_fenced"):
                        raise
                    if error.code in RETRYABLE_DISPATCH_ERRORS:
                        due_at = datetime.fromisoformat(row["due_at"])
                        catchup_deadline = due_at + timedelta(seconds=self.policy.effective_window_seconds)
                        scheduled, attempt_count, next_retry_at = record_retry_attempt(
                            self.runtime,
                            row["occurrence_id"],
                            error_code=error.code,
                            now=now,
                            backoff_seconds=self.policy.retry_backoff_seconds,
                            max_attempts=self.policy.max_retry_attempts,
                            catchup_deadline=catchup_deadline,
                        )
                        if scheduled:
                            logger.warning(
                                "V2 agenda reminder transient failure retry scheduled occurrence=%s reminder=%s reason=%s attempt=%d next_retry_at=%s",
                                row["occurrence_id"][:16], row["reminder_id"][:32], error.code,
                                attempt_count, stamp(next_retry_at),
                            )
                        else:
                            self._record_blocked(row, error.code, now=now, attempt_count=attempt_count)
                    else:
                        self._record_blocked(row, error.code, now=now, attempt_count=1)
            next_cursor = (page[-1]["due_at"], page[-1]["occurrence_id"]) if more else ("", "")
            connection.execute("""INSERT INTO runtime_metadata VALUES (?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value""", (CURSOR_KEY, encode(next_cursor)))
            # A skip/preparation can create an eligible successor earlier in this same page.
            # It is considered on the next bounded poll, without a history-sized loop here.
            return more

    @outcome
    def observe(self, actor, *, target, occurrence_id, observed_at):
        """Authorized scheduling/dispatch accounting; no reminder body is included."""
        with self.runtime.read_snapshot():
            row = self.agenda.repository.occurrence(occurrence_id)
            if row is None:
                raise TaskError("agenda_object_not_found", "occurrence is unavailable")
            require(self.agenda.read_reminder(actor, target=target, reminder_id=row["reminder_id"], observed_at=observed_at))
            dispatch = self.runtime.read_one("SELECT * FROM agenda_dispatches WHERE occurrence_id = ?", (occurrence_id,))
            if dispatch is None:
                attempt = get_retry_attempt(self.runtime, occurrence_id)
                if attempt is not None:
                    return {
                        "occurrence_id": occurrence_id,
                        "scheduling": row["state"],
                        "delivery": "not_started",
                        "retrying": True,
                        "attempt_count": int(attempt["attempt_count"]),
                        "next_retry_at": attempt["next_retry_at"],
                        "reason": attempt["last_error_code"],
                    }
                return {"occurrence_id": occurrence_id, "scheduling": row["state"], "delivery": "not_started"}
            delivery = self.delivery._row(dispatch["delivery_id"]) if dispatch["delivery_id"] else None
            return {"occurrence_id": occurrence_id, "scheduling": dispatch["state"],
                "reason": delivery["reason"] or dispatch["reason"] if delivery else dispatch["reason"],
                "delivery": delivery["state"] if delivery else "not_started",
                "delivery_id": dispatch["delivery_id"], "next_sequence": dispatch["next_sequence"],
                "receipt_ref": delivery["receipt_ref"] if delivery else None}
