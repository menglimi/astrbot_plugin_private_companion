"""Natural persona-voiced reminder delivery and bounded unreplied follow-ups."""

from __future__ import annotations

from datetime import datetime, timedelta
import json
import logging
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from companion_v2.agenda.models import AgendaError
from companion_v2.agenda.recovery import record_dispatch_notice
from companion_v2.conversation.native_turns import foreground_busy, private_window_input_after
from companion_v2.execution.models import TaskContext, TaskError, digest, encode, require, stamp
from companion_v2.foundation.refs import ScopeKind, SourceRef, VersionRef, normalize_utc
from companion_v2.sources.governance import bind
from companion_v2.sources.models import SourceRecord
from companion_v2.storage.runtime import table_exists

from .configuration import GROUP, read_reminder_voice_settings
from .contact_models import ContactIntent
from .models import EvidenceSnapshot, Opportunity, Thought, ThoughtKind


logger = logging.getLogger(__name__)

SOURCE_OWNER = "proactive.reminder"
FOLLOWUP_TABLE = "agenda_reminder_followups"
MAX_FOLLOWUP_WINDOW = timedelta(hours=4)
FOLLOWUP_WINDOW_PADDING = timedelta(minutes=30)
FOLLOWUP_OPPORTUNITY_TTL = timedelta(minutes=3)
TRANSIENT_RETRY_LIMIT = 2
TRANSIENT_RETRY_DELAY = timedelta(seconds=5)
MODEL_TRANSIENT_RETRY_LIMIT = 1
MODEL_TRANSIENT_RETRY_DELAY = timedelta(seconds=10)
MODEL_TRANSIENT_RETRY_ERRORS = frozenset({
    "model_rate_limited",
    "model_timeout",
    "worker_error",
    "provider_timeout",
    "provider_error",
    "rate_limited",
    "contact_schedule_failed",
    "proactive_platform_cooldown",
    "host_account_offline",
})
VALID_STATES = (
    "pending_initial",
    "active",
    "cancelled_by_reply",
    "cancelled_by_user",
    "completed",
    "expired",
)

_SCHEMA_STATEMENTS = (
    f"""CREATE TABLE IF NOT EXISTS {FOLLOWUP_TABLE} (
        occurrence_id TEXT PRIMARY KEY NOT NULL,
        reminder_id TEXT NOT NULL,
        reminder_revision INTEGER NOT NULL CHECK(reminder_revision > 0),
        occurrence_revision INTEGER NOT NULL DEFAULT 1 CHECK(occurrence_revision > 0),
        origin_key TEXT NOT NULL,
        scope_key TEXT NOT NULL,
        context_json TEXT NOT NULL,
        target_json TEXT NOT NULL,
        reason_text TEXT NOT NULL,
        due_at TEXT NOT NULL,
        last_reminded_at TEXT NOT NULL,
        followup_sent_count INTEGER NOT NULL DEFAULT 0 CHECK(followup_sent_count >= 0),
        max_followups INTEGER NOT NULL DEFAULT 0 CHECK(max_followups >= 0),
        interval_minutes INTEGER NOT NULL DEFAULT 10 CHECK(interval_minutes >= 1),
        retry_count INTEGER NOT NULL DEFAULT 0 CHECK(retry_count >= 0),
        next_followup_at TEXT,
        expires_at TEXT NOT NULL,
        state TEXT NOT NULL CHECK(state IN (
            'pending_initial', 'active', 'cancelled_by_reply',
            'cancelled_by_user', 'completed', 'expired'
        )),
        last_contact_id TEXT,
        last_delivery_id TEXT,
        updated_at TEXT NOT NULL
    )""",
    f"CREATE INDEX IF NOT EXISTS {FOLLOWUP_TABLE}_due_idx ON {FOLLOWUP_TABLE}(state, next_followup_at, occurrence_id)",
    f"CREATE INDEX IF NOT EXISTS {FOLLOWUP_TABLE}_reminder_idx ON {FOLLOWUP_TABLE}(reminder_id, state)",
    f"CREATE INDEX IF NOT EXISTS {FOLLOWUP_TABLE}_scope_idx ON {FOLLOWUP_TABLE}(scope_key, state)",
)


def ensure_reminder_followup_schema(runtime) -> None:
    """Create the lightweight follow-up state table on demand without destructive migration."""
    if table_exists(runtime, FOLLOWUP_TABLE):
        return
    with runtime.transaction() as connection:
        for statement in _SCHEMA_STATEMENTS:
            connection.execute(statement)


def followup_expiry(delivered_at: datetime, *, max_followups: int, interval_minutes: int) -> datetime:
    """Bounded follow-up expiry window so stale offline reminders never fire hours later."""
    delivered_at = normalize_utc(delivered_at, field="reminder delivered time")
    window = min(
        MAX_FOLLOWUP_WINDOW,
        timedelta(minutes=(max(0, int(max_followups)) + 1) * max(1, int(interval_minutes)))
        + FOLLOWUP_WINDOW_PADDING,
    )
    return delivered_at + window


def reminder_voice_marker(origin) -> dict | None:
    """Return the validated reminder voice marker from an automatic contact origin, if present."""
    if not isinstance(origin, dict):
        return None
    marker = origin.get("reminder_voice_event")
    if isinstance(marker, dict) and marker.get("kind") in ("reminder_due", "reminder_followup"):
        return marker
    return None


def _single_scope_user_reply_after(runtime, context: TaskContext, since_at: datetime, since_stamp: str) -> bool:
    if private_window_input_after(runtime, context.scope, since_at):
        return True
    row = runtime.read_one(
        """SELECT 1 FROM conversation_inputs i
           JOIN conversation_batches b USING(batch_id)
           WHERE b.origin_key = ? AND i.withdrawn = 0
             AND json_extract(i.event_json, '$.received_at') > ?
           LIMIT 1""",
        (context.key, since_stamp),
    )
    if row is not None:
        return True
    if table_exists(runtime, "conversation_native_observations"):
        native_obs = runtime.read_one(
            """SELECT 1 FROM conversation_native_observations
               WHERE context_key = ? AND kind = 'input'
                 AND delivery_state = 'input_observed'
                 AND observed_at > ?
               LIMIT 1""",
            (context.key, since_stamp),
        )
        if native_obs is not None:
            return True
    if table_exists(runtime, "conversation_native_turns"):
        native_turn = runtime.read_one(
            """SELECT 1 FROM conversation_native_turns
               WHERE context_key = ? AND scope_kind = 'private'
                 AND generation_state != 'absorbed'
                 AND observed_at > ?
               LIMIT 1""",
            (context.key, since_stamp),
        )
        if native_turn is not None:
            return True
    return False


