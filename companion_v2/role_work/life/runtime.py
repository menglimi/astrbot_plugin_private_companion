"""Role routines driven by the host wake loop, with durable activity intent."""

import asyncio
from collections import Counter
from dataclasses import replace
from datetime import date, datetime, time, timedelta, timezone
import json
from zoneinfo import ZoneInfo

from companion_v2.agenda.models import Schedule

from companion_v2.agenda.planning_config import (
    configured_annual_calendars,
    configured_weekly_schedule,
    planning_values,
    resolve_planning_timezone,
)
from companion_v2.configuration.models import ConfigurationError
from companion_v2.conversation.models import InboundConversationEvent
from companion_v2.conversation.perception_settings import read_perception_values
from companion_v2.execution.models import TERMINAL, TaskError, digest, encode, require, stamp
from companion_v2.foundation.outcome import Outcome
from companion_v2.foundation.refs import RoleOwnerRef, SourceRef, VersionRef
from companion_v2.foundation.worker_reaping import reap_done_workers
from companion_v2.sources.models import SourceRecord
from companion_v2.role_work.models import RoleActivity, RoleActivityState as State
from companion_v2.role_work.life.physiology import (
    LATE_SLEEP_OVERSLEEP_SUPPRESS_MINUTES,
    actual_sleep_seconds,
    in_nap_window,
    nap_ready,
    night_sleep_ready,
    recommended_sleep_minutes,
    sleep_receipt,
)
from companion_v2.role_work.reader import READ_KIND
from companion_v2.role_work.work_models import RoleWorkSpec
from companion_v2.role_work.journal.models import JournalKind, JournalState
from companion_v2.role_work.journal.triggers import JournalTriggerReceipt

from .body_clock import (
    ACTIVE_CHAT_SLEEP_QUIET_MINUTES,
    TZ_RECONCILED_CHECKPOINT_PREFIX,
    classify_calendar_alarm as _classify_calendar_alarm,
)
from .calendar_work import require_window, reserve_routine_slot, routine_for
from .configuration import GROUP, target_for, values
from .dream_fragments import (
    DreamFragmentPool,
    apply_post_wake_energy_delta,
    compute_dream_energy_delta,
    dream_owner_key,
    read_role_mood_valence,
    sanitize_fragment_text,
)
from .scheduling import (
    bedtime_at,
    next_bedtime,
    next_bedtime_occurrence,
    project_sleep_occurrence,
    sleep_due_window_expired,
)
from .timezone_policy import effective_sleep_settings, is_night_sleep_consistent_with_schedule


_WAKE_RETRY_BACKOFF_SECONDS = (15, 60, 300)
_DREAM_RECENT_WINDOW = timedelta(hours=24)
_SLEEP_ALARM_META_PREFIX = "role.life.sleep-alarm.v1:"
_FIXED_ALARM_BUFFER = timedelta(minutes=45)
_MIN_TRIMMED_MORNING_PLAN_MINUTES = 15
_MIN_SHIFTED_MORNING_PLAN_MINUTES = 10

_LEGACY_MECHANICAL_SLEEP_TITLES = frozenset({"角色开始一段睡眠", "角色短暂午休"})
_DEFAULT_SLEEP_TITLES = {
    "night": "夜间睡眠",
    "nap": "午间小憩",
    "manual": "睡眠休息",
}


def default_sleep_title(sleep_kind: str | None) -> str:
    """Return a natural Chinese title for a sleep episode kind."""
    kind = str(sleep_kind or "manual").strip().lower()
    return _DEFAULT_SLEEP_TITLES.get(kind, "睡眠休息")


def normalize_sleep_title(title: str | None, *, sleep_kind: str | None = None) -> str:
    """Map legacy mechanical sleep placeholders to natural Chinese titles at display time."""
    cleaned = str(title or "").strip()
    if not cleaned:
        return default_sleep_title(sleep_kind)
    if cleaned == "角色短暂午休":
        return "午间小憩"
    if cleaned in _LEGACY_MECHANICAL_SLEEP_TITLES:
        return default_sleep_title(sleep_kind)
    return cleaned


def _ceil_minute_utc(dt: datetime) -> datetime:
    utc = dt.astimezone(timezone.utc)
    if utc.second == 0 and utc.microsecond == 0:
        return utc
    return utc.replace(second=0, microsecond=0) + timedelta(minutes=1)


def _is_auto_planned_mutable_role_plan(record: dict | None) -> bool:
    if not isinstance(record, dict):
        return False
    if record.get("kind") != "role_plan" or record.get("state") != "accepted":
        return False
    planning = record.get("planning")
    if not isinstance(planning, dict) or planning.get("mode") not in ("daily", "horizon"):
        return False
    if planning.get("fixed") is True or planning.get("source") == "weekly_schedule":
        return False
    schedule = record.get("schedule")
    if not isinstance(schedule, dict) or schedule.get("frequency") != "once":
        return False
    if record.get("exceptions") or record.get("reminder_id") or record.get("sources"):
        return False
    changed_by = record.get("changed_by")
    if isinstance(changed_by, dict) and changed_by.get("kind") == "human":
        return False
    return True
_OVERSLEEP_ALARM_HORIZON = timedelta(minutes=45)
_BEDTIME_QUIET_LEAD = timedelta(minutes=15)
_RESUME_EXTENDED_OVERSLEEP_CUTOFF = timedelta(minutes=15)


