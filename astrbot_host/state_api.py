"""Authenticated state and calendar API for the host's original pinned target."""

import asyncio
import json
import logging
import time
from datetime import timedelta

from astrbot.api.web import request
from companion_v2.execution.models import TaskError, require
from companion_v2.foundation.outcome import Outcome
from companion_v2.role_work.state.management import StateManagement, _STATE_STATUS_TABLES
from companion_v2.agenda.planning_config import configured_weather_location, configured_weather_max_age
from companion_v2.agenda.weather_reading import WeatherReading
from companion_v2.proactive.weather_alerts import active_official_alerts
from companion_v2.role_work.state.configuration import GROUP, target_for
from companion_v2.storage.read_cache import CONFIGURATION_STORE_TABLES, RevisionReadCache
from companion_v2.storage.runtime import StorageOpenError
from .growth_api import _source
from .management_identity import dashboard_operator

PREFIX = "/astrbot_plugin_private_companion/state"
# Status aggregates calendar, configuration, persona and presence reads under
# one snapshot. A tiny cache plus single-flight keeps concurrent page tabs and
# background refreshes from stacking that work and holding reader connections.
STATE_STATUS_CACHE_SECONDS = 10.0
logger = logging.getLogger(__name__)


class StateWebAPI:
    def __init__(self, controller):
        self.controller = controller
        self._weather_application = None
        self._weather_reading = None
        self._alert_cache = None
        self._status_lock = asyncio.Lock()
        self._status_cache = None

    @staticmethod
    def _plan_tasks_map(app) -> dict:
        existing = getattr(app, "_webui_calendar_plan_tasks", None)
        if isinstance(existing, dict):
            return existing
        created: dict = {}
        try:
            setattr(app, "_webui_calendar_plan_tasks", created)
        except Exception:
            pass
        return created

    async def _handle_calendar_plan(self, username, data):
        from companion_v2.agenda.planning import KIND as PLANNING_KIND
        from companion_v2.agenda.planning_config import (
            SCHEDULE_MODE_ORCHESTRATED,
            planning_values,
        )
        from .web_api import outcome_response

        controller = self.controller
        mode = data.get("mode", "daily")
        refresh = data.get("refresh", True)
        async with controller._control_lock:
            session, runtime, observed_at, resolved_username = self._snapshot(username)
        app = session.application
        target = session.profile.target
        op_key = str(data.get("operation_key") or "").strip()
        if not op_key:
            op_key = f"webui-plan:{mode}:{int(observed_at.timestamp() // 5)}"
        slot = f"webui:{mode}:{op_key}"

        def _preflight():
            operator = dashboard_operator(runtime, resolved_username, at=observed_at)
            manager = StateManagement(app, target)
            manager.life.authorize(operator)
            app.require_running()
            app.calendar.access.check(target, "calendar.write", at=observed_at)
            settings = planning_values(app.role_state.settings(target)[0])
            if not settings["calendar_enabled"]:
                raise TaskError("calendar_disabled", "enable the role-wide calendar switch in schedule and planning settings")
            if settings["schedule_simulation_mode"] != SCHEDULE_MODE_ORCHESTRATED:
                raise TaskError("planning_mode_inactive", "automatic planning is inactive in continuous schedule mode")
            if PLANNING_KIND not in app.calendar_planning.gateway.router.profiles:
                raise TaskError("model_task_unregistered", "planning needs its background profile")
            already = app.calendar_planning.attempted(target, slot)
            return already

        already_attempted = await asyncio.to_thread(_preflight)
        if already_attempted:
            return outcome_response(Outcome.success({
                "state": "already_attempted",
                "mode": mode,
                "refresh": refresh,
                "slot": slot,
                "operation_key": op_key,
                "replayed": True,
            }))

        tasks_map = self._plan_tasks_map(app)
        task_key = (target.key, mode)
        existing_task = tasks_map.get(task_key)
        if existing_task is not None and not existing_task.done():
            return outcome_response(Outcome.success({
                "state": "queued",
                "mode": mode,
                "refresh": refresh,
                "slot": slot,
                "operation_key": op_key,
                "already_running": True,
                "replayed": True,
            }))

        # On-demand bind / refresh so stale policy_revision or cold startup never throws planning_role_changed.
        binding = app.state_maintenance.bindings.get(target.key)
        needs_bind = (
            binding is None
            or not binding[0].same_window(target)
            or binding[0].actor.policy_revision != target.actor.policy_revision
        )
        if needs_bind:
            from .perception_summary_cache import root_controller
            root_ctrl = root_controller(controller)
            bridge = (
                getattr(session, "bridge", None)
                or getattr(getattr(controller, "session", None), "bridge", None)
                or getattr(getattr(root_ctrl, "session", None), "bridge", None)
                or getattr(getattr(root_ctrl, "last_session", None), "bridge", None)
                or getattr(controller, "bridge", None)
                or getattr(root_ctrl, "bridge", None)
            )
            verify_role = getattr(bridge, "verify_role", None) if bridge is not None else None
            if callable(verify_role):
                instruction = await verify_role(target.scope, target.role_binding)
                guard = verify_role
            elif binding is not None:
                instruction, guard = binding[1], binding[2]
            else:
                instruction, guard = "", None
            if hasattr(app, "life_runtime") and callable(getattr(app.life_runtime, "bind", None)):
                app.life_runtime.bind(target, instruction, guard=guard)
            app.state_maintenance.bind(target, instruction, guard=guard)
            if hasattr(app, "contact_schedule") and callable(getattr(app.contact_schedule, "bind_context", None)):
                app.contact_schedule.bind_context(target)
            if getattr(app, "presence", None) is not None and callable(getattr(app.presence, "bind", None)):
                app.presence.bind(target)
        else:
            instruction = binding[1]

        async def _run_plan():
            try:
                report = await app.calendar_planning.run(
                    target,
                    instruction,
                    mode=mode,
                    slot=slot,
                    manual=True,
                    refresh=refresh,
                )
                self._status_cache = None
                if callable(getattr(app, "notify", None)):
                    app.notify()
                from .extension_bus import extension_bus_for
                bus = extension_bus_for(getattr(controller, "context", None)) or extension_bus_for(controller)
                if bus is not None and bus.events.has_subscribers("role.state_changed"):
                    from companion_v2.role_work.state.snapshot_projection import build_schedule_changed_payload
                    schedule_payload = await asyncio.to_thread(
                        build_schedule_changed_payload,
                        app,
                        runtime,
                        target,
                        now=controller.now(),
                        action="calendar.plan",
                        source="state_api",
                        extra={"schedule": report if isinstance(report, dict) else {}, "mode": mode},
                    )
                    bus.emit_event_nowait("role.state_changed", schedule_payload)
                from .perception_summary_cache import invalidate_perception_cache
                invalidate_perception_cache(self.controller, "native_perception")
            except asyncio.CancelledError:
                raise
            except TaskError as error:
                logger.warning("[CompanionV2] WebUI 日程规划未完成 mode=%s code=%s", mode, error.code)
            except Exception as error:
                logger.warning("[CompanionV2] WebUI 日程规划异常 mode=%s error_type=%s", mode, type(error).__name__)
            finally:
                if tasks_map.get(task_key) is asyncio.current_task():
                    tasks_map.pop(task_key, None)

        plan_task = asyncio.create_task(_run_plan(), name=f"companion-v2:webui-calendar-plan:{mode}")
        tasks_map[task_key] = plan_task
        self._status_cache = None
        return outcome_response(Outcome.success({
            "state": "queued",
            "mode": mode,
            "refresh": refresh,
            "slot": slot,
            "operation_key": op_key,
            "replayed": False,
        }))

    async def _alerts(self, app, location, now):
        """Current official alerts for the role location, cached for five minutes."""
        cached = self._alert_cache
        if (cached is not None and cached[0] is app and cached[1] == location
                and timedelta(0) <= now - cached[2] < timedelta(minutes=5)):
            return cached[3]
        events = getattr(getattr(app, "contact_schedule", None), "official_alert_events", None)
        port = getattr(events, "port", None)
        if port is None:
            return []
        try:
            observation = await asyncio.wait_for(port.fetch(location), timeout=6)
            active = active_official_alerts(observation, location, now)
            alerts = [{
                "title": item.headline,
                "event_name": item.event_name,
                "severity": item.severity,
                "sender_name": item.sender_name,
                "issued_at": item.issued_at.isoformat(),
                "ends_at": item.expires_at.isoformat(),
                "description": item.description,
            } for item in active]
        except Exception:
            return []
        self._alert_cache = (app, location, now, alerts)
        return alerts

    def routes(self):
        return [(PREFIX, self.status, ["GET"], "Read role state and calendar"),
                (PREFIX + "/weather", self.weather, ["GET"], "Read configured role weather"),
                (PREFIX + "/command", self.command, ["POST"], "Manage role state and calendar")]

    def _snapshot(self, username=None):
        controller = self.controller
        if controller._terminated:
            raise TaskError("staging_host_terminated", "the plugin has stopped")
        if username is None:
            username = request.username
        if type(username) is not str or not username.strip():
            raise TaskError("dashboard_identity_required", "sign in to the AstrBot Dashboard")
        session = controller.session or controller.last_session
        runtime = controller.runtime
        if session is None or runtime is None:
            raise TaskError("staging_not_initialized", "load an initialized V2 profile first")
        return session, runtime, controller.now(), username

    @staticmethod
    def _status_cache_epoch(runtime, session):
        """Return a targeted state+config epoch token immune to unrelated chat/telemetry writes."""
        main_cache = getattr(runtime, "_read_cache", None)
        if not isinstance(main_cache, RevisionReadCache):
            return getattr(runtime, "write_epoch", 0)
        config_store = getattr(getattr(getattr(session, "application", None), "configuration", None), "store", None)
        if config_store is None:
            config_store = getattr(runtime, "configuration_store", None) or getattr(runtime, "_configuration_store", None)
        if config_store is None or config_store is runtime:
            return main_cache.epoch_token(_STATE_STATUS_TABLES | CONFIGURATION_STORE_TABLES)
        cfg_cache = getattr(config_store, "_read_cache", None)
        if not isinstance(cfg_cache, RevisionReadCache):
            return getattr(runtime, "write_epoch", 0)
        main_tok = main_cache.epoch_token(_STATE_STATUS_TABLES)
        cfg_tok = cfg_cache.epoch_token(CONFIGURATION_STORE_TABLES)
        if main_tok is None or cfg_tok is None:
            return None
        return (main_tok, cfg_tok)

    async def _run(self, data=None, **query):
        from .web_api import outcome_response
        controller = self.controller
        username = request.username
        try:
            if data is None:
                async with controller._control_lock:
                    session, runtime, observed_at, resolved_username = self._snapshot(username)
                epoch_token = self._status_cache_epoch(runtime, session)
                cache_key = (
                    (
                        id(runtime),
                        getattr(runtime, "installation_id", ""),
                        epoch_token,
                        getattr(getattr(session, "application", None), "state", None),
                        resolved_username,
                        repr(sorted(query.items())),
                        int(observed_at.timestamp() // int(STATE_STATUS_CACHE_SECONDS)),
                    )
                    if epoch_token is not None
                    else None
                )
                cached = self._status_cache
                if (cache_key is not None and cached is not None
                        and cached[0] == cache_key and cached[1] > time.monotonic()):
                    return outcome_response(cached[2])

                def execute():
                    operator = dashboard_operator(runtime, resolved_username, at=observed_at)
                    manager = StateManagement(session.application, session.profile.target)
                    status = manager.status(operator, **query)
                    if isinstance(status, dict) and not query.get("after_id"):
                        try:
                            from .capability_health import read_capability_health

                            status["capability_health"] = read_capability_health(controller, session, operator)
                        except Exception as error:
                            logger.debug("State capability overview unavailable error_type=%s", type(error).__name__)
                    return status

                # Single-flight: a second tab waits for this computation instead
                # of opening another minutes-long read snapshot.
                async with self._status_lock:
                    cached = self._status_cache
                    if (cache_key is not None and cached is not None
                            and cached[0] == cache_key and cached[1] > time.monotonic()):
                        return outcome_response(cached[2])
                    result = await asyncio.to_thread(execute)
                    if cache_key is not None and self._status_cache_epoch(runtime, session) == epoch_token:
                        self._status_cache = (cache_key,
                                              time.monotonic() + STATE_STATUS_CACHE_SECONDS, result)
                    return outcome_response(result)
            if isinstance(data, dict) and data.get("action") == "calendar.plan":
                return await self._handle_calendar_plan(username, data)
            async with controller._control_lock:
                session, runtime, observed_at, resolved_username = self._snapshot(username)

                def execute_mutation():
                    operator = dashboard_operator(runtime, resolved_username, at=observed_at)
                    manager = StateManagement(session.application, session.profile.target)
                    return manager.command(operator, data)

                result = await asyncio.to_thread(execute_mutation)
                self._status_cache = None
                if getattr(result, "is_success", False) and isinstance(data, dict):
                    action_name = str(data.get("action") or "")
                    if action_name in ("state.write", "cycle.align", "maintain") or action_name.startswith("calendar."):
                        from .extension_bus import extension_bus_for
                        bus = extension_bus_for(getattr(controller, "context", None)) or extension_bus_for(controller)
                        if bus is not None and bus.events.has_subscribers("role.state_changed"):
                            target = getattr(getattr(session, "profile", None), "target", None)
                            role_id = str(
                                getattr(getattr(getattr(target, "role_binding", None), "role", None), "subject_id", "") or ""
                            ).strip()
                            unwrapped = result.unwrap() if callable(getattr(result, "unwrap", None)) else {}
                            if action_name.startswith("calendar."):
                                from companion_v2.role_work.state.snapshot_projection import build_schedule_changed_payload

                                schedule_payload = await asyncio.to_thread(
                                    build_schedule_changed_payload,
                                    session.application,
                                    runtime,
                                    target,
                                    now=observed_at,
                                    action=action_name,
                                    source="state_api",
                                    extra={"schedule": unwrapped if isinstance(unwrapped, dict) else {}},
                                )
                                bus.emit_event_nowait("role.state_changed", schedule_payload)
                            else:
                                bus.emit_event_nowait("role.state_changed", {
                                    "kind": "mood",
                                    "action": action_name,
                                    "source": "state_api",
                                    "mood_changed": True,
                                    "role_id": role_id,
                                    "state": unwrapped if isinstance(unwrapped, dict) else {},
                                })
                                if action_name == "state.write":
                                    from companion_v2.role_work.state.snapshot_projection import build_role_state_changed_payload

                                    state_payload = build_role_state_changed_payload(
                                        target,
                                        data=data.get("data") if isinstance(data.get("data"), dict) else None,
                                        receipt=unwrapped if isinstance(unwrapped, dict) else None,
                                        updated_at=observed_at,
                                        action=action_name,
                                        source="state_api",
                                    )
                                    bus.emit_event_nowait("role.state_changed", state_payload)
                from .perception_summary_cache import invalidate_perception_cache
                invalidate_perception_cache(self.controller, "native_perception")
                return outcome_response(result)
        except TaskError as error:
            return outcome_response(Outcome.failed(error.code, str(error)))
        except StorageOpenError:
            return outcome_response(Outcome.failed("state_storage_unavailable", "the state store is not available"))
        except (ValueError, TypeError, KeyError, OverflowError):
            return outcome_response(Outcome.failed("state_command_invalid", "invalid state or calendar fields"))

    async def status(self):
        from .web_api import outcome_response
        query = request.query
        try:
            if set(query.keys()) - {"after_id", "limit", "include_history"} or any(
                    len(query.getlist(k)) != 1 for k in query.keys()):
                raise ValueError("unknown or repeated query fields")
            history = query.get("include_history", "0")
            if history not in ("0", "1"):
                raise ValueError("invalid history selection")
            limit = int(query.get("limit", "30"))
            if not 1 <= limit <= 100:
                raise ValueError("invalid page size")
        except (TypeError, ValueError):
            return outcome_response(Outcome.failed("state_query_invalid", "invalid state query"))
        return await self._run(after_id=query.get("after_id", ""), limit=limit, include_history=history == "1")

    @staticmethod
    def _read_weather_context(session, runtime, username, observed_at):
        from companion_v2.role_work.life.timezone_policy import resolve_role_timezone_policy

        app, context = session.application, session.profile.target
        operator = dashboard_operator(runtime, username, at=observed_at)
        with app.runtime.read_snapshot():
            StateManagement(app, context).life.authorize(operator)
            snapshot = require(app.configuration.read(operator, target=target_for(context),
                group_id=GROUP, observed_at=app.now()))
            settings = {name: snapshot.values[GROUP + "." + name] for name in (
                "planning_weather_enabled", "planning_weather_location", "planning_weather_max_age_minutes",
                "planning_timezone")}
            tz_policy = resolve_role_timezone_policy(
                app.runtime, context, planning_timezone=settings["planning_timezone"])
            settings["_timezone_policy"] = tz_policy.document()
        return app, context, settings

    def _weather_context(self, username=None):
        session, runtime, observed_at, resolved_username = self._snapshot(username)
        return self._read_weather_context(session, runtime, resolved_username, observed_at)

    async def weather(self):
        from .web_api import outcome_response
        controller = self.controller
        try:
            query = request.query
            username = request.username
            if (set(query.keys()) - {"refresh"}
                    or any(len(query.getlist(key)) != 1 for key in query.keys())
                    or query.get("refresh", "0") not in ("0", "1")):
                raise ValueError("weather route has invalid query fields")
            force = query.get("refresh", "0") == "1"
            async with controller._control_lock:
                session, runtime, observed_at, resolved_username = self._snapshot(username)
            app, context, settings = await asyncio.to_thread(
                self._read_weather_context, session, runtime, resolved_username, observed_at)
            location = configured_weather_location(settings["planning_weather_location"])
            tz_doc = settings.get("_timezone_policy") or {}
            effective_timezone = tz_doc.get("effective_role_timezone") or settings["planning_timezone"]
            tz_payload = {
                "timezone": effective_timezone,
                "timezone_mode": tz_doc.get("timezone_mode"),
                "user_timezone": tz_doc.get("user_timezone"),
                "configured_role_timezone": tz_doc.get("configured_role_timezone") or settings["planning_timezone"],
            }
            if settings["planning_weather_enabled"] is not True:
                return outcome_response(Outcome.success({"state":"disabled", "location":location.name if location else None,
                    **tz_payload, "server_time":app.now().isoformat()}))
            if location is None:
                raise TaskError("planning_weather_location_required", "set the role location before reading current weather")
            async with controller._control_lock:
                if controller._terminated:
                    raise TaskError("staging_host_terminated", "the plugin has stopped")
                port = app.calendar_planning.weather_port
                if self._weather_application is not app:
                    self._weather_application, self._weather_reading = app, WeatherReading()
                reading = self._weather_reading

            result = await reading.read(port, location, max_age=configured_weather_max_age(settings),
                now=app.now, force=force)
            alerts = await self._alerts(app, location, app.now())

            async with controller._control_lock:
                current_session, current_runtime, current_at, current_user = self._snapshot(username)
            current_app, current_context, current_settings = await asyncio.to_thread(
                self._read_weather_context, current_session, current_runtime, current_user, current_at)
            if current_app is not app or not current_context.same_window(context):
                raise TaskError("staging_context_changed", "the active role changed during the weather read")
            current_location = configured_weather_location(current_settings["planning_weather_location"])
            if (current_settings["planning_weather_enabled"] is not True or current_location != location
                    or configured_weather_max_age(current_settings) != configured_weather_max_age(settings)
                    or app.calendar_planning.weather_port is not port):
                raise TaskError("weather_settings_changed", "weather settings changed during the read")
            current_tz_doc = current_settings.get("_timezone_policy") or {}
            return outcome_response(Outcome.success({**result, "alerts": alerts,
                "timezone": current_tz_doc.get("effective_role_timezone") or current_settings["planning_timezone"],
                "timezone_mode": current_tz_doc.get("timezone_mode"),
                "user_timezone": current_tz_doc.get("user_timezone"),
                "configured_role_timezone": current_tz_doc.get("configured_role_timezone") or current_settings["planning_timezone"],
                "server_time": app.now().isoformat()}))
        except TaskError as error:
            return outcome_response(Outcome.failed(error.code, str(error)))
        except StorageOpenError:
            return outcome_response(Outcome.failed("state_storage_unavailable", "the state store is not available"))
        except (ValueError, TypeError, KeyError, OverflowError):
            return outcome_response(Outcome.failed("state_query_invalid", "invalid weather request"))

    async def command(self):
        from .web_api import outcome_response
        try:
            if request.query:
                raise ValueError("command route does not accept query fields")
            raw = await request.body()
            if len(raw) > 100000:
                raise ValueError("command too large")
            def unique(pairs):
                values = {}
                for key, value in pairs:
                    if key in values:
                        raise ValueError("duplicate field")
                    values[key] = value
                return values
            def finite(value):
                raise ValueError("nonfinite value")
            data = json.loads(raw.decode("utf-8"), object_pairs_hook=unique, parse_constant=finite)
            if type(data) is not dict or type(data.get("action")) is not str:
                raise ValueError("provide an explicit action")
            common = {"action", "operation_key", "view_token", "expected_revision"}
            action = data["action"]
            if action == "configure":
                required = allowed = {"action", "operation_key", "edit_token", "changes"}
                allowed = allowed | {"role_edit_token"}
            elif action == "configure_role":
                required = allowed = {"action", "operation_key", "role_edit_token", "changes"}
            elif action == "configure_window":
                required = allowed = {"action", "operation_key", "edit_token", "changes"}
            elif action == "state.write":
                required, allowed = common | {"data"}, common | {"data", "sources"}
            elif action == "cycle.align":
                required, allowed = common | {"data"}, common | {"data", "settings_token"}
            elif action == "maintain":
                required = allowed = common
            elif action in ("calendar.create", "calendar.revise"):
                required, allowed = common | {"id", "data"}, common | {"id", "data", "sources"}
            elif action == "calendar.presence":
                required = allowed = common | {"id", "data"}
            elif action in ("calendar.accept", "calendar.cancel"):
                required = allowed = common | {"id"}
            elif action == "calendar.exception":
                required = allowed = common | {"id", "data"}
            elif action == "calendar.remind":
                required = allowed = common | {"id", "sequence"}
            elif action == "calendar.plan":
                required = {"action"}
                allowed = {"action", "operation_key", "mode", "refresh", "view_token", "expected_revision"}
            else:
                raise ValueError("unknown action")
            if not required.issubset(data) or set(data) - allowed:
                raise ValueError("unexpected or missing fields")
            if action == "calendar.plan":
                mode = data.get("mode", "daily")
                refresh = data.get("refresh", True)
                if type(mode) is not str or mode not in ("daily", "horizon"):
                    raise ValueError("mode must be daily or horizon")
                if type(refresh) is not bool:
                    raise ValueError("refresh must be boolean")
                if "operation_key" in data and (
                    type(data["operation_key"]) is not str
                    or not data["operation_key"].strip()
                    or len(data["operation_key"]) > 200
                ):
                    raise ValueError("operation_key must be a bounded non-empty string")
                if "view_token" in data and type(data["view_token"]) is not str:
                    raise ValueError("view_token must be a string")
                if "expected_revision" in data and (
                    type(data["expected_revision"]) is not int or data["expected_revision"] < 0
                ):
                    raise ValueError("expected_revision must be a non-negative integer")
            if "sources" in data:
                if type(data["sources"]) is not list or len(data["sources"]) > 8:
                    raise ValueError("provide at most eight sources")
                data["sources"] = tuple(_source(value) for value in data["sources"])
        except (ValueError, TypeError, KeyError, UnicodeError, RecursionError, OverflowError):
            return outcome_response(Outcome.failed("state_command_invalid", "invalid UTF-8 state command"))
        return await self._run(data)
