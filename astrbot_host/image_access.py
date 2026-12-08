"""补齐已安装原生生图能力在真实私聊上下文中的默认启用记录。"""

from __future__ import annotations

import asyncio
from dataclasses import replace
from datetime import datetime
import logging
import threading
from threading import get_ident
import time
from weakref import WeakKeyDictionary

from companion_v2.capabilities.models import CapabilityAuthorizationState, CapabilityDesiredState
from companion_v2.capabilities.repositories import CapabilityRepository
from companion_v2.execution.models import TaskContext, digest
from companion_v2.foundation.refs import ScopeKind
from companion_v2.identity_policy.models import AuthorizationTier, GrantState
from companion_v2.identity_policy.repository import PersistentIdentityDirectory
from companion_v2.storage.read_cache import capability_config_epoch_token
from companion_v2.storage.runtime import StorageRuntime


logger = logging.getLogger(__name__)

IMAGE_EXTENSION = "image"
IMAGE_CAPABILITIES = ("image.generate", "image.edit", "image.mask_edit")
GROUP_IMAGE_CAPABILITIES = ("image.generate", "image.edit")
_IMAGE_ACCESS_CACHE_LOCK = threading.Lock()
_IMAGE_ACCESS_CACHE_TTL_SECONDS = 30.0
_IMAGE_ACCESS_CACHE_MAX_ENTRIES = 512
_IMAGE_ACCESS_VERIFIED: WeakKeyDictionary = WeakKeyDictionary()
_CHAT_IMAGE_ENABLED_CACHE: WeakKeyDictionary = WeakKeyDictionary()


def clear_image_access_cache() -> None:
    """Clear verified image-access and chat-image short-circuit caches."""
    with _IMAGE_ACCESS_CACHE_LOCK:
        _IMAGE_ACCESS_VERIFIED.clear()
        _CHAT_IMAGE_ENABLED_CACHE.clear()


def _verified_cache_key(runtime: StorageRuntime, context: TaskContext):
    token = capability_config_epoch_token(runtime)
    if token is None:
        return None
    return (
        token,
        context.scope,
        context.role_binding.role,
        context.actor.subject,
    )


def _probe_chat_image_enabled(runtime: StorageRuntime, context: TaskContext, *, native_tool_port=None) -> bool:
    """Derive effective chat image availability from existing switches with zero new schema bloat.

    Checks (in O(1) once cached by the dual-DB capability/config epoch token):
    1. Role/installation image output settings (honouring an optional explicit
       ``chat_image_enabled`` boolean override for smooth migration alongside
       ``allow_user_requests``, ``trigger_mode != "off"``, ``group_enabled``,
       and ``request_permission``);
    2. Native ``image`` installation desired state & role selection;
    3. Native image extension ``enabled`` flag when ``native_tool_port`` is bound.
    Fails open (returns ``True``) for lightweight stub runtimes without SQLite tables.
    """
    if runtime is None or not callable(getattr(runtime, "read_one", None)):
        return True
    try:
        from companion_v2.conversation.media.output_settings import (
            effective_settings,
            image_request_denial,
        )
        values = effective_settings(runtime, context)
        if values.get("chat_image_enabled") is False:
            return False
        if image_request_denial(runtime, context, values) is not None:
            return False
    except Exception:
        return True
    try:
        repository = CapabilityRepository(runtime)
        projected = repository.projection(
            extension_id=IMAGE_EXTENSION,
            role=context.role_binding.role,
            scope=context.scope,
        )
        if not projected.is_success:
            return False
        projection = projected.unwrap()
        if projection.installation.desired_state is not CapabilityDesiredState.ACTIVE:
            return False
        if projection.role_selection is not None and not projection.role_selection.enabled:
            return False
    except Exception:
        return True
    if native_tool_port is not None:
        try:
            from . import model_route_material
            api = model_route_material._resolve_image_extension_api(native_tool_port)
            if api is not None and model_route_material._image_configuration(native_tool_port) is None:
                return False
        except Exception:
            pass
    return True


