"""Role-owned physical sleep receipts and their derived physiological profile."""

from dataclasses import replace
from datetime import datetime, timedelta
import json
import re

from companion_v2.agenda.models import Schedule
from companion_v2.execution.models import TaskError, digest, stamp
from companion_v2.foundation.refs import ScopeKind, normalize_utc
from companion_v2.role_work.codec import activity_from_json
from companion_v2.role_work.models import RoleActivityState as State
from companion_v2.role_work.models import RoleSleepReceipt
from companion_v2.role_work.state.ownership import role_owner
from companion_v2.storage.read_cache import cached_read

from .physiology import (MANUAL_MAJOR_MIN_SLEPT_MINUTES, SLEEP_DEBT_HORIZON_DAYS,
                         actual_sleep_seconds, is_nap_activity, oversleep_extension,
                         sleep_profile, sleep_quality_range)
from .timezone_policy import sleep_receipt_plausible_for_wake

TZ_RECONCILED_CHECKPOINT_PREFIX = "时区或作息策略"


def _is_tz_reconciled(activity):
    return (activity.state is State.CANCELLED
            and str(activity.checkpoint or "").startswith(TZ_RECONCILED_CHECKPOINT_PREFIX))


_ROLE_ACTIVITY_TABLES = frozenset({"role_activities"})
_WORKLOAD_TABLES = frozenset({
    "role_activities",
    "role_activity_revisions",
    "calendar_records",
    "conversation_inputs",
    "conversation_batches",
    "conversation_native_observations",
})
_WORKLOAD_CACHE_BUCKET_SECONDS = 60
MAX_RESUME_EXTENSION_MINUTES = 45
MAX_ACTIVE_CHAT_PAUSE_MINUTES = 180
NAP_CHAT_GRACE = timedelta(minutes=10)
CALENDAR_WORKLOAD_PER_MINUTE = 0.06
CALENDAR_WORKLOAD_MAX = 24.0
GROUP_WORKLOAD_PER_TURN = 0.35
GROUP_WORKLOAD_MAX = 18.0
_CALENDAR_ACTIVITY_MAX_DURATION_MINUTES = 360

_WAKE_ALARM_TITLE_RE = re.compile(r"^(?:设置?(?:好)?(?:起床)?闹钟|闹钟|(?:晨间|早晨|早上|定时)?起床|叫醒)")
_NATURAL_SLEEP_OR_WAKE_RE = re.compile(r"自然醒|睡懒觉|赖床|午睡|午休|补觉|睡前|入睡|睡觉")


def classify_calendar_alarm(item, *, series=None) -> str | None:
    """Return the alarm type for an accepted, explicitly scheduled event."""
    if item.get("state") != "accepted":
        return None
    if item.get("kind") == "commitment":
        return "fixed"
    if item.get("kind") != "role_plan":
        return None
    planning = item.get("planning") or {}
    if planning.get("fixed") is True or planning.get("source") == "weekly_schedule":
        return "fixed"
    editor = (series or {}).get("changed_by") or {}
    title = item.get("title", "").strip()
    if (editor.get("kind") == "human" and _WAKE_ALARM_TITLE_RE.search(title)
            and not _NATURAL_SLEEP_OR_WAKE_RE.search(title)):
        return "wake"
    return None


