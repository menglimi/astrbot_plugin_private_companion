"""Host lifecycle for independently bound private role routines."""

import asyncio
from contextlib import contextmanager
from datetime import datetime, time, timedelta, timezone
import threading
from types import SimpleNamespace
import weakref
from zoneinfo import ZoneInfo

from companion_v2.execution.models import TaskError, digest, stamp
from companion_v2.foundation.refs import ScopeKind, normalize_utc
from companion_v2.role_work.models import RoleActivityState as State
from .configuration import GROUP
from .runtime import RoleLifeRuntime
from .configuration import values
from .scheduling import next_bedtime, project_sleep_occurrence, sleep_rhythm
from .physiology import actual_sleep_seconds, is_nap_activity, recommended_sleep_minutes
from .timezone_policy import effective_sleep_settings

_NEAR_WAKE_FINISH_SECONDS = 60 * 60
_NAP_NEAR_WAKE_FINISH_SECONDS = 10 * 60
_DEFAULT_WAKE_GRACE_MINUTES = 30
_NOMINAL_WAKE_CUTOFF_GRACE_SECONDS = 30 * 60
_SUSTAINED_WAKE_MIN_INTERRUPTIONS = 2
_SUSTAINED_WAKE_MIN_SLEPT_RATIO = 0.75
_SUSTAINED_WAKE_MIN_WALL_ELAPSED_RATIO = 0.70
_NOMINAL_WAKE_CUTOFF_MIN_SLEPT_RATIO = 0.50
_NAP_NOMINAL_END_MIN_SLEPT_RATIO = 0.25


def _schedule_wake_refresh_in_storage(runtime, context, at: datetime) -> bool:
    """Direct storage fallback when ``StateMaintenance`` is not attached to a host app."""
    if runtime is None or context is None:
        return False
    from companion_v2.role_work.state.maintenance import IDLE_FINGERPRINT_PREFIX
    from companion_v2.role_work.state.ownership import role_schedule_key

    schedule_key = role_schedule_key(context)
    try:
        row = runtime.read_one(
            "SELECT next_at, enabled FROM role_state_schedules WHERE context_key = ?",
            (schedule_key,),
        )
    except Exception:
        return False
    if row is None or not row["enabled"]:
        return False
    due_at = stamp(at)
    with runtime.transaction() as connection:
        moved = connection.execute(
            """UPDATE role_state_schedules SET next_at = ?
               WHERE context_key = ? AND enabled = 1 AND next_at > ?""",
            (due_at, schedule_key, due_at),
        ).rowcount
        connection.execute(
            "DELETE FROM runtime_metadata WHERE key = ?",
            (IDLE_FINGERPRINT_PREFIX + schedule_key,),
        )
    return bool(moved)


def _build_sleep_state_changed_payload(
    activity,
    *,
    source: str,
    action: str,
    now: datetime,
    resting_override: bool,
    sleep_state_override: str,
) -> dict | None:
    if activity is None:
        return None
    try:
        from companion_v2.role_work.state import snapshot_projection as _sp

        builder = getattr(_sp, "build_sleep_state_changed_payload", None)
        if callable(builder):
            return builder(
                activity,
                source=source,
                action=action,
                now=now,
                resting_override=resting_override,
                sleep_state_override=sleep_state_override,
            )
    except Exception:
        pass
    work = getattr(activity, "work", None)
    receipt = getattr(activity, "sleep", None)
    planned_wake = getattr(work, "due_at", None)
    started_at = getattr(activity, "started_at", None)
    ended_at = getattr(activity, "ended_at", None)
    window_id = str(getattr(work, "context_key", "") or "")
    sleep_kind = str(getattr(receipt, "kind", "") or "manual")
    return {
        "kind": "sleep",
        "action": str(action or "sleep.end"),
        "asleep": bool(resting_override),
        "is_sleeping": bool(resting_override),
        "resting": bool(resting_override),
        "sleep_state": str(sleep_state_override or "awake"),
        "sleep_status": str(sleep_state_override or "awake"),
        "sleep_kind": sleep_kind,
        "started_at": started_at.isoformat() if isinstance(started_at, datetime) else "",
        "planned_wake_at": planned_wake.isoformat() if isinstance(planned_wake, datetime) else "",
        "ended_at": ended_at.isoformat() if isinstance(ended_at, datetime) else "",
        "revision": int(getattr(activity, "revision", 0) or 0),
        "updated_at": now.isoformat() if isinstance(now, datetime) else "",
        "role_id": str(getattr(activity, "role_id", "") or ""),
        "context_key": window_id,
        "window_id": window_id,
        "scope": "private",
        "scope_kind": "private",
        "source": str(source or ""),
    }