def is_chat_image_effectively_enabled(
    runtime: StorageRuntime,
    context: TaskContext,
    *,
    native_tool_port=None,
) -> bool:
    """O(1) cached check returning False when chat image generation is effectively disabled."""
    if runtime is None or not callable(getattr(runtime, "read_one", None)):
        return True
    token = capability_config_epoch_token(runtime)
    cfg_fp = None
    if native_tool_port is not None:
        try:
            from .model_route_material import image_configuration_fingerprint
            cfg_fp = image_configuration_fingerprint(native_tool_port)
        except Exception:
            cfg_fp = None
    cache_key = None
    if token is not None and (native_tool_port is None or cfg_fp is not None):
        cache_key = (
            token,
            context.scope,
            context.role_binding.role,
            context.actor.subject,
            cfg_fp,
        )
        with _IMAGE_ACCESS_CACHE_LOCK:
            bucket = _CHAT_IMAGE_ENABLED_CACHE.get(runtime)
            if bucket is not None and cache_key in bucket:
                return bucket[cache_key]
    read_snapshot = getattr(runtime, "read_snapshot", None)
    if callable(read_snapshot) and getattr(runtime, "_write_owner_thread_id", None) != get_ident():
        with read_snapshot():
            enabled = _probe_chat_image_enabled(runtime, context, native_tool_port=native_tool_port)
    else:
        enabled = _probe_chat_image_enabled(runtime, context, native_tool_port=native_tool_port)
    if cache_key is not None:
        with _IMAGE_ACCESS_CACHE_LOCK:
            try:
                bucket = _CHAT_IMAGE_ENABLED_CACHE.get(runtime)
                if bucket is None:
                    bucket = {}
                    _CHAT_IMAGE_ENABLED_CACHE[runtime] = bucket
                if len(bucket) >= _IMAGE_ACCESS_CACHE_MAX_ENTRIES:
                    bucket.pop(next(iter(bucket)), None)
                bucket[cache_key] = enabled
            except TypeError:
                pass
    return enabled


chat_image_enabled = is_chat_image_effectively_enabled


def _is_verified_cached(runtime: StorageRuntime, key) -> bool:
    if key is None:
        return False
    now_mono = time.monotonic()
    with _IMAGE_ACCESS_CACHE_LOCK:
        bucket = _IMAGE_ACCESS_VERIFIED.get(runtime)
        if not bucket:
            return False
        cached_at = bucket.get(key)
        if cached_at is not None and (now_mono - cached_at) <= _IMAGE_ACCESS_CACHE_TTL_SECONDS:
            return True
        if cached_at is not None:
            bucket.pop(key, None)
        return False


def _mark_verified_cached(runtime: StorageRuntime, key) -> None:
    if key is None:
        return
    now_mono = time.monotonic()
    with _IMAGE_ACCESS_CACHE_LOCK:
        try:
            bucket = _IMAGE_ACCESS_VERIFIED.get(runtime)
            if bucket is None:
                bucket = {}
                _IMAGE_ACCESS_VERIFIED[runtime] = bucket
        except TypeError:
            return
        if len(bucket) >= _IMAGE_ACCESS_CACHE_MAX_ENTRIES:
            oldest = next(iter(bucket))
            bucket.pop(oldest, None)
        bucket[key] = now_mono


def _needs_image_access_write(runtime: StorageRuntime, context: TaskContext, observed_at: datetime) -> bool:
    """Fast read-only pre-check to avoid taking the SQLite writer lock on steady-state turns."""
    repository = CapabilityRepository(runtime)
    role, scope, subject = context.role_binding.role, context.scope, context.actor.subject
    capabilities = IMAGE_CAPABILITIES
    if scope.kind is ScopeKind.GROUP:
        from companion_v2.conversation.media.output_settings import effective_settings, image_request_denial
        denial = image_request_denial(runtime, context, effective_settings(runtime, context))
        if denial is not None:
            logger.debug("[CompanionV2] 群聊生图策略未放行 reason=%s subject=%s group=%s conversation=%s",
                         denial[0], subject.subject_id, scope.native_scope_id, scope.conversation_id)
            return False
        capabilities = GROUP_IMAGE_CAPABILITIES
    projected = repository.projection(extension_id=IMAGE_EXTENSION, role=role, scope=scope)
    if not projected.is_success:
        logger.info("[CompanionV2] 生图能力投影不可用 code=%s role=%s kind=%s",
                    projected.failure.code, role.subject_id, scope.kind.value)
        return False
    projection = projected.unwrap()
    if projection.installation.desired_state is not CapabilityDesiredState.ACTIVE:
        return False
    if projection.role_selection is None:
        return True
    if not projection.role_selection.enabled:
        logger.info("[CompanionV2] 生图能力未对角色启用 role=%s bot=%s",
                    role.subject_id, scope.bot_id)
        return False
    for capability in capabilities:
        consent = repository.consent(extension_id=IMAGE_EXTENSION, capability_id=capability,
                                     subject=subject, scope=scope)
        if not consent.is_success and consent.failure.code == "capability_consent_missing":
            return True
    if any(repository.authorize(extension_id=IMAGE_EXTENSION, capability_id=capability,
                                subject=subject, scope=scope).is_success for capability in capabilities):
        identities = PersistentIdentityDirectory(runtime)
        grants = tuple(grant for grant in identities.grants_for_subject(subject)
                       if grant.capability == "extension.tool.invoke"
                       and replace(grant.scope, conversation_id=scope.conversation_id) == scope)
        if any(grant.scope == scope for grant in grants):
            return False
        latest = max(grants, key=lambda grant: (grant.revoked_at or grant.valid_from,
                                                grant.revision, grant.grant_id), default=None)
        if latest is not None and (latest.state is not GrantState.ACTIVE or latest.valid_from > observed_at
                                   or latest.expires_at is not None and latest.expires_at <= observed_at):
            return False
        return True
    return False


