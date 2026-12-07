"""Activity-gated staleness watchdog for role state maintenance.

This module provides the second layer of self-healing on top of driver-level
supervision: it tracks genuine chat activity per role and only intervenes when
all liveness invariants prove that state maintenance has stalled despite real
conversation traffic. Quiet periods (such as overnight silence with zero chat
inputs) never trigger recovery and consume zero model tokens.
"""

from __future__ import annotations

import asyncio
from collections import deque
from datetime import datetime, timedelta
import logging
import time

from companion_v2.execution.models import TaskError, stamp
from companion_v2.foundation.worker_reaping import is_supervisor_fencing_error

from .ownership import role_schedule_key


logger = logging.getLogger(__name__)

STATE_WATCHDOG_COOLDOWN_SECONDS = 900
STATE_WATCHDOG_MIN_STALE_MINUTES = 45
STATE_WATCHDOG_DEBOUNCE_SECONDS = 240
STATE_WATCHDOG_STALE_WORKER_SECONDS = 210
STATE_WATCHDOG_STALE_TURN_SECONDS = 900
STATE_WATCHDOG_STATS_WINDOW_SECONDS = 86400
_MAX_TRACKED_CHAT_EVENTS = 256
_MAX_RECOVERY_HISTORY = 64


def _parse_timestamp(raw, *, default_tz=None) -> datetime | None:
    if not isinstance(raw, str) or not raw:
        return None
    text = raw.strip()
    if text.endswith(("Z", "z")):
        text = text[:-1] + "+00:00"
    try:
        moment = datetime.fromisoformat(text)
    except ValueError:
        return None
    if moment.tzinfo is None and default_tz is not None:
        moment = moment.replace(tzinfo=default_tz)
    return moment


def _reap_stale_native_turns_for_role(runtime, context, *, at: datetime, max_age_seconds: int) -> int:
    """Reap zombie prepared/running native turns older than ``max_age_seconds`` for this role."""
    from companion_v2.conversation import native_turns

    reaper = getattr(native_turns, "reap_stale_open_turns", None)
    if callable(reaper):
        return int(reaper(runtime, at=at, max_age_seconds=max_age_seconds, context=context) or 0)

    if runtime is None or not native_turns.turns_available(runtime):
        return 0
    cutoff = stamp(at - timedelta(seconds=max_age_seconds))
    open_rows = runtime.read_all(
        """SELECT turn_id, context_key, context_json, role_binding_key, phase_at
           FROM conversation_native_turns
           WHERE generation_state IN ('prepared', 'running')
             AND phase_at <= ?""",
        (cutoff,),
    )
    if not open_rows:
        return 0
    target_owner = native_turns._role_owner_key(context)
    matched = []
    for row in open_rows:
        if target_owner is not None:
            candidate = native_turns._role_owner_from_json(row["role_binding_key"])
            if candidate is None:
                from companion_v2.storage.native_dedup import resolve_context_json
                candidate = native_turns._role_owner_from_json(resolve_context_json(runtime, row["context_json"]))
            if candidate == target_owner:
                matched.append(row)
        elif row["context_key"] == context.key:
            matched.append(row)
    if not matched:
        return 0
    stamped_at = stamp(at)
    reaped_pairs = []
    with runtime.transaction() as connection:
        for row in matched:
            updated = connection.execute(
                """UPDATE conversation_native_turns
                   SET generation_state = 'failed', phase_at = ?
                   WHERE turn_id = ?
                     AND generation_state IN ('prepared', 'running')
                     AND phase_at <= ?""",
                (stamped_at, row["turn_id"], cutoff),
            ).rowcount
            if updated:
                reaped_pairs.append((row["context_key"], row["turn_id"]))
    for ctx_key, turn_id in reaped_pairs:
        native_turns.end_inflight_turn(runtime, ctx_key, turn_id)
    if reaped_pairs:
        logger.warning(
            "[CompanionV2] 状态看门狗已回收超期未闭合原生对话回合 count=%d cutoff=%s",
            len(reaped_pairs),
            cutoff,
        )
    return len(reaped_pairs)


def _consume_worker_exception(done) -> None:
    """Silently retrieve any exception from an orphaned worker to avoid asyncio warnings."""
    try:
        if not done.cancelled():
            done.exception()
    except Exception:
        pass


