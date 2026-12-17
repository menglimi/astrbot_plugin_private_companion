"""Authenticated product manifest and bundled extension lifecycle routes."""

from __future__ import annotations

import asyncio
import json
import logging
from pathlib import Path
from typing import Any

from astrbot.api.web import request

from companion_v2.capabilities import CapabilityManagementService, CapabilityRepository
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
from .extension_access import WindowGrants
from .management_identity import authorize_dashboard_request, dashboard_operator
from .integration_registry import UnifiedCompanionExtensionAPI
from .native_extensions.builtins import MANAGED_EXTENSIONS
from .native_extensions.image_native.nai_backend import NAIImageBackend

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
            PREFIX + "/integration/lifecycle",
            self.lifecycle,
            ["POST"],
            "Assemble, update, pause, resume or uninstall a bundled Companion V2 extension",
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
                return outcome_response(Outcome.success({"receipt": receipt, "installation": installation,
                    "role_selection": role_selection, "runtime": registry.status(extension_id)}))
        except TaskError as error:
            return outcome_response(Outcome.failed(error.code, str(error)))
        except (ValueError, TypeError, KeyError, UnicodeError, RecursionError, OverflowError) as error:
            logger.warning("[CompanionV2] 拓展生命周期命令无效 type=%s detail=%s",
                           type(error).__name__, str(error)[:200])
            return outcome_response(Outcome.failed(
                "integration_lifecycle_request_invalid", "invalid UTF-8 extension lifecycle command"))