def has_user_reply_after(
    runtime,
    context: TaskContext,
    since_at: datetime,
    *,
    peers=None,
    preferences=None,
    coordinator=None,
    known_contexts=(),
) -> bool:
    """True when any human message arrived in this private scope (or configured peer) strictly after ``since_at``."""
    since_at = normalize_utc(since_at, field="reminder reply cutoff")
    since_stamp = stamp(since_at)
    if _single_scope_user_reply_after(runtime, context, since_at, since_stamp):
        return True
    if peers is None:
        try:
            from .linked_group import LinkedProactiveCoordinator

            coord = coordinator if coordinator is not None else LinkedProactiveCoordinator(runtime)
            peers = coord.suppression_peers(
                context,
                preferences=preferences,
                known_contexts=known_contexts,
            )
        except Exception:
            peers = ()
    for peer in peers:
        if peer is None or getattr(peer, "key", None) == context.key:
            continue
        if _single_scope_user_reply_after(runtime, peer, since_at, since_stamp):
            return True
    return False


def cancel_active_followups_for_scope(runtime, scope, *, at: datetime, connection=None) -> int:
    """Immediately cancel active follow-ups for a private scope when the user replies."""
    if scope is None or scope.kind is not ScopeKind.PRIVATE or not table_exists(runtime, FOLLOWUP_TABLE):
        return 0
    at_stamp = stamp(normalize_utc(at, field="reply timestamp"))
    sql = f"""UPDATE {FOLLOWUP_TABLE}
              SET state = 'cancelled_by_reply', next_followup_at = NULL, updated_at = ?
              WHERE scope_key = ? AND state = 'active' AND last_reminded_at < ?"""
    params = (at_stamp, scope.key, at_stamp)
    if connection is not None:
        return connection.execute(sql, params).rowcount
    with runtime.transaction() as tx:
        return tx.execute(sql, params).rowcount


def cancel_followups_for_reminder(runtime, reminder_id: str, *, at: datetime, connection=None) -> int:
    """Immediately cancel pending/active follow-ups when a reminder is cancelled or rescheduled."""
    if not reminder_id or not table_exists(runtime, FOLLOWUP_TABLE):
        return 0
    at_stamp = stamp(normalize_utc(at, field="cancel timestamp"))
    sql = f"""UPDATE {FOLLOWUP_TABLE}
              SET state = 'cancelled_by_user', next_followup_at = NULL, updated_at = ?
              WHERE reminder_id = ? AND state IN ('pending_initial', 'active')"""
    params = (at_stamp, reminder_id)
    if connection is not None:
        return connection.execute(sql, params).rowcount
    with runtime.transaction() as tx:
        return tx.execute(sql, params).rowcount


def _zone_for(reminder) -> tuple[ZoneInfo, str]:
    tz_name = getattr(getattr(reminder, "schedule", None), "timezone_name", "") or "Asia/Shanghai"
    try:
        return ZoneInfo(tz_name), tz_name
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("UTC"), "UTC"


