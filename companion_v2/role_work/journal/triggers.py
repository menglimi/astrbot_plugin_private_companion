"""Trusted daily/sleep ingress, with durable admission before any model work.

The existing operation ledger owns date admission. Accepted or unknown operations
are never resumed implicitly, even when no child task was created before a crash.
"""

import asyncio
from dataclasses import dataclass, replace
from datetime import date, timedelta
import json
import logging
import sqlite3
from zoneinfo import ZoneInfo

from companion_v2.execution.models import TaskError, TERMINAL, digest, encode, require, stamp
from companion_v2.foundation.outcome import Outcome
from companion_v2.foundation.refs import OperationRef, RoleOwnerRef, VersionRef, normalize_utc
from companion_v2.storage.codec import decode_timestamp, encode_timestamp
from companion_v2.storage.models import OperationState

from .materials import JournalMaterial, MAX_JOURNAL_MATERIALS, MaterialKind, source_origin
from .models import JournalContext, JournalKey, JournalKind, JournalState


ABANDONED_UNKNOWN_PREFIX = "journal.abandoned_unknown."
MAX_DIARY_BACKFILL_DAYS = 30


@dataclass(frozen=True)
class JournalTriggerReceipt:
    operation_id: str | None
    state: str
    replayed: bool = False
    selection_task_id: str | None = None
    writing_task_id: str | None = None
    failure_code: str | None = None
    # 只有“已结论的失败”或管理员显式审计放弃的 unknown 才允许显式重试。
    # 未放弃的 unknown/accepted/已成功都必须挡住，页面据此决定按钮状态。
    retryable: bool = False
    abandonable: bool = False


@dataclass(frozen=True)
class _ChildStatus:
    task_id: str
    state: str
    effect: str
    reason: str
    deadline_at: str = ""


def _context_mismatch(field):
    return TaskError("journal_context_mismatch", "journal context mismatch: " + field, details={"field": field})


