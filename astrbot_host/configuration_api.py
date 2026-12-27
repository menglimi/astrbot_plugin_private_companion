"""Dashboard-only editors for the configuration groups the cottage edits itself.

Groups that already had owners and consumers but no read-write route get one
here. Each section keeps its own edit token because the scopes differ: reaction
retrieval is installation-wide, the daily allowance is an installation/role
ceiling, and role behavior settings prefer role defaults with object pages
providing explicit window overrides. Personal permissions and private material
remain on their user, device or relationship routes.
"""

import asyncio
from collections import OrderedDict
from contextlib import nullcontext
from copy import deepcopy
from datetime import date
import json
import logging
import threading
import time
from types import SimpleNamespace

from astrbot.api.web import request
from companion_v2.configuration.management import (AcquaintanceManagement, BusyGateManagement,
                                                   ContentAuthoringManagement,
                                                   DiaryAndRestManagement, GroupParticipationManagement,
                                                   ImageQuotaManagement,
                                                   ImageOutputManagement,
                                                   ImageReviewManagement, KnowledgeManagement,
                                                   LibraryManagement,
                                                   ModelBudgetManagement, ProactiveContactManagement,
                                                   PrivateAccessManagement, StrangerPrivateAccessManagement,
                                                   GroupAccessManagement,
                                                   ReactionRetrievalManagement,
                                                   RecallManagement, ReferenceManagement,
                                                   WebUnderstandingManagement,
                                                   RoleGrowthSkillsManagement,
                                                   ExpressionLearningManagement,
                                                   RoleProfileManagement,
                                                   RelationshipProfileManagement,
                                                   SystemPromptManagement,
                                                   QzoneManagement, PhoneManagement,
                                                   RelayManagement,
                                                   ScreenManagement, WardrobeManagement)
from companion_v2.configuration.models import ConfigurationError
from companion_v2.execution.models import TaskError, digest
from companion_v2.foundation.outcome import Outcome
from companion_v2.foundation.refs import ScopeKind, ScopeRef
from companion_v2.knowledge.configuration import KnowledgeSettings
from companion_v2.model_gateway.maintenance_cache import has_active_write_transaction
from companion_v2.relationships.account_links import KEY as ACCOUNT_LINKS_KEY
from companion_v2.storage.read_cache import RevisionReadCache
from companion_v2.storage.runtime import StorageOpenError

from .knowledge_sources import AstrBotKnowledgeSources

from .management_identity import current_request_username, dashboard_operator


PREFIX = "/astrbot_plugin_private_companion/config"
SECTION_CACHE_MAX_ENTRIES = 128
SECTION_CACHE_TTL_SECONDS = 30.0
_CONFIG_MAIN_CACHE_TABLES = frozenset({
    "identity_policy_metadata",
    "identity_bindings",
    "identity_grants",
    "role_bindings",
    "object_policy_metadata",
    "subject_access_tiers",
    "access_objects",
    "object_access_shares",
    "persona_binding_events",
    "capability_settings",
})
_CONFIG_STORE_CACHE_TABLES = frozenset({
    "configuration_targets",
    "configuration_changes",
    "configuration_values",
    "runtime_metadata",
})
logger = logging.getLogger(__name__)
SECTIONS = {"quota": ImageQuotaManagement, "image_review": ImageReviewManagement,
            "image.output": ImageOutputManagement,
            "busy_gate": BusyGateManagement,
            "content.authoring": ContentAuthoringManagement,
            "reaction": ReactionRetrievalManagement, "budget": ModelBudgetManagement,
            "recall": RecallManagement, "screen": ScreenManagement,
            "web_understanding": WebUnderstandingManagement,
            "relay": RelayManagement,
            # QQ 空间拓展的角色级开关与节流；安装与逐会话同意不在这里，归能力安装路由。
            "qzone": QzoneManagement,
            "device.phone": PhoneManagement,
            "person": AcquaintanceManagement,
            # Known users use role defaults; unbound accounts use installation settings.
            "private_access": PrivateAccessManagement,
            "private_access_installation": StrangerPrivateAccessManagement,
            "group_access": GroupAccessManagement,
            "role.growth.skills": RoleGrowthSkillsManagement,
            "expression.learning": ExpressionLearningManagement,
            "knowledge": KnowledgeManagement, "life": DiaryAndRestManagement,
            "role_profile": RoleProfileManagement,
            "relationship_profile": RelationshipProfileManagement,
            "system.prompts": SystemPromptManagement,
            "library": LibraryManagement,
            "wardrobe": WardrobeManagement, "photo.reference": ReferenceManagement,
            "group_participation": GroupParticipationManagement,
            # 公共联系设置全局保存；个人偏好和授权在私聊用户页单独维护。
            "proactive.contact": ProactiveContactManagement}


def _document(raw, *, expected, optional=()):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("duplicate field")
            result[key] = value
        return result

    data = json.loads(raw.decode("utf-8"), object_pairs_hook=unique,
                      parse_constant=lambda _: (_ for _ in ()).throw(ValueError("nonfinite value")))
    if type(data) is not dict or not expected <= set(data) <= expected | set(optional):
        raise ValueError("unexpected or missing configuration fields")
    return data


def setup_session_allows_unstarted(controller, session):
    """Check the prepared session while the caller holds the lifecycle lock."""
    if controller._terminated or session is not (controller.session or controller.last_session):
        raise TaskError("supervisor_fenced", "the setup session changed before the write")
    return controller.session is session


