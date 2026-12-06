"""Read authorized phone, location and screen summaries for one private core reply."""

from __future__ import annotations

from collections.abc import Mapping
import logging

from companion_v2.capabilities.models import CapabilityDesiredState
from companion_v2.capabilities.privacy import is_core
from companion_v2.capabilities.repositories import CapabilityRepository
from companion_v2.conversation.desktop_presence import (
    presence_staleness_thresholds,
    project_desktop_presence,
)
from companion_v2.conversation.device_context import project_device_context
from companion_v2.conversation.location_context import project_location_context
from companion_v2.conversation.phone_context import project_phone_context
from companion_v2.conversation.screen_context import project_screen_context
from companion_v2.execution.models import require
from companion_v2.foundation.refs import ScopeKind
from companion_v2.screen.configuration import (
    GROUP as SCREEN_GROUP,
    ScreenConfigurationOwner,
    configuration_fields as screen_configuration_fields,
    target_for as screen_target_for,
    validate_snapshot as validate_screen_snapshot,
)
from companion_v2.screen.models import SCREEN_EXTENSION

from .core_reply_health import REALITY_EXTENSION, _reality_registry, authorized_mobile_snapshot
from .native_extensions.screen_observer import screen_window_consented


logger = logging.getLogger(__name__)


def phone_scene_snapshot(application, context, at):
    """Return the phone's recent foreground summary, or None when unusable.

    The snapshot is read through the same private-window consent gate as health
    material, so an unauthorized or disabled Reality capability never reaches
    the prompt.
    """
    snapshot = authorized_mobile_snapshot(application, context)
    if snapshot is None:
        return None
    try:
        return project_phone_context(snapshot, observed_at=at)
    except Exception as error:
        logger.warning("[CompanionV2] 核心回复手机场景降级 error_type=%s", type(error).__name__)
        return None


def _read_allow_prompt_coordinates_flag(source) -> bool:
    if isinstance(source, Mapping):
        if source.get("mobile.allow_prompt_coordinates") is True:
            return True
        mobile = source.get("mobile")
        if isinstance(mobile, Mapping) and mobile.get("allow_prompt_coordinates") is True:
            return True
    return False


def _is_private_owner_context(application, context) -> bool:
    """Strictly verify private-owner scope; group and non-owner windows fail closed."""
    scope = getattr(context, "scope", None)
    if getattr(scope, "kind", None) is not ScopeKind.PRIVATE:
        return False
    actor = getattr(context, "actor", None)
    principal = getattr(actor, "principal", None)
    account_text = str(getattr(principal, "native_account_id", "") or "").strip() if principal is not None else ""
    scope_text = str(getattr(scope, "native_scope_id", "") or "").strip()
    if not account_text or not scope_text or scope_text == "*" or account_text != scope_text:
        return False
    subject = getattr(actor, "subject", None)
    runtime = getattr(application, "runtime", None)
    if runtime is None or subject is None:
        return False
    try:
        return bool(is_core(runtime, subject))
    except Exception:
        return False


def allow_prompt_coordinates_for(application, context, *, snapshot=None) -> bool:
    """Return True only for an opted-in private owner chat; strictly False in groups."""
    if not _is_private_owner_context(application, context):
        return False
    if _read_allow_prompt_coordinates_flag(getattr(application, "config", None)):
        return True
    if _read_allow_prompt_coordinates_flag(getattr(application, "host_config", None)):
        return True
    registry = _reality_registry(application)
    service = registry.active_service(REALITY_EXTENSION) if registry is not None else None
    if service is not None:
        cfg_bool = getattr(service, "_cfg_bool", None)
        if callable(cfg_bool):
            try:
                if cfg_bool("mobile.allow_prompt_coordinates", False) is True:
                    return True
            except Exception:
                pass
        if _read_allow_prompt_coordinates_flag(getattr(service, "config", None)):
            return True
    if isinstance(snapshot, Mapping):
        privacy = snapshot.get("privacy")
        if isinstance(privacy, Mapping) and privacy.get("allow_prompt_coordinates") is True:
            return True
    return False


