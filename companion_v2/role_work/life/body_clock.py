"""Role-owned physical sleep receipts and their derived physiological profile."""

from collections.abc import Sequence
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import json
import math
import re
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from companion_v2.agenda.models import Schedule
from companion_v2.execution.models import TaskError, digest, stamp
from companion_v2.foundation.refs import ScopeKind, normalize_utc
from companion_v2.role_work.codec import activity_from_json
from companion_v2.role_work.models import RoleActivityState as State
from companion_v2.role_work.models import RoleSleepReceipt
from companion_v2.role_work.state.ownership import role_owner
from companion_v2.storage.read_cache import cached_read

from .homeostasis import (
    CHAT_LOAD_ENGAGEMENT_WEIGHTS,
    CHAT_LOAD_STRAIN_WEIGHTS,
    DEFAULT_CHAT_LOAD,
    HomeostasisConfig,
    HomeostasisEvent,
    HomeostasisSnapshot,
    NEUTRAL_MOOD_TIDE,
    SharedActivityCredit,
    TIMELINE_CALENDAR_EFFORT_RATE,
    TIMELINE_CALENDAR_ENGAGEMENT_RATE,
    TIMELINE_CALENDAR_RECOVERY_RATE,
    TIMELINE_GROUP_ENGAGEMENT_IMPULSE,
    TIMELINE_GROUP_STRAIN_IMPULSE,
    TIMELINE_READING_ENGAGEMENT_RATE,
    TIMELINE_READING_STRAIN_RATE,
    TIMELINE_SHARED_EFFORT_IMPULSE,
    TIMELINE_SHARED_ENGAGEMENT_IMPULSE,
    classify_calendar_activity,
    classify_shared_activity,
    compute_mood_tide,
    evaluate_homeostasis_from_timeline,
    fold_private_bubble_turns,
    homeostasis_epoch,
    read_cep_homeostasis_events,
    read_chat_load_signals,
)
from .physiology import (CALENDAR_WORKLOAD_MAX as CALENDAR_WORKLOAD_MAX,
                         CALENDAR_WORKLOAD_PER_MINUTE as CALENDAR_WORKLOAD_PER_MINUTE,
                         GROUP_WORKLOAD_MAX as GROUP_WORKLOAD_MAX,
                         GROUP_WORKLOAD_PER_TURN as GROUP_WORKLOAD_PER_TURN,
                         MANUAL_MAJOR_MIN_SLEPT_MINUTES,
                         SLEEP_DEBT_HORIZON_DAYS, actual_sleep_seconds,
                         combine_workload_channels, is_nap_activity,
                         latest_workload_recovery_sleep, oversleep_extension,
                         sleep_profile, sleep_quality_range,
                         sleep_workload_carryover, workload_channel_scores)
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
    "role_state_records",
})
_WORKLOAD_CACHE_BUCKET_SECONDS = 60
MAX_RESUME_EXTENSION_MINUTES = 45
MAX_ACTIVE_CHAT_PAUSE_MINUTES = 180
NAP_CHAT_GRACE = timedelta(minutes=10)
ACTIVE_CHAT_SLEEP_QUIET_MINUTES = 10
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

    def chat_active_for_nap(self, context, *, now, private_only: bool = False):
        """A nap can wait for the next tick. Check live work and confirmed sends outside the workload cache."""
        from companion_v2.conversation.native_turns import foreground_busy
        from companion_v2.storage.runtime import table_exists

        if private_only:
            if self.private_turn_in_flight(context, now=now):
                return True
        elif foreground_busy(self.runtime, context, at=now, role_wide=True):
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

    def _homeostasis_config(self, context) -> HomeostasisConfig:
        return HomeostasisConfig.from_settings(self.sleep_settings(context))

    def _effective_timezone_name(self, context) -> str:
        settings = self.sleep_settings(context)
        return (
            str(settings.get("sleep_timezone") or settings.get("timezone") or "").strip()
            if isinstance(settings, dict)
            else ""
        ) or "Asia/Shanghai"

    def _local_minutes_for(self, context, now: datetime) -> float:
        tz_name = self._effective_timezone_name(context)
        try:
            local = normalize_utc(now, field="homeostasis clock").astimezone(ZoneInfo(tz_name))
        except (ZoneInfoNotFoundError, KeyError, ValueError):
            local = normalize_utc(now, field="homeostasis clock")
        return local.hour * 60.0 + local.minute + local.second / 60.0

    def homeostasis(self, context, *, now=None) -> HomeostasisSnapshot:
        now = normalize_utc(now or self.tasks.now(), field="homeostasis observation")
        owner_key = digest(role_owner(context))
        bucket = int(now.timestamp() // _WORKLOAD_CACHE_BUCKET_SECONDS)
        sig_epoch = homeostasis_epoch(self.runtime)
        cfg = self._homeostasis_config(context)
        tz_name = self._effective_timezone_name(context)
        sleep_enabled = self._sleep_enabled(context)
        cfg_key = (
            cfg.enabled,
            cfg.bimodal_nap_enabled,
            cfg.chat_burst_window_seconds,
            cfg.coregulation_hourly_cap,
            tz_name,
            sleep_enabled,
        )
        cache_key = ("body_clock.homeostasis", owner_key, bucket, sig_epoch, cfg_key)
        return cached_read(
            self.runtime,
            cache_key,
            _WORKLOAD_TABLES,
            lambda: self._compute_homeostasis(context, now),
        )

    def workload(self, context, *, now=None):
        now = normalize_utc(now or self.tasks.now(), field="workload observation")
        owner_key = digest(role_owner(context))
        bucket = int(now.timestamp() // _WORKLOAD_CACHE_BUCKET_SECONDS)
        sig_epoch = homeostasis_epoch(self.runtime)
        cfg = self._homeostasis_config(context)
        tz_name = self._effective_timezone_name(context)
        sleep_enabled = self._sleep_enabled(context)
        cfg_key = (
            cfg.enabled,
            cfg.bimodal_nap_enabled,
            cfg.chat_burst_window_seconds,
            cfg.coregulation_hourly_cap,
            tz_name,
            sleep_enabled,
        )
        cache_key = ("body_clock.workload", owner_key, bucket, sig_epoch, cfg_key)
        return cached_read(
            self.runtime,
            cache_key,
            _WORKLOAD_TABLES,
            lambda: self._compute_workload(context, now),
        )

    def _reading_segments(self, context, *, window_start, window_end, now) -> list[tuple[datetime, datetime]]:
        if window_end <= window_start:
            return []
        readings = self._records(context, kind="reading")
        segments: list[tuple[datetime, datetime]] = []
        for activity in readings:
            if activity.started_at > window_end or activity.updated_at < window_start:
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
            clamped_start = max(started, window_start)
            clamped_end = min(end, window_end)
            if clamped_end > clamped_start:
                if (clamped_end - clamped_start).total_seconds() > 360 * 60:
                    clamped_end = clamped_start + timedelta(minutes=360)
                segments.append((clamped_start, clamped_end))
        if not segments:
            return []
        sleep_intervals: list[tuple[datetime, datetime]] = []
        for ep in self.episodes(context, now=now, horizon_days=2):
            if ep.state in (State.CANCELLED, State.PLANNED):
                continue
            ep_end = now if ep.state is State.ACTIVE else ep.updated_at
            if ep_end > window_start and ep.started_at < window_end:
                c_start = max(ep.started_at, window_start)
                c_end = min(ep_end, window_end)
                if c_end > c_start:
                    sleep_intervals.append((c_start, c_end))
        if sleep_intervals:
            segments = self._subtract_intervals(self._merge_intervals(segments), sleep_intervals)
        return segments

    def _reading_minutes(self, context, *, window_start, window_end, now) -> float:
        return sum(
            min(360.0, (end - start).total_seconds() / 60.0)
            for start, end in self._reading_segments(
                context, window_start=window_start, window_end=window_end, now=now
            )
        )

    def _private_turn_records(
        self,
        context,
        *,
        cutoff: str,
        until: str,
        burst_window_seconds: int | None = None,
    ) -> list[dict]:
        """Collect logical merged private turns (V2 batches + native turn/burst folding)."""
        scope = context.scope
        role_subject_id = context.role_binding.role.subject_id
        burst = (
            burst_window_seconds
            if isinstance(burst_window_seconds, int) and burst_window_seconds > 0
            else self._homeostasis_config(context).chat_burst_window_seconds
        )
        raw_obs: list[dict] = []
        try:
            rows = self.runtime.read_all(
                """SELECT b.batch_id, b.created_at
                   FROM conversation_inputs i
                   JOIN conversation_batches b ON b.batch_id = i.batch_id
                   WHERE b.created_at >= ? AND b.created_at <= ? AND i.withdrawn = 0
                     AND json_extract(b.context_json, '$.role_binding.scope.kind') = 'private'
                     AND json_extract(b.context_json, '$.role_binding.scope.installation_id') = ?
                     AND json_extract(b.context_json, '$.role_binding.scope.bot_id') = ?
                     AND json_extract(b.context_json, '$.role_binding.role.subject_id') = ?""",
                (cutoff, until, scope.installation_id, scope.bot_id, role_subject_id),
            )
            batch_agg: dict[str, list] = {}
            for row in rows:
                bid = str(row["batch_id"] or "")
                created = row["created_at"]
                agg = batch_agg.get(bid)
                if agg is None:
                    batch_agg[bid] = [created, 1]
                else:
                    if created and (not agg[0] or created < agg[0]):
                        agg[0] = created
                    agg[1] += 1
            for bid, (created, bubbles) in batch_agg.items():
                # Represent each V2 batch as 1 logical turn while preserving bubble count.
                raw_obs.append({
                    "batch_id": bid,
                    "at": created,
                    "_v2_bubbles": bubbles,
                })
        except Exception:
            pass
        native_obs = self._native_private_inbound_observations(context, cutoff=cutoff, until=until)
        raw_obs.extend(native_obs)
        turns = fold_private_bubble_turns(raw_obs, burst_window_seconds=burst)
        # Preserve V2 per-batch bubble counts for burst diagnostics.
        v2_bubbles = {
            f"b:{item['batch_id']}": int(item["_v2_bubbles"])
            for item in raw_obs
            if item.get("batch_id") and "_v2_bubbles" in item
        }
        for turn in turns:
            if turn["turn_key"] in v2_bubbles:
                turn["bubble_count"] = v2_bubbles[turn["turn_key"]]
        return turns

    def _legacy_raw_private_inbound_count(self, context, *, cutoff: str, until: str) -> int:
        """Count raw unmerged private inputs when homeostasis is disabled."""
        scope = context.scope
        role_subject_id = context.role_binding.role.subject_id
        v2_count = 0
        try:
            row = self.runtime.read_one(
                """SELECT COUNT(*) AS cnt
                   FROM conversation_inputs i
                   JOIN conversation_batches b ON b.batch_id = i.batch_id
                   WHERE b.created_at >= ? AND b.created_at <= ? AND i.withdrawn = 0
                     AND json_extract(b.context_json, '$.role_binding.scope.kind') = 'private'
                     AND json_extract(b.context_json, '$.role_binding.scope.installation_id') = ?
                     AND json_extract(b.context_json, '$.role_binding.scope.bot_id') = ?
                     AND json_extract(b.context_json, '$.role_binding.role.subject_id') = ?""",
                (cutoff, until, scope.installation_id, scope.bot_id, role_subject_id),
            )
            if row is not None:
                v2_count = int(row["cnt"] or 0)
        except Exception:
            v2_count = 0
        native_count = len(self._native_private_inbound_observations(context, cutoff=cutoff, until=until))
        return v2_count + native_count

    def _private_inbound_count(self, context, *, cutoff, until) -> int:
        cfg = self._homeostasis_config(context)
        if not cfg.enabled:
            return self._legacy_raw_private_inbound_count(context, cutoff=cutoff, until=until)
        return len(
            self._private_turn_records(
                context,
                cutoff=cutoff,
                until=until,
                burst_window_seconds=cfg.chat_burst_window_seconds,
            )
        )

    def _read_mood_tide(self, context, *, now: datetime):
        """Pure read-only mood trajectory slope with staleness decay (zero side effects)."""
        try:
            owner_key = digest(["role-body.v1", role_owner(context)])
            row = self.runtime.read_one(
                "SELECT record_json FROM role_state_records WHERE owner_key = ? AND record_id = 'current'",
                (owner_key,),
            )
            if row is None:
                return NEUTRAL_MOOD_TIDE
            record = json.loads(row["record_json"])
            if not isinstance(record, dict):
                return NEUTRAL_MOOD_TIDE
            dynamics = record.get("mood_dynamics")
            values = record.get("values") if isinstance(record.get("values"), dict) else {}
            mood_val = values.get("mood")
            current_axes = None
            previous_axes = None
            baseline = 6.0
            half_life_minutes = 120.0
            raw_updated = None
            if isinstance(dynamics, dict):
                if isinstance(dynamics.get("axes"), dict):
                    current_axes = dynamics["axes"]
                if isinstance(dynamics.get("previous_axes"), dict):
                    previous_axes = dynamics["previous_axes"]
                if isinstance(dynamics.get("baseline"), (int, float)):
                    baseline = float(dynamics["baseline"])
                if isinstance(dynamics.get("half_life_minutes"), (int, float)):
                    half_life_minutes = float(dynamics["half_life_minutes"])
                raw_updated = dynamics.get("updated_at")
            if current_axes is None and isinstance(mood_val, dict):
                current_axes = mood_val
                if isinstance(mood_val.get("baseline"), (int, float)):
                    baseline = float(mood_val["baseline"])
            if not raw_updated:
                raw_updated = record.get("updated_at")
            age_minutes = None
            if isinstance(raw_updated, str) and raw_updated.strip():
                text = raw_updated.strip()
                if text.endswith(("Z", "z")):
                    text = text[:-1] + "+00:00"
                try:
                    updated_at = normalize_utc(datetime.fromisoformat(text), field="mood updated_at")
                    now_utc = normalize_utc(now, field="mood now")
                    if updated_at > now_utc:
                        return NEUTRAL_MOOD_TIDE
                    age_minutes = (now_utc - updated_at).total_seconds() / 60.0
                except ValueError:
                    return NEUTRAL_MOOD_TIDE
            else:
                return NEUTRAL_MOOD_TIDE
            return compute_mood_tide(
                current_axes,
                previous_axes,
                baseline=baseline,
                age_minutes=age_minutes,
                half_life_minutes=half_life_minutes,
                updated_at=updated_at,
            )
        except Exception:
            return NEUTRAL_MOOD_TIDE

    def _read_shared_activity_summary(
        self,
        context,
        *,
        window_start,
        window_end,
        include_live_active: bool = False,
    ) -> dict:
        """Aggregate shared_activity_seed, settled CEP v2.5 events, and live active sessions.

        Deduplicates across sources by canonical session/room key (giving priority to richer
        ``shared_activity_seed`` records over generic ``domain='custom'`` CEP records), reads
        live in-flight CEP sessions strictly via pure read-only snapshot (never mutating/pruning),
        isolates by window/bot, and anchors live sessions to ``started_at`` inside the window.
        """
        owner_key = digest(role_owner(context))
        events: list[tuple[datetime, SharedActivityCredit]] = []
        seen_session_keys: set[str] = set()

        def _norm_session_key(raw_val) -> str:
            val = str(raw_val or "").strip()
            return val.lower() if val else ""

        # 1) Shared-activity diary seeds (Together watch/read/call + Native Games) FIRST
        #    using canonical references.service.owner_key(context) so rich seed semantics
        #    win over generic CEP domain='custom' records for the same room_id/session_id.
        try:
            from companion_v2.references.service import owner_key as references_owner_key
            from companion_v2.role_work.shared_activity_seed import list_shared_activity_diary_seeds

            seed_owner = references_owner_key(context)
            settings = self.sleep_settings(context)
            tz_name = (
                str(settings.get("sleep_timezone") or settings.get("timezone") or "").strip()
                if isinstance(settings, dict)
                else ""
            ) or "Asia/Shanghai"
            try:
                ref_local_date = window_end.astimezone(ZoneInfo(tz_name)).date().isoformat()
            except (ZoneInfoNotFoundError, KeyError, ValueError):
                ref_local_date = window_end.date().isoformat()
            seeds = list_shared_activity_diary_seeds(
                self.runtime,
                seed_owner,
                days=3,
                reference_date=ref_local_date,
                limit=64,
            )
            for seed in seeds:
                raw_at = str(seed.created_at or "").strip()
                if not raw_at:
                    continue
                try:
                    ts_str = raw_at[:-1] + "+00:00" if raw_at.endswith(("Z", "z")) else raw_at
                    ts = normalize_utc(datetime.fromisoformat(ts_str), field="shared seed time")
                except ValueError:
                    continue
                if not (window_start <= ts <= window_end):
                    continue
                meta_dict = dict(seed.metadata) if seed.metadata else {}
                credit = classify_shared_activity(
                    str(seed.activity_kind or ""),
                    metadata=meta_dict or None,
                    outcome=str(seed.outcome or ""),
                    mood_tone=str(seed.mood_tone or ""),
                )
                if (
                    credit.engagement_credit <= 0.0
                    and credit.recovery_dose <= 0.0
                    and credit.effort_credit <= 0.0
                ):
                    continue
                s_key = _norm_session_key(meta_dict.get("room_id") or meta_dict.get("session_id"))
                if s_key:
                    seen_session_keys.add(s_key)
                events.append((ts, credit))
        except Exception:
            pass

        # 2) CEP v2.5 recorded activity.interaction end events (deduped against seeds).
        for item in read_cep_homeostasis_events(
            self.runtime, owner_key, window_start=window_start, window_end=window_end
        ):
            raw_sid = item.get("room_id") or item.get("session_id") or ""
            if not raw_sid and isinstance(item.get("id"), str) and ":" in item["id"]:
                raw_sid = item["id"].rsplit(":", 1)[-1]
            s_key = _norm_session_key(raw_sid)
            if s_key and s_key in seen_session_keys:
                continue
            credit = classify_shared_activity(
                str(item.get("domain") or ""),
                metadata={
                    "outing_kind": item.get("outing_kind", ""),
                    "intensity": item.get("intensity", ""),
                    "mode": item.get("mode", ""),
                    "activity": item.get("activity", ""),
                },
                outcome=str(item.get("outcome") or ""),
                mood_tone=str(item.get("mood_tone") or ""),
            )
            if (
                credit.engagement_credit <= 0.0
                and credit.recovery_dose <= 0.0
                and credit.effort_credit <= 0.0
            ):
                continue
            if s_key:
                seen_session_keys.add(s_key)
            events.append((item["_ts"], credit))

        # 3) Live in-flight CEP v2.5 activity.interaction sessions ONLY when evaluating the
        #    live window (never historical spans), via pure read-only snapshot scoped by
        #    canonical role owner (matching window_id/bot_id attribution rules used on end
        #    events so multi-bot installations sharing one role_id never leak across bots).
        if include_live_active:
            list_active = getattr(self.runtime, "list_active_cep_activities", None)
            if not callable(list_active):
                activity_bus = getattr(self.runtime, "activity_events", None)
                list_active = getattr(activity_bus, "snapshot_active_activities", None)
                if not callable(list_active):
                    list_active = getattr(activity_bus, "list_active_activities", None)
            if callable(list_active):
                try:
                    role_id = context.role_binding.role.subject_id
                    ctx_bot = str(getattr(context.scope, "bot_id", "") or "").strip()
                    used_owner_filter = False
                    try:
                        active_items = list_active(
                            owner_key=owner_key, role_id=role_id, now=window_end.timestamp()
                        )
                        used_owner_filter = True
                    except TypeError:
                        # Direct bus or legacy stub without host owner_key attribution:
                        # query unfiltered by role_id so window_id-only sessions stay visible,
                        # then enforce strict role/window/bot isolation locally.
                        active_items = list_active(role_id="", now=window_end.timestamp())
                    for item in active_items or ():
                        if not isinstance(item, dict):
                            continue
                        meta = item.get("metadata") if isinstance(item.get("metadata"), dict) else {}
                        item_bot = str(meta.get("bot_id") or "").strip()
                        if item_bot and ctx_bot and item_bot != ctx_bot:
                            continue
                        if not used_owner_filter:
                            item_role = str(item.get("role_id") or "").strip()
                            item_win = str(item.get("window_id") or "").strip()
                            if item_role and item_role != role_id:
                                continue
                            if not item_role and item_win != context.key:
                                continue
                            # Direct-bus fallback lacks host window->bot topology: fail closed on
                            # sibling windows unless item_bot explicitly proves same-bot ownership.
                            if not item_bot and item_win and item_win != context.key:
                                continue
                        credit = classify_shared_activity(
                            str(item.get("domain") or ""),
                            metadata=meta or None,
                        )
                        if (
                            credit.engagement_credit <= 0.0
                            and credit.recovery_dose <= 0.0
                            and credit.effort_credit <= 0.0
                        ):
                            continue
                        s_key = _norm_session_key(meta.get("room_id") or item.get("session_id"))
                        if s_key and s_key in seen_session_keys:
                            continue
                        raw_started = item.get("started_at")
                        if isinstance(raw_started, (int, float)) and not isinstance(raw_started, bool):
                            started_f = float(raw_started)
                            if not math.isfinite(started_f):
                                continue
                            try:
                                ev_ts = datetime.fromtimestamp(started_f, tz=timezone.utc)
                            except (ValueError, OverflowError, OSError):
                                continue
                            if ev_ts < window_start:
                                continue
                            if ev_ts > window_end:
                                if (ev_ts - window_end).total_seconds() <= 5.0:
                                    ev_ts = window_end
                                else:
                                    continue
                        else:
                            ev_ts = window_end
                        if s_key:
                            seen_session_keys.add(s_key)
                        events.append((ev_ts, credit))
                except Exception:
                    pass

        events.sort(key=lambda pair: pair[0])
        return {
            "count": len(events),
            "events": events,
            "engagement_credits": sum(c.engagement_credit for _, c in events),
            "effort_credits": sum(c.effort_credit for _, c in events),
        }

    def _align_private_turns_with_signals(
        self,
        turns: list[dict],
        load_signals: list[dict],
    ) -> list[tuple[datetime, str]]:
        """Align merged private turns with ``chat_load`` signals without double-counting or drops.

        1. Signals carrying a non-empty ``turn_id`` match strictly by ``t:{turn_id}``;
           unmatched ID signals remain standalone timestamped events (never sliced/dropped).
        2. Untagged signals (empty ``id``) match to the closest unmatched turn within +/-120s
           (never blindly pasted onto the oldest morning turn); leftover untagged signals
           remain standalone timestamped events.
        """
        id_signals = {
            f"t:{sig['id']}": sig for sig in load_signals if str(sig.get("id") or "").strip()
        }
        untagged_signals = [
            sig for sig in load_signals if not str(sig.get("id") or "").strip()
        ]
        matched_ids: set[str] = set()
        used_untagged: set[int] = set()
        resolved: list[tuple[datetime, str]] = []

        for turn in turns:
            t_key = turn["turn_key"]
            sig = id_signals.get(t_key)
            if sig is not None:
                matched_ids.add(t_key)
                resolved.append((sig["_ts"], sig["chat_load"]))
                continue
            # Try nearest untagged signal within +/-120s of the turn end time.
            turn_at = turn["ended_at"]
            best_idx = None
            best_dist = 121.0
            for idx, usig in enumerate(untagged_signals):
                if idx in used_untagged:
                    continue
                dist = abs((usig["_ts"] - turn_at).total_seconds())
                if dist <= 120.0 and dist < best_dist:
                    best_dist = dist
                    best_idx = idx
            if best_idx is not None:
                used_untagged.add(best_idx)
                resolved.append((untagged_signals[best_idx]["_ts"], untagged_signals[best_idx]["chat_load"]))
            else:
                resolved.append((turn_at, turn.get("chat_load") or DEFAULT_CHAT_LOAD))

        # Preserve standalone signals emitted without matching DB observation rows.
        for t_key, sig in id_signals.items():
            if t_key not in matched_ids:
                resolved.append((sig["_ts"], sig["chat_load"]))
        for idx, usig in enumerate(untagged_signals):
            if idx not in used_untagged:
                resolved.append((usig["_ts"], usig["chat_load"]))

        resolved.sort(key=lambda pair: pair[0])
        return resolved

    def _span_timeline_events(
        self,
        context,
        *,
        window_start: datetime,
        window_end: datetime,
        now: datetime,
        config: HomeostasisConfig,
        naps: Sequence[tuple[datetime, datetime, float]] = (),
        sleeps: Sequence[tuple[datetime, datetime, float]] = (),
    ) -> tuple[list[HomeostasisEvent], bool, dict[str, float]]:
        """Build chronological ``HomeostasisEvent`` list for piecewise-exact ODE integration."""
        if window_end <= window_start:
            return [], False, {}

        cutoff = stamp(window_start)
        until = stamp(window_end)
        owner_key = digest(role_owner(context))
        events: list[HomeostasisEvent] = []

        # 1) Merged private turns + <pc_meta>.state_delta.chat_load piggyback alignment.
        turns = self._private_turn_records(
            context, cutoff=cutoff, until=until, burst_window_seconds=config.chat_burst_window_seconds
        )
        load_signals = read_chat_load_signals(
            self.runtime, owner_key, window_start=window_start, window_end=window_end
        )
        aligned_turns = self._align_private_turns_with_signals(turns, load_signals)

        for ts, load in aligned_turns:
            if load == "soothing":
                events.append(HomeostasisEvent(
                    at=ts,
                    kind="chat",
                    engagement_impulse=CHAT_LOAD_ENGAGEMENT_WEIGHTS["soothing"],
                    recovery_channel="coreg",
                    recovery_dose=config.coregulation_turn_dose,
                    scale_by_headroom=True,
                ))
            else:
                events.append(HomeostasisEvent(
                    at=ts,
                    kind="chat",
                    strain_impulse=CHAT_LOAD_STRAIN_WEIGHTS.get(load, CHAT_LOAD_STRAIN_WEIGHTS[DEFAULT_CHAT_LOAD]),
                    engagement_impulse=CHAT_LOAD_ENGAGEMENT_WEIGHTS.get(
                        load, CHAT_LOAD_ENGAGEMENT_WEIGHTS[DEFAULT_CHAT_LOAD]
                    ),
                    scale_by_headroom=True,
                ))

        # 2) Calendar effort / restorative segments (deduplicated against overlaps and sleep).
        cal = self._completed_calendar_breakdown(
            context, now, window_start=window_start, window_end=window_end
        )
        for seg_start, seg_end, act_profile in cal["segments"]:
            dur_h = (seg_end - seg_start).total_seconds() / 3600.0
            if dur_h <= 0.0:
                continue
            events.append(HomeostasisEvent(
                at=seg_start,
                kind="rest" if act_profile.recovery_weight > 0.0 and act_profile.effort_weight == 0.0 else "effort",
                duration_hours=dur_h,
                strain_input_rate=TIMELINE_CALENDAR_EFFORT_RATE * act_profile.effort_weight,
                engagement_input_rate=TIMELINE_CALENDAR_ENGAGEMENT_RATE * act_profile.engagement_weight,
                recovery_rate=TIMELINE_CALENDAR_RECOVERY_RATE * act_profile.recovery_weight,
            ))

        # 3) Timestamped reading segments (already sleep-subtracted; gentle engagement load).
        read_segs = self._reading_segments(
            context, window_start=window_start, window_end=window_end, now=now
        )
        for seg_start, seg_end in read_segs:
            dur_h = (seg_end - seg_start).total_seconds() / 3600.0
            if dur_h <= 0.0:
                continue
            events.append(HomeostasisEvent(
                at=seg_start,
                kind="reading",
                duration_hours=dur_h,
                strain_input_rate=TIMELINE_READING_STRAIN_RATE,
                engagement_input_rate=TIMELINE_READING_ENGAGEMENT_RATE,
            ))

        # 4) Timestamped group-chat turns.
        group_timestamps = self._group_interaction_timestamps(
            context, cutoff=cutoff, now_stamp=until
        )
        for ts in group_timestamps:
            events.append(HomeostasisEvent(
                at=ts,
                kind="group",
                strain_impulse=TIMELINE_GROUP_STRAIN_IMPULSE,
                engagement_impulse=TIMELINE_GROUP_ENGAGEMENT_IMPULSE,
                scale_by_headroom=True,
            ))

        # 5) CEP v2.5 + active bus (live window only, never historical replays) + shared_activity_seed.
        wall_now = normalize_utc(self.tasks.now(), field="live cep clock")
        is_live_window = (
            window_end == now and abs((wall_now - now).total_seconds()) <= 60.0
        )
        shared = self._read_shared_activity_summary(
            context,
            window_start=window_start,
            window_end=window_end,
            include_live_active=is_live_window,
        )
        for ts, credit in shared["events"]:
            events.append(HomeostasisEvent(
                at=ts,
                kind="shared",
                strain_impulse=TIMELINE_SHARED_EFFORT_IMPULSE * credit.effort_credit if credit.effort_credit > 0.0 else 0.0,
                engagement_impulse=(
                    TIMELINE_SHARED_ENGAGEMENT_IMPULSE * credit.engagement_credit
                    if credit.engagement_credit > 0.0
                    else 0.0
                ),
                recovery_channel="leisure" if credit.recovery_dose > 0.0 else "",
                recovery_dose=credit.recovery_dose,
                scale_by_headroom=True,
            ))

        # 6) Night/manual sleeps and daytime naps inside this span (unified continuous timeline).
        for sleep_start, sleep_end, qual in sleeps:
            dur_h = (sleep_end - sleep_start).total_seconds() / 3600.0
            if dur_h > 0.0:
                events.append(HomeostasisEvent(
                    at=sleep_start,
                    kind="sleep",
                    duration_hours=dur_h,
                    sleep_quality=qual,
                ))
        for nap_start, nap_end, qual in naps:
            dur_h = (nap_end - nap_start).total_seconds() / 3600.0
            if dur_h > 0.0:
                events.append(HomeostasisEvent(
                    at=nap_start,
                    kind="nap",
                    duration_hours=dur_h,
                    sleep_quality=qual,
                ))

        has_structured = bool(load_signals or cal["has_structured"] or shared["count"] > 0)
        channels = {
            "private_turns": float(len(aligned_turns)),
            "calendar_effort_minutes": round(cal["effort_minutes"], 2),
            "calendar_rest_minutes": round(cal["rest_minutes"], 2),
            "reading_minutes": round(sum((e - s).total_seconds() / 60.0 for s, e in read_segs), 2),
            "group_turns": float(len(group_timestamps)),
            "shared_events": float(shared["count"]),
            "shared_effort_credits": round(shared["effort_credits"], 2),
        }
        return events, has_structured, channels

    def _compute_homeostasis(self, context, now: datetime) -> HomeostasisSnapshot:
        """Integrate the full 24h physiological timeline continuously across all sleeps and naps."""
        now = normalize_utc(now, field="homeostasis observation")
        window_start = now - timedelta(hours=24)
        config = self._homeostasis_config(context)
        sleep_enabled = self._sleep_enabled(context)
        episodes = [
            ep
            for ep in self.episodes(context, now=now, horizon_days=3)
            if normalize_utc(ep.started_at, field="sleep start") <= now
        ]
        mood_tide = self._read_mood_tide(context, now=now)
        local_minutes = self._local_minutes_for(context, now)

        sleeps: list[tuple[datetime, datetime, float]] = []
        naps: list[tuple[datetime, datetime, float]] = []
        for ep in episodes:
            if ep.state in (State.CANCELLED, State.PLANNED):
                continue
            raw_end = ep.updated_at
            ep_end = now if ep.state is State.ACTIVE else min(now, raw_end)
            if ep_end <= window_start or ep.started_at >= now:
                continue
            clamped_start = max(ep.started_at, window_start)
            clamped_end = min(ep_end, now)
            overlap_s = (clamped_end - clamped_start).total_seconds()
            if overlap_s <= 0.0:
                continue
            slept_s = actual_sleep_seconds(ep, now)
            if slept_s <= 0.0:
                continue
            if ep.state is State.ACTIVE:
                full_wall_s = max(1.0, (now - ep.started_at).total_seconds())
            else:
                full_wall_s = max(1.0, (raw_end - ep.started_at).total_seconds())
            eff_s = min(overlap_s, slept_s * min(1.0, overlap_s / full_wall_s))
            eff_end = min(clamped_end, clamped_start + timedelta(seconds=eff_s))
            if eff_end <= clamped_start:
                continue
            receipt = ep.sleep
            is_nap = is_nap_activity(ep)
            qual = (
                ((receipt.quality_min + receipt.quality_max) / 200.0)
                if receipt
                else (0.78 if is_nap else 0.85)
            )
            if is_nap:
                naps.append((clamped_start, eff_end, qual))
            else:
                sleeps.append((clamped_start, eff_end, qual))

        events, structured, channels = self._span_timeline_events(
            context,
            window_start=window_start,
            window_end=now,
            now=now,
            config=config,
            naps=naps,
            sleeps=sleeps,
        )
        return evaluate_homeostasis_from_timeline(
            initial_engagement=0.0,
            initial_strain=0.0,
            events=events,
            start_at=window_start,
            end_at=now,
            mood_tide=mood_tide,
            local_minutes=local_minutes,
            borbely_episodes=episodes,
            borbely_now=now,
            borbely_sleep_enabled=sleep_enabled,
            has_structured_signals=structured,
            channel_breakdown=channels,
            config=config,
        )

    def _span_workload_channels(self, context, *, window_start, window_end, now) -> dict[str, float]:
        if window_end <= window_start:
            return workload_channel_scores()
        cutoff = stamp(window_start)
        until = stamp(window_end)
        return workload_channel_scores(
            private_inputs=self._private_inbound_count(context, cutoff=cutoff, until=until),
            reading_minutes=self._reading_minutes(context, window_start=window_start, window_end=window_end, now=now),
            calendar_minutes=self._completed_calendar_minutes(
                context, now, window_start=window_start, window_end=window_end
            ),
            group_turns=self._group_interaction_count(context, cutoff=cutoff, now_stamp=until),
        )

    def _compute_workload(self, context, now):
        config = self._homeostasis_config(context)
        if config.enabled:
            return self.homeostasis(context, now=now).workload_score
        window_start = now - timedelta(hours=24)
        recovery_sleep = latest_workload_recovery_sleep(
            self.episodes(context, now=now, horizon_days=2),
            window_start=window_start,
            now=now,
        )
        if recovery_sleep is None:
            channels = self._span_workload_channels(context, window_start=window_start, window_end=now, now=now)
            return combine_workload_channels(channels)
        ep_end = now if recovery_sleep.state is State.ACTIVE else min(now, recovery_sleep.updated_at)
        pre_end = min(recovery_sleep.started_at, now)
        pre_channels = (
            self._span_workload_channels(context, window_start=window_start, window_end=pre_end, now=now)
            if pre_end > window_start
            else None
        )
        post_start = max(window_start, ep_end)
        post_channels = (
            self._span_workload_channels(context, window_start=post_start, window_end=now, now=now)
            if now > post_start
            else workload_channel_scores()
        )
        carryover = sleep_workload_carryover(recovery_sleep, now=now)
        return combine_workload_channels(post_channels, pre_channels, pre_carryover=carryover)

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

    def _completed_calendar_breakdown(self, context, now, *, window_start, window_end=None) -> dict:
        """Split completed awake calendar intervals into effort, recovery, engagement, and legacy minutes."""
        empty = {
            "effort_minutes": 0.0,
            "rest_minutes": 0.0,
            "engagement_minutes": 0.0,
            "legacy_minutes": 0.0,
            "has_structured": False,
            "last_effort_at": None,
            "segments": [],
        }
        effective_end = now if window_end is None else min(now, window_end)
        if effective_end <= window_start:
            return empty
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
            return empty
        tagged_entries = []
        legacy_intervals = []
        has_structured = False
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
            act_profile = classify_calendar_activity(
                activity_kind=planning.get("activity_kind", "") if isinstance(planning, dict) else "",
                outing_kind=planning.get("outing_kind", "") if isinstance(planning, dict) else "",
                interruptibility=planning.get("interruptibility", "") if isinstance(planning, dict) else "",
                routine=planning.get("routine", "") if isinstance(planning, dict) else "",
            )
            if act_profile.structured:
                has_structured = True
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
                if occ_end <= now and occ_end > window_start and occ_start < effective_end:
                    clamped_start = max(occ_start, window_start)
                    clamped_end = min(occ_end, effective_end)
                    if clamped_start < clamped_end:
                        tagged_entries.append((clamped_start, clamped_end, act_profile))
                        if not act_profile.structured or act_profile.effort_weight > 0.0:
                            legacy_intervals.append((clamped_start, clamped_end))
        if not tagged_entries:
            return empty

        sleep_intervals = []
        for ep in self.episodes(context, now=now, horizon_days=2):
            if ep.state in (State.CANCELLED, State.PLANNED):
                continue
            ep_end = now if ep.state is State.ACTIVE else ep.updated_at
            if ep_end > window_start and ep.started_at < effective_end:
                clamped_start = max(ep.started_at, window_start)
                clamped_end = min(ep_end, effective_end)
                if clamped_start < clamped_end:
                    sleep_intervals.append((clamped_start, clamped_end))

        legacy_minutes = 0.0
        if legacy_intervals:
            merged_legacy = self._merge_intervals(legacy_intervals)
            awake_legacy = self._subtract_intervals(merged_legacy, sleep_intervals)
            legacy_minutes = sum((end - start).total_seconds() / 60.0 for start, end in awake_legacy)

        # Deduplicate overlapping calendar blocks deterministically (higher effort, then
        # stronger recovery, then richer engagement wins overlapping minutes).
        tagged_entries.sort(
            key=lambda item: (
                -item[2].effort_weight,
                -item[2].recovery_weight,
                -item[2].engagement_weight,
                item[0],
                item[1],
            )
        )
        claimed_intervals = list(sleep_intervals)
        effort_minutes = 0.0
        rest_minutes = 0.0
        engagement_minutes = 0.0
        last_effort_at = None
        segments = []
        for start, end, act_profile in tagged_entries:
            unique_spans = self._subtract_intervals([(start, end)], claimed_intervals)
            if not unique_spans:
                continue
            claimed_intervals.extend(unique_spans)
            for s_start, s_end in unique_spans:
                if s_end > s_start:
                    segments.append((s_start, s_end, act_profile))
            mins = sum((s_end - s_start).total_seconds() / 60.0 for s_start, s_end in unique_spans)
            if mins <= 0.0:
                continue
            if act_profile.effort_weight > 0.0:
                effort_minutes += mins * act_profile.effort_weight
                span_end = max(s_end for _, s_end in unique_spans)
                if last_effort_at is None or span_end > last_effort_at:
                    last_effort_at = span_end
            if act_profile.recovery_weight > 0.0:
                rest_minutes += mins * act_profile.recovery_weight
            if act_profile.engagement_weight > 0.0:
                engagement_minutes += mins * act_profile.engagement_weight
        segments.sort(key=lambda item: (item[0], item[1]))

        return {
            "effort_minutes": effort_minutes,
            "rest_minutes": rest_minutes,
            "engagement_minutes": engagement_minutes,
            "legacy_minutes": legacy_minutes,
            "has_structured": has_structured,
            "last_effort_at": last_effort_at,
            "segments": segments,
        }

    def _completed_calendar_minutes(self, context, now, *, window_start, window_end=None) -> float:
        """Count non-overlapping completed awake minutes from accepted calendar activities."""
        return self._completed_calendar_breakdown(
            context, now, window_start=window_start, window_end=window_end
        )["legacy_minutes"]

    def _group_interaction_timestamps(self, context, *, cutoff, now_stamp) -> list[datetime]:
        """Collect timestamps of bounded group-chat interactions involving this role."""
        scope = context.scope
        role_subject_id = context.role_binding.role.subject_id
        timestamps: list[datetime] = []

        def _parse_ts(raw) -> datetime | None:
            if not isinstance(raw, str) or not raw.strip():
                return None
            text = raw.strip()
            if text.endswith(("Z", "z")):
                text = text[:-1] + "+00:00"
            try:
                return normalize_utc(datetime.fromisoformat(text), field="group interaction time")
            except ValueError:
                return None

        try:
            rows = self.runtime.read_all(
                """SELECT b.created_at FROM conversation_inputs i
                JOIN conversation_batches b ON b.batch_id = i.batch_id
                WHERE b.created_at >= ? AND b.created_at <= ? AND i.withdrawn = 0
                  AND json_extract(b.context_json, '$.role_binding.scope.kind') = 'group'
                  AND json_extract(b.context_json, '$.role_binding.scope.installation_id') = ?
                  AND json_extract(b.context_json, '$.role_binding.scope.bot_id') = ?
                  AND json_extract(b.context_json, '$.role_binding.role.subject_id') = ?""",
                (cutoff, now_stamp, scope.installation_id, scope.bot_id, role_subject_id),
            )
            for row in rows:
                ts = _parse_ts(row["created_at"])
                if ts is not None:
                    timestamps.append(ts)
        except Exception:
            pass
        try:
            from companion_v2.storage.native_dedup import has_unhashed_context_rows, matching_context_hashes
            from companion_v2.storage.runtime import table_exists

            if table_exists(self.runtime, "conversation_native_observations"):
                turn_latest: dict[str, datetime] = {}

                def _record_turn_row(turn_id_val, obs_id_val, raw_ts) -> None:
                    ts = _parse_ts(raw_ts)
                    if ts is None:
                        return
                    key = (turn_id_val or "").strip() or str(obs_id_val or "")
                    if not key:
                        return
                    prev = turn_latest.get(key)
                    if prev is None or ts > prev:
                        turn_latest[key] = ts

                hashes = matching_context_hashes(
                    self.runtime,
                    """scope_kind = 'group'
                       AND json_extract(context_json, '$.role_binding.role.subject_id') = ?
                       AND json_extract(context_json, '$.role_binding.scope.bot_id') = ?
                       AND json_extract(context_json, '$.role_binding.scope.installation_id') = ?""",
                    (role_subject_id, scope.bot_id, scope.installation_id),
                )
                if hashes:
                    for start in range(0, len(hashes), 400):
                        chunk = hashes[start:start + 400]
                        marks = ",".join("?" for _ in chunk)
                        # Split input vs assistant into separate indexed queries (zero MULTI-INDEX OR,
                        # zero full assistant scan, zero USE TEMP B-TREE FOR GROUP BY).
                        in_rows = self.runtime.read_all(
                            f"""SELECT turn_id, observation_id, observed_at
                                FROM conversation_native_observations
                                WHERE kind = 'input'
                                  AND context_hash IN ({marks})
                                  AND delivery_state = 'input_observed'
                                  AND observed_at >= ? AND observed_at <= ?""",
                            (*chunk, cutoff, now_stamp),
                        )
                        for r in in_rows:
                            _record_turn_row(r["turn_id"], r["observation_id"], r["observed_at"])
                        out_rows = self.runtime.read_all(
                            f"""SELECT turn_id, observation_id, observed_at
                                FROM conversation_native_observations
                                WHERE kind = 'assistant'
                                  AND context_hash IN ({marks})
                                  AND observed_at >= ? AND observed_at <= ?
                                  AND delivery_state IN ('output_observed', 'send_returned')""",
                            (*chunk, cutoff, now_stamp),
                        )
                        for r in out_rows:
                            _record_turn_row(r["turn_id"], r["observation_id"], r["observed_at"])

                if has_unhashed_context_rows(self.runtime, "conversation_native_observations"):
                    target_owner = (scope.installation_id, scope.bot_id, role_subject_id)
                    for hash_pred in ("context_hash = ''", "context_hash IS NULL"):
                        for kind_val, deliv_sql in (
                            ("input", "delivery_state = 'input_observed'"),
                            ("assistant", "delivery_state IN ('output_observed', 'send_returned')"),
                        ):
                            leg_rows = self.runtime.read_all(
                                f"""SELECT turn_id, observation_id, observed_at, scope_kind, role_binding_key
                                    FROM conversation_native_observations
                                    WHERE kind = ? AND {hash_pred}
                                      AND observed_at >= ? AND observed_at <= ?
                                      AND {deliv_sql}""",
                                (kind_val, cutoff, now_stamp),
                            )
                            for r in leg_rows:
                                if r["scope_kind"] != "group" or not r["role_binding_key"]:
                                    continue
                                try:
                                    rb = json.loads(r["role_binding_key"])
                                    rb_scope = rb.get("scope") or {}
                                    rb_role = rb.get("role") or {}
                                    if (
                                        rb_scope.get("installation_id"),
                                        rb_scope.get("bot_id"),
                                        rb_role.get("subject_id"),
                                    ) != target_owner:
                                        continue
                                except (TypeError, ValueError, AttributeError):
                                    continue
                                _record_turn_row(r["turn_id"], r["observation_id"], r["observed_at"])

                timestamps.extend(turn_latest.values())
        except Exception:
            pass
        timestamps.sort()
        return timestamps

    def _group_interaction_count(self, context, *, cutoff, now_stamp) -> int:
        """Count bounded group-chat interactions involving this role in the past 24h."""
        return len(self._group_interaction_timestamps(context, cutoff=cutoff, now_stamp=now_stamp))

    def _native_private_inbound_observations(self, context, *, cutoff, until) -> list[dict]:
        """Fetch private native input (turn_id, observed_at) via covering context_hash indexes."""
        from companion_v2.storage.native_dedup import has_unhashed_context_rows, matching_context_hashes
        from companion_v2.storage.runtime import table_exists

        if not table_exists(self.runtime, "conversation_native_observations"):
            return []
        scope = context.scope
        role_subject_id = context.role_binding.role.subject_id
        collected: list[dict] = []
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
                        f"""SELECT turn_id, observed_at FROM conversation_native_observations
                            WHERE kind = 'input'
                              AND context_hash IN ({marks})
                              AND observed_at >= ? AND observed_at <= ?
                              AND delivery_state = 'input_observed'""",
                        (*chunk, cutoff, until),
                    )
                    for row in rows:
                        collected.append({"turn_id": row["turn_id"] or "", "at": row["observed_at"]})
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
                            f"""SELECT turn_id, observed_at FROM conversation_native_observations
                               WHERE kind = 'input' AND {hash_predicate}
                                 AND observed_at >= ? AND observed_at <= ?
                                 AND delivery_state = 'input_observed'"""
                            + legacy_filters,
                            legacy_params,
                        )
                        for row in rows:
                            collected.append({"turn_id": row["turn_id"] or "", "at": row["observed_at"]})
                except Exception:
                    rows = self.runtime.read_all(
                        """SELECT turn_id, observed_at FROM conversation_native_observations
                           WHERE kind = 'input' AND delivery_state = 'input_observed'
                             AND observed_at >= ? AND observed_at <= ?
                             AND json_extract(context_json, '$.role_binding.scope.kind') = 'private'
                             AND json_extract(context_json, '$.role_binding.scope.installation_id') = ?
                             AND json_extract(context_json, '$.role_binding.scope.bot_id') = ?
                             AND json_extract(context_json, '$.role_binding.role.subject_id') = ?""",
                        legacy_params,
                    )
                    for row in rows:
                        collected.append({"turn_id": row["turn_id"] or "", "at": row["observed_at"]})
        except Exception:
            return collected
        return collected

    def _native_private_inbound_count(self, context, *, cutoff, until):
        """Count private native inputs (burst-folded when homeostasis is enabled, raw when paused)."""
        cfg = self._homeostasis_config(context)
        obs = self._native_private_inbound_observations(context, cutoff=cutoff, until=until)
        if not cfg.enabled:
            return len(obs)
        return len(fold_private_bubble_turns(obs, burst_window_seconds=cfg.chat_burst_window_seconds))

    def _has_recent_private_inbound(self, context, *, cutoff: str, until: str) -> bool:
        """Fast covering-index existence check for recent private inbound messages."""
        scope = context.scope
        role_subject_id = context.role_binding.role.subject_id
        try:
            if self.runtime.read_one(
                """SELECT 1 FROM conversation_inputs i
                   JOIN conversation_batches b ON b.batch_id = i.batch_id
                   WHERE b.created_at >= ? AND b.created_at <= ? AND i.withdrawn = 0
                     AND json_extract(b.context_json, '$.role_binding.scope.kind') = 'private'
                     AND json_extract(b.context_json, '$.role_binding.scope.installation_id') = ?
                     AND json_extract(b.context_json, '$.role_binding.scope.bot_id') = ?
                     AND json_extract(b.context_json, '$.role_binding.role.subject_id') = ?
                   LIMIT 1""",
                (cutoff, until, scope.installation_id, scope.bot_id, role_subject_id),
            ) is not None:
                return True
        except Exception:
            pass
        try:
            from companion_v2.storage.native_dedup import has_unhashed_context_rows, matching_context_hashes
            from companion_v2.storage.runtime import table_exists

            if not table_exists(self.runtime, "conversation_native_observations"):
                return False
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
                    chunk = hashes[start:start + 400]
                    marks = ",".join("?" for _ in chunk)
                    if self.runtime.read_one(
                        f"""SELECT 1 FROM conversation_native_observations
                            WHERE kind = 'input'
                              AND context_hash IN ({marks})
                              AND observed_at >= ? AND observed_at <= ?
                              AND delivery_state = 'input_observed'
                            LIMIT 1""",
                        (*chunk, cutoff, until),
                    ) is not None:
                        return True
            if has_unhashed_context_rows(self.runtime, "conversation_native_observations", kind="input"):
                if self.runtime.read_one(
                    """SELECT 1 FROM conversation_native_observations
                       WHERE kind = 'input' AND (context_hash = '' OR context_hash IS NULL)
                         AND observed_at >= ? AND observed_at <= ?
                         AND delivery_state = 'input_observed'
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
                             '$.role.subject_id') = ?
                       LIMIT 1""",
                    (cutoff, until, scope.installation_id, scope.bot_id, role_subject_id),
                ) is not None:
                    return True
        except Exception:
            return False
        return False

    def private_turn_in_flight(self, context, *, now=None) -> bool:
        """True when a private reply turn for this role is actively in flight (group chats ignored)."""
        if getattr(getattr(context, "scope", None), "kind", None) is not ScopeKind.PRIVATE:
            return False
        at = normalize_utc(now or self.tasks.now(), field="active chat observation")
        try:
            from companion_v2.conversation import native_turns

            if native_turns.foreground_busy(self.runtime, context, at=at, role_wide=False):
                return True
            if native_turns.has_open_private_turn_for_role(self.runtime, context, at=at):
                return True
        except Exception:
            pass
        try:
            scope = context.scope
            role_subject_id = context.role_binding.role.subject_id
            if self.runtime.read_one(
                """SELECT 1 FROM conversation_flows f
                   JOIN conversation_batches b USING(batch_id)
                   WHERE f.state IN ('collecting', 'generating', 'delivering')
                     AND f.deadline_at > ?
                     AND json_extract(b.context_json, '$.role_binding.scope.kind') = 'private'
                     AND json_extract(b.context_json, '$.role_binding.scope.installation_id') = ?
                     AND json_extract(b.context_json, '$.role_binding.scope.bot_id') = ?
                     AND json_extract(b.context_json, '$.role_binding.role.subject_id') = ?
                   LIMIT 1""",
                (stamp(at), scope.installation_id, scope.bot_id, role_subject_id),
            ) is not None:
                return True
        except Exception:
            pass
        return False

    def private_chat_recently_active(
        self,
        context,
        *,
        now=None,
        quiet_minutes: int = ACTIVE_CHAT_SLEEP_QUIET_MINUTES,
    ) -> bool:
        """True when a private chat turn for this role is in flight or ended within ``quiet_minutes``."""
        if getattr(getattr(context, "scope", None), "kind", None) is not ScopeKind.PRIVATE:
            return False
        at = normalize_utc(now or self.tasks.now(), field="active chat observation")
        if self.private_turn_in_flight(context, now=at):
            return True
        quiet = max(0, int(quiet_minutes))
        if quiet <= 0:
            return False
        cutoff_at = at - timedelta(minutes=quiet)
        try:
            from companion_v2.conversation import native_turns

            if native_turns.has_recent_private_turn_for_role(
                self.runtime, context, cutoff_at=cutoff_at, now_at=at
            ):
                return True
        except Exception:
            pass
        try:
            if self._has_recent_private_inbound(context, cutoff=stamp(cutoff_at), until=stamp(at)):
                return True
        except Exception:
            pass
        return False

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
        profile = sleep_profile(
            episodes,
            workload_score=self.workload(context, now=now),
            now=now,
            sleep_enabled=enabled,
        )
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
        quality_min, quality_max = sleep_quality_range(
            receipt.workload_score,
            debt,
            interruptions,
            early_interruptions,
            activity_engagement=receipt.activity_engagement,
            allostatic_strain=receipt.allostatic_strain,
        )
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
        low, high = sleep_quality_range(
            receipt.workload_score,
            debt,
            receipt.interruptions,
            receipt.early_interruptions,
            activity_engagement=receipt.activity_engagement,
            allostatic_strain=receipt.allostatic_strain,
        )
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
                        cleared.workload_score,
                        debt,
                        cleared.interruptions,
                        cleared.early_interruptions,
                        activity_engagement=cleared.activity_engagement,
                        allostatic_strain=cleared.allostatic_strain,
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
                    if self.private_turn_in_flight(context, now=at):
                        continue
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
                low, high = sleep_quality_range(
                    receipt.workload_score,
                    debt,
                    receipt.interruptions,
                    receipt.early_interruptions,
                    activity_engagement=receipt.activity_engagement,
                    allostatic_strain=receipt.allostatic_strain,
                )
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
