"""Authenticated product manifest and bundled extension lifecycle routes."""

from __future__ import annotations

import asyncio
import json
import logging
from pathlib import Path
from typing import Any

from astrbot.api.web import request

from companion_v2.capabilities import CapabilityManagementService, CapabilityRepository
from companion_v2.cep import (
    ALLOWED_CONTRIBUTION_SLOTS,
    CEP_PROTOCOL_VERSION as CEP_V25_PROTOCOL_VERSION,
    CONTRIBUTIONS_SCHEMA_VERSION,
)
from companion_v2.configuration.models import fingerprint
from companion_v2.execution.models import TaskError, require
from companion_v2.foundation.outcome import Outcome
from companion_v2.foundation.refs import OperationRef, ScopeKind, ScopeRef, VersionRef
from companion_v2.identity_policy.object_access import ObjectAccessPolicy

from .capability_role_selection import (
    AUTO_ROLE_EXTENSIONS,
    enable_role,
    lifecycle_role_context,
    lifecycle_role_identity,
)
from .content_access import ensure_content_access
from .extension_access import ServiceGrants, WindowGrants
from .extension_bus import ALLOWED_CAPABILITY_SLOTS, ALLOWED_SERVICE_TYPES
from .management_identity import authorize_dashboard_request, current_request_username, dashboard_operator
from .integration_registry import UnifiedCompanionExtensionAPI
from .native_extensions.builtins import MANAGED_EXTENSIONS
from .native_extensions.image_native.nai_backend import NAIImageBackend
from .perception_summary_cache import invalidate_perception_cache

logger = logging.getLogger(__name__)


def _lifecycle_identifier(value: Any) -> bool:
    """Role and target ids are opaque V2 identifiers, not ASCII slugs.

    A role may legitimately be named in Chinese (for example ``星缘``); the old
    ASCII-only check rejected the very role the page had selected and surfaced
    as ``integration_lifecycle_request_invalid``.
    """
    return (type(value) is str and 1 <= len(value) <= 160
            and value == value.strip()
            and not any(ord(char) < 32 or ord(char) == 127 for char in value))


PREFIX = "/astrbot_plugin_private_companion"


