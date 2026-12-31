"""Core-only, versioned management of one original private role and participant."""

from copy import deepcopy
from dataclasses import replace
from datetime import date, timedelta
from zoneinfo import ZoneInfo
import json
import re

from companion_v2.execution.models import TaskError, digest, encode, require, stamp
from companion_v2.foundation.outcome import Outcome
from companion_v2.foundation.refs import OperationRef, RoleOwnerRef, ScopeKind, SourceRef, VersionRef
from companion_v2.identity_policy.models import AuthorizationTier, GrantState
from companion_v2.identity_policy.object_access import ObjectAccessPolicy
from companion_v2.sources.dependencies import (
    active_validation_batch,
    prefetch_sources_in_batch,
    validation_batch,
)
from companion_v2.sources.models import SourceRecord
from companion_v2.storage.models import OperationState
from companion_v2.storage.read_cache import cached_dual_read, mutate_table
from companion_v2.storage.repositories import OperationRepository, _operation_from_row
from companion_v2.role_work.models import (RoleActivity, RoleActivityState as State, RoleArtifact,
    RoleArtifactKind, RoleArtifactJournalMeaning)
from companion_v2.role_work.work_models import RoleWorkSpec
from companion_v2.role_work.journal import codec
from companion_v2.role_work.journal.models import (DreamRecall, JournalContext, JournalDraft, JournalKey,
    JournalKind, JournalOrigin, JournalRef, JournalState)
from companion_v2.role_work.journal.triggers import MAX_DIARY_BACKFILL_DAYS

from .configuration import DEFAULTS, GROUP, OWNER as CONFIGURATION_OWNER, target_for, values
from .runtime import normalize_sleep_title


_LIFE_STATUS_TABLES = frozenset({
    "role_journals",
    "role_journal_derivatives",
    "role_activities",
    "role_activity_revisions",
    "role_artifacts",
    "operations",
    mutate_table("sources"),
    "source_dependencies",
    "identity_policy_metadata",
    "identity_bindings",
    "identity_grants",
    "role_bindings",
    "object_policy_metadata",
    "subject_access_tiers",
    "access_objects",
    "object_access_shares",
    "conversation_inputs",
    "conversation_batches",
    "conversation_native_observations",
    "runtime_metadata",
})
_LIFE_STATUS_CACHE_BUCKET_SECONDS = 15
MISSING_DIARY_LOOKBACK_DAYS = 14