def location_scene_snapshot(application, context, at):
    """Return a bounded mobile location summary for private chat only.

    Shares the exact private-window, role-enablement and capability-consent gate
    used by health and foreground phone activity; group chats always get None.
    Coordinates and trajectory are stripped by default and passed through ONLY
    when the private owner opts into ``mobile.allow_prompt_coordinates``.
    """
    scope = getattr(context, "scope", None)
    if getattr(scope, "kind", None) is not ScopeKind.PRIVATE:
        return None
    snapshot = authorized_mobile_snapshot(application, context)
    if snapshot is None:
        return None
    allow_coords = allow_prompt_coordinates_for(application, context, snapshot=snapshot)
    try:
        return project_location_context(
            snapshot,
            observed_at=at,
            allow_prompt_coordinates=allow_coords,
            scope_kind=getattr(scope, "kind", None),
        )
    except Exception as error:
        logger.warning("[CompanionV2] 核心回复手机位置降级 error_type=%s", type(error).__name__)
        return None


def device_scene_snapshot(application, context, at):
    """Return a bounded mobile device status summary for private chat only.

    Shares the exact private-window, role-enablement and capability-consent gate
    used by health, location and foreground phone activity; group chats always
    get None.
    """
    snapshot = authorized_mobile_snapshot(application, context)
    if snapshot is None:
        return None
    try:
        return project_device_context(snapshot, observed_at=at)
    except Exception as error:
        logger.warning("[CompanionV2] 核心回复手机设备状态降级 error_type=%s", type(error).__name__)
        return None


def screen_scene_snapshot(application, context, at):
    """Return the newest desensitized desktop screen summary within 15 min for private owner chat only.

    Strictly isolated to the exact authorized private owner window: group chats,
    other users, unconsented scopes, and analyses older than 15 minutes always get None.
    """
    scope = getattr(context, "scope", None)
    if getattr(scope, "kind", None) is not ScopeKind.PRIVATE:
        return None
    principal = getattr(getattr(context, "actor", None), "principal", None)
    account_text = str(getattr(principal, "native_account_id", "") or "").strip() if principal is not None else ""
    scope_text = str(getattr(scope, "native_scope_id", "") or "").strip()
    if not account_text or not scope_text or scope_text == "*" or account_text != scope_text:
        return None
    capabilities = getattr(application, "capabilities", None)
    role = getattr(getattr(context, "role_binding", None), "role", None)
    if (capabilities is None or role is None
            or not callable(getattr(capabilities, "require_role_enabled", None))):
        return None
    try:
        from companion_v2.screen.repositories import SCREEN_EXTENSION
        if not capabilities.require_role_enabled(
            extension_id=SCREEN_EXTENSION,
            role=role,
            bot_id=getattr(scope, "bot_id", None),
        ).is_success:
            return None
    except Exception as error:
        logger.warning("[CompanionV2] 核心回复屏幕角色授权校验降级 error_type=%s", type(error).__name__)
        return None
    repository = getattr(application, "screen_repository", None)
    if repository is None or not callable(getattr(repository, "latest_analysis", None)):
        return None
    try:
        materials = require(repository.latest_analysis(
            scope=scope, resolved=context.actor, observed_at=at,
        ))
        if not materials:
            return None
        item = materials[0]
        analysis = getattr(item, "analysis", None)
        capture = getattr(getattr(item, "material", None), "capture", None)
        if analysis is None or capture is None or getattr(capture, "captured_at", None) is None:
            return None
        return project_screen_context(
            analysis.interpretation,
            captured_at=capture.captured_at,
            observed_at=at,
        )
    except Exception as error:
        logger.warning("[CompanionV2] 核心回复桌面屏幕感知降级 error_type=%s", type(error).__name__)
        return None


def _native_screen_registry(application):
    """Find the native registry holding screen_observer even behind composite tool ports."""
    pending = [getattr(application, "native_tool_port", None)]
    seen = set()
    while pending:
        port = pending.pop()
        if port is None or id(port) in seen:
            continue
        seen.add(id(port))
        if hasattr(port, "screen_observer"):
            return port
        pending.extend(getattr(port, "ports", ()) or ())
    return None


def _screen_observer(application):
    registry = _native_screen_registry(application)
    observer = getattr(registry, "screen_observer", None) if registry is not None else None
    if observer is not None:
        return observer
    return getattr(application, "screen_observer", None)


def screen_observer_for(application):
    return _screen_observer(application)