class ReminderVoiceEvents:
    """Bridge due agenda reminders into native proactive persona delivery + follow-up nudges."""

    def __init__(self, contacts, agenda, agenda_background, *, on_pending=None):
        if contacts.runtime is not agenda.runtime or agenda_background.runtime is not contacts.runtime:
            raise ValueError("reminder voice events must share the original runtime")
        self.contacts = contacts
        self.agenda = agenda
        self.agenda_background = agenda_background
        self.runtime = contacts.runtime
        self.tasks = agenda_background.tasks
        self._on_pending = on_pending
        self.guard = bind(self.runtime, SOURCE_OWNER, self._validate_source)

    def close(self):
        self.guard.close()

    def settings_for(self, context: TaskContext, at: datetime) -> dict:
        return read_reminder_voice_settings(self.contacts.configuration, context, at)

    def is_enabled(self, context: TaskContext, at: datetime) -> bool:
        return bool(self.settings_for(context, at)["reminder_persona_voice_enabled"])

    @staticmethod
    def _resolve_persona_origin(schedule, context: TaskContext, at: datetime):
        """Resolve role_instruction and base origin from the latest private conversation or bound role."""
        if schedule is None:
            return None, None, ()
        latest = schedule.latest_conversation(context)
        if latest is not None:
            keys = latest.keys() if hasattr(latest, "keys") else ()
            batch_id = latest["batch_id"] if "batch_id" in keys else latest.get("turn_id")
            if isinstance(batch_id, str) and batch_id:
                try:
                    origin, batch, event = schedule._origin(context, batch_id, at)
                    instruction = batch["role_instruction"]
                    if isinstance(instruction, str) and instruction.strip():
                        return instruction, origin, (event.source,)
                except (TaskError, KeyError, TypeError, ValueError):
                    pass
        try:
            instruction, _ = schedule.bound_role(context, at)
            if isinstance(instruction, str) and instruction.strip():
                return instruction, {"bound_role": context.key, "role_hash": digest(instruction)}, ()
        except (TaskError, KeyError, TypeError, ValueError):
            pass
        return None, None, ()

    def can_voice(self, context: TaskContext, at: datetime, *, schedule=None) -> bool:
        if context.scope.kind is not ScopeKind.PRIVATE or not context.scope.is_resolved:
            return False
        from .service import CONTACT_KIND

        if self.contacts.gateway is None or CONTACT_KIND not in self.contacts.gateway.router.profiles:
            return False
        if not self.tasks.authorize_context(context, action="reminder.deliver", observed_at=at).is_success:
            return False
        if not self.tasks.authorize_context(context, action=GROUP, observed_at=at).is_success:
            return False
        active_schedule = schedule if schedule is not None else self.contacts.schedule
        instruction, _, _ = self._resolve_persona_origin(active_schedule, context, at)
        return instruction is not None

    def register_due(
        self,
        context: TaskContext,
        *,
        row,
        reminder,
        prepared,
        at: datetime,
        expires_at: datetime | None = None,
        late_minutes: int = 0,
    ) -> bool:
        """Persist a due prepared occurrence for persona-voiced delivery on the existing loop."""
        ensure_reminder_followup_schema(self.runtime)
        settings = self.settings_for(context, at)
        max_followups = (
            settings["reminder_followup_max_count"]
            if settings["reminder_followup_enabled"]
            else 0
        )
        interval_minutes = settings["reminder_followup_interval_minutes"]
        if expires_at is not None:
            initial_expires = normalize_utc(expires_at, field="reminder initial expiry")
        else:
            initial_expires = prepared.due_at + timedelta(seconds=self.agenda_background.policy.effective_window_seconds)
        at_stamp = stamp(at)
        with self.runtime.transaction() as connection:
            inserted = connection.execute(
                f"""INSERT INTO {FOLLOWUP_TABLE} (
                    occurrence_id, reminder_id, reminder_revision, occurrence_revision,
                    origin_key, scope_key, context_json, target_json, reason_text,
                    due_at, last_reminded_at, followup_sent_count, max_followups,
                    interval_minutes, retry_count, next_followup_at, expires_at,
                    state, last_contact_id, last_delivery_id, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, 0, ?, ?, 'pending_initial', NULL, NULL, ?)
                ON CONFLICT(occurrence_id) DO NOTHING""",
                (
                    prepared.occurrence_id,
                    prepared.reminder_id,
                    prepared.reminder_revision,
                    row["revision"],
                    context.key,
                    context.scope.key,
                    encode(context),
                    encode(reminder.target),
                    prepared.message,
                    stamp(prepared.due_at),
                    at_stamp,
                    max_followups,
                    interval_minutes,
                    at_stamp,
                    stamp(initial_expires),
                    at_stamp,
                ),
            ).rowcount
        if inserted and callable(self._on_pending):
            self._on_pending()
        return True

    def row(self, occurrence_id: str):
        if not table_exists(self.runtime, FOLLOWUP_TABLE):
            return None
        return self.runtime.read_one(
            f"SELECT * FROM {FOLLOWUP_TABLE} WHERE occurrence_id = ?",
            (occurrence_id,),
        )

    def due_rows(self, at: datetime, *, limit: int = 8):
        if not table_exists(self.runtime, FOLLOWUP_TABLE) or limit <= 0:
            return ()
        return tuple(
            self.runtime.read_all(
                f"""SELECT * FROM {FOLLOWUP_TABLE}
                    WHERE state IN ('pending_initial', 'active')
                      AND next_followup_at IS NOT NULL
                      AND next_followup_at <= ?
                    ORDER BY CASE state WHEN 'pending_initial' THEN 0 ELSE 1 END,
                             next_followup_at, occurrence_id
                    LIMIT ?""",
                (stamp(at), limit),
            )
        )

    def _set_terminal_state(self, occurrence_id: str, state: str, *, at: datetime, allowed_states=None) -> int:
        if state not in VALID_STATES or not table_exists(self.runtime, FOLLOWUP_TABLE):
            return 0
        at_stamp = stamp(at)
        with self.runtime.transaction() as connection:
            if allowed_states:
                marks = ",".join("?" for _ in allowed_states)
                return connection.execute(
                    f"""UPDATE {FOLLOWUP_TABLE}
                        SET state = ?, next_followup_at = NULL, updated_at = ?
                        WHERE occurrence_id = ? AND state IN ({marks})""",
                    (state, at_stamp, occurrence_id, *allowed_states),
                ).rowcount
            return connection.execute(
                f"""UPDATE {FOLLOWUP_TABLE}
                    SET state = ?, next_followup_at = NULL, updated_at = ?
                    WHERE occurrence_id = ?""",
                (state, at_stamp, occurrence_id),
            ).rowcount

    def cancel_on_user_reply(self, scope, *, at: datetime) -> int:
        return cancel_active_followups_for_scope(self.runtime, scope, at=at)

    @staticmethod
    def _material(
        row,
        reminder,
        *,
        kind: str,
        at: datetime,
        followup_index: int = 0,
        max_followups: int = 0,
        lateness_seconds: int = 300,
    ) -> dict:
        zone, tz_name = _zone_for(reminder)
        due_at = datetime.fromisoformat(row["due_at"])
        if kind == "reminder_due":
            delay_seconds = (
                normalize_utc(at, field="reminder material time")
                - normalize_utc(due_at, field="reminder due time")
            ).total_seconds()
            is_late = delay_seconds > max(1, int(lateness_seconds))
            material = {
                "event": "reminder_due",
                "reminder_id": row["reminder_id"],
                "occurrence_id": row["occurrence_id"],
                "reason": row["reason_text"],
                "due_at": stamp(due_at),
                "local_due_at": due_at.astimezone(zone).isoformat(),
                "timezone": tz_name,
                "meaning": (
                    "这是用户明确设定的到期私聊提醒；请用角色自然口吻直接提醒对方这件事，"
                    "结合近期聊天语境自然表达，不要照搬机械通知模板，也不声称对方已经完成或赴约。"
                ),
            }
            if is_late:
                late_minutes = max(1, int(round(delay_seconds / 60.0)))
                scheduled_local = due_at.astimezone(zone).strftime("%H:%M")
                material["delivery_mode"] = "late_catchup"
                material["late_minutes"] = late_minutes
                material["scheduled_local_time"] = scheduled_local
                material["meaning"] = (
                    f"这是用户明确设定的到期私聊提醒，因刚才耽搁迟到了约 {late_minutes} 分钟（原定 {scheduled_local}）；"
                    "请按角色自然口吻补发提醒并顺口带一句耽搁了，不要编造具体故障理由、不暴露内部错误码，"
                    "也不声称对方已经完成或赴约。"
                )
            return material
        last_reminded_at = datetime.fromisoformat(row["last_reminded_at"])
        elapsed_minutes = max(1, int(round((at - last_reminded_at).total_seconds() / 60.0)))
        is_final = followup_index >= max_followups
        return {
            "event": "reminder_followup",
            "reminder_id": row["reminder_id"],
            "occurrence_id": row["occurrence_id"],
            "reason": row["reason_text"],
            "due_at": stamp(due_at),
            "local_due_at": due_at.astimezone(zone).isoformat(),
            "timezone": tz_name,
            "last_reminded_at": stamp(last_reminded_at),
            "elapsed_since_last_minutes": elapsed_minutes,
            "followup_index": followup_index,
            "max_followups": max_followups,
            "is_final_followup": is_final,
            "meaning": (
                f"这是原提醒发出后对方尚未回复的第 {followup_index}/{max_followups} 次温和追催"
                + ("（最后一次，之后不再打扰）" if is_final else "")
                + "；请结合已发出的前一条提醒与近期聊天自然换个说法轻轻提一句，"
                "不要逐字重复上一句、不施压、不假定对方已读。"
            ),
        }

    @staticmethod
    def _source_ref(context: TaskContext, occurrence_id: str, kind: str, followup_index: int, retry_count: int, at: datetime):
        identifier = "contact-reminder-source-" + digest(
            [context.key, occurrence_id, kind, followup_index, retry_count]
        )
        return SourceRef(identifier, SOURCE_OWNER, context.scope, VersionRef(identifier, 1), at)

    def _project(self, context: TaskContext, row, reminder, *, kind: str, at: datetime,
                 followup_index: int = 0, max_followups: int = 0) -> SourceRef:
        material = self._material(
            row, reminder, kind=kind, at=at, followup_index=followup_index, max_followups=max_followups,
            lateness_seconds=self.agenda_background.policy.lateness_seconds,
        )
        reference = self._source_ref(
            context, row["occurrence_id"], kind, followup_index, row["retry_count"], at,
        )
        receipt = {
            "context": json.loads(encode(context)),
            "occurrence_id": row["occurrence_id"],
            "reminder_id": row["reminder_id"],
            "reminder_revision": row["reminder_revision"],
            "kind": kind,
            "followup_index": followup_index,
            "max_followups": max_followups,
            "material_hash": digest(material),
        }
        payload = json.dumps(
            {**material, "_receipt": receipt},
            ensure_ascii=False, sort_keys=True, separators=(",", ":"),
        )
        with self.runtime.transaction():
            require(self.contacts.sources.publish(
                SourceRecord(reference, context.audience, digest(payload), payload),
                observed_at=at,
            ))
        require(self.contacts.sources.validate_reference_for_audience(
            reference, recipient=context.actor.subject, observed_at=at,
        ))
        return reference

    def _validate_source(self, source, at: datetime) -> None:
        """Verify cryptographic integrity and original ownership (remains valid for historical reads)."""
        try:
            payload = json.loads(source.payload)
            receipt = payload.pop("_receipt")
            if type(payload) is not dict or type(receipt) is not dict:
                raise ValueError("invalid reminder source receipt")
            expected_keys = {
                "context", "occurrence_id", "reminder_id", "reminder_revision",
                "kind", "followup_index", "max_followups", "material_hash",
            }
            if set(receipt) != expected_keys:
                raise ValueError("unexpected reminder source receipt keys")
            if receipt["kind"] not in ("reminder_due", "reminder_followup"):
                raise ValueError("invalid reminder source kind")
            context = TaskContext.restore(receipt["context"])
            if context.scope.kind is not ScopeKind.PRIVATE or not context.scope.is_resolved:
                raise ValueError("reminder source requires a resolved private scope")
            if source.audience != context.audience or source.content_hash != digest(source.payload):
                raise ValueError("reminder source audience or hash changed")
            if digest(payload) != receipt["material_hash"]:
                raise ValueError("reminder source material changed")
            reminder = self.agenda.repository.reminder(receipt["reminder_id"])
            occurrence = self.agenda.repository.occurrence(receipt["occurrence_id"])
            if (reminder is None or occurrence is None
                    or occurrence["reminder_id"] != reminder.reminder_id
                    or reminder.target.scope != context.scope
                    or reminder.target.owner != context.actor.subject):
                raise ValueError("original reminder ownership does not match source")
        except TaskError:
            raise
        except (AgendaError, KeyError, TypeError, ValueError, AttributeError) as error:
            raise TaskError("contact_reminder_source_changed", "original reminder cannot attest this source") from error

    def _reply_suppression_peers(self, context: TaskContext, *, at: datetime, schedule=None):
        """Resolve suppression peers honoring ``cross_platform_quiet_scope`` preferences."""
        try:
            from .linked_group import LinkedProactiveCoordinator

            coordinator = None
            if schedule is not None and callable(getattr(schedule, "_linked_coordinator_instance", None)):
                coordinator = schedule._linked_coordinator_instance()
            elif callable(getattr(self.contacts, "_linked_coordinator_instance", None)):
                coordinator = self.contacts._linked_coordinator_instance()
            if coordinator is None:
                coordinator = LinkedProactiveCoordinator(self.runtime)
            pref_res = self.contacts.preferences.read(context, observed_at=at)
            prefs = pref_res.unwrap() if pref_res.is_success else None
            known = ()
            if schedule is not None and callable(getattr(schedule, "_known_linked_contexts", None)):
                known = schedule._known_linked_contexts()
            peers = coordinator.suppression_peers(context, preferences=prefs, known_contexts=known)
            return coordinator, peers
        except Exception:
            return None, (context,)

    def _validate_agenda_liveness(
        self,
        context: TaskContext,
        occurrence_id: str,
        reminder_id: str,
        at: datetime,
    ):
        """Enforce the exact same agenda preparation and calendar validity fence as static delivery."""
        preparation = require(self.agenda.validate_preparation(occurrence_id, observed_at=at))
        calendar = getattr(self.agenda_background, "calendar", None)
        if calendar is not None:
            calendar.validate_reminder(context, reminder_id, at)
        return preparation

    def _refresh_continuous_context(self, row, reminder, context: TaskContext, at: datetime) -> TaskContext:
        try:
            refreshed = self.agenda_background._resolve_context(reminder, at)
        except TaskError:
            return context
        if refreshed != context:
            with self.runtime.transaction() as connection:
                connection.execute(
                    f"""UPDATE {FOLLOWUP_TABLE}
                        SET origin_key = ?, context_json = ?, updated_at = ?
                        WHERE occurrence_id = ?""",
                    (refreshed.key, encode(refreshed), stamp(at), row["occurrence_id"]),
                )
            return refreshed
        return context

    def _block_initial_row(self, occurrence_id: str, *, reason: str, at: datetime) -> None:
        self._set_terminal_state(occurrence_id, "expired", at=at, allowed_states=("pending_initial",))
        self.agenda_background.record_blocked_if_undispatched(occurrence_id, reason=reason, at=at)

    def plan_row(self, row, at: datetime, *, schedule):
        """Evaluate one due reminder/follow-up row and build a ContactSchedule plan, or None."""
        occurrence_id = row["occurrence_id"]
        is_initial = row["state"] == "pending_initial"
        context = TaskContext.restore(json.loads(row["context_json"]))
        if context.scope.kind is not ScopeKind.PRIVATE or not context.scope.is_resolved:
            if is_initial:
                self._block_initial_row(occurrence_id, reason="reminder_private_route_required", at=at)
            else:
                self._set_terminal_state(occurrence_id, "cancelled_by_user", at=at)
            return None
        reminder = self.agenda.repository.reminder(row["reminder_id"])
        if reminder is None or reminder.state != "active" or reminder.revision != row["reminder_revision"]:
            self._set_terminal_state(occurrence_id, "cancelled_by_user", at=at)
            return None
        auth = self.tasks.authorize_context(context, action="reminder.deliver", observed_at=at)
        if auth.failure is not None and auth.failure.code == "role_binding_changed":
            refreshed = self._refresh_continuous_context(row, reminder, context, at)
            if refreshed != context:
                context = refreshed
                auth = self.tasks.authorize_context(context, action="reminder.deliver", observed_at=at)
        if auth.failure is not None:
            if is_initial:
                self._block_initial_row(occurrence_id, reason=auth.failure.code, at=at)
            else:
                self._set_terminal_state(occurrence_id, "cancelled_by_user", at=at)
            return None
        try:
            self._validate_agenda_liveness(context, occurrence_id, row["reminder_id"], at)
        except TaskError as error:
            if is_initial and error.code not in ("preparation_unavailable", "occurrence_superseded"):
                self._block_initial_row(occurrence_id, reason=error.code, at=at)
            else:
                self._set_terminal_state(occurrence_id, "cancelled_by_user", at=at)
            return None

        expires_at = datetime.fromisoformat(row["expires_at"])
        if at > expires_at:
            self._set_terminal_state(occurrence_id, "expired", at=at)
            if is_initial:
                self.agenda_background.record_missed_deadline_if_undispatched(occurrence_id, at=at)
            return None

        settings = self.settings_for(context, at)
        if row["state"] == "pending_initial":
            if (not settings["reminder_persona_voice_enabled"]
                    or not self.can_voice(context, at, schedule=schedule)):
                self.fallback_to_static(occurrence_id, at=at)
                return None
            instruction, base_origin, extra_sources = self._resolve_persona_origin(schedule, context, at)
            if instruction is None or base_origin is None:
                self.fallback_to_static(occurrence_id, at=at)
                return None
            source = self._project(
                context, row, reminder, kind="reminder_due", at=at,
                followup_index=0, max_followups=row["max_followups"],
            )
            opp_expires = max(expires_at, at + timedelta(seconds=30))
            opportunity = Opportunity(
                "reminder-voice-due-" + digest([context.key, occurrence_id, row["retry_count"]]),
                context.scope, at, opp_expires,
            )
            marker = {
                "kind": "reminder_due",
                "occurrence_id": occurrence_id,
                "occurrence_revision": row["occurrence_revision"],
                "reminder_id": row["reminder_id"],
                "reminder_revision": row["reminder_revision"],
                "followup_index": 0,
                "max_followups": row["max_followups"],
            }
            thought = Thought(
                "reminder-due-" + digest([occurrence_id, row["retry_count"]]),
                opportunity,
                ThoughtKind.CONVERSATION,
                "用户设定的私聊提醒已到时间，请用角色自然口吻直接开口提醒原定事项，结合近期对话语境，不要套用固定通知模板。",
                EvidenceSnapshot(context.scope, at, (*extra_sources, source)),
                1.0,
            )
            origin = {**base_origin, "reminder_voice_event": marker}
            return context, opportunity, (ContactIntent("reminder", thought),), instruction, origin

        if row["state"] != "active":
            return None

        last_reminded_at = datetime.fromisoformat(row["last_reminded_at"])
        coordinator, peers = self._reply_suppression_peers(context, at=at, schedule=schedule)
        if has_user_reply_after(self.runtime, context, last_reminded_at, peers=peers):
            self._set_terminal_state(occurrence_id, "cancelled_by_reply", at=at, allowed_states=("active",))
            return None
        if (not settings["reminder_persona_voice_enabled"]
                or not settings["reminder_followup_enabled"]
                or not self.tasks.authorize_context(context, action=GROUP, observed_at=at).is_success):
            self._set_terminal_state(occurrence_id, "cancelled_by_user", at=at, allowed_states=("active",))
            return None
        effective_max = min(row["max_followups"], settings["reminder_followup_max_count"])
        if effective_max <= 0 or row["followup_sent_count"] >= effective_max:
            self._set_terminal_state(occurrence_id, "completed", at=at, allowed_states=("active",))
            return None
        if foreground_busy(self.runtime, context, at=at):
            return None
        if coordinator is not None and len(peers) > 1:
            try:
                if coordinator.group_foreground_busy(peers, at=at, rhythm=getattr(schedule, "rhythm", None)):
                    return None
            except Exception:
                pass

        instruction, base_origin, extra_sources = self._resolve_persona_origin(schedule, context, at)
        if instruction is None or base_origin is None:
            self._set_terminal_state(occurrence_id, "expired", at=at, allowed_states=("active",))
            return None

        followup_index = row["followup_sent_count"] + 1
        opp_expires = min(expires_at, at + FOLLOWUP_OPPORTUNITY_TTL)
        if opp_expires <= at:
            self._set_terminal_state(occurrence_id, "expired", at=at, allowed_states=("active",))
            return None
        source = self._project(
            context, row, reminder, kind="reminder_followup", at=at,
            followup_index=followup_index, max_followups=effective_max,
        )
        opportunity = Opportunity(
            "reminder-voice-followup-" + digest([context.key, occurrence_id, followup_index, row["retry_count"]]),
            context.scope, at, opp_expires,
        )
        marker = {
            "kind": "reminder_followup",
            "occurrence_id": occurrence_id,
            "occurrence_revision": row["occurrence_revision"],
            "reminder_id": row["reminder_id"],
            "reminder_revision": row["reminder_revision"],
            "followup_index": followup_index,
            "max_followups": effective_max,
        }
        thought = Thought(
            "reminder-followup-" + digest([occurrence_id, followup_index, row["retry_count"]]),
            opportunity,
            ThoughtKind.CONVERSATION,
            (
                f"原提醒发出后对方尚未回复，这是第 {followup_index}/{effective_max} 次温和追催"
                + ("（最后一次，之后不再打扰）" if followup_index >= effective_max else "")
                + "；结合已发送的提醒和近期聊天自然换个说法轻轻提一句，不逐字重复、不催逼。"
            ),
            EvidenceSnapshot(context.scope, at, (*extra_sources, source)),
            1.0,
        )
        origin = {**base_origin, "reminder_voice_event": marker}
        return context, opportunity, (ContactIntent("reminder", thought),), instruction, origin

    def validate(self, context: TaskContext, marker: dict, at: datetime) -> None:
        """Revalidate authorization, reminder liveness, config toggle, expiry, and reply check."""
        expected_keys = {
            "kind", "occurrence_id", "occurrence_revision",
            "reminder_id", "reminder_revision", "followup_index", "max_followups",
        }
        if (type(marker) is not dict or set(marker) != expected_keys
                or marker["kind"] not in ("reminder_due", "reminder_followup")
                or type(marker["occurrence_id"]) is not str or not marker["occurrence_id"]
                or type(marker["reminder_id"]) is not str or not marker["reminder_id"]
                or type(marker["reminder_revision"]) is not int or marker["reminder_revision"] < 1
                or type(marker["occurrence_revision"]) is not int or marker["occurrence_revision"] < 1
                or type(marker["followup_index"]) is not int or marker["followup_index"] < 0
                or type(marker["max_followups"]) is not int or marker["max_followups"] < 0):
            raise TaskError("contact_reminder_invalid", "reminder contact marker is invalid")
        if context.scope.kind is not ScopeKind.PRIVATE or not context.scope.is_resolved:
            raise TaskError("reminder_private_route_required", "reminder delivery requires a resolved private route")
        require(self.tasks.authorize_context(context, action="reminder.deliver", observed_at=at))
        settings = self.settings_for(context, at)
        if not settings["reminder_persona_voice_enabled"]:
            raise TaskError("reminder_persona_voice_disabled", "persona-voiced reminders are disabled")

        occurrence_id = marker["occurrence_id"]
        reminder = self.agenda.repository.reminder(marker["reminder_id"])
        if reminder is None or reminder.state != "active" or reminder.revision != marker["reminder_revision"]:
            self._set_terminal_state(occurrence_id, "cancelled_by_user", at=at,
                                     allowed_states=("pending_initial", "active"))
            raise TaskError("reminder_superseded", "reminder was cancelled or rescheduled")
        try:
            self._validate_agenda_liveness(context, occurrence_id, marker["reminder_id"], at)
        except TaskError:
            self._set_terminal_state(occurrence_id, "cancelled_by_user", at=at,
                                     allowed_states=("pending_initial", "active"))
            raise

        row = self.row(occurrence_id)
        if row is None or row["origin_key"] != context.key or row["reminder_id"] != marker["reminder_id"]:
            raise TaskError("contact_reminder_unavailable", "reminder follow-up state is unavailable")

        expires_at = datetime.fromisoformat(row["expires_at"])
        if marker["kind"] == "reminder_due":
            if row["state"] != "pending_initial":
                raise TaskError("contact_reminder_unavailable", "initial reminder is no longer pending")
            if at > expires_at:
                self._set_terminal_state(occurrence_id, "expired", at=at, allowed_states=("pending_initial",))
                raise TaskError("contact_reminder_expired", "reminder missed its delivery window")
            return

        if not settings["reminder_followup_enabled"]:
            self._set_terminal_state(occurrence_id, "cancelled_by_user", at=at, allowed_states=("active",))
            raise TaskError("reminder_followup_disabled", "reminder follow-ups are disabled")
        if row["state"] != "active":
            raise TaskError("contact_reminder_unavailable", "reminder follow-up is no longer active")
        if row["followup_sent_count"] + 1 != marker["followup_index"]:
            raise TaskError("contact_reminder_changed", "reminder follow-up counter advanced")
        if at > expires_at:
            self._set_terminal_state(occurrence_id, "expired", at=at, allowed_states=("active",))
            raise TaskError("contact_reminder_expired", "reminder follow-up window expired")
        _, peers = self._reply_suppression_peers(context, at=at)
        if has_user_reply_after(self.runtime, context, datetime.fromisoformat(row["last_reminded_at"]), peers=peers):
            self._set_terminal_state(occurrence_id, "cancelled_by_reply", at=at, allowed_states=("active",))
            raise TaskError("reminder_replied", "user already replied after reminder")

    def on_contact_queued(self, connection, *, marker: dict, contact_id: str, delivery_id: str, at: datetime) -> None:
        """Atomically record dispatch and in-flight delivery inside ProactiveContacts commit."""
        if not table_exists(self.runtime, FOLLOWUP_TABLE):
            return
        at_stamp = stamp(at)
        if marker["kind"] == "reminder_due":
            connection.execute(
                """INSERT OR IGNORE INTO agenda_dispatches
                   (occurrence_id, occurrence_revision, state, delivery_id, reason, next_sequence, observed_at)
                   VALUES (?, ?, 'queued', ?, 'persona_voiced', NULL, ?)""",
                (marker["occurrence_id"], marker["occurrence_revision"], delivery_id, at_stamp),
            )
            connection.execute(
                f"""UPDATE {FOLLOWUP_TABLE}
                    SET last_contact_id = ?, last_delivery_id = ?, next_followup_at = NULL, updated_at = ?
                    WHERE occurrence_id = ? AND state = 'pending_initial'""",
                (contact_id, delivery_id, at_stamp, marker["occurrence_id"]),
            )
        elif marker["kind"] == "reminder_followup":
            connection.execute(
                f"""UPDATE {FOLLOWUP_TABLE}
                    SET last_contact_id = ?, last_delivery_id = ?, next_followup_at = NULL, updated_at = ?
                    WHERE occurrence_id = ? AND state = 'active'""",
                (contact_id, delivery_id, at_stamp, marker["occurrence_id"]),
            )

    def on_delivery_confirmed(self, *, marker: dict, contact_id: str, delivery_id: str, delivered_at: datetime) -> None:
        """Advance state machine once the platform confirms delivery of a reminder or follow-up."""
        if not table_exists(self.runtime, FOLLOWUP_TABLE):
            return
        delivered_at = normalize_utc(delivered_at, field="reminder delivered time")
        delivered_stamp = stamp(delivered_at)
        occurrence_id = marker["occurrence_id"]
        with self.runtime.transaction() as connection:
            row = connection.execute(
                f"SELECT * FROM {FOLLOWUP_TABLE} WHERE occurrence_id = ?",
                (occurrence_id,),
            ).fetchone()
            if row is None:
                return
            context = TaskContext.restore(json.loads(row["context_json"]))
            _, peers = self._reply_suppression_peers(context, at=delivered_at)
            replied = has_user_reply_after(self.runtime, context, delivered_at, peers=peers)
            if marker["kind"] == "reminder_due":
                if row["state"] != "pending_initial":
                    return
                if replied:
                    connection.execute(
                        f"""UPDATE {FOLLOWUP_TABLE}
                            SET state = 'cancelled_by_reply', last_reminded_at = ?, last_contact_id = ?,
                                last_delivery_id = ?, next_followup_at = NULL, updated_at = ?
                            WHERE occurrence_id = ? AND state = 'pending_initial'""",
                        (delivered_stamp, contact_id, delivery_id, delivered_stamp, occurrence_id),
                    )
                    return
                settings = self.settings_for(context, delivered_at)
                reminder = self.agenda.repository.reminder(row["reminder_id"])
                reminder_active = (
                    reminder is not None
                    and reminder.state == "active"
                    and reminder.revision == row["reminder_revision"]
                )
                if reminder_active:
                    try:
                        self._validate_agenda_liveness(context, occurrence_id, row["reminder_id"], delivered_at)
                    except TaskError:
                        reminder_active = False
                effective_max = (
                    min(row["max_followups"], settings["reminder_followup_max_count"])
                    if settings["reminder_followup_enabled"] and row["max_followups"] > 0 and reminder_active
                    else 0
                )
                if effective_max > 0:
                    interval = settings["reminder_followup_interval_minutes"]
                    next_at = delivered_at + timedelta(minutes=interval)
                    exp_at = followup_expiry(
                        delivered_at, max_followups=effective_max, interval_minutes=interval,
                    )
                    connection.execute(
                        f"""UPDATE {FOLLOWUP_TABLE}
                            SET state = 'active', last_reminded_at = ?, last_contact_id = ?,
                                last_delivery_id = ?, max_followups = ?, interval_minutes = ?,
                                retry_count = 0, next_followup_at = ?, expires_at = ?, updated_at = ?
                            WHERE occurrence_id = ? AND state = 'pending_initial'""",
                        (
                            delivered_stamp, contact_id, delivery_id, effective_max, interval,
                            stamp(next_at), stamp(exp_at), delivered_stamp, occurrence_id,
                        ),
                    )
                else:
                    connection.execute(
                        f"""UPDATE {FOLLOWUP_TABLE}
                            SET state = 'completed', last_reminded_at = ?, last_contact_id = ?,
                                last_delivery_id = ?, next_followup_at = NULL, updated_at = ?
                            WHERE occurrence_id = ? AND state = 'pending_initial'""",
                        (delivered_stamp, contact_id, delivery_id, delivered_stamp, occurrence_id),
                    )
                return

            if marker["kind"] == "reminder_followup":
                if row["state"] != "active":
                    return
                sent_count = max(row["followup_sent_count"], int(marker["followup_index"]))
                if replied:
                    connection.execute(
                        f"""UPDATE {FOLLOWUP_TABLE}
                            SET state = 'cancelled_by_reply', followup_sent_count = ?, last_reminded_at = ?,
                                last_contact_id = ?, last_delivery_id = ?, next_followup_at = NULL, updated_at = ?
                            WHERE occurrence_id = ? AND state = 'active'""",
                        (sent_count, delivered_stamp, contact_id, delivery_id, delivered_stamp, occurrence_id),
                    )
                    return
                if sent_count >= row["max_followups"]:
                    connection.execute(
                        f"""UPDATE {FOLLOWUP_TABLE}
                            SET state = 'completed', followup_sent_count = ?, last_reminded_at = ?,
                                last_contact_id = ?, last_delivery_id = ?, next_followup_at = NULL, updated_at = ?
                            WHERE occurrence_id = ? AND state = 'active'""",
                        (sent_count, delivered_stamp, contact_id, delivery_id, delivered_stamp, occurrence_id),
                    )
                    return
                exp_at = datetime.fromisoformat(row["expires_at"])
                next_at = delivered_at + timedelta(minutes=row["interval_minutes"])
                if next_at > exp_at:
                    connection.execute(
                        f"""UPDATE {FOLLOWUP_TABLE}
                            SET state = 'expired', followup_sent_count = ?, last_reminded_at = ?,
                                last_contact_id = ?, last_delivery_id = ?, next_followup_at = NULL, updated_at = ?
                            WHERE occurrence_id = ? AND state = 'active'""",
                        (sent_count, delivered_stamp, contact_id, delivery_id, delivered_stamp, occurrence_id),
                    )
                else:
                    connection.execute(
                        f"""UPDATE {FOLLOWUP_TABLE}
                            SET followup_sent_count = ?, last_reminded_at = ?, last_contact_id = ?,
                                last_delivery_id = ?, retry_count = 0, next_followup_at = ?, updated_at = ?
                            WHERE occurrence_id = ? AND state = 'active'""",
                        (
                            sent_count, delivered_stamp, contact_id, delivery_id,
                            stamp(next_at), delivered_stamp, occurrence_id,
                        ),
                    )

    def on_delivery_failed(self, *, marker: dict, at: datetime, reason: str = "delivery_failed") -> None:
        """Handle terminal delivery failure: attempt one static fallback within catchup window."""
        if not table_exists(self.runtime, FOLLOWUP_TABLE):
            return
        at = normalize_utc(at, field="delivery failure time")
        occurrence_id = marker["occurrence_id"]
        row = self.row(occurrence_id)
        if row is None:
            return
        if marker["kind"] == "reminder_due":
            if row["state"] == "pending_initial":
                queued = self.agenda_background.queue_static_fallback(
                    occurrence_id, at=at, allow_replace_failed_voice=True,
                )
                if queued:
                    self._set_terminal_state(occurrence_id, "completed", at=at, allowed_states=("pending_initial",))
                    logger.warning(
                        "V2 agenda persona reminder delivery failed; queued static fallback occurrence=%s reminder=%s reason=%s",
                        occurrence_id[:16], row["reminder_id"][:32], reason,
                    )
                    return
                self._set_terminal_state(occurrence_id, "expired", at=at, allowed_states=("pending_initial",))
                logger.warning(
                    "V2 agenda persona reminder delivery failed without fallback occurrence=%s reminder=%s reason=%s",
                    occurrence_id[:16], row["reminder_id"][:32], reason,
                )
                reminder = self.agenda.repository.reminder(row["reminder_id"])
                if reminder is not None and reminder.state == "active":
                    record_dispatch_notice(
                        self.runtime,
                        occurrence_id=occurrence_id,
                        reminder_id=reminder.reminder_id,
                        target=reminder.target,
                        kind="delivery_failed",
                        reason_code=reason,
                        due_at=datetime.fromisoformat(row["due_at"]),
                        now=at,
                        ttl_seconds=self.agenda_background.policy.notice_ttl_seconds,
                    )
            return
        if marker["kind"] == "reminder_followup" and row["state"] == "active":
            exp_at = datetime.fromisoformat(row["expires_at"])
            sent_count = max(row["followup_sent_count"], int(marker["followup_index"]))
            if sent_count >= row["max_followups"]:
                self._set_terminal_state(occurrence_id, "completed", at=at, allowed_states=("active",))
                return
            next_at = at + timedelta(minutes=row["interval_minutes"])
            if next_at > exp_at:
                self._set_terminal_state(occurrence_id, "expired", at=at, allowed_states=("active",))
            else:
                with self.runtime.transaction() as connection:
                    connection.execute(
                        f"""UPDATE {FOLLOWUP_TABLE}
                            SET followup_sent_count = ?, next_followup_at = ?, updated_at = ?
                            WHERE occurrence_id = ? AND state = 'active'""",
                        (sent_count, stamp(next_at), stamp(at), occurrence_id),
                    )

    def handle_attempt_finished(self, marker: dict, outcome, *, at: datetime) -> None:
        """Handle completion of a proactive.contact attempt (retry/fallback on failure or skip)."""
        if not table_exists(self.runtime, FOLLOWUP_TABLE):
            return
        at = normalize_utc(at, field="attempt completion time")
        occurrence_id = marker["occurrence_id"]
        row = self.row(occurrence_id)
        if row is None:
            return
        failure_code = None
        if outcome is not None and getattr(outcome, "failure", None) is not None:
            failure_code = outcome.failure.code
        elif outcome is not None and getattr(outcome, "is_success", False):
            run_result = outcome.unwrap()
            failure_code = getattr(run_result, "failure_code", None) or getattr(run_result, "refused", None)
            if failure_code is None:
                task = getattr(run_result, "task", None)
                if getattr(task, "state", None) in ("failed", "expired", "dead_letter"):
                    failure_code = getattr(task, "reason", None) or "worker_error"

        if marker["kind"] == "reminder_due":
            dispatch = self.runtime.read_one(
                "SELECT 1 FROM agenda_dispatches WHERE occurrence_id = ?",
                (occurrence_id,),
            )
            if dispatch is not None or row["state"] != "pending_initial":
                return
            exp_at = datetime.fromisoformat(row["expires_at"])
            if (failure_code in ("task_lane_full", "proactive_lane_busy")
                    and row["retry_count"] < TRANSIENT_RETRY_LIMIT
                    and at + TRANSIENT_RETRY_DELAY < exp_at):
                with self.runtime.transaction() as connection:
                    connection.execute(
                        f"""UPDATE {FOLLOWUP_TABLE}
                            SET retry_count = retry_count + 1, next_followup_at = ?, updated_at = ?
                            WHERE occurrence_id = ? AND state = 'pending_initial'""",
                        (stamp(at + TRANSIENT_RETRY_DELAY), stamp(at), occurrence_id),
                    )
                return
            if (failure_code in MODEL_TRANSIENT_RETRY_ERRORS
                    and row["retry_count"] < MODEL_TRANSIENT_RETRY_LIMIT
                    and at + MODEL_TRANSIENT_RETRY_DELAY < exp_at):
                retry_at = at + MODEL_TRANSIENT_RETRY_DELAY
                with self.runtime.transaction() as connection:
                    connection.execute(
                        f"""UPDATE {FOLLOWUP_TABLE}
                            SET retry_count = retry_count + 1, next_followup_at = ?, updated_at = ?
                            WHERE occurrence_id = ? AND state = 'pending_initial'""",
                        (stamp(retry_at), stamp(at), occurrence_id),
                    )
                logger.warning(
                    "V2 agenda persona reminder transient compose failure retry scheduled occurrence=%s reminder=%s reason=%s next_at=%s",
                    occurrence_id[:16], row["reminder_id"][:32], failure_code, stamp(retry_at),
                )
                return
            self.fallback_to_static(occurrence_id, at=at)
            return

        if marker["kind"] == "reminder_followup":
            if row["state"] != "active":
                return
            if row["followup_sent_count"] >= int(marker["followup_index"]):
                return
            # If a delivery was queued for this follow-up, next_followup_at was cleared atomically.
            if row["next_followup_at"] is None and row["last_delivery_id"] is not None:
                delivery = self.runtime.read_one(
                    "SELECT state FROM background_deliveries WHERE delivery_id = ?",
                    (row["last_delivery_id"],),
                )
                if delivery is not None and delivery["state"] in ("pending", "dispatched", "accepted", "unknown", "delivered"):
                    return
            context = TaskContext.restore(json.loads(row["context_json"]))
            _, peers = self._reply_suppression_peers(context, at=at)
            if has_user_reply_after(self.runtime, context, datetime.fromisoformat(row["last_reminded_at"]), peers=peers):
                self._set_terminal_state(occurrence_id, "cancelled_by_reply", at=at, allowed_states=("active",))
                return
            exp_at = datetime.fromisoformat(row["expires_at"])
            if at > exp_at:
                self._set_terminal_state(occurrence_id, "expired", at=at, allowed_states=("active",))
                return
            if (failure_code in ("task_lane_full", "proactive_lane_busy")
                    and row["retry_count"] < TRANSIENT_RETRY_LIMIT
                    and at + TRANSIENT_RETRY_DELAY < exp_at):
                with self.runtime.transaction() as connection:
                    connection.execute(
                        f"""UPDATE {FOLLOWUP_TABLE}
                            SET retry_count = retry_count + 1, next_followup_at = ?, updated_at = ?
                            WHERE occurrence_id = ? AND state = 'active'""",
                        (stamp(at + TRANSIENT_RETRY_DELAY), stamp(at), occurrence_id),
                    )
                return
            next_count = min(row["max_followups"], row["followup_sent_count"] + 1)
            if next_count >= row["max_followups"]:
                self._set_terminal_state(occurrence_id, "completed", at=at, allowed_states=("active",))
                return
            next_at = at + timedelta(minutes=row["interval_minutes"])
            if next_at > exp_at:
                self._set_terminal_state(occurrence_id, "expired", at=at, allowed_states=("active",))
            else:
                with self.runtime.transaction() as connection:
                    connection.execute(
                        f"""UPDATE {FOLLOWUP_TABLE}
                            SET followup_sent_count = ?, retry_count = 0, next_followup_at = ?, updated_at = ?
                            WHERE occurrence_id = ? AND state = 'active'""",
                        (next_count, stamp(next_at), stamp(at), occurrence_id),
                    )

    def fallback_to_static(self, occurrence_id: str, *, at: datetime) -> bool:
        """Fall back cleanly to original static reminder delivery without dropping or duplicating."""
        at = normalize_utc(at, field="fallback time")
        queued = self.agenda_background.queue_static_fallback(occurrence_id, at=at)
        final_state = "completed" if queued else "expired"
        self._set_terminal_state(occurrence_id, final_state, at=at, allowed_states=("pending_initial",))
        return queued