def _emit_wakeup_cep_event(
    app,
    runtime,
    activity,
    *,
    now: datetime,
    source: str,
    action: str,
    sleep_state_override: str,
    skip_runtime_emitter: bool = False,
) -> None:
    payload = _build_sleep_state_changed_payload(
        activity,
        source=source,
        action=action,
        now=now,
        resting_override=False,
        sleep_state_override=sleep_state_override,
    )
    if payload is None:
        return
    app_emitter = getattr(app, "emit_extension_event", None) if app is not None else None
    runtime_emitter = getattr(runtime, "emit_extension_event", None) if runtime is not None else None
    emitters = []
    if callable(app_emitter):
        emitters.append(app_emitter)
    if callable(runtime_emitter) and not skip_runtime_emitter and runtime_emitter is not app_emitter:
        emitters.append(runtime_emitter)
    for emitter in emitters:
        try:
            emitter("role.state_changed", payload)
        except Exception:
            pass


def _should_finish_sleep_on_wakeup(activity, now: datetime, *, explicit_awake: bool) -> bool:
    if explicit_awake:
        return True
    receipt = getattr(activity, "sleep", None)
    slept_seconds = actual_sleep_seconds(activity, now)
    work = getattr(activity, "work", None)
    due_at = getattr(work, "due_at", None)
    if receipt is not None:
        target_minutes = receipt.target_minutes
    elif due_at is not None:
        target_minutes = max(1, round((due_at - activity.started_at).total_seconds() / 60))
    else:
        target_minutes = 480
    target_seconds = max(60, int(target_minutes) * 60)
    remaining_seconds = (due_at - now).total_seconds() if due_at is not None else None
    nap = is_nap_activity(activity)
    started_at = getattr(activity, "started_at", None)
    wall_elapsed_seconds = (
        (now - started_at).total_seconds() if isinstance(started_at, datetime) else None
    )
    interruptions = int(getattr(receipt, "interruptions", 0) or 0) if receipt is not None else 0
    if slept_seconds >= target_seconds:
        return True
    if not nap:
        if slept_seconds >= int(target_seconds * 0.85):
            return True
        if remaining_seconds is not None and remaining_seconds <= _NEAR_WAKE_FINISH_SECONDS:
            return True
        # Break Zeno's-paradox morning limbo: pause extensions shift work.due_at
        # forward every 30m grace cycle, which otherwise traps an actively chatting
        # morning role in repeated sleep-resume -> sleep-interrupt loops.
        if (
            wall_elapsed_seconds is not None
            and wall_elapsed_seconds >= target_seconds + _NOMINAL_WAKE_CUTOFF_GRACE_SECONDS
            and slept_seconds >= int(target_seconds * _NOMINAL_WAKE_CUTOFF_MIN_SLEPT_RATIO)
        ):
            return True
        if (
            interruptions >= _SUSTAINED_WAKE_MIN_INTERRUPTIONS
            and slept_seconds >= int(target_seconds * _SUSTAINED_WAKE_MIN_SLEPT_RATIO)
            and wall_elapsed_seconds is not None
            and wall_elapsed_seconds >= int(target_seconds * _SUSTAINED_WAKE_MIN_WALL_ELAPSED_RATIO)
        ):
            return True
        return False
    if slept_seconds >= int(target_seconds * 0.80):
        return True
    if remaining_seconds is not None and remaining_seconds <= _NAP_NEAR_WAKE_FINISH_SECONDS:
        return True
    if interruptions >= _SUSTAINED_WAKE_MIN_INTERRUPTIONS:
        return True
    if (
        wall_elapsed_seconds is not None
        and wall_elapsed_seconds >= target_seconds
        and slept_seconds >= int(target_seconds * _NAP_NOMINAL_END_MIN_SLEPT_RATIO)
    ):
        return True
    return False