def _authorized_screen_window_settings(application, context):
    """Verify private-owner scope and active Screen role/consent; return Screen settings or None."""
    scope = getattr(context, "scope", None)
    if getattr(scope, "kind", None) is not ScopeKind.PRIVATE:
        return None
    actor = getattr(context, "actor", None)
    principal = getattr(actor, "principal", None)
    subject = getattr(actor, "subject", None)
    account_text = str(getattr(principal, "native_account_id", "") or "").strip() if principal is not None else ""
    scope_text = str(getattr(scope, "native_scope_id", "") or "").strip()
    if not account_text or not scope_text or scope_text == "*" or account_text != scope_text:
        return None
    role = getattr(getattr(context, "role_binding", None), "role", None)
    runtime = getattr(application, "runtime", None)
    if role is None or subject is None or runtime is None:
        return None
    registry = _native_screen_registry(application)
    if registry is not None and SCREEN_EXTENSION in getattr(registry, "_blocked_extension_ids", ()):
        return None
    capabilities = CapabilityRepository(runtime)
    installed = capabilities.installation(extension_id=SCREEN_EXTENSION)
    if not installed.is_success or installed.unwrap().desired_state is not CapabilityDesiredState.ACTIVE:
        return None
    if not capabilities.require_role_enabled(
        extension_id=SCREEN_EXTENSION,
        role=role,
        bot_id=getattr(scope, "bot_id", None),
    ).is_success:
        return None
    if not screen_window_consented(runtime, subject=subject, scope=scope):
        return None
    snapshot = ScreenConfigurationOwner(runtime).read(
        screen_target_for(context), screen_configuration_fields(),
    )
    return validate_screen_snapshot({
        key.removeprefix(SCREEN_GROUP + "."): item.value
        for key, item in snapshot.fields.items()
    })


def _desktop_presence_window_settings(application, context):
    """Verify private-owner scope, active Screen role/consent, and background_presence_enabled."""
    values = _authorized_screen_window_settings(application, context)
    if values is None or values.get("background_presence_enabled") is not True:
        return None
    return values


def desktop_live_capture_window_settings(application, context):
    """Verify private-owner scope, active Screen role/consent, and reply_auto_capture_enabled."""
    values = _authorized_screen_window_settings(application, context)
    if values is None or values.get("reply_auto_capture_enabled") is not True:
        return None
    return values


def desktop_live_capture_window_capable(application, context, at=None) -> bool:
    """Return True when this private owner window opts into inbound live desktop screenshots.

    Strictly turn-invariant: depends ONLY on private-owner scope, active
    ``companion.screen.native`` role/consent, and window ``screen.reply_auto_capture_enabled``,
    never inspecting live RAM presence, cooldowns, or collector availability.
    """
    del at
    try:
        return desktop_live_capture_window_settings(application, context) is not None
    except Exception:
        return False


def desktop_presence_window_capable(application, context, at) -> bool:
    """Return True when this private owner window has desktop presence enabled and consented.

    Strictly turn-invariant: depends ONLY on private-owner scope, active
    ``companion.screen.native`` role/consent, and window ``screen.background_presence_enabled``,
    never inspecting live RAM presence samples so ``system_hash`` stays cacheable.
    """
    del at
    try:
        return _desktop_presence_window_settings(application, context) is not None
    except Exception:
        return False


def desktop_presence_snapshot(application, context, at):
    """Return projected RAM-only desktop presence for one authorized private owner window."""
    try:
        values = _desktop_presence_window_settings(application, context)
        if values is None:
            return None
        observer = _screen_observer(application)
        if observer is None or not callable(getattr(observer, "latest_presence", None)):
            return None
        sample = observer.latest_presence()
        if sample is None:
            return None
        recent_getter = getattr(observer, "recent_activity", None)
        recent_activity = recent_getter() if callable(recent_getter) else ()
        stale_seconds, max_age_seconds = presence_staleness_thresholds(
            values.get("background_poll_interval_seconds")
        )
        return project_desktop_presence(
            sample,
            observed_at=at,
            recent_activity=recent_activity,
            stale_seconds=stale_seconds,
            max_age_seconds=max_age_seconds,
        )
    except Exception as error:
        logger.warning("[CompanionV2] 核心回复电脑在场状态降级 error_type=%s", type(error).__name__)
        return None


__all__ = [
    "allow_prompt_coordinates_for",
    "desktop_live_capture_window_capable",
    "desktop_live_capture_window_settings",
    "desktop_presence_snapshot",
    "desktop_presence_window_capable",
    "device_scene_snapshot",
    "location_scene_snapshot",
    "phone_scene_snapshot",
    "screen_observer_for",
    "screen_scene_snapshot",
]