class JournalTriggers:
    OWNER = "role.journal.trigger"

    def __init__(self, writer, collector, *, require_running):
        if writer.runtime is not collector.runtime:
            raise ValueError("journal triggers must share their writer and collector runtime")
        self.writer, self.collector = writer, collector
        self.journal, self.runtime, self.tasks = writer.journal, writer.runtime, collector.tasks
        self.require_running = require_running
        self._invocations = set()
        self._closed = False

    def target(self, context, kind, local_date, timezone):
        owner = RoleOwnerRef(context.scope.installation_id, context.scope.bot_id,
                             context.role_binding.role.subject_id)
        return JournalContext(JournalKey(owner, kind, local_date), context.scope, timezone)

    def authorize(self, context, event, *, role_instruction):
        if self._closed:
            raise TaskError("task_runner_closed", "journal triggers are closed")
        self.require_running()
        require(self.tasks.authorize_context(context, action="role.journal.write", observed_at=self.tasks.now()))
        if event.scope != context.scope:
            raise _context_mismatch("scope")
        if event.principal != context.actor.principal:
            raise _context_mismatch("principal")
        if event.received_at > self.tasks.now():
            raise _context_mismatch("received_at")
        if event.runtime_scope is not None and event.runtime_scope.persona != context.role_binding:
            raise _context_mismatch("runtime_scope")
        if not isinstance(role_instruction, str) or not role_instruction.strip() or len(role_instruction) > 65536:
            raise ValueError("journal trigger requires the original persona instruction")
        record = require(self.journal.sources.read(event.source, resolved=context.actor,
            capability="role.journal.write", observed_at=self.tasks.now(), authorizer=self.tasks.identity))
        if not set(context.audience.recipients).issubset(record.audience.recipients):
            raise TaskError("source_audience_mismatch", "trigger source is unavailable to this writing audience")
        if record.content_hash != digest(record.payload) or record.content_hash != event.input_hash:
            raise TaskError("journal_source_changed", "trigger no longer matches its authenticated source")

    async def daily(self, context, event, *, local_date, timezone, role_instruction,
                    material_ids=None, retry_of=None, retry_id=None, regenerate=False):
        if type(local_date) is not str:
            return Outcome.failed("journal_date_invalid", "daily writing requires a valid YYYY-MM-DD local_date")
        try:
            target_day = date.fromisoformat(local_date)
        except ValueError:
            return Outcome.failed("journal_date_invalid", "daily writing requires a valid YYYY-MM-DD local_date")
        target = self.target(context, JournalKind.DIARY, local_date, timezone)
        today = JournalKey.at(target.key.owner, JournalKind.DIARY, self.tasks.now(), timezone=timezone).local_date
        if local_date > today:
            return Outcome.failed("journal_trigger_in_future", "daily writing cannot run for a future date")
        oldest_day = date.fromisoformat(today) - timedelta(days=MAX_DIARY_BACKFILL_DAYS)
        if target_day < oldest_day:
            return Outcome.failed(
                "journal_trigger_too_old",
                f"daily writing backfill is limited to the last {MAX_DIARY_BACKFILL_DAYS} days",
            )
        return await self._trigger(context, event, target, role_instruction, material_ids=material_ids,
                                   retry_of=retry_of, retry_id=retry_id, regenerate=regenerate)

    async def sleep_completed(self, context, event, *, started_at, completed_at, timezone, role_instruction,
                              material_ids=None, retry_of=None, retry_id=None, activity_ref=None, regenerate=False):
        """A trusted life executor reports sleep; clock time or chat text never infers it."""
        start = normalize_utc(started_at, field="sleep started at")
        end = normalize_utc(completed_at, field="sleep completed at")
        if not start < end <= event.received_at <= self.tasks.now():
            return Outcome.failed("journal_sleep_time_invalid", "sleep completion must be explicitly observed in the past")
        owner = RoleOwnerRef(context.scope.installation_id, context.scope.bot_id,
                             context.role_binding.role.subject_id)
        target = JournalContext(JournalKey.at(owner, JournalKind.DREAM, end, timezone=timezone), context.scope, timezone)
        local_zone = ZoneInfo(timezone)
        local_start = start.astimezone(local_zone).strftime("%H:%M")
        local_end = end.astimezone(local_zone).strftime("%H:%M")
        sleep = JournalMaterial("sleep-" + event.scoped_key, MaterialKind.ACTION,
            f"刚睡醒（约 {local_start} 到 {local_end} 睡了一觉），意识还留着刚醒来的余温，脑海里或许浮着几片没散尽的梦境光影与体感。",
            source_origin(event.source), target.key.local_date, event.source, activity=activity_ref)
        return await self._trigger(context, event, target, role_instruction, material_ids=material_ids,
                                   extra=(sleep,), retry_of=retry_of, retry_id=retry_id, regenerate=regenerate)

    @staticmethod
    def _task_id(context, operation_id, phase):
        return "journal-task-" + digest([context.key, operation_id + ":" + phase])

    def _tasks_for(self, context, operation_id):
        tasks = []
        for phase in ("select", "write"):
            task_id = self._task_id(context, operation_id, phase)
            row = self.runtime.read_one("SELECT * FROM execution_tasks WHERE task_id = ?", (task_id,))
            if row is not None and row["origin_key"] != context.key:
                raise _context_mismatch("task_origin")
            data = json.loads(row["record_json"]) if row is not None else None
            # Trusted accounting must settle even when the actor was revoked during generation.
            tasks.append(_ChildStatus(task_id, row["state"], data["effect"], data["reason"],
                                      row["deadline_at"] if row is not None else "") if data else None)
        return tuple(tasks)

    @staticmethod
    def abandoned_key(operation_id):
        return ABANDONED_UNKNOWN_PREFIX + operation_id

    def _abandoned_record(self, operation_id):
        row = self.runtime.read_one("SELECT value FROM runtime_metadata WHERE key = ?",
                                    (self.abandoned_key(operation_id),))
        if row is None:
            return None
        try:
            doc = json.loads(row["value"])
        except (TypeError, ValueError):
            return None
        if isinstance(doc, dict) and doc.get("audit_state") == "abandoned_unknown":
            return doc
        return None

    def _is_abandoned_unknown(self, operation_id):
        return self._abandoned_record(operation_id) is not None

    @staticmethod
    def _has_running_child(tasks):
        return any(task is not None and task.state not in TERMINAL for task in tasks)

    def _model_calls_for(self, tasks):
        task_ids = tuple(dict.fromkeys(task.task_id for task in tasks if task is not None))
        if not task_ids:
            return ()
        marks = ",".join("?" for _ in task_ids)
        return self.runtime.read_all(
            f"SELECT call_id, task_id, state, finished_at FROM model_calls WHERE task_id IN ({marks}) ORDER BY call_id",
            task_ids,
        )

    def _has_in_flight_model_call(self, tasks, *, now):
        by_task = {task.task_id: task for task in tasks if task is not None}
        for call in self._model_calls_for(tasks):
            state = call["state"]
            if state not in ("reserved", "dispatched", "unknown"):
                continue
            task = by_task.get(call["task_id"])
            deadline_passed = bool(task and task.deadline_at and decode_timestamp(task.deadline_at) <= now)
            if state in ("reserved", "dispatched") and not deadline_passed:
                return True
            if state == "unknown" and not call["finished_at"] and not deadline_passed:
                return True
        return False

    def _can_abandon_unknown(self, context, operation, target=None, *, now=None):
        """Evaluate the strict safety conditions for explicitly abandoning an unknown trigger."""
        at = now or self.tasks.now()
        if operation.state is not OperationState.UNKNOWN:
            return False, "journal_trigger_not_unknown", "only an unknown journal trigger can be abandoned", ()
        op_id = operation.operation.operation_id
        selection, writing = self._tasks_for(context, op_id)
        batches = self._selection_batches(context, op_id)
        children = (selection, writing, *batches)
        if self._has_running_child(children):
            return False, "journal_trigger_running", "a journal child task is still running", ()
        if writing is not None and writing.state == "succeeded":
            return False, "journal_already_written", "journal writing already succeeded", ()
        if self._has_in_flight_model_call(children, now=at):
            return False, "journal_trigger_call_in_flight", "original model call has not passed its deadline", ()
        if target is not None:
            head = self.journal.head(target.key)
            if head.state is JournalState.ACTIVE:
                return False, "journal_already_written", "target date already has a persisted journal body", ()
        preserved = tuple(call["call_id"] for call in self._model_calls_for(children))
        return True, None, None, preserved

    def _unresolved(self, tasks):
        for task in tasks:
            if task is None:
                continue
            if task.state not in TERMINAL or task.state == "uncertain" or task.effect == "unknown":
                return True
            if self.runtime.read_one("""SELECT 1 FROM model_calls WHERE task_id = ?
                    AND state IN ('reserved', 'dispatched', 'unknown') LIMIT 1""", (task.task_id,)):
                return True
        return False

    def _selection_batches(self, context, operation_id):
        rows = self.runtime.read_all("""SELECT task_id, state, deadline_at, record_json FROM execution_tasks
            WHERE origin_key = ? AND kind = 'role.journal.select'
            AND json_extract(record_json, '$.spec.idempotency_key') LIKE ? ORDER BY task_id""",
            (context.key, operation_id + ":select:batch:%"))
        batches = []
        for row in rows:
            data = json.loads(row["record_json"])
            batches.append(_ChildStatus(row["task_id"], row["state"], data["effect"], data["reason"],
                                        row["deadline_at"] or ""))
        return tuple(batches)

    def _receipt(self, context, operation, *, replayed=False, failure_code=None):
        op_id = operation.operation.operation_id
        selection, writing = self._tasks_for(context, op_id)
        batches = self._selection_batches(context, op_id)
        selection = selection or next((task for task in batches if task.state != "succeeded"), None)
        abandoned = self._abandoned_record(op_id) if operation.state is OperationState.UNKNOWN else None
        abandonable = False
        if operation.state is OperationState.UNKNOWN:
            if abandoned is not None:
                state = "abandoned_unknown"
            else:
                state = "unknown"
                abandonable, _, _, _ = self._can_abandon_unknown(context, operation)
        elif operation.state is OperationState.ACCEPTED:
            state = "accepted"
        elif writing is not None and writing.state == "succeeded":
            state = "written"
        else:
            state = "failed"
            failed = writing or selection
            failure_code = failure_code or (failed.reason if failed else "journal_preparation_failed")
        retryable = False
        if state == "failed":
            retryable = (operation.state is OperationState.COMPLETED
                         and not self._unresolved((selection, writing, *batches))
                         and not (writing is not None and writing.state == "succeeded"))
        elif state == "abandoned_unknown":
            retryable = (not self._has_running_child((selection, writing, *batches))
                         and not self._has_in_flight_model_call((selection, writing, *batches), now=self.tasks.now())
                         and not (writing is not None and writing.state == "succeeded"))
        return JournalTriggerReceipt(op_id, state, replayed,
            selection.task_id if selection else None, writing.task_id if writing else None, failure_code,
            retryable, abandonable)

    def _verify_operation(self, context, target, operation_id, *, authorize_actor=True):
        self.require_running()
        if authorize_actor:
            require(self.tasks.authorize_context(context, action="role.journal.write", observed_at=self.tasks.now()))
        operation = require(self.journal.operations.get(operation_id))
        expected = self.target(context, target.key.kind, target.key.local_date, target.timezone)
        if expected != target or operation.operation.owner != self.OWNER:
            raise _context_mismatch("target")
        if operation.operation.scope != context.scope:
            raise _context_mismatch("scope")
        if operation.operation.idempotency_key != operation_id + ":" + context.key:
            raise _context_mismatch("task_origin")
        if operation.operation.version.lineage_id != digest(target.key):
            raise _context_mismatch("kind_or_date")
        return operation

    def inspect(self, context, target, operation_id):
        """Authorized metadata only; this never retries or returns stored prose."""
        operation = self._verify_operation(context, target, operation_id, authorize_actor=True)
        return self._receipt(context, operation, replayed=True)

    def abandon_unknown(self, context, target, operation_id, *, operator_id, now=None, authorize_actor=True):
        """Mark a stuck unknown trigger as audit-terminal ``abandoned_unknown`` without altering ``model_calls``.

        Unlocks one explicit fresh generation while keeping every original ``model_calls``
        accounting row untouched and never enabling implicit background auto-retry.
        """
        if type(operator_id) is not str or not operator_id.strip() or len(operator_id) > 256:
            raise ValueError("abandoning an unknown trigger requires an explicit operator identity")
        if type(operation_id) is not str or not operation_id.strip() or len(operation_id) > 256:
            raise ValueError("abandoning an unknown trigger requires an explicit operation_id")
        at = now or self.tasks.now()
        with self.runtime.transaction() as connection:
            operation = self._verify_operation(context, target, operation_id, authorize_actor=authorize_actor)
            existing = self._abandoned_record(operation_id)
            if existing is not None:
                return {
                    "operation_id": operation_id,
                    "state": "abandoned_unknown",
                    "retryable": True,
                    "already_abandoned": True,
                    "preserved_model_calls": list(existing.get("preserved_model_calls") or ()),
                }
            eligible, code, reason, preserved = self._can_abandon_unknown(
                context, operation, target=target, now=at,
            )
            if not eligible:
                raise TaskError(code or "journal_trigger_unresolved", reason or "unknown trigger cannot be abandoned")
            audit_doc = {
                "audit_state": "abandoned_unknown",
                "operation_id": operation_id,
                "operator_id": operator_id.strip(),
                "abandoned_at": stamp(at),
                "kind": target.key.kind.value,
                "local_date": target.key.local_date,
                "preserved_model_calls": list(preserved),
            }
            connection.execute(
                "INSERT OR REPLACE INTO runtime_metadata(key, value) VALUES (?, ?)",
                (self.abandoned_key(operation_id), encode(audit_doc)),
            )
        return {
            "operation_id": operation_id,
            "state": "abandoned_unknown",
            "retryable": True,
            "already_abandoned": False,
            "preserved_model_calls": list(preserved),
        }

    def _admit(self, context, target, role_instruction, retry_of, retry_id, *, restore_revision=0):
        if (retry_of is None) != (retry_id is None):
            raise ValueError("explicit retry needs both its original operation and a new request ID")
        parameters = digest([context.key, target, role_instruction])
        if retry_of is not None:
            if not isinstance(retry_id, str) or not retry_id.strip() or len(retry_id) > 256:
                raise ValueError("retry requires a stable bounded request ID")
            previous = self.journal.operations.get(retry_of)
            original_tasks = self._tasks_for(context, retry_of) + self._selection_batches(context, retry_of)
            abandoned = False
            if previous.is_success:
                self.inspect(context, target, retry_of)
                prev_op = previous.unwrap()
                abandoned = prev_op.state is OperationState.UNKNOWN and self._is_abandoned_unknown(retry_of)
                settled = prev_op.state is OperationState.COMPLETED or abandoned
            else:
                # A stale page can retain the original ID after a manual cleanup.
                # Only recreate this exact first attempt when no child remains.
                first_id = "journal-trigger-" + digest([target.key, None])
                if (previous.failure.code != "operation_not_found" or retry_of != first_id
                        or any(original_tasks)):
                    require(previous)
                retry_of = retry_id = None
                settled = True
            unresolved = (
                self._has_running_child(original_tasks)
                or self._has_in_flight_model_call(original_tasks, now=self.tasks.now())
            ) if abandoned else self._unresolved(original_tasks)
            if (not settled or unresolved
                    or (original_tasks[1] is not None and original_tasks[1].state == "succeeded")):
                raise TaskError("journal_trigger_unresolved", "only a settled unsuccessful trigger permits an explicit retry")
        # One first attempt per role/kind/date, across schedules and private windows.
        identity = [target.key, retry_of]
        if restore_revision:
            identity.extend(("restore", restore_revision))
        identifier = "journal-trigger-" + digest(identity)
        operation = OperationRef(identifier, self.OWNER, target.scope, VersionRef(digest(target.key), 1),
                                 identifier + ":" + context.key)
        parameter_hash = digest([parameters, retry_id])
        with self.runtime.transaction():
            existing = self.runtime.read_one("SELECT 1 FROM operations WHERE operation_id = ?", (identifier,))
            if not existing:
                head = self.journal.head(target.key)
                if restore_revision:
                    if head.state is not JournalState.DELETED or head.revision != restore_revision:
                        raise TaskError("journal_revision_conflict", "deleted journal changed")
                elif head.state is not JournalState.ABSENT:
                    return JournalTriggerReceipt(None, head.state.value)
            return require(self.journal.operations.reserve(operation, parameter_hash=parameter_hash,
                                                           observed_at=self.tasks.now()))

    def _settle(self, context, operation, *, interrupted=False):
        require(self.tasks.check_generation())
        unknown = interrupted or self._unresolved(self._tasks_for(context, operation.operation.operation_id)
            + self._selection_batches(context, operation.operation.operation_id))
        return require(self.journal.operations.transition(operation.operation.operation_id,
            expected_state=OperationState.ACCEPTED,
            next_state=OperationState.UNKNOWN if unknown else OperationState.COMPLETED, observed_at=self.tasks.now()))

    def _recover_manual_admission(self, context, target, operation, restore_revision):
        """Reclaim a prior host's abandoned admission only before any writing work."""
        identifier = operation.operation.operation_id
        with self.runtime.transaction() as connection:
            generation = require(self.tasks.check_generation())
            supervisor = connection.execute(
                "SELECT started_at FROM task_supervisor WHERE singleton = 1 AND generation = ?", (generation,)
            ).fetchone()
            current = require(self.journal.operations.get(identifier))
            if (current.state is not OperationState.ACCEPTED or supervisor is None
                    or current.updated_at >= decode_timestamp(supervisor["started_at"])):
                return current
            head = self.journal.head(target.key)
            if restore_revision:
                if head.state is not JournalState.DELETED or head.revision != restore_revision:
                    raise TaskError("journal_revision_conflict", "deleted journal changed")
            elif head.state is not JournalState.ABSENT:
                return current
            children = self._tasks_for(context, identifier) + self._selection_batches(context, identifier)
            if self._unresolved(children):
                return current
            if any(children):
                # A terminal child has a durable receipt. Preserve it for explicit retry.
                return replace(self._settle(context, current), replayed=True)
            now = self.tasks.now()
            connection.execute("UPDATE operations SET updated_at = ? WHERE operation_id = ?",
                               (encode_timestamp(now), identifier))
            return replace(current, replayed=False, updated_at=now)

    async def _trigger(self, context, event, target, role_instruction, *, material_ids, extra=(), retry_of, retry_id, regenerate=False):
        operation = None
        invocation = asyncio.current_task()
        try:
            self.authorize(context, event, role_instruction=role_instruction)
            restore_revision = 0
            if regenerate:
                head = self.journal.head(target.key)
                if head.state is JournalState.DELETED:
                    restore_revision = head.revision
            operation = self._admit(context, target, role_instruction, retry_of, retry_id,
                                    restore_revision=restore_revision)
            if isinstance(operation, JournalTriggerReceipt):
                return Outcome.success(operation)
            if regenerate and operation.replayed and operation.state is OperationState.ACCEPTED:
                operation = self._recover_manual_admission(context, target, operation, restore_revision)
            if operation.replayed:
                return Outcome.success(self._receipt(context, operation, replayed=True))
            self._invocations.add(invocation)
            candidates = await asyncio.to_thread(self.collector.for_day, context, target)
            if extra or restore_revision:
                candidates = replace(candidates, materials=candidates.materials + extra,
                                     restore_revision=restore_revision)
            identifier = operation.operation.operation_id
            if candidates.requires_selection and material_ids is None:
                selected = require(await self.writer.select(context, event, candidates,
                    role_instruction=role_instruction, request_id=identifier + ":select"))
                if selected.run.task.state != "succeeded" or selected.material_ids is None:
                    return Outcome.success(self._receipt(context, self._settle(context, operation)))
                material_ids = selected.material_ids
                # The sleep receipt is evidence for this particular dream even when
                # the model prefers other material from the same day.
                if extra and extra[0].activity and extra[0].material_id not in material_ids:
                    material_ids = (extra[0].material_id, *material_ids[:MAX_JOURNAL_MATERIALS - 1])
            # Selection changes neither content nor references; the writer reads the original candidates.
            require(await self.writer.write_collected(context, event, candidates, role_instruction=role_instruction,
                                                      material_ids=material_ids, request_id=identifier + ":write"))
            return Outcome.success(self._receipt(context, self._settle(context, operation)))
        except asyncio.CancelledError:
            if operation is not None and not isinstance(operation, JournalTriggerReceipt) and not operation.replayed:
                try:
                    self._settle(context, operation, interrupted=True)
                except TaskError:
                    pass  # A replaced host cannot mutate the new host's ledger.
            raise
        except (TaskError, ValueError, sqlite3.IntegrityError) as error:
            if isinstance(error, sqlite3.IntegrityError):
                logging.getLogger(__name__).exception("Journal trigger failed its storage integrity check")
                code = "journal_storage_conflict"
            else:
                code = error.code if isinstance(error, TaskError) else "journal_trigger_input_invalid"
            if operation is not None and not isinstance(operation, JournalTriggerReceipt) and not operation.replayed:
                try:
                    return Outcome.success(self._receipt(context, self._settle(context, operation), failure_code=code))
                except TaskError:
                    pass
            if isinstance(error, TaskError) and code == "journal_context_mismatch":
                return Outcome.failed(code, str(error), details=error.details)
            return Outcome.failed(code, "journal trigger did not complete; inspect its original receipt")
        finally:
            self._invocations.discard(invocation)

    @property
    def active_handles(self):
        return tuple("journal-trigger-" + str(id(task)) for task in self._invocations)

    def cancel_running(self):
        for task in tuple(self._invocations):
            task.cancel()

    async def close(self):
        self._closed = True
        self.cancel_running()
        if self._invocations:
            await asyncio.wait(tuple(self._invocations), timeout=0.25)
