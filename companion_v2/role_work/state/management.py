"""Explicit core operations for state, schedules and presentation of one private role."""

from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
from zoneinfo import ZoneInfo

from companion_v2.agenda.models import AgendaError
from companion_v2.agenda.weekly_sync import sync_daily_weekly_schedule
from companion_v2.configuration.models import ConfigurationError
from companion_v2.execution.models import TaskError, digest, require, stamp
from companion_v2.execution.service import outcome
from companion_v2.foundation.refs import OperationRef, ScopeKind, VersionRef
from companion_v2.storage.models import OperationState
from companion_v2.storage.read_cache import cached_dual_read, mutate_table
from companion_v2.storage.repositories import OperationRepository
from companion_v2.delivery.presence_diagnostics import describe_presentation
from companion_v2.role_work.life.management import RoleLifeManagement
from companion_v2.role_work.life.timezone_policy import resolve_role_timezone_policy
from companion_v2.sources.dependencies import validation_batch
from .ownership import role_schedule_key
from .configuration import (DEFAULTS, GROUP, OWNER, PERMISSIONS, role_target_for,
    sync_window_grants, target_for)
from .service import frame_active_sleep_state
from .settings_scope import role_preference
from .watchdog import combined_health_stats


def _project_ui_sleep_display(state, *, at):
    """Derive a gentle UI display projection during active sleep or pre-refresh wake."""
    if not isinstance(state, dict) or state.get("state") in ("unavailable", "disabled"):
        return state
    sleep_exec = state.get("sleep_execution")
    if not isinstance(sleep_exec, dict):
        return state
    framed_state, framed_sleep = frame_active_sleep_state(state, sleep_exec, at=at)
    if not framed_sleep.get("pre_bedtime_state_stale"):
        if framed_sleep is not sleep_exec:
            return {**framed_state, "sleep_execution": framed_sleep}
        return state
    values = dict(framed_state.get("values") or {})
    sleep_kind_state = framed_sleep.get("state")
    projected_mood = None
    projected_busy = None
    projected_sleep = None
    if sleep_kind_state == "sleeping":
        projected_sleep = "睡眠中"
        projected_busy = "休息中 · 暂不打扰"
        projected_mood = "安睡中"
        values["sleep"] = projected_sleep
        values["sleep_level"] = "rest"
        values["busy"] = projected_busy
        values["busy_level"] = "rest"
        values["presence"] = "睡眠中"
        raw_mood = values.get("mood")
        if isinstance(raw_mood, dict):
            values["mood"] = {**raw_mood, "description": projected_mood}
        elif raw_mood is not None or state.get("values", {}).get("mood") is not None:
            values["mood"] = projected_mood
    elif sleep_kind_state in ("awake", "interrupted"):
        projected_sleep = "刚醒来" if sleep_kind_state == "awake" else "刚被吵醒"
        projected_busy = "刚醒来 · 状态刷新中"
        projected_mood = "刚醒来 · 待刷新"
        values["sleep"] = projected_sleep
        values["busy"] = projected_busy
        raw_mood = values.get("mood")
        if isinstance(raw_mood, dict):
            values["mood"] = {**raw_mood, "description": projected_mood}
        elif raw_mood is not None or state.get("values", {}).get("mood") is not None:
            values["mood"] = projected_mood
    return {
        **framed_state,
        "values": values,
        "sleep_execution": framed_sleep,
        "pre_bedtime_state_stale": True,
        "sleep_display_projected": True,
        "sleep_display_projection": {
            "stale": True,
            "state": sleep_kind_state,
            "sleep": projected_sleep,
            "busy": projected_busy,
            "mood": projected_mood,
        },
    }