class IntegrationWebAPI:
    def __init__(self, controller: Any):
        self.controller = controller

    def routes(self):
        return [(
            PREFIX + "/integration/manifest",
            self.manifest,
            ["GET"],
            "Read the integrated Companion V2 product manifest",
        ), (
            PREFIX + "/integration/permissions",
            self.permissions,
            ["GET", "POST"],
            "Review or change a registered extension's permissions for one private window",
        ), (
            PREFIX + "/integration/panels",
            self.panels,
            ["GET"],
            "Read registered CEP v2 declarative capability panels and service provider status",
        ), (
            PREFIX + "/integration/panels/settings",
            self.panel_settings,
            ["POST"],
            "Validate and apply safe runtime settings for a CEP v2 capability panel",
        ), (
            PREFIX + "/integration/panels/action",
            self.panel_action,
            ["POST"],
            "Run a bounded maintenance action declared by a CEP v2 capability panel",
        ), (
            PREFIX + "/integration/services",
            self.services,
            ["POST"],
            "Enable or pause host invocation of a CEP v2 utility service provider",
        ), (
            PREFIX + "/integration/lifecycle",
            self.lifecycle,
            ["POST"],
            "Assemble, update, pause, resume or uninstall a bundled Companion V2 extension",
        ), (
            PREFIX + "/cep/manifest",
            self.cep_manifest,
            ["GET"],
            "Read the CEP v2.5 capabilities manifest and method signatures",
        ), (
            PREFIX + "/cep/contributions",
            self.cep_contributions,
            ["GET"],
            "Read declarative CEP v2.5 multi-slot settings contributions for active extensions",
        ), (
            PREFIX + "/cep/contributions/patch",
            self.cep_contributions_patch,
            ["POST"],
            "Validate and persist a settings patch for a declarative CEP v2.5 slot contribution",
        ), (
            PREFIX + "/cep/diagnostics",
            self.cep_diagnostics,
            ["GET"],
            "Read honest CEP v2.5 extension health, authorization, and compatibility diagnostics",
        )]

    async def permissions(self) -> dict[str, Any]:
        """Dashboard only. A stale editor must re-read before changing a grant."""
        from .web_api import outcome_response

        def unique(pairs):
            fields = dict(pairs)
            if len(fields) != len(pairs):
                raise ValueError("duplicate field")
            return fields

        try:
            selectors = {"bot_id", "target_id", "role_id"}
            if request.method == "GET":
                query = request.query
                if set(query.keys()) != selectors or any(len(query.getlist(key)) != 1 for key in selectors):
                    raise ValueError("invalid selection")
                selection = {key: query.get(key) for key in selectors}
                command = None
            else:
                raw = await request.body()
                if request.method != "POST" or request.query or len(raw) > 4096:
                    raise ValueError("invalid permission change")
                command = json.loads(raw.decode("utf-8"), object_pairs_hook=unique)
                fields = selectors | {"context_key", "extension_id", "edit_token", "capabilities"}
                if type(command) is not dict or set(command) != fields:
                    raise ValueError("invalid permission fields")
                selection = {key: command.pop(key) for key in selectors}
            async with self.controller._control_lock:
                await authorize_dashboard_request(
                    self.controller, username=request.username, require_runtime=True,
                )
                api = UnifiedCompanionExtensionAPI(self.controller)
                api.extension_bus.bind_loop(asyncio.get_running_loop())
                grants = WindowGrants(api)
                if command is None:
                    data = await asyncio.to_thread(grants.dashboard, selection)
                else:
                    data = await asyncio.to_thread(grants.update, selection, **command)
                return {"status": "ok", "message": "", "data": data}
        except TaskError as error:
            return outcome_response(Outcome.failed(error.code, str(error)))
        except (ValueError, RecursionError):
            return outcome_response(Outcome.failed("invalid_permissions", "invalid permission request"))

    @staticmethod
    def _parse_unique_json(raw: bytes, *, max_bytes: int) -> dict[str, Any]:
        if len(raw) > max_bytes:
            raise ValueError("request body is too large")

        def unique(pairs):
            fields = {}
            for key, value in pairs:
                if key in fields:
                    raise ValueError("duplicate field")
                fields[key] = value
            return fields

        parsed = json.loads(raw.decode("utf-8"), object_pairs_hook=unique)
        if type(parsed) is not dict:
            raise ValueError("request body must be a JSON object")
        return parsed

    async def panels(self) -> dict[str, Any]:
        """Dashboard only. O(1) empty return when no capability panels or services are registered."""
        from .web_api import outcome_response

        try:
            query = request.query or {}
            allowed_keys = {"slot", "refresh"}
            if not set(query.keys()) <= allowed_keys:
                raise TaskError("invalid_capability_query", "unsupported capability panel query parameters")
            getlist = getattr(query, "getlist", None)
            if callable(getlist) and any(len(getlist(k)) != 1 for k in query.keys()):
                raise TaskError("invalid_capability_query", "duplicate query parameter")
            slot = query.get("slot")
            if slot is not None:
                if type(slot) is not str or slot.strip() not in ALLOWED_CAPABILITY_SLOTS:
                    raise TaskError("invalid_capability_slot", "unknown capability panel slot")
                slot = slot.strip()
            raw_refresh = query.get("refresh")
            if raw_refresh is None:
                force_refresh = False
            elif str(raw_refresh).strip().lower() in ("1", "true"):
                force_refresh = True
            elif str(raw_refresh).strip().lower() in ("0", "false", ""):
                force_refresh = False
            else:
                raise TaskError("invalid_capability_query", "invalid refresh flag")

            await authorize_dashboard_request(
                self.controller,
                username=current_request_username(request),
                require_runtime=False,
            )
            api = UnifiedCompanionExtensionAPI(self.controller, claim=False)
            api.extension_bus.bind_loop(asyncio.get_running_loop())
            panels = await api.collect_capability_panels(slot=slot, force_refresh=force_refresh)
            services = await asyncio.to_thread(ServiceGrants(api).list_services)
            return {
                "status": "ok",
                "message": "",
                "data": {"ok": True, "panels": panels, "services": services},
            }
        except TaskError as error:
            return outcome_response(Outcome.failed(error.code, str(error)))

    async def panel_settings(self) -> dict[str, Any]:
        """Dashboard only. Validates revision and schema bounds before invoking update_settings."""
        from .web_api import outcome_response

        try:
            if request.query:
                raise ValueError("panel settings endpoint does not accept query parameters")
            command = self._parse_unique_json(await request.body(), max_bytes=16384)
            if set(command.keys()) != {"panel_id", "revision", "changes"}:
                raise ValueError("panel settings request must supply panel_id, revision and changes")
            panel_id = command["panel_id"]
            revision = command["revision"]
            changes = command["changes"]
            if (
                type(panel_id) is not str or not panel_id.strip() or len(panel_id) > 80
                or type(revision) is not str or not revision.strip() or len(revision) > 80
                or type(changes) is not dict or not changes
            ):
                raise ValueError("invalid panel settings payload")

            await authorize_dashboard_request(
                self.controller,
                username=current_request_username(request),
                require_runtime=False,
            )
            api = UnifiedCompanionExtensionAPI(self.controller, claim=False)
            api.extension_bus.bind_loop(asyncio.get_running_loop())
            result = await api.apply_capability_panel_settings(
                panel_id.strip(),
                revision=revision.strip(),
                changes=changes,
            )
            return {
                "status": "ok",
                "message": "",
                "data": {
                    "ok": bool(result.get("ok", True)),
                    "message": str(result.get("message") or ""),
                    "panel": result.get("panel"),
                },
            }
        except TaskError as error:
            return outcome_response(Outcome.failed(error.code, str(error)))
        except KeyError:
            return outcome_response(Outcome.failed("panel_not_found", "capability panel not found"))
        except PermissionError as error:
            return outcome_response(Outcome.failed(str(error) or "panel_settings_readonly", "panel settings are read-only"))
        except RuntimeError as error:
            if str(error) == "panel_revision_conflict":
                panel_snap = getattr(error, "panel", None)
                details = {"panel": panel_snap} if isinstance(panel_snap, dict) else None
                return outcome_response(Outcome.failed(
                    "panel_revision_conflict",
                    "panel settings changed; refresh and retry",
                    details=details,
                ))
            return outcome_response(Outcome.failed("invalid_panel_settings", "panel settings update failed"))
        except (asyncio.TimeoutError, TimeoutError):
            return outcome_response(Outcome.failed("panel_settings_timeout", "panel settings update timed out"))
        except (ValueError, RecursionError) as error:
            return outcome_response(Outcome.failed("invalid_panel_settings", str(error) or "invalid panel settings"))

    async def panel_action(self) -> dict[str, Any]:
        """Dashboard only. Executes one bounded panel maintenance action."""
        from .web_api import outcome_response

        try:
            if request.query:
                raise ValueError("panel action endpoint does not accept query parameters")
            command = self._parse_unique_json(await request.body(), max_bytes=4096)
            if set(command.keys()) != {"panel_id", "action_id"}:
                raise ValueError("panel action request must supply panel_id and action_id")
            panel_id = command["panel_id"]
            action_id = command["action_id"]
            if (
                type(panel_id) is not str or not panel_id.strip() or len(panel_id) > 80
                or type(action_id) is not str or not action_id.strip() or len(action_id) > 64
            ):
                raise ValueError("invalid panel action payload")

            await authorize_dashboard_request(
                self.controller,
                username=current_request_username(request),
                require_runtime=False,
            )
            api = UnifiedCompanionExtensionAPI(self.controller, claim=False)
            api.extension_bus.bind_loop(asyncio.get_running_loop())
            result = await api.execute_capability_panel_action(panel_id.strip(), action_id.strip())
            return {
                "status": "ok",
                "message": "",
                "data": {
                    "ok": bool(result.get("ok", False)),
                    "message": str(result.get("message") or ""),
                    "panel": result.get("panel"),
                },
            }
        except TaskError as error:
            return outcome_response(Outcome.failed(error.code, str(error)))
        except KeyError:
            return outcome_response(Outcome.failed("panel_not_found", "capability panel not found"))
        except PermissionError as error:
            return outcome_response(Outcome.failed(str(error) or "panel_actions_unavailable", "panel actions are unavailable"))
        except (ValueError, RecursionError) as error:
            return outcome_response(Outcome.failed("invalid_panel_action", str(error) or "invalid panel action"))

    async def services(self) -> dict[str, Any]:
        """Dashboard only. Persists host-level utility service enable/disable switches."""
        from .web_api import outcome_response

        try:
            if request.query:
                raise ValueError("service toggle endpoint does not accept query parameters")
            command = self._parse_unique_json(await request.body(), max_bytes=4096)
            if set(command.keys()) != {"service_type", "provider_id", "enabled"}:
                raise ValueError("service toggle request must supply service_type, provider_id and enabled")
            service_type = command["service_type"]
            provider_id = command["provider_id"]
            enabled = command["enabled"]
            if (
                type(service_type) is not str or service_type.strip() not in ALLOWED_SERVICE_TYPES
                or type(provider_id) is not str or not provider_id.strip() or len(provider_id) > 160
                or type(enabled) is not bool
            ):
                raise ValueError("invalid service toggle payload")

            await authorize_dashboard_request(
                self.controller,
                username=current_request_username(request),
                require_runtime=False,
            )
            api = UnifiedCompanionExtensionAPI(self.controller, claim=False)
            api.extension_bus.bind_loop(asyncio.get_running_loop())
            grants = ServiceGrants(api)
            service = await asyncio.to_thread(
                grants.set_service_enabled, service_type.strip(), provider_id.strip(), enabled,
            )
            all_services = await asyncio.to_thread(grants.list_services)
            return {
                "status": "ok",
                "message": "",
                "data": {"ok": True, "service": service, "services": all_services},
            }
        except TaskError as error:
            return outcome_response(Outcome.failed(error.code, str(error)))
        except (ValueError, RecursionError) as error:
            return outcome_response(Outcome.failed("invalid_service_request", str(error) or "invalid service request"))

    async def cep_manifest(self) -> dict[str, Any]:
        """Dashboard only. Expose CEP v2.5 capabilities manifest and method signatures."""
        from .web_api import outcome_response

        try:
            if request.query:
                raise TaskError("invalid_cep_manifest_query", "cep manifest endpoint does not accept query parameters")
            await authorize_dashboard_request(
                self.controller,
                username=current_request_username(request),
                require_runtime=False,
            )
            api = UnifiedCompanionExtensionAPI(self.controller, claim=False)
            api.extension_bus.bind_loop(asyncio.get_running_loop())
            data = api.capabilities_manifest()
            return {"status": "ok", "message": "", "data": data}
        except TaskError as error:
            return outcome_response(Outcome.failed(error.code, str(error)))

    async def cep_contributions(self) -> dict[str, Any]:
        """Dashboard only. Return active CEP v2.5 declarative contributions (O(1) empty when none)."""
        from .web_api import outcome_response

        try:
            query = request.query or {}
            allowed_keys = {"slot"}
            if not set(query.keys()) <= allowed_keys:
                raise TaskError("invalid_contribution_query", "unsupported cep contributions query parameters")
            getlist = getattr(query, "getlist", None)
            if callable(getlist) and any(len(getlist(k)) != 1 for k in query.keys()):
                raise TaskError("invalid_contribution_query", "duplicate query parameter")
            slot = query.get("slot")
            if slot is not None:
                if type(slot) is not str or slot.strip() not in ALLOWED_CONTRIBUTION_SLOTS:
                    raise TaskError("invalid_contribution_slot", "unknown cep contribution slot")
                slot = slot.strip()

            await authorize_dashboard_request(
                self.controller,
                username=current_request_username(request),
                require_runtime=False,
            )
            api = UnifiedCompanionExtensionAPI(self.controller, claim=False)
            api.extension_bus.bind_loop(asyncio.get_running_loop())
            items = await api.alist_contributions(slot=slot)
            return {
                "status": "ok",
                "message": "",
                "data": {
                    "ok": True,
                    "schema_version": CONTRIBUTIONS_SCHEMA_VERSION,
                    "protocol_version": CEP_V25_PROTOCOL_VERSION,
                    "slot": slot,
                    "contributions": items,
                },
            }
        except TaskError as error:
            return outcome_response(Outcome.failed(error.code, str(error)))
        except ValueError as error:
            return outcome_response(Outcome.failed("invalid_contribution_query", str(error) or "invalid query"))

    async def cep_contributions_patch(self) -> dict[str, Any]:
        """Dashboard only. Validate and apply a declarative CEP v2.5 settings patch."""
        from .web_api import outcome_response

        try:
            if request.query:
                raise ValueError("cep contributions patch endpoint does not accept query parameters")
            command = self._parse_unique_json(await request.body(), max_bytes=32768)
            extension_id = command.get("extension_id")
            slot = command.get("slot")
            section_id = command.get("section_id")
            patch_dict = command.get("patch") if "patch" in command else command.get("values")
            if (
                type(extension_id) is not str or not extension_id.strip() or len(extension_id) > 120
                or type(slot) is not str or slot.strip() not in ALLOWED_CONTRIBUTION_SLOTS
                or type(section_id) is not str or not section_id.strip() or len(section_id) > 80
                or type(patch_dict) is not dict or not patch_dict
            ):
                raise ValueError("invalid cep contribution patch payload")

            await authorize_dashboard_request(
                self.controller,
                username=current_request_username(request),
                require_runtime=False,
            )
            api = UnifiedCompanionExtensionAPI(self.controller, claim=False)
            api.extension_bus.bind_loop(asyncio.get_running_loop())
            result = await api.apatch_contribution_values(
                extension_id.strip(),
                slot.strip(),
                section_id.strip(),
                patch_dict,
                host_grant_authority=getattr(self.controller, "_cep_v2_grant_authority", None),
            )
            if not result.get("ok"):
                code = str(result.get("error") or "invalid_contribution_patch")
                msg_zh = str(result.get("message_zh") or result.get("reason") or code)
                return outcome_response(Outcome.failed(code, msg_zh, details={"message_zh": msg_zh}))
            return {"status": "ok", "message": "", "data": result}
        except TaskError as error:
            return outcome_response(Outcome.failed(error.code, str(error)))
        except (ValueError, RecursionError) as error:
            msg = str(error) or "invalid cep contribution patch"
            return outcome_response(Outcome.failed("invalid_contribution_patch", msg, details={"message_zh": msg}))

    async def cep_diagnostics(self) -> dict[str, Any]:
        """Dashboard only. Surface honest CEP v2.5 extension health and authorization diagnostics."""
        from .web_api import outcome_response

        try:
            query = request.query or {}
            selector_keys = {"bot_id", "target_id", "role_id"}
            allowed_keys = {"extension_id"} | selector_keys
            if not set(query.keys()) <= allowed_keys:
                raise TaskError("invalid_diagnostics_query", "unsupported cep diagnostics query parameters")
            getlist = getattr(query, "getlist", None)
            if callable(getlist) and any(len(getlist(k)) != 1 for k in query.keys()):
                raise TaskError("invalid_diagnostics_query", "duplicate query parameter")
            extension_id = query.get("extension_id")
            if extension_id is not None:
                if type(extension_id) is not str or not extension_id.strip() or len(extension_id) > 120:
                    raise TaskError("invalid_diagnostics_query", "invalid extension_id filter")
                extension_id = extension_id.strip()

            present_selectors = selector_keys & set(query.keys())
            selection: dict[str, str] | None = None
            if present_selectors:
                if present_selectors != selector_keys:
                    raise TaskError("invalid_diagnostics_query", "window selection requires bot_id, target_id, and role_id")
                selection = {}
                for key in selector_keys:
                    val = query.get(key)
                    if type(val) is not str or not val.strip() or len(val) > 160:
                        raise TaskError("invalid_diagnostics_query", f"invalid {key} selector")
                    selection[key] = val.strip()

            await authorize_dashboard_request(
                self.controller,
                username=current_request_username(request),
                require_runtime=False,
            )
            api = UnifiedCompanionExtensionAPI(self.controller, claim=False)
            api.extension_bus.bind_loop(asyncio.get_running_loop())
            if selection is not None:
                data = await asyncio.to_thread(
                    api.get_extension_diagnostics_summary,
                    extension_id=extension_id,
                    selection=selection,
                )
            else:
                data = api.get_extension_diagnostics_summary(extension_id=extension_id)
            return {"status": "ok", "message": "", "data": data}
        except TaskError as error:
            return outcome_response(Outcome.failed(error.code, str(error)))

    async def manifest(self) -> dict[str, Any]:
        try:
            username = request.username
            if type(username) is not str or not username.strip() or username.startswith("api_key:"):
                raise TaskError("dashboard_identity_required", "sign in to the AstrBot Dashboard")
            if request.query:
                raise TaskError("integration_request_invalid", "the integration manifest does not accept query overrides")
            controller = self.controller
            async with controller._control_lock:
                if controller._terminated:
                    raise TaskError("staging_host_terminated", "the V2 host has stopped")
                runtime = controller.runtime
                if runtime is not None:
                    operator = dashboard_operator(runtime, username, at=controller.now())
                    require(ObjectAccessPolicy(runtime).feature_access(
                        operator,
                        scope=ScopeRef(runtime.installation_id, "companion", ScopeKind.SYSTEM, "page.management"),
                        action="memory.manage",
                        observed_at=controller.now(),
                    ))
                data = UnifiedCompanionExtensionAPI(controller, claim=False).manifest()
                data["nai"] = NAIImageBackend(controller.context, Path(controller.data_root) / "nai").status()
                return {"status": "ok", "message": "", "data": data}
        except TaskError as error:
            from .web_api import outcome_response

            return outcome_response(Outcome.failed(error.code, str(error)))

    async def lifecycle(self) -> dict[str, Any]:
        from .web_api import outcome_response

        try:
            if request.query:
                raise ValueError("lifecycle commands do not accept query fields")
            raw = await request.body()
            if len(raw) > 4096:
                raise ValueError("lifecycle command is too large")

            def unique(pairs):
                values = {}
                for key, value in pairs:
                    if key in values:
                        raise ValueError("duplicate field")
                    values[key] = value
                return values

            data = json.loads(raw.decode("utf-8"), object_pairs_hook=unique)
            expected_fields = {"extension_id", "action", "expected_revision", "operation_key"}
            role_fields = {"role_id", "target_id"}
            if type(data) is not dict or set(data) not in (expected_fields, expected_fields | role_fields):
                raise ValueError("lifecycle command fields are incomplete or unknown")
            extension_id, action = data["extension_id"], data["action"]
            revision, operation_key = data["expected_revision"], data["operation_key"]
            role_id, target_id = data.get("role_id"), data.get("target_id")
            if (role_id is None) != (target_id is None):
                raise ValueError("role_id and target_id must be supplied together")
            if role_id is not None and any(
                    not _lifecycle_identifier(value) for value in (role_id, target_id)):
                raise ValueError("role_id and target_id must be bounded stable identifiers")
            if extension_id not in MANAGED_EXTENSIONS:
                raise ValueError("only V2 bundled extensions can be managed here")
            if action not in ("assemble", "update", "pause", "resume", "uninstall"):
                raise ValueError("unknown bundled extension action")
            if type(revision) is not int or revision < 0:
                raise ValueError("expected_revision must be a non-negative integer")
            if (type(operation_key) is not str or not 1 <= len(operation_key) <= 128
                    or any(not (char.isascii() and (char.isalnum() or char in "._:-")) for char in operation_key)):
                raise ValueError("operation_key must be a bounded stable identifier")
            username = request.username
            if (type(username) is not str or not username.strip() or username != username.strip()
                    or username.startswith("api_key:")):
                raise TaskError("dashboard_identity_required", "sign in to the AstrBot Dashboard as an administrator")

            controller = self.controller
            async with controller._control_lock:
                if controller._terminated:
                    raise TaskError("staging_host_terminated", "the V2 host has stopped")
                runtime = controller.runtime
                registry = getattr(controller, "native_extensions", None)
                if runtime is None or registry is None:
                    raise TaskError("staging_not_initialized", "load the V2 profile before managing its extensions")
                observed_at = controller.now()
                operator = dashboard_operator(runtime, username, at=observed_at)
                management = CapabilityManagementService(runtime)
                scope = management.management_scope(extension_id)
                operation = OperationRef(
                    "capability-ui-" + fingerprint([extension_id, operation_key]),
                    management.OWNER,
                    scope,
                    VersionRef("capability-lifecycle", 1),
                    operation_key,
                )

                if action in ("assemble", "update"):
                    package = registry.current_package(extension_id)
                    if package is None:
                        raise TaskError("integration_extension_unavailable", "the bundled extension package is not ready")
                    policy = ObjectAccessPolicy(runtime)
                    require(policy.feature_access(
                        operator, scope=scope,
                        action="capability.acquire" if action == "assemble" else "capability.update",
                        observed_at=observed_at))
                    require(CapabilityRepository(runtime).register_descriptor(
                        package, registered_at=observed_at))
                    result = management.select_package(
                        operator, extension_id=extension_id,
                        action="acquire" if action == "assemble" else "update", package_id=package.package_id,
                        package_version=package.package_version, artifact_hash=package.artifact_hash,
                        expected_revision=revision, operation=operation, observed_at=observed_at)
                elif action == "uninstall":
                    result = management.uninstall(
                        operator, extension_id=extension_id, expected_revision=revision,
                        operation=operation, observed_at=observed_at)
                else:
                    result = management.change_lifecycle(
                        operator, extension_id=extension_id, action=action,
                        expected_revision=revision, operation=operation, observed_at=observed_at)

                receipt = require(result)
                await registry.reconcile_service(extension_id)
                role_selection = None
                if action == "assemble" and extension_id in AUTO_ROLE_EXTENSIONS:
                    identity = lifecycle_role_identity(controller, role_id=role_id, target_id=target_id)
                    if identity is not None:
                        role, bot_id = identity
                        role_selection = enable_role(runtime, extension_id, role, bot_id, observed_at)
                if action in ("assemble", "update", "resume") and extension_id == "content":
                    context = lifecycle_role_context(controller, role_id=role_id, target_id=target_id)
                    if context is not None:
                        ensure_content_access(runtime, context, observed_at=observed_at)
                installation = require(CapabilityRepository(runtime).installation(extension_id=extension_id))
                invalidate_perception_cache(controller, "extensions")
                return outcome_response(Outcome.success({"receipt": receipt, "installation": installation,
                    "role_selection": role_selection, "runtime": registry.status(extension_id)}))
        except TaskError as error:
            return outcome_response(Outcome.failed(error.code, str(error)))
        except (ValueError, TypeError, KeyError, UnicodeError, RecursionError, OverflowError) as error:
            logger.warning("[CompanionV2] 拓展生命周期命令无效 type=%s detail=%s",
                           type(error).__name__, str(error)[:200])
            return outcome_response(Outcome.failed(
                "integration_lifecycle_request_invalid", "invalid UTF-8 extension lifecycle command"))