class ConfigurationWebAPI:
    """One route family for the groups the cottage edits outside their own page."""

    def __init__(self, controller, *, allowed_sections=None, optional_unavailable_sections=(), setup_context=None):
        self.controller = controller
        self.setup_context = setup_context
        self._section_cache = OrderedDict()
        self._section_cache_lock = threading.Lock()
        self._status_inflight = {}
        if allowed_sections is None:
            self.sections = SECTIONS
        else:
            names = tuple(allowed_sections)
            if not names or set(names) - set(SECTIONS) or len(set(names)) != len(names):
                raise ValueError("invalid configuration section allowlist")
            self.sections = {name: SECTIONS[name] for name in names}
        opt_names = tuple(optional_unavailable_sections or ())
        if set(opt_names) - set(SECTIONS):
            raise ValueError("invalid optional unavailable section list")
        self.optional_unavailable_sections = frozenset(name for name in opt_names if name not in self.sections)

    def _invalidate_section_cache(self):
        with self._section_cache_lock:
            self._section_cache.clear()

    def routes(self):
        routes = [(PREFIX, self.status, ["GET"], "Read allowed configuration sections"),
                (PREFIX + "/configure", self.configure, ["POST"],
                 "Save one allowed section with its own edit token"),
                (PREFIX + "/reset-window", self.reset_window, ["POST"],
                 "Reset explicit window overrides for one configuration section")]
        if self.setup_context is None and not getattr(self.controller, "target_id", None):
            routes.extend([
                (PREFIX + "/layers", self.layers_list, ["GET"],
                 "List configuration layers and health status"),
                (PREFIX + "/layers/diff", self.layers_diff, ["GET"],
                 "Inspect explicit overrides and inherited fallback values for one layer"),
                (PREFIX + "/layers/delete", self.layers_delete, ["POST"],
                 "Atomically delete a non-installation configuration layer with JSON undo snapshot"),
                (PREFIX + "/layers/purge-ghosts", self.layers_purge_ghosts, ["POST"],
                 "Atomically purge empty ghost configuration layers"),
            ])
        if "system.prompts" in self.sections and self.setup_context is None:
            routes.append((PREFIX + "/live-injection", self.live_injection, ["GET"],
                           "Read recent in-memory live prompt injection snapshots for the selected window"))
            routes.append((PREFIX + "/live-injection/assembly-inspect", self.assembly_inspect, ["GET"],
                           "Dry-run read-only end-to-end prompt assembly breakdown across 5 scenarios"))
        if "group_participation" in self.sections:
            routes.extend([
                (PREFIX + "/behavior", self.behavior_status, ["GET"], "Read role-owned group habits"),
                (PREFIX + "/behavior/command", self.behavior_command, ["POST"], "Review one learned group habit"),
                (PREFIX + "/group-repeat/interrupt-images/upload", self.upload_group_repeat_interrupt_image, ["POST"],
                 "Upload one role-scoped group repeat interrupt image"),
                (PREFIX + "/group-repeat/interrupt-images/file", self.get_group_repeat_interrupt_image_file, ["GET"],
                 "Read one role-scoped group repeat interrupt image preview"),
                (PREFIX + "/group-repeat/interrupt-images/file/<filename>", self.get_group_repeat_interrupt_image_file, ["GET"],
                 "Read one role-scoped group repeat interrupt image file"),
                (PREFIX + "/group-repeat/sticker-candidates", self.list_group_repeat_sticker_candidates, ["GET"],
                 "List role sticker library thumbnails for group repeat interruption"),
                (PREFIX + "/group-repeat/interrupt-images/delete", self.delete_group_repeat_interrupt_image, ["POST"],
                 "Delete uploaded group repeat interrupt image or unlink sticker reference"),
                (PREFIX + "/group-repeat/interrupt-images/<image_id>", self.delete_group_repeat_interrupt_image, ["DELETE"],
                 "Delete uploaded group repeat interrupt image or unlink sticker reference"),
            ])
        if "device.phone" in self.sections:
            routes.append((PREFIX + "/phone-connection", self.phone_connection, ["POST"], "Set up an Android phone for this role"))
            routes.append((PREFIX + "/phone-task", self.phone_task, ["POST"], "Start or inspect a private phone task"))
            routes.append((PREFIX + "/phone-activity", self.phone_activity, ["GET"], "Read the phone diary for this window"))
            routes.append((PREFIX + "/phone-activity/delete", self.delete_phone_activity, ["POST"],
                           "Remove selected phone diary records for this window"))
            routes.append((PREFIX + "/phone-activity/manage", self.manage_phone_activity, ["POST"],
                           "Review an archived phone step or edit a learned practice"))
        return routes

    async def delete_phone_activity(self):
        return await self._write_phone_activity(delete=True)

    async def manage_phone_activity(self):
        return await self._write_phone_activity(delete=False)

    async def _write_phone_activity(self, *, delete):
        from .web_api import outcome_response

        try:
            username = request.username
            if type(username) is not str or not username.strip() or username.startswith("api_key:"):
                raise TaskError("dashboard_identity_required", "sign in to the AstrBot Dashboard")
            raw = await request.body()
            if request.query or len(raw) > 16384:
                raise ValueError("invalid phone diary edit request")
            if delete:
                data = _document(raw, expected={"record_ids"})
                identifiers = data["record_ids"]
                if (type(identifiers) is not list or not 1 <= len(identifiers) <= 100
                        or any(type(item) is not str or not item.startswith("phone-") or len(item) > 64
                               for item in identifiers)
                        or len(set(identifiers)) != len(identifiers)):
                    raise ValueError("provide distinct phone task IDs")
            else:
                data = _document(raw, expected={"kind", "id", "revision"},
                                 optional={"step", "judgment", "note", "state", "condition", "steps", "check", "avoid"})
            controller = self.controller
            async with controller._control_lock:
                if controller._terminated:
                    raise TaskError("staging_host_terminated", "plugin is stopped")
                session, runtime = controller.session or controller.last_session, controller.runtime
                if session is None or runtime is None:
                    raise TaskError("staging_not_initialized", "load the V2 profile first")
                context = await self._management_context(controller, session, "", "")

                def edit():
                    operator = dashboard_operator(runtime, username, at=controller.now())
                    management = PhoneManagement(session.application, context)
                    return (management.delete_activity(operator, identifiers) if delete
                            else management.manage_activity(operator, data))

                return outcome_response(await asyncio.to_thread(edit))
        except (TaskError, ConfigurationError) as error:
            return outcome_response(Outcome.failed(error.code, str(error)))
        except StorageOpenError:
            return outcome_response(Outcome.failed("configuration_storage_unavailable", "the configuration store is not available"))
        except (ValueError, TypeError, KeyError, RecursionError):
            return outcome_response(Outcome.failed("phone_activity_request_invalid", "invalid phone diary edit request"))

    async def phone_activity(self):
        from .web_api import outcome_response

        try:
            username = request.username
            if type(username) is not str or not username.strip() or username.startswith("api_key:"):
                raise TaskError("dashboard_identity_required", "sign in to the AstrBot Dashboard")
            query = request.query
            keys = set(query.keys())
            view = query.get("view", "overview")
            before, day = query.get("before", ""), query.get("day", "")
            if any(len(query.getlist(key)) != 1 for key in keys):
                raise ValueError("duplicate phone diary query field")
            record_id, step = "", 0
            if view == "record":
                record_id = query.get("record", "")
                if keys != {"view", "record"} or type(record_id) is not str or len(record_id) > 64:
                    raise ValueError("invalid phone diary record query")
            elif view == "screenshot":
                record_id, step_text = query.get("record", ""), query.get("step", "")
                if (keys != {"view", "record", "step"} or type(record_id) is not str or len(record_id) > 64
                        or type(step_text) is not str or not step_text.isascii() or not step_text.isdecimal()
                        or not 1 <= len(step_text) <= 2 or int(step_text) < 1):
                    raise ValueError("invalid phone screenshot query")
                step = int(step_text)
            elif (keys - {"view", "before", "day"} or view not in ("overview", "live", "skills", "experience", "history")
                  or type(before) is not str or len(before) > 64 or type(day) is not str
                  or ((before or day) and view != "history")
                  or (day and (len(day) != 10 or date.fromisoformat(day).isoformat() != day))):
                raise ValueError("invalid phone diary query")
            controller = self.controller
            if controller._terminated:
                raise TaskError("staging_host_terminated", "plugin is stopped")
            session, runtime = controller.session or controller.last_session, controller.runtime
            if session is None or runtime is None:
                raise TaskError("staging_not_initialized", "load the V2 profile first")
            context = await self._management_context(controller, session, "", "")

            def read():
                operator = dashboard_operator(runtime, username, at=controller.now())
                return PhoneManagement(session.application, context).activity(
                    operator, view=view, before=before, day=day, record_id=record_id, step=step)

            return outcome_response(await asyncio.to_thread(read))
        except (TaskError, ConfigurationError) as error:
            return outcome_response(Outcome.failed(error.code, str(error)))
        except StorageOpenError:
            return outcome_response(Outcome.failed("configuration_storage_unavailable", "the configuration store is not available"))
        except (ValueError, TypeError, KeyError, OverflowError):
            return outcome_response(Outcome.failed("phone_activity_request_invalid", "invalid phone diary query"))

    async def phone_task(self):
        from companion_v2.capabilities.privacy import is_core
        from .management_identity import current_request_username, require_management_operator
        from .web_api import outcome_response

        try:
            username = current_request_username(request)
            if type(username) is not str or not username.strip() or username.startswith("api_key:"):
                raise TaskError("dashboard_identity_required", "sign in to the AstrBot Dashboard")
            raw = await request.body()
            if request.query or len(raw) > 4096:
                raise ValueError("invalid phone task request")
            data = _document(raw, expected={"action"}, optional=("goal", "shopping", "task_id"))
            controller = self.controller
            async with controller._control_lock:
                session = controller.session
                runtime = controller.runtime
                if controller._terminated or session is None or runtime is None:
                    raise TaskError("phone_unavailable", "start the plugin before running a phone task")
                at = controller.now()
            context = await self._management_context(controller, session, "", "")

            def _execute_phone_task():
                operator = require_management_operator(runtime, username, at=at, allow_api_key=False)
                if not is_core(runtime, operator.subject):
                    raise TaskError("phone_admin_required", "phone tasks require an authenticated administrator")
                app = session.application
                app.require_running()
                if app.private_access_gate.denied(context, at=at):
                    raise TaskError("private_access_dialogue_denied", "the target private route is unavailable")
                service = app.phone_actions
                if data["action"] == "start" and set(data) <= {"action", "goal", "shopping"}:
                    if type(data.get("goal")) is not str or type(data.get("shopping", False)) is not bool:
                        raise ValueError("invalid phone goal")
                    return service.create(context, data["goal"], shopping=data.get("shopping", False))
                if data["action"] == "status" and set(data) == {"action", "task_id"}:
                    return service.status(context, data["task_id"])
                raise ValueError("unknown phone task request")

            result = await asyncio.to_thread(_execute_phone_task)
            return outcome_response(Outcome.success(result))
        except (TaskError, ConfigurationError) as error:
            return outcome_response(Outcome.failed(error.code, str(error), details=getattr(error, "details", None)))
        except (ValueError, TypeError, KeyError, UnicodeError, RecursionError):
            return outcome_response(Outcome.failed("phone_task_request_invalid", "invalid UTF-8 phone task request"))

    async def phone_connection(self):
        from .web_api import outcome_response
        try:
            username = request.username
            if type(username) is not str or not username.strip() or username.startswith("api_key:"):
                raise TaskError("dashboard_identity_required", "sign in to the AstrBot Dashboard")
            raw = await request.body()
            if request.query or len(raw) > 2048:
                raise ValueError("invalid phone connection request")
            data = _document(raw, expected={"action"},
                             optional=("address", "code", "serial", "edit_token", "operation_key",
                                       "include_diagnostics", "target_id", "role_id"))
            include_diagnostics = data.pop("include_diagnostics", False)
            if type(include_diagnostics) is not bool:
                raise ValueError("invalid diagnostic flag")
            target_id = data.pop("target_id", "")
            role_id = data.pop("role_id", "")
            if type(target_id) is not str or type(role_id) is not str:
                raise ValueError("invalid target or role selection")
            controller = self.controller
            if controller._terminated:
                raise TaskError("staging_host_terminated", "plugin is stopped")
            session, runtime = controller.session or controller.last_session, controller.runtime
            if session is None or runtime is None:
                raise TaskError("staging_not_initialized", "load the V2 profile first")
            context = await self._management_context(controller, session, target_id, role_id)

            def connect():
                operator = dashboard_operator(runtime, username, at=controller.now())
                return PhoneManagement(session.application, context).connection(
                    operator, data, include_diagnostics=include_diagnostics)

            result = await asyncio.to_thread(connect)
            if data.get("action") == "use":
                self._invalidate_section_cache()
            return outcome_response(result)
        except (TaskError, ConfigurationError) as error:
            return outcome_response(Outcome.failed(error.code, str(error), details=getattr(error, "details", None)))
        except StorageOpenError:
            return outcome_response(Outcome.failed("configuration_storage_unavailable", "the configuration store is not available"))
        except (ValueError, TypeError, KeyError, UnicodeError, RecursionError, OverflowError):
            return outcome_response(Outcome.failed("device_phone_connection_invalid", "invalid UTF-8 phone connection request"))

    async def _run_behavior(self, *, command=False):
        from companion_v2.conversation.behavior.management import BehaviorManagement
        from .web_api import outcome_response
        try:
            username = request.username
            if type(username) is not str or not username.strip() or username.startswith("api_key:"):
                raise TaskError("dashboard_identity_required", "sign in to the AstrBot Dashboard")
            if request.query:
                raise TaskError("group_behavior_command_invalid", "unexpected behavior query")
            data = None
            if command:
                raw = await request.body()
                if len(raw) > 4096:
                    raise ValueError("behavior command is too large")
                data = _document(raw, expected={"group_key", "habit_id", "enabled", "revision"})
            if not command:
                async with self.controller._control_lock:
                    controller = self.controller
                    if controller._terminated:
                        raise TaskError("staging_host_terminated", "plugin is stopped")
                    session = controller.session or controller.last_session
                    runtime = controller.runtime
                    if session is None or runtime is None:
                        raise TaskError("staging_not_initialized", "load the V2 profile first")
                    observed_at = controller.now()

                def load_behavior():
                    operator = dashboard_operator(runtime, username, at=observed_at)
                    manager = BehaviorManagement(session.application, session.profile.target)
                    return manager.status(operator)

                return outcome_response(Outcome.success(await asyncio.to_thread(load_behavior)))
            async with self.controller._control_lock:
                controller = self.controller
                if controller._terminated:
                    raise TaskError("staging_host_terminated", "plugin is stopped")
                session = controller.session or controller.last_session
                runtime = controller.runtime
                if session is None or runtime is None:
                    raise TaskError("staging_not_initialized", "load the V2 profile first")
                observed_at = controller.now()

                def run_behavior_command():
                    operator = dashboard_operator(runtime, username, at=observed_at)
                    manager = BehaviorManagement(session.application, session.profile.target)
                    return manager.command(operator, data)

                payload = await asyncio.to_thread(run_behavior_command)
                return outcome_response(Outcome.success(payload))
        except (TaskError, ConfigurationError) as error:
            return outcome_response(Outcome.failed(error.code, str(error), details=getattr(error, "details", None)))
        except StorageOpenError:
            return outcome_response(Outcome.failed("configuration_storage_unavailable", "the configuration store is not available"))
        except (ValueError, TypeError, KeyError, UnicodeError):
            return outcome_response(Outcome.failed("group_behavior_command_invalid", "invalid behavior request"))

    async def behavior_status(self):
        return await self._run_behavior()

    async def behavior_command(self):
        return await self._run_behavior(command=True)

    async def live_injection(self):
        """Read recent in-memory live prompt injection snapshots (zero SQLite writes)."""
        from companion_v2.conversation.live_injection_inspector import (
            MAX_TURNS_PER_WINDOW,
            get_live_injection_inspector,
            window_key_for,
        )
        from .web_api import outcome_response
        try:
            username = current_request_username(request)
            if (type(username) is not str or not username.strip()
                    or username != username.strip() or len(username) > 128
                    or username.startswith("api_key:")):
                raise TaskError("dashboard_identity_required", "sign in to the AstrBot Dashboard")
            query = request.query
            if (set(query.keys()) - {"target_id", "role_id", "limit"}
                    or any(len(query.getlist(key)) != 1 for key in query.keys())):
                raise TaskError("configuration_request_invalid", "unexpected live-injection query")
            raw_limit = query.get("limit", "")
            if raw_limit:
                if raw_limit not in ("1", "2", "3"):
                    raise TaskError("configuration_request_invalid", "limit must be between 1 and 3")
                limit = int(raw_limit)
            else:
                limit = MAX_TURNS_PER_WINDOW
            controller = self.controller
            if getattr(controller, "target_id", None):
                controller = controller.controller
            if controller._terminated:
                raise TaskError("staging_host_terminated", "plugin is stopped")
            runtime = controller.runtime
            if runtime is None:
                raise TaskError("staging_not_initialized", "load the V2 profile first")
            observed_at = controller.now()
            operator = await asyncio.to_thread(
                dashboard_operator, runtime, username, at=observed_at, allow_binding=False,
            )
            session = controller.session or controller.last_session
            if session is None:
                raise TaskError("staging_not_initialized", "load the V2 profile first")
            application = session.application
            context = await self._management_context(
                controller, session, query.get("target_id", ""), query.get("role_id", ""),
                exact_window=True,
            )
            if context.scope.kind not in (ScopeKind.PRIVATE, ScopeKind.GROUP):
                raise TaskError("configuration_target_unavailable", "select a chat window")

            def read_live():
                SystemPromptManagement(application, context)._authorize(operator, "configuration.read")
                inspector = get_live_injection_inspector(application)
                win_key = window_key_for(context)
                turns = inspector.recent_turns(win_key, limit=limit) if inspector is not None else ()
                scope = getattr(context, "scope", None)
                scope_kind = getattr(getattr(scope, "kind", None), "value", "private")
                return {
                    "storage_mode": "memory_only",
                    "sqlite_writes": 0,
                    "kv_cache_impact": "zero_byte_change",
                    "max_turns": MAX_TURNS_PER_WINDOW,
                    "window_fingerprint": win_key[:12] if win_key else "",
                    "scope_kind": scope_kind,
                    "turns": list(turns),
                }

            payload = await asyncio.to_thread(read_live)
            return outcome_response(Outcome.success(payload))
        except (TaskError, ConfigurationError) as error:
            return outcome_response(Outcome.failed(error.code, str(error), details=getattr(error, "details", None)))
        except StorageOpenError:
            return outcome_response(Outcome.failed(
                "configuration_storage_unavailable", "the configuration store is not available"))
        except (ValueError, TypeError, KeyError, UnicodeError):
            return outcome_response(Outcome.failed(
                "configuration_request_invalid", "invalid live-injection request"))

    async def assembly_inspect(self):
        """Dry-run read-only end-to-end request assembly inspector across 5 scenarios (PC #730)."""
        from companion_v2.conversation.request_assembly_inspector import (
            SCENARIOS,
            inspect_request_assembly,
        )
        from .web_api import outcome_response
        try:
            username = current_request_username(request)
            if (type(username) is not str or not username.strip()
                    or username != username.strip() or len(username) > 128
                    or username.startswith("api_key:")):
                raise TaskError("dashboard_identity_required", "sign in to the AstrBot Dashboard")
            query = request.query
            if (set(query.keys()) - {"target_id", "role_id", "scenario"}
                    or any(len(query.getlist(key)) != 1 for key in query.keys())):
                raise TaskError("configuration_request_invalid", "unexpected assembly-inspect query")
            scenario = (query.get("scenario") or "private").strip().lower()
            if scenario not in SCENARIOS:
                raise TaskError("configuration_request_invalid", "unsupported assembly-inspect scenario")
            controller = self.controller
            if getattr(controller, "target_id", None):
                controller = controller.controller
            if controller._terminated:
                raise TaskError("staging_host_terminated", "plugin is stopped")
            runtime = controller.runtime
            if runtime is None:
                raise TaskError("staging_not_initialized", "load the V2 profile first")
            observed_at = controller.now()
            operator = await asyncio.to_thread(
                dashboard_operator, runtime, username, at=observed_at, allow_binding=False,
            )
            session = controller.session or controller.last_session
            if session is None:
                raise TaskError("staging_not_initialized", "load the V2 profile first")
            application = session.application
            context = await self._management_context(
                controller, session, query.get("target_id", ""), query.get("role_id", ""),
                exact_window=True,
            )

            def run_dry_inspect():
                SystemPromptManagement(application, context)._authorize(operator, "configuration.read")
                return inspect_request_assembly(
                    application, context, scenario=scenario, now=observed_at,
                )

            payload = await asyncio.to_thread(run_dry_inspect)
            return outcome_response(Outcome.success(payload))
        except (TaskError, ConfigurationError) as error:
            return outcome_response(Outcome.failed(error.code, str(error)))
        except StorageOpenError:
            return outcome_response(Outcome.failed(
                "configuration_storage_unavailable", "the configuration store is not available"))
        except (ValueError, TypeError, KeyError, UnicodeError):
            return outcome_response(Outcome.failed(
                "configuration_request_invalid", "invalid assembly-inspect request"))

    async def _management_context(self, controller, session, target_id, role_id, *, exact_window=False):
        """Resolve the page's selected target instead of always the private profile."""
        # TargetControllerView already resolves and validates the role route.
        # TaskContext has no target_id; compare the page selection with the
        # scoped controller instead of reinterpreting it as a different window.
        route = self.controller
        route_target = getattr(route, "target_id", None)
        if route_target:
            settings = getattr(controller, "settings", None)
            canonical_role = (
                settings.canonical_role_id(role_id)
                if role_id and settings is not None and hasattr(settings, "canonical_role_id")
                else role_id
            )
            if ((target_id and target_id != route_target)
                    or (canonical_role and canonical_role != route.role_id)):
                raise TaskError("configuration_target_changed",
                                "the selected target or role differs from the configuration route")
            if not exact_window:
                return session.profile.target
            target_id, role_id = route_target, route.role_id
        else:
            active = session.profile.target
            if not target_id or target_id == getattr(active, "target_id", None):
                if exact_window and role_id and active.role_binding.role.subject_id != role_id:
                    raise TaskError("configuration_target_changed", "the selected role changed")
                return active
            # Installation editors have no per-window target to switch to.
            if getattr(getattr(active, "scope", None), "kind", None) is ScopeKind.SYSTEM:
                return active
        from .group_settings import GroupTarget
        try:
            target = controller.settings.target(target_id)
        except (KeyError, AttributeError):
            raise TaskError("configuration_target_unavailable",
                            "the selected target is unavailable") from None
        if target is None:
            raise TaskError("configuration_target_unavailable", "the selected target is unavailable")
        if not isinstance(target, GroupTarget):
            if exact_window and route_target:
                return await asyncio.to_thread(controller.authority.context, target_id, role_id)
            raise TaskError("configuration_target_inactive",
                            "only the active private conversation can edit its settings")
        bridge = session.bridge.groups
        account = bridge.accounts.get((target.platform_id, target.account_id))
        if account is None:
            raise TaskError("configuration_target_unavailable", "the selected group account is unavailable")
        conversation_id, role, _instruction = await bridge._role(account, target.group_id)
        if role_id and role.subject_id != role_id:
            raise TaskError("configuration_target_changed", "the selected group now uses another role")
        scope = ScopeRef(controller.runtime.installation_id, target.platform_id, ScopeKind.GROUP,
                         target.group_id, target.bot_id, target.account_id, conversation_id, target.group_id)
        if bridge.target_for_scope(scope) != target:
            raise TaskError("configuration_target_changed", "the selected group route changed")
        resolved = await asyncio.to_thread(
            session.application.tasks.identity.resolve_role,
            scope,
            observed_at=controller.now(),
        )
        binding = resolved.unwrap() if resolved.is_success else SimpleNamespace(role=role, revision=0)
        if binding.role != role:
            raise TaskError("configuration_target_changed", "the group role binding changed")
        return SimpleNamespace(scope=scope, role_binding=binding,
            key=digest(["group-config-context.v1", scope.document(), binding.revision]),
            management_scope="group")

    async def _run(self, action):
        from .web_api import outcome_response
        try:
            username = request.username
            if type(username) is not str or not username.strip() or username.startswith("api_key:"):
                raise TaskError("dashboard_identity_required", "sign in to the AstrBot Dashboard")
            query = request.query
            query_keys = set(query.keys())
            if (query_keys - {"sections", "target_id", "role_id"}
                    or any(len(query.getlist(key)) != 1 for key in query_keys)):
                raise TaskError("configuration_request_invalid", "unexpected configuration query")
            data = None
            if action == "configure":
                raw = await request.body()
                # role_profile carries an optional 24 KiB JPEG avatar data URL
                # (~32.8 KB base64) alongside persona fields; allow up to 96 KB
                # for role_profile while keeping the 32 KB ceiling elsewhere.
                if len(raw) > 98304:
                    raise TaskError("configuration_payload_too_large",
                                    "configuration request exceeds 96 KB limit")
                data = _document(raw, expected={"section", "operation_key", "edit_token", "changes"},
                                 optional=("reset", "target_id", "role_id", "allow_partial"))
                if data["section"] != "role_profile" and len(raw) > 32768:
                    raise TaskError("configuration_payload_too_large",
                                    "configuration request exceeds 32 KB limit")
                if data["section"] not in self.sections:
                    raise TaskError("configuration_request_invalid", "unknown configuration section")
                reset = data.get("reset", [])
                if (type(data["operation_key"]) is not str or not data["operation_key"].strip()
                        or len(data["operation_key"]) > 128 or type(data["edit_token"]) is not str
                        or len(data["edit_token"]) != 64 or type(data["changes"]) is not dict
                        or (not data["changes"] and not reset)
                        or ("allow_partial" in data and type(data["allow_partial"]) is not bool)
                        or type(reset) is not list or any(type(name) is not str for name in reset)
                        or len(set(reset)) != len(reset)):
                    raise ValueError("provide a stable operation key, edit token and explicit changes")
            # 这里刻意不拿 controller._control_lock：同一个 Dashboard 里目录、
            # 状态、模型等请求都可能在这把锁里跑上几秒，配置保存排在它们后面
            # 就会撞上前端的 15 秒上限（表现出来就是「保存中…」很久 + 未确认）。
            # 写入本身由 edit_token 与 tasks.check_generation() 两道栅栏保护，
            # 不依赖控制锁串行；这里只取一次控制器当前快照。
            controller = self.controller
            if controller._terminated:
                raise TaskError("staging_host_terminated", "plugin is stopped")
            requested = self._requested(query) if action == "status" else (data["section"],)
            if self.setup_context is not None:
                if {"target_id", "role_id"} & (query_keys | set(data or {})):
                    raise TaskError("configuration_request_invalid", "setup uses the confirmed administrator window")
                session, context, _instruction = await self.setup_context()
            elif requested == ("role_profile",) and hasattr(controller, "role_session"):
                session = await asyncio.to_thread(controller.role_session)
            else:
                session = controller.session or controller.last_session
            if session is None or controller.runtime is None:
                raise TaskError("staging_not_initialized", "load the V2 profile first")
            runtime = controller.runtime
            application = session.application
            if self.setup_context is None:
                context = await self._management_context(
                    controller, session,
                    data.get("target_id", "") if isinstance(data, dict) else query.get("target_id", ""),
                    data.get("role_id", "") if isinstance(data, dict) else query.get("role_id", ""))
            observed_at = controller.now()
            if action == "status":
                def read_all():
                    operator = dashboard_operator(runtime, username, at=observed_at)
                    return self._read_sections_sync(application, context, operator, requested)

                flight_key = (id(application), getattr(context, "key", None), username)
                flight = self._status_inflight.get(flight_key)
                if flight is None:
                    flight = [asyncio.Lock(), 0]
                    self._status_inflight[flight_key] = flight
                flight[1] += 1
                try:
                    async with flight[0]:
                        sections, section_errors = await asyncio.to_thread(read_all)
                finally:
                    flight[1] -= 1
                    if flight[1] <= 0 and self._status_inflight.get(flight_key) is flight:
                        self._status_inflight.pop(flight_key, None)
                await self._enrich_knowledge_section(sections, host_context=controller.context)
                self._enrich_group_participation_section(sections, host_context=controller.context)
                await self._enrich_group_participation_previews(sections, app=application, context=context)
                result = Outcome.success({"sections": sections, "section_errors": section_errors})
            else:
                started = time.perf_counter()
                screen_values = None

                def write():
                    nonlocal screen_values
                    operator = dashboard_operator(runtime, username, at=observed_at)
                    editor = SECTIONS[data["section"]](application, context)
                    body = {key: data[key] for key in ("operation_key", "edit_token", "changes")}
                    if reset:
                        body["reset_to_inherit"] = reset
                    if "allow_partial" in data:
                        body["allow_partial"] = data["allow_partial"]
                    if self.setup_context is not None:
                        saved = editor.configure(operator, body,
                            allow_unstarted=setup_session_allows_unstarted(controller, session))
                    else:
                        saved = editor.configure(operator, body)
                    if saved.is_success:
                        if data["section"] == "screen":
                            try:
                                from companion_v2.screen.configuration import (
                                    GROUP as SCREEN_GROUP,
                                    ScreenConfigurationOwner,
                                    configuration_fields as screen_fields,
                                    target_for as screen_target_for,
                                )
                                snap = ScreenConfigurationOwner(runtime).read(
                                    screen_target_for(context), screen_fields())
                                screen_values = {
                                    key.removeprefix(SCREEN_GROUP + "."): item.value
                                    for key, item in snap.fields.items()
                                }
                            except Exception:
                                screen_values = dict(data["changes"])
                        # The operation receipt confirms the write. Pages refresh status
                        # separately so a slow projection cannot turn a committed write
                        # into an unconfirmed POST.
                        return Outcome.success({"result": saved.unwrap()})
                    return saved

                # V2 存储是同步 SQLite（单连接 + 全局锁）。放到工作线程里执行，
                # 事务再慢也只占用那个线程，不会卡住 AstrBot 的事件循环。
                result = await asyncio.to_thread(write)
                if data["section"] == "screen" and result.is_success:
                    observer = getattr(getattr(controller, "native_extensions", None), "screen_observer", None)
                    if observer is not None:
                        values = screen_values if isinstance(screen_values, dict) else data["changes"]
                        observer.invalidate(scrub=not bool(values.get("background_presence_enabled")))
                        if not bool(values.get("reply_auto_capture_enabled")):
                            clear_cooldown = getattr(observer, "clear_reply_capture_cooldown", None)
                            if callable(clear_cooldown):
                                clear_cooldown()
                self._invalidate_section_cache()
                elapsed_ms = round((time.perf_counter() - started) * 1000)
                if elapsed_ms >= 500:
                    logger.warning("[CompanionV2] 配置保存耗时 section=%s ms=%s",
                                   data["section"], elapsed_ms)
            return outcome_response(result)
        except (TaskError, ConfigurationError) as error:
            return outcome_response(Outcome.failed(error.code, str(error), details=getattr(error, "details", None)))
        except StorageOpenError:
            # 写入改到工作线程后，插件可能在两次取用之间完成重载并关掉运行时。
            # 这时给一个可重试的明确结果，而不是让异常冒成 500。
            return outcome_response(Outcome.failed(
                "configuration_storage_unavailable", "the configuration store is not available"))
        except (ValueError, TypeError, KeyError, UnicodeError, RecursionError, OverflowError) as error:
            logger.warning("[CompanionV2] 配置接口请求无效 action=%s error_type=%s",
                           action, type(error).__name__)
            detail = str(error).strip() if isinstance(error, ValueError) else ""
            reason = detail if detail in {
                "configuration request is too large",
                "duplicate field",
                "nonfinite value",
                "unexpected or missing configuration fields",
                "provide a stable operation key, edit token and explicit changes",
            } else "invalid UTF-8 configuration request"
            return outcome_response(Outcome.failed("configuration_request_invalid", reason))

    def _requested(self, query):
        raw = query.get("sections", "") or ""
        wanted = tuple(self.sections) if not raw else tuple(part.strip() for part in raw.split(",") if part.strip())
        readable = set(self.sections) | set(self.optional_unavailable_sections)
        if not wanted or set(wanted) - readable or len(set(wanted)) != len(wanted):
            raise TaskError("configuration_request_invalid", "unknown configuration section")
        return wanted

    @staticmethod
    def _config_cache_token(app, runtime, config_store):
        """Return an O(1) revision token covering configuration, identity, policy, and account links.

        Unlike a whole-database write counter, unrelated background ticks or
        conversation turns in the main store do not falsely invalidate cached
        configuration sections.
        """
        if runtime is None or has_active_write_transaction(runtime):
            return None
        store = config_store if config_store is not None else runtime
        registry = getattr(getattr(app, "configuration", None), "registry", None)
        schema_fp = getattr(registry, "fingerprint", None)
        main_cache = getattr(runtime, "_read_cache", None)
        cfg_cache = getattr(store, "_read_cache", None)
        if isinstance(main_cache, RevisionReadCache) and isinstance(cfg_cache, RevisionReadCache):
            if store is runtime:
                tok = main_cache.epoch_token(_CONFIG_MAIN_CACHE_TABLES | _CONFIG_STORE_CACHE_TABLES)
                if tok is None:
                    return None
                return ("epoch", tok, schema_fp)
            main_tok = main_cache.epoch_token(_CONFIG_MAIN_CACHE_TABLES)
            cfg_tok = cfg_cache.epoch_token(_CONFIG_STORE_CACHE_TABLES)
            if main_tok is None or cfg_tok is None:
                return None
            return ("epoch", main_tok, cfg_tok, schema_fp)
        read_main = getattr(runtime, "read_one", None)
        read_cfg = getattr(store, "read_one", None)
        if not callable(read_main) or not callable(read_cfg):
            return None
        try:
            main_row = read_main(
                """SELECT
                       (SELECT COALESCE(revision, 0) FROM identity_policy_metadata WHERE singleton = 1),
                       (SELECT COALESCE(revision, 0) FROM object_policy_metadata WHERE singleton = 1),
                       (SELECT COALESCE(MAX(sequence), 0) FROM persona_binding_events),
                       (SELECT COUNT(*) || ':' || COALESCE(SUM(revision), 0) FROM capability_settings)""",
                (),
            )
            cfg_row = read_cfg(
                """SELECT
                       (SELECT COUNT(*) || ':' || COALESCE(SUM(revision), 0) FROM configuration_targets),
                       (SELECT COALESCE(MAX(sequence), 0) FROM configuration_changes),
                       (SELECT COUNT(*) || ':' || COALESCE(SUM(revision), 0) FROM configuration_values),
                       (SELECT COALESCE(value, '') FROM runtime_metadata WHERE key = ?)""",
                (ACCOUNT_LINKS_KEY,),
            )
        except Exception:
            return None
        return (
            tuple(main_row) if main_row is not None else None,
            tuple(cfg_row) if cfg_row is not None else None,
            schema_fp,
        )

    def _read_sections_sync(self, app, context, operator, requested):
        sections, section_errors = {}, {}
        runtime = getattr(app, "runtime", None)
        config_store = getattr(getattr(app, "configuration", None), "store", None)
        db_token = self._config_cache_token(app, runtime, config_store)
        now = app.now() if callable(getattr(app, "now", None)) else None
        context_key = getattr(context, "key", None)
        op_key = (
            getattr(operator, "subject", None),
            getattr(operator, "binding_id", None),
            getattr(operator, "binding_revision", None),
        )
        missed = []
        active_requested = []
        for name in requested:
            if name in self.optional_unavailable_sections and name not in self.sections:
                sections[name] = {
                    "section": name,
                    "available": False,
                    "disabled": True,
                    "reason": "group_only_role_unavailable",
                    "settings": {},
                    "edit_token": "",
                }
            else:
                active_requested.append(name)
        if db_token is not None and now is not None:
            with self._section_cache_lock:
                for name in active_requested:
                    cache_key = (id(app), context_key, op_key, name, self.sections[name])
                    cached = self._section_cache.get(cache_key)
                    if cached is not None:
                        cached_token, cached_at, cached_payload = cached
                        if (cached_token == db_token and cached_at <= now
                                and (now - cached_at).total_seconds() <= SECTION_CACHE_TTL_SECONDS):
                            self._section_cache.move_to_end(cache_key)
                            sections[name] = deepcopy(cached_payload)
                            continue
                        self._section_cache.pop(cache_key, None)
                    missed.append(name)
        else:
            missed = list(active_requested)

        loaded_for_cache = []
        if missed:
            main_ctx = runtime.read_snapshot() if callable(getattr(runtime, "read_snapshot", None)) else nullcontext()
            cfg_ctx = (
                config_store.read_snapshot()
                if (config_store is not None and config_store is not runtime
                    and callable(getattr(config_store, "read_snapshot", None)))
                else nullcontext()
            )
            with main_ctx, cfg_ctx:
                for name in missed:
                    try:
                        started = time.perf_counter()
                        result = self.sections[name](app, context).status(operator)
                        elapsed_ms = round((time.perf_counter() - started) * 1000)
                        if elapsed_ms >= 500:
                            logger.warning("[CompanionV2] 配置读取耗时 section=%s ms=%s", name, elapsed_ms)
                        if result.failure is not None:
                            if len(requested) == 1:
                                raise TaskError(result.failure.code, result.failure.reason)
                            section_errors[name] = {"code": result.failure.code}
                            continue
                        payload = {**result.unwrap(), "section": name}
                        sections[name] = payload
                        if db_token is not None:
                            loaded_for_cache.append((
                                (id(app), context_key, op_key, name, self.sections[name]),
                                deepcopy(payload),
                            ))
                    except (TaskError, ConfigurationError) as error:
                        sections.pop(name, None)
                        if len(requested) == 1:
                            raise
                        section_errors[name] = {"code": error.code}
                    except Exception:
                        sections.pop(name, None)
                        logger.exception("[CompanionV2] 配置分区读取失败 section=%s", name)
                        if len(requested) == 1:
                            raise TaskError("configuration_section_read_failed",
                                            "the configuration section could not be read") from None
                        section_errors[name] = {"code": "configuration_section_read_failed"}

        if (loaded_for_cache and db_token is not None and now is not None
                and self._config_cache_token(app, runtime, config_store) == db_token):
            with self._section_cache_lock:
                for cache_key, payload_copy in loaded_for_cache:
                    self._section_cache[cache_key] = (db_token, now, payload_copy)
                    self._section_cache.move_to_end(cache_key)
                while len(self._section_cache) > SECTION_CACHE_MAX_ENTRIES:
                    self._section_cache.popitem(last=False)

        ordered = {name: sections[name] for name in requested if name in sections}
        return ordered, section_errors

    @staticmethod
    async def _enrich_knowledge_section(sections, *, host_context=None):
        section = sections.get("knowledge")
        if section is None:
            return
        try:
            selected = KnowledgeSettings.from_values(section["settings"]).knowledge_source_ids()
        except Exception:
            selected = ()
        try:
            sources = await AstrBotKnowledgeSources(host_context).list_sources()
            sources_available = bool(getattr(host_context, "kb_manager", None))
        except Exception:
            sources = []
            sources_available = False
        available = {item["id"] for item in sources}
        available.update(doc["id"] for item in sources for doc in item.get("documents", ()))
        for identifier in selected:
            if identifier not in available:
                sources.append({"id": identifier, "type": "missing", "kb_id": "",
                                "name": "不可用来源 · " + identifier,
                                "documents": []})
        section["knowledge_sources"] = sources
        section["knowledge_sources_available"] = sources_available

    @staticmethod
    def _enrich_group_participation_section(sections, *, host_context=None):
        section = sections.get("group_participation")
        if section is None:
            return
        providers = []
        if host_context is not None:
            try:
                from .live_provider_catalog import list_live_text_providers, provider_id_of, _provider_model_name

                seen: set[str] = set()
                for prov in list_live_text_providers(host_context):
                    pid = provider_id_of(prov)
                    if not pid or pid in seen:
                        continue
                    seen.add(pid)
                    model_name = _provider_model_name(prov)
                    label = f"{pid}（{model_name}）" if model_name and model_name != pid else pid
                    providers.append({"id": pid, "label": label, "model": model_name})
            except Exception:
                providers = []
        section["chat_providers"] = providers

    @staticmethod
    async def _enrich_group_participation_previews(sections, *, app=None, context=None):
        section = sections.get("group_participation")
        if section is None:
            return
        settings_map = section.get("settings") if isinstance(section.get("settings"), dict) else {}
        raw_gallery = settings_map.get("group_repeat_interrupt_images")
        if raw_gallery and raw_gallery != "[]" and app is not None:
            try:
                from .group_repeat_gallery import build_preview_map

                role_ref = getattr(getattr(context, "role_binding", None), "role", None)
                role_id = str(getattr(role_ref, "subject_id", "") or "")
                previews = await asyncio.to_thread(
                    build_preview_map,
                    raw_gallery,
                    runtime=getattr(app, "runtime", None),
                    role_id=role_id,
                    application=app,
                    context=context,
                )
                section["repeat_interrupt_previews"] = previews
            except Exception:
                section["repeat_interrupt_previews"] = {}
        else:
            section["repeat_interrupt_previews"] = {}

    async def _resolve_group_repeat_gallery_scope(self, *, requested_role_id: str = "", target_id: str = ""):
        from .management_identity import authorize_dashboard_request

        controller = self.controller
        await authorize_dashboard_request(
            controller,
            require_runtime=True,
            runtime_missing_code="staging_not_initialized",
            runtime_missing_reason="load the V2 profile first",
        )
        session = controller.session or controller.last_session
        runtime = controller.runtime
        if session is None or runtime is None:
            raise TaskError("staging_not_initialized", "load the V2 profile first")
        clean_role = str(requested_role_id or "").strip()
        if clean_role and (len(clean_role) > 200 or any(ord(ch) < 32 or ord(ch) == 127 for ch in clean_role)):
            raise TaskError("group_repeat_role_invalid", "invalid role identifier")
        context = None
        if getattr(session, "profile", None) is not None:
            context = await self._management_context(controller, session, str(target_id or ""), clean_role)
        elif target_id and hasattr(controller, "authority"):
            context = await asyncio.to_thread(controller.authority.context, str(target_id), clean_role)
        bound_role = str(getattr(getattr(getattr(context, "role_binding", None), "role", None), "subject_id", "") or "")
        if not bound_role:
            bound_role = str(getattr(controller, "role_id", "") or "")
        if clean_role and bound_role and clean_role != bound_role:
            # Verify requested role_id belongs to the same bound role (prevent cross-role access).
            canonical_fn = getattr(getattr(controller, "settings", None), "canonical_role_id", None)
            canon_req = str(canonical_fn(clean_role) or clean_role) if callable(canonical_fn) else clean_role
            canon_bound = str(canonical_fn(bound_role) or bound_role) if callable(canonical_fn) else bound_role
            if canon_req != canon_bound:
                raise TaskError("group_repeat_role_mismatch", "requested role does not match selected scope")
        effective_role_id = bound_role or clean_role or "default"
        return session, runtime, context, effective_role_id

    async def upload_group_repeat_interrupt_image(self):
        from .group_repeat_gallery import MAX_UPLOAD_BODY, upload_interrupt_image
        from .web_api import outcome_response

        try:
            if request.query:
                raise TaskError("group_repeat_image_invalid", "unexpected query parameters")
            raw = await request.body()
            if len(raw) > MAX_UPLOAD_BODY:
                raise TaskError("group_repeat_image_too_large", "打断图单张不能超过 12 MiB。")
            data = _document(raw, expected={"data_url"}, optional=("role_id", "target_id", "label"))
            _session, runtime, _context, role_id = await self._resolve_group_repeat_gallery_scope(
                requested_role_id=data.get("role_id", "") if isinstance(data.get("role_id"), str) else "",
                target_id=data.get("target_id", "") if isinstance(data.get("target_id"), str) else "",
            )
            uploaded = await asyncio.to_thread(
                upload_interrupt_image,
                runtime,
                role_id,
                data_url=data["data_url"],
                label=data.get("label", ""),
            )
            return outcome_response(Outcome.success(uploaded))
        except (TaskError, ConfigurationError) as error:
            return outcome_response(Outcome.failed(error.code, str(error)))
        except StorageOpenError:
            return outcome_response(Outcome.failed("configuration_storage_unavailable", "the configuration store is not available"))
        except (ValueError, TypeError, KeyError, UnicodeError, RecursionError):
            return outcome_response(Outcome.failed("group_repeat_image_invalid", "invalid interrupt image upload request"))

    async def get_group_repeat_interrupt_image_file(self, filename: str = ""):
        from astrbot.api.web import file_response
        from .group_repeat_gallery import read_interrupt_image_file
        from .web_api import outcome_response

        try:
            query = request.query
            if (set(query.keys()) - {"filename", "role_id", "target_id", "raw"}
                    or any(len(query.getlist(key)) != 1 for key in query.keys())):
                raise TaskError("group_repeat_image_path_invalid", "unexpected query fields")
            target_filename = str(filename or query.get("filename") or "").strip()
            _session, runtime, _context, role_id = await self._resolve_group_repeat_gallery_scope(
                requested_role_id=query.get("role_id", ""),
                target_id=query.get("target_id", ""),
            )
            record = await asyncio.to_thread(read_interrupt_image_file, runtime, role_id, target_filename)
            if query.get("raw") in ("1", "true"):
                return file_response(record["path"], media_type=record["mime_type"])
            return outcome_response(Outcome.success({
                "filename": record["filename"],
                "mime_type": record["mime_type"],
                "preview_url": record["preview_url"],
                "data_url": record["data_url"],
            }))
        except (TaskError, ConfigurationError) as error:
            return outcome_response(Outcome.failed(error.code, str(error)))
        except StorageOpenError:
            return outcome_response(Outcome.failed("configuration_storage_unavailable", "the configuration store is not available"))

    async def list_group_repeat_sticker_candidates(self):
        from .group_repeat_gallery import MAX_STICKER_CANDIDATES, list_sticker_candidates
        from .web_api import outcome_response

        try:
            query = request.query
            if (set(query.keys()) - {"role_id", "target_id", "limit"}
                    or any(len(query.getlist(key)) != 1 for key in query.keys())):
                raise TaskError("group_repeat_image_invalid", "unexpected query fields")
            raw_limit = query.get("limit")
            limit = MAX_STICKER_CANDIDATES
            if raw_limit is not None:
                if not (isinstance(raw_limit, str) and raw_limit.isascii() and raw_limit.isdigit()):
                    raise TaskError("group_repeat_image_invalid", "invalid sticker candidate limit")
                limit = max(1, min(MAX_STICKER_CANDIDATES, int(raw_limit)))
            session, _runtime, context, role_id = await self._resolve_group_repeat_gallery_scope(
                requested_role_id=query.get("role_id", ""),
                target_id=query.get("target_id", ""),
            )
            bot_id = str(getattr(getattr(context, "scope", None), "bot_id", "") or "")
            items = await asyncio.to_thread(
                list_sticker_candidates,
                session.application,
                context,
                role_id=role_id,
                bot_id=bot_id,
                limit=limit,
            )
            return outcome_response(Outcome.success({"items": items, "role_id": role_id}))
        except (TaskError, ConfigurationError) as error:
            return outcome_response(Outcome.failed(error.code, str(error)))
        except StorageOpenError:
            return outcome_response(Outcome.failed("configuration_storage_unavailable", "the configuration store is not available"))

    async def delete_group_repeat_interrupt_image(self, image_id: str = ""):
        from .group_repeat_gallery import delete_interrupt_image
        from .web_api import outcome_response

        try:
            query = request.query
            if (set(query.keys()) - {"role_id", "target_id", "source"}
                    or any(len(query.getlist(key)) != 1 for key in query.keys())):
                raise TaskError("group_repeat_image_path_invalid", "unexpected query fields")
            raw = await request.body()
            data = {}
            if raw:
                if len(raw) > 8192:
                    raise ValueError("delete request is too large")
                data = _document(
                    raw,
                    expected=set(),
                    optional=("id", "image_id", "source", "path", "role_id", "target_id"),
                )
            resolved_id = str(image_id or data.get("id") or data.get("image_id") or "").strip()
            source = str(data.get("source") or query.get("source") or "").strip()
            path = str(data.get("path") or "").strip()
            _session, runtime, _context, role_id = await self._resolve_group_repeat_gallery_scope(
                requested_role_id=str(data.get("role_id") or query.get("role_id") or ""),
                target_id=str(data.get("target_id") or query.get("target_id") or ""),
            )
            deleted = await asyncio.to_thread(
                delete_interrupt_image,
                runtime,
                role_id,
                resolved_id,
                source=source,
                path=path,
            )
            return outcome_response(Outcome.success(deleted))
        except (TaskError, ConfigurationError) as error:
            return outcome_response(Outcome.failed(error.code, str(error)))
        except StorageOpenError:
            return outcome_response(Outcome.failed("configuration_storage_unavailable", "the configuration store is not available"))
        except (ValueError, TypeError, KeyError, UnicodeError, RecursionError):
            return outcome_response(Outcome.failed("group_repeat_image_path_invalid", "invalid interrupt image delete request"))

    async def _status(self, app, context, operator, query, *, host_context=None, section_names=None):
        requested = tuple(section_names) if section_names is not None else self._requested(query)
        # 多分区读取放进同一工作线程与同一 MVCC 读快照，并结合写入令牌做轻量读缓存；
        # knowledge 的扩展来源仍是异步接口，留在事件循环上取。
        sections, section_errors = await asyncio.to_thread(
            self._read_sections_sync, app, context, operator, requested
        )
        await self._enrich_knowledge_section(sections, host_context=host_context)
        self._enrich_group_participation_section(sections, host_context=host_context)
        await self._enrich_group_participation_previews(sections, app=app, context=context)
        return {"sections": sections, "section_errors": section_errors}

    async def status(self):
        return await self._run("status")

    async def configure(self):
        from .perception_summary_cache import invalidate_perception_cache
        if self.setup_context is not None:
            async with self.controller._lifecycle_lock:
                result = await self._run("configure")
        else:
            result = await self._run("configure")
        invalidate_perception_cache(self.controller)
        return result

    async def reset_window(self):
        from .web_api import outcome_response
        try:
            username = request.username
            if type(username) is not str or not username.strip() or username.startswith("api_key:"):
                raise TaskError("dashboard_identity_required", "sign in to the AstrBot Dashboard")
            raw = await request.body()
            if request.query or len(raw) > 16384:
                raise ValueError("invalid window reset request")
            data = _document(
                raw,
                expected={"section", "operation_key"},
                optional=("fields", "edit_token", "layer", "target_id", "role_id"),
            )
            section = data["section"]
            if section not in self.sections:
                raise TaskError("configuration_request_invalid", "unknown configuration section")
            controller = self.controller
            if controller._terminated:
                raise TaskError("staging_host_terminated", "plugin is stopped")
            session = controller.session or controller.last_session
            if session is None or controller.runtime is None:
                raise TaskError("staging_not_initialized", "load the V2 profile first")
            runtime = controller.runtime
            application = session.application
            context = await self._management_context(
                controller,
                session,
                data.get("target_id", ""),
                data.get("role_id", ""),
            )
            observed_at = controller.now()

            def do_reset():
                operator = dashboard_operator(runtime, username, at=observed_at)
                editor = SECTIONS[section](application, context)
                body = {"operation_key": data["operation_key"]}
                if "fields" in data:
                    body["fields"] = data["fields"]
                if "edit_token" in data:
                    body["edit_token"] = data["edit_token"]
                reset_outcome = editor.reset_window_overrides(operator, body)
                if reset_outcome.failure is not None:
                    return reset_outcome
                payload = dict(reset_outcome.unwrap())
                fresh_sections, _errs = self._read_sections_sync(application, context, operator, (section,))
                payload["status"] = {"sections": fresh_sections}
                return Outcome.success(payload)

            result = await asyncio.to_thread(do_reset)
            self._invalidate_section_cache()
            from .perception_summary_cache import invalidate_perception_cache
            invalidate_perception_cache(self.controller)
            return outcome_response(result)
        except (TaskError, ConfigurationError) as error:
            return outcome_response(Outcome.failed(error.code, str(error), details=getattr(error, "details", None)))
        except StorageOpenError:
            return outcome_response(Outcome.failed(
                "configuration_storage_unavailable", "the configuration store is not available"))
        except (ValueError, TypeError, KeyError, UnicodeError, RecursionError, OverflowError) as error:
            logger.warning("[CompanionV2] 配置接口请求无效 action=reset_window error_type=%s",
                           type(error).__name__)
            return outcome_response(Outcome.failed("configuration_request_invalid",
                                                   "invalid UTF-8 window reset request"))

    def _layer_service_context(self):
        username = request.username
        if type(username) is not str or not username.strip() or username.startswith("api_key:"):
            raise TaskError("dashboard_identity_required", "sign in to the AstrBot Dashboard")
        controller = self.controller
        if controller._terminated:
            raise TaskError("staging_host_terminated", "plugin is stopped")
        session = controller.session or controller.last_session
        if session is None or controller.runtime is None:
            raise TaskError("staging_not_initialized", "load the V2 profile first")
        return username, controller.runtime, session.application, controller.now()

    def _configured_layer_bindings(self):
        """Return currently configured ``(active_roles, active_windows)`` from host settings.

        Includes configured private and group targets that may already have window
        configuration rows (e.g. migrated or edited via dashboard) before their first
        live chat message registers a runtime ``conversation_routes`` entry.
        """
        roles = set()
        windows = set()
        controller = self.controller
        settings = getattr(controller, "settings", None)
        if settings is None and hasattr(controller, "resolved_settings"):
            try:
                settings = controller.resolved_settings()
            except Exception:
                settings = None
        if settings is None:
            return roles, windows
        canonical = getattr(settings, "canonical_role_id", None)
        canon = (lambda value: str(canonical(value) or "")) if callable(canonical) else (lambda value: str(value or ""))
        personas = getattr(settings, "personas", None)
        if personas is not None:
            roles_by_bot = {}
            for persona in personas:
                role_id = canon(getattr(persona, "role_id", ""))
                bot_id = str(getattr(persona, "bot_id", "") or "")
                if role_id:
                    roles.add(role_id)
                    if bot_id:
                        roles_by_bot.setdefault(bot_id, set()).add(role_id)
            for target in getattr(settings, "targets", ()) or ():
                pid = str(getattr(target, "participant_id", "") or "")
                bot_id = str(getattr(target, "bot_id", "") or "")
                if pid and pid != "*":
                    for role_id in roles_by_bot.get(bot_id, ()):
                        windows.add((role_id, ScopeKind.PRIVATE.value, pid))
            for target in getattr(settings, "group_targets", ()) or ():
                gid = str(getattr(target, "group_id", "") or "")
                bot_id = str(getattr(target, "bot_id", "") or "")
                if gid and gid != "*":
                    for role_id in roles_by_bot.get(bot_id, ()):
                        windows.add((role_id, ScopeKind.GROUP.value, gid))
        else:
            role_id = canon(getattr(settings, "role_id", ""))
            if role_id:
                roles.add(role_id)
                pid = str(getattr(settings, "participant_id", "") or "")
                if pid and pid != "*":
                    windows.add((role_id, ScopeKind.PRIVATE.value, pid))
        return roles, windows

    async def layers_list(self):
        from companion_v2.configuration.layer_service import ConfigurationLayerService
        from .web_api import outcome_response
        try:
            if request.query:
                raise TaskError("configuration_request_invalid", "unexpected query parameters")
            username, runtime, application, observed_at = self._layer_service_context()
            configured_roles, configured_windows = self._configured_layer_bindings()

            def run():
                operator = dashboard_operator(runtime, username, at=observed_at)
                service = ConfigurationLayerService(runtime, application.configuration)
                return service.list_layers(
                    operator,
                    observed_at=observed_at,
                    configured_roles=configured_roles,
                    configured_windows=configured_windows,
                )

            return outcome_response(await asyncio.to_thread(run))
        except (TaskError, ConfigurationError) as error:
            return outcome_response(Outcome.failed(error.code, str(error)))
        except StorageOpenError:
            return outcome_response(Outcome.failed(
                "configuration_storage_unavailable", "the configuration store is not available"))

    async def layers_diff(self):
        from companion_v2.configuration.layer_service import ConfigurationLayerService
        from .web_api import outcome_response
        try:
            query = request.query
            if set(query.keys()) != {"target_key"} or len(query.getlist("target_key")) != 1:
                raise TaskError("layer_target_invalid", "provide target_key query parameter")
            target_key = query.get("target_key", "")
            username, runtime, application, observed_at = self._layer_service_context()

            def run():
                operator = dashboard_operator(runtime, username, at=observed_at)
                service = ConfigurationLayerService(runtime, application.configuration)
                return service.inspect_diff(operator, target_key=target_key, observed_at=observed_at)

            return outcome_response(await asyncio.to_thread(run))
        except (TaskError, ConfigurationError) as error:
            return outcome_response(Outcome.failed(error.code, str(error)))
        except StorageOpenError:
            return outcome_response(Outcome.failed(
                "configuration_storage_unavailable", "the configuration store is not available"))

    async def layers_delete(self):
        from companion_v2.configuration.layer_service import ConfigurationLayerService
        from .web_api import outcome_response
        try:
            raw = await request.body()
            if request.query or len(raw) > 8192:
                raise ValueError("invalid layer delete request")
            data = _document(
                raw,
                expected={"target_key", "operation_key"},
                optional=("expected_revision", "export_snapshot"),
            )
            export_snapshot = data.get("export_snapshot", True)
            if type(export_snapshot) is not bool:
                raise ValueError("export_snapshot must be boolean")
            username, runtime, application, observed_at = self._layer_service_context()

            def run():
                operator = dashboard_operator(runtime, username, at=observed_at)
                service = ConfigurationLayerService(runtime, application.configuration)
                outcome_res = service.delete_layer(
                    operator,
                    target_key=data["target_key"],
                    operation_key=data["operation_key"],
                    expected_revision=data.get("expected_revision"),
                    export_snapshot=export_snapshot,
                    observed_at=observed_at,
                )
                if outcome_res.is_success:
                    application.notify()
                return outcome_res

            result = await asyncio.to_thread(run)
            self._invalidate_section_cache()
            from .perception_summary_cache import invalidate_perception_cache
            invalidate_perception_cache(self.controller)
            return outcome_response(result)
        except (TaskError, ConfigurationError) as error:
            return outcome_response(Outcome.failed(error.code, str(error), details=getattr(error, "details", None)))
        except StorageOpenError:
            return outcome_response(Outcome.failed(
                "configuration_storage_unavailable", "the configuration store is not available"))
        except (ValueError, TypeError, KeyError, UnicodeError, RecursionError) as error:
            logger.warning("[CompanionV2] 配置接口请求无效 action=layers_delete error_type=%s",
                           type(error).__name__)
            return outcome_response(Outcome.failed("configuration_request_invalid",
                                                   "invalid UTF-8 layer delete request"))

    async def layers_purge_ghosts(self):
        from companion_v2.configuration.layer_service import ConfigurationLayerService
        from .web_api import outcome_response
        try:
            raw = await request.body()
            if request.query or len(raw) > 4096:
                raise ValueError("invalid purge ghosts request")
            data = _document(raw, expected={"operation_key"})
            username, runtime, application, observed_at = self._layer_service_context()

            def run():
                operator = dashboard_operator(runtime, username, at=observed_at)
                service = ConfigurationLayerService(runtime, application.configuration)
                outcome_res = service.purge_ghosts(
                    operator,
                    operation_key=data["operation_key"],
                    observed_at=observed_at,
                )
                if outcome_res.is_success:
                    application.notify()
                return outcome_res

            result = await asyncio.to_thread(run)
            self._invalidate_section_cache()
            from .perception_summary_cache import invalidate_perception_cache
            invalidate_perception_cache(self.controller)
            return outcome_response(result)
        except (TaskError, ConfigurationError) as error:
            return outcome_response(Outcome.failed(error.code, str(error), details=getattr(error, "details", None)))
        except StorageOpenError:
            return outcome_response(Outcome.failed(
                "configuration_storage_unavailable", "the configuration store is not available"))
        except (ValueError, TypeError, KeyError, UnicodeError, RecursionError) as error:
            logger.warning("[CompanionV2] 配置接口请求无效 action=layers_purge_ghosts error_type=%s",
                           type(error).__name__)
            return outcome_response(Outcome.failed("configuration_request_invalid",
                                                   "invalid UTF-8 purge ghosts request"))
