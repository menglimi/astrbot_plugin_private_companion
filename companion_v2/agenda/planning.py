"""Original-role planning on the shared background supervisor and calendar owner."""

import asyncio
from datetime import datetime, timedelta, timezone
import json
import logging
import re
from zoneinfo import ZoneInfo

from companion_v2.configuration.models import ConfigurationError
from companion_v2.execution.models import encode_prompt
from companion_v2.conversation.foreground import BackgroundPromptTrigger, PromptMaterial, PromptRequest, SealedForegroundContext
from companion_v2.execution.models import (Lane, ProviderBinding, SideEffect, TaskContext, TaskDefinition,
    TaskError, TaskRegistration, TaskResult, TaskSpec, digest, encode, require, stamp)
from companion_v2.execution.runner import ExactTaskRunner
from companion_v2.execution.sap_json_repair import validate_against_schema_hint
from companion_v2.execution.service import outcome
from companion_v2.foundation.refs import OperationRef, ScopeKind, VersionRef
from companion_v2.foundation.worker_reaping import reap_done_workers
from companion_v2.identity_policy.interventions import (CALENDAR_INTERVENTION,
    REST_WAKE_INTERVENTION, require_capability)
from companion_v2.model_gateway.failures import (
    ConfigErrorBackoff,
    is_permanent_model_config_error,
    routing_change_signature,
)
from companion_v2.model_gateway.models import ModelTaskProfile
from companion_v2.model_gateway.service import (
    BackgroundValidationError,
    MAX_BACKGROUND_VALIDATION_RETRIES,
)
from companion_v2.role_work.background_prefix import (
    BACKGROUND_ROLE_WORK_SYSTEM_INSTRUCTION,
    BACKGROUND_ROLE_WORK_TASK_PROMPT,
    split_background_role_instruction,
)
from companion_v2.role_work.life.body_clock import classify_calendar_alarm as _classify_calendar_alarm
from companion_v2.role_work.state.continuity import (
    read_active_life_lease,
)
from companion_v2.role_work.state.ownership import role_schedule_key
from companion_v2.storage.models import OperationState
from companion_v2.storage.repositories import OperationRepository
from companion_v2.storage.versioned_records import owner_key
from .planning_config import (
    PLANNING_DENSITY_BALANCED,
    SCHEDULE_MODE_ORCHESTRATED,
    configured_weather_location,
    planning_values,
    resolve_planning_timezone,
)
from .planning_inputs import capture, validate
from . import planning_observation
from .planning_output import (
    INSTRUCTION,
    INTERVENTION_INSTRUCTION,
    SHARE_SEED_INSTRUCTION,
    WEEKLY_SCHEDULE_INSTRUCTION,
    decode as decode_planning_output,
    evaluate_daily_plan_quality,
    mode_instruction,
    normalize_activity_kind,
    parse_output,
    planning_schema_hint,
    themes_similar,
)
from .models import AgendaError
from .weekly_sync import sync_daily_weekly_schedule
logger = logging.getLogger(__name__)


KIND = "calendar.plan"
OWNER = "calendar.planning"
PLANNING_BUDGET_SECONDS = 180
PLANNING_MARGIN_SECONDS = 30
PLANNING_PROVIDER_TIMEOUT_SECONDS = PLANNING_BUDGET_SECONDS - PLANNING_MARGIN_SECONDS


AUTO_REFINE_DETAILED_MIN_CHARS = 24
AUTO_REFINE_STALE_PLAN_MINUTES = 90
_MEAL_BLOCK_TITLE_RE = re.compile(r"早饭|早餐|午饭|午餐|晚饭|晚餐|食堂|用餐|吃饭")
_POST_MEAL_TITLE_RE = re.compile(r"饭后|餐后|吃完|用完餐")
_SATED_REFINE_SUPPRESS_WINDOW = timedelta(minutes=90)


def _is_meal_block(item, series) -> bool:
    for entry in (item, series):
        planning = entry.get("planning")
        if isinstance(planning, dict):
            kind = normalize_activity_kind(planning.get("activity_kind"))
            if kind:
                return kind == "meal"
    presence = str(item.get("presence") or series.get("presence") or "").strip()
    if presence == "用餐中":
        return True
    title = str(item.get("title") or series.get("title") or "").strip()
    return bool(_MEAL_BLOCK_TITLE_RE.search(title)) and not bool(_POST_MEAL_TITLE_RE.search(title))


def planning_profile(provider, *, max_output_tokens=4096,
                     timeout_seconds=PLANNING_PROVIDER_TIMEOUT_SECONDS,
                     reasoning_policy="off"):
    return ModelTaskProfile(KIND, Lane.BACKGROUND, provider,
        BACKGROUND_ROLE_WORK_TASK_PROMPT,
        max_output_tokens=max_output_tokens, timeout_seconds=timeout_seconds,
        reasoning_policy=reasoning_policy)


PLANNING_CONTEXT_DEDUP_WINDOW_MINUTES = 15


def _strip_volatile_planning_fields(value):
    if isinstance(value, dict):
        return {
            key: _strip_volatile_planning_fields(item)
            for key, item in value.items()
            if key not in ("now", "local_now", "local_time", "minutes_until_midnight", "at")
        }
    if isinstance(value, list):
        return [_strip_volatile_planning_fields(item) for item in value]
    return value


def _planning_context_hash(role_key, mode, job):
    occurrence = job.get("occurrence")
    occurrence_key = (
        (occurrence.get("id"), occurrence.get("sequence"))
        if isinstance(occurrence, dict)
        else None
    )
    return digest([
        role_key,
        mode,
        bool(job.get("intervention", False)),
        occurrence_key,
        _strip_volatile_planning_fields(job.get("material")),
    ])


def _planning_context_dedup_key(role_key, mode, context_hash, at):
    bucket = int(at.astimezone(timezone.utc).timestamp()) // (PLANNING_CONTEXT_DEDUP_WINDOW_MINUTES * 60)
    return "calendar.context-dedup.v1:" + digest([role_key, mode, context_hash, bucket])