class RoleLifeRuntime:
    def __init__(self, app, *, context=None):
        self.app, self.runtime = app, app.runtime
        self.context, self.instruction, self.guard = context, None, None
        self.settings = None
        self._revision = None
        self._effective_tz_key = None
        self._workers, self.results = {}, {}
        self._reading_starts: Counter[str] = Counter()
        self._wake_retry_attempts: dict[str, int] = {}
        self._wake_retry_after: dict[str, datetime] = {}
        self._dreams = set()
        self._next_sleep = None
        self._next_sleep_day = None
        self._next_wake = None
        self._next_calendar_work = None
        self._next_writing_plan_check = None
        self.next_reading_at = None
        self.failure_code = None
        self._closed = False
        self._retired = False

    @staticmethod
    def _route(context):
        scope = context.scope
        return (scope.installation_id, scope.platform, scope.bot_id, scope.account_id,
                scope.native_scope_id, context.role_binding.role.subject_id)

    @staticmethod
    def wake_key(activity):
        # A snooze changes the revision and wake time of the same activity.
        return f"wake:{activity.activity_id}:{activity.revision}"

    def bind(self, context, role_instruction, *, guard=None):
        # Unrelated grant changes advance policy_revision without changing the
        # original principal, binding, role or audience represented by this key.
        if self.context is not None:
            if self.instruction not in (None, role_instruction):
                raise TaskError("life_binding_changed", "a live routine cannot change its authority")
            if self.context.key != context.key and self._route(self.context) != self._route(context):
                raise TaskError("life_binding_changed", "a live routine cannot change its authority")
            if self.context.key == context.key:
                # Refresh the same context's policy/audience snapshot.
                self.context = context
        else:
            self.context = context
        # The Dashboard target and native intake can name the same private route
        # with different conversation IDs.  Keep the first context (and the
        # activities/grants created under it) so a later native bind does not
        # turn that live routine into a different, unbound window.
        self.instruction, self.guard = role_instruction, guard
        self._retired = False

    @property
    def schedule_id(self):
        return "role.life.daily:" + self.context.key

    def retire(self):
        self._retired = True
        self.failure_code = "life_binding_changed"
        self._next_sleep = self._next_sleep_day = self._next_wake = None
        if self.schedule_id in self.app.journal_schedule._schedules:
            self.app.journal_schedule.remove(self.schedule_id)
        self.cancel_running()

    @property
    def owner(self):
        c = self.context
        return RoleOwnerRef(c.scope.installation_id, c.scope.bot_id, c.role_binding.role.subject_id)

    def authorize(self):
        self.app.require_running()
        if self.context is None or self.instruction is None:
            raise TaskError("life_not_bound", "the host must bind the original persona first")
        if self._retired:
            raise TaskError("life_binding_changed", "the host has selected another persona")
        require(self.app.tasks.identity.authorize(self.context.actor, scope=self.context.scope,
            capability="role.life.run", observed_at=self.app.now()))
        require(self.app.tasks.authorize_context(self.context, action="role.life.run", observed_at=self.app.now()))

    async def preflight(self):
        await asyncio.to_thread(self.authorize)
        if self.guard:
            await self.guard(self.context.scope, self.context.role_binding, self.instruction)
        await asyncio.to_thread(self.authorize)

    def event(self, label, text, *, at=None):
        at = at or self.app.now()
        identifier = "life-source-" + digest([self.context.key, label, at])
        source = SourceRef(identifier, GROUP, self.context.scope, VersionRef(identifier, 1), at)
        require(self.app.role_journal.sources.publish(SourceRecord(source, self.context.audience, digest(text), text),
                                                     observed_at=self.app.now()))
        return InboundConversationEvent(identifier, self.context.actor.principal, self.context.scope,
            source, "role.journal.write", digest(text), at)

    def _record_worker_error(self, key, error):
        self._record_worker_result(key, Outcome.failed(
            getattr(error, "code", None) or "life_execution_failed",
            "routine stopped; inspect its recorded outcome",
        ))

    def _record_worker_result(self, key, result):
        self.results[key] = result
        if not key.startswith("wake:"):
            return
        if getattr(result, "is_success", False):
            self._wake_retry_attempts.pop(key, None)
            self._wake_retry_after.pop(key, None)
            return
        now_fn = getattr(getattr(self, "app", None), "now", None)
        if callable(now_fn):
            try:
                now = now_fn()
            except Exception:
                now = None
        else:
            now = None
        if now is not None:
            self._schedule_wake_retry(key, now)

    def _schedule_wake_retry(self, key, now):
        attempt = self._wake_retry_attempts.get(key, 0)
        delay = _WAKE_RETRY_BACKOFF_SECONDS[min(attempt, len(_WAKE_RETRY_BACKOFF_SECONDS) - 1)]
        self._wake_retry_attempts[key] = attempt + 1
        self._wake_retry_after[key] = now + timedelta(seconds=delay)

    def should_attempt_wake(self, wake_key, now, active_workers=None):
        workers = self._workers if active_workers is None else active_workers
        if wake_key in workers:
            return False
        prior = self.results.get(wake_key)
        if prior is None:
            return True
        if getattr(prior, "is_success", False):
            return False
        retry_at = self._wake_retry_after.get(wake_key)
        if retry_at is None:
            self._schedule_wake_retry(wake_key, now)
            return False
        return now >= retry_at

    def prepare_wake_retry(self, wake_key):
        self.results.pop(wake_key, None)
        self._wake_retry_after.pop(wake_key, None)

    def active_activities(self):
        return self.activities(state=State.ACTIVE)

    def pending_reading_activities(self):
        return (*self.activities(state=State.PLANNED), *self.activities(state=State.PAUSED))

    def recent_completed_sleeps(self, *, now, window=_DREAM_RECENT_WINDOW, limit=32):
        context = self.context
        if context is None:
            return ()
        scope, context_key = context.scope, context.key
        recent = self.app.role_life.recent_activities_for_role(
            self.owner,
            state=State.COMPLETED,
            since=now - window,
            kind="sleep",
            limit=limit,
        )
        return tuple(
            a for a in recent
            if a.scope == scope
            and a.work is not None
            and a.work.context_key == context_key
            and not (a.sleep is not None and a.sleep.kind == "nap")
        )

    def _existing_dream_receipt(self, activity):
        if self.context is None or not self.settings or self.runtime is None:
            return None
        zone = self.settings["timezone"]
        day = activity.updated_at.astimezone(ZoneInfo(zone)).date().isoformat()
        target = self.app.journal_triggers.target(self.context, JournalKind.DREAM, day, zone)
        op_id = "journal-trigger-" + digest([target.key, None])
        existing_op = self.runtime.read_one(
            "SELECT 1 FROM operations WHERE operation_id = ?",
            (op_id,),
        )
        if existing_op is not None:
            try:
                return self.app.journal_triggers.inspect(self.context, target, op_id)
            except (TaskError, ValueError, KeyError):
                return JournalTriggerReceipt(op_id, "replayed", replayed=True)
        head = self.app.role_journal.head(target.key)
        if head.state is not JournalState.ABSENT:
            return JournalTriggerReceipt(None, head.state.value, replayed=True)
        return None

    def dream_already_handled(self, activity) -> bool:
        if not self.settings.get("dream_enabled", True):
            return True
        if activity.sleep is not None and activity.sleep.kind == "nap":
            return True
        if self._existing_dream_receipt(activity) is not None:
            return True
        if self.context is not None and self.runtime is not None:
            source_id = "life-source-" + digest(
                [self.context.key, "sleep-completed-" + activity.activity_id, activity.updated_at]
            )
            if self.runtime.read_one("SELECT 1 FROM sources WHERE source_id = ?", (source_id,)) is not None:
                return True
        return False

    def activities(self, *, state=None):
        context = self.context
        if context is None:
            return ()
        scope, context_key = context.scope, context.key
        result, cursor = [], None
        while True:
            page = self.app.role_life.activities_for_role(self.owner, state=state, limit=100, after_id=cursor)
            result.extend(a for a in page if a.scope == scope and a.work is not None
                          and a.work.context_key == context_key)
            if len(page) < 100:
                return tuple(result)
            cursor = page[-1].activity_id

    def activity(self, identifier):
        try:
            a = self.app.role_life.activity(identifier, owner=self.owner)
        except KeyError:
            raise TaskError("life_activity_unavailable", "activity is unavailable in this role") from None
        if a.scope != self.context.scope or a.work is None or a.work.context_key != self.context.key:
            raise TaskError("life_context_changed", "activity belongs to another authority")
        return a

    def _projected_sleep_occurrence(self, settings, now):
        return project_sleep_occurrence(
            self.app.role_state.body_clock,
            self.context,
            self.owner,
            settings,
            now,
        )

    def _projected_sleep_at(self, settings, now):
        _, due = self._projected_sleep_occurrence(settings, now)
        return due

    def _reconcile_mismatched_active_sleep(self, settings, now):
        """Cancel stale automatic night sleep receipts scheduled under a previous timezone."""
        clock = self.app.role_state.body_clock
        for activity in clock.pending_sleep(self.context):
            request_id = str(activity.work.request_id if activity.work else "")
            sleep_kind = activity.sleep.kind if activity.sleep else "night"
            if sleep_kind != "night" or not request_id.startswith("daily-sleep-"):
                continue
            if is_night_sleep_consistent_with_schedule(
                activity.started_at,
                sleep_timezone=settings["sleep_timezone"],
                sleep_time=settings["sleep_time"],
                sleep_variation_minutes=settings["sleep_variation_minutes"],
                sleep_window_minutes=settings["sleep_window_minutes"],
                owner=self.owner,
            ):
                continue
            clock.finish(
                self.context,
                activity,
                operation_id="sleep-tz-reconcile-" + digest([
                    activity.activity_id, activity.revision,
                    settings["sleep_timezone"], settings["sleep_time"],
                ]),
                observed_at=now,
                checkpoint=TZ_RECONCILED_CHECKPOINT_PREFIX + "变更，已取消原时区自动睡眠并按当前时区重算",
                state=State.CANCELLED,
            )

    def sleep_projection(self, *, now=None):
        """Read sleep eligibility and next bedtime without writes or state mutation."""
        if self.instruction is None or self._closed or self._retired:
            return None
        now = now or self.app.now()
        snapshot = require(self.app.configuration.read(self.context.actor, target=target_for(self.context),
            group_id=GROUP, observed_at=now))
        settings, policy = effective_sleep_settings(
            self.runtime, self.context, values(snapshot), life_snapshot=snapshot)
        tz_key = (policy.effective_mode, policy.effective_role_timezone)
        if not settings["enabled"] or not settings["sleep_enabled"]:
            return None
        self.authorize()
        if (snapshot.resolution_token == self._revision and tz_key == self._effective_tz_key
                and self._next_sleep is not None):
            due = self._next_sleep
            schedule_day = self._next_sleep_day
            if schedule_day is None:
                schedule_day, _ = next_bedtime_occurrence(
                    due,
                    self.owner,
                    settings["sleep_timezone"],
                    time.fromisoformat(settings["sleep_time"]),
                    settings["sleep_variation_minutes"],
                )
            request_id = "daily-sleep-" + schedule_day.isoformat()
            expired = due <= now and sleep_due_window_expired(
                now,
                due,
                window_minutes=settings["sleep_window_minutes"],
                sleep_minutes=settings["sleep_minutes"],
            )
            covered = self.app.role_state.body_clock.night_sleep_covered(
                self.context,
                request_id,
                due_at=due,
                window_minutes=settings["sleep_window_minutes"],
                sleep_minutes=settings["sleep_minutes"],
            )
            next_at = self._projected_sleep_at(settings, now) if (expired or covered) else due
        else:
            next_at = self._projected_sleep_at(settings, now)
        return settings, next_at

    def refresh(self):
        if self.instruction is None or self._closed or self._retired:
            return
        now = self.app.now()
        snapshot = require(self.app.configuration.read(self.context.actor, target=target_for(self.context),
            group_id=GROUP, observed_at=now))
        settings, policy = effective_sleep_settings(
            self.runtime, self.context, values(snapshot), life_snapshot=snapshot)
        tz_key = (policy.effective_mode, policy.effective_role_timezone)
        if snapshot.resolution_token == self._revision and tz_key == self._effective_tz_key:
            return
        generation = self.app.life_runtime.consumer_generation()
        if self.schedule_id in self.app.journal_schedule._schedules:
            self.app.journal_schedule.remove(self.schedule_id)
        self.settings = settings
        self._next_sleep = self._next_sleep_day = self._next_wake = self._next_calendar_work = self.next_reading_at = None
        self.failure_code = None
        if not settings["enabled"]:
            self.cancel_running()
        else:
            self.authorize()
            if settings["diary_enabled"]:
                event = self.event("routine-registration", "管理员启用了本窗口的私人日记日程；这不是用户发来的聊天。")
                require(self.app.journal_schedule.register_daily(self.schedule_id, self.context, event,
                    role_instruction=self.instruction, timezone=settings["timezone"], local_time=settings["diary_time"]))
            if settings["sleep_enabled"]:
                self._reconcile_mismatched_active_sleep(settings, now)
                self._next_sleep_day, self._next_sleep = self._projected_sleep_occurrence(settings, now)
                self._next_wake = self._next_sleep + timedelta(minutes=settings["sleep_minutes"])
        previous_tz_key = self._effective_tz_key
        require(self.app.configuration.report_application(self.context.actor, snapshot=snapshot,
            generation=generation, succeeded=True, observed_at=now))
        self._revision = snapshot.resolution_token
        self._effective_tz_key = tz_key
        if previous_tz_key is not None and previous_tz_key != tz_key:
            self._handle_effective_timezone_switch(settings["timezone"], now)

    def _handle_effective_timezone_switch(self, effective_tz: str, now: datetime) -> None:
        """Cancel same-day foreign-TZ daily/routine plans, invalidate planner and mark role state stale."""
        if self.context is None or self.app is None:
            return
        self._next_writing_plan_check = None
        self.next_reading_at = None
        _cancel_foreign_timezone_plans(self.app, self.context, effective_tz=effective_tz, now=now)
        planner = getattr(self.app, "calendar_planning", None)
        invalidate = getattr(planner, "invalidate", None)
        if callable(invalidate):
            try:
                invalidate(self.context)
            except Exception:
                pass
        maintenance = getattr(self.app, "state_maintenance", None)
        marker = getattr(maintenance, "mark_state_stale", None)
        if callable(marker):
            try:
                marker(self.context, reason="timezone_changed", at=now)
            except Exception:
                pass

    def _mark_sleep_alarm_capped(self, activity_id: str, *, alarm_at: datetime, natural_due_at: datetime) -> None:
        if self.runtime is None or not activity_id:
            return
        try:
            with self.runtime.transaction() as connection:
                connection.execute(
                    """INSERT INTO runtime_metadata(key, value) VALUES (?, ?)
                    ON CONFLICT(key) DO UPDATE SET value = excluded.value""",
                    (
                        _SLEEP_ALARM_META_PREFIX + activity_id,
                        encode({
                            "alarm_capped": True,
                            "alarm_at": stamp(alarm_at),
                            "natural_due_at": stamp(natural_due_at),
                        }),
                    ),
                )
        except Exception:
            pass

    def is_sleep_alarm_capped(self, activity) -> bool:
        if activity is None:
            return False
        payload = getattr(activity, "payload", None)
        if isinstance(payload, dict) and payload.get("alarm_capped") is True:
            return True
        activity_id = getattr(activity, "activity_id", None)
        if self.runtime is not None and isinstance(activity_id, str) and activity_id:
            try:
                row = self.runtime.read_one(
                    "SELECT value FROM runtime_metadata WHERE key = ?",
                    (_SLEEP_ALARM_META_PREFIX + activity_id,),
                )
                if row is not None and json.loads(row["value"]).get("alarm_capped") is True:
                    return True
            except Exception:
                pass
        return False

    def _weekly_alarm_starts(self, context, start, end):
        """Project configured classes and shifts before daily planning runs."""
        settings = planning_values(self.app.role_state.settings(context)[0])
        if not settings["calendar_enabled"]:
            return
        weekly = configured_weekly_schedule(settings["planning_weekly_schedule"])
        if weekly is None:
            return
        from .timezone_policy import resolve_role_timezone_policy
        tz_policy = resolve_role_timezone_policy(
            self.runtime, context, planning_timezone=resolve_planning_timezone(settings),
        )
        zone = ZoneInfo(tz_policy.effective_role_timezone)
        annual_calendars = configured_annual_calendars(settings["planning_annual_calendars"])
        perception = read_perception_values(self.app, context, start, role_only=True)
        day = start.astimezone(zone).date()
        last_day = end.astimezone(zone).date()
        while day <= last_day:
            resolved = weekly.resolve_day(
                day, annual_calendars=annual_calendars,
                holiday_enabled=perception["holiday_enabled"], holiday_country=perception["holiday_country"],
            )
            for item in resolved.items:
                yield datetime.combine(day, item.start, zone)
            day += timedelta(days=1)

    def calendar_wake_alarm(self, context, started_at: datetime, natural_due_at: datetime) -> datetime | None:
        ctx = self.context if context is None else context
        if ctx is None or natural_due_at <= started_at:
            return None
        calendar = self.app.calendar
        query_end = min(natural_due_at + _FIXED_ALARM_BUFFER, started_at + timedelta(days=2))
        alarms = []
        try:
            page = calendar.occurrences(ctx, start=started_at, end=query_end, kinds=("role_plan", "commitment"))
        except TaskError:
            return None

        for item in page["items"]:
            kind = _classify_calendar_alarm(item)
            if kind is None and item["kind"] == "role_plan":
                kind = _classify_calendar_alarm(item, series=calendar.records.get(ctx, item["id"]))
            if kind is None:
                continue
            start = datetime.fromisoformat(item["start"])
            if kind == "fixed" and start - _FIXED_ALARM_BUFFER > started_at:
                start -= _FIXED_ALARM_BUFFER
            alarms.append(start)

        try:
            for start in self._weekly_alarm_starts(ctx, started_at, query_end):
                buffered = start - _FIXED_ALARM_BUFFER
                alarms.append(buffered if buffered > started_at else start)
        except (ConfigurationError, TaskError):
            # Older configuration can be invalid while accepted calendar events remain usable.
            pass
        return min((at for at in alarms if started_at < at < natural_due_at), default=None)

    def sync_active_sleep_alarm(self, context=None, now: datetime | None = None) -> bool:
        ctx = self.context if context is None else context
        if ctx is None:
            return False
        at = self.app.now() if now is None else now
        clock = self.app.role_state.body_clock
        changed = False
        for sleeping in clock.active(ctx, "sleep"):
            receipt = sleeping.sleep or clock._legacy_receipt(sleeping)
            if receipt.kind != "night":
                continue
            current_due = sleeping.work.due_at
            alarm_at = self.calendar_wake_alarm(ctx, sleeping.started_at, current_due)
            if alarm_at is None:
                continue
            observed_at = max(at, sleeping.updated_at)
            tightened = max(observed_at, alarm_at)
            with self.runtime.transaction():
                current = self.app.role_life.activity(sleeping.activity_id, owner=sleeping.owner)
                if current.revision != sleeping.revision:
                    continue
                if tightened >= current_due:
                    if not self.is_sleep_alarm_capped(sleeping):
                        self._mark_sleep_alarm_capped(sleeping.activity_id, alarm_at=alarm_at, natural_due_at=current_due)
                    continue
                elapsed = round((observed_at - sleeping.updated_at).total_seconds())
                remaining = round((tightened - observed_at).total_seconds())
                slept_seconds = min(172800, receipt.slept_seconds + elapsed)
                target = max(1, min(receipt.target_minutes, (slept_seconds + remaining) // 60))
                self.app.role_life.transition_activity(
                    sleeping.activity_id, owner=sleeping.owner, expected_revision=sleeping.revision,
                    state=State.ACTIVE,
                    operation_id="sleep-alarm-" + digest([sleeping.activity_id, sleeping.revision, stamp(tightened)]),
                    observed_at=observed_at, checkpoint="已按日程调整起床闹钟",
                    work=replace(sleeping.work, due_at=tightened),
                    sleep=replace(receipt, slept_seconds=slept_seconds, target_minutes=target),
                )
                self._mark_sleep_alarm_capped(sleeping.activity_id, alarm_at=tightened, natural_due_at=current_due)
                changed = True
        return changed

    def _nominal_bedtime_for_activity(self, activity) -> datetime | None:
        settings = self.settings
        if not settings or not settings.get("sleep_enabled"):
            return None
        timezone_id = settings["sleep_timezone"]
        bedtime = time.fromisoformat(settings["sleep_time"])
        variation = settings["sleep_variation_minutes"]
        request_id = getattr(getattr(activity, "work", None), "request_id", "") or ""
        if request_id.startswith("daily-sleep-"):
            raw_day = request_id[len("daily-sleep-"):]
            try:
                schedule_day = date.fromisoformat(raw_day)
            except ValueError:
                schedule_day = None
            if schedule_day is not None:
                return bedtime_at(self.owner, schedule_day, timezone_id, bedtime, variation)
        local_day = activity.started_at.astimezone(ZoneInfo(timezone_id)).date()
        candidates = [
            bedtime_at(self.owner, local_day + timedelta(days=offset), timezone_id, bedtime, variation)
            for offset in (-1, 0, 1)
        ]
        return min(candidates, key=lambda item: abs((activity.started_at - item).total_seconds()))

    def in_bedtime_quiet_window(self, now: datetime) -> bool:
        """True from ``due - 15m`` through the active observation/grace window."""
        settings = self.settings
        if not settings or not settings.get("sleep_enabled"):
            return False
        due = self._next_sleep
        if due is None or now < due - _BEDTIME_QUIET_LEAD:
            return False
        return not sleep_due_window_expired(
            now,
            due,
            window_minutes=settings["sleep_window_minutes"],
            sleep_minutes=settings["sleep_minutes"],
        )

    def should_allow_oversleep(self, context, activity, now: datetime | None = None) -> bool:
        if self.is_sleep_alarm_capped(activity):
            return False
        receipt = getattr(activity, "sleep", None)
        if receipt is not None and receipt.kind == "night":
            nominal_due = self._nominal_bedtime_for_activity(activity)
            if (nominal_due is not None
                    and (activity.started_at - nominal_due)
                    > timedelta(minutes=LATE_SLEEP_OVERSLEEP_SUPPRESS_MINUTES)):
                return False
            planned_end = activity.started_at + timedelta(minutes=receipt.target_minutes)
            if activity.work.due_at > planned_end + _RESUME_EXTENDED_OVERSLEEP_CUTOFF:
                return False
        horizon = activity.work.due_at + _OVERSLEEP_ALARM_HORIZON + timedelta(seconds=1)
        return self.calendar_wake_alarm(context, activity.started_at, horizon) is None

    def _reconcile_wake_schedule(self, context, completed_activities, at: datetime) -> None:
        from companion_v2.agenda.wake_reconciliation import reconcile_schedule_after_wake

        if not completed_activities:
            return
        activities = (
            completed_activities
            if isinstance(completed_activities, (list, tuple))
            else (completed_activities,)
        )
        for activity in activities:
            work = getattr(activity, "work", None)
            if getattr(work, "kind", None) != "sleep":
                continue
            started_at = getattr(activity, "started_at", None)
            if started_at is None:
                continue
            try:
                reconcile_schedule_after_wake(
                    self.app,
                    context,
                    sleep_started_at=started_at,
                    actual_wake_at=at,
                )
            except Exception:
                continue

    def _schedule_wake_state_refresh(self, context, at: datetime | None = None) -> bool:
        sm = getattr(self.app, "state_maintenance", None)
        if sm is not None and hasattr(sm, "schedule_wake_refresh"):
            try:
                return bool(sm.schedule_wake_refresh(context, at))
            except Exception:
                return False
        return False

    def start_sleep(self, request_id, minutes, *, label=None, sleep_kind="manual"):
        resolved_label = default_sleep_title(sleep_kind) if label is None or not str(label).strip() else str(label)
        with self.runtime.transaction():
            return self._start_sleep(request_id, minutes, label=resolved_label, sleep_kind=sleep_kind)

    def _start_sleep(self, request_id, minutes, *, label, sleep_kind):
        self.authorize()
        if type(minutes) is not int or not 1 <= minutes <= 1440:
            raise ValueError("sleep duration must be 1..1440 minutes")
        if sleep_kind not in ("night", "nap", "manual"):
            raise ValueError("unknown sleep kind")
        identifier = "sleep-" + digest([self.context.key, request_id])
        try:
            return self.activity(identifier)
        except TaskError as error:
            if error.code != "life_activity_unavailable":
                raise
        clock = self.app.role_state.body_clock
        if sleep_kind == "night":
            previous = clock.scheduled_sleep(self.context, request_id)
            if previous is not None:
                return previous
        if clock.pending_sleep(self.context):
            raise TaskError("life_already_sleeping", "there is already an active sleep")
        if clock.active(self.context, "reading"):
            raise TaskError("life_reading_active", "wait for the current reading or cancel it before sleeping")
        now = self.app.now()
        effective_settings = self.settings or clock.sleep_settings(self.context)
        if effective_settings and effective_settings.get("sleep_minutes"):
            base_need = int(effective_settings["sleep_minutes"])
        elif sleep_kind == "manual":
            base_need = 480
        else:
            base_need = minutes
        sleep_enabled = effective_settings["sleep_enabled"] if effective_settings else None
        profile = clock.profile(self.context, now=now, sleep_enabled=sleep_enabled)
        target = (25 if sleep_kind == "nap" else recommended_sleep_minutes(base_need,
            profile["sleep_debt_minutes"], profile["workload_score"])) if sleep_kind != "manual" else minutes
        natural_due = now + timedelta(minutes=target)
        due_at = natural_due
        alarm_at = None
        if sleep_kind == "night":
            alarm_at = self.calendar_wake_alarm(self.context, now, natural_due)
            if alarm_at is not None and alarm_at < natural_due:
                due_at = alarm_at
                target = max(1, min(1440, round((due_at - now).total_seconds() / 60)))
        homeostasis_enabled = (
            bool(effective_settings.get("homeostasis_enabled", True))
            if isinstance(effective_settings, dict)
            else True
        )
        hom = clock.homeostasis(self.context, now=now) if homeostasis_enabled else None
        receipt = sleep_receipt(
            kind=sleep_kind,
            base_need_minutes=base_need,
            target_minutes=target,
            workload_score=profile["workload_score"],
            sleep_debt_minutes=profile["sleep_debt_minutes"],
            activity_engagement=hom.activity_engagement if hom is not None else None,
            allostatic_strain=hom.allostatic_strain if hom is not None else None,
        )
        work = RoleWorkSpec("sleep", self.context.key, request_id, due_at=due_at)
        checkpoint = "已按日程设置起床闹钟" if alarm_at is not None and due_at == alarm_at else ""
        resolved_label = default_sleep_title(sleep_kind) if label is None or not str(label).strip() else str(label)
        saved = self.app.role_life.add_activity(RoleActivity(identifier, self.owner.persona_id,
            self.context.scope, now, State.ACTIVE, description=resolved_label, checkpoint=checkpoint,
            work=work, sleep=receipt))
        from companion_v2.role_work.state.continuity import clear_life_lease
        clear_life_lease(self.runtime, self.context, at=now)
        if alarm_at is not None and due_at == alarm_at:
            self._mark_sleep_alarm_capped(saved.activity_id, alarm_at=due_at, natural_due_at=natural_due)
        if sleep_kind == "night":
            self._nudge_morning_plans_past_sleep_end(now, due_at, sleep_activity_id=saved.activity_id)
        self.app.notify()
        emitter = getattr(self.app, "emit_extension_event", None) or getattr(self.runtime, "emit_extension_event", None)
        if callable(emitter):
            try:
                emitter("role.state_changed", {
                    "kind": "sleep",
                    "asleep": True,
                    "is_sleeping": True,
                    "sleep_state": "sleeping",
                    "sleep_kind": sleep_kind,
                    "planned_wake_at": work.due_at.isoformat() if work.due_at else "",
                    "role_id": self.owner.persona_id,
                    "context_key": self.context.key,
                    "source": "role_life.sleep_start",
                })
            except Exception:
                pass
        return saved

    def _nudge_morning_plans_past_sleep_end(
        self,
        sleep_start: datetime,
        sleep_end: datetime,
        *,
        sleep_activity_id: str,
    ) -> int:
        """Nudge/trim auto-planned morning wake-up blocks overlapped by physical sleep variation.

        Never touches human-edited plans, fixed weekly schedules, reminders, recurring series,
        or evidence-backed commitments.
        """
        calendar = getattr(self.app, "calendar", None)
        if calendar is None or self.context is None or sleep_end <= sleep_start:
            return 0
        sleep_start_utc = sleep_start.astimezone(timezone.utc)
        sleep_end_utc = sleep_end.astimezone(timezone.utc)
        query_end = min(sleep_end_utc + timedelta(hours=6), sleep_start_utc + timedelta(days=2))
        try:
            page = calendar.occurrences(
                self.context,
                start=sleep_start_utc,
                end=query_end,
                kinds=("role_plan", "commitment"),
            )
        except TaskError:
            return 0
        parsed = []
        for item in page.get("items", ()):
            if item.get("state") != "accepted":
                continue
            try:
                occ_start = datetime.fromisoformat(item["start"]).astimezone(timezone.utc)
                occ_end = datetime.fromisoformat(item["end"]).astimezone(timezone.utc)
            except (KeyError, TypeError, ValueError):
                continue
            parsed.append((item, occ_start, occ_end))
        parsed.sort(key=lambda entry: (entry[1], entry[2], entry[0].get("id", "")))
        overlapping = [
            (item, occ_start, occ_end)
            for item, occ_start, occ_end in parsed
            if item.get("kind") == "role_plan" and sleep_start_utc < occ_start < sleep_end_utc
        ]
        if not overlapping:
            return 0
        try:
            calendar.access.check(self.context, "calendar.write")
        except TaskError:
            return 0
        adjusted = 0
        cursor_end = _ceil_minute_utc(sleep_end_utc)
        handled_ids: set[str] = set()
        for item, occ_start, occ_end in overlapping:
            rec_id = item.get("id")
            if not rec_id or rec_id in handled_ids:
                continue
            record = calendar.records.get(self.context, rec_id)
            if not _is_auto_planned_mutable_role_plan(record):
                continue
            handled_ids.add(rec_id)
            new_start = max(cursor_end, _ceil_minute_utc(sleep_end_utc))
            tz_name = record["schedule"]["timezone_name"]
            try:
                zone = ZoneInfo(tz_name)
                local_day_end = datetime.combine(
                    new_start.astimezone(zone).date() + timedelta(days=1),
                    time.min,
                    tzinfo=zone,
                ).astimezone(timezone.utc)
            except (KeyError, ValueError):
                local_day_end = new_start + timedelta(hours=6)
            later_starts = [
                other_start
                for other, other_start, _other_end in parsed
                if other.get("id") != rec_id
                and other.get("id") not in handled_ids
                and other_start >= occ_end
            ]
            next_boundary = min(later_starts, default=local_day_end)
            if local_day_end < next_boundary:
                next_boundary = local_day_end
            orig_minutes = int(record["duration_minutes"])
            trimmed_minutes = int((occ_end - new_start).total_seconds() // 60)
            if trimmed_minutes >= _MIN_TRIMMED_MORNING_PLAN_MINUTES and occ_end <= next_boundary:
                new_minutes = trimmed_minutes
            else:
                available_minutes = int((next_boundary - new_start).total_seconds() // 60)
                if available_minutes < _MIN_SHIFTED_MORNING_PLAN_MINUTES:
                    try:
                        calendar.command(
                            self.context,
                            identifier=rec_id,
                            action="cancel",
                            expected_revision=record["revision"],
                            operation_key=f"sleep-nudge-cancel:{sleep_activity_id}:{rec_id}",
                            sources=(),
                        )
                        adjusted += 1
                    except TaskError:
                        continue
                    continue
                new_minutes = min(orig_minutes, available_minutes)
            detail_text = (record.get("details") or {}).get("0") or record["detail"]
            updated_data = {
                "kind": "role_plan",
                "title": record["title"],
                "detail": detail_text,
                "schedule": json.loads(encode(Schedule(new_start, tz_name))),
                "duration_minutes": new_minutes,
                "presence": record.get("presence", ""),
            }
            try:
                calendar.command(
                    self.context,
                    identifier=rec_id,
                    action="revise",
                    expected_revision=record["revision"],
                    operation_key=f"sleep-nudge:{sleep_activity_id}:{rec_id}",
                    data=updated_data,
                    sources=(),
                    planning=record.get("planning"),
                )
            except TaskError:
                continue
            cursor_end = new_start + timedelta(minutes=new_minutes)
            adjusted += 1
        return adjusted

    def _start_due_nap(self, now):
        return self._start_due_nap_sleep(now, private_only=False)

    def _start_due_night_sleep(self, now):
        schedule_day, due = self._next_sleep_day, self._next_sleep
        if due is None or due > now or not self.app.life_runtime.owns_sleep_schedule(self):
            return False
        # Selecting the owner can refresh this routine or overlap another tick.
        # Keep the nominal day paired with the due time from that same scan.
        if (schedule_day, due) != (self._next_sleep_day, self._next_sleep):
            return False
        settings = self.settings
        timezone_id = settings["sleep_timezone"]
        bedtime = time.fromisoformat(settings["sleep_time"])
        variation = settings["sleep_variation_minutes"]
        window_minutes = settings["sleep_window_minutes"]
        if schedule_day is None:
            schedule_day, _ = next_bedtime_occurrence(due, self.owner, timezone_id, bedtime, variation)
        request_id = "daily-sleep-" + schedule_day.isoformat()
        closes_at = due + timedelta(minutes=window_minutes)
        if sleep_due_window_expired(now, due, window_minutes=window_minutes,
                                    sleep_minutes=settings["sleep_minutes"]):
            self._next_sleep_day, self._next_sleep = next_bedtime_occurrence(
                max(now, due) + timedelta(microseconds=1),
                self.owner, timezone_id, bedtime, variation, after_day=schedule_day,
            )
            self._next_wake = self._next_sleep + timedelta(minutes=settings["sleep_minutes"])
            return False
        if self.app.role_state.body_clock.night_sleep_covered(
                self.context, request_id, due_at=due, window_minutes=window_minutes,
                sleep_minutes=settings["sleep_minutes"]):
            self._next_sleep_day, self._next_sleep = next_bedtime_occurrence(
                max(now, due) + timedelta(microseconds=1),
                self.owner, timezone_id, bedtime, variation, after_day=schedule_day,
            )
            self._next_wake = self._next_sleep + timedelta(minutes=settings["sleep_minutes"])
            return False
        delta_after_due = max(0.0, (now - due).total_seconds() / 60.0)
        clock = self.app.role_state.body_clock
        if now < closes_at and not night_sleep_ready(
            clock.profile(self.context, now=now),
            base_need_minutes=settings["sleep_minutes"],
            delta_after_due_minutes=delta_after_due,
        ):
            return False
        if clock.private_chat_recently_active(
            self.context, now=now, quiet_minutes=ACTIVE_CHAT_SLEEP_QUIET_MINUTES
        ):
            return False
        effective_request_id = request_id
        try:
            prior = self.activity("sleep-" + digest([self.context.key, request_id]))
            if (prior.state is State.CANCELLED
                    and str(prior.checkpoint or "").startswith(TZ_RECONCILED_CHECKPOINT_PREFIX)):
                effective_request_id = f"{request_id}@{timezone_id}"
        except TaskError:
            pass
        self.start_sleep(effective_request_id, settings["sleep_minutes"], sleep_kind="night")
        self._next_sleep_day, self._next_sleep = next_bedtime_occurrence(
            max(now, due) + timedelta(microseconds=1),
            self.owner, timezone_id, bedtime, variation, after_day=schedule_day,
        )
        self._next_wake = self._next_sleep + timedelta(minutes=settings["sleep_minutes"])
        return True

    def _start_due_nap_sleep(self, now, *, private_only: bool = True):
        settings = self.settings
        if not settings or not settings.get("sleep_enabled"):
            return False
        if not self.app.life_runtime.owns_sleep_schedule(self):
            return False
        sleep_tz = ZoneInfo(settings["sleep_timezone"])
        local_now = now.astimezone(sleep_tz)
        local_minutes = local_now.hour * 60 + local_now.minute
        if not in_nap_window(local_minutes):
            return False
        clock = self.app.role_state.body_clock
        if clock.chat_active_for_nap(self.context, now=now, private_only=private_only) or clock.private_chat_recently_active(
            self.context, now=now, quiet_minutes=ACTIVE_CHAT_SLEEP_QUIET_MINUTES
        ):
            return False
        profile = clock.profile(self.context, now=now)
        homeostasis_enabled = bool(settings.get("homeostasis_enabled", True))
        bimodal_enabled = homeostasis_enabled and bool(settings.get("homeostasis_bimodal_nap_enabled", True))
        hom = clock.homeostasis(self.context, now=now) if homeostasis_enabled else None
        if not nap_ready(
            profile,
            local_minutes=local_minutes,
            allostatic_strain=hom.allostatic_strain if hom is not None else None,
            bimodal_enabled=bimodal_enabled,
            use_homeostasis=homeostasis_enabled,
        ):
            return False
        today = local_now.date().isoformat()
        if any(
            item.sleep
            and item.sleep.kind == "nap"
            and item.started_at.astimezone(sleep_tz).date().isoformat() == today
            for item in clock.episodes(self.context)
        ):
            return False
        self.start_sleep("daily-nap-" + today, 25, label=default_sleep_title("nap"), sleep_kind="nap")
        return True

    def wake(self, identifier, *, expected_revision, operation_id):
        self.authorize()
        a = self.activity(identifier)
        if a.state in (State.COMPLETED, State.CANCELLED):
            # A retry after a successful/failed transition must not turn into a
            # generic "command invalid"; the sleep is already over.
            return a
        if a.work.kind != "sleep" or self.app.now() <= a.started_at:
            raise TaskError("life_sleep_invalid", "sleep must actually have started before waking")
        now = self.app.now()
        receipt = a.sleep
        slept_seconds = actual_sleep_seconds(a, now)
        wall_seconds = max(0, round((now - a.started_at).total_seconds()))
        target_seconds = (
            receipt.target_minutes * 60
            if receipt is not None
            else max(60, round((a.work.due_at - a.started_at).total_seconds()))
        )
        is_brief_abort = (
            wall_seconds < 20 * 60
            and slept_seconds < 20 * 60
            and slept_seconds < target_seconds
            and (receipt is None or receipt.kind in ("manual", "night"))
        )
        end_state = State.CANCELLED if is_brief_abort else State.COMPLETED
        checkpoint = (
            "睡眠时间过短已提前结束，不计入欠睡"
            if is_brief_abort
            else "已醒来，梦境由独立任务记录"
        )
        saved = self.app.role_state.body_clock.finish(
            self.context, a, operation_id=operation_id,
            observed_at=now, checkpoint=checkpoint, state=end_state,
        )
        if saved.state is State.COMPLETED:
            self._reconcile_wake_schedule(self.context, (saved,), now)
        self._schedule_wake_state_refresh(self.context, now)
        self.app.notify()
        emitter = getattr(self.app, "emit_extension_event", None) or getattr(self.runtime, "emit_extension_event", None)
        if callable(emitter):
            try:
                emitter("role.state_changed", {
                    "kind": "sleep",
                    "asleep": False,
                    "is_sleeping": False,
                    "sleep_state": "awake",
                    "role_id": self.owner.persona_id,
                    "context_key": self.context.key,
                    "source": "role_life.wake",
                })
            except Exception:
                pass
        return saved

    def reading_unsettled(self, activity, *, scheduled=False):
        task_id = self.app.role_reader.task_id(self.context, activity)
        row = self.runtime.read_one("SELECT state FROM execution_tasks WHERE task_id = ?", (task_id,))
        if scheduled:
            # A terminal reading can no longer commit against the old activity
            # revision. The next slot can retry under a new identity.
            return row is not None and (row["state"] not in TERMINAL or row["state"] == "succeeded")
        return (row is not None and row["state"] not in ("failed", "cancelled", "expired", "dead_letter")
            or self.runtime.read_one("""SELECT 1 FROM model_calls WHERE task_id = ?
                AND state IN ('reserved','dispatched','unknown')""", (task_id,)) is not None)

    def start_reading(self, identifier, *, expected_revision, request_id, window=None):
        with self.runtime.transaction():
            saved = self.prepare_reading(identifier, expected_revision=expected_revision,
                                         request_id=request_id, window=window)
        self.launch(identifier, lambda: self._read(saved, window=window))
        return saved

    async def commit_reading_start(self, identifier, command):
        """Keep the reading owned from the start of the transaction through worker launch."""
        self._reading_starts[identifier] += 1
        work = asyncio.create_task(self.app._run_in_thread(command))

        def finish(done):
            try:
                if not done.cancelled() and done.exception() is None:
                    _, activity = done.result()
                    if activity is not None:
                        self.launch(identifier, lambda: self._read(activity))
            finally:
                self._reading_starts[identifier] -= 1
                if not self._reading_starts[identifier]:
                    del self._reading_starts[identifier]

        work.add_done_callback(finish)
        receipt, _ = await asyncio.shield(work)
        return receipt

    def reading_in_flight(self, identifier):
        return identifier in self._reading_starts or identifier in self._workers

    def prepare_reading(self, identifier, *, expected_revision, request_id, window=None):
        """Validate and persist the active span before starting its background worker."""
        self.authorize()
        if window is not None:
            require_window(self.app.calendar, self.context, window, self.app.now())
        a = self.activity(identifier)
        if a.work.kind != "reading":
            raise TaskError("life_reading_invalid", "select a reading activity")
        if a.state is State.PAUSED and self.reading_unsettled(a, scheduled=window is not None):
            raise TaskError("life_reading_unresolved", "the original reading must settle before another attempt")
        if self.app.role_state.body_clock.active(self.context, "sleep"):
            raise TaskError("life_sleeping", "wake the role before reading")
        if self.app.role_state.body_clock.active(self.context, "reading"):
            raise TaskError("life_reading_active", "another reading is already running")
        record = require(self.app.role_journal.sources.read(a.work.source, resolved=self.context.actor,
            capability="role.reading.record", observed_at=self.app.now(), authorizer=self.app.tasks.identity))
        if record.content_hash != a.work.content_hash or digest(record.payload) != a.work.content_hash:
            raise TaskError("reading_source_changed", "reading must retain its original text")
        work = replace(a.work, request_id=request_id)
        return self.app.role_life.transition_activity(identifier, owner=self.owner, expected_revision=expected_revision,
            state=State.ACTIVE, operation_id="read-start-" + digest([self.context.key, request_id]),
            observed_at=self.app.now(), work=work, checkpoint="正在阅读实际提供的片段")

    async def _read(self, activity, *, window=None):
        result = None
        try:
            await self.preflight()
            result = await self.app.role_reader.consume(self.context, activity,
                role_instruction=self.instruction, window=window,
                previous_chars=(self.settings or {}).get("reading_previous_chars", 0))
            return result
        finally:
            current = self.activity(activity.activity_id)
            if current.state is State.ACTIVE:
                code = (result.failure.code if result and result.failure else
                        result.unwrap().task.state if result else "interrupted")
                self.app.role_life.transition_activity(current.activity_id, owner=self.owner,
                    expected_revision=current.revision, state=State.PAUSED,
                    operation_id="read-pause-" + digest([current.activity_id, current.work.request_id]),
                    observed_at=self.app.now(), checkpoint=code)

    async def derive(self, target, event, *, automatic=True):
        """Extract journal derivatives only when inline derivation did not already persist them."""
        if automatic and (not self.settings or not self.settings["derive_enabled"]):
            return None
        await self.preflight()
        entry = self.app.role_journal.get(target.key)
        existing = self.app.role_journal.derivatives(target.key, _validated_entry=entry)
        if existing:
            return None
        event = self.event("derive-" + digest(entry.reference), "独立提取已保存的私人书写索引。", at=entry.updated_at)
        result = await self.app.journal_writer.derive(self.context, event, entry.reference,
            role_instruction=self.instruction, request_id="life-derive-" + digest(entry.reference))
        self.results["derive"] = result
        return result

    async def diary(self, *, local_date=None, retry_of=None, request_id=None, regenerate=False):
        await self.preflight()
        zone = self.settings["timezone"]
        today_local = self.app.now().astimezone(ZoneInfo(zone)).date().isoformat()
        if local_date is not None:
            if type(local_date) is not str:
                return Outcome.failed("journal_date_invalid", "invalid local_date format")
            try:
                date.fromisoformat(local_date)
            except ValueError:
                return Outcome.failed("journal_date_invalid", "invalid local_date format")
        day = local_date or today_local
        if day < today_local:
            trigger_text = f"回想起 {day} 那一天的片段与心绪，想补写下 {day} 的私人日记。"
        else:
            trigger_text = "夜深安静下来了，想写下今天的私人日记。"
        event = self.event("diary-" + day, trigger_text)
        result = await self.app.journal_triggers.daily(self.context, event, local_date=day, timezone=zone,
            regenerate=regenerate, role_instruction=self.instruction, retry_of=retry_of, retry_id=request_id if retry_of else None)
        if result.is_success and result.unwrap().state == "written":
            target = self.app.journal_triggers.target(self.context, JournalKind.DIARY, day, zone)
            await self.derive(target, event)
        return result

    async def dream(self, activity, *, retry_of=None, request_id=None):
        await self.preflight()
        if not self.settings.get("dream_enabled", True):
            return Outcome.success(JournalTriggerReceipt(None, "disabled"))
        manual = request_id is not None
        if not manual and retry_of is None:
            existing = await asyncio.to_thread(self._existing_dream_receipt, activity)
            if existing is not None:
                return Outcome.success(existing)
        zone = self.settings["timezone"]
        event = await asyncio.to_thread(
            self.event,
            "sleep-completed-" + activity.activity_id,
            "刚睡醒，趁着梦里的光影与余温还没散，记下刚才的梦或醒来一瞬的感受。",
            at=activity.updated_at,
        )
        result = await self.app.journal_triggers.sleep_completed(self.context, event,
            started_at=activity.started_at, completed_at=activity.updated_at, timezone=zone,
            activity_ref=VersionRef(activity.activity_id, activity.revision), regenerate=manual,
            role_instruction=self.instruction, retry_of=retry_of, retry_id=request_id if retry_of else None)
        if result.is_success and result.unwrap().state == "written":
            target = self.app.journal_triggers.target(self.context, JournalKind.DREAM,
                activity.updated_at.astimezone(ZoneInfo(zone)).date().isoformat(), zone)
            await self.derive(target, event)
            push_items = self._record_post_wake_dream_feedback(activity, target)
            await self._push_dream_fragments(push_items, local_date=target.key.local_date)
        return result

    async def _push_dream_fragments(self, items, *, local_date: str):
        """Push grounded post-wake dream derivative snippets to external memory (fail-open)."""
        if not items:
            return
        port = getattr(self.app, "memory_push", None)
        if port is None:
            writer = getattr(self.app, "journal_writer", None)
            port = getattr(writer, "memory_push", None) if writer is not None else None
        if port is None:
            return
        from companion_v2.capabilities.memory_push import build_dream_fragment_push_record, push_memory
        for item in items:
            record = build_dream_fragment_push_record(
                self.context,
                fragment_id=item["fragment_id"],
                text=item["text"],
                local_date=local_date,
                valence=item["valence"],
                occurred_at=item["occurred_at"],
            )
            if record is not None:
                await push_memory(port, record)

    def _record_post_wake_dream_feedback(self, activity, target):
        """Compute bounded post-wake energy_delta (-8..+8) without dream-feeds-dream echo."""
        push_items = []
        try:
            pool = DreamFragmentPool(self.runtime)
            owner = dream_owner_key(self.context)
            now = self.app.now()
            active = pool.list_active(owner, at=now, exclude_dream_echo=True)
            if active:
                avg_valence = sum(item.valence for item in active[:4]) / min(4, len(active))
            else:
                avg_valence = read_role_mood_valence(self.runtime, self.context)
            receipt = getattr(activity, "sleep", None)
            sleep_quality = (
                (receipt.quality_min + receipt.quality_max) / 2.0
                if receipt is not None else None
            )
            interruptions = receipt.interruptions if receipt is not None else 0
            afterglow_mode = (self.settings or {}).get("dream_afterglow_mode", "auto")
            recall_clarity = "partial"
            try:
                entry = self.app.role_journal.get(target.key)
                matching_scope = entry is not None and entry.draft.context.scope == self.context.scope
                if matching_scope and entry.draft.recall is not None:
                    recall_clarity = entry.draft.recall.value
                derivatives = (self.app.role_journal.derivatives(target.key, _validated_entry=entry)
                               if matching_scope else None)
                if derivatives is not None:
                    for raw_frag in derivatives.material.dream_fragments:
                        cleaned = sanitize_fragment_text(raw_frag)
                        if cleaned:
                            push_items.append({
                                "fragment_id": "df-" + digest([owner, target.key.local_date, cleaned.casefold()])[:24],
                                "text": cleaned,
                                "valence": round(max(-1.0, min(1.0, float(avg_valence))), 4),
                                "occurred_at": now.isoformat(),
                            })
            except (NameError, UnboundLocalError):
                raise
            except Exception:
                pass
            effect = compute_dream_energy_delta(
                sleep_quality=sleep_quality,
                dream_valence=avg_valence,
                recall_clarity=recall_clarity,
                afterglow_mode=afterglow_mode,
                interruptions=interruptions,
                at=now,
            )
            pool.record_post_wake_effect(owner, effect)
        except (NameError, UnboundLocalError):
            raise
        except Exception:
            pass
        return tuple(push_items)

    def post_wake_energy_effect(self):
        """Read the latest bounded post-wake dream energy_delta (-8..+8) for this role."""
        if self.context is None:
            return None
        return DreamFragmentPool(self.runtime).latest_post_wake_effect(dream_owner_key(self.context))

    def apply_post_wake_energy(self, current_energy: int | None) -> int | None:
        effect = self.post_wake_energy_effect()
        if effect is None:
            return current_energy
        return apply_post_wake_energy_delta(current_energy, effect.energy_delta)

    def launch(self, key, factory, *, timeout_seconds=None):
        if self._closed or key in self._workers:
            return False
        async def execute():
            try:
                work = factory()
                return (await asyncio.wait_for(work, timeout=timeout_seconds)
                        if timeout_seconds is not None else await work)
            except asyncio.TimeoutError:
                return Outcome.failed("life_wake_timeout", "scheduled wake did not finish before its deadline")
            except TaskError as error:
                return Outcome.failed(error.code, str(error))
            except Exception:
                return Outcome.failed("life_execution_failed", "routine stopped; inspect its recorded outcome")
        self._workers[key] = asyncio.create_task(execute(), name="companion:life:" + key)
        def collect(done):
            if timeout_seconds is not None and self._workers.get(key) is done:
                self._workers.pop(key, None)
                if not done.cancelled():
                    exc = done.exception()
                    if exc is not None:
                        self._record_worker_error(key, exc)
                    else:
                        self._record_worker_result(key, done.result())
            self.app.notify()
        self._workers[key].add_done_callback(collect)
        return True

    def advance(self):
        if self.context is None or self._closed:
            return
        reap_done_workers(
            self._workers,
            on_result=lambda key, _worker, result: self._record_worker_result(key, result),
            on_error=lambda key, _worker, exc: self._record_worker_error(key, exc),
            label="life_routine",
        )
        if self.instruction is None or self._retired:
            return
        try:
            coordinator = getattr(self.app, "life_runtime", None)
            if coordinator is not None and hasattr(coordinator, "refresh_once_in_tick"):
                coordinator.refresh_once_in_tick(self)
            else:
                self.refresh()
            if not self.settings or not self.settings["enabled"]:
                return
            self.authorize()
            now = self.app.now()
            resumed = self.app.role_state.body_clock.resume_due(self.context, observed_at=now)
            completed_resumed = tuple(item for item in resumed if item.state is State.COMPLETED)
            if completed_resumed:
                self._reconcile_wake_schedule(self.context, completed_resumed, now)
                self._schedule_wake_state_refresh(self.context, now)
            self.sync_active_sleep_alarm(self.context, now)
            for sleeping in self.app.role_state.body_clock.active(self.context, "sleep"):
                wake_key = self.wake_key(sleeping)
                if sleeping.work.due_at <= now and self.should_attempt_wake(wake_key, now):
                    self.prepare_wake_retry(wake_key)
                    self.launch(wake_key, self._wake_shared_due, timeout_seconds=30)
            active_records = self.active_activities()
            for a in active_records:
                if (a.work.kind == "reading" and a.state is State.ACTIVE
                        and not self.reading_in_flight(a.activity_id)):
                    # A restart has no in-memory reading call. Never turn elapsed time into a completion.
                    self.app.role_life.transition_activity(a.activity_id, owner=self.owner, expected_revision=a.revision,
                        state=State.PAUSED, operation_id="recover-reading-" + digest([a.activity_id, a.revision]),
                        observed_at=now, checkpoint="interrupted; inspect the original model result before retrying")
            for a in self.recent_completed_sleeps(now=now):
                if a.activity_id in self._dreams:
                    continue
                if self.dream_already_handled(a):
                    self._dreams.add(a.activity_id)
                    continue
                self._dreams.add(a.activity_id)
                self.launch(a.activity_id, lambda a=a: self.dream(a))
            pending_sleep = self.app.role_state.body_clock.pending_sleep(self.context)
            busy = self._workers or bool(active_records) or pending_sleep
            if not busy and self._start_due_night_sleep(now):
                return
            if not busy and self._start_due_nap_sleep(now):
                return
            if not busy and not self.in_bedtime_quiet_window(now):
                self.advance_calendar_work(None, now)
        except (TaskError, ValueError, KeyError) as error:
            self.failure_code = error.code if isinstance(error, TaskError) else "life_configuration_invalid"
            self.cancel_running()

    def advance_calendar_work(self, records, now):
        if self.in_bedtime_quiet_window(now):
            return
        if self._next_calendar_work is not None and now < self._next_calendar_work:
            return
        self._next_calendar_work = now + timedelta(seconds=20)
        context, calendar = self.context, self.app.calendar
        if self.app.state_maintenance.foreground_busy(context):
            return
        settings, _ = self.app.role_state.settings(context)
        if not settings["calendar_enabled"]:
            self.next_reading_at = None
            return
        pending = {}
        if self.settings["reading_enabled"] and READ_KIND in self.app.gateway.router.profiles:
            candidate_records = self.pending_reading_activities() if records is None else records
            for activity in sorted(candidate_records, key=lambda a: (a.started_at, a.activity_id)):
                if activity.work.kind != "reading" or activity.state not in (State.PLANNED, State.PAUSED):
                    continue
                source = activity.work.source
                if source not in pending or activity.work.start_offset < pending[source].work.start_offset:
                    pending[source] = activity
        writer = self.app.scheduled_authoring
        if not pending:
            self.next_reading_at = None
            if writer is None:
                return
        page = calendar.occurrences(context, start=now, end=now + timedelta(days=7, hours=1),
                                    kinds=("role_plan", "commitment"), diagnostics=True)
        self.next_reading_at = next((item["start"] for item in page["items"]
            if pending and item["start"] > stamp(now) and routine_for(item) == "reading"), None)
        current = [item for item in page["items"]
                   if item["state"] == "accepted" and item["start"] <= stamp(now)]
        # Leave an overlapping commitment its time, without letting an unrelated
        # role_plan suppress an explicitly scheduled reading or writing slot.
        if page["scan_truncated"] or any(item.get("kind") == "commitment" for item in current):
            current = []
        else:
            current = [item for item in current if routine_for(item) is not None]
        writing = any(key.startswith("writing:") for other in self.app.life_runtime.routines.values()
                      if other.owner == self.owner for key in other._workers)
        if writing or self.app.role_state.body_clock.active(context, "reading"):
            return
        if writer is not None:
            for item in current:
                if routine_for(item) != "writing":
                    continue
                key = "writing:" + item["id"] + ":" + str(item["sequence"])
                prior = self.results.get(key)
                retryable_prior = (
                    prior is not None
                    and getattr(prior, "failure", None) is not None
                    and getattr(writer, "is_retryable_failure", lambda _: False)(prior.failure.code)
                )
                if ((prior is None or retryable_prior)
                        and datetime.fromisoformat(item["end"]) - now >= timedelta(minutes=1)
                        and writer.ready(context, item)):
                    self.results.pop(key, None)
                    self.launch(key, lambda: writer.run(self, item))
                    return
        if (writer is not None and (self._next_writing_plan_check is None or now >= self._next_writing_plan_check)
                and not any(routine_for(item) == "writing" and item["start"] > stamp(now)
                            for item in page["items"])
                and not any(routine_for(item) == "writing" for item in current)):
            self._next_writing_plan_check = now + timedelta(minutes=10)
            planned = writer.plan_continuation(context, now, settings, page,
                                                sleep_plan=(self._next_sleep, self._next_wake))
            # A new role plan can occupy a gap the reading scan just saw.
            if planned and pending:
                page = calendar.occurrences(context, start=now, end=now + timedelta(days=7, hours=1),
                                            kinds=("role_plan", "commitment"), diagnostics=True)
        if not pending:
            return
        ready = [a for a in pending.values() if a.state is State.PLANNED or not self.reading_unsettled(a, scheduled=True)]
        if not ready:
            return
        for item in current:
            if routine_for(item) != "reading":
                continue
            start = datetime.fromisoformat(item["start"])
            queued = next((a for a in ready if a.started_at <= start
                           and (a.state is State.PLANNED or a.updated_at < start)), None)
            if (queued is None or datetime.fromisoformat(item["end"]) - now < timedelta(seconds=30)
                    or self.app.gateway.ledger.background_deferral(context, READ_KIND, at=now)):
                continue
            try:
                self.start_reading(queued.activity_id, expected_revision=queued.revision,
                    request_id="scheduled-read-" + digest([queued.activity_id, queued.revision]),
                    window=item)
            except TaskError as error:
                if error.code not in ("source_revoked", "source_expired", "source_audience_denied", "source_audience_mismatch"):
                    raise
                self.app.role_life.transition_activity(queued.activity_id, owner=self.owner,
                    expected_revision=queued.revision, state=State.CANCELLED,
                    operation_id="unavailable-reading-" + digest([queued.activity_id, queued.revision]),
                    observed_at=now, checkpoint=error.code)
            return
        if (self.next_reading_at is None and not page["scan_truncated"] and not page["occurrences_truncated"]):
            from .timezone_policy import effective_planning_timezone
            effective_tz = effective_planning_timezone(self.app.runtime, settings["planning_timezone"], context=context)
            self.next_reading_at = reserve_routine_slot(calendar, context, routine="reading",
                timezone=effective_tz, now=now, items=page["items"],
                sleep_plan=(self._next_sleep, self._next_wake))

    async def _wake_shared_due(self):
        await self.preflight()
        def finish():
            now = self.app.now()
            completed = self.app.role_state.body_clock.finish_due(
                self.context,
                allow_oversleep=lambda activity: self.should_allow_oversleep(self.context, activity, now),
            )
            if completed:
                self._reconcile_wake_schedule(self.context, completed, now)
                self._schedule_wake_state_refresh(self.context, now)

        await asyncio.to_thread(finish)
        self.app.notify()
        return Outcome.success({"state": "sleep_timer_checked"})

    @property
    def active_handles(self):
        return tuple("life-" + key for key in self._workers)

    def cancel_running(self):
        for worker in tuple(self._workers.values()):
            worker.cancel()

    async def close(self):
        self._closed = True
        self.cancel_running()
        if self._workers:
            await asyncio.wait(tuple(self._workers.values()), timeout=0.25)
        for key, worker in tuple(self._workers.items()):
            if worker.done():
                if not worker.cancelled():
                    worker.exception()
                del self._workers[key]


def _cancel_foreign_timezone_plans(app, context, *, effective_tz: str, now: datetime) -> int:
    calendar = getattr(app, "calendar", None)
    if calendar is None:
        return 0
    records = getattr(calendar, "records", None)
    finder = getattr(records, "foreign_timezone_same_day_plans", None) or getattr(
        records, "in_progress_foreign_timezone_daily_plans", None
    )
    if not callable(finder):
        return 0
    try:
        foreign = finder(context, at=now, effective_tz=effective_tz)
    except Exception:
        return 0
    cancelled = 0
    for item in foreign:
        try:
            calendar.command(
                context,
                identifier=item["id"],
                action="cancel",
                expected_revision=item["revision"],
                operation_key="tz-switch-cancel:" + effective_tz + ":" + item["id"] + ":" + str(item["revision"]),
                sources=item.get("sources") or (),
            )
            cancelled += 1
        except Exception:
            continue
    return cancelled


def reconcile_role_timezone_change(app, context, *, now: datetime | None = None) -> dict:
    """Reconcile schedules, state freshness, and RoleLifeRuntime immediately after a timezone change."""
    from .timezone_policy import resolve_role_timezone_policy

    if app is None or context is None:
        return {"cancelled": 0, "refreshed": 0, "state_stale": False}
    at = now if now is not None else app.now()
    policy = resolve_role_timezone_policy(app.runtime, context)
    effective_tz = policy.effective_role_timezone
    cancelled = _cancel_foreign_timezone_plans(app, context, effective_tz=effective_tz, now=at)
    planner = getattr(app, "calendar_planning", None)
    invalidate = getattr(planner, "invalidate", None)
    if callable(invalidate):
        try:
            invalidate(context)
        except Exception:
            pass
    state_stale = False
    maintenance = getattr(app, "state_maintenance", None)
    marker = getattr(maintenance, "mark_state_stale", None)
    if callable(marker):
        try:
            state_stale = bool(marker(context, reason="timezone_changed", at=at))
        except Exception:
            state_stale = False
    refreshed = 0
    life_runtime = getattr(app, "life_runtime", None)
    routines = getattr(life_runtime, "routines", None)
    if isinstance(routines, dict):
        scope = getattr(context, "scope", None)
        role = getattr(getattr(context, "role_binding", None), "role", None)
        target_owner = (
            RoleOwnerRef(scope.installation_id, scope.bot_id, role.subject_id)
            if scope is not None and role is not None and getattr(scope, "bot_id", None)
            else None
        )
        for routine in tuple(dict.fromkeys(routines.values())):
            if routine._closed or routine._retired or routine.instruction is None:
                continue
            if target_owner is not None and routine.owner != target_owner:
                continue
            try:
                routine._next_writing_plan_check = None
                routine.next_reading_at = None
                routine.refresh()
                refreshed += 1
            except Exception:
                continue
    return {
        "effective_timezone": effective_tz,
        "timezone_mode": policy.effective_mode,
        "cancelled": cancelled,
        "refreshed": refreshed,
        "state_stale": state_stale,
    }


def reconcile_installation_timezone_change(app, *, now: datetime | None = None) -> int:
    """Reconcile all bound roles after installation-wide ``quiet_timezone`` changes."""
    from .timezone_policy import resolve_role_timezone_policy

    if app is None:
        return 0
    at = now if now is not None else app.now()
    seen_roles = set()
    contexts = []
    life_runtime = getattr(app, "life_runtime", None)
    for routine in tuple(dict.fromkeys((getattr(life_runtime, "routines", None) or {}).values())):
        ctx = getattr(routine, "context", None)
        if ctx is None or routine._closed or routine._retired:
            continue
        role_id = getattr(getattr(getattr(ctx, "role_binding", None), "role", None), "subject_id", None)
        key = (getattr(ctx.scope, "bot_id", None), role_id)
        if key not in seen_roles:
            seen_roles.add(key)
            contexts.append(ctx)
    maintenance = getattr(app, "state_maintenance", None)
    for binding in tuple((getattr(maintenance, "bindings", None) or {}).values()):
        ctx = binding[0] if binding else None
        if ctx is None:
            continue
        role_id = getattr(getattr(getattr(ctx, "role_binding", None), "role", None), "subject_id", None)
        key = (getattr(ctx.scope, "bot_id", None), role_id)
        if key not in seen_roles:
            seen_roles.add(key)
            contexts.append(ctx)
    reconciled = 0
    for ctx in contexts:
        try:
            policy = resolve_role_timezone_policy(app.runtime, ctx)
            if policy.effective_mode == "follow_user":
                reconcile_role_timezone_change(app, ctx, now=at)
                reconciled += 1
        except Exception:
            continue
    return reconciled