def _cancel_worker_threadsafe(worker) -> None:
    """Cancel and detach a stuck asyncio task safely from either the owning loop or a worker thread."""
    try:
        current_loop = asyncio.get_running_loop()
    except RuntimeError:
        current_loop = None
    worker_loop = worker.get_loop() if hasattr(worker, "get_loop") else None
    if worker_loop is not None and worker_loop is not current_loop:
        if not worker_loop.is_closed():
            def _cancel_on_loop():
                if worker.done():
                    _consume_worker_exception(worker)
                else:
                    if hasattr(worker, "add_done_callback"):
                        worker.add_done_callback(_consume_worker_exception)
                    worker.cancel()
            try:
                worker_loop.call_soon_threadsafe(_cancel_on_loop)
            except RuntimeError:
                pass
        return
    if worker.done():
        _consume_worker_exception(worker)
    else:
        if hasattr(worker, "add_done_callback"):
            worker.add_done_callback(_consume_worker_exception)
        worker.cancel()


class StateWatchdog:
    """Idempotent liveness watchdog for ``StateMaintenance``."""

    def __init__(self, maintenance, *, monotonic=time.monotonic) -> None:
        self._maintenance = maintenance
        self._monotonic = monotonic
        self._chat_events: dict[str, deque[datetime]] = {}
        self._last_event_ids: dict[str, str] = {}
        self._last_recovered_at: dict[str, datetime] = {}
        self._recovery_history: dict[str, deque[tuple[datetime, str]]] = {}
        self._all_recoveries: deque[tuple[datetime, str]] = deque(maxlen=_MAX_RECOVERY_HISTORY)
        self._observed_worker_started: dict[str, float] = {}

    def note_chat_input(self, context, event_id=None, *, at: datetime | None = None) -> None:
        """Record a real chat input timestamp for this role without touching storage."""
        if context is None:
            return
        if event_id is not None:
            if self._last_event_ids.get(context.key) == event_id:
                return
            self._last_event_ids[context.key] = event_id
        now = at
        if now is None:
            tasks = getattr(self._maintenance, "tasks", None)
            if tasks is None:
                return
            now = tasks.now()
        schedule_key = role_schedule_key(context)
        bucket = self._chat_events.get(schedule_key)
        if bucket is None:
            bucket = deque(maxlen=_MAX_TRACKED_CHAT_EVENTS)
            self._chat_events[schedule_key] = bucket
        bucket.append(now)

    def _stale_worker_seconds(self) -> float:
        from . import maintenance as maintenance_mod
        return float(
            getattr(
                maintenance_mod,
                "STATE_WORKER_TIMEOUT_SECONDS",
                getattr(
                    maintenance_mod,
                    "STATE_WORKER_HARD_TIMEOUT_SECONDS",
                    STATE_WATCHDOG_STALE_WORKER_SECONDS,
                ),
            )
        )

    def _clear_stuck_workers(self, schedule_key: str) -> int:
        sm = self._maintenance
        now_mono = self._monotonic()
        started_map = getattr(sm, "_worker_started_at", None)
        threshold = self._stale_worker_seconds()
        cleared = 0

        # Prune observed timestamps for workers that are no longer active.
        for key in tuple(self._observed_worker_started):
            if key not in sm.workers:
                self._observed_worker_started.pop(key, None)

        for key, worker in tuple(sm.workers.items()):
            sched_ref = sm.worker_schedules.get(key)
            ref_schedule_key = sched_ref[0] if isinstance(sched_ref, tuple) and sched_ref else sched_ref
            if ref_schedule_key is not None and ref_schedule_key != schedule_key:
                continue
            started_at = started_map.get(key) if isinstance(started_map, dict) else None
            if started_at is None:
                started_at = self._observed_worker_started.setdefault(key, now_mono)
            if worker.done() or (now_mono - started_at) >= threshold:
                sm.workers.pop(key, None)
                sm.worker_schedules.pop(key, None)
                if isinstance(started_map, dict):
                    started_map.pop(key, None)
                self._observed_worker_started.pop(key, None)
                _cancel_worker_threadsafe(worker)
                for task_id, job in tuple(sm.pending.items()):
                    if role_schedule_key(job["context"]) == schedule_key:
                        sm.pending.pop(task_id, None)
                        sm._dispatched.discard(task_id)
                cleared += 1
        return cleared

    def _chat_window_since(self, schedule_key: str, last_updated_at: datetime | None):
        events = self._chat_events.get(schedule_key)
        if not events:
            return 0, None, None
        relevant = [ts for ts in events if last_updated_at is None or ts > last_updated_at]
        if not relevant:
            return 0, None, None
        return len(relevant), min(relevant), max(relevant)

    def _record_recovery(self, schedule_key: str, now: datetime, reason: str) -> None:
        self._last_recovered_at[schedule_key] = now
        history = self._recovery_history.get(schedule_key)
        if history is None:
            history = deque(maxlen=_MAX_RECOVERY_HISTORY)
            self._recovery_history[schedule_key] = history
        history.append((now, reason))
        self._all_recoveries.append((now, reason))

    def check(self, now: datetime | None = None) -> tuple[dict[str, object], ...]:
        """Inspect bound roles and idempotently recover stalled state maintenance."""
        sm = self._maintenance
        if sm.closed or getattr(sm, "tasks", None) is None or getattr(sm, "service", None) is None:
            return ()
        current_now = now if now is not None else sm.tasks.now()

        # Track start monotonic timestamps for any currently running workers on every check.
        now_mono = self._monotonic()
        started_map = getattr(sm, "_worker_started_at", None)
        for key in tuple(sm.workers):
            if not (isinstance(started_map, dict) and key in started_map):
                self._observed_worker_started.setdefault(key, now_mono)

        seen_schedules: set[str] = set()
        recovered: list[dict[str, object]] = []

        for context, _instruction, _guard in tuple(sm.bindings.values()):
            schedule_key = role_schedule_key(context)
            if schedule_key in seen_schedules:
                continue
            seen_schedules.add(schedule_key)
            try:
                settings, _token = sm.service.settings(context)
            except TaskError as error:
                if is_supervisor_fencing_error(error):
                    raise
                continue
            except Exception:
                continue
            if not settings.get("enabled"):
                continue
            if sm._sleep_wake_at(context, current_now) is not None:
                continue

            last_recovered = self._last_recovered_at.get(schedule_key)
            if (last_recovered is not None
                    and (current_now - last_recovered).total_seconds() < STATE_WATCHDOG_COOLDOWN_SECONDS):
                continue

            try:
                record = sm.service.records.get(context, "current")
            except TaskError as error:
                if is_supervisor_fencing_error(error):
                    raise
                continue
            except Exception:
                continue

            last_updated_at = (
                _parse_timestamp(record.get("updated_at"), default_tz=current_now.tzinfo)
                if isinstance(record, dict) else None
            )
            inputs_count, first_chat_at, last_chat_at = self._chat_window_since(schedule_key, last_updated_at)
            if inputs_count < 1 or first_chat_at is None or last_chat_at is None:
                continue

            if (current_now - last_chat_at).total_seconds() < STATE_WATCHDOG_DEBOUNCE_SECONDS:
                continue

            maintenance_minutes = int(settings.get("maintenance_minutes") or 30)
            threshold = timedelta(minutes=max(maintenance_minutes * 2, STATE_WATCHDOG_MIN_STALE_MINUTES))
            if (current_now - first_chat_at) < threshold:
                continue
            if last_updated_at is not None and (current_now - last_updated_at) < threshold:
                continue

            # All conditions met -> perform idempotent self-healing.
            cleared_workers = self._clear_stuck_workers(schedule_key)
            reaped_turns = _reap_stale_native_turns_for_role(
                sm.runtime,
                context,
                at=current_now,
                max_age_seconds=STATE_WATCHDOG_STALE_TURN_SECONDS,
            )
            sm._scan_after = None
            sm._preflight_checks.pop(schedule_key, None)
            sm._budget_checks.pop(context.key, None)
            sm._budget_checks.pop(schedule_key, None)
            stamped_now = stamp(current_now)
            with sm.runtime.transaction() as connection:
                connection.execute(
                    """UPDATE role_state_schedules
                       SET next_at = ?
                       WHERE context_key = ? AND enabled = 1 AND next_at > ?""",
                    (stamped_now, schedule_key, stamped_now),
                )
            app = getattr(sm, "app", None)
            driver_revived = False
            if app is not None:
                ensure_driver = getattr(app, "ensure_driver_alive", None)
                if callable(ensure_driver):
                    driver_revived = bool(ensure_driver())
                app.notify()

            if cleared_workers:
                reason = "stale_worker_cancelled"
            elif reaped_turns:
                reason = "stale_native_turn_reaped"
            elif driver_revived:
                reason = "driver_restart"
            else:
                reason = "stale_schedule_nudged"

            self._record_recovery(schedule_key, current_now, reason)
            stale_minutes = (current_now - first_chat_at).total_seconds() / 60.0
            logger.warning(
                "[CompanionV2] 状态看门狗触发自动自愈 schedule=%s reason=%s inputs=%d "
                "stale_minutes=%.1f cleared_workers=%d reaped_turns=%d driver_revived=%s",
                schedule_key[:12],
                reason,
                inputs_count,
                stale_minutes,
                cleared_workers,
                reaped_turns,
                driver_revived,
            )
            recovered.append({
                "schedule_key": schedule_key,
                "reason": reason,
                "inputs_since_refresh": inputs_count,
                "cleared_workers": cleared_workers,
                "reaped_turns": reaped_turns,
                "driver_revived": driver_revived,
                "recovered_at": stamped_now,
            })

        return tuple(recovered)

    def stats(self, context=None, *, now: datetime | None = None) -> dict[str, object]:
        """Read-only 24-hour recovery summary for status APIs and diagnostics."""
        if now is None:
            tasks = getattr(self._maintenance, "tasks", None)
            now = tasks.now() if tasks is not None else None
        entries = (
            self._recovery_history.get(role_schedule_key(context), ())
            if context is not None
            else self._all_recoveries
        )
        if not entries:
            return {"recovered_count": 0, "last_recovered_at": None, "last_reason": None}
        if now is not None:
            cutoff = now - timedelta(seconds=STATE_WATCHDOG_STATS_WINDOW_SECONDS)
            recent = [(ts, reason) for ts, reason in entries if ts >= cutoff]
        else:
            recent = list(entries)
        if not recent:
            return {"recovered_count": 0, "last_recovered_at": None, "last_reason": None}
        last_ts, last_reason = max(recent, key=lambda item: item[0])
        return {
            "recovered_count": len(recent),
            "last_recovered_at": stamp(last_ts),
            "last_reason": last_reason,
        }