_WEEKLY_SYNC_TRIGGER_FIELDS = frozenset({
    "calendar_enabled",
    "planning_weekly_schedule",
    "planning_timezone",
    "planning_annual_calendars",
    "schedule_simulation_mode",
})
_STATE_STATUS_TABLES = frozenset({
    "role_state_records",
    "role_state_revisions",
    "role_state_schedules",
    "calendar_records",
    "calendar_revisions",
    "role_activities",
    "role_activity_revisions",
    mutate_table("sources"),
    "source_dependencies",
    "capability_descriptors",
    "capability_installations",
    "capability_role_selections",
    "capability_authorizations",
    "capability_settings",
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
_STATE_STATUS_CACHE_BUCKET_SECONDS = 15


class StateManagement:
    def __init__(self, app, context):
        self.app, self.context = app, context
        self.life = RoleLifeManagement(app, context)

    def token(self, operator, access, identifier, revision):
        basis = ["state-management.v1", operator.subject, operator.binding_id, operator.binding_revision,
                 self.context.key, access.policy_revision, identifier, revision]
        if identifier == "current":
            records = self.app.role_state.records
            try:
                original = records.version(self.context, "current", revision) if revision else None
            except TaskError:
                original = None
            basis.append(digest(original))
        return digest(basis)

    def maintain_token(self, operator, revision):
        """Role-scoped token for manual maintenance triggers, immune to unrelated policy churn."""
        return digest([
            "state-maintain.v1",
            operator.subject,
            operator.binding_id,
            operator.binding_revision,
            self.context.key,
            self.context.role_binding.revision,
            revision,
        ])

    @staticmethod
    def key(value):
        if type(value) is not str or not value.strip() or len(value) > 128:
            raise TaskError("state_command_invalid", "provide a stable operation key")

    @outcome
    def status(self, operator, *, after_id="", limit=30, include_history=False):
        now = self.app.now()
        self.life.authorize(operator)
        try:
            from .configuration import ensure_window_presentation_grants
            ensure_window_presentation_grants(self.app.runtime, self.context, now)
        except Exception:
            pass
        try:
            from .configuration import ensure_role_state_grants
            ensure_role_state_grants(self.app.runtime, self.context, now)
        except Exception:
            pass
        now = self.app.now()
        cache_key = (
            "role_state.status",
            self.context.key,
            operator.subject.subject_id,
            after_id,
            limit,
            include_history,
            self.app.state,
            int(now.timestamp() // _STATE_STATUS_CACHE_BUCKET_SECONDS),
        )

        def _load_status():
            with self.app.runtime.read_snapshot():
                snap_now = self.app.now()
                with validation_batch(self.app.runtime, snap_now):
                    return self._status_in_snapshot(
                        operator, snap_now, after_id=after_id, limit=limit, include_history=include_history,
                    )

        return deepcopy(
            cached_dual_read(
                self.app.runtime,
                cache_key,
                _STATE_STATUS_TABLES,
                _load_status,
                singleflight=True,
            )
        )

    def _status_in_snapshot(self, operator, now, *, after_id, limit, include_history=False):
        access = self.life.authorize(operator)
        role_snapshot = require(self.app.configuration.read(operator, target=role_target_for(self.context),
                                group_id=GROUP, observed_at=now))
        window_snapshot = require(self.app.configuration.read(operator, target=target_for(self.context),
                                  group_id=GROUP, observed_at=now))
        settings = {name: window_snapshot.values[GROUP + "." + name] for name in DEFAULTS}
        effective = {}
        for option, actions in PERMISSIONS.items():
            try:
                if option == "enabled":
                    self.app.role_state.access.check_injection(self.context)
                else:
                    for action in actions:
                        self.app.role_state.access.check(self.context, action)
                effective[option] = {"allowed": bool(settings[option]), "reason": None}
            except TaskError as error:
                effective[option] = {"allowed": False, "reason": error.code}
        try:
            state = self.app.role_state.read(self.context, operator=operator, at=now)
            state = _project_ui_sleep_display(state, at=now)
        except TaskError as error:
            original = self.app.role_state.records.get(self.context, "current")
            state = {"state": "unavailable", "revision": original["revision"] if original else 0, "code": error.code}
        state["view_token"] = self.token(operator, access, "current", state["revision"])
        state["maintain_token"] = self.maintain_token(operator, state["revision"])
        calendar = self.app.calendar.inventory(
            self.context,
            after_id=after_id,
            limit=limit,
            operator=operator,
            active_since=None if include_history else now - timedelta(days=1),
            include_cancelled=False,
            order_by="proposed_first",
        )
        calendar["include_history"] = include_history
        for item in calendar["items"]:
            item["view_token"] = self.token(operator, access, item["id"], item["revision"])
        schedule = self.app.runtime.read_one("SELECT next_at, enabled, result_json FROM role_state_schedules WHERE context_key = ?",
                                             (role_schedule_key(self.context),))
        review_due_at = self.app.state_maintenance.review_status(self.context)["due_at"] if schedule else None
        sleep = self.life.sleep_status(operator, access=access)
        body_sleep = sleep.get("body_sleep") if isinstance(sleep, dict) else None
        review_deferred_by_sleep = False
        if (isinstance(review_due_at, str) and review_due_at
                and isinstance(body_sleep, dict) and body_sleep.get("state") == "sleeping"):
            try:
                due_dt = datetime.fromisoformat(review_due_at)
                if due_dt.tzinfo is None and now.tzinfo is not None:
                    due_dt = due_dt.replace(tzinfo=now.tzinfo)
                review_deferred_by_sleep = due_dt <= now
            except ValueError:
                review_deferred_by_sleep = review_due_at <= stamp(now)
        tz_policy = resolve_role_timezone_policy(
            self.app.runtime,
            self.context,
            planning_timezone=settings["planning_timezone"],
        )
        settings["mood_cross_window"] = True
        local_day = now.astimezone(ZoneInfo(tz_policy.effective_role_timezone))
        day_start = local_day.replace(hour=0, minute=0, second=0, microsecond=0)
        day_end = day_start + timedelta(days=1)
        watchdog_stats = combined_health_stats(self.app, self.context, now=now)
        return {"settings": settings,
            "timezone_policy": tz_policy.document(),
            "body_scope": {"installation_id": self.context.scope.installation_id,
                "bot_id": self.context.scope.bot_id, "role_id": self.context.role_binding.role.subject_id,
                "settings": [name for name in DEFAULTS if name in ("hunger_enabled", "health_enabled") or name.startswith("cycle_")]},
            "edit_token": window_snapshot.edit_token, "role_edit_token": role_snapshot.edit_token,
            "cycle_settings_token": self.app.role_state.cycle_settings_token(settings),
            "effective": effective, "state": state, "calendar": calendar,
            "planning": self.app.calendar_planning.status(self.context),
            "create_token": self.token(operator, access, "calendar:new", 0),
            "occurrences": self.app.calendar.occurrences(self.context,
                start=day_start.astimezone(timezone.utc), end=day_end.astimezone(timezone.utc),
                operator=operator, diagnostics=True),
            **sleep,
            "maintenance": {"next_at": schedule["next_at"], "enabled": bool(schedule["enabled"]),
                "review_due_at": review_due_at,
                "review_deferred_by_sleep": review_deferred_by_sleep,
                "result": json.loads(schedule["result_json"]) if schedule["result_json"] else None,
                "watchdog_stats": watchdog_stats} if schedule else None,
            "watchdog_stats": watchdog_stats,
            "presentation": self.app.presence.results_for(self.context) if self.app.presence else {"state": "preview"},
            "presentation_diagnostics": describe_presentation(self.app, self.context, settings=settings, effective=effective),
            "host_state": self.app.state, "driver_health": self.app.driver_health(now=now)}

    def _configure(self, operator, data):
        changes = data["changes"]
        if (type(changes) is not dict or not changes or set(changes) - set(DEFAULTS)
                or any(type(value) is not type(DEFAULTS[name]) for name, value in changes.items())
                or type(data.get("edit_token", "")) is not str
                or type(data.get("role_edit_token", "")) is not str):
            raise TaskError("state_configuration_invalid", "use explicit state settings with the declared types")
        observed_at = self.app.now()
        role_changes = {key: value for key, value in changes.items() if role_preference(key)}
        window_changes = {key: value for key, value in changes.items() if not role_preference(key)}
        if data["action"] == "configure_window":
            role_changes, window_changes = {}, dict(changes)
        if data["action"] == "configure_role" and (window_changes or not data.get("role_edit_token")):
            raise TaskError("state_configuration_invalid", "role defaults cannot include window-only settings")
        if data["action"] in ("configure", "configure_window") and (
                (data["action"] == "configure" and role_changes and not data.get("role_edit_token"))
                or (window_changes and not data.get("edit_token"))):
            raise TaskError("state_configuration_invalid", "provide the edit token for each configuration layer")

        role_target = role_target_for(self.context)
        window_target = target_for(self.context)
        role_token = data.get("role_edit_token", "")
        window_token = data.get("edit_token", "")
        op_id = "state-config:" + digest([operator.subject, self.context.key, data["operation_key"]])
        operation = OperationRef(op_id, OWNER, self.context.scope, VersionRef(op_id, 1), op_id)
        reserved = require(OperationRepository(self.app.configuration.store).reserve(operation,
            parameter_hash=digest({"action": data["action"], "changes": changes,
                "role_edit_token": role_token if role_changes else None,
                "edit_token": window_token if window_changes else None}), observed_at=observed_at))
        if reserved.replayed:
            if reserved.state is not OperationState.COMPLETED:
                raise TaskError("configuration_operation_incomplete", "the original settings save is not complete")
            return {"operation_id": op_id, "replayed": True,
                    **self._fresh_edit_tokens(operator, role_target, window_target)}

        if role_changes:
            role_before = require(self.app.configuration.read(operator, target=role_target,
                group_id=GROUP, observed_at=observed_at))
            if role_before.edit_token != role_token:
                raise TaskError("configuration_revision_conflict", "role settings changed before this save")
        if window_changes:
            window_before = require(self.app.configuration.read(operator, target=window_target,
                group_id=GROUP, observed_at=observed_at))
            if window_before.edit_token != window_token:
                raise TaskError("configuration_revision_conflict", "window settings changed before this save")

        if role_changes:
            layer_id = "state-role-config:" + digest([operator.subject, role_target.key, data["operation_key"]])
            require(self.app.configuration.patch(operator, target=role_target, group_id=GROUP,
                operation=OperationRef(layer_id, OWNER, role_target.authorization_scope,
                    VersionRef(layer_id, 1), layer_id), expected_edit_token=role_token,
                changes={GROUP + "." + key: value for key, value in role_changes.items()},
                observed_at=observed_at))
        if window_changes:
            # The role write changes this target's inherited values and edit token.
            # The aggregate operation above already checked the caller's original token.
            window_current = require(self.app.configuration.read(operator, target=window_target,
                group_id=GROUP, observed_at=observed_at))
            layer_id = "state-window-config:" + digest([operator.subject, window_target.key, data["operation_key"]])
            require(self.app.configuration.patch(operator, target=window_target, group_id=GROUP,
                operation=OperationRef(layer_id, OWNER, window_target.authorization_scope,
                    VersionRef(layer_id, 1), layer_id), expected_edit_token=window_current.edit_token,
                changes={GROUP + "." + key: value for key, value in window_changes.items()},
                observed_at=observed_at))
        from .ownership import role_owner
        grant_changes = frozenset(set(role_changes).intersection(PERMISSIONS))
        if "enabled" in role_changes or "maintenance_grant_scope" in role_changes:
            grant_changes |= frozenset({"enabled"})
        if grant_changes:
            effective = require(self.app.configuration.read(operator, target=window_target,
                group_id=GROUP, observed_at=observed_at))
            current_settings = {name: effective.values[GROUP + "." + name] for name in DEFAULTS}
            sync_window_grants(self.app.runtime, window_target, self.context.actor.subject,
                current_settings, grant_changes, observed_at)
            if current_settings["maintenance_grant_scope"] == "role":
                owner = role_owner(self.context)
                for bound in tuple(self.app.state_maintenance.bindings.values()):
                    candidate = bound[0]
                    if (candidate.key == self.context.key
                            or role_owner(candidate) != owner
                            or candidate.scope.kind is not ScopeKind.PRIVATE):
                        continue
                    sync_window_grants(self.app.runtime, target_for(candidate),
                        candidate.actor.subject, current_settings, frozenset({"enabled"}),
                        observed_at)
        for bound in tuple(self.app.state_maintenance.bindings.values()):
            if role_owner(bound[0]) == role_owner(self.context):
                try:
                    self.app.state_maintenance.bind(*bound[:2], guard=bound[2])
                except TaskError:
                    continue  # A retired window cannot invalidate the current configuration.
        self.app.calendar_planning.invalidate(self.context)
        if "planning_timezone" in role_changes or "planning_timezone" in window_changes:
            try:
                from companion_v2.role_work.life.runtime import reconcile_role_timezone_change
                reconcile_role_timezone_change(self.app, self.context, now=observed_at)
            except Exception:
                pass
        if self.app.presence is not None:
            # A dashboard write may target a role that is not currently selected
            # in this native window. Keep it available for conflict diagnostics,
            # but do not replace the verified active route until native intake
            # confirms the persona switch.
            self.app.presence.bind(self.context, active=False)
        require(OperationRepository(self.app.configuration.store).transition(op_id,
            expected_state=OperationState.ACCEPTED, next_state=OperationState.COMPLETED, observed_at=observed_at))
        return {"operation_id": op_id, "replayed": False,
                **self._fresh_edit_tokens(operator, role_target, window_target)}

    def _fresh_edit_tokens(self, operator, role_target, window_target):
        """Mint the next optimistic-lock tokens so editors can chain or undo a save
        without paying for a full state projection (calendar, health, presence).

        A failed token read is a slow-path fallback for the caller, never a failed save.
        """
        tokens = {}
        observed_at = self.app.now()
        for name, target in (("role_edit_token", role_target), ("edit_token", window_target)):
            try:
                tokens[name] = require(self.app.configuration.read(
                    operator, target=target, group_id=GROUP, observed_at=observed_at)).edit_token
            except (TaskError, ConfigurationError):
                tokens[name] = ""
        return tokens

    def _maintain(self, operator, data):
        self.app.require_running()
        service = self.app.state_maintenance
        settings, _ = self.app.role_state.settings(self.context)
        binding = service._current_role_binding(self.context)
        if not settings["enabled"] or binding is None:
            raise TaskError("state_not_enabled", "enable state and bind the current host persona first")
        active_context = binding[0]
        self.app.role_state.access.check(active_context, "role.state.maintain")
        op_id = "state-request:" + digest([operator.subject, self.context.key, data["operation_key"]])
        operations = OperationRepository(self.app.runtime)
        now = self.app.now()
        reserved = require(operations.reserve(OperationRef(op_id, GROUP, self.context.scope, VersionRef(op_id, 1), op_id),
            parameter_hash=digest(data), observed_at=now))
        if not reserved.replayed:
            current = self.app.role_state.records.get(self.context, "current")
            if (current["revision"] if current else 0) != data["expected_revision"]:
                raise TaskError("record_revision_conflict", "read the current state first")
            queued_result = {"state": "queued", "operation_id": op_id, "requested_at": stamp(now)}
            with self.app.runtime.transaction() as connection:
                schedule_key = role_schedule_key(self.context)
                connection.execute(
                    "UPDATE role_state_schedules SET next_at = ?, revision = revision + 1, result_json = ? WHERE context_key = ?",
                    (stamp(now), json.dumps(queued_result, sort_keys=True, separators=(",", ":"), ensure_ascii=False), schedule_key))
                connection.execute("DELETE FROM runtime_metadata WHERE key = ?",
                                   (service._idle_fingerprint_key(self.context),))
            require(operations.transition(op_id, expected_state=OperationState.ACCEPTED,
                next_state=OperationState.COMPLETED, observed_at=now))
            self.app.notify()
        return {"operation_id": op_id, "replayed": reserved.replayed, "state": "scheduled"}

    def _calendar_request(self, operator, data):
        # Registering a reminder changes the object policy revision and therefore
        # the view token. Persist the exact authorized management request in the
        # same transaction, so receipt recovery can survive its own policy change.
        # command() rechecks current operator/target access before this lookup.
        op_id = "state-calendar-request:" + digest([operator.subject, self.context.key, data["operation_key"]])
        receipt = require(OperationRepository(self.app.runtime).reserve(
            OperationRef(op_id, GROUP, self.context.scope, VersionRef(op_id, 1), op_id),
            parameter_hash=digest([data, operator.binding_id, operator.binding_revision]),
            observed_at=self.app.now()))
        if receipt.replayed and receipt.state is not OperationState.COMPLETED:
            raise TaskError("state_receipt_incomplete", "original calendar request has no completed receipt")
        return receipt

    @outcome
    def command(self, operator, data):
        self.key(data["operation_key"])
        with self.app.runtime.transaction():
            access = self.life.authorize(operator)
            action = data["action"]
            if action in ("configure", "configure_role", "configure_window"):
                result = self._configure(operator, data)
            else:
                revision = data["expected_revision"]
                if type(revision) is not int or revision < 0:
                    raise TaskError("state_command_invalid", "provide the original record revision")
                identifier = "current" if action in ("state.write", "cycle.align", "maintain") else data["id"]
                token_id = "calendar:new" if action == "calendar.create" else identifier
                calendar_request = self._calendar_request(operator, data) if action.startswith("calendar.") else None
                if action == "maintain":
                    valid_tokens = (
                        self.maintain_token(operator, revision),
                        self.token(operator, access, token_id, revision),
                    )
                    if data["view_token"] not in valid_tokens:
                        raise TaskError("state_view_stale", "refresh the view before applying this change")
                elif not (calendar_request and calendar_request.replayed) and data["view_token"] != self.token(operator, access, token_id, revision):
                    raise TaskError("state_view_stale", "refresh the view before applying this change")
                key = digest([operator.subject, data["operation_key"]])
                if action == "state.write":
                    result = self.app.role_state.write(self.context, data=data["data"], expected_revision=revision,
                        operation_key=key, sources=data.get("sources", ()), operator=operator, reason="human_edit")
                elif action == "cycle.align":
                    if "settings_token" in data and type(data["settings_token"]) is not str:
                        raise TaskError("state_command_invalid", "provide the original settings token")
                    result = self.app.role_state.align_cycle(self.context, data=data["data"], expected_revision=revision,
                        operation_key=key, operator=operator, expected_settings_token=data.get("settings_token"))
                elif action == "maintain":
                    result = self._maintain(operator, data)
                elif action == "calendar.remind":
                    result = self.app.calendar.remind(self.context, identifier=identifier, expected_revision=revision,
                        operation_key=key, sequence=data["sequence"], operator=operator)
                elif action.startswith("calendar."):
                    result = self.app.calendar.command(self.context, identifier=identifier, action=action.split(".")[1],
                        expected_revision=revision, operation_key=key, data=data.get("data"),
                        sources=data.get("sources", ()), operator=operator)
                else:
                    raise TaskError("state_command_invalid", "unknown state command")
                if calendar_request and not calendar_request.replayed:
                    require(OperationRepository(self.app.runtime).transition(calendar_request.operation.operation_id,
                        expected_state=OperationState.ACCEPTED, next_state=OperationState.COMPLETED,
                        observed_at=self.app.now()))
        if (action in ("configure", "configure_role", "configure_window")
                and isinstance(result, dict) and not result.get("replayed")
                and getattr(self.app, "state", None) == "running"
                and (set(data.get("changes") or ()) & _WEEKLY_SYNC_TRIGGER_FIELDS)):
            try:
                sync_daily_weekly_schedule(self.app, self.context, at=self.app.now())
            except (TaskError, AgendaError, ConfigurationError, ValueError) as error:
                if getattr(error, "code", None) in ("supervisor_fenced", "supervisor_generation_conflict"):
                    raise
        self.app.notify()
        return result