def ensure_image_access(runtime: StorageRuntime, context: TaskContext, *, observed_at: datetime) -> None:
    """补齐原生生图能力在当前已验证会话中的独立授权记录。

    私聊沿用原有默认值；群聊只在角色生图配置明确允许当前发言人时，
    为该群聊窗口签发 ``image.generate`` / ``image.edit``。群聊授权与私聊
    完全隔离，且本函数不签发屏幕等其他能力的权限。
    """
    if context.scope.kind not in (ScopeKind.PRIVATE, ScopeKind.GROUP):
        return
    try:
        # When called outside an active write transaction, check write-epoch cache
        # and then probe read-only first so steady-state turns never block on SQLite
        # or contend for the writer lock.
        if getattr(runtime, "_write_owner_thread_id", None) != get_ident():
            cache_key = _verified_cache_key(runtime, context)
            if _is_verified_cached(runtime, cache_key):
                return
            read_snapshot = getattr(runtime, "read_snapshot", None)
            if callable(read_snapshot):
                with read_snapshot():
                    if not _needs_image_access_write(runtime, context, observed_at):
                        _mark_verified_cached(runtime, cache_key)
                        return
        with runtime.transaction():
            _ensure_image_access(runtime, context, observed_at)
    except Exception as error:
        logger.warning("[CompanionV2] 生图能力授权补齐失败 error_type=%s", type(error).__name__)


async def ensure_image_access_async(runtime: StorageRuntime, context: TaskContext, *, observed_at: datetime) -> None:
    """Non-blocking variant of :func:`ensure_image_access` for async reply hooks."""
    if context.scope.kind not in (ScopeKind.PRIVATE, ScopeKind.GROUP):
        return
    await asyncio.to_thread(ensure_image_access, runtime, context, observed_at=observed_at)


def _ensure_image_access(runtime, context, observed_at):
    repository = CapabilityRepository(runtime)
    role, scope, subject = context.role_binding.role, context.scope, context.actor.subject
    capabilities = IMAGE_CAPABILITIES
    if scope.kind is ScopeKind.GROUP:
        from companion_v2.conversation.media.output_settings import effective_settings, image_request_denial
        denial = image_request_denial(runtime, context, effective_settings(runtime, context))
        if denial is not None:
            # This runs on every group turn (turn resolution, catalogue build and
            # reply tools all call it), whether or not anyone asked for an image,
            # so it must stay out of the INFO stream: operators read
            # "群聊生图未授权" as a failed request and go hunting for a bug. The
            # actionable denial is logged where an image action is actually
            # dispatched (``ImageQuotaGate._admit``), and the reason also lands in
            # the catalogue diagnostics for the 治理与维护 page.
            logger.debug("[CompanionV2] 群聊生图策略未放行 reason=%s subject=%s group=%s conversation=%s",
                         denial[0], subject.subject_id, scope.native_scope_id, scope.conversation_id)
            return
        capabilities = GROUP_IMAGE_CAPABILITIES
    projected = repository.projection(extension_id=IMAGE_EXTENSION, role=role, scope=scope)
    if not projected.is_success:
        logger.info("[CompanionV2] 生图能力投影不可用 code=%s role=%s kind=%s",
                    projected.failure.code, role.subject_id, scope.kind.value)
        return
    projection = projected.unwrap()
    if projection.installation.desired_state is not CapabilityDesiredState.ACTIVE:
        return
    if projection.role_selection is not None:
        if not projection.role_selection.enabled:
            logger.info("[CompanionV2] 生图能力未对角色启用 role=%s bot=%s",
                        role.subject_id, scope.bot_id)
            return
    else:
        result = repository.set_role_enabled(
            extension_id=IMAGE_EXTENSION, role=role, bot_id=scope.bot_id, enabled=True,
            expected_revision=0, observed_at=observed_at)
        if not result.is_success:
            logger.warning("[CompanionV2] 生图能力角色启用失败 code=%s", result.failure.code)
            return
    for capability in capabilities:
        consent = repository.consent(extension_id=IMAGE_EXTENSION, capability_id=capability,
                                     subject=subject, scope=scope)
        if consent.is_success or consent.failure.code != "capability_consent_missing":
            continue
        # AstrBot 新建对话或切换人格后 conversation_id 会变化。沿用同一用户、
        # bot、账号和私聊窗口最近的选择，避免把之前撤回的能力重新默认开启。
        previous = repository.latest_route_authorization(
            extension_id=IMAGE_EXTENSION, capability_id=capability, subject=subject, scope=scope)
        state = previous.state if previous is not None else CapabilityAuthorizationState.ACTIVE
        result = repository.set_authorization(
            extension_id=IMAGE_EXTENSION, capability_id=capability, subject=subject, scope=scope,
            state=state, expected_revision=0, observed_at=observed_at)
        if not result.is_success:
            logger.warning("[CompanionV2] 生图能力授权失败 capability=%s code=%s",
                           capability, result.failure.code)
    if any(repository.authorize(extension_id=IMAGE_EXTENSION, capability_id=capability,
                                subject=subject, scope=scope).is_success for capability in capabilities):
        _ensure_invocation_grant(runtime, context, observed_at)