class RoleLifeManagement:
    def __init__(self, app, context):
        self.app, self.context, self.runtime = app, context, app.runtime
        self.life = app.life_runtime.for_context(context)
        self.policy = ObjectAccessPolicy(self.runtime)
        self.operations = OperationRepository(self.runtime)
        self.config_operations = OperationRepository(app.configuration.store)
        self.owner = RoleOwnerRef(context.scope.installation_id, context.scope.bot_id, context.role_binding.role.subject_id)

    def authorize(self, operator):
        c, now = self.context, self.app.now()
        if c.scope.kind is not ScopeKind.PRIVATE or c.audience.recipients != (c.actor.subject,):
            raise TaskError("life_scope_invalid", "select one private participant")
        current = require(self.app.tasks.identity.resolve_authenticated(c.actor.principal, observed_at=now))
        binding = require(self.app.tasks.identity.resolve_role(c.scope, observed_at=now))
        if (current.subject != c.actor.subject or current.binding_id != c.actor.binding_id
                or current.binding_revision != c.actor.binding_revision or binding != c.role_binding):
            raise TaskError("life_target_changed", "selected participant or role binding changed")
        return require(self.policy.scope_access(operator, scope=c.scope, action="role.life.manage",
                                               observed_at=now, core_only=True))

    def token(self, operator, access, identifier="life", revision=0):
        return digest(["life-management.v1", operator.subject, operator.binding_id, operator.binding_revision,
                       self.context.key, access.policy_revision, identifier, revision])

    def _activity(self, identifier, *, current=True):
        try:
            a = self.app.role_life.activity(identifier, owner=self.owner)
        except KeyError:
            raise TaskError("life_activity_unavailable", "activity is unavailable") from None
        if a.scope != self.context.scope or a.work is None or current and a.work.context_key != self.context.key:
            raise TaskError("life_context_changed", "activity belongs to another authority")
        return a

    def _activities(self):
        cursor = None
        while True:
            page = self.app.role_life.activities_for_role(self.owner, limit=100, after_id=cursor)
            for activity in page:
                if activity.scope == self.context.scope and activity.work:
                    yield activity
            if len(page) < 100:
                return
            cursor = page[-1].activity_id

    def _project_activity(
        self,
        a,
        operator,
        access,
        *,
        now=None,
        reading_tasks=None,
        reading_unknown_calls=None,
    ):
        unavailable = None
        if a.work.source:
            check = self.app.role_journal.sources.validate_reference_for_audience(a.work.source,
                recipient=self.context.actor.subject, observed_at=now or self.app.now())
            unavailable = check.failure.code if check.failure else None
        task = None
        if a.work.kind == "reading":
            task_id = "reading-task-" + digest([a.work.context_key, a.activity_id, a.work.request_id])
            if reading_tasks is not None:
                row = reading_tasks.get(task_id)
                unknown = task_id in reading_unknown_calls if reading_unknown_calls is not None else False
            else:
                row = self.runtime.read_one("SELECT state, record_json FROM execution_tasks WHERE task_id = ?", (task_id,))
                unknown = self.runtime.read_one("SELECT 1 FROM model_calls WHERE task_id = ? AND state IN ('reserved','dispatched','unknown')", (task_id,))
            if row:
                task = {"task_id": task_id, "state": "unknown" if unknown else row["state"],
                        "reason": json.loads(row["record_json"])["reason"]}
        projected_title = (
            normalize_sleep_title(a.description, sleep_kind=a.sleep.kind if a.sleep else None)
            if a.work.kind == "sleep"
            else a.description
        )
        return {"activity_id": a.activity_id, "revision": a.revision, "kind": a.work.kind,
            "current_context": a.work.context_key == self.context.key,
            "state": a.state.value, "title": projected_title, "checkpoint": a.checkpoint,
            "started_at": a.started_at.isoformat(), "updated_at": a.updated_at.isoformat(),
            "due_at": a.work.due_at.isoformat() if a.work.due_at else None,
            "start_offset": a.work.start_offset, "end_offset": a.work.end_offset,
            "sleep": ({"kind": a.sleep.kind, "target_minutes": a.sleep.target_minutes,
                "slept_seconds": a.sleep.slept_seconds, "interruptions": a.sleep.interruptions,
                "early_interruptions": a.sleep.early_interruptions,
                "quality_range": [a.sleep.quality_min, a.sleep.quality_max],
                "wake_until": a.sleep.wake_until.isoformat() if a.sleep.wake_until else None,
                "oversleep_minutes": a.sleep.oversleep_minutes} if a.sleep else None),
            "reflection": a.reading.reflection if a.reading and unavailable is None else None,
            "unavailable_reason": unavailable, "task": task,
            "view_token": self.token(operator, access, a.activity_id, a.revision)}

    def _journal(self, key, operator, access, *, now=None, row=None, target=None):
        now = now or self.app.now()
        journal = self.app.role_journal
        entry_key = digest(key)
        if row is not None:
            head = codec.head_from_row(row)
        else:
            head = journal.head(key)
        if head.state is JournalState.ABSENT:
            return None
        if target is None:
            ctx_row = row if row is not None else self.runtime.read_one(
                "SELECT context_json FROM role_journals WHERE entry_key = ?", (entry_key,)
            )
            target = codec.context(json.loads(ctx_row["context_json"]))
        if target.scope != self.context.scope:
            return None
        data = {"kind": key.kind.value, "local_date": key.local_date, "revision": head.revision,
                "state": head.state.value, "body": None, "afterglow": None, "recall": None,
                "summary": None, "dream_fragments": [], "unavailable_reason": None,
                "unavailable_details": {}, "dependent_journals": [],
                "view_token": self.token(operator, access, entry_key, head.revision)}
        if head.state is JournalState.ACTIVE:
            try:
                entry = journal.get_for_audience(
                    key,
                    scope=self.context.scope,
                    recipient=self.context.actor.subject,
                    observed_at=now,
                )
                for source in entry.draft.sources:
                    require(journal.sources.validate_reference_for_audience(source,
                        recipient=self.context.actor.subject, observed_at=now))
                data.update(body=entry.draft.body, afterglow=entry.draft.afterglow,
                            recall=entry.draft.recall.value if entry.draft.recall else None)
                derived = journal.derivatives(key, observed_at=now, _validated_entry=entry)
                if derived:
                    data.update(summary=derived.material.summary, dream_fragments=derived.material.dream_fragments)
            except TaskError as error:
                data["unavailable_reason"] = error.code
                data["unavailable_details"] = error.details
                if error.code == "journal_dependency_changed":
                    pending = journal.preview_dependency_realign(
                        key, scope=self.context.scope, recipient=self.context.actor.subject, observed_at=now,
                    )
                    if pending:
                        data["unavailable_details"] = {**error.details, "realign_token": pending}
        return data

    def _journal_dependency_index(self):
        rows = self.runtime.read_all(
            """SELECT * FROM role_journals WHERE owner_key = ? AND state = 'active'
               AND json_extract(context_json, '$.scope') = json(?)""",
            (digest(self.owner), encode(self.context.scope)),
        )
        children = {}
        for row in rows:
            try:
                entry = codec.entry_from_row(row)
            except (AttributeError, KeyError, TypeError, ValueError):
                continue
            if entry.draft.context.scope != self.context.scope:
                continue
            for dependency in entry.draft.journals:
                children.setdefault(dependency, set()).add(entry.reference)
        return children

    @staticmethod
    def _journal_dependents(reference, children):
        descendants = set()
        pending = [reference]
        while pending:
            current = pending.pop()
            for child in children.get(current, ()):
                if child not in descendants and child != reference:
                    descendants.add(child)
                    pending.append(child)
        keys = (item.key for item in descendants)
        return [
            {"kind": item.kind.value, "local_date": item.local_date}
            for item in sorted(keys, key=lambda item: (item.local_date, item.kind.value))
        ]

    @staticmethod
    def _reading_shelf(groups, page):
        # A single import can span more than the legacy 30-activity cursor.
        # Source identity, not the display title, determines membership.
        books = sorted(groups.values(), key=lambda parts: parts[0].started_at, reverse=True)
        per_page = 3
        pages = max(1, (len(books) + per_page - 1) // per_page)
        page = min(page, pages)
        start = (page - 1) * per_page
        titles = [re.sub(r" · \d+–\d+ / \d+ 字符$", "", parts[0].description) for parts in books]
        visible, cards = [], []
        for index, parts in enumerate(books[start:start + per_page], start):
            parts.sort(key=lambda a: (a.work.start_offset or 0, a.activity_id))
            visible.extend(parts)
            cards.append({"title": titles[index], "parts": [a.activity_id for a in parts]})
        return visible, {"page": page, "pages": pages, "titles": titles, "books": cards}

    def status(self, operator, *, before=None, after_activity=None, after_reading=None, after_sleep=None,
               reading_page=None):
        access = self.authorize(operator)
        # Cursor pages include unavailable/deleted records; a damaged source never hides the rest of the archive.
        if before is not None:
            date.fromisoformat(before)
        if reading_page is not None and (type(reading_page) is not int or reading_page < 1 or after_reading):
            raise ValueError("invalid reading page")
        for cursor_value in (after_activity, after_reading, after_sleep):
            if cursor_value is not None and (not isinstance(cursor_value, str) or len(cursor_value) > 512):
                raise ValueError("invalid activity cursor")
        now = self.app.now()
        if self.life._workers or self.life.results:
            with self.runtime.read_snapshot(), validation_batch(self.runtime, now):
                return self._status_in_snapshot(operator, access, now, before=before, after_activity=after_activity,
                                                after_reading=after_reading, after_sleep=after_sleep, reading_page=reading_page)
        daily = self.app.journal_schedule._schedules.get(self.life.schedule_id)
        daily_next = daily.next_at.isoformat() if daily else None
        cache_key = (
            "role_life.status",
            self.context.key,
            operator.subject.subject_id,
            access.policy_revision,
            before,
            after_activity,
            after_reading,
            reading_page,
            after_sleep,
            self.app.state,
            self.life.failure_code,
            daily_next,
            self.life.next_reading_at,
            int(now.timestamp() // _LIFE_STATUS_CACHE_BUCKET_SECONDS),
        )

        def _load_status():
            with self.runtime.read_snapshot(), validation_batch(self.runtime, now):
                return self._status_in_snapshot(operator, access, now, before=before, after_activity=after_activity,
                                                after_reading=after_reading, after_sleep=after_sleep, reading_page=reading_page)

        return deepcopy(
            cached_dual_read(
                self.runtime,
                cache_key,
                _LIFE_STATUS_TABLES,
                _load_status,
                singleflight=True,
            )
        )

    def _dream_states(self, sleeps, days, receipts, *, enabled):
        """A trigger or wake source alone never establishes that a dream was written."""
        completed = [a for a in sleeps if a.state is State.COMPLETED and a.work.context_key == self.context.key]
        if not completed:
            return {}
        dates = tuple({days[a.activity_id] for a in completed})
        marks = ",".join("?" for _ in dates)
        rows = self.runtime.read_all(
            f"""SELECT local_date, state, context_json FROM role_journals
                WHERE owner_key = ? AND kind = 'dream' AND local_date IN ({marks})""",
            (digest(self.owner), *dates))
        states = {row["local_date"]: row["state"] for row in rows
                  if codec.context(json.loads(row["context_json"])).scope == self.context.scope}
        for receipt in receipts:
            if receipt.get("kind") != "dream" or not receipt.get("local_date") or receipt["local_date"] in states:
                continue
            if receipt.get("retryable"):
                status = "retryable"
            elif receipt["state"] in ("accepted", "unknown", "uncertain"):
                status = "unresolved"
            else:
                status = "attempted"
            states[receipt["local_date"]] = status
        wake_ids = {a.activity_id: "life-source-" + digest(
            [self.context.key, "sleep-completed-" + a.activity_id, a.updated_at]) for a in completed}
        marks = ",".join("?" for _ in wake_ids)
        sources = {r["source_id"] for r in self.runtime.read_all(
            f"SELECT source_id FROM sources WHERE source_id IN ({marks})", tuple(wake_ids.values()))}
        result = {}
        for activity in completed:
            identifier = activity.activity_id
            status = states.get(days[identifier])
            if status != "active" and not enabled:
                status = "disabled"
            if status is None:
                status = "attempted" if wake_ids[identifier] in sources else "absent"
            result[identifier] = status
        return result

    def _status_in_snapshot(self, operator, access, now, *, before=None, after_activity=None,
                            after_reading=None, after_sleep=None, reading_page=None):
        config = require(self.app.configuration.read(operator, target=target_for(self.context), group_id=GROUP,
                                                      observed_at=now))
        rows = self.runtime.read_all("""SELECT * FROM role_journals WHERE owner_key = ?
            AND local_date IN (SELECT DISTINCT local_date FROM role_journals WHERE owner_key = ?
                AND (? IS NULL OR local_date < ?) ORDER BY local_date DESC LIMIT 50)
            ORDER BY local_date DESC, kind""", (digest(self.owner), digest(self.owner), before, before))
        batch = active_validation_batch(self.runtime, now)
        if batch is not None and rows:
            row_cache = batch.extras.setdefault("role_journal.rows", {})
            entry_cache = batch.extras.setdefault("role_journal.entries", {})
            entry_keys = []
            for row in rows:
                ek = row["entry_key"]
                row_cache[ek] = row
                entry_keys.append(ek)
            deriv_cache = batch.extras.setdefault("role_journal.derivatives_rows", {})
            for ek in entry_keys:
                deriv_cache.setdefault(ek, None)
            placeholders = ",".join("?" for _ in entry_keys)
            for drow in self.runtime.read_all(
                f"SELECT * FROM role_journal_derivatives WHERE entry_key IN ({placeholders})",
                tuple(entry_keys),
            ):
                deriv_cache[drow["entry_key"]] = drow
            # Pre-batch all ancestor journal rows and referenced sources via IN (...)
            # to eliminate N+1 point queries across 50-day journal graphs.
            journal_sources = []
            seen_journal_sources = set()
            pending_journal_rows = list(rows)
            visited_entry_keys = set()
            while pending_journal_rows:
                missing_ancestor_keys = []
                seen_ancestor_keys = set()
                for jrow in pending_journal_rows:
                    ek = jrow["entry_key"]
                    if ek in visited_entry_keys:
                        continue
                    visited_entry_keys.add(ek)
                    if jrow["state"] != JournalState.ACTIVE.value:
                        continue
                    cached_entry = entry_cache.get(ek)
                    if cached_entry is not None and cached_entry[0] == jrow["revision"]:
                        entry = cached_entry[1]
                    else:
                        try:
                            entry = codec.entry_from_row(jrow)
                        except (AttributeError, KeyError, TypeError, ValueError):
                            continue
                        entry_cache[ek] = (jrow["revision"], entry)
                    for src in entry.draft.sources:
                        if src not in seen_journal_sources:
                            seen_journal_sources.add(src)
                            journal_sources.append(src)
                    for act in entry.activity_evidence:
                        if act.work is not None and act.work.source is not None and act.work.source not in seen_journal_sources:
                            seen_journal_sources.add(act.work.source)
                            journal_sources.append(act.work.source)
                        if act.reading is not None and act.reading.source not in seen_journal_sources:
                            seen_journal_sources.add(act.reading.source)
                            journal_sources.append(act.reading.source)
                    for ref in entry.draft.journals:
                        dep_ek = digest(ref.key)
                        if dep_ek in row_cache:
                            dep_row = row_cache[dep_ek]
                            if dep_row is not None and dep_ek not in visited_entry_keys and dep_ek not in seen_ancestor_keys:
                                seen_ancestor_keys.add(dep_ek)
                                missing_ancestor_keys.append(dep_ek)
                        elif dep_ek not in seen_ancestor_keys:
                            seen_ancestor_keys.add(dep_ek)
                            missing_ancestor_keys.append(dep_ek)
                to_fetch = [k for k in missing_ancestor_keys if k not in row_cache]
                for start in range(0, len(to_fetch), 200):
                    chunk = to_fetch[start:start + 200]
                    ph = ",".join("?" for _ in chunk)
                    fetched = self.runtime.read_all(
                        f"SELECT * FROM role_journals WHERE entry_key IN ({ph})",
                        tuple(chunk),
                    )
                    found = set()
                    for frow in fetched:
                        fek = frow["entry_key"]
                        found.add(fek)
                        row_cache[fek] = frow
                    for fek in chunk:
                        if fek not in found:
                            row_cache[fek] = None
                pending_journal_rows = [
                    row_cache[k] for k in missing_ancestor_keys
                    if row_cache.get(k) is not None and k not in visited_entry_keys
                ]
            if journal_sources:
                prefetch_sources_in_batch(self.runtime, batch, journal_sources)
        dependency_index = self._journal_dependency_index() if rows else {}
        journals = []
        distinct_dates = set()
        last_local_date = None
        for row in rows:
            target = codec.context(json.loads(row["context_json"]))
            distinct_dates.add(target.key.local_date)
            last_local_date = target.key.local_date
            if target.scope == self.context.scope:
                journal = self._journal(target.key, operator, access, now=now, row=row, target=target)
                reference = JournalRef(target.key, journal["revision"])
                dependents = self._journal_dependents(reference, dependency_index)
                journal["dependent_journals"] = dependents[:20]
                journal["dependent_journal_count"] = len(dependents)
                journals.append(journal)
        archive = self.app.role_life.archive_activities(self.owner, self.context.scope,
                                                       after_id=after_activity, limit=31)
        activities = archive[:30]
        cursor = activities[-1].activity_id if len(archive) > 30 else None
        shelf = None
        if reading_page is None:
            reading_archive = self.app.role_life.archive_activities(self.owner, self.context.scope,
                                                                   after_id=after_reading, limit=31, kind="reading")
            reading_activities = reading_archive[:30]
            next_reading_activity = reading_activities[-1].activity_id if len(reading_archive) > 30 else None
        else:
            reading_activities, next_reading_activity = [], None
        sleep_archive = self.app.role_life.archive_activities(self.owner, self.context.scope,
                                                             after_id=after_sleep, limit=31, kind="sleep")
        sleep_activities = sleep_archive[:30]
        next_sleep_activity = sleep_activities[-1].activity_id if len(sleep_archive) > 30 else None
        books = {}
        sources = {
            a.work.source for a in (*activities, *reading_activities)
            if a.work.kind == "reading" and a.work.source is not None
        }
        if sources or reading_page is not None:
            groups = {}
            for activity in self._activities():
                if activity.work.kind != "reading":
                    continue
                if reading_page is not None:
                    groups.setdefault(activity.work.source or activity.activity_id, []).append(activity)
                if activity.work.source is not None and (reading_page is not None or activity.work.source in sources):
                    progress = books.setdefault(activity.work.source, {"total": 0, "completed": 0})
                    progress["total"] += 1
                    if (activity.state is State.COMPLETED and activity.reading is not None
                            and activity.reading.source == activity.work.source
                            and activity.reading.content_hash == activity.work.content_hash
                            and (activity.reading.start_offset, activity.reading.end_offset)
                                == (activity.work.start_offset, activity.work.end_offset)):
                        progress["completed"] += 1
            if reading_page is not None:
                reading_activities, shelf = self._reading_shelf(groups, reading_page)
        # Receipts store the journal key as a digest. Match the actual key, never
        # the date of the retry request (which can be after local midnight).
        settings = values(config)
        zone = ZoneInfo((self.life.settings or {}).get("timezone") or settings["timezone"])
        sleep_days = {a.activity_id: a.updated_at.astimezone(zone).date().isoformat()
                      for a in sleep_activities}
        known_targets = {}

        def index_day(day):
            for kind in JournalKind:
                key = JournalKey(self.owner, kind, day)
                known_targets[digest(key)] = {"kind": kind.value, "local_date": day}

        for day in distinct_dates.union(sleep_days.values()):
            index_day(day)
        receipts = []
        for key, result in self.life.results.items():
            if result is None:
                continue
            if result.failure:
                receipts.append({"key": key, "state": "failed", "code": result.failure.code})
            else:
                value = result.unwrap()
                task = getattr(value, "task", None)
                receipts.append({"key": key, "state": getattr(value, "state", None) or (task.state if task else "complete"),
                    "operation_id": getattr(value, "operation_id", None),
                    "code": getattr(value, "failure_code", None)})
        # Trigger receipts survive restarts and contain no journal body.
        triggers = self.app.journal_triggers
        persisted = self.runtime.read_all("""SELECT * FROM operations
            WHERE owner = ? AND idempotency_key = operation_id || ':' || ?
            ORDER BY created_at DESC, rowid DESC LIMIT 40""", (triggers.OWNER, self.context.key))
        persisted_ids = {row["operation_id"] for row in persisted}
        receipts = [r for r in receipts if r.get("operation_id") not in persisted_ids]
        newest = set()
        active_journal_targets = {
            (j["kind"], j["local_date"]) for j in journals if j["state"] == JournalState.ACTIVE.value
        }
        for row in persisted:
            operation = _operation_from_row(row, replayed=False)
            if (operation.operation.scope != self.context.scope
                    or operation.operation.idempotency_key != row["operation_id"] + ":" + self.context.key):
                continue
            receipt = triggers._receipt(self.context, operation)
            lineage = operation.operation.version.lineage_id
            if lineage not in known_targets:
                created = operation.created_at.astimezone(zone).date()
                for delta in (0, -1, 1, *range(-2, -(MAX_DIARY_BACKFILL_DAYS + 1), -1)):
                    index_day((created + timedelta(days=delta)).isoformat())
                    if lineage in known_targets:
                        break
            target = dict(known_targets.get(lineage, {}))
            is_newest = lineage not in newest
            newest.add(lineage)
            target_has_body = bool(target) and (target.get("kind"), target.get("local_date")) in active_journal_targets
            # Only the newest failed/abandoned attempt for this day/kind can be retried.
            retryable = receipt.retryable and bool(target) and is_newest and not target_has_body
            abandonable = receipt.abandonable and bool(target) and is_newest and not target_has_body
            receipts.append({**target, "key": row["operation_id"], "state": receipt.state,
                "code": receipt.failure_code, "operation_id": row["operation_id"],
                "created_at": stamp(operation.created_at),
                "retryable": retryable, "abandonable": abandonable})
        dream_states = self._dream_states(sleep_activities, sleep_days, receipts, enabled=settings["dream_enabled"])
        today_date = now.astimezone(zone).date()
        today_local_date = today_date.isoformat()
        missing_start = (today_date - timedelta(days=MISSING_DIARY_LOOKBACK_DAYS)).isoformat()
        missing_end = (today_date - timedelta(days=1)).isoformat()
        covered_diary_dates = set()
        for jrow in self.runtime.read_all(
            """SELECT local_date, context_json FROM role_journals
               WHERE owner_key = ? AND kind = ? AND state IN ('active', 'deleted')
                 AND local_date >= ? AND local_date <= ?""",
            (digest(self.owner), JournalKind.DIARY.value, missing_start, missing_end),
        ):
            try:
                jtarget = codec.context(json.loads(jrow["context_json"]))
            except (KeyError, TypeError, ValueError):
                continue
            if jtarget.scope == self.context.scope:
                covered_diary_dates.add(jrow["local_date"])
        diary_receipt_by_date = {}
        for item in receipts:
            if (item.get("kind") == JournalKind.DIARY.value
                    and item.get("local_date")
                    and item["local_date"] not in diary_receipt_by_date):
                diary_receipt_by_date[item["local_date"]] = item
        missing_diary_dates = []
        for offset in range(1, MISSING_DIARY_LOOKBACK_DAYS + 1):
            day_str = (today_date - timedelta(days=offset)).isoformat()
            if day_str in covered_diary_dates:
                continue
            matched = diary_receipt_by_date.get(day_str)
            matched_state = matched.get("state") if matched else None
            missing_diary_dates.append({
                "local_date": day_str,
                "state": matched_state if matched_state in ("failed", "unknown", "abandoned_unknown") else "absent",
                "operation_id": matched.get("operation_id") if matched else None,
                "retryable": bool(matched.get("retryable")) if matched else False,
                "abandonable": bool(matched.get("abandonable")) if matched else False,
            })
        # Retain the aggregate for older clients. Eligibility is target-specific.
        journal_unresolved = any(
            item.get("retryable") is not None and item.get("state") in ("unknown", "uncertain", "accepted")
            for item in receipts)
        daily = self.app.journal_schedule._schedules.get(self.life.schedule_id)
        body_sleep = self.app.role_state.body_clock.read(self.context, now=now)
        sleep_schedule = self.app.life_runtime.sleep_schedule_status(self.life, config, body_sleep=body_sleep, now=now)
        scope = self.context.scope
        window_label = f"{scope.platform} · 会话 {scope.native_scope_id}"
        if batch is not None:
            activity_sources = [
                a.work.source
                for a in (*activities, *reading_activities, *sleep_activities)
                if a.work is not None and a.work.source is not None
            ]
            if activity_sources:
                prefetch_sources_in_batch(self.runtime, batch, activity_sources)
        reading_task_ids = list(dict.fromkeys(
            "reading-task-" + digest([a.work.context_key, a.activity_id, a.work.request_id])
            for a in (*activities, *reading_activities)
            if a.work is not None and a.work.kind == "reading"
        ))
        reading_tasks = {}
        reading_unknown_calls = set()
        if reading_task_ids:
            for start in range(0, len(reading_task_ids), 200):
                chunk = reading_task_ids[start:start + 200]
                ph = ",".join("?" for _ in chunk)
                for trow in self.runtime.read_all(
                    f"SELECT task_id, state, record_json FROM execution_tasks WHERE task_id IN ({ph})",
                    tuple(chunk),
                ):
                    reading_tasks[trow["task_id"]] = trow
                for mrow in self.runtime.read_all(
                    f"SELECT DISTINCT task_id FROM model_calls WHERE task_id IN ({ph}) AND state IN ('reserved','dispatched','unknown')",
                    tuple(chunk),
                ):
                    reading_unknown_calls.add(mrow["task_id"])
        return {"role_id": self.owner.persona_id, "participant": scope.native_scope_id,
            "window_label": window_label,
            "host_state": self.app.state, "config": settings, "edit_token": config.edit_token,
            "view_token": self.token(operator, access), "failure_code": self.life.failure_code,
            "next_diary_at": daily.next_at.isoformat() if daily else None,
            "next_sleep_at": sleep_schedule["next_sleep_at"], "sleep_schedule": sleep_schedule,
            "next_reading_at": self.life.next_reading_at,
            "body_sleep": body_sleep,
            "activities": [{**self._project_activity(a, operator, access, now=now,
                                                     reading_tasks=reading_tasks,
                                                     reading_unknown_calls=reading_unknown_calls),
                            "book_progress": books.get(a.work.source)} for a in activities],
            "next_activity": cursor,
            "reading_activities": [{**self._project_activity(a, operator, access, now=now,
                                                             reading_tasks=reading_tasks,
                                                             reading_unknown_calls=reading_unknown_calls),
                                    "book_progress": books.get(a.work.source)} for a in reading_activities],
            "next_reading_activity": next_reading_activity,
            **({"reading_shelf": shelf} if shelf is not None else {}),
            "sleep_activities": [{**self._project_activity(a, operator, access, now=now),
                                  "dream_date": sleep_days[a.activity_id],
                                  "dream_state": dream_states.get(a.activity_id)} for a in sleep_activities],
            "next_sleep_activity": next_sleep_activity,
            "journals": journals,
            "today_local_date": today_local_date,
            "backfill_max_days": MAX_DIARY_BACKFILL_DAYS,
            "missing_diary_dates": missing_diary_dates,
            "next_date": last_local_date if len(distinct_dates) == 50 else None,
            "receipts": receipts[-60:], "running": list(self.life._workers),
            "journal_unresolved": journal_unresolved}

    def sleep_status(self, operator, *, access=None):
        """Small shared-schedule projection for role-state management views."""
        if access is None:
            self.authorize(operator)
        now = self.app.now()
        config = require(self.app.configuration.read(operator, target=target_for(self.context), group_id=GROUP,
                                                      observed_at=now))
        body_sleep = self.app.role_state.body_clock.read(self.context, now=now)
        return {"sleep_schedule": self.app.life_runtime.sleep_schedule_status(self.life, config, body_sleep=body_sleep, now=now),
                "body_sleep": body_sleep}

    def operation_id(self, prefix, operator, key):
        # Preserve pre-partitioning retries only in their original private scope.
        legacy = prefix + digest([operator.subject, key])
        receipt = self.config_operations.get(legacy)
        if not receipt.is_success:
            receipt = self.operations.get(legacy)
        if prefix != "life-config-" and receipt.is_success and receipt.unwrap().operation.scope == self.context.scope:
            return legacy
        allowed_owners = (CONFIGURATION_OWNER,
                          *getattr(self.app.configuration._owners.get(CONFIGURATION_OWNER),
                                   "legacy_owner_ids", ()))
        if (receipt.is_success and receipt.unwrap().operation.scope == self.context.scope
                and receipt.unwrap().operation.owner in allowed_owners):
            return legacy
        return prefix + digest([operator.subject, self.context.key, key])

    def configuration_operation_owner(self, operation_id):
        """Use a retired owner only to replay its exact persisted receipt."""
        owner = self.app.configuration._owners.get(CONFIGURATION_OWNER)
        legacy_ids = tuple(getattr(owner, "legacy_owner_ids", ()))
        receipt = self.config_operations.get(operation_id)
        if not receipt.is_success:
            receipt = self.operations.get(operation_id)
        if (receipt.is_success and receipt.unwrap().operation.scope == self.context.scope
                and receipt.unwrap().operation.owner in legacy_ids):
            return receipt.unwrap().operation.owner
        return CONFIGURATION_OWNER

    def configure(self, operator, data):
        self.authorize(operator)
        changes = data["changes"]
        if type(changes) is not dict or set(changes) - set(DEFAULTS):
            raise ValueError("unknown routine fields")
        target = target_for(self.context)
        current = require(self.app.configuration.read(operator, target=target, group_id=GROUP, observed_at=self.app.now()))
        normalized = {GROUP + "." + k: v for k, v in changes.items()}
        preview = require(self.app.configuration.preview_changes(operator, target=target, group_id=GROUP,
            changes=normalized, observed_at=self.app.now()))
        values(replace(current, fields=preview.after))
        op_id = self.operation_id("life-config-", operator, data["operation_key"])
        operation = OperationRef(op_id, self.configuration_operation_owner(op_id), self.context.scope,
                                 VersionRef(op_id, 1), op_id)
        with self.runtime.transaction():
            receipt = require(self.app.configuration.patch(operator, target=target, group_id=GROUP,
                operation=operation, expected_edit_token=data["edit_token"], changes=normalized, observed_at=self.app.now()))
            if not receipt.replayed and "enabled" in changes:
                self._grants(changes["enabled"], op_id)
        self.app.notify()
        return {"operation_id": op_id, "replayed": receipt.replayed}

    def _grants(self, enabled, op_id):
        identity = self.app.tasks.identity
        prefix = "life-grant-" + digest(self.context.key) + ":"
        for grant in identity.snapshot().grants:
            if (grant.grant_id.startswith("life-grant-") and grant.scope == self.context.scope
                    and grant.subject == self.context.actor.subject and grant.state is GrantState.ACTIVE):
                identity.revoke_grant(grant.grant_id, revoked_at=self.app.now(), expected_revision=identity.revision)
        if enabled:
            for action in ("role.life.run", "role.life.read", "role.journal.write", "role.reading.record"):
                identity.issue_grant(grant_id=prefix + digest([op_id, action]), subject=self.context.actor.subject,
                    scope=self.context.scope, capability=action, tier=AuthorizationTier.STANDARD,
                    valid_from=self.app.now(), expected_revision=identity.revision)

    def sync_configuration_grant(self, operator, enabled, receipt):
        """Keep the generic settings editor on the same grant path as this manager."""
        now = self.app.now()
        require(self.policy.scope_access(operator, scope=self.context.scope, action="configuration.write",
                                         observed_at=now, core_only=True))
        self.app.tasks._context(self.context, now)
        current = require(self.app.configuration.read(operator, target=target_for(self.context), group_id=GROUP,
                                                      observed_at=now))
        if current.values[GROUP + ".enabled"] is not enabled:
            return

        identity, context = self.app.tasks.identity, self.context
        prefix = "life-grant-" + digest(context.key) + ":"
        actions = ("role.life.run", "role.life.read", "role.journal.write", "role.reading.record")
        if not receipt["replayed"]:
            self._grants(enabled, receipt["operation_id"])
            return

        if not enabled:
            for grant in identity.snapshot().grants:
                if (grant.grant_id.startswith(prefix) and grant.scope == context.scope
                        and grant.subject == context.actor.subject and grant.state is GrantState.ACTIVE):
                    identity.revoke_grant(grant.grant_id, revoked_at=now, expected_revision=identity.revision)
            return

        grants = identity.snapshot().grants
        for action in actions:
            grant_id = prefix + digest([receipt["operation_id"], action])
            if any(grant.grant_id == grant_id for grant in grants):
                continue
            if any(grant.grant_id.startswith(prefix) and grant.scope == context.scope
                   and grant.subject == context.actor.subject and grant.capability == action
                   and grant.state is GrantState.ACTIVE for grant in grants):
                continue
            identity.issue_grant(grant_id=grant_id, subject=context.actor.subject, scope=context.scope,
                capability=action, tier=AuthorizationTier.STANDARD, valid_from=now,
                expected_revision=identity.revision)

    def _add_text(self, data, op_id):
        text, title = data["text"], data["title"]
        if (type(text) is not str or not text.strip() or len(text) > 262144
                or type(title) is not str or not title.strip() or len(title) > 160):
            raise ValueError("provide a title and 1..262144 characters of original text")
        now = self.app.now()
        source = SourceRef("book-" + digest(op_id), GROUP, self.context.scope, VersionRef(op_id, 1), now)
        require(self.app.role_journal.sources.publish(SourceRecord(source, self.context.audience, digest(text), text), observed_at=now))
        identifiers = []
        # Every nonblank passage is represented by an exact original span.
        for start in range(0, len(text), 6000):
            end = min(start + 6000, len(text))
            if not text[start:end].strip():
                continue
            identifier = "book-part-" + digest([op_id, start])
            work = RoleWorkSpec("reading", self.context.key, identifier, source, digest(text), start, end)
            self.app.role_life.add_activity(RoleActivity(identifier, self.owner.persona_id, self.context.scope,
                now, State.PLANNED, description=f"{title} · {start + 1}–{end} / {len(text)} 字符", work=work))
            identifiers.append(identifier)
        self.app.role_life.add_artifact(RoleArtifact("book-" + digest(op_id), identifiers[0], RoleArtifactKind.TEXT,
            source, now, journal_meaning=RoleArtifactJournalMeaning.READING), owner=self.owner)
        return {"activity_ids": identifiers}

    def _resolve_trigger_target(self, operation_id, data):
        triggers = self.app.journal_triggers
        timezone_name = data.get("timezone") or (self.life.settings or {}).get("timezone") or "Asia/Shanghai"
        ZoneInfo(timezone_name)
        kind_raw = data.get("kind")
        local_date = data.get("local_date")
        if not kind_raw or not local_date:
            binding_key_fn = getattr(triggers, "binding_key", None)
            if callable(binding_key_fn):
                binding_row = self.runtime.read_one(
                    "SELECT value FROM runtime_metadata WHERE key = ?",
                    (binding_key_fn(operation_id),),
                )
                binding = json.loads(binding_row["value"]) if binding_row is not None else {}
                kind_raw = kind_raw or binding.get("kind")
                local_date = local_date or binding.get("local_date")
        if not kind_raw or not local_date:
            op = require(self.operations.get(operation_id))
            zone = ZoneInfo(timezone_name)
            created = op.created_at.astimezone(zone).date()
            for delta in (0, -1, 1, *range(-2, -(MAX_DIARY_BACKFILL_DAYS + 1), -1)):
                candidate_day = (created + timedelta(days=delta)).isoformat()
                for candidate_kind in JournalKind:
                    if digest(JournalKey(self.owner, candidate_kind, candidate_day)) == op.operation.version.lineage_id:
                        kind_raw = candidate_kind.value
                        local_date = candidate_day
                        break
                if kind_raw and local_date:
                    break
        if not kind_raw or not local_date:
            raise TaskError("journal_context_mismatch", "unable to resolve trigger target date and kind")
        date.fromisoformat(local_date)
        return triggers.target(self.context, JournalKind(kind_raw), local_date, timezone_name)

    def _latest_abandoned_unknown_operation(self, kind: JournalKind, local_date: str) -> str | None:
        triggers = self.app.journal_triggers
        lineage = digest(JournalKey(self.owner, kind, local_date))
        row = self.runtime.read_one(
            """SELECT operation_id, state FROM operations
               WHERE owner = ? AND lineage_id = ? AND idempotency_key = operation_id || ':' || ?
               ORDER BY created_at DESC, rowid DESC LIMIT 1""",
            (triggers.OWNER, lineage, self.context.key),
        )
        if row is None or row["state"] != OperationState.UNKNOWN.value:
            return None
        if triggers._is_abandoned_unknown(row["operation_id"]):
            return row["operation_id"]
        return None

    async def command(self, operator, data):
        from companion_v2.foundation.async_work import run_sqlite_work_shielded
        try:
            action, key = data["action"], data["operation_key"]
            if type(key) is not str or not key.strip() or len(key) > 128:
                raise ValueError("stable operation key required")
            if action == "configure":
                def _configure_sync():
                    self.authorize(operator)
                    return Outcome.success(self.configure(operator, data))
                return await run_sqlite_work_shielded(_configure_sync)
            identifier, revision = data.get("activity_id", "life"), data.get("expected_revision", 0)
            if type(revision) is not int or revision < 0:
                raise ValueError("original revision required")
            journal_target = None
            if action in ("edit", "delete", "restore", "derive", "realign_journal_dependencies"):
                journal_target = JournalContext(JournalKey(self.owner, JournalKind(data["kind"]), data["local_date"]),
                    self.context.scope, data.get("timezone", "Asia/Shanghai"))
                identifier = digest(journal_target.key)

            def _authorize_and_check_sync():
                access = self.authorize(operator)
                if data.get("view_token") != self.token(operator, access, identifier, revision):
                    raise TaskError("life_view_stale", "refresh before applying this change")
                return access

            access = await run_sqlite_work_shielded(_authorize_and_check_sync)
            op_id = self.operation_id("life-command-", operator, key)
            if action in ("diary", "dream", "derive", "backfill", "retry"):
                await self.life.preflight()
                if self.life.settings is None:
                    await run_sqlite_work_shielded(self.life.refresh)
                effective_action = action
                if action == "retry":
                    retry_kind = str(data.get("kind") or "").strip().lower()
                    if retry_kind == JournalKind.DREAM.value or (
                        not retry_kind and data.get("activity_id") is not None
                    ):
                        effective_action = "dream"
                    elif retry_kind in ("", JournalKind.DIARY.value):
                        effective_action = "diary"
                    else:
                        raise ValueError("unsupported retry kind")
                elif action == "backfill":
                    if type(data.get("local_date")) is not str or not data["local_date"].strip():
                        raise TaskError("journal_date_invalid", "backfill requires a valid local_date")
                    effective_action = "diary"
                if effective_action == "diary":
                    raw_local_date = data.get("local_date")
                    if raw_local_date is not None:
                        if type(raw_local_date) is not str:
                            raise TaskError("journal_date_invalid", "invalid local_date format")
                        try:
                            date.fromisoformat(raw_local_date)
                        except ValueError:
                            raise TaskError("journal_date_invalid", "invalid local_date format") from None
                    retry_of = data.get("retry_of")
                    if retry_of is None:
                        zone = (self.life.settings or {}).get("timezone") or "Asia/Shanghai"
                        day = raw_local_date or self.app.now().astimezone(ZoneInfo(zone)).date().isoformat()
                        retry_of = await run_sqlite_work_shielded(
                            self._latest_abandoned_unknown_operation, JournalKind.DIARY, day,
                        )
                    result = await self.life.diary(local_date=raw_local_date, retry_of=retry_of,
                                                   request_id=key, regenerate=True)
                elif effective_action == "dream":
                    def _prepare_dream_sync():
                        act = self._activity(identifier)
                        if act.work.kind != "sleep" or act.state is not State.COMPLETED or act.revision != revision:
                            raise TaskError("life_sleep_invalid", "select the unchanged completed sleep")
                        r_of = data.get("retry_of")
                        if r_of is None:
                            zone = (self.life.settings or {}).get("timezone") or "Asia/Shanghai"
                            day = act.updated_at.astimezone(ZoneInfo(zone)).date().isoformat()
                            r_of = self._latest_abandoned_unknown_operation(JournalKind.DREAM, day)
                        return act, r_of

                    activity, retry_of = await run_sqlite_work_shielded(_prepare_dream_sync)
                    result = await self.life.dream(activity, retry_of=retry_of, request_id=key)
                else:
                    def _prepare_derive_sync():
                        ent = self.app.role_journal.get(journal_target.key)
                        if ent.draft.context.scope != self.context.scope or ent.reference.revision != revision:
                            raise TaskError("journal_revision_conflict", "journal changed")
                        return ent

                    entry = await run_sqlite_work_shielded(_prepare_derive_sync)
                    result = await self.life.derive(entry.draft.context, self.life.event("derive", "独立提取私人书写索引。"), automatic=False)
                    result = result or Outcome.success({"state": "already_derived"})
                self.life.results[op_id] = result
                return result
            if action in ("sleep", "read", "wake"):
                await self.life.preflight()

            def _execute_mutation_sync():
                if action in ("sleep", "read", "wake"):
                    self.authorize(operator)
                operation = OperationRef(op_id, "role.life.management", self.context.scope, VersionRef(op_id, 1), op_id)
                launches = []
                cancellations = []
                with self.runtime.transaction():
                    reserved = require(self.operations.reserve(operation, parameter_hash=digest(data), observed_at=self.app.now()))
                    if reserved.replayed:
                        return Outcome.success({"operation_id": op_id, "state": reserved.state.value, "replayed": True}), [], []
                    res = {}
                    if action == "add_text":
                        res = self._add_text(data, op_id)
                    elif action == "sleep":
                        self.life.refresh()
                        a = self.life.start_sleep(op_id, data["minutes"], sleep_kind="manual")
                        res = {"activity_id": a.activity_id}
                    elif action == "read":
                        a = self.life.prepare_reading(identifier, expected_revision=revision, request_id=op_id)
                        launches.append((identifier, a))
                        res = {"activity_id": a.activity_id}
                    elif action == "wake":
                        a = self.life.wake(identifier, expected_revision=revision, operation_id=op_id + ":wake")
                        res = {"activity_id": a.activity_id}
                    elif action in ("cancel", "withdraw"):
                        a = self._activity(identifier, current=False)
                        if a.revision != revision:
                            raise TaskError("life_revision_conflict", "activity changed")
                        if action == "withdraw":
                            if a.work.source is None:
                                raise ValueError("only original reading text can be withdrawn")
                            row = self.runtime.read_one("SELECT governance_revision FROM sources WHERE source_id = ?", (a.work.source.source_id,))
                            require(self.app.role_journal.sources.revoke(a.work.source,
                                expected_governance_revision=row["governance_revision"], observed_at=self.app.now()))
                            for related in self._activities():
                                if (related.activity_id != identifier and related.work.source == a.work.source
                                        and related.state not in (State.COMPLETED, State.CANCELLED)):
                                    self.app.role_life.transition_activity(related.activity_id, owner=self.owner,
                                        expected_revision=related.revision, state=State.CANCELLED,
                                        operation_id=op_id + ":" + digest(related.activity_id), observed_at=self.app.now())
                                    cancellations.append(related.activity_id)
                        if a.state not in (State.COMPLETED, State.CANCELLED):
                            if action == "cancel" and a.work.kind == "sleep":
                                self.app.role_state.body_clock.finish(self.context, a, operation_id=op_id + ":cancel",
                                    observed_at=self.app.now(), checkpoint="睡眠被手动结束并保留实际睡眠时长",
                                    state=State.CANCELLED)
                            else:
                                self.app.role_life.transition_activity(identifier, owner=self.owner, expected_revision=revision,
                                    state=State.CANCELLED, operation_id=op_id + ":cancel", observed_at=self.app.now())
                        cancellations.append(identifier)
                    elif action == "remove":
                        a = self._activity(identifier, current=False)
                        if a.revision != revision:
                            raise TaskError("life_revision_conflict", "activity changed")
                        if a.work.kind != "reading" or a.state not in (State.COMPLETED, State.CANCELLED):
                            raise TaskError("life_activity_not_removable",
                                            "only completed or cancelled reading records can be removed")
                        source = a.work.source
                        if source is not None:
                            row = self.runtime.read_one("SELECT governance_revision FROM sources WHERE source_id = ?",
                                                        (source.source_id,))
                            if row is not None:
                                try:
                                    self.app.role_journal.sources.revoke(
                                        source, expected_governance_revision=row["governance_revision"],
                                        observed_at=self.app.now())
                                except TaskError:
                                    # An already-revoked original still lets the test card go.
                                    pass
                            for related in self._activities():
                                if (related.activity_id != identifier and related.work.source == source
                                        and related.state not in (State.COMPLETED, State.CANCELLED)):
                                    self.app.role_life.transition_activity(
                                        related.activity_id, owner=self.owner, expected_revision=related.revision,
                                        state=State.CANCELLED,
                                        operation_id=op_id + ":" + digest(related.activity_id),
                                        observed_at=self.app.now())
                                    cancellations.append(related.activity_id)
                        self.app.role_life.delete_activity(identifier, owner=self.owner)
                        res = {"removed": identifier}
                    elif action == "abandon_unknown_trigger":
                        target_op_id = data.get("operation_id")
                        if type(target_op_id) is not str or not target_op_id.strip() or len(target_op_id) > 256:
                            raise ValueError("abandon_unknown_trigger requires a valid operation_id")
                        trigger_target = self._resolve_trigger_target(target_op_id.strip(), data)
                        abandoned = self.app.journal_triggers.abandon_unknown(
                            self.context,
                            trigger_target,
                            target_op_id.strip(),
                            operator_id=operator.subject.subject_id,
                            now=self.app.now(),
                            authorize_actor=False,
                        )
                        res = {
                            "abandoned_operation_id": abandoned["operation_id"],
                            "state": abandoned["state"],
                            "retryable": abandoned["retryable"],
                            "already_abandoned": abandoned["already_abandoned"],
                            "preserved_model_calls": abandoned["preserved_model_calls"],
                        }
                    elif action == "realign_journal_dependencies":
                        receipt = self.app.role_journal.realign_journal_dependencies(
                            journal_target.key, scope=self.context.scope, recipient=self.context.actor.subject,
                            expected_revision=revision, dependency_token=data["dependency_token"],
                            operation_id=op_id + ":realign", observed_at=self.app.now(),
                        )
                        res = {"revision": receipt.head.revision, "action": receipt.action}
                    elif action in ("edit", "delete", "restore"):
                        old = self._journal(journal_target.key, operator, access)
                        if old is None or old["revision"] != revision:
                            raise TaskError("journal_revision_conflict", "journal changed or belongs to another scope")
                        if action == "delete":
                            self.app.role_journal.delete(journal_target, expected_revision=revision, operation_id=op_id + ":journal")
                        else:
                            if action == "edit":
                                original = self.app.role_journal.get(journal_target.key).draft
                                draft = replace(original, body=data["body"], afterglow=data.get("afterglow", original.afterglow),
                                                origin=JournalOrigin.MANUAL)
                            else:
                                draft = JournalDraft(journal_target, body=data["body"], afterglow=data.get("afterglow", ""),
                                    origin=JournalOrigin.MANUAL,
                                    recall=DreamRecall(data.get("recall", "fragments")) if journal_target.key.kind is JournalKind.DREAM else None)
                            method = self.app.role_journal.restore if action == "restore" else self.app.role_journal.save
                            method(draft, expected_revision=revision, operation_id=op_id + ":journal")
                    else:
                        raise ValueError("unknown life action")
                    require(self.operations.transition(op_id, expected_state=OperationState.ACCEPTED,
                        next_state=OperationState.COMPLETED, observed_at=self.app.now()))
                return res, launches, cancellations

            mutation_result, pending_launches, pending_cancellations = await run_sqlite_work_shielded(
                _execute_mutation_sync,
            )
            if isinstance(mutation_result, Outcome):
                return mutation_result
            for cancel_id in pending_cancellations:
                self.app.life_runtime.cancel_activity(cancel_id)
            for launch_id, saved_activity in pending_launches:
                self.life.launch(launch_id, lambda act=saved_activity: self.life._read(act))
            result = mutation_result
            self.app.notify()
            return Outcome.success({"operation_id": op_id, **result})
        except TaskError as error:
            return Outcome.failed(error.code, str(error))
        except (KeyError, ValueError, TypeError) as error:
            return Outcome.failed(
                "life_command_invalid",
                f"invalid command or stale activity revision; refresh and check the selected record "
                f"({type(error).__name__}: {error})")