class RoleBodyClock:
    def __init__(self, tasks, life):
        self.tasks, self.life, self.runtime = tasks, life, tasks.runtime

    def _load_records(self, owner_key, *, states=None, kind=None, request_id=None, limit=200):
        state_clause = "" if not states else " AND state IN (" + ",".join("?" for _ in states) + ")"
        kind_clause = "" if kind is None else " AND json_extract(record_json, '$.work.kind') = ?"
        request_clause = "" if request_id is None else " AND json_extract(record_json, '$.work.request_id') = ?"
        rows = self.runtime.read_all("""SELECT record_json FROM role_activities
            WHERE owner_key = ? AND json_extract(record_json, '$.scope.kind') = 'private'"""
            + state_clause + kind_clause + request_clause + " ORDER BY updated_at DESC, activity_id DESC LIMIT ?",
            (owner_key, *(state.value for state in (states or ())), *((kind,) if kind else ()),
             *((request_id,) if request_id is not None else ()), limit))
        records = []
        for row in rows:
            try:
                activity = activity_from_json(row["record_json"])
            except (ValueError, TypeError, KeyError):
                continue
            if activity.work:
                records.append(activity)
        return tuple(records)

    def _records(self, context, *, states=None, kind=None, request_id=None, limit=200):
        owner_key = digest(role_owner(context))
        state_key = tuple(state.value for state in states) if states else None
        cache_key = ("body_clock.records", owner_key, state_key, kind, request_id, limit)
        return cached_read(
            self.runtime,
            cache_key,
            _ROLE_ACTIVITY_TABLES,
            lambda: self._load_records(owner_key, states=states, kind=kind, request_id=request_id, limit=limit),
        )

    def active(self, context, kind):
        return self._records(context, states=(State.ACTIVE,), kind=kind)

    def pending_sleep(self, context):
        return self._records(context, states=(State.ACTIVE, State.PAUSED), kind="sleep")

    def episodes(self, context, *, now=None, horizon_days=None):
        records = tuple(reversed(self._records(context, kind="sleep")))
        if horizon_days is None:
            return records
        anchor = now or self.tasks.now()
        cutoff = anchor - timedelta(days=max(1, int(horizon_days)))
        recent = tuple(
            item for item in records
            if item.state in (State.ACTIVE, State.PAUSED)
            or item.updated_at >= cutoff
            or item.started_at >= cutoff
        )
        if recent:
            return recent
        non_cancelled = tuple(item for item in records if item.state is not State.CANCELLED)
        return (non_cancelled[-1],) if non_cancelled else ()

    def scheduled_sleep(self, context, request_id):
        for item in self._records(context, kind="sleep", request_id=request_id, limit=8):
            if not _is_tz_reconciled(item):
                return item
        return None

    def night_sleep_covered(self, context, request_id, *, due_at, window_minutes, sleep_minutes=None):
        """Return True when tonight's scheduled sleep has already been fulfilled.

        Matches either the canonical ``daily-sleep-{schedule_day}`` receipt or a
        non-cancelled major sleep (``kind == 'night'``, or ``kind == 'manual'``
        whose target meets the major-sleep threshold of ``>= 4h`` / half of
        configured ``sleep_minutes``) started within the night-sleep coverage
        window (aligned with ``sleep_due_grace_minutes`` when ``sleep_minutes``
        is supplied). Short naps and evening manual catch-up sleeps never
        suppress tonight's automatic night sleep.
        """
        if self.scheduled_sleep(context, request_id) is not None:
            return True
        start_floor = due_at - timedelta(hours=4)
        if sleep_minutes is None:
            ceiling_minutes = max(0, int(window_minutes))
            min_manual_cover = MANUAL_MAJOR_MIN_SLEPT_MINUTES
        else:
            from .scheduling import sleep_due_grace_minutes
            ceiling_minutes = sleep_due_grace_minutes(
                window_minutes=window_minutes, sleep_minutes=sleep_minutes
            )
            min_manual_cover = min(MANUAL_MAJOR_MIN_SLEPT_MINUTES, max(61, int(sleep_minutes) // 2))
        end_ceiling = due_at + timedelta(minutes=ceiling_minutes)
        for item in self._records(context, kind="sleep", limit=32):
            if item.state is State.CANCELLED:
                continue
            receipt = item.sleep
            kind = receipt.kind if receipt else "night"
            target_minutes = (
                receipt.target_minutes
                if receipt
                else max(1, round((item.work.due_at - item.started_at).total_seconds() / 60))
            )
            if kind == "nap" or (kind == "manual" and target_minutes < min_manual_cover):
                continue
            if start_floor <= item.started_at <= end_ceiling:
                return True
        return False

    def chat_active_for_nap(self, context, *, now):
        """A nap can wait for the next tick. Check live work and confirmed sends outside the workload cache."""
        from companion_v2.conversation.native_turns import foreground_busy
        from companion_v2.storage.runtime import table_exists

        if foreground_busy(self.runtime, context, at=now, role_wide=True):
            return True
        since, until = stamp(now - NAP_CHAT_GRACE), stamp(now)
        if table_exists(self.runtime, "conversation_native_observations"):
            # Seek both time indexes. A delayed segment may have been generated well before it was sent.
            has_sends = table_exists(self.runtime, "conversation_native_sends")
            if has_sends:
                recent_cte = """
                    SELECT observation_id FROM conversation_native_observations
                    WHERE observed_at > ?1 AND observed_at <= ?2
                    UNION
                    SELECT observation_id FROM conversation_native_sends
                    WHERE sent_at > ?1 AND sent_at <= ?2
                """
            else:
                recent_cte = """
                    SELECT observation_id FROM conversation_native_observations
                    WHERE observed_at > ?1 AND observed_at <= ?2
                """
            obs_cols = {
                r["name"]
                for r in self.runtime.read_all("PRAGMA table_info(conversation_native_observations)", ())
            }
            time_expr = "COALESCE(NULLIF(effective_at, ''), observed_at)" if "effective_at" in obs_cols else "observed_at"
            row = self.runtime.read_one(f"""
                WITH recent AS ({recent_cte})
                SELECT 1 FROM conversation_native_observations
                WHERE observation_id IN (SELECT observation_id FROM recent)
                  AND {time_expr} > ?1 AND {time_expr} <= ?2
                  AND ((kind = 'input' AND delivery_state = 'input_observed')
                    OR (kind = 'assistant' AND delivery_state = 'send_returned'))
                  AND scope_kind = 'private' AND role_binding_key <> ''
                  AND json_extract(role_binding_key, '$.scope.installation_id') = ?3
                  AND json_extract(role_binding_key, '$.scope.bot_id') = ?4
                  AND json_extract(role_binding_key, '$.role.subject_id') = ?5 LIMIT 1""",
                (since, until, context.scope.installation_id, context.scope.bot_id,
                 context.role_binding.role.subject_id))
            if row:
                return True
        return bool(self._private_batches(context, cutoff=since, until=until))

    def _private_batches(self, context, *, cutoff, until):
        row = self.runtime.read_one("""SELECT COUNT(DISTINCT b.batch_id) AS n FROM conversation_inputs i
            JOIN conversation_batches b ON b.batch_id = i.batch_id
            WHERE b.created_at >= ? AND b.created_at <= ? AND i.withdrawn = 0
              AND json_extract(b.context_json, '$.role_binding.scope.kind') = 'private'
              AND json_extract(b.context_json, '$.role_binding.scope.installation_id') = ?
              AND json_extract(b.context_json, '$.role_binding.scope.bot_id') = ?
              AND json_extract(b.context_json, '$.role_binding.role.subject_id') = ?""",
            (cutoff, until, context.scope.installation_id, context.scope.bot_id, context.role_binding.role.subject_id))
        return int(row["n"] if row else 0)

    def workload(self, context, *, now=None):
        now = now or self.tasks.now()
        owner_key = digest(role_owner(context))
        bucket = int(now.timestamp() // _WORKLOAD_CACHE_BUCKET_SECONDS)
        cache_key = ("body_clock.workload", owner_key, bucket)
        return cached_read(
            self.runtime,
            cache_key,
            _WORKLOAD_TABLES,
            lambda: self._compute_workload(context, now),
        )

    def _compute_workload(self, context, now):
        cutoff = stamp(now - timedelta(hours=24))
        now_stamp = stamp(now)
        readings = self._records(context, kind="reading")
        reading_minutes = 0.0
        for activity in readings:
            if activity.started_at > now or activity.updated_at < now - timedelta(hours=24):
                continue
            if activity.state is State.ACTIVE:
                started, end = activity.updated_at, now
            elif activity.reading is not None:
                try:
                    active = self.life.activity_revision(activity.activity_id, activity.revision - 1,
                                                         owner=activity.owner)
                except KeyError:
                    continue
                if active.state is not State.ACTIVE:
                    continue
                started, end = active.updated_at, activity.reading.completed_at
            else:
                continue
            reading_minutes += min(360.0, max(0.0, (end - started).total_seconds() / 60))
        inbound_count = self._private_batches(context, cutoff=cutoff, until=now_stamp)
        inbound_count += self._native_private_inbound_count(context, cutoff=cutoff, until=now_stamp)
        window_start = now - timedelta(hours=24)
        calendar_minutes = self._completed_calendar_minutes(context, now, window_start=window_start)
        calendar_score = min(CALENDAR_WORKLOAD_MAX, calendar_minutes * CALENDAR_WORKLOAD_PER_MINUTE)
        group_turns = self._group_interaction_count(context, cutoff=cutoff, now_stamp=now_stamp)
        group_score = min(GROUP_WORKLOAD_MAX, group_turns * GROUP_WORKLOAD_PER_TURN)
        return max(0, min(100, round(inbound_count * 1.0 + reading_minutes * 0.25 + calendar_score + group_score)))

    @staticmethod
    def _merge_intervals(intervals):
        if not intervals:
            return []
        ordered = sorted(intervals, key=lambda pair: (pair[0], pair[1]))
        merged = [ordered[0]]
        for start, end in ordered[1:]:
            prev_start, prev_end = merged[-1]
            if start <= prev_end:
                merged[-1] = (prev_start, max(prev_end, end))
            else:
                merged.append((start, end))
        return merged

    @classmethod
    def _subtract_intervals(cls, base_intervals, excluded_intervals):
        if not base_intervals or not excluded_intervals:
            return base_intervals
        excluded = cls._merge_intervals(excluded_intervals)
        remaining = []
        for start, end in base_intervals:
            cursor = start
            for ex_start, ex_end in excluded:
                if ex_end <= cursor:
                    continue
                if ex_start >= end:
                    break
                if ex_start > cursor:
                    remaining.append((cursor, ex_start))
                cursor = max(cursor, ex_end)
                if cursor >= end:
                    break
            if cursor < end:
                remaining.append((cursor, end))
        return remaining

    def _completed_calendar_minutes(self, context, now, *, window_start) -> float:
        """Count non-overlapping completed awake minutes from accepted calendar activities."""
        owner_keys = [digest(["calendar-role.v1", role_owner(context)])]
        actor = getattr(context, "actor", None)
        subject = getattr(actor, "subject", None) if actor is not None else None
        if subject is not None:
            owner_keys.append(digest([context.scope, context.role_binding.role, subject]))
        placeholders = ", ".join("?" for _ in owner_keys)
        try:
            rows = self.runtime.read_all(
                f"""SELECT record_json FROM calendar_records
                WHERE owner_key IN ({placeholders})
                  AND json_extract(record_json, '$.state') = 'accepted'
                  AND json_extract(record_json, '$.kind') IN ('role_plan', 'commitment')""",
                tuple(owner_keys),
            )
        except Exception:
            return 0.0
        intervals = []
        for row in rows:
            try:
                record = json.loads(row["record_json"])
            except (TypeError, ValueError, KeyError):
                continue
            if not isinstance(record, dict):
                continue
            planning = record.get("planning") or {}
            # Reading corner routines are already metered via role_activities(kind='reading').
            if isinstance(planning, dict) and planning.get("routine") == "reading":
                continue
            duration_minutes = record.get("duration_minutes")
            if type(duration_minutes) is not int or not 1 <= duration_minutes <= _CALENDAR_ACTIVITY_MAX_DURATION_MINUTES:
                continue
            schedule = Schedule.restore(record.get("schedule"))
            if schedule is None:
                continue
            duration = timedelta(minutes=duration_minutes)
            seq = schedule.first_at_or_after(window_start - duration)
            sequences = set()
            while seq is not None and schedule.at(seq) is not None and schedule.at(seq) < now:
                sequences.add(seq)
                seq += 1
                if len(sequences) > 32:
                    break
            exceptions = record.get("exceptions") or {}
            if isinstance(exceptions, dict):
                for raw_seq, moved in exceptions.items():
                    if not moved:
                        continue
                    try:
                        moved_at = datetime.fromisoformat(moved)
                        if window_start - duration <= moved_at < now:
                            sequences.add(int(raw_seq))
                    except (TypeError, ValueError):
                        continue
            for sequence in sorted(sequences):
                due = schedule.at(sequence)
                if isinstance(exceptions, dict) and str(sequence) in exceptions:
                    moved = exceptions[str(sequence)]
                    try:
                        due = datetime.fromisoformat(moved) if moved else None
                    except (TypeError, ValueError):
                        due = None
                if due is None:
                    continue
                occ_start = due
                occ_end = due + duration
                if occ_end <= now and occ_end > window_start:
                    clamped_start = max(occ_start, window_start)
                    if clamped_start < occ_end:
                        intervals.append((clamped_start, occ_end))
        if not intervals:
            return 0.0
        merged = self._merge_intervals(intervals)
        sleep_intervals = []
        for ep in self.episodes(context):
            if ep.state is State.CANCELLED:
                continue
            ep_end = now if ep.state is State.ACTIVE else ep.updated_at
            if ep_end > window_start and ep.started_at < now:
                clamped_start = max(ep.started_at, window_start)
                clamped_end = min(ep_end, now)
                if clamped_start < clamped_end:
                    sleep_intervals.append((clamped_start, clamped_end))
        awake_intervals = self._subtract_intervals(merged, sleep_intervals)
        return sum((end - start).total_seconds() / 60.0 for start, end in awake_intervals)

    def _group_interaction_count(self, context, *, cutoff, now_stamp) -> int:
        """Count bounded group-chat interactions involving this role in the past 24h."""
        scope = context.scope
        role_subject_id = context.role_binding.role.subject_id
        total = 0
        try:
            row = self.runtime.read_one(
                """SELECT COUNT(*) AS n FROM conversation_inputs i
                JOIN conversation_batches b ON b.batch_id = i.batch_id
                WHERE b.created_at >= ? AND b.created_at <= ? AND i.withdrawn = 0
                  AND json_extract(b.context_json, '$.role_binding.scope.kind') = 'group'
                  AND json_extract(b.context_json, '$.role_binding.scope.installation_id') = ?
                  AND json_extract(b.context_json, '$.role_binding.scope.bot_id') = ?
                  AND json_extract(b.context_json, '$.role_binding.role.subject_id') = ?""",
                (cutoff, now_stamp, scope.installation_id, scope.bot_id, role_subject_id),
            )
            total += int(row["n"] if row else 0)
        except Exception:
            pass
        try:
            native_row = self.runtime.read_one(
                """SELECT COUNT(DISTINCT COALESCE(NULLIF(turn_id, ''), observation_id)) AS n
                FROM conversation_native_observations
                WHERE scope_kind = 'group' AND role_binding_key <> ''
                  AND ((kind = 'input' AND delivery_state = 'input_observed')
                       OR (kind = 'assistant' AND delivery_state IN ('output_observed', 'send_returned')))
                  AND json_extract(role_binding_key, '$.role.subject_id') = ?
                  AND json_extract(role_binding_key, '$.scope.bot_id') = ?
                  AND json_extract(role_binding_key, '$.scope.installation_id') = ?
                  AND observed_at >= ? AND observed_at <= ?""",
                (role_subject_id, scope.bot_id, scope.installation_id, cutoff, now_stamp),
            )
            total += int(native_row["n"] if native_row else 0)
        except Exception:
            pass
        return total

    def _native_private_inbound_count(self, context, *, cutoff, until):
        """Count one unit per active private window per minute, including rapid split messages."""
        from companion_v2.storage.native_dedup import has_unhashed_context_rows, matching_context_hashes
        from companion_v2.storage.runtime import table_exists

        if not table_exists(self.runtime, "conversation_native_observations"):
            return 0
        scope = context.scope
        role_subject_id = context.role_binding.role.subject_id
        # Deduplication may migrate only part of a window. Merge the minute keys across
        # hash chunks and legacy rows so migration never changes its score.
        active_minutes = set()
        try:
            hashes = matching_context_hashes(
                self.runtime,
                """json_extract(context_json, '$.role_binding.role.subject_id') = ?
                   AND json_extract(context_json, '$.role_binding.scope.bot_id') = ?
                   AND json_extract(context_json, '$.role_binding.scope.installation_id') = ?
                   AND scope_kind = 'private'""",
                (role_subject_id, scope.bot_id, scope.installation_id),
            )
            if hashes:
                for start in range(0, len(hashes), 400):
                    chunk = hashes[start : start + 400]
                    marks = ",".join("?" for _ in chunk)
                    rows = self.runtime.read_all(
                        f"""SELECT DISTINCT context_key, substr(observed_at, 1, 16) AS minute FROM conversation_native_observations
                            WHERE kind = 'input'
                              AND context_hash IN ({marks})
                              AND observed_at >= ? AND observed_at <= ?
                              AND delivery_state = 'input_observed'""",
                        (*chunk, cutoff, until),
                    )
                    active_minutes.update((row["context_key"], row["minute"]) for row in rows)
            if has_unhashed_context_rows(self.runtime, "conversation_native_observations", kind="input"):
                legacy_filters = """
                             AND (scope_kind = 'private'
                                  OR (scope_kind = '' AND json_extract(context_json, '$.role_binding.scope.kind') = 'private'))
                             AND json_extract(
                                 CASE WHEN role_binding_key <> '' THEN role_binding_key
                                      ELSE json_extract(context_json, '$.role_binding') END,
                                 '$.scope.installation_id') = ?
                             AND json_extract(
                                 CASE WHEN role_binding_key <> '' THEN role_binding_key
                                      ELSE json_extract(context_json, '$.role_binding') END,
                                 '$.scope.bot_id') = ?
                             AND json_extract(
                                 CASE WHEN role_binding_key <> '' THEN role_binding_key
                                      ELSE json_extract(context_json, '$.role_binding') END,
                                 '$.role.subject_id') = ?"""
                legacy_params = (cutoff, until, scope.installation_id, scope.bot_id, role_subject_id)
                try:
                    for hash_predicate in ("context_hash = ''", "context_hash IS NULL"):
                        rows = self.runtime.read_all(
                            f"""SELECT DISTINCT context_key, substr(observed_at, 1, 16) AS minute FROM conversation_native_observations
                               WHERE kind = 'input' AND {hash_predicate}
                                 AND observed_at >= ? AND observed_at <= ?
                                 AND delivery_state = 'input_observed'"""
                            + legacy_filters,
                            legacy_params,
                        )
                        active_minutes.update((row["context_key"], row["minute"]) for row in rows)
                except Exception:
                    rows = self.runtime.read_all(
                        """SELECT DISTINCT context_key, substr(observed_at, 1, 16) AS minute FROM conversation_native_observations
                           WHERE kind = 'input' AND delivery_state = 'input_observed'
                             AND observed_at >= ? AND observed_at <= ?
                             AND json_extract(context_json, '$.role_binding.scope.kind') = 'private'
                             AND json_extract(context_json, '$.role_binding.scope.installation_id') = ?
                             AND json_extract(context_json, '$.role_binding.scope.bot_id') = ?
                             AND json_extract(context_json, '$.role_binding.role.subject_id') = ?""",
                        legacy_params,
                    )
                    active_minutes.update((row["context_key"], row["minute"]) for row in rows)
        except Exception:
            return len(active_minutes)
        return len(active_minutes)

    def sleep_settings(self, context):
        """Best-effort read of the role's effective sleep schedule configuration."""
        from .configuration import LifeConfigurationOwner, configuration_fields, target_for, values
        from .timezone_policy import effective_sleep_settings
        try:
            store = getattr(self.runtime, "configuration_store", self.runtime)
            snapshot = LifeConfigurationOwner(store).read(target_for(context), configuration_fields())
            resolved, _policy = effective_sleep_settings(
                self.runtime, context, values(snapshot), life_snapshot=snapshot,
            )
            return resolved
        except Exception:
            return None

    def _sleep_enabled(self, context):
        settings = self.sleep_settings(context)
        if settings is None:
            return True
        return bool(settings.get("sleep_enabled", False))

    def profile(self, context, *, now=None, sleep_enabled=None):
        now = now or self.tasks.now()
        enabled = self._sleep_enabled(context) if sleep_enabled is None else bool(sleep_enabled)
        return sleep_profile(
            self.episodes(context, now=now, horizon_days=SLEEP_DEBT_HORIZON_DAYS),
            workload_score=self.workload(context, now=now),
            now=now,
            sleep_enabled=enabled,
        )

    def latest(self, context):
        records = tuple(item for item in self._records(context, kind="sleep")
                        if item.state is not State.CANCELLED)
        if not records:
            return None
        active = next((item for item in records if item.state is State.ACTIVE), None)
        if active is not None:
            return active
        return records[0]

    def reference(self, context):
        activity = self.latest(context)
        return {"id": activity.activity_id, "revision": activity.revision} if activity else None

    def read(self, context, *, reference=None, historical=False, now=None, sleep_enabled=None):
        now = now or self.tasks.now()
        if historical:
            if reference is None:
                return None
            if type(reference) is not dict or set(reference) != {"id", "revision"}:
                raise TaskError("body_sleep_reference", "invalid physical sleep reference")
            try:
                activity = self.life.activity_revision(reference["id"], reference["revision"], owner=role_owner(context))
            except (KeyError, ValueError, TypeError) as error:
                raise TaskError("body_sleep_reference", "original physical sleep is unavailable") from error
            if not activity.work or activity.work.kind != "sleep" or activity.scope.kind is not ScopeKind.PRIVATE:
                raise TaskError("body_sleep_reference", "reference is not a private role sleep")
            episodes = (activity,)
        else:
            activity = self.latest(context)
            if activity is None:
                return None
            episodes = self.episodes(context, now=now, horizon_days=SLEEP_DEBT_HORIZON_DAYS)
        receipt = activity.sleep
        actual = actual_sleep_seconds(activity, now)
        settings_doc = None if historical else self.sleep_settings(context)
        enabled = (
            True
            if historical
            else (
                bool(settings_doc.get("sleep_enabled", False))
                if settings_doc is not None else True
            )
            if sleep_enabled is None
            else bool(sleep_enabled)
        )
        sleep_tz = (
            str(settings_doc.get("sleep_timezone") or "").strip()
            if isinstance(settings_doc, dict) else ""
        ) or "Asia/Shanghai"
        profile = sleep_profile(episodes, workload_score=self.workload(context, now=now), now=now, sleep_enabled=enabled)
        if activity.state is State.PAUSED and is_nap_activity(activity):
            profile = {
                **profile,
                "awake_minutes": max(0, round((now - activity.updated_at).total_seconds() / 60)),
            }
        return {"basis": "execution_receipt", "state": "sleeping" if activity.state is State.ACTIVE else
            "interrupted" if activity.state is State.PAUSED else
            "awake" if activity.state is State.COMPLETED else "interrupted",
            "kind": receipt.kind if receipt else "night",
            "timezone": sleep_tz,
            "request_id": activity.work.request_id if activity.work else "",
            "started_at": stamp(activity.started_at),
            "planned_wake_at": stamp(activity.work.due_at),
            "ended_at": stamp(activity.updated_at) if activity.state in (State.COMPLETED, State.CANCELLED) else None,
            "slept_minutes": round(actual / 60),
            "target_minutes": receipt.target_minutes if receipt else max(1, round((activity.work.due_at - activity.started_at).total_seconds() / 60)),
            "interruptions": receipt.interruptions if receipt else 0,
            "early_interruptions": receipt.early_interruptions if receipt else 0,
            "wake_until": stamp(receipt.wake_until) if receipt and receipt.wake_until else None,
            "oversleep_minutes": receipt.oversleep_minutes if receipt else 0,
            "sleep_quality_range": [receipt.quality_min, receipt.quality_max] if receipt else None,
            **profile}

    def interrupt(self, context, activity_id, *, observed_at, grace_minutes):
        """Record one real wake-up; repeated messages while awake do not add interruptions."""
        if getattr(getattr(context, "scope", None), "kind", None) is not ScopeKind.PRIVATE:
            return None
        owner = role_owner(context)
        try:
            activity = self.life.activity(activity_id, owner=owner)
        except KeyError:
            return None
        if (activity.state is not State.ACTIVE or not activity.work or activity.work.kind != "sleep"
                or activity.scope.kind is not ScopeKind.PRIVATE):
            return None
        at = observed_at
        receipt = activity.sleep or self._legacy_receipt(activity)
        segment_seconds = max(0, round((at - activity.updated_at).total_seconds()))
        early = segment_seconds < 20 * 60
        interruptions = receipt.interruptions + 1
        early_interruptions = receipt.early_interruptions + int(early)
        debt = self.profile(context, now=at, sleep_enabled=True)["sleep_debt_minutes"]
        quality_min, quality_max = sleep_quality_range(receipt.workload_score, debt,
                                                        interruptions, early_interruptions)
        updated = replace(receipt, slept_seconds=min(172800, receipt.slept_seconds + segment_seconds),
                          interruptions=interruptions, early_interruptions=early_interruptions,
                          quality_min=quality_min, quality_max=quality_max,
                          wake_until=at + timedelta(minutes=max(0, grace_minutes)))
        return self.life.transition_activity(activity_id, owner=owner, expected_revision=activity.revision,
            state=State.PAUSED, operation_id="sleep-interrupt-" + digest([activity_id, activity.revision]),
            observed_at=at, checkpoint="用户消息打断睡眠；进入清醒宽限后再评估是否续睡", sleep=updated)

    def extend_pause_if_active_chat(
        self,
        context,
        now,
        grace_minutes,
        *,
        max_total_pause_minutes: int = MAX_ACTIVE_CHAT_PAUSE_MINUTES,
    ):
        """Slide ``wake_until`` forward during active chat while preserving pause start & safety cap."""
        if getattr(getattr(context, "scope", None), "kind", None) is not ScopeKind.PRIVATE:
            return None
        at = normalize_utc(now, field="sleep pause extend time")
        effective_grace = max(1, int(grace_minutes))
        max_pause = max(effective_grace, int(max_total_pause_minutes))
        owner = role_owner(context)
        with self.runtime.transaction():
            paused = [
                item
                for item in self.pending_sleep(context)
                if item.state is State.PAUSED
                and item.work is not None
                and item.work.kind == "sleep"
                and item.scope.kind is ScopeKind.PRIVATE
            ]
            if not paused:
                return None
            activity = paused[0]
            if at < activity.updated_at:
                return None
            receipt = activity.sleep or self._legacy_receipt(activity)
            pause_started_at = activity.updated_at
            wake_cap = activity.started_at + timedelta(
                minutes=receipt.target_minutes + MAX_RESUME_EXTENSION_MINUTES
            )
            safety_cap = min(pause_started_at + timedelta(minutes=max_pause), wake_cap)
            desired_wake_until = at + timedelta(minutes=effective_grace)
            existing_wake_until = receipt.wake_until
            if existing_wake_until is not None:
                bounded_cap = max(existing_wake_until, safety_cap)
                candidate = max(existing_wake_until, min(desired_wake_until, bounded_cap))
                if candidate <= existing_wake_until:
                    return None
            else:
                candidate = min(desired_wake_until, safety_cap)
                if candidate <= at:
                    return None
            updated = replace(receipt, wake_until=candidate)
            # Keep observed_at anchored at activity.updated_at (the real pause instant) so
            # awake_minutes continues counting total awake chat duration instead of resetting to 0.
            return self.life.transition_activity(
                activity.activity_id,
                owner=owner,
                expected_revision=activity.revision,
                state=State.PAUSED,
                operation_id="sleep-extend-pause-" + digest([activity.activity_id, activity.revision, stamp(candidate)]),
                observed_at=activity.updated_at,
                checkpoint="持续对话中，顺延清醒宽限时间",
                sleep=updated,
            )

    def _legacy_receipt(self, activity):
        target = max(1, min(1440, round((activity.work.due_at - activity.started_at).total_seconds() / 60)))
        low, high = sleep_quality_range(0, 0)
        return RoleSleepReceipt("night", target, target, quality_min=low, quality_max=high)

    def finish(self, context, activity, *, operation_id, observed_at, checkpoint, state=State.COMPLETED):
        owner = role_owner(context)
        receipt = activity.sleep or self._legacy_receipt(activity)
        if activity.state is not State.ACTIVE:
            elapsed = 0
        else:
            elapsed = max(0, round((observed_at - activity.updated_at).total_seconds()))
        # A sleep left active across restarts can be days old.  The receipt
        # schema bounds one episode at 48h; without this clamp, waking it fails
        # validation and the UI can never end the sleep.
        total = min(172800, receipt.slept_seconds + elapsed)
        debt = self.profile(context, now=observed_at, sleep_enabled=True)["sleep_debt_minutes"]
        low, high = sleep_quality_range(receipt.workload_score, debt,
                                         receipt.interruptions, receipt.early_interruptions)
        receipt = replace(receipt, slept_seconds=total, wake_until=None,
                          quality_min=low, quality_max=high)
        return self.life.transition_activity(activity.activity_id, owner=owner,
            expected_revision=activity.revision, state=state,
            operation_id=operation_id, observed_at=observed_at, checkpoint=checkpoint, sleep=receipt)

    def resume_due(self, context, *, observed_at=None):
        at = observed_at or self.tasks.now()
        # Most turns have no paused episode. Recheck due work under the write lock.
        if not any(item.state is State.PAUSED and item.sleep is not None
                   and item.sleep.wake_until is not None and item.sleep.wake_until <= at
                   for item in self.pending_sleep(context)):
            return ()
        resumed = []
        with self.runtime.transaction():
            for activity in self.pending_sleep(context):
                receipt = activity.sleep
                if (activity.state is not State.PAUSED or receipt is None or receipt.wake_until is None
                        or receipt.wake_until > at):
                    continue
                remaining = receipt.target_minutes * 60 - receipt.slept_seconds
                wake_cap = activity.started_at + timedelta(
                    minutes=receipt.target_minutes + MAX_RESUME_EXTENSION_MINUTES
                )
                cleared = replace(receipt, wake_until=None)
                if remaining <= 0 or at >= wake_cap:
                    debt = self.profile(context, now=at, sleep_enabled=True)["sleep_debt_minutes"]
                    low, high = sleep_quality_range(
                        cleared.workload_score, debt,
                        cleared.interruptions, cleared.early_interruptions,
                    )
                    finished_receipt = replace(cleared, quality_min=low, quality_max=high)
                    checkpoint = (
                        "中断后已达到本段睡眠目标"
                        if remaining <= 0
                        else "中断已超出本段睡眠续睡上限，自然结束本次睡眠"
                    )
                    changed = self.life.transition_activity(activity.activity_id, owner=role_owner(context),
                        expected_revision=activity.revision, state=State.COMPLETED,
                        operation_id="sleep-finish-short-" + digest([activity.activity_id, activity.revision]),
                        observed_at=at, checkpoint=checkpoint, sleep=finished_receipt)
                else:
                    capped_due = min(at + timedelta(seconds=remaining), wake_cap)
                    work = replace(activity.work, due_at=capped_due)
                    changed = self.life.transition_activity(activity.activity_id, owner=role_owner(context),
                        expected_revision=activity.revision, state=State.ACTIVE,
                        operation_id="sleep-resume-" + digest([activity.activity_id, activity.revision]),
                        observed_at=at, checkpoint="清醒间隔结束，继续补足本段睡眠", work=work, sleep=cleared)
                resumed.append(changed)
        return tuple(resumed)

    def finish_due(self, context, allow_oversleep=True):
        # The caller has checked current role.life.run authority. Dream writing remains window-owned.
        at = self.tasks.now()
        if not any(item.work.due_at <= at for item in self.active(context, "sleep")):
            return ()
        finished = []
        with self.runtime.transaction():
            for activity in self.active(context, "sleep"):
                if activity.work.due_at > at:
                    continue
                if not sleep_receipt_plausible_for_wake(self.runtime, context, activity):
                    self.finish(
                        context,
                        activity,
                        operation_id="sleep-tz-reconcile-" + digest([activity.activity_id, activity.revision]),
                        observed_at=at,
                        checkpoint=TZ_RECONCILED_CHECKPOINT_PREFIX + "已变更，原时区自动睡眠已取消",
                        state=State.CANCELLED,
                    )
                    continue
                receipt = activity.sleep or self._legacy_receipt(activity)
                elapsed = max(0, round((at - activity.updated_at).total_seconds()))
                total = min(172800, receipt.slept_seconds + elapsed)
                debt = self.profile(context, now=at, sleep_enabled=True)["sleep_debt_minutes"]
                wake_cap = activity.started_at + timedelta(
                    minutes=receipt.target_minutes + MAX_RESUME_EXTENSION_MINUTES
                )
                allow = allow_oversleep(activity) if callable(allow_oversleep) else bool(allow_oversleep)
                if activity.work.due_at >= wake_cap:
                    allow = False
                extension = oversleep_extension(activity, sleep_debt_minutes=debt) if allow else 0
                if extension:
                    slept = replace(receipt, slept_seconds=total, oversleep_minutes=extension)
                    work = replace(activity.work, due_at=activity.work.due_at + timedelta(minutes=extension))
                    self.life.transition_activity(activity.activity_id, owner=role_owner(context),
                        expected_revision=activity.revision, state=State.ACTIVE,
                        operation_id="sleep-oversleep-" + digest([activity.activity_id, activity.revision]),
                        observed_at=at, checkpoint="睡眠延长片刻，稍后自然醒来", work=work, sleep=slept)
                    continue
                low, high = sleep_quality_range(receipt.workload_score, debt,
                                                 receipt.interruptions, receipt.early_interruptions)
                completed = replace(receipt, slept_seconds=total, wake_until=None,
                                     quality_min=low, quality_max=high)
                finished.append(self.life.transition_activity(activity.activity_id, owner=role_owner(context),
                    expected_revision=activity.revision, state=State.COMPLETED,
                    operation_id="body-wake-" + digest([activity.activity_id, activity.revision]),
                    observed_at=at, checkpoint="睡眠结束；记录实际恢复与睡眠质量范围", sleep=completed))
                emitter = getattr(self.runtime, "emit_extension_event", None)
                if callable(emitter):
                    try:
                        emitter("role.state_changed", {
                            "kind": "sleep",
                            "asleep": False,
                            "is_sleeping": False,
                            "sleep_state": "awake",
                            "role_id": role_owner(context).persona_id,
                            "context_key": getattr(context, "key", ""),
                            "source": "body_clock.finish_due",
                        })
                    except Exception:
                        pass
        return tuple(finished)
