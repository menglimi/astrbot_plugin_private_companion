"""Seal references to state, rechecking permissions and simulation expiry at every consumer."""

from collections.abc import Mapping
from contextlib import nullcontext
from datetime import datetime, time, timedelta
import json
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from companion_v2.agenda.calendar_prompt import (
    MAX_TODAY_REMAINING,
    continuous_schedule_projection,
    schedule_instruction,
)
from companion_v2.agenda.planning_config import (
    SCHEDULE_MODE_CONTINUOUS,
    SCHEDULE_MODE_ORCHESTRATED,
    resolve_planning_timezone,
)
from companion_v2.conversation.foreground import ContextContribution, ContributionState
from companion_v2.execution.models import TaskError, digest, encode, require, stamp
from companion_v2.foundation.refs import SourceRef, VersionRef
from companion_v2.identity_policy.private_domain import source_ref
from companion_v2.role_work.state import humanized, mood
from companion_v2.role_work.state.configuration import (
    DEFAULT_REPLY_CYCLE_HINT_MODE,
    DEFAULT_STATE_INJECTION_MODE,
    DEFAULT_STATE_PROJECTION_STYLE,
    REPLY_CYCLE_HINT_MODES,
    STATE_INJECTION_MODES,
    STATE_PROJECTION_STYLES,
)
from companion_v2.role_work.state.projection_policy import (
    EMBODIED_PROSE_STATE_INSTRUCTION,
    STATE_PROJECTION_STYLE_EMBODIED_PROSE,
    resolve_state_projection_policy,
)
from companion_v2.role_work.state.cycle_prompts import reply_instruction
from companion_v2.role_work.state.service import (
    INSTRUCTION as STATE_INSTRUCTION,
    frame_active_sleep_state,
)
from companion_v2.sources.dependencies import link, validation_batch
from companion_v2.sources.models import SourceRecord
from companion_v2.sources.repositories import SourceRepository


FEELING_ONLY_STATE_INSTRUCTION = (
    "role_state 仅包含角色自身当前的主观感受与清醒/休息状态，不是用户身体信息或医疗结论；"
    "话题合适时可自然用第一人称带出感受，不追问用户同类状况，也不把缺失项臆造为已发生。"
    "sleep_execution 记录实际睡眠进展，临时接话可带出此刻的困倦，醒来与睡眠结束按回执表达。"
)
_FEELING_ONLY_SLEEP_STATES = frozenset({"awake", "sleeping", "interrupted"})


def project_feeling_only_simulation(simulation, *, scope_kind=None):
    """Project existing maintained state to subjective feeling text only, with zero LLM calls."""
    from companion_v2.foundation.refs import ScopeKind
    from companion_v2.sources.privacy import PrivacyBoundaryEnforcer

    if not isinstance(simulation, Mapping):
        return {"state": "unknown", "mode": "feeling_only"}
    is_group = scope_kind is ScopeKind.GROUP
    raw_values = simulation.get("values")
    raw_values = raw_values if isinstance(raw_values, Mapping) else {}
    values = {}
    mood_val = raw_values.get("mood")
    if isinstance(mood_val, str) and mood_val.strip():
        values["mood"] = " ".join(mood_val.split())[:120]
    elif isinstance(mood_val, Mapping):
        desc = mood_val.get("description")
        if isinstance(desc, str) and desc.strip():
            values["mood"] = " ".join(desc.split())[:120]
    sleep_exec = simulation.get("sleep_execution")
    exec_state = sleep_exec.get("state") if isinstance(sleep_exec, Mapping) else None
    allowed_keys = ("sleep", "hunger", "busy") if is_group else ("sleep", "health", "hunger", "busy", "cycle")
    for key in allowed_keys:
        if is_group and key == "sleep" and exec_state == "awake":
            continue
        val = raw_values.get(key)
        if isinstance(val, str) and val.strip():
            values[key] = " ".join(val.split())[:120]
    if is_group:
        presence_val = raw_values.get("presence")
        if isinstance(presence_val, str) and presence_val.strip():
            values["presence"] = " ".join(presence_val.split())[:48]
    conditions = []
    for item in (raw_values.get("conditions") or ()):
        if not isinstance(item, Mapping):
            continue
        kind = item.get("kind")
        if is_group and kind in ("cycle", "health"):
            continue
        text = " ".join(str(item.get("text") or "").split())[:120]
        if not text:
            continue
        entry = {"text": text}
        if isinstance(kind, str) and kind:
            entry["kind"] = kind
        conditions.append(entry)
    if conditions:
        values["conditions"] = conditions[:8]
    projected = {
        "state": simulation.get("state", "saved"),
        "mode": "feeling_only",
    }
    if values:
        projected["values"] = values
    sleep_exec = simulation.get("sleep_execution")
    if isinstance(sleep_exec, Mapping):
        exec_state = sleep_exec.get("state")
        if isinstance(exec_state, str) and exec_state in _FEELING_ONLY_SLEEP_STATES:
            projected["sleep_execution"] = {"state": exec_state}
    if is_group:
        projected = PrivacyBoundaryEnforcer.strip_private_role_state(projected, scope_kind=ScopeKind.GROUP)
    return projected


def project_cycle_hint_off_simulation(simulation):
    """Strip foreground extra phase expression prompts while keeping maintained feelings intact."""
    if not isinstance(simulation, Mapping):
        return simulation
    timeline = simulation.get("cycle_timeline")
    if not isinstance(timeline, Mapping):
        return simulation
    if "phase_expression" not in timeline and "expression_prompt" not in timeline:
        return simulation
    projected = dict(simulation)
    projected["cycle_timeline"] = {
        key: value
        for key, value in timeline.items()
        if key not in ("phase_expression", "expression_prompt")
    }
    return projected