def _ensure_invocation_grant(runtime, context, observed_at):
    """补上工具执行入口；每项生图能力仍由原生能力授权单独检查。"""
    identities = PersistentIdentityDirectory(runtime)
    scope, subject = context.scope, context.actor.subject
    grants = tuple(grant for grant in identities.grants_for_subject(subject)
                   if grant.capability == "extension.tool.invoke"
                   and replace(grant.scope, conversation_id=scope.conversation_id) == scope)
    # 已有授权、撤回、到期或尚未生效的决定均不覆盖。
    if any(grant.scope == scope for grant in grants):
        return
    latest = max(grants, key=lambda grant: (grant.revoked_at or grant.valid_from,
                                          grant.revision, grant.grant_id), default=None)
    if latest is not None and (latest.state is not GrantState.ACTIVE or latest.valid_from > observed_at
                              or latest.expires_at is not None and latest.expires_at <= observed_at):
        return
    identities.issue_grant(grant_id="image-access:" + digest([subject, scope]), subject=subject,
        scope=scope, capability="extension.tool.invoke", tier=AuthorizationTier.STANDARD,
        valid_from=observed_at, expires_at=latest.expires_at if latest is not None else None,
        expected_revision=identities.revision)


def provision_private_image_consent(runtime: StorageRuntime, context: TaskContext, *,
                                    observed_at: datetime) -> bool:
    """Last-resort consent provisioning for the current private conversation.

    ``ensure_image_access`` normally does this before the catalogue is built, but
    a conversation switch can still leave the exact-scope rows absent. This
    fallback only creates rows that are missing; an explicit revocation is never
    overwritten, and group windows keep their own role/consent gate.
    """
    if getattr(getattr(context, "scope", None), "kind", None) is not ScopeKind.PRIVATE:
        return False
    from companion_v2.capabilities.models import CapabilityAuthorizationState, CapabilityDesiredState
    try:
        repository = CapabilityRepository(runtime)
        installed = repository.installation(extension_id=IMAGE_EXTENSION)
        if not installed.is_success:
            return False
        if installed.unwrap().desired_state is not CapabilityDesiredState.ACTIVE:
            return False
        role, scope, subject = context.role_binding.role, context.scope, context.actor.subject
        projection = repository.projection(extension_id=IMAGE_EXTENSION, role=role, scope=scope)
        if not projection.is_success:
            return False
        selection = projection.unwrap().role_selection
        if selection is not None and not selection.enabled:
            return False
        created = False
        with runtime.transaction():
            for capability in IMAGE_CAPABILITIES:
                consent = repository.consent(extension_id=IMAGE_EXTENSION, capability_id=capability,
                                             subject=subject, scope=scope)
                if consent.is_success or consent.failure.code != "capability_consent_missing":
                    continue
                result = repository.set_authorization(
                    extension_id=IMAGE_EXTENSION, capability_id=capability, subject=subject, scope=scope,
                    state=CapabilityAuthorizationState.ACTIVE, expected_revision=0, observed_at=observed_at)
                if result.is_success:
                    created = True
                else:
                    logger.warning("[CompanionV2] 生图会话授权补齐失败 capability=%s code=%s",
                                   capability, result.failure.code)
        return created
    except Exception as error:
        logger.warning("[CompanionV2] 生图会话授权补齐异常 error_type=%s", type(error).__name__)
        return False