def combined_health_stats(app, context=None, *, now: datetime | None = None) -> dict[str, object]:
    """Combine state watchdog and driver supervisor 24h recovery stats into one read-only dict."""
    if now is None and hasattr(app, "now"):
        now = app.now()
    entries: list[tuple[str, str]] = []
    total = 0

    sm = getattr(app, "state_maintenance", None)
    get_watchdog_stats = getattr(sm, "watchdog_stats", None)
    if callable(get_watchdog_stats):
        ws = get_watchdog_stats(context, now=now)
        if isinstance(ws, dict):
            count = int(ws.get("recovered_count") or 0)
            total += count
            if count > 0 and ws.get("last_recovered_at"):
                entries.append((str(ws["last_recovered_at"]), str(ws.get("last_reason") or "stale_schedule_nudged")))

    get_driver_health = getattr(app, "driver_health", None)
    if callable(get_driver_health) and now is not None:
        dh = get_driver_health(now=now)
        if isinstance(dh, dict):
            count = int(dh.get("recovered_count_24h") or 0)
            total += count
            if count > 0 and dh.get("last_recovered_at"):
                entries.append((str(dh["last_recovered_at"]), "driver_restart"))
    else:
        get_driver_stats = getattr(app, "driver_recovery_stats", None)
        if callable(get_driver_stats):
            ds = get_driver_stats(now=now)
            if isinstance(ds, dict):
                count = int(ds.get("recovered_count") or 0)
                total += count
                if count > 0 and ds.get("last_recovered_at"):
                    entries.append((str(ds["last_recovered_at"]), str(ds.get("last_reason") or "driver_restart")))

    if total <= 0 or not entries:
        return {"recovered_count": 0, "last_recovered_at": None, "last_reason": None}
    last_at, last_reason = max(entries, key=lambda item: item[0])
    return {
        "recovered_count": total,
        "last_recovered_at": last_at,
        "last_reason": last_reason,
    }