class ConversationStateContext:
    def __init__(self, service, calendar=None):
        self.service, self.calendar = service, calendar
        self.sources = SourceRepository(service.runtime)

    def capture(self, context, at):
        runtime = self.service.runtime
        read_snap = getattr(runtime, "read_snapshot", None)
        snap_cm = read_snap() if callable(read_snap) else nullcontext()
        try:
            with snap_cm, validation_batch(runtime, at):
                captured = self._capture_reads(context, at)
        except TaskError:
            return None
        if captured is None:
            return None
        try:
            return self._commit_capture(captured, context, at)
        except TaskError:
            return None

    def _capture_reads(self, context, at):
        settings, _token = self.service.settings(context)
        schedule_mode = settings.get("schedule_simulation_mode", SCHEDULE_MODE_ORCHESTRATED)
        calendar = {"items": [], "partial": False, "skipped": 0}
        remaining_items = []
        schedule_timezone = None
        if schedule_mode == SCHEDULE_MODE_CONTINUOUS:
            calendar["partial"] = True
        if settings.get("calendar_enabled") and self.calendar is not None:
            # Continuous mode projects the next day. Orchestrated mode keeps
            # full detail for the [at-2h, at+4h] focus window and adds a
            # compact glance of remaining accepted plans through local day end.
            if schedule_mode == SCHEDULE_MODE_CONTINUOUS:
                start, end = at, at + timedelta(days=1)
                try:
                    calendar = self.calendar.occurrences(context, start=start, end=end)
                except TaskError:
                    calendar = {"items": [], "partial": True, "skipped": 0}
            else:
                focus_start, focus_end = at - timedelta(hours=2), at + timedelta(hours=4)
                effective_tz = resolve_planning_timezone(settings)
                zone = ZoneInfo(effective_tz)
                local_day_end = datetime.combine(
                    at.astimezone(zone).date() + timedelta(days=1), time.min, zone,
                )
                query_end = max(focus_end, local_day_end)
                try:
                    raw_calendar = self.calendar.occurrences(context, start=focus_start, end=query_end)
                    calendar, remaining_items = self._split_orchestrated_calendar(
                        raw_calendar, focus_end=focus_end, local_day_end=local_day_end,
                    )
                    if remaining_items:
                        schedule_timezone = effective_tz
                except TaskError:
                    calendar = {"items": [], "partial": True, "skipped": 0}
        has_schedule_items = bool(calendar.get("items") or remaining_items)
        schedule_extras = {}
        if remaining_items:
            schedule_extras["calendar_remaining"] = remaining_items
        if schedule_timezone is not None:
            schedule_extras["schedule_timezone"] = schedule_timezone
        publish_schedule = schedule_mode == SCHEDULE_MODE_CONTINUOUS or has_schedule_items
        state = None
        if settings.get("enabled"):
            try:
                state = self.service.read(context, at=at, injection=True)
            except TaskError:
                state = None
        if state is None or state["state"] == "disabled" or (
                state["state"] == "unknown"
                and "sleep_execution" not in state
                and "life_lease" not in state
                and "paused_life_lease" not in state):
            if schedule_mode != SCHEDULE_MODE_CONTINUOUS and not has_schedule_items:
                return None
            return {
                "schedule_only": True,
                "schedule_mode": schedule_mode,
                "calendar": calendar,
                "remaining_items": remaining_items,
                "schedule_timezone": schedule_timezone,
                "schedule_extras": schedule_extras,
                "publish_schedule": publish_schedule,
            }
        activities = self.service.activity_context(context)
        max_facets, max_chars = self._humanized_budget_overrides(context, values=settings)
        recent_turn_clock = self._read_recent_turn_clock(
            context, at, timezone_name=resolve_planning_timezone(settings),
        )
        return {
            "schedule_only": False,
            "schedule_mode": schedule_mode,
            "calendar": calendar,
            "remaining_items": remaining_items,
            "schedule_timezone": schedule_timezone,
            "schedule_extras": schedule_extras,
            "publish_schedule": publish_schedule,
            "state": state,
            "state_hash": digest(state),
            "activities": activities,
            "activity_hash": digest(activities),
            "storage": self.service.records.storage(context),
            "sleep": self.service.body_clock.reference(context),
            "recent_turn_clock": recent_turn_clock,
            "humanized_intensity": self._intensity(context, values=settings),
            "humanized_max_facets": max_facets,
            "humanized_max_chars": max_chars,
            "state_injection_mode": self._injection_mode(context, values=settings),
            "cycle_hint_mode": self._cycle_hint_mode(context, values=settings),
            "state_projection_style": self._projection_style(context, values=settings),
        }

    def _commit_capture(self, captured, context, at):
        schedule_source = None
        state_source = None
        with self.service.runtime.transaction():
            if captured["publish_schedule"]:
                schedule_source = self._publish_schedule_projection(
                    context,
                    captured["calendar"],
                    at,
                    mode=captured["schedule_mode"],
                    remaining=captured["remaining_items"],
                    timezone_name=captured["schedule_timezone"],
                )
            if not captured["schedule_only"]:
                state_source = self.service.publish_projection(context, captured["state"], at=at)
        if captured["schedule_only"]:
            return {
                "projection_version": 4,
                "captured_at": stamp(at),
                "schedule_simulation_mode": captured["schedule_mode"],
                "calendar": captured["calendar"],
                **captured["schedule_extras"],
                **({"schedule_source": schedule_source} if schedule_source is not None else {}),
            }
        state = captured["state"]
        activities = captured["activities"]
        max_facets = captured["humanized_max_facets"]
        max_chars = captured["humanized_max_chars"]
        proj_style = captured["state_projection_style"]
        return {
            "revision": state["revision"],
            "hash": captured["state_hash"],
            "activity_hash": captured["activity_hash"],
            "projection_version": 3,
            "storage": captured["storage"],
            "sleep": captured["sleep"],
            **({"life_lease": state["life_lease"]} if state.get("life_lease") else {}),
            **({"paused_life_lease": state["paused_life_lease"]} if state.get("paused_life_lease") else {}),
            **({"recent_turn_clock": captured["recent_turn_clock"]} if captured.get("recent_turn_clock") else {}),
            "source": state_source,
            "captured_at": stamp(at),
            "activities": [{"id": a["id"], "revision": a["revision"]} for a in activities["items"]],
            "activity_unavailable": activities.get("state") == "unavailable",
            "activity_partial": activities["partial"],
            "schedule_simulation_mode": captured["schedule_mode"],
            "calendar": captured["calendar"],
            **captured["schedule_extras"],
            **({"schedule_source": schedule_source} if schedule_source is not None else {}),
            "humanized_intensity": captured["humanized_intensity"],
            **({"humanized_max_facets": max_facets} if max_facets else {}),
            **({"humanized_max_chars": max_chars} if max_chars else {}),
            "state_injection_mode": captured["state_injection_mode"],
            "cycle_hint_mode": captured["cycle_hint_mode"],
            **({"state_projection_style": proj_style}
               if proj_style != DEFAULT_STATE_PROJECTION_STYLE else {}),
        }

    def _intensity(self, context, *, values=None):
        """Seal the expression dial with the state it applies to, so a replay is
        byte-identical and a later configuration edit cannot rewrite an old turn."""
        try:
            if values is None:
                values, _token = self.service.settings(context)
            value = values.get(humanized.INTENSITY_FIELD)
        except (TaskError, ValueError, KeyError):
            return None
        return value if type(value) is int and 0 <= value <= 100 else None

    def _humanized_budget_overrides(self, context, *, values=None):
        """Seal optional facet/char overrides bounded by humanized hard caps."""
        try:
            if values is None:
                values, _token = self.service.settings(context)
            raw_facets = values.get("humanized_state_max_facets", 0)
            raw_chars = values.get("humanized_state_max_chars", 0)
        except (TaskError, ValueError, KeyError):
            return 0, 0
        max_facets = (raw_facets if type(raw_facets) is int
                      and 0 <= raw_facets <= humanized.MAX_HUMANIZED_FACETS else 0)
        max_chars = (raw_chars if type(raw_chars) is int
                     and 0 <= raw_chars <= humanized.MAX_HUMANIZED_CHARS else 0)
        return max_facets, max_chars

    def _injection_mode(self, context, *, values=None):
        """Seal the reply state injection mode alongside the snapshot."""
        try:
            if values is None:
                values, _token = self.service.settings(context)
            mode = values.get("reply_state_injection_mode", DEFAULT_STATE_INJECTION_MODE)
        except (TaskError, ValueError, KeyError):
            return DEFAULT_STATE_INJECTION_MODE
        return mode if type(mode) is str and mode in STATE_INJECTION_MODES else DEFAULT_STATE_INJECTION_MODE

    def _cycle_hint_mode(self, context, *, values=None):
        """Seal the foreground cycle phase hint mode alongside the snapshot."""
        try:
            if values is None:
                values, _token = self.service.settings(context)
            mode = values.get("reply_cycle_hint_mode", DEFAULT_REPLY_CYCLE_HINT_MODE)
        except (TaskError, ValueError, KeyError):
            return DEFAULT_REPLY_CYCLE_HINT_MODE
        return mode if type(mode) is str and mode in REPLY_CYCLE_HINT_MODES else DEFAULT_REPLY_CYCLE_HINT_MODE

    def _projection_style(self, context, *, values=None):
        """Seal the state projection style (structured vs embodied_prose) alongside the snapshot."""
        try:
            if values is None:
                values, _token = self.service.settings(context)
            style = values.get("state_projection_style", DEFAULT_STATE_PROJECTION_STYLE)
        except (TaskError, ValueError, KeyError):
            return DEFAULT_STATE_PROJECTION_STYLE
        return style if type(style) is str and style in STATE_PROJECTION_STYLES else DEFAULT_STATE_PROJECTION_STYLE

    def contributions(self, snapshot, context, at, *, historical=False, fallback_source=None):
        if snapshot is None:
            return ()
        with validation_batch(self.service.runtime, at):
            return self._contributions(snapshot, context, at, historical=historical, fallback_source=fallback_source)

    def _contributions(self, snapshot, context, at, *, historical=False, fallback_source=None):
        old_fields = {"revision", "hash", "activity_hash"}
        fields = old_fields | {"captured_at", "activities", "activity_unavailable", "activity_partial"}
        if type(snapshot) is not dict:
            raise TaskError("state_snapshot_invalid", "invalid role state reference")
        schedule_only_fields = {"projection_version", "captured_at", "schedule_simulation_mode", "calendar", "schedule_source"}
        schedule_optional_fields = {"calendar_remaining", "schedule_timezone"}
        if set(snapshot) - schedule_optional_fields == schedule_only_fields:
            self._validate_calendar_snapshot(snapshot)
            if snapshot["projection_version"] != 4:
                raise TaskError("state_snapshot_invalid", "invalid schedule reference")
            calendar_items = self._calendar_items(snapshot["calendar"])
            remaining_items = self._remaining_calendar_items(snapshot.get("calendar_remaining"))
            all_calendar_items = calendar_items + remaining_items
            if all_calendar_items:
                self._authorize_calendar_items(all_calendar_items, context, at)
            material = self._schedule_contribution(snapshot, context, at, fallback_source=fallback_source)
            return (material,)
        # The expression dial, injection mode, cycle hint mode, and remaining-day
        # glance are additive: older sealed batches omit them with unchanged semantics.
        sealed_fields = set(snapshot)
        sealed_fields.discard("humanized_intensity")
        sealed_fields.discard("humanized_max_facets")
        sealed_fields.discard("humanized_max_chars")
        sealed_fields.discard("state_injection_mode")
        sealed_fields.discard("cycle_hint_mode")
        sealed_fields.discard("calendar_remaining")
        sealed_fields.discard("schedule_timezone")
        sealed_fields.discard("state_projection_style")
        sealed_fields.discard("life_lease")
        sealed_fields.discard("paused_life_lease")
        sealed_fields.discard("recent_turn_clock")
        intensity = snapshot.get("humanized_intensity")
        humanized_max_facets = snapshot.get("humanized_max_facets", 0)
        humanized_max_chars = snapshot.get("humanized_max_chars", 0)
        injection_mode = snapshot.get("state_injection_mode", DEFAULT_STATE_INJECTION_MODE)
        cycle_hint_mode = snapshot.get("cycle_hint_mode", DEFAULT_REPLY_CYCLE_HINT_MODE)
        projection_style = snapshot.get("state_projection_style", DEFAULT_STATE_PROJECTION_STYLE)
        schedule_fields = {"schedule_simulation_mode", "calendar", "schedule_source"}
        has_schedule = sealed_fields & schedule_fields
        base_fields = sealed_fields - schedule_fields
        has_remaining_extras = bool(set(snapshot) & schedule_optional_fields)
        if (has_schedule not in (set(), {"schedule_simulation_mode", "calendar"}, schedule_fields)
                or (has_remaining_extras and not has_schedule)
                or base_fields not in (old_fields, fields, fields | {"projection_version"},
                    fields | {"projection_version", "storage", "sleep", "source"})
                or intensity is not None and (type(intensity) is not int or not 0 <= intensity <= 100)
                or (type(humanized_max_facets) is not int
                    or not 0 <= humanized_max_facets <= humanized.MAX_HUMANIZED_FACETS)
                or (type(humanized_max_chars) is not int
                    or not 0 <= humanized_max_chars <= humanized.MAX_HUMANIZED_CHARS)
                or (type(injection_mode) is not str or injection_mode not in STATE_INJECTION_MODES)
                or (type(cycle_hint_mode) is not str or cycle_hint_mode not in REPLY_CYCLE_HINT_MODES)
                or (type(projection_style) is not str or projection_style not in STATE_PROJECTION_STYLES)
                or "projection_version" in snapshot and (type(snapshot["projection_version"]) is not int
                    or snapshot["projection_version"] not in (2, 3))
                or snapshot.get("projection_version") == 3 and snapshot.get("storage") not in ("role", "window")
                or "storage" in snapshot and snapshot.get("projection_version") != 3
                or ("calendar_remaining" in snapshot
                    and self._invalid_remaining_calendar(snapshot.get("calendar_remaining")))
                or ("schedule_timezone" in snapshot
                    and self._invalid_schedule_timezone(snapshot.get("schedule_timezone")))
                or ("recent_turn_clock" in snapshot
                    and self._invalid_recent_turn_clock(snapshot.get("recent_turn_clock")))
                or has_schedule and (snapshot.get("schedule_simulation_mode") not in
                    (SCHEDULE_MODE_CONTINUOUS, SCHEDULE_MODE_ORCHESTRATED)
                    or self._invalid_calendar_snapshot(snapshot.get("calendar")))):
            raise TaskError("state_snapshot_invalid", "invalid role state reference")
        if historical and "captured_at" in snapshot:
            state = self.service.read_revision(context, snapshot["revision"],
                captured_at=datetime.fromisoformat(snapshot["captured_at"]), observed_at=at,
                storage=snapshot.get("storage", "window"), sleep_reference=snapshot.get("sleep"),
                include_sleep=snapshot.get("projection_version") == 3, injection=True)
            activities = ({"items": [], "partial": False, "state": "unavailable"} if snapshot["activity_unavailable"] else
                self.service.activity_context(context, references=snapshot["activities"], partial=snapshot["activity_partial"]))
        else:
            if self.service.records.storage(context) != snapshot.get("storage", "window"):
                raise TaskError("role_state_changed", "role body storage changed after capture")
            state = self.service.read(context, at=at, cycle_at=(datetime.fromisoformat(snapshot["captured_at"])
                if snapshot.get("projection_version") in (2, 3) else None), injection=True)
            activities = self.service.activity_context(context)
        if "life_lease" in snapshot:
            # The minute counters belong to the capture, like the mood and sleep projections.
            lease = snapshot["life_lease"]
            if (snapshot.get("projection_version") != 3 or type(lease) is not dict
                    or set(lease) != {"updated_at", "locked_until", "elapsed_minutes", "remaining_minutes"}):
                raise TaskError("state_snapshot_invalid", "invalid activity timing")
            current = state.get("life_lease")
            if not historical and (not current or any(
                    current[key] != lease[key] for key in ("updated_at", "locked_until"))):
                raise TaskError("role_state_changed", "activity ended or changed after capture")
            state = {**state, "life_lease": lease, "active_episode": lease}
        if "paused_life_lease" in snapshot:
            paused = snapshot["paused_life_lease"]
            if (snapshot.get("projection_version") != 3 or type(paused) is not dict
                    or set(paused) != {
                        "paused_at", "expires_at", "remaining_minutes",
                        "paused_minutes", "ttl_remaining_minutes", "reason",
                    }):
                raise TaskError("state_snapshot_invalid", "invalid paused activity timing")
            current_paused = state.get("paused_life_lease")
            if not historical and (not current_paused or any(
                    current_paused[key] != paused[key] for key in ("paused_at", "expires_at"))):
                raise TaskError("role_state_changed", "paused activity ended or changed after capture")
            state = {**state, "paused_life_lease": paused}
        if state.get("revision") != snapshot["revision"] or digest(state) != snapshot["hash"] or digest(activities) != snapshot["activity_hash"]:
            raise TaskError("role_state_changed", "original role state or actual activity changed")
        record = self.service.records.version(context, "current", snapshot["revision"], storage=snapshot.get("storage", "window")) if snapshot["revision"] else None
        source = source_ref(record["sources"][0]) if record else None
        if snapshot.get("projection_version") == 3:
            source = source_ref(snapshot["source"])
            self.service.access.evidence(context, (source,), at=at)
            require(self.service.access.sources.validate_reference_for_audience(source, recipient=context.actor.subject,
                observed_at=at, expected_content_hash=digest(encode(state))))
        # Activity sources can be newer than the last maintenance and need independent provenance.
        activity_sources = tuple(dict.fromkeys(source_ref(ref) for item in activities["items"] for ref in item["sources"]))
        schedule_mode = snapshot.get("schedule_simulation_mode", SCHEDULE_MODE_ORCHESTRATED)
        calendar = snapshot.get("calendar", {"items": [], "partial": False, "skipped": 0})
        calendar_items = self._calendar_items(calendar)
        remaining_items = self._remaining_calendar_items(snapshot.get("calendar_remaining"))
        all_calendar_items = calendar_items + remaining_items
        if all_calendar_items:
            self._authorize_calendar_items(all_calendar_items, context, at)
        from companion_v2.foundation.refs import ScopeKind
        from companion_v2.role_work.state.service import project_foreground_activities
        from companion_v2.sources.privacy import PrivacyBoundaryEnforcer

        scope_kind = getattr(getattr(context, "scope", None), "kind", None)
        feeling_only = injection_mode == "feeling_only" or intensity == 0
        projection_policy = resolve_state_projection_policy(projection_style)
        projected_simulation = projection_policy.project(
            state,
            scope_kind=scope_kind,
            cycle_hint_mode=cycle_hint_mode,
            feeling_only=feeling_only,
            feeling_projector=project_feeling_only_simulation,
            cycle_off_projector=project_cycle_hint_off_simulation,
        )
        paused_lease = state.get("paused_life_lease")
        if isinstance(paused_lease, Mapping) and isinstance(projected_simulation, Mapping):
            paused_view = {
                key: paused_lease[key]
                for key in ("paused_at", "expires_at", "remaining_minutes", "paused_minutes", "ttl_remaining_minutes", "reason")
                if key in paused_lease
            }
            if scope_kind is ScopeKind.PRIVATE:
                from companion_v2.role_work.state.continuity import read_paused_private_activity_label
                paused_label = read_paused_private_activity_label(self.service.runtime, context, paused_lease)
                if paused_label:
                    paused_view["activity"] = paused_label
            projected_simulation = {**projected_simulation, "paused_life_lease": paused_view}
        foreground_activities = project_foreground_activities(
            activities,
            max_completed=1 if (projection_style == STATE_PROJECTION_STYLE_EMBODIED_PROSE or feeling_only) else 2,
        )
        clock_extras = {}
        state_age_minutes = self._state_age_minutes(state, snapshot.get("captured_at"))
        if state_age_minutes is not None:
            clock_extras["state_age_minutes"] = state_age_minutes
        if snapshot.get("recent_turn_clock"):
            clock_extras["recent_turn_clock"] = snapshot["recent_turn_clock"]
        if projection_style == STATE_PROJECTION_STYLE_EMBODIED_PROSE or feeling_only:
            role_state_payload = {
                "simulation": projected_simulation,
                **({"activities": foreground_activities} if foreground_activities.get("items") else {}),
                **({"observed_at": snapshot["captured_at"]}
                   if snapshot.get("projection_version") in (2, 3) else {}),
                **clock_extras,
            }
        else:
            role_state_payload = {
                "simulation": projected_simulation,
                "activities": foreground_activities,
                **({"observed_at": snapshot["captured_at"]}
                   if snapshot.get("projection_version") in (2, 3) else {}),
                **clock_extras,
            }
        dial_payload = {"intensity": intensity}
        if humanized_max_facets:
            dial_payload["max_facets"] = humanized_max_facets
        if humanized_max_chars:
            dial_payload["max_chars"] = humanized_max_chars
        if cycle_hint_mode != DEFAULT_REPLY_CYCLE_HINT_MODE:
            dial_payload["cycle_hint_mode"] = cycle_hint_mode
        result = (ContextContribution("role-state", "role.state", "role_state", ContributionState.READY,
                                      encode(role_state_payload), source),
                # The sealed dial travels next to the state it applies to; the
                # prompt block it produces is bounded and expressive only.
                ContextContribution("role-state-humanized", "role.state", "role_state_intensity",
                                    ContributionState.READY, encode(dial_payload), source),
                ) + tuple(
            ContextContribution("state-activity-source-" + str(index), ref.owner, "activity_source_reference",
                ContributionState.READY, "上述实际活动的原材料引用，不证明额外经历。", ref) for index, ref in enumerate(activity_sources))
        if schedule_mode == SCHEDULE_MODE_CONTINUOUS or all_calendar_items:
            schedule_snapshot = {"schedule_simulation_mode": schedule_mode, "calendar": calendar,
                                 "schedule_source": snapshot.get("schedule_source")}
            if "calendar_remaining" in snapshot:
                schedule_snapshot["calendar_remaining"] = snapshot["calendar_remaining"]
            if "schedule_timezone" in snapshot:
                schedule_snapshot["schedule_timezone"] = snapshot["schedule_timezone"]
            result += (self._schedule_contribution(schedule_snapshot, context, at,
                fallback_source=fallback_source),)
        return result

    @staticmethod
    def _split_orchestrated_calendar(raw_calendar, *, focus_end, local_day_end):
        focus_items = []
        remaining_items = []
        remaining_truncated = False
        for item in raw_calendar.get("items", ()):
            if type(item) is not dict:
                continue
            raw_start = item.get("start")
            try:
                item_start = datetime.fromisoformat(raw_start) if type(raw_start) is str else None
            except ValueError:
                item_start = None
            if item_start is None or item_start < focus_end:
                focus_items.append(item)
                continue
            if (item_start < local_day_end
                    and item.get("kind") == "role_plan"
                    and item.get("state") == "accepted"):
                if len(remaining_items) < MAX_TODAY_REMAINING:
                    remaining_items.append(item)
                else:
                    remaining_truncated = True
        calendar = {
            "items": focus_items,
            "partial": bool(raw_calendar.get("partial")) or remaining_truncated,
            "skipped": int(raw_calendar.get("skipped", 0)),
        }
        return calendar, remaining_items

    @staticmethod
    def _invalid_calendar_snapshot(calendar):
        if type(calendar) is not dict:
            return True
        keys = set(calendar)
        if keys - {"out_of_window_skipped"} != {"items", "partial", "skipped"}:
            return True
        if "out_of_window_skipped" in calendar and (
            type(calendar["out_of_window_skipped"]) is not int or calendar["out_of_window_skipped"] < 0
        ):
            return True
        return (type(calendar.get("items")) is not list or len(calendar["items"]) > 64
            or type(calendar.get("partial")) is not bool or type(calendar.get("skipped")) is not int
            or calendar["skipped"] < 0
            or any(type(item) is not dict or not {"kind", "state", "sources"} <= set(item)
                   or type(item["sources"]) is not list or len(item["sources"]) > 8
                   for item in calendar["items"]))

    @staticmethod
    def _invalid_remaining_calendar(items):
        return (type(items) is not list or len(items) > MAX_TODAY_REMAINING
            or any(type(item) is not dict or not {"kind", "state", "sources"} <= set(item)
                   or type(item["sources"]) is not list or len(item["sources"]) > 8
                   for item in items))

    @staticmethod
    def _invalid_schedule_timezone(tz_name):
        if type(tz_name) is not str or not tz_name:
            return True
        try:
            ZoneInfo(tz_name)
            return False
        except (ZoneInfoNotFoundError, ValueError):
            return True

    @staticmethod
    def _state_age_minutes(state, captured_at):
        if not isinstance(state, Mapping) or not isinstance(captured_at, str) or not captured_at:
            return None
        raw_updated = state.get("updated_at")
        if not isinstance(raw_updated, str) or not raw_updated:
            return None
        try:
            captured_dt = datetime.fromisoformat(captured_at)
            updated_dt = datetime.fromisoformat(raw_updated)
        except ValueError:
            return None
        if updated_dt.tzinfo is None and captured_dt.tzinfo is not None:
            updated_dt = updated_dt.replace(tzinfo=captured_dt.tzinfo)
        return max(0, int((captured_dt - updated_dt).total_seconds() // 60))

    @staticmethod
    def _invalid_recent_turn_clock(items):
        if type(items) is not list or len(items) > 4:
            return True
        allowed_keys = {"speaker", "local_time", "minutes_ago", "gap_from_prev_minutes"}
        for item in items:
            if (type(item) is not dict
                    or not {"speaker", "local_time", "minutes_ago"} <= set(item)
                    or not set(item) <= allowed_keys
                    or item["speaker"] not in ("user", "assistant")
                    or type(item["local_time"]) is not str or not 1 <= len(item["local_time"]) <= 16
                    or type(item["minutes_ago"]) is not int or item["minutes_ago"] < 0
                    or ("gap_from_prev_minutes" in item
                        and (type(item["gap_from_prev_minutes"]) is not int or item["gap_from_prev_minutes"] < 0))):
                return True
        return False

    def _read_recent_turn_clock(self, context, at, *, timezone_name: str, limit: int = 4):
        """Read up to 4 recent turn clock anchors strictly within this window (Zone C only)."""
        from companion_v2.conversation.native_observations import observations_available
        from companion_v2.conversation.reset import boundary as reset_boundary

        runtime = self.service.runtime
        if runtime is None or not observations_available(runtime):
            return []
        try:
            reset_info = reset_boundary(runtime, context.scope)
        except Exception:
            reset_info = None
        reset_at = reset_info.get("reset_at") if isinstance(reset_info, Mapping) else None
        where = [
            "context_key = ?",
            "delivery_state IN ('input_observed', 'send_returned')",
            "effective_at <= ?",
        ]
        params = [context.key, stamp(at)]
        if isinstance(reset_at, str) and reset_at:
            where.append("effective_at > ?")
            params.append(reset_at)
        try:
            rows = runtime.read_all(
                "SELECT kind, effective_at FROM conversation_native_observations WHERE "
                + " AND ".join(where)
                + " ORDER BY effective_at DESC, rowid DESC LIMIT ?",
                (*params, max(1, int(limit))),
            )
        except Exception:
            return []
        if not rows:
            return []
        try:
            zone = ZoneInfo(timezone_name or "Asia/Shanghai")
        except (ZoneInfoNotFoundError, ValueError, TypeError):
            zone = at.tzinfo
        parsed = []
        for row in reversed(rows):
            raw_at = row["effective_at"]
            if not isinstance(raw_at, str) or not raw_at:
                continue
            try:
                moment = datetime.fromisoformat(raw_at)
            except ValueError:
                continue
            if moment.tzinfo is None and at.tzinfo is not None:
                moment = moment.replace(tzinfo=at.tzinfo)
            speaker = "user" if row["kind"] == "input" else "assistant"
            parsed.append((moment, speaker))
        if not parsed:
            return []
        clock = []
        prev_moment = None
        for moment, speaker in parsed:
            entry = {
                "speaker": speaker,
                "local_time": moment.astimezone(zone).strftime("%H:%M") if zone is not None else moment.strftime("%H:%M"),
                "minutes_ago": max(0, int((at - moment).total_seconds() // 60)),
            }
            if prev_moment is not None:
                entry["gap_from_prev_minutes"] = max(0, int((moment - prev_moment).total_seconds() // 60))
            clock.append(entry)
            prev_moment = moment
        return clock

    @staticmethod
    def _calendar_items(calendar):
        return [item for item in calendar.get("items", ()) if type(item) is dict
                and item.get("kind") == "role_plan" and item.get("state") == "accepted"][:16]

    @staticmethod
    def _remaining_calendar_items(items):
        if not isinstance(items, (list, tuple)):
            return []
        return [item for item in items if type(item) is dict
                and item.get("kind") == "role_plan" and item.get("state") == "accepted"][:MAX_TODAY_REMAINING]

    def _publish_schedule_projection(self, context, calendar, at, *, mode=SCHEDULE_MODE_CONTINUOUS,
                                     remaining=(), timezone_name=None):
        material = {"schedule_simulation_mode": mode,
                    "calendar": continuous_schedule_projection(
                        calendar, remaining=remaining, timezone_name=timezone_name)}
        payload = encode(material)
        identifier = "role-calendar-view-" + digest([context.key, at, payload])
        reference = SourceRef(identifier, "role.calendar.projection", context.scope,
                              VersionRef(identifier, 1), at)
        all_items = self._calendar_items(calendar) + self._remaining_calendar_items(remaining)
        dependencies = tuple(dict.fromkeys(source_ref(source)
            for item in all_items for source in item["sources"]))
        with self.service.runtime.transaction():
            require(self.sources.publish(SourceRecord(reference, context.audience, digest(payload), payload), observed_at=at))
            link(self.service.runtime, reference, dependencies, at)
        return json.loads(encode(reference))

    def _schedule_contribution(self, snapshot, context, at, *, fallback_source=None):
        mode = snapshot.get("schedule_simulation_mode", SCHEDULE_MODE_CONTINUOUS)
        payload = encode({"schedule_simulation_mode": mode,
                          "calendar": continuous_schedule_projection(
                              snapshot["calendar"],
                              remaining=snapshot.get("calendar_remaining", ()),
                              timezone_name=snapshot.get("schedule_timezone"))})
        raw_source = snapshot.get("schedule_source")
        if raw_source is None:
            source = fallback_source
        else:
            source = source_ref(raw_source)
            if source.owner != "role.calendar.projection" or source.scope != context.scope:
                raise TaskError("state_snapshot_invalid", "schedule source is invalid")
            self.service.access.evidence(context, (source,), at=at)
            require(self.service.access.sources.validate_reference_for_audience(source,
                recipient=context.actor.subject, observed_at=at, expected_content_hash=digest(payload)))
        if source is None or source.scope != context.scope:
            raise TaskError("schedule_context_source_missing", "schedule context has no governed source")
        return ContextContribution("role-schedule", "role.calendar", "role_schedule",
            ContributionState.READY, payload, source)

    @classmethod
    def _validate_calendar_snapshot(cls, snapshot):
        captured_at = snapshot.get("captured_at")
        try:
            parsed_at = datetime.fromisoformat(captured_at) if type(captured_at) is str else None
        except ValueError:
            parsed_at = None
        try:
            schedule_source = source_ref(snapshot["schedule_source"])
        except (KeyError, TypeError, ValueError):
            schedule_source = None
        if (type(snapshot.get("projection_version")) is not int or parsed_at is None
                or parsed_at.utcoffset() is None
                or snapshot.get("schedule_simulation_mode") not in
                    (SCHEDULE_MODE_CONTINUOUS, SCHEDULE_MODE_ORCHESTRATED)
                or cls._invalid_calendar_snapshot(snapshot.get("calendar"))
                or ("calendar_remaining" in snapshot
                    and cls._invalid_remaining_calendar(snapshot.get("calendar_remaining")))
                or ("schedule_timezone" in snapshot
                    and cls._invalid_schedule_timezone(snapshot.get("schedule_timezone")))):
            raise TaskError("state_snapshot_invalid", "invalid schedule reference")
        if schedule_source is None or schedule_source.owner != "role.calendar.projection":
            raise TaskError("state_snapshot_invalid", "schedule source is invalid")

    @staticmethod
    def _calendar_projection(calendar):
        return continuous_schedule_projection(calendar)

    def _authorize_calendar_items(self, items, context, at):
        if self.calendar is None:
            raise TaskError("calendar_context_unavailable", "original calendar owner is unavailable")
        self.calendar.access.check(context, "calendar.read", at=at)
        references = tuple(dict.fromkeys(source_ref(reference)
            for item in items for reference in item["sources"]))
        for offset in range(0, len(references), 8):
            self.calendar.access.evidence(context, references[offset:offset + 8], at=at)

    @staticmethod
    def is_feeling_only(materials):
        for item in materials:
            if item.purpose == "role_state":
                try:
                    simulation = json.loads(item.payload).get("simulation")
                    if isinstance(simulation, dict) and simulation.get("mode") == "feeling_only":
                        return True
                except (ValueError, KeyError, TypeError, AttributeError):
                    pass
            elif item.purpose == "role_state_intensity":
                try:
                    if json.loads(item.payload).get("intensity") == 0:
                        return True
                except (ValueError, KeyError, TypeError, AttributeError):
                    pass
        return False

    @staticmethod
    def is_embodied_prose(materials):
        for item in materials:
            if item.purpose == "role_state":
                try:
                    simulation = json.loads(item.payload).get("simulation")
                    if (isinstance(simulation, dict)
                            and simulation.get("projection_style") == STATE_PROJECTION_STYLE_EMBODIED_PROSE):
                        return True
                except (ValueError, KeyError, TypeError, AttributeError):
                    pass
        return False

    @classmethod
    def base_instruction(cls, materials):
        if cls.is_embodied_prose(materials):
            return EMBODIED_PROSE_STATE_INSTRUCTION
        return FEELING_ONLY_STATE_INSTRUCTION if cls.is_feeling_only(materials) else STATE_INSTRUCTION

    @staticmethod
    def _sleep_framing_instruction(simulation, *, observed_at=None):
        if not isinstance(simulation, dict):
            return ""
        sleep = simulation.get("sleep_execution")
        if not isinstance(sleep, dict):
            return ""
        sleep_state = sleep.get("state")
        if sleep_state not in ("sleeping", "awake", "interrupted"):
            return ""
        if sleep_state == "sleeping" and "slept_minutes" not in sleep and observed_at is not None:
            _, sleep = frame_active_sleep_state(simulation, sleep, at=observed_at)
        elif sleep_state in ("awake", "interrupted") and not sleep.get("pre_bedtime_state_stale") and observed_at is not None:
            _, sleep = frame_active_sleep_state(simulation, sleep, at=observed_at)
        note = sleep.get("sleep_progress_note")
        stale = bool(sleep.get("pre_bedtime_state_stale"))
        if sleep_state != "sleeping" and not stale:
            return ""
        if not note and not stale:
            return ""
        parts = []
        if note:
            parts.append("【当前睡眠进度】" + str(note))
        if stale:
            if sleep_state == "sleeping":
                parts.append(
                    "注意：role_state 的文字记录冻结于本次入睡之前，已过期且已被清理；"
                    "若此刻被消息打断或即将到点醒来，请严格以 sleep_execution 的已睡时长与计划醒来时间为准，"
                    "表现为睡梦中被吵醒或快醒的迷糊状态，切勿复述入睡前的“正犯困/这就去睡了”或旧白天活动。"
                )
            else:
                parts.append(
                    "注意：role_state 的文字记录仍停留在入睡之前且尚未完成醒后刷新；"
                    "请按刚醒来/刚被吵醒的自然状态回应，切勿复述入睡前的旧活动或旧心情。"
                )
        return "\n" + "".join(parts)

    @staticmethod
    def instruction(materials, *, cycle_guidance=None):
        blocks, simulations, schedules = [], [], []
        intensity, max_facets, max_chars, cycle_hint_mode = None, 0, 0, DEFAULT_REPLY_CYCLE_HINT_MODE
        for item in materials:
            if item.purpose == "role_state":
                simulations.append(json.loads(item.payload))
            elif item.purpose == "role_schedule":
                schedules.append(json.loads(item.payload))
            elif item.purpose == "role_state_intensity":
                try:
                    dial = json.loads(item.payload)
                    intensity = dial["intensity"]
                    raw_facets = dial.get("max_facets", 0)
                    raw_chars = dial.get("max_chars", 0)
                    if type(raw_facets) is int and 0 <= raw_facets <= humanized.MAX_HUMANIZED_FACETS:
                        max_facets = raw_facets
                    if type(raw_chars) is int and 0 <= raw_chars <= humanized.MAX_HUMANIZED_CHARS:
                        max_chars = raw_chars
                    raw_hint_mode = dial.get("cycle_hint_mode", DEFAULT_REPLY_CYCLE_HINT_MODE)
                    if type(raw_hint_mode) is str and raw_hint_mode in REPLY_CYCLE_HINT_MODES:
                        cycle_hint_mode = raw_hint_mode
                except (ValueError, KeyError, TypeError):
                    intensity = None
        for projection in simulations:
            simulation = projection["simulation"]
            sleep_note = ConversationStateContext._sleep_framing_instruction(
                simulation, observed_at=projection.get("observed_at"))
            if (simulation.get("mode") == "feeling_only"
                    or simulation.get("projection_style") == STATE_PROJECTION_STYLE_EMBODIED_PROSE
                    or intensity == 0):
                if sleep_note:
                    blocks.append(sleep_note)
                continue
            dynamics = simulation.get("mood_dynamics") or {}
            hint_mode = cycle_hint_mode
            raw_proj_mode = projection.get("cycle_hint_mode")
            if type(raw_proj_mode) is str and raw_proj_mode in REPLY_CYCLE_HINT_MODES:
                hint_mode = raw_proj_mode
            if hint_mode == "default":
                blocks.append(reply_instruction(simulation, guidance=cycle_guidance))
            elif hint_mode == "phase_preference":
                blocks.append(reply_instruction(simulation, guidance=""))
            blocks.append(mood.prompts.reply(simulation.get("values", {}).get("mood"), dynamics,
                                             neutral=dynamics.get("neutral", True)))
            if sleep_note:
                blocks.append(sleep_note)
        # The role_schedule material already carries the JSON items once; emit rules only here.
        blocks.extend(schedule_instruction(item, include_items=False) for item in schedules)
        if intensity:
            # Zero injects nothing at all; a positive dial adds one bounded block.
            blocks.extend(
                humanized.instruction(
                    projection["simulation"], intensity=intensity,
                    max_facets=max_facets, max_chars=max_chars,
                )
                for projection in simulations
                if projection["simulation"].get("projection_style") != STATE_PROJECTION_STYLE_EMBODIED_PROSE
            )
        return "".join(blocks)
