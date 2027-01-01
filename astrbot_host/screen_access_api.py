"""Dashboard routes for Screen's per-private-window consent."""

import asyncio
import json

from astrbot.api.web import request

from companion_v2.capabilities.screen_access import ACTION, PROVIDER, ScreenAccess
from companion_v2.capabilities.privacy import is_core
from companion_v2.execution.models import TaskError
from companion_v2.foundation.outcome import Outcome

from .capability_role_selection import (
    set_role_selection,
    validate_role_selection_command,
)
from .management_identity import current_request_username, dashboard_operator


PREFIX = "/astrbot_plugin_private_companion/screen-access"


class ScreenAccessWebAPI:
    def __init__(self, controller):
        self.controller = controller

    def routes(self, prefix=PREFIX):
        from .screen_observation_api import ScreenObservationWebAPI
        return [(prefix, self.status, ["GET"], "Read scoped native Screen access"),
                (prefix + "/configure", self.configure, ["POST"], "Set scoped native Screen consent"),
                (prefix + "/role-selection", self.role_selection, ["POST"],
                 "Enable or disable native Screen for one Bot role"),
                (prefix + "/capture-source", self.capture_source, ["POST"],
                 "Select the local or remote Screen device source"),
                (prefix + "/upgrade-screen", self.upgrade_screen, ["POST"],
                 "Upgrade the reviewed native Screen package"),
                *ScreenObservationWebAPI(self.controller).routes(prefix)]

    async def _run(self, command=None):
        from .web_api import outcome_response
        try:
            if request.query:
                raise TaskError("screen_access_request_invalid", "target identity overrides are not accepted")
            username = request.username
            if type(username) is not str or not username.strip() or username.startswith("api_key:"):
                raise TaskError("dashboard_identity_required", "sign in to the AstrBot Dashboard")
            controller = self.controller
            if command is None:
                async with controller._control_lock:
                    if controller._terminated:
                        raise TaskError("staging_host_terminated", "the V2 host has stopped")
                    session = controller.session or controller.last_session
                    runtime = controller.runtime
                    if session is None or runtime is None:
                        raise TaskError("staging_not_initialized", "load the explicit V2 profile first")
                    registry = controller.native_extensions
                    entries = tuple(item for item in registry.declarations()
                        if item.descriptor.tool.action == ACTION) if registry else ()
                    if len(entries) != 1 or registry.current_declaration(entries[0].host_tool_id) != entries[0]:
                        raise TaskError("screen_provider_unavailable", "one active native Screen provider is required")
                    descriptor = entries[0].descriptor
                    if descriptor.binding.provider != PROVIDER:
                        raise TaskError("screen_provider_changed", "the native Screen provider changed")
                    at = controller.now()

                def _read_status():
                    operator = dashboard_operator(runtime, username, at=at)
                    service = ScreenAccess(session.application, session.profile.target, descriptor)
                    state = service.status(operator, at)
                    if is_core(runtime, operator.subject):
                        port = registry.api("companion.screen.native")
                        state["capture_source"] = port.source.snapshot()
                    return state

                result = await asyncio.to_thread(_read_status)
                return outcome_response(Outcome.success(result))
            async with controller._control_lock:
                if controller._terminated:
                    raise TaskError("staging_host_terminated", "the V2 host has stopped")
                session = controller.session or controller.last_session
                if session is None or controller.runtime is None:
                    raise TaskError("staging_not_initialized", "load the explicit V2 profile first")
                registry = controller.native_extensions
                entries = tuple(item for item in registry.declarations()
                    if item.descriptor.tool.action == ACTION) if registry else ()
                if len(entries) != 1 or registry.current_declaration(entries[0].host_tool_id) != entries[0]:
                    raise TaskError("screen_provider_unavailable", "one active native Screen provider is required")
                descriptor = entries[0].descriptor
                if descriptor.binding.provider != PROVIDER:
                    raise TaskError("screen_provider_changed", "the native Screen provider changed")
                at = controller.now()
                operator = dashboard_operator(controller.runtime, username, at=at)
                service = ScreenAccess(session.application, session.profile.target, descriptor)
                if "expected_revision" in command:
                    validate_role_selection_command(command, error_code="screen_access_request_invalid")
                    selection = set_role_selection(
                        controller, operator, "companion.screen.native", session.profile.target, command, at)
                    observer = getattr(registry, "screen_observer", None)
                    if observer is not None:
                        observer.invalidate(scrub=True)
                    result = {"replayed": selection.replayed,
                              "status": service.status(operator, at)}
                else:
                    result = service.configure(operator, command, at)
                    observer = getattr(registry, "screen_observer", None)
                    if observer is not None:
                        observer.invalidate(scrub=True)
                if is_core(controller.runtime, operator.subject):
                    port = registry.api("companion.screen.native")
                    state = result["status"]
                    state["capture_source"] = port.source.snapshot()
                return outcome_response(Outcome.success(result))
        except TaskError as error:
            return outcome_response(Outcome.failed(error.code, str(error)))
        except (ValueError, TypeError, KeyError, UnicodeError, OverflowError):
            return outcome_response(Outcome.failed("screen_access_request_invalid", "invalid Screen access request"))

    async def status(self):
        return await self._run()

    async def capture_source(self):
        from .web_api import outcome_response
        try:
            command = await self._command_body()
            if (request.query or set(command) != {"updates", "revision"}
                    or type(command["updates"]) is not dict or type(command["revision"]) is not str):
                raise ValueError("invalid source command")
            username = request.username
            if type(username) is not str or not username.strip() or username.startswith("api_key:"):
                raise TaskError("dashboard_identity_required", "sign in to the AstrBot Dashboard")
            controller = self.controller
            async with controller._control_lock:
                if controller._terminated:
                    raise TaskError("staging_host_terminated", "the V2 host has stopped")
                if controller.runtime is None or controller.native_extensions is None:
                    raise TaskError("staging_not_initialized", "load the configured V2 profile")
                operator = dashboard_operator(controller.runtime, username, at=controller.now())
                if not is_core(controller.runtime, operator.subject):
                    raise TaskError("core_access_required", "only a core administrator can select the Screen device")
                port = controller.native_extensions.api("companion.screen.native")
                if port is None or not hasattr(port, "source"):
                    raise TaskError("screen_provider_unavailable", "the native Screen provider is unavailable")
                result = port.source.update(command["updates"], command["revision"])
                observer = getattr(controller.native_extensions, "screen_observer", None)
                if observer is not None:
                    observer.invalidate(scrub=True)
                return outcome_response(Outcome.success({"saved": True, "capture_source": result}))
        except TaskError as error:
            return outcome_response(Outcome.failed(error.code, str(error)))
        except (ValueError, TypeError, KeyError, UnicodeError, OSError):
            return outcome_response(Outcome.failed("screen_source_invalid",
                "截图来源保存失败，请核对设备地址、连接密钥并重新读取设置"))

    async def role_selection(self):
        from .web_api import outcome_response
        try:
            return await self._run(await self._command_body())
        except (ValueError, TypeError, KeyError, UnicodeError):
            return outcome_response(Outcome.failed(
                "screen_access_request_invalid", "invalid Screen role selection command"))

    async def configure(self):
        from .web_api import outcome_response
        try:
            return await self._run(await self._command_body())
        except (ValueError, TypeError, KeyError, UnicodeError):
            return outcome_response(Outcome.failed("screen_access_request_invalid", "invalid Screen access command"))

    async def upgrade_screen(self):
        from .web_api import outcome_response
        try:
            username = current_request_username(request)
            if (type(username) is not str or not username.strip() or username != username.strip()
                    or len(username) > 128 or username.startswith("api_key:")):
                raise TaskError("dashboard_identity_required", "sign in to the AstrBot Dashboard")
            if request.query:
                raise ValueError("query fields are not allowed")
            command = await self._command_body()
            if set(command) != {"previous_version", "previous_hash", "expected_revision"}:
                raise ValueError("provide the exact previous package and revision")
            return outcome_response(await self.controller.upgrade_screen(username=username, **command))
        except TaskError as error:
            return outcome_response(Outcome.failed(error.code, str(error)))
        except (ValueError, TypeError, UnicodeError, KeyError):
            return outcome_response(Outcome.failed(
                "staging_screen_upgrade_invalid", "invalid Screen upgrade request"))

    async def _command_body(self):
        raw = await request.body()
        if len(raw) > 4096:
            raise ValueError("request is too large")
        def unique(pairs):
            result = {}
            for key, value in pairs:
                if key in result:
                    raise ValueError("duplicate field")
                result[key] = value
            return result
        command = json.loads(raw.decode("utf-8"), object_pairs_hook=unique,
            parse_constant=lambda _: (_ for _ in ()).throw(ValueError("nonfinite value")))
        if type(command) is not dict:
            raise ValueError("command must be an object")
        return command


__all__ = ["PREFIX", "ScreenAccessWebAPI"]
