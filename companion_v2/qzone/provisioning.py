"""Idempotent private-route provisioning and static tool gating for QQ Zone.

Follows the exact same contract as ``companion_v2.conversation.content.provisioning``
and ``astrbot_host.game_access``:

* When ``qzone.enabled`` is ``False`` (the default), nothing is provisioned and
  no Qzone tool is exposed to the model (zero prompt or KV-cache overhead).
* When ``qzone.enabled`` is ``True`` on an assembled Qzone service in a private
  core-administrator conversation, missing installation / role selection /
  per-conversation consent / grants are provisioned idempotently, and active
  route choices carry forward cleanly across AstrBot ``conversation_id``
  rotations.
* Explicit package pauses, explicit role disables, and explicit consent or grant
  revocations are NEVER overwritten.
* Tool visibility in the model catalog respects static role-level Qzone switches
  (``enabled``, ``like_enabled``, ``comment_enabled``, ``publish_enabled``) so
  disabled actions stay hidden and ``tools_hash`` remains invariant across turns.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from datetime import datetime
import logging

from companion_v2.capabilities.models import CapabilityAuthorizationState, CapabilityDesiredState
from companion_v2.capabilities.privacy import is_core
from companion_v2.capabilities.repositories import CapabilityRepository
from companion_v2.execution.models import digest
from companion_v2.foundation.refs import ScopeKind, SubjectKind
from companion_v2.identity_policy.models import AuthorizationTier, GrantState
from companion_v2.identity_policy.repository import PersistentIdentityDirectory
from companion_v2.qzone.capability import (
    ACTIONS,
    ALBUM_LIST_ACTION,
    CAPABILITIES,
    COMMENT_ACTION,
    EXTENSION,
    LIKE_ACTION,
    PUBLISH_ACTION,
    READ_ACTION,
    package_descriptor,
)


logger = logging.getLogger(__name__)

QZONE_ACTIONS = frozenset(ACTIONS)
INVOKE_CAPABILITY = "extension.tool.invoke"


def is_qzone_action_enabled(action: str, settings: Mapping) -> bool:
    """Whether a Qzone tool action is permitted by static role-level settings."""
    if not isinstance(settings, Mapping) or settings.get("enabled") is not True:
        return False
    if action == READ_ACTION:
        return True
    if action == LIKE_ACTION:
        return settings.get("like_enabled") is True
    if action == COMMENT_ACTION:
        return settings.get("comment_enabled") is True
    if action in (PUBLISH_ACTION, ALBUM_LIST_ACTION):
        return settings.get("publish_enabled") is True
    return False


def _item_action(item) -> str:
    spec = getattr(item, "spec", None)
    if spec is not None:
        return str(getattr(spec, "action", "") or "")
    return str(getattr(item, "action", "") or "")


def prune_disabled_qzone_tools(application, context, offered, *, at: datetime | None = None):
    """Filter Qzone tools strictly by static role-level Qzone switches.

    Never consults per-turn cooldowns, daily counters, or transient network
    state so ``req.func_tool`` and ``tools_hash`` remain KV-cache stable.
    """
    if not offered or not any(_item_action(item) in QZONE_ACTIONS for item in offered):
        return offered
    service = getattr(application, "qzone", None)
    if service is None:
        return [item for item in offered if _item_action(item) not in QZONE_ACTIONS]
    qzone_settings = getattr(application, "qzone_settings", None) or getattr(service, "settings", None)
    if qzone_settings is None:
        return [item for item in offered if _item_action(item) not in QZONE_ACTIONS]
    observed_at = at
    if observed_at is None:
        now_fn = getattr(getattr(application, "tasks", None), "now", None) or getattr(application, "now", None)
        observed_at = now_fn() if callable(now_fn) else None
    try:
        settings = qzone_settings.read(context, observed_at)
    except Exception:
        return [item for item in offered if _item_action(item) not in QZONE_ACTIONS]
    if not isinstance(settings, Mapping) or settings.get("enabled") is not True:
        return [item for item in offered if _item_action(item) not in QZONE_ACTIONS]
    return [
        item for item in offered
        if _item_action(item) not in QZONE_ACTIONS or is_qzone_action_enabled(_item_action(item), settings)
    ]


def ensure_qzone_access(
    application,
    context,
    *,
    observed_at: datetime,
    log: logging.Logger | None = None,
) -> bool:
    """Idempotently adopt Qzone config and provision private core-admin access when enabled."""
    active_logger = log or logger
    service = getattr(application, "qzone", None)
    runtime = getattr(application, "runtime", None)
    qzone_settings = getattr(application, "qzone_settings", None) or getattr(service, "settings", None)
    if service is None or runtime is None or qzone_settings is None:
        return False
    extracted = _extract_private_identity(context)
    if extracted is None:
        return False
    role, scope, subject = extracted
    try:
        # Adopt the current Qzone configuration snapshot so diagnostics reflects
        # the running consumer even before the first network call.
        service.adopt_configuration(context, observed_at)
    except Exception:
        pass
    try:
        settings = qzone_settings.read(context, observed_at)
    except Exception:
        return False
    if not isinstance(settings, Mapping) or settings.get("enabled") is not True:
        return False
    try:
        with runtime.read_snapshot():
            if not _needs_provisioning(runtime, role, scope, subject, observed_at):
                return False
        with runtime.transaction():
            return _provision_in_transaction(runtime, context, role, scope, subject, observed_at, active_logger)
    except Exception as error:
        active_logger.warning("[CompanionV2] QQ 空间能力授权补齐失败 error_type=%s", type(error).__name__)
        return False


def _extract_private_identity(context):
    scope = getattr(context, "scope", None)
    role = getattr(getattr(context, "role_binding", None), "role", None)
    subject = getattr(getattr(context, "actor", None), "subject", None)
    if (
        scope is None
        or scope.kind is not ScopeKind.PRIVATE
        or role is None
        or subject is None
        or getattr(subject, "kind", None) is not SubjectKind.HUMAN
    ):
        return None
    return role, scope, subject


def _needs_provisioning(runtime, role, scope, subject, observed_at) -> bool:
    if not is_core(runtime, subject):
        return False
    repository = CapabilityRepository(runtime)
    package = package_descriptor()
    projected = repository.projection(extension_id=EXTENSION, role=role, scope=scope)
    if not projected.is_success:
        return projected.failure.code == "capability_not_installed"
    projection = projected.unwrap()
    installed = projection.installation
    if (installed.package_id, installed.package_version, installed.artifact_hash) != (
        package.package_id, package.package_version, package.artifact_hash,
    ):
        return False
    if installed.desired_state is not CapabilityDesiredState.ACTIVE:
        return False
    if projection.role_selection is not None and not projection.role_selection.enabled:
        return False
    if projection.role_selection is None:
        return True
    has_active = False
    for capability in CAPABILITIES:
        consent = repository.consent(
            extension_id=EXTENSION, capability_id=capability, subject=subject, scope=scope,
        )
        if consent.is_success:
            has_active = True
            continue
        if consent.failure.code == "capability_consent_missing":
            return True
    if not has_active:
        return False
    for grant_cap in (INVOKE_CAPABILITY, *CAPABILITIES):
        if _needs_route_grant(runtime, subject, scope, grant_cap, observed_at):
            return True
    return False


def _provision_in_transaction(runtime, context, role, scope, subject, observed_at, active_logger) -> bool:
    if not is_core(runtime, subject):
        return False
    repository = CapabilityRepository(runtime)
    package = package_descriptor()
    changed = False

    installed_outcome = repository.installation(extension_id=EXTENSION)
    if installed_outcome.is_success:
        installed = installed_outcome.unwrap()
        if (installed.package_id, installed.package_version, installed.artifact_hash) != (
            package.package_id, package.package_version, package.artifact_hash,
        ):
            return False
        if installed.desired_state is not CapabilityDesiredState.ACTIVE:
            return False
    else:
        if installed_outcome.failure.code != "capability_not_installed":
            return False
        reg = repository.register_descriptor(package, registered_at=observed_at)
        if not reg.is_success:
            active_logger.warning("[CompanionV2] QQ 空间能力包登记失败 code=%s", reg.failure.code)
            return False
        acquired = repository.acquire(
            extension_id=EXTENSION,
            package_id=package.package_id,
            package_version=package.package_version,
            expected_revision=0,
            observed_at=observed_at,
        )
        if not acquired.is_success:
            active_logger.warning("[CompanionV2] QQ 空间能力包安装失败 code=%s", acquired.failure.code)
            return False
        changed = True

    projected = repository.projection(extension_id=EXTENSION, role=role, scope=scope)
    if not projected.is_success:
        return changed
    projection = projected.unwrap()
    if projection.role_selection is not None:
        if not projection.role_selection.enabled:
            return changed
    else:
        enabled_res = repository.set_role_enabled(
            extension_id=EXTENSION,
            role=role,
            bot_id=scope.bot_id,
            enabled=True,
            expected_revision=0,
            observed_at=observed_at,
        )
        if not enabled_res.is_success:
            active_logger.warning("[CompanionV2] QQ 空间角色启用失败 code=%s", enabled_res.failure.code)
            return changed
        changed = True

    for capability in CAPABILITIES:
        consent = repository.consent(
            extension_id=EXTENSION, capability_id=capability, subject=subject, scope=scope,
        )
        if consent.is_success or consent.failure.code != "capability_consent_missing":
            continue
        previous = repository.latest_route_authorization(
            extension_id=EXTENSION, capability_id=capability, subject=subject, scope=scope,
        )
        state = previous.state if previous is not None else CapabilityAuthorizationState.ACTIVE
        auth_res = repository.set_authorization(
            extension_id=EXTENSION,
            capability_id=capability,
            subject=subject,
            scope=scope,
            state=state,
            expected_revision=0,
            observed_at=observed_at,
        )
        if auth_res.is_success:
            changed = True
        else:
            active_logger.warning(
                "[CompanionV2] QQ 空间能力授权补齐失败 capability=%s code=%s",
                capability,
                auth_res.failure.code,
            )

    active_caps = tuple(
        capability for capability in CAPABILITIES
        if repository.authorize(
            extension_id=EXTENSION, capability_id=capability, subject=subject, scope=scope,
        ).is_success
    )
    if active_caps:
        for grant_cap in (INVOKE_CAPABILITY, *active_caps):
            if _ensure_route_grant(runtime, context, subject, scope, grant_cap, observed_at):
                changed = True
    return changed


def _matching_route_grants(runtime, subject, scope, capability: str):
    identities = PersistentIdentityDirectory(runtime)
    return identities, tuple(
        grant
        for grant in identities.grants_for_subject(subject)
        if grant.capability == capability
        and replace(grant.scope, conversation_id=scope.conversation_id) == scope
    )


def _needs_route_grant(runtime, subject, scope, capability: str, observed_at: datetime) -> bool:
    _identities, grants = _matching_route_grants(runtime, subject, scope, capability)
    if any(grant.scope == scope for grant in grants):
        return False
    latest = max(
        grants,
        key=lambda grant: (grant.revoked_at or grant.valid_from, grant.revision, grant.grant_id),
        default=None,
    )
    if latest is not None and (
        latest.state is not GrantState.ACTIVE
        or latest.valid_from > observed_at
        or (latest.expires_at is not None and latest.expires_at <= observed_at)
    ):
        return False
    return True


def _ensure_route_grant(runtime, context, subject, scope, capability: str, observed_at: datetime) -> bool:
    identities, grants = _matching_route_grants(runtime, subject, scope, capability)
    if any(grant.scope == scope for grant in grants):
        return False
    latest = max(
        grants,
        key=lambda grant: (grant.revoked_at or grant.valid_from, grant.revision, grant.grant_id),
        default=None,
    )
    if latest is not None and (
        latest.state is not GrantState.ACTIVE
        or latest.valid_from > observed_at
        or (latest.expires_at is not None and latest.expires_at <= observed_at)
    ):
        return False
    expires_at = latest.expires_at if latest is not None else None
    if expires_at is None:
        binding_id = getattr(getattr(context, "actor", None), "binding_id", None)
        if binding_id:
            binding = next((item for item in identities.snapshot().bindings if item.binding_id == binding_id), None)
            if binding is not None:
                expires_at = binding.expires_at
    prefix = "qzone-invoke:" if capability == INVOKE_CAPABILITY else "qzone-access:"
    identities.issue_grant(
        grant_id=prefix + digest([subject, scope, capability]) + ":" + capability,
        subject=subject,
        scope=scope,
        capability=capability,
        tier=AuthorizationTier.STANDARD,
        valid_from=observed_at,
        expires_at=expires_at,
        expected_revision=identities.revision,
    )
    return True


__all__ = [
    "INVOKE_CAPABILITY",
    "QZONE_ACTIONS",
    "ensure_qzone_access",
    "is_qzone_action_enabled",
    "prune_disabled_qzone_tools",
]