def coordinate_active_reply_wakeup(
    runtime_or_app,
    context,
    now: datetime | None = None,
    *,
    explicit_awake: bool = False,
    reason: str = "active_reply",
    grace_minutes: int | None = None,
) -> dict:
    """Single source of truth for waking an active sleep receipt on any real reply.

    Atomically transitions the canonical ``role_activities(kind='sleep')`` record
    to ``COMPLETED`` (when slept enough, within 60m of ``planned_wake_at``, or
    ``explicit_awake=True``) or ``PAUSED`` (brief mid-night interruption with
    ``wake_until``), then triggers the three linked side effects:
    1. Emit CEP ``role.state_changed(kind='sleep')`` to cottage & map;
    2. Call ``state_maintenance.schedule_wake_refresh`` to cancel any overnight
       freeze and clear ``idle_fingerprint``;
    3. Reconcile morning schedule if completed and notify the host loop.
    """
    noop = {
        "transitioned": False,
        "state": None,
        "action": "noop",
        "activity_id": None,
        "revision": None,
        "wake_refresh_scheduled": False,
    }
    if runtime_or_app is None or context is None:
        return noop
    # Group-chat replies and repeats share the role but must never interrupt,
    # pause, or early-complete a private night sleep.
    if getattr(getattr(context, "scope", None), "kind", None) is not ScopeKind.PRIVATE:
        return noop

    coordinator = None
    app = None
    runtime = None
    if isinstance(runtime_or_app, RoleLifeCoordinator):
        coordinator = runtime_or_app
        app = coordinator.app
        runtime = getattr(app, "runtime", None)
    elif hasattr(runtime_or_app, "role_state") and hasattr(runtime_or_app, "runtime"):
        app = runtime_or_app
        runtime = app.runtime
        coordinator = getattr(app, "life_runtime", None)
    else:
        runtime = runtime_or_app
        ref = getattr(runtime, "_life_coordinator_ref", None)
        if callable(ref):
            coordinator = ref()
            if coordinator is not None:
                app = getattr(coordinator, "app", None)
                if getattr(app, "runtime", None) is not runtime:
                    app = None
                    coordinator = None

    if runtime is None:
        return noop

    if now is not None:
        utc_now = normalize_utc(now, field="active reply wakeup time")
    elif app is not None and callable(getattr(app, "now", None)):
        utc_now = normalize_utc(app.now(), field="active reply wakeup time")
    else:
        utc_now = datetime.now(timezone.utc)

    body_clock = getattr(getattr(app, "role_state", None), "body_clock", None) if app is not None else None
    if body_clock is None:
        from companion_v2.role_work.ledger import PersistentRoleLifeLedger
        from .body_clock import RoleBodyClock

        body_clock = RoleBodyClock(
            SimpleNamespace(runtime=runtime, now=lambda: utc_now),
            PersistentRoleLifeLedger(runtime, now=lambda: utc_now),
        )

    active_sleeps = body_clock.active(context, "sleep")
    is_paused_sleep = False
    if active_sleeps:
        activity = active_sleeps[0]
    else:
        if getattr(getattr(context, "scope", None), "kind", None) is not ScopeKind.PRIVATE:
            return noop
        paused_sleeps = tuple(
            item for item in body_clock.pending_sleep(context)
            if item.state is State.PAUSED
        )
        if not paused_sleeps:
            return noop
        activity = paused_sleeps[0]
        is_paused_sleep = True

    should_finish = _should_finish_sleep_on_wakeup(activity, utc_now, explicit_awake=explicit_awake)
    if should_finish:
        op_id = "reply-wake-" + digest([activity.activity_id, activity.revision, stamp(utc_now), reason])
        checkpoint = (
            "主动回复确认清醒，本次睡眠已自然结束"
            if explicit_awake
            else "临近醒来或已睡足后被消息唤醒，本次睡眠已自然结束"
        )
        changed = body_clock.finish(
            context,
            activity,
            operation_id=op_id,
            observed_at=utc_now,
            checkpoint=checkpoint,
            state=State.COMPLETED,
        )
        new_sleep_state = "awake"
        cep_action = "sleep.wake"
        _emit_wakeup_cep_event(
            app,
            runtime,
            changed,
            now=utc_now,
            source="role_life.active_reply_wakeup",
            action=cep_action,
            sleep_state_override=new_sleep_state,
            skip_runtime_emitter=False,
        )
        if app is not None and getattr(changed, "started_at", None) is not None:
            from companion_v2.agenda.wake_reconciliation import reconcile_schedule_after_wake

            target_ctx = context
            if getattr(getattr(context, "scope", None), "kind", None) is not ScopeKind.PRIVATE and coordinator is not None:
                for routine in tuple(getattr(coordinator, "routines", {}).values()):
                    r_ctx = getattr(routine, "context", None)
                    if r_ctx is not None and r_ctx.key == getattr(getattr(changed, "work", None), "context_key", ""):
                        target_ctx = r_ctx
                        break
            if getattr(getattr(target_ctx, "scope", None), "kind", None) is ScopeKind.PRIVATE:
                try:
                    reconcile_schedule_after_wake(
                        app,
                        target_ctx,
                        sleep_started_at=changed.started_at,
                        actual_wake_at=utc_now,
                    )
                except Exception:
                    pass
    elif is_paused_sleep:
        effective_grace = grace_minutes
        if effective_grace is None:
            from . import rest_gate

            try:
                effective_grace = rest_gate.read_settings(runtime, context).rest_reply_awake_grace_minutes
            except Exception:
                effective_grace = _DEFAULT_WAKE_GRACE_MINUTES
        changed = body_clock.extend_pause_if_active_chat(
            context,
            utc_now,
            max(1, int(effective_grace or _DEFAULT_WAKE_GRACE_MINUTES)),
        )
        if changed is None:
            return noop
        notify = getattr(app, "notify", None) if app is not None else None
        if callable(notify):
            try:
                notify()
            except Exception:
                pass
        return {
            "transitioned": True,
            "state": "interrupted",
            "action": "sleep.pause_extended",
            "activity_id": changed.activity_id,
            "revision": changed.revision,
            "wake_until": (
                stamp(changed.sleep.wake_until)
                if getattr(changed, "sleep", None) is not None and changed.sleep.wake_until is not None
                else None
            ),
            "wake_refresh_scheduled": False,
        }
    else:
        effective_grace = grace_minutes
        if effective_grace is None:
            from . import rest_gate

            try:
                effective_grace = rest_gate.read_settings(runtime, context).rest_reply_awake_grace_minutes
            except Exception:
                effective_grace = _DEFAULT_WAKE_GRACE_MINUTES
        changed = body_clock.interrupt(
            context,
            activity.activity_id,
            observed_at=utc_now,
            grace_minutes=max(1, int(effective_grace or _DEFAULT_WAKE_GRACE_MINUTES)),
        )
        if changed is None:
            return noop
        new_sleep_state = "interrupted"
        cep_action = "sleep.interrupted"
        # body_clock.interrupt already emits on runtime.emit_extension_event; forward to
        # app.emit_extension_event if distinct so both app-level and runtime-level listeners receive it.
        _emit_wakeup_cep_event(
            app,
            runtime,
            changed,
            now=utc_now,
            source="role_life.active_reply_wakeup",
            action=cep_action,
            sleep_state_override=new_sleep_state,
            skip_runtime_emitter=True,
        )

    sm = getattr(app, "state_maintenance", None) if app is not None else None
    if sm is not None and hasattr(sm, "schedule_wake_refresh"):
        try:
            wake_refresh = bool(sm.schedule_wake_refresh(context, utc_now))
        except Exception:
            wake_refresh = False
    else:
        wake_refresh = _schedule_wake_refresh_in_storage(runtime, context, utc_now)

    notify = getattr(app, "notify", None) if app is not None else None
    if callable(notify):
        try:
            notify()
        except Exception:
            pass

    return {
        "transitioned": True,
        "state": new_sleep_state,
        "action": cep_action,
        "activity_id": changed.activity_id,
        "revision": changed.revision,
        "wake_refresh_scheduled": wake_refresh,
    }