class CalendarPlanning:
    def __init__(self, runtime, *, weather_port=None):
        self.runtime = runtime
        self.weather_port = weather_port
        self.operations = OperationRepository(runtime)
        self.pending, self.workers, self.results, self.next_checks = {}, {}, {}, {}
        self._weekly_sync_next_checks = {}
        self._config_backoff = ConfigErrorBackoff(base_seconds=300, max_seconds=3600, log_interval_seconds=3600)
        self.committed = set()
        self.invocations = set()
        self.closed, self.cursor = False, 0
        self.legacy_contexts = {}
        self.registrations = (TaskRegistration(TaskDefinition(KIND, OWNER, "calendar.write", Lane.BACKGROUND,
            side_effect=SideEffect.LOCAL, binding=ProviderBinding(OWNER, "local", "1", "planning-1"),
            timeout_seconds=PLANNING_BUDGET_SECONDS, max_attempts=1, concurrency=1), self.validate),)

    def attach(self, app):
        self.app, self.tasks, self.gateway = app, app.tasks, app.gateway
        self.legacy_contexts = self._load_legacy_contexts()
        self.runner = ExactTaskRunner(self.tasks, frozenset({KIND}), self.generate, waiting=app.background_waiting)

    def _load_legacy_contexts(self):
        contexts = {}
        for row in self.runtime.read_all("SELECT record_json FROM execution_tasks WHERE kind = ?", (KIND,)):
            try:
                context = TaskContext.restore(json.loads(row["record_json"])["spec"]["context"])
                role_key = self.app.calendar.records.role_key(context)
            except (KeyError, TypeError, ValueError):
                continue
            contexts.setdefault(role_key, []).append(context)
        return {key: tuple(values) for key, values in contexts.items()}

    def _base_identifier(self, context, slot):
        return "calendar-plan-" + digest([self.app.calendar.records.role_key(context), slot])

    def _legacy_identifier(self, context, slot, *, connection=None):
        base = "calendar-plan-" + digest([owner_key(context), slot])
        key = "calendar.admission.v1:" + base
        if connection is None:
            row = self.runtime.read_one("SELECT value FROM runtime_metadata WHERE key = ?", (key,))
        else:
            row = connection.execute("SELECT value FROM runtime_metadata WHERE key = ?", (key,)).fetchone()
        count = json.loads(row["value"])["count"] if row else 0
        return base + (":admission:" + str(count) if count else "")

    def identifier(self, context, slot, *, connection=None):
        base = self._base_identifier(context, slot)
        if connection is None:
            row = self.runtime.read_one("SELECT value FROM runtime_metadata WHERE key = ?",
                                        ("calendar.admission.v1:" + base,))
        else:
            row = connection.execute("SELECT value FROM runtime_metadata WHERE key = ?",
                                     ("calendar.admission.v1:" + base,)).fetchone()
        count = json.loads(row["value"])["count"] if row else 0
        return base + (":admission:" + str(count) if count else "")

    def _role_bindings(self):
        groups = {}
        for context, instruction, guard in self.app.state_maintenance.bindings.values():
            role_key = self.app.calendar.records.role_key(context)
            groups.setdefault(role_key, []).append((context, instruction, guard))
        return groups

    def _role_anchor(self, bindings):
        by_context = {item[0].key: item for item in bindings}
        if bindings:
            row = self.runtime.read_one("SELECT context_json FROM role_state_schedules WHERE context_key = ?",
                                        (role_schedule_key(bindings[0][0]),))
            if row is not None:
                try:
                    anchor = TaskContext.restore(json.loads(row["context_json"]))
                    if anchor.key in by_context:
                        return by_context[anchor.key]
                except (KeyError, TypeError, ValueError):
                    pass
        return min(bindings, key=lambda item: item[0].key)

    def _set_result(self, context, result):
        role_key = self.app.calendar.records.role_key(context)
        result = planning_observation.save_result(self, context, result)
        self.results[role_key] = result
        for bound, _, _ in self._role_bindings().get(role_key, ()):
            self.results[bound.key] = result

    def _routing_signature(self):
        return routing_change_signature(getattr(self, "app", None))

    def invalidate(self, context):
        role_key = self.app.calendar.records.role_key(context)
        self.next_checks.pop(role_key, None)
        self._config_backoff.clear(role_key)
        weekly_checks = getattr(self, "_weekly_sync_next_checks", None)
        if isinstance(weekly_checks, dict):
            weekly_checks.pop(role_key, None)
        for bound, _, _ in self._role_bindings().get(role_key, ()):
            self.next_checks.pop(bound.key, None)
            if isinstance(weekly_checks, dict):
                weekly_checks.pop(bound.key, None)
        self.next_checks.pop(context.key, None)
        if isinstance(weekly_checks, dict):
            weekly_checks.pop(context.key, None)

    def sync_weekly_schedule(self, context, *, at=None):
        """Synchronize today's configured fixed weekly schedule without any LLM calls."""
        return sync_daily_weekly_schedule(self.app, context, at=self.tasks.now() if at is None else at)

    def _best_effort_weekly_sync(self, context):
        if self.closed:
            return None
        try:
            return self.sync_weekly_schedule(context)
        except (TaskError, AgendaError, ConfigurationError, ValueError) as error:
            if getattr(error, "code", None) in ("supervisor_fenced", "supervisor_generation_conflict"):
                raise
            return None

    def _role_planning_in_flight(self, role_key):
        if role_key in getattr(self, "workers", ()):
            return True
        for job in tuple(getattr(self, "pending", {}).values()):
            job_context = job.get("context") if isinstance(job, dict) else None
            if job_context is not None and self.app.calendar.records.role_key(job_context) == role_key:
                return True
        return False

    def _weekly_sync_due(self, role_key, role_bindings, at):
        if self._role_planning_in_flight(role_key):
            return False
        checks = getattr(self, "_weekly_sync_next_checks", None)
        if isinstance(checks, dict) and (checks.get(role_key) or at) > at:
            return False
        backoff = getattr(self, "_config_backoff", None)
        in_llm_backoff = backoff is not None and backoff.blocked_until(role_key, at) is not None
        if not in_llm_backoff and (self._next_check(role_key, role_bindings) or at) > at:
            return False
        return True

    def _sync_due_weekly_schedules(self, roles):
        if self.closed or not roles:
            return
        checks = getattr(self, "_weekly_sync_next_checks", None)
        if not isinstance(checks, dict):
            checks = {}
            self._weekly_sync_next_checks = checks
        cursor = getattr(self, "cursor", 0)
        for offset in range(min(16, len(roles))):
            index = (cursor + offset) % len(roles)
            role_key, role_bindings = roles[index]
            context, _instruction, _ = self._role_anchor(role_bindings)
            at = self.tasks.now()
            if not self._weekly_sync_due(role_key, role_bindings, at):
                continue
            checks[role_key] = at + timedelta(seconds=30)
            if self.app.state_maintenance.foreground_busy(context):
                continue
            self._best_effort_weekly_sync(context)

    def _next_check(self, role_key, bindings):
        candidates = [self.next_checks.get(role_key)]
        candidates.extend(self.next_checks.get(context.key) for context, _, _ in bindings)
        return max((item for item in candidates if item is not None), default=None)

    def _set_next_check(self, role_key, bindings, at, *, deadline=None):
        target = at + timedelta(seconds=30) if deadline is None else deadline
        self.next_checks[role_key] = target
        for context, _, _ in bindings:
            self.next_checks[context.key] = target

    def _record_config_backoff(self, role_key, bindings, at, code):
        retry_at, should_log = self._config_backoff.record_failure(
            role_key,
            at,
            code=code,
            task_kind=KIND,
            signature=self._routing_signature(),
        )
        self._set_next_check(role_key, bindings, at, deadline=retry_at)
        if should_log:
            logger.warning(
                "[CompanionV2] 日程规划因模型配置失效已退避 role=%s code=%s next_retry_at=%s"
                "（请在陪伴小屋模型页更换为有效模型，保存后立即恢复）",
                str(role_key)[:12], code, stamp(retry_at),
            )

    def _check_intervention(self, context, at):
        require_capability(self.tasks, context, CALENDAR_INTERVENTION, at=at)
        from companion_v2.role_work.life import rest_gate
        settings = rest_gate.read_settings(self.runtime, context)
        if rest_gate.sleep_context(self.runtime, context, now=at, settings=settings)["resting"]:
            require_capability(self.tasks, context, REST_WAKE_INTERVENTION, at=at)

    def _automatic_marker_key(self, context, slot):
        role_key = self.app.calendar.records.role_key(context)
        return "calendar.automatic-slot.v1:" + digest([role_key, slot])

    def _automatic_contexts(self, context):
        role_key = self.app.calendar.records.role_key(context)
        candidates = [context]
        candidates.extend(binding[0] for binding in self.app.state_maintenance.bindings.values())
        candidates.extend(self.legacy_contexts.get(role_key, ()))
        seen = set()
        for candidate in candidates:
            if candidate.key in seen or self.app.calendar.records.role_key(candidate) != role_key:
                continue
            seen.add(candidate.key)
            yield candidate

    def _legacy_automatic_attempt(self, context, slot, *, connection=None):
        current = self.identifier(context, slot, connection=connection)
        if connection is not None:
            exists = connection.execute(
                "SELECT 1 FROM operations WHERE operation_id = ? AND state = 'completed'", (current,)).fetchone()
            if exists is not None:
                return current
        elif self.operations.get(current).is_success:
            return current
        for candidate in self._automatic_contexts(context):
            identifier = self._legacy_identifier(candidate, slot, connection=connection)
            if connection is not None:
                exists = connection.execute(
                    "SELECT 1 FROM operations WHERE operation_id = ? AND state = 'completed'",
                    (identifier,)).fetchone()
                if exists is not None:
                    return identifier
            elif self.operations.get(identifier).is_success:
                return identifier
        return None

    def _automatic_attempted(self, context, slot):
        return self._automatic_task_id(context, slot) is not None

    def _automatic_task_id(self, context, slot):
        key = self._automatic_marker_key(context, slot)
        row = self.runtime.read_one("SELECT value FROM runtime_metadata WHERE key = ?", (key,))
        if row is not None:
            return json.loads(row["value"]).get("task_id") or self.identifier(context, slot)
        legacy = self._legacy_automatic_attempt(context, slot)
        if legacy is None:
            return None
        with self.runtime.transaction() as connection:
            connection.execute("INSERT OR IGNORE INTO runtime_metadata(key, value) VALUES (?, ?)",
                               (key, encode({"task_id": legacy, "status": "legacy_attempt"})))
        return legacy

    def _claim_automatic(self, connection, context, slot, identifier):
        key = self._automatic_marker_key(context, slot)
        row = connection.execute("SELECT value FROM runtime_metadata WHERE key = ?", (key,)).fetchone()
        if row is not None:
            return False, json.loads(row["value"]).get("task_id")
        legacy = self._legacy_automatic_attempt(context, slot, connection=connection)
        if legacy is not None:
            connection.execute("INSERT INTO runtime_metadata(key, value) VALUES (?, ?)",
                (key, encode({"task_id": legacy, "status": "legacy_attempt"})))
            return False, legacy
        connection.execute("INSERT INTO runtime_metadata(key, value) VALUES (?, ?)",
            (key, encode({"task_id": identifier, "context_key": context.key, "status": "claimed"})))
        return True, identifier

    def _deferred_admission(self, context, slot, identifier, *, automatic=False, dedup_key=None):
        # Only a refusal with no provider dispatch permits a fresh planning task.
        # Unknown outcomes keep their original operation and are never retried.
        base = self._base_identifier(context, slot)
        with self.runtime.transaction() as connection:
            calls = connection.execute("SELECT 1 FROM model_calls WHERE task_id = ? LIMIT 1",
                                       (identifier,)).fetchone()
            if calls is not None:
                return
            row = connection.execute("SELECT value FROM runtime_metadata WHERE key = ?",
                                     ("calendar.admission.v1:" + base,)).fetchone()
            count = json.loads(row["value"])["count"] if row else 0
            connection.execute("""INSERT INTO runtime_metadata(key, value) VALUES (?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value""",
                ("calendar.admission.v1:" + base, encode({"count": count + 1})))
            if automatic:
                marker_key = self._automatic_marker_key(context, slot)
                marker = connection.execute("SELECT value FROM runtime_metadata WHERE key = ?",
                                            (marker_key,)).fetchone()
                if marker is not None and json.loads(marker["value"]).get("task_id") == identifier:
                    connection.execute("DELETE FROM runtime_metadata WHERE key = ?", (marker_key,))
            if dedup_key:
                drow = connection.execute("SELECT value FROM runtime_metadata WHERE key = ?",
                                          (dedup_key,)).fetchone()
                if drow is not None and json.loads(drow["value"]).get("task_id") == identifier:
                    connection.execute("DELETE FROM runtime_metadata WHERE key = ?", (dedup_key,))

    def attempted(self, context, slot, *, automatic=False):
        if automatic:
            return self._automatic_attempted(context, slot)
        return self.operations.get(self.identifier(context, slot)).is_success

    async def guard(self, context, instruction):
        binding = self.app.state_maintenance.bindings.get(context.key)
        if binding is None or not binding[0].same_window(context) or binding[1] != instruction:
            raise TaskError("planning_role_changed", "original role binding is unavailable")
        if binding[2] is not None:
            await binding[2](context.scope, context.role_binding, instruction)

    @outcome
    def validate(self, spec, at):
        self.app.require_running()
        job = self.pending.get(spec.task_id)
        if self.closed or job is None or not job["context"].same_window(spec.context) or digest(job) != spec.request_ref:
            raise TaskError("planning_job_unavailable", "original planning input is unavailable")
        validate(self, job, at, committed=spec.task_id in self.committed)
        return True

    async def run(self, context, instruction, *, mode, slot, occurrence=None, manual=False, refresh=False,
                  automatic=False, intervention=False, expected_input_epoch=None):
        invocation = asyncio.current_task()
        self.invocations.add(invocation)
        try:
            return await self._run(context, instruction, mode=mode, slot=slot, occurrence=occurrence,
                                   manual=manual, refresh=refresh, automatic=automatic,
                                   intervention=intervention, expected_input_epoch=expected_input_epoch)
        finally:
            self.invocations.discard(invocation)

    async def run_intervention(self, context, instruction, request_id, *, expected_input_epoch=None):
        slot = "intervention:" + digest([context.key, request_id])
        return await self.run(context, instruction, mode="intervention", slot=slot,
                              manual=True, intervention=True, expected_input_epoch=expected_input_epoch)

    async def _run(self, context, instruction, *, mode, slot, occurrence=None, manual=False, refresh=False,
                   automatic=False, intervention=False, expected_input_epoch=None):
        if (mode not in ("daily", "horizon", "refine", "intervention")
                or mode == "refine" and occurrence is None
                or (mode == "intervention") != bool(intervention)):
            raise ValueError("select an explicit planning mode and original period")
        if self.closed:
            raise TaskError("planning_closed", "planning worker is closed")
        self.app.require_running()
        if intervention:
            self._check_intervention(context, self.tasks.now())
            if (expected_input_epoch is not None
                    and self.app.state_maintenance._input_epochs.get(context.key, 0) != expected_input_epoch):
                raise TaskError("planning_inputs_changed", "new conversation input superseded this schedule intervention")
        self.app.calendar.access.check(context, "calendar.write")
        identifier = self.identifier(context, slot)
        prior_task_id = (self._automatic_task_id(context, slot) if automatic else
                         identifier if self.attempted(context, slot) else None)
        if prior_task_id is not None:
            return {"state": "already_attempted", "mode": mode, "task_id": prior_task_id, "replayed": True}
        if KIND not in self.gateway.router.profiles:
            if mode == "daily":
                self._best_effort_weekly_sync(context)
            raise TaskError("model_task_unregistered", "planning needs its background profile")
        deferred = self.gateway.ledger.background_deferral(context, KIND, at=self.tasks.now())
        if deferred:
            if mode == "daily":
                self._best_effort_weekly_sync(context)
            report = {**deferred, "mode": mode}
            self._set_result(context, report)
            return report
        await self.guard(context, instruction)
        settings = planning_values(self.app.role_state.settings(context)[0])
        location = (configured_weather_location(settings["planning_weather_location"])
                    if not intervention and (manual or settings["planning_enabled"]) and settings["calendar_enabled"]
                    and settings["planning_weather_enabled"] else None)
        weather = None
        if location is not None and self.weather_port is not None:
            try:
                weather = await asyncio.wait_for(self.weather_port.fetch(location), timeout=6)
            except Exception as error:
                logger.warning("V2 planning weather fetch failed: %s", type(error).__name__)

        dedup_key = None

        def _submit_planning_tx():
            nonlocal dedup_key
            with self.runtime.transaction() as connection:
                if automatic:
                    claimed, prior_task_id = self._claim_automatic(connection, context, slot, identifier)
                    if not claimed:
                        return {"state": "already_attempted", "mode": mode,
                                "task_id": prior_task_id or identifier, "replayed": True}
                job = capture(self, context, instruction, mode, slot, occurrence,
                              weather=weather, weather_location=location, manual=manual, refresh=refresh,
                              role_global=automatic)
                if intervention:
                    job["intervention"] = True
                    job["input_epoch"] = (expected_input_epoch if expected_input_epoch is not None
                                           else self.app.state_maintenance._input_epochs.get(context.key, 0))
                role_key = self.app.calendar.records.role_key(context)
                if not refresh and not intervention:
                    context_hash = _planning_context_hash(role_key, mode, job)
                    dedup_key = _planning_context_dedup_key(role_key, mode, context_hash, job["at"])
                    dedup_row = connection.execute(
                        "SELECT value FROM runtime_metadata WHERE key = ?",
                        (dedup_key,),
                    ).fetchone()
                    prior_dedup_id = json.loads(dedup_row["value"])["task_id"] if dedup_row else None
                    # A failed attempt with no committed effect must not consume
                    # the next scheduled retry in the same 15-minute window.
                    if prior_dedup_id and not planning_observation.needs_review(
                        planning_observation.task_result(self, context, prior_dedup_id)
                    ):
                        if automatic:
                            marker_key = self._automatic_marker_key(context, slot)
                            marker = connection.execute(
                                "SELECT value FROM runtime_metadata WHERE key = ?",
                                (marker_key,),
                            ).fetchone()
                            if marker is not None and json.loads(marker["value"]).get("task_id") == identifier:
                                connection.execute("DELETE FROM runtime_metadata WHERE key = ?", (marker_key,))
                        return {
                            "state": "already_attempted",
                            "mode": mode,
                            "task_id": prior_dedup_id,
                            "replayed": True,
                            "dedup_reason": "context_hash_15m_bucket",
                        }
                reservation = require(self.operations.reserve(OperationRef(identifier, OWNER, context.scope,
                    VersionRef(identifier, 1), identifier), parameter_hash=digest([role_key, mode, slot]),
                    observed_at=job["at"]))
                if reservation.replayed:
                    return {"state": "already_attempted", "mode": mode, "task_id": identifier, "replayed": True}
                if dedup_key is not None:
                    connection.execute(
                        """INSERT INTO runtime_metadata(key, value) VALUES (?, ?)
                        ON CONFLICT(key) DO UPDATE SET value = excluded.value""",
                        (dedup_key, encode({
                            "task_id": identifier,
                            "context_hash": context_hash,
                            "mode": mode,
                            "at": stamp(job["at"]),
                        })),
                    )
                self.pending[identifier] = job
                try:
                    require(self.tasks.submit(TaskSpec(identifier, context, KIND, digest(job), identifier,
                        job["at"], min(job["end"], job["at"] + timedelta(seconds=PLANNING_BUDGET_SECONDS)))))
                except BaseException:
                    self.pending.pop(identifier, None)
                    raise
            return None

        # A cancelled to_thread await cannot stop an active SQLite transaction.
        # Keep the job until its reservation has either committed or rolled back.
        submission = asyncio.create_task(asyncio.to_thread(_submit_planning_tx))
        try:
            replayed_report = await asyncio.shield(submission)
        except asyncio.CancelledError:
            if await submission is None:
                self.pending.pop(identifier, None)
                await asyncio.to_thread(self._deferred_admission, context, slot, identifier,
                                        automatic=automatic, dedup_key=dedup_key)
            raise
        if replayed_report is not None:
            return replayed_report
        try:
            result = require(await self.runner.run(context, identifier))
            task = result.task
            report = {"state": task.state, "mode": mode, "task_id": identifier, "code": task.reason}
            if result.failure_code:
                report["code"] = result.failure_code
            if result.retry_at is not None:
                report.update(state="deferred", retry_at=result.retry_at.isoformat())
                await asyncio.to_thread(self._deferred_admission, context, slot, identifier,
                                        automatic=automatic, dedup_key=dedup_key)
            if identifier in self.committed:
                saved_result = self.results.get(self.app.calendar.records.role_key(context),
                                                self.results.get(context.key, {}))
                report.update(saved=saved_result.get("saved", 0),
                              rejected=saved_result.get("rejected", []),
                              replaced=saved_result.get("replaced", 0))
            elif mode == "daily" and not self.closed:
                self._best_effort_weekly_sync(context)
            self._set_result(context, report)
            return report
        except Exception:
            if mode == "daily" and identifier not in self.committed and not self.closed:
                self._best_effort_weekly_sync(context)
            raise
        finally:
            self.pending.pop(identifier, None)
            self.committed.discard(identifier)

    async def generate(self, run):
        job = self.pending[run.task.task_id]
        context, at = job["context"], self.tasks.now()
        await self.guard(context, job["instruction"])
        run.validate()
        trigger = BackgroundPromptTrigger(job["slot"], context.actor.principal, context.scope, at)
        density = job["settings"].get("planning_density", PLANNING_DENSITY_BALANCED)
        mode_note = mode_instruction(job["mode"], density=density)
        prompt_instruction = (INTERVENTION_INSTRUCTION if job.get("intervention")
                              else INSTRUCTION + ("\n" + mode_note if mode_note else ""))
        if job.get("allow_share_seed"):
            prompt_instruction += "\n" + SHARE_SEED_INSTRUCTION
        if job["material"].get("phone_use"):
            prompt_instruction += (
                '\n如果角色今天适合看一会儿手机，可以加一项 routine="phone"，附 '
                '"phone":{"package":"phone_use.packages 里的一个包名","goal":"当前页即可确认的一个具体目标"}。'
                '留出几分钟实际执行，只安排打开获准应用、阅读当前页面的活动。标题和目标使用可公开的内容，'
                '省略私聊、账户信息和个人资料。已有相同安排或没有具体目标时省略。'
            )
        from companion_v2.role_work.worldview import read_worldview_instruction
        worldview_note = read_worldview_instruction(self.runtime, context, scene="schedule")
        if worldview_note:
            prompt_instruction += "\n" + worldview_note
        outfit = None
        if (job["mode"] == "daily" and context.scope.kind is ScopeKind.PRIVATE
                and job["settings"].get("planning_outfit_prompt_enabled")):
            outfit = {}
            prompt_instruction += (
                '\n在本次 daily JSON 的顶层同时给出 outfit_prompt。结合已提供的当日角色日程、有效天气和人物设定，'
                '用一小段可直接给绘画模型使用的中文写一套衣着，包含颜色、衣料和必要配件。'
                '写一套能在今天复用的穿搭，限服装与配件。信息不足时按角色平常的风格搭配。'
            )
        planned_queries = [] if (job["mode"] in ("daily", "horizon") and context.scope.kind is ScopeKind.PRIVATE) else None
        if planned_queries is not None:
            prompt_instruction += (
                '\n若临近重要日期或兴趣需要做背景功课，可在顶层可选提供 exploration_queries（最多 2 条简短去敏搜索词，不含姓名/电话/邮箱/私密信息）；不需要时省略。'
            )
        if job["mode"] == "daily" and job["material"].get("fixed_weekly_schedule"):
            prompt_instruction += "\n" + WEEKLY_SCHEDULE_INSTRUCTION
        if ":review:" in job["slot"]:
            prompt_instruction += ("\n当前是新时段对剩余一天的重新观察：按 now 之后的最新日历与角色状态重新考虑，"
                "跳过已经过去的时段和已存在安排，不补写旧请求、不补造完成记录。")
        if job["refresh_plans"]:
            prompt_instruction += ("\n这份新计划将接替尚未开始的旧自动当天规划。只安排本地当天余下的时段，"
                                   "保留已开始的安排，并避开日历里已有的事项。")
        from companion_v2.role_work.life.timezone_policy import resolve_role_timezone_policy
        tz_policy = resolve_role_timezone_policy(
            self.runtime, context, planning_timezone=resolve_planning_timezone(job["settings"]),
        )
        effective_tz = tz_policy.effective_role_timezone
        effective_offset = job["at"].astimezone(ZoneInfo(effective_tz)).strftime("%z")
        if len(effective_offset) == 5:
            effective_offset = f"{effective_offset[:3]}:{effective_offset[3:]}"
        if job["mode"] in ("daily", "horizon", "intervention"):
            prompt_instruction += (
                f"\n时区硬约束：所有输出 start 时间必须严格使用 {effective_tz}（偏移 {effective_offset}），"
                "严禁输出其他时区偏移。"
            )
        if tz_policy.effective_mode == "follow_user":
            prompt_instruction += (
                f"\n同频陪伴模式：当前昼夜、日照与作息严格按 {effective_tz} 当地时间表达；"
                "若异地城市天气处于白昼而当前为夜间，仅借用气温/降水/风力，切勿描写阳光或午后日光。"
            )
        if job.get("occupied_intervals") or (job.get("free_from") and job["free_from"] > job["at"]):
            free_from_local = job["free_from"].astimezone(ZoneInfo(effective_tz)).isoformat()
            prompt_instruction += (
                f"\n单一时间轴铁律：所有新安排彼此之间及与 today_already_scheduled 严禁时间重叠；"
                f"当前空闲起点为 {free_from_local}，请从该时刻之后接续安排，绝不重复已结束或进行中的晨间/既有活动。"
            )
        materials = [PromptMaterial(OWNER, "planning_material", encode_prompt(job["material"]))]
        if job.get("intervention"):
            materials.append(PromptMaterial("conversation.native", "intervention_dialogue", encode_prompt({
                "conversation": job.get("intervention_dialogue", ()),
                "basis": "validated_private_native_dialogue",
                "assistant_reply_returned": any(
                    item["speaker"] == "assistant" for item in job.get("intervention_dialogue", ())),
            })))
        stable_role_instruction, role_expression_suffix = split_background_role_instruction(job["instruction"])
        user_guidance = "\n".join(filter(None, (role_expression_suffix, prompt_instruction)))
        schema_hint = planning_schema_hint(job["mode"], include_outfit=outfit is not None)
        request = PromptRequest(trigger, stable_role_instruction, SealedForegroundContext(
            tuple(materials), (), ()),
            BACKGROUND_ROLE_WORK_SYSTEM_INSTRUCTION, context.role_binding,
            output_format="calendar_planning", response_format="json_object",
            response_schema_json=json.dumps(schema_hint, separators=(",", ":")),
            user_instruction=user_guidance,
            role_guard_instruction=job["instruction"])
        from companion_v2.role_work.background_prefix import PrefixChannel, apply_background_zone_prefix
        request = apply_background_zone_prefix(
            request,
            channel=PrefixChannel.AGENDA,
            role_instruction=job["instruction"],
        )
        attempt_no = [0]

        def _validate_planning_attempt(attempt_completion):
            attempt_no[0] += 1
            if attempt_completion.draft is None:
                err = TaskError("planning_output_invalid", "planning needs a complete result")
                raise BackgroundValidationError(err, "empty model draft", parsed_json=False)
            attempt_outfit = {} if outfit is not None else None
            attempt_queries = [] if planned_queries is not None else None
            try:
                parsed_items, parsed_rejected = parse_output(
                    attempt_completion.draft.text,
                    job,
                    outfit=attempt_outfit,
                    exploration_queries=attempt_queries,
                )
            except TaskError as error:
                if error.code != "planning_output_invalid":
                    raise
                parsed_json = False
                details = [str(error)]
                try:
                    decoded = decode_planning_output(attempt_completion.draft.text, schema_hint=schema_hint)
                    parsed_json = True
                    schema_errors = validate_against_schema_hint(decoded, schema_hint)
                    if schema_errors:
                        details.extend(schema_errors[:3])
                except TaskError:
                    pass
                raise BackgroundValidationError(error, "; ".join(details), parsed_json=parsed_json) from error
            if (job["mode"] == "daily"
                    and attempt_no[0] == 1
                    and getattr(attempt_completion, "usage_known", False)
                    and getattr(attempt_completion, "finish_reason", None) != "length"
                    and (run.task.spec.deadline_at - self.tasks.now()).total_seconds() >= 45):
                call_row = self.runtime.read_one(
                    "SELECT position FROM model_calls WHERE call_id = ?",
                    (attempt_completion.call_id,),
                )
                if call_row is None or call_row["position"] == 0:
                    quality_issues = evaluate_daily_plan_quality(parsed_items, job)
                    if quality_issues:
                        feedback = "；".join(quality_issues)
                        raise BackgroundValidationError(
                            TaskError("planning_quality_retry", feedback),
                            feedback,
                            parsed_json=True,
                        )
            return parsed_items, parsed_rejected, attempt_outfit, attempt_queries

        async def _before_retry():
            await self.guard(context, job["instruction"])
            run.validate()

        completion, (items, rejected, outfit, planned_queries) = await self.gateway.generate_with_validation_retry(
            run,
            request,
            _validate_planning_attempt,
            max_validation_retries=MAX_BACKGROUND_VALIDATION_RETRIES,
            before_retry=_before_retry,
        )
        try:
            await self.guard(context, job["instruction"])

            def _commit_planning_tx():
                nonlocal items, rejected
                receipts = []
                replaced_count = 0
                cancelled_foreign = False
                with self.runtime.transaction() as connection:
                    run.validate()
                    run.begin_effect()
                    if planned_queries:
                        from companion_v2.proactive.exploration import store_planned_queries
                        store_planned_queries(connection, context, planned_queries, at=job["at"])
                    if outfit:
                        day = job["at"].astimezone(ZoneInfo(effective_tz)).date().isoformat()
                        connection.execute(
                            "INSERT INTO runtime_metadata(key, value) VALUES (?, ?) "
                            "ON CONFLICT(key) DO UPDATE SET value = excluded.value "
                            "WHERE (CASE WHEN json_valid(runtime_metadata.value) "
                            "THEN json_extract(runtime_metadata.value, '$.planned_at') END) IS NULL "
                            "OR json_extract(runtime_metadata.value, '$.planned_at') <= "
                            "json_extract(excluded.value, '$.planned_at')",
                            (self._outfit_key(context, role_global=job["role_global"]),
                             encode({"local_date": day, "planned_at": stamp(job["at"]), **outfit})),
                        )
                    reference_hints = list(job.get("reference_hints") or ())
                    if job.get("intervention"):
                        for index, change in enumerate(items):
                            if change["action"] == "create":
                                identifier = "planned-intervention-" + digest([run.task.task_id, index])
                                planning_meta = {"mode": "intervention", "slot": job["slot"]}
                                for field in ("interruptibility", "room_category", "outing_kind", "activity_kind"):
                                    if field in change:
                                        planning_meta[field] = change[field]
                                if reference_hints:
                                    planning_meta["reference_hints"] = reference_hints
                                self.app.calendar.command(context, identifier=identifier, action="create",
                                    expected_revision=0, operation_key=run.task.task_id + ":" + str(index),
                                    data=change["data"], sources=(),
                                    planning=planning_meta)
                            else:
                                self.app.calendar.command(context, identifier=change["id"],
                                    action={"move": "exception", "refine": "refine", "cancel": "cancel"}[change["action"]],
                                    expected_revision=change["expected_revision"],
                                    operation_key=run.task.task_id + ":" + str(index),
                                    data=change["data"], sources=())
                    elif job["mode"] == "refine":
                        selected = job["occurrence"]
                        receipts.append(self.app.calendar.command(context, identifier=selected["id"], action="refine",
                            expected_revision=selected["revision"], operation_key=run.task.task_id + ":detail",
                            data={"sequence": selected["sequence"], "detail": items}, sources=()))
                    else:
                        cutover = self.tasks.now()
                        cutover_utc = cutover.astimezone(timezone.utc)
                        if job["refresh_plans"]:
                            items = [
                                (event, basis) for event, basis in items
                                if (datetime.fromisoformat(event["schedule"]["anchor"]) >= cutover
                                    or ((basis.get("fixed") is True or basis.get("source") == "weekly_schedule")
                                        and datetime.fromisoformat(event["schedule"]["anchor"])
                                        + timedelta(minutes=event["duration_minutes"]) > cutover))
                            ]
                        cancelled_ids = set()
                        if job["refresh_plans"] and items:
                            for selected in job["refresh_plans"]:
                                is_foreign = bool(selected.get("foreign_timezone"))
                                if not is_foreign and (not items or datetime.fromisoformat(selected["start"]) < cutover):
                                    continue
                                receipts.append(self.app.calendar.command(context, identifier=selected["id"],
                                    action="cancel", expected_revision=selected["revision"],
                                    operation_key=run.task.task_id + ":replace:" + selected["id"],
                                    sources=()))
                                cancelled_ids.add(selected["id"])
                                if is_foreign:
                                    cancelled_foreign = True
                                replaced_count += 1
                        if job["mode"] == "horizon" and items:
                            zone = ZoneInfo(resolve_planning_timezone(job["settings"]))
                            deduped_horizon = []
                            for event, basis in items:
                                item_day = datetime.fromisoformat(event["schedule"]["anchor"]).astimezone(zone).date().isoformat()
                                duplicate_idx = next(
                                    (idx for idx, (kept_event, _kept_basis) in enumerate(deduped_horizon)
                                     if datetime.fromisoformat(kept_event["schedule"]["anchor"]).astimezone(zone).date().isoformat() == item_day
                                     and themes_similar(kept_event["title"], event["title"])),
                                    None,
                                )
                                if duplicate_idx is not None:
                                    kept_detail = str(deduped_horizon[duplicate_idx][0].get("detail") or "")
                                    new_detail = str(event.get("detail") or "")
                                    if len(new_detail) >= len(kept_detail):
                                        deduped_horizon[duplicate_idx] = (event, basis)
                                else:
                                    deduped_horizon.append((event, basis))
                            items = deduped_horizon
                            for event, _basis in items:
                                item_day = datetime.fromisoformat(event["schedule"]["anchor"]).astimezone(zone).date().isoformat()
                                for candidate in (job.get("horizon_candidates") or ()):
                                    if candidate["id"] in cancelled_ids:
                                        continue
                                    if candidate["local_date"] != item_day:
                                        continue
                                    if datetime.fromisoformat(candidate["start"]) < cutover:
                                        continue
                                    if themes_similar(event["title"], candidate["title"]):
                                        receipts.append(self.app.calendar.command(
                                            context,
                                            identifier=candidate["id"],
                                            action="cancel",
                                            expected_revision=candidate["revision"],
                                            operation_key=run.task.task_id + ":horizon-replace:" + candidate["id"],
                                            sources=(),
                                        ))
                                        cancelled_ids.add(candidate["id"])
                                        replaced_count += 1
                        saved_items = []
                        commit_rejected = list(rejected)
                        if items:
                            cand_windows = [
                                (
                                    datetime.fromisoformat(event["schedule"]["anchor"]).astimezone(timezone.utc),
                                    datetime.fromisoformat(event["schedule"]["anchor"]).astimezone(timezone.utc)
                                    + timedelta(minutes=event["duration_minutes"]),
                                )
                                for event, _ in items
                            ]
                            span_start = min(s for s, _ in cand_windows)
                            span_end = min(max(e for _, e in cand_windows), span_start + timedelta(days=31))
                            live_occurrences = []
                            if span_start < span_end:
                                live_page = self.app.calendar.occurrences(
                                    context, start=span_start, end=span_end, kinds=("role_plan",),
                                )
                                for occ in live_page.get("items", ()):
                                    if occ.get("kind") != "role_plan" or occ.get("state") != "accepted":
                                        continue
                                    if occ.get("id") in cancelled_ids:
                                        continue
                                    live_occurrences.append((
                                        occ,
                                        datetime.fromisoformat(occ["start"]).astimezone(timezone.utc),
                                        datetime.fromisoformat(occ["end"]).astimezone(timezone.utc),
                                    ))
                            committed_spans = []
                            for index, ((event, basis), (cand_start, cand_end)) in enumerate(zip(items, cand_windows)):
                                if any(cand_start < cs_e and cs_s < cand_end for cs_s, cs_e in committed_spans):
                                    commit_rejected.append({"index": index, "code": "overlapping_plan"})
                                    continue
                                overlapping = [
                                    (occ, occ_s, occ_e)
                                    for occ, occ_s, occ_e in live_occurrences
                                    if occ["id"] not in cancelled_ids and cand_start < occ_e and occ_s < cand_end
                                ]
                                stale_to_cancel = []
                                blocked_by_immutable = False
                                for occ, occ_s, _occ_e in overlapping:
                                    record = self.app.calendar.records.get(context, occ["id"])
                                    replaceable = (
                                        record is not None
                                        and occ_s >= cutover_utc
                                        and record.get("state") == "accepted"
                                        and (record.get("planning") or {}).get("mode") == "daily"
                                        and (record.get("schedule") or {}).get("frequency") == "once"
                                        and not record.get("exceptions")
                                        and not record.get("reminder_id")
                                        and (record.get("changed_by") or {}).get("kind") != "human"
                                    )
                                    if replaceable:
                                        stale_to_cancel.append(record)
                                    else:
                                        blocked_by_immutable = True
                                        break
                                if blocked_by_immutable:
                                    commit_rejected.append({"index": index, "code": "overlapping_plan"})
                                    continue
                                for stale_rec in stale_to_cancel:
                                    if stale_rec["id"] in cancelled_ids:
                                        continue
                                    receipts.append(self.app.calendar.command(
                                        context, identifier=stale_rec["id"], action="cancel",
                                        expected_revision=stale_rec["revision"],
                                        operation_key=run.task.task_id + ":overlap:" + stale_rec["id"],
                                        sources=(),
                                    ))
                                    cancelled_ids.add(stale_rec["id"])
                                    replaced_count += 1
                                identifier = "planned-" + digest([run.task.task_id, index])
                                plan_meta = dict(basis)
                                if reference_hints and event.get("kind") == "role_plan":
                                    plan_meta["reference_hints"] = reference_hints
                                receipts.append(self.app.calendar.command(context, identifier=identifier, action="create",
                                    expected_revision=0, operation_key=run.task.task_id + ":" + str(index),
                                    data=event, sources=(), planning=plan_meta))
                                committed_spans.append((cand_start, cand_end))
                                saved_items.append((event, basis))
                        items = saved_items
                        rejected = tuple(commit_rejected)
                    require(self.operations.transition(run.task.task_id, expected_state=OperationState.ACCEPTED,
                        next_state=OperationState.COMPLETED, observed_at=self.tasks.now()))
                    self.committed.add(run.task.task_id)
                    run.record_operation(run.task.task_id)
                return replaced_count, cancelled_foreign

            commit = asyncio.create_task(asyncio.to_thread(_commit_planning_tx))
            try:
                replaced, cancelled_foreign_tz = await asyncio.shield(commit)
            except asyncio.CancelledError:
                await commit
                raise
            self._set_result(context, {"state": "succeeded", "mode": job["mode"], "task_id": run.task.task_id,
                                       "saved": len(items), "replaced": replaced, "rejected": list(rejected)})
            if cancelled_foreign_tz:
                mark_stale = getattr(getattr(self.app, "state_maintenance", None), "mark_state_stale", None)
                if callable(mark_stale):
                    try:
                        await asyncio.to_thread(mark_stale, context, reason="timezone_changed", at=self.tasks.now())
                    except Exception:
                        pass
            if job["mode"] in ("refine", "intervention") or (job["mode"] == "daily" and items):
                mark_cal = getattr(getattr(self.app, "state_maintenance", None), "mark_calendar_changed", None)
                if callable(mark_cal):
                    try:
                        await asyncio.to_thread(mark_cal, context, at=self.tasks.now())
                    except Exception:
                        pass
            emitter = (
                getattr(self.app, "emit_extension_event", None)
                or getattr(self.runtime, "emit_extension_event", None)
            )
            has_subs = (
                getattr(self.app, "has_extension_subscribers", None)
                or getattr(self.runtime, "has_extension_subscribers", None)
            )
            if callable(emitter) and (not callable(has_subs) or has_subs("role.state_changed")):
                try:
                    from companion_v2.role_work.state.snapshot_projection import build_schedule_changed_payload

                    payload = await asyncio.to_thread(
                        build_schedule_changed_payload,
                        self.app,
                        self.runtime,
                        context,
                        now=self.tasks.now(),
                        action=f"calendar.plan.{job['mode']}",
                        source="calendar_planning",
                        extra={
                            "mode": job["mode"],
                            "saved": len(items),
                            "replaced": replaced,
                        },
                    )
                    emitter("role.state_changed", payload)
                except Exception:
                    pass
            self.app.notify()
            return TaskResult("succeeded", effect="committed", result_ref=run.task.task_id,
                              operation_id=run.task.task_id, receipt_ref=run.task.task_id)
        except BaseException:
            if run.task.task_id not in self.committed:
                self.gateway.ledger.discard(completion.call_id)
            raise

    def _active_sleep_suppresses_refine(self, context, item, series, at) -> bool:
        body_clock = getattr(getattr(self.app, "role_state", None), "body_clock", None)
        if body_clock is None:
            return False
        raw_start = item.get("start")
        if not isinstance(raw_start, str) or not raw_start:
            return False
        try:
            occ_start = datetime.fromisoformat(raw_start)
            active_sleeps = body_clock.active(context, "sleep")
        except Exception:
            return False
        if occ_start.tzinfo is None or at.tzinfo is None:
            return False
        if not active_sleeps:
            return False
        if _classify_calendar_alarm(item, series=series) is not None:
            return False
        for sleep in active_sleeps:
            work = getattr(sleep, "work", None)
            due_at = getattr(work, "due_at", None) if work is not None else None
            started_at = getattr(sleep, "started_at", None)
            if started_at is None or due_at is None:
                continue
            if started_at.tzinfo is None or due_at.tzinfo is None:
                continue
            if at < due_at and started_at <= occ_start < due_at:
                return True
        return False

    def _recently_sated_suppresses_meal_refine(self, context, item, series, at) -> bool:
        if not _is_meal_block(item, series):
            return False
        try:
            service = self.app.role_state
            settings, _ = service.settings(context)
            if not settings["enabled"] or not settings["hunger_enabled"]:
                return False
            if service.records.storage(context) != "role":
                return False
            state_record = service.records.get(context, "current")
        except TaskError:
            return False
        if isinstance(state_record, dict):
            values = state_record.get("values")
            if isinstance(values, dict) and values.get("hunger_level") in ("sated", "full"):
                raw_updated = state_record.get("updated_at")
                if isinstance(raw_updated, str) and raw_updated:
                    try:
                        updated_at = datetime.fromisoformat(raw_updated)
                    except ValueError:
                        updated_at = None
                    if updated_at is not None and updated_at.tzinfo is not None and at.tzinfo is not None:
                        age = at - updated_at
                        if timedelta(0) <= age <= _SATED_REFINE_SUPPRESS_WINDOW:
                            return True
        return self._recently_settled_meal_suppresses_refine(context, item, at)

    def _recently_settled_meal_suppresses_refine(self, context, item, at) -> bool:
        """Suppress refining a duplicate meal right after an earlier meal block settled."""
        from companion_v2.role_work.state.routine_settlement import (
            build_settled_routine_receipts,
            latest_settled_receipt,
        )

        if at.tzinfo is None:
            return False
        try:
            window_start = at - _SATED_REFINE_SUPPRESS_WINDOW
            page = self.app.calendar.occurrences(context, start=window_start, end=at, kinds=("role_plan",))
            prior_items = [
                occ for occ in (page.get("items") or ())
                if isinstance(occ, dict) and occ.get("id") != item.get("id")
            ]
            if not prior_items:
                return False
            body_clock = getattr(self.app.role_state, "body_clock", None)
            sleep_exec = body_clock.read(context, now=at) if body_clock is not None else None
            activities = self.app.role_state.activity_context(context)
            settled = build_settled_routine_receipts(
                prior_items,
                at=at,
                timezone_name="UTC",
                sleep_execution=sleep_exec,
                activities=activities,
                active_life_lease=read_active_life_lease(self.runtime, context, now=at),
                lookback=_SATED_REFINE_SUPPRESS_WINDOW,
            )
            return latest_settled_receipt(
                settled,
                activity_kind="meal",
                at=at,
                max_age=_SATED_REFINE_SUPPRESS_WINDOW,
            ) is not None
        except Exception:
            return False

    def _should_auto_refine(self, context, item, series, at):
        """Coalesce automatic per-slot refine calls to sparse, recurring, or event-changed items.

        Eliminates redundant 10x/day LLM calls on one-off daily blocks that already
        have a rich detail and saw no new role-state or continuity event since creation,
        while preserving full quality on recurring templates, sparse placeholders, and
        event-driven shifts.
        """
        sequence_key = str(item.get("sequence", ""))
        details = series.get("details")
        if isinstance(details, dict) and str(details.get(sequence_key) or "").strip():
            return False
        if self._active_sleep_suppresses_refine(context, item, series, at):
            return False
        if self._recently_sated_suppresses_meal_refine(context, item, series, at):
            return False
        frequency = (series.get("schedule") or {}).get("frequency")
        if frequency and frequency != "once":
            return True
        base_detail = str(series.get("detail") or "").strip()
        if len(base_detail) < AUTO_REFINE_DETAILED_MIN_CHARS:
            return True
        plan_updated = str(series.get("updated_at") or "")
        if not plan_updated:
            return True
        # Revisit entries generated well ahead of execution so live mood/weather and
        # preceding-slot continuity can shape the upcoming segment.
        try:
            updated_dt = datetime.fromisoformat(plan_updated)
            if updated_dt.tzinfo is not None and at.tzinfo is not None:
                if (at - updated_dt) >= timedelta(minutes=AUTO_REFINE_STALE_PLAN_MINUTES):
                    return True
        except ValueError:
            pass
        # Revisit when an earlier same-day occurrence preceded this segment so
        # refine can bridge the previous tail into the upcoming slot.
        raw_start = item.get("start")
        if isinstance(raw_start, str) and raw_start:
            try:
                from companion_v2.role_work.life.timezone_policy import effective_planning_timezone
                occ_start = datetime.fromisoformat(raw_start)
                sched = series.get("schedule") or {}
                raw_tz = sched.get("timezone_name") or sched.get("timezone")
                try:
                    raw_settings = planning_values(self.app.role_state.settings(context)[0])
                    configured_tz = resolve_planning_timezone(raw_settings)
                except Exception:
                    configured_tz = raw_tz
                tz_name = effective_planning_timezone(
                    self.runtime,
                    configured_tz or raw_tz,
                    context=context,
                    fallback=raw_tz or "Asia/Shanghai",
                )
                zone = ZoneInfo(tz_name)
                local_day = occ_start.astimezone(zone).date()
                day_start = datetime(local_day.year, local_day.month, local_day.day, tzinfo=zone)
                if occ_start > day_start:
                    prior_page = self.app.calendar.occurrences(context, start=day_start, end=occ_start)
                    for prior in prior_page.get("items") or ():
                        if (prior.get("id") != item.get("id")
                                and prior.get("kind") == "role_plan"
                                and prior.get("state") == "accepted"):
                            return True
            except Exception:
                pass
        # Revisit detailed entries when the role state or activity timing changes.
        try:
            state_record = self.app.role_state.records.get(context, "current")
            if isinstance(state_record, dict) and str(state_record.get("updated_at") or "") > plan_updated:
                return True
        except Exception:
            pass
        lease = read_active_life_lease(self.runtime, context, now=at)
        if isinstance(lease, dict) and str(lease.get("updated_at") or "") > plan_updated:
            return True
        return False

    def opportunity(self, context, settings, at):
        if settings.get("schedule_simulation_mode", SCHEDULE_MODE_ORCHESTRATED) != SCHEDULE_MODE_ORCHESTRATED:
            return None
        from companion_v2.role_work.life.timezone_policy import effective_planning_timezone
        effective_tz = effective_planning_timezone(
            self.runtime, resolve_planning_timezone(settings), context=context,
        )
        local = at.astimezone(ZoneInfo(effective_tz))
        settings_token = self.app.role_state.planning_settings_token(context)
        for mode, period in (("daily", local.date().isoformat()),
                             ("horizon", "%04d-W%02d" % local.isocalendar()[:2])):
            slot = mode + ":" + effective_tz + ":" + period + ":settings:" + settings_token
            if not self.attempted(context, slot, automatic=True):
                return mode, slot, None
            if mode == "daily":
                _, review_slot, _ = planning_observation.daily_observation(self, context, slot, local)
                if review_slot is not None:
                    return mode, review_slot, None
        page = self.app.calendar.occurrences(context, start=at,
            end=at + timedelta(minutes=settings["planning_refine_minutes"]))
        for item in page["items"]:
            if item["kind"] == "role_plan" and item["state"] == "accepted":
                series = self.app.calendar.read(context, item["id"])
                if series["sources"]:
                    continue
                if not self._should_auto_refine(context, item, series, at):
                    continue
                slot = "refine:" + digest([item["id"], item["sequence"], series["schedule"]["anchor"]])
                if not self.attempted(context, slot, automatic=True):
                    return "refine", slot, item
        return None

    async def _automatic(self, context, instruction, opportunity):
        mode, slot, occurrence = opportunity
        role_key = self.app.calendar.records.role_key(context)
        try:
            result = await self.run(context, instruction, mode=mode, slot=slot, occurrence=occurrence,
                                    automatic=True)
            if isinstance(result, dict) and is_permanent_model_config_error(result):
                bindings = self._role_bindings().get(role_key, ((context, instruction, None),))
                self._record_config_backoff(role_key, bindings, self.tasks.now(), str(result.get("code") or ""))
            else:
                self._config_backoff.record_success(role_key)
            return result
        except (TaskError, ValueError) as error:
            code = getattr(error, "code", "planning_input_invalid")
            self._set_result(context, {"state": "blocked", "mode": mode, "code": code})
            if is_permanent_model_config_error(error):
                bindings = self._role_bindings().get(role_key, ((context, instruction, None),))
                self._record_config_backoff(role_key, bindings, self.tasks.now(), code)

    def advance(self):
        if self.closed:
            return
        reap_done_workers(
            self.workers,
            on_error=lambda key, _worker, exc: self.results.__setitem__(
                key,
                {"state": "failed", "code": getattr(exc, "code", None) or "planning_worker_failed"},
            ),
            label="calendar_planning",
        )
        if not getattr(getattr(self, "app", None), "state_maintenance", None) or not self.app.state_maintenance.bindings:
            return
        groups = self._role_bindings()
        if not groups:
            return
        roles = sorted(groups.items())
        # Phase 1: 0-token deterministic daily sync for configured fixed weekly schedules.
        # Runs independently of LLM profile availability, planning_enabled, schedule mode, or backoff.
        self._sync_due_weekly_schedules(roles)
        if self.workers or KIND not in self.gateway.router.profiles:
            return
        current_sig = self._routing_signature()
        # Rotate across roles; private windows sharing one role form a single scheduler entry.
        for offset in range(min(16, len(roles))):
            index = (self.cursor + offset) % len(roles)
            role_key, role_bindings = roles[index]
            context, instruction, _ = self._role_anchor(role_bindings)
            at = self.tasks.now()
            if self._config_backoff.detect_recovery(role_key, signature=current_sig):
                self.invalidate(context)
            if (self._next_check(role_key, role_bindings) or at) > at:
                continue
            self._set_next_check(role_key, role_bindings, at)
            self.cursor = index + 1
            try:
                settings = planning_values(self.app.role_state.settings(context)[0])
                if (settings["schedule_simulation_mode"] != SCHEDULE_MODE_ORCHESTRATED
                        or not settings["planning_enabled"] or not settings["calendar_enabled"]
                        or self.app.state_maintenance.foreground_busy(context)):
                    continue
                deferred = self.gateway.ledger.background_deferral(context, KIND, at=at)
                if deferred:
                    self._set_result(context, deferred)
                    continue
                opportunity = self.opportunity(context, settings, at)
                if opportunity:
                    worker = asyncio.create_task(self._automatic(context, instruction, opportunity), name="companion:calendar-planning")
                    self.workers[role_key] = worker
                    worker.add_done_callback(lambda done: self.app.notify())
                    break
            except (TaskError, AgendaError, ValueError) as error:
                code = getattr(error, "code", "planning_input_invalid")
                if code in ("supervisor_fenced", "supervisor_generation_conflict"):
                    raise
                self._set_result(context, {"state": "blocked", "code": code})
                if is_permanent_model_config_error(error):
                    self._record_config_backoff(role_key, role_bindings, at, code)

    def _outfit_key(self, context, *, role_global=False):
        if role_global:
            return "calendar.role-outfit-prompt.v1:" + self.app.calendar.records.role_key(context)
        return "calendar.outfit-prompt.v1:" + context.key

    def today_outfit(self, context, at):
        if context.scope.kind is not ScopeKind.PRIVATE:
            return None
        values, _ = self.app.role_state.settings(context)
        if not values["planning_outfit_prompt_enabled"]:
            return None
        from companion_v2.role_work.life.timezone_policy import effective_planning_timezone
        effective_tz = effective_planning_timezone(
            self.runtime, resolve_planning_timezone(values), context=context,
        )
        day = at.astimezone(ZoneInfo(effective_tz)).date().isoformat()
        keys = (self._outfit_key(context), self._outfit_key(context, role_global=True))
        rows = self.runtime.read_all(
            """SELECT json_extract(value, '$.prompt') AS prompt FROM runtime_metadata
            WHERE key IN (?, ?) AND json_valid(value)
              AND json_extract(value, '$.local_date') = ?
              AND json_extract(value, '$.planned_at') <= ?
              AND json_type(value, '$.prompt') = 'text'
            ORDER BY json_extract(value, '$.planned_at') DESC, key = ? DESC LIMIT 1""",
            (*keys, day, stamp(at), keys[0]),
        )
        return {"local_date": day, "prompt": rows[0]["prompt"]} if rows else None

    def status(self, context):
        settings = self.app.role_state.settings(context)[0]
        role_key = self.app.calendar.records.role_key(context)
        next_check = self.next_checks.get(role_key, self.next_checks.get(context.key))
        from companion_v2.role_work.life.timezone_policy import effective_planning_timezone
        effective_tz = effective_planning_timezone(
            self.runtime, resolve_planning_timezone(settings), context=context,
        )
        local = self.tasks.now().astimezone(ZoneInfo(effective_tz))
        slot = "daily:" + effective_tz + ":" + local.date().isoformat() + ":settings:" + self.app.role_state.planning_settings_token(context)
        daily_result, _, next_review = planning_observation.daily_observation(self, context, slot, local)
        last_result = self.results.get(role_key, self.results.get(context.key)) or planning_observation.stored_result(self, context)
        # A successful manual daily run is the final state of the day too.  The
        # automatic marker points at the earlier failed task, so without this
        # the page kept saying "planning incomplete" after a manual success.
        if (daily_result is not None and last_result is not None
                and last_result.get("state") == "succeeded"
                and last_result.get("mode") in (None, "daily")
                and str(last_result.get("observed_at", "")) > str(daily_result.get("observed_at", ""))):
            daily_result = last_result
            next_review = None
        return {"enabled": settings["planning_enabled"], "calendar_enabled": settings["calendar_enabled"],
            "schedule_simulation_mode": settings["schedule_simulation_mode"],
            "planning_density": settings["planning_density"],
            "running": role_key in self.workers,
            "last_result": last_result,
            "daily_result": daily_result, "next_review_at": next_review.isoformat() if next_review else None,
            "next_check": next_check.isoformat() if next_check is not None else None}

    @property
    def active_handles(self):
        return (self.runner.active_handles + tuple("calendar-planning:" + key for key in self.workers)
            + tuple("planning-invocation:" + str(id(t)) for t in self.invocations))

    def cancel_running(self):
        self.closed = True
        for worker in self.workers.values():
            worker.cancel()
        for invocation in tuple(self.invocations):
            invocation.cancel()

    async def close(self):
        self.cancel_running()
        await self.runner.close()
        if self.invocations:
            await asyncio.wait(tuple(self.invocations), timeout=0.25)
        if self.workers:
            await asyncio.wait(tuple(self.workers.values()), timeout=0.25)
        for key, worker in tuple(self.workers.items()):
            if worker.done():
                self.workers.pop(key, None)
                if not worker.cancelled():
                    worker.exception()