class RoleLifeCoordinator:
    def __init__(self, app):
        self.app = app
        self.routines = {}
        self._generation = None
        self._closed = False
        self._tick_local = threading.local()
        runtime = getattr(app, "runtime", None)
        if runtime is not None:
            try:
                setattr(runtime, "_life_coordinator_ref", weakref.ref(self))
            except Exception:
                pass

    def notify_active_reply_wakeup(
        self,
        context,
        now: datetime | None = None,
        *,
        explicit_awake: bool = False,
        reason: str = "active_reply",
        grace_minutes: int | None = None,
    ) -> dict:
        """Atomically reconcile an active sleep episode when any channel sends a real reply."""
        return coordinate_active_reply_wakeup(
            self,
            context,
            now,
            explicit_awake=explicit_awake,
            reason=reason,
            grace_minutes=grace_minutes,
        )

    def for_context(self, context):
        if context.scope.kind is not ScopeKind.PRIVATE:
            raise TaskError("life_scope_invalid", "private routines require a private context")
        if context.key not in self.routines:
            self.routines[context.key] = RoleLifeRuntime(self.app, context=context)
        return self.routines[context.key]

    @staticmethod
    def route(context):
        s = context.scope
        return (s.installation_id, s.platform, s.bot_id, s.account_id, s.native_scope_id)

    def _can_reuse_binding(self, routine, context, role_instruction):
        if (routine._retired or routine._closed or routine.instruction != role_instruction
                or self.route(routine.context) != self.route(context)
                or routine.context.role_binding.role != context.role_binding.role):
            return False
        binding = self.app.tasks.identity.resolve_role(routine.context.scope, observed_at=self.app.now())
        return binding.is_success and binding.unwrap() == routine.context.role_binding

    def bind(self, context, role_instruction, *, guard=None):
        if self._closed:
            raise TaskError("life_closed", "routine coordinator is closed")
        routine = self.routines.get(context.key)
        if (routine is not None and routine.context.key != context.key
                and not self._can_reuse_binding(routine, context, role_instruction)):
            del self.routines[context.key]
            routine = None
        if routine is None:
            # The Dashboard and native intake can name the same private route
            # with different conversation IDs. Reuse a binding while its authority is current.
            for candidate in self.routines.values():
                if self._can_reuse_binding(candidate, context, role_instruction):
                    routine = candidate
                    self.routines[context.key] = candidate
                    break
        if routine is None:
            routine = self.for_context(context)
        routine.bind(context, role_instruction, guard=guard)
        for other in tuple(self.routines.values()):
            if other is not routine and other.instruction is not None and self.route(other.context) == self.route(context):
                other.retire()
        return routine

    async def rebind(self, context, role_instruction, *, guard=None):
        """Refresh edited native persona text after its old workers finish."""
        routine = self.routines.get(context.key)
        if routine is not None and routine.instruction not in (None, role_instruction):
            routine.retire()
            await routine.close()
            if routine._workers:
                await asyncio.gather(*tuple(routine._workers.values()), return_exceptions=True)
                await routine.close()
            if self.routines.get(context.key) is routine:
                del self.routines[context.key]
        return self.bind(context, role_instruction, guard=guard)

    def consumer_generation(self):
        if self._generation is None:
            row = self.app.configuration.store.read_one("SELECT generation FROM configuration_consumers WHERE consumer_id = ?", (GROUP,))
            self._generation = self.app.configuration.start_consumer(GROUP,
                expected_generation=row["generation"] if row else 0)
        return self._generation

    async def scheduled_diary(self, schedule, day):
        routine = self.routines.get(schedule.context.key)
        if routine is not None and schedule.schedule_id == routine.schedule_id:
            if schedule.role_instruction != routine.instruction:
                raise TaskError("life_binding_changed", "daily writing retains its original persona")
            return await routine.diary(local_date=day)
        return await self.app.journal_triggers.daily(schedule.context, schedule.event, local_date=day,
            timezone=schedule.timezone, role_instruction=schedule.role_instruction)

    @contextmanager
    def election_tick(self):
        """Scope per-owner sleep-executor election & refresh deduplication to one tick."""
        previous = getattr(self._tick_local, "state", None)
        if previous is not None:
            yield previous
            return
        state = {"refreshed": set(), "executors": {}}
        self._tick_local.state = state
        try:
            yield state
        finally:
            self._tick_local.state = None

    def refresh_once_in_tick(self, routine):
        """Call ``routine.refresh()`` at most once per active election tick."""
        state = getattr(self._tick_local, "state", None)
        if state is None:
            routine.refresh()
            return
        key = routine.context.key if routine.context is not None else id(routine)
        if key not in state["refreshed"]:
            state["refreshed"].add(key)
            routine.refresh()

    def advance(self):
        if self._closed:
            return
        with self.election_tick():
            for routine in tuple(dict.fromkeys(self.routines.values())):
                routine.advance()

    def _in_read_snapshot(self):
        configuration = getattr(self.app, "configuration", None)
        for store in (getattr(self.app, "runtime", None), getattr(configuration, "store", None)):
            current = getattr(store, "current_read_snapshot", None)
            diagnostic = current() if callable(current) else None
            if diagnostic is not None and not diagnostic.get("writer_owned"):
                return True
        return False

    def _select_sleep_executor(self, routine, *, refresh, now=None):
        state = getattr(self._tick_local, "state", None)
        cache_key = (routine.owner, bool(refresh))
        if state is not None and now is None and cache_key in state["executors"]:
            return state["executors"][cache_key]
        eligible = []
        for candidate in tuple(dict.fromkeys(self.routines.values())):
            if candidate.owner != routine.owner or candidate._closed or candidate._retired or candidate.instruction is None:
                continue
            try:
                if refresh:
                    self.refresh_once_in_tick(candidate)
                    if candidate.settings and candidate.settings["enabled"] and candidate.settings["sleep_enabled"]:
                        candidate.authorize()
                        eligible.append((candidate, candidate._next_sleep))
                else:
                    projection = candidate.sleep_projection(now=now)
                    if projection is not None:
                        _, next_sleep = projection
                        eligible.append((candidate, next_sleep))
            except (TaskError, ValueError, KeyError):
                continue
        selected = min(eligible, key=lambda item: item[0].context.key) if eligible else (None, None)
        if state is not None and now is None:
            state["executors"][cache_key] = selected
        return selected

    def owns_sleep_schedule(self, routine):
        return self.sleep_executor(routine) is routine

    def sleep_executor(self, routine):
        executor, _ = self._select_sleep_executor(routine, refresh=not self._in_read_snapshot())
        return executor

    def sleep_schedule_status(self, routine, config, *, body_sleep=None, now=None):
        settings, policy = effective_sleep_settings(
            self.app.runtime, routine.context, values(config), life_snapshot=config)
        now = now or self.app.now()
        executor, next_at = (
            self._select_sleep_executor(routine, refresh=False, now=now)
            if settings["sleep_enabled"]
            else (None, None)
        )
        if settings["sleep_enabled"] and next_at is None:
            _, next_at = project_sleep_occurrence(
                self.app.role_state.body_clock, routine.context, routine.owner, settings, now
            )
        active_sleep = (
            body_sleep
            if body_sleep is not None
            else self.app.role_state.body_clock.read(
                routine.context, now=now, sleep_enabled=settings["sleep_enabled"]
            )
        )
        if active_sleep is not None and "sleep_debt_minutes" in active_sleep and "workload_score" in active_sleep:
            profile = {
                "sleep_pressure": active_sleep["sleep_pressure"],
                "sleep_debt_minutes": active_sleep["sleep_debt_minutes"],
                "workload_score": active_sleep["workload_score"],
                "awake_minutes": active_sleep["awake_minutes"],
                "has_sleep_history": active_sleep["has_sleep_history"],
            }
        else:
            profile = self.app.role_state.body_clock.profile(
                routine.context, now=now, sleep_enabled=settings["sleep_enabled"]
            )
        if settings.get("homeostasis_enabled", True):
            hom = self.app.role_state.body_clock.homeostasis(routine.context, now=now)
            profile = {
                **profile,
                "activity_engagement": hom.activity_engagement,
                "allostatic_strain": hom.allostatic_strain,
                "engagement_sleep_bonus": hom.engagement_sleep_bonus,
                "energy_attractor": hom.energy_attractor,
                "mood_tide": hom.mood_tide,
                "afternoon_dip": hom.afternoon_dip,
                **({"borbely_sleep_pressure": hom.borbely_sleep_pressure} if hom.borbely_sleep_pressure is not None else {}),
                "recovery_breakdown": dict(hom.recovery_breakdown),
            }
        planned_minutes = recommended_sleep_minutes(settings["sleep_minutes"],
            profile["sleep_debt_minutes"], profile["workload_score"])
        next_wake = next_at + timedelta(minutes=planned_minutes) if next_at else None
        rhythm = sleep_rhythm(now, next_at if settings["sleep_enabled"] else None, active_sleep, settings=settings)
        return {"shared": True, "owner": {"installation_id": routine.context.scope.installation_id,
                    "bot_id": routine.context.scope.bot_id, "role_id": routine.context.role_binding.role.subject_id},
            "enabled": settings["sleep_enabled"], "time": settings["sleep_time"],
            "timezone": settings["sleep_timezone"], "timezone_mode": policy.effective_mode,
            "effective_role_timezone": policy.effective_role_timezone,
            "user_timezone": policy.user_timezone, "is_cross_timezone": policy.is_cross_timezone,
            "duration_minutes": settings["sleep_minutes"],
            "variation_minutes": settings["sleep_variation_minutes"],
            "window_minutes": settings["sleep_window_minutes"],
            "recommended_duration_minutes": planned_minutes, "physiology": profile,
            "executor_is_current": executor is routine,
            "executor_state": "available" if executor is not None else "no_authorized_window" if settings["sleep_enabled"] else "disabled",
            "executor_window": self._window_descriptor(executor),
            "next_sleep_at": next_at.isoformat() if next_at else None,
            "next_wake_at": next_wake.isoformat() if next_wake else None,
            "sleep_window_closes_at": (next_at + timedelta(minutes=settings["sleep_window_minutes"])).isoformat()
                if next_at else None,
            "rhythm": rhythm, "sleep_state": active_sleep["state"] if active_sleep else None,
            "active_wake_at": (active_sleep["planned_wake_at"] if active_sleep and active_sleep["state"] == "sleeping"
                                else None),
            "pause_wake_until": (active_sleep["wake_until"] if active_sleep and active_sleep["state"] == "interrupted"
                                 else None)}

    @staticmethod
    def _window_descriptor(routine):
        if routine is None:
            return None
        scope = routine.context.scope
        account = scope.account_id or "未知账号"
        return {"platform": scope.platform, "account_id": scope.account_id,
                "native_scope_id": scope.native_scope_id, "session_id": scope.session_id,
                "label": f"{scope.platform} · 账号 {account} · 会话 {scope.native_scope_id}"}

    def cancel_activity(self, identifier):
        wake_prefix = "wake:" + identifier + ":"
        for routine in tuple(self.routines.values()):
            for key, worker in tuple(routine._workers.items()):
                if key in (identifier, "wake:" + identifier) or key.startswith(wake_prefix):
                    worker.cancel()

    @property
    def active_handles(self):
        return tuple(handle for routine in self.routines.values() for handle in routine.active_handles)

    def cancel_running(self):
        for routine in tuple(self.routines.values()):
            routine.cancel_running()

    async def close(self):
        self._closed = True
        self.cancel_running()
        await asyncio.gather(*(routine.close() for routine in tuple(self.routines.values())))
