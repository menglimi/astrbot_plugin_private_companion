"""V2 native execution through pinned AstrBot ports, JSON and verified bytes."""

from __future__ import annotations

import asyncio
from contextlib import nullcontext
from dataclasses import replace
from datetime import datetime, timezone
import inspect
import json
import logging
import re
import sqlite3
import traceback
from types import MappingProxyType
from typing import Callable, Mapping

from companion_v2.adapters.astrbot.tools import AstrBotToolPort, map_tools
from companion_v2.capabilities.native import invocation_request, json_document, parse_result
from companion_v2.capabilities.native_reads import READ_ACTIONS, NativeReadConsumer
from companion_v2.capabilities.repositories import CapabilityRepository
from companion_v2.capabilities.models import CapabilityDesiredState
from companion_v2.conversation.external_tools import ExternalToolInvocation, ExternalToolResponse
from companion_v2.execution.models import TaskError, digest, encode, encode_prompt, require
from companion_v2.foundation.outcome import Outcome
from companion_v2.foundation.refs import SourceRef, VersionRef
from companion_v2.references.daily_outfit import parse_daily_outfit_image_id
from companion_v2.sources.models import GovernanceState, SourceRecord

logger = logging.getLogger(__name__)

from .discovery import discover
from .image_native.references import EDIT_REFERENCE_ROLES
from .image_native.types import (
    DAILY_OUTFIT_CALL_ID,
    MAX_REFERENCE_IMAGES,
    NativeImageError,
    normalize_preferred_route,
)
from .images import IMAGE_ACTIONS, ImageReferenceLease, image_result_handler
from .image_settings import read_image_settings
from .content import ACTIONS as CONTENT_ACTIONS, ContentConsumer
from .screens import ACTION as SCREEN_ACTION, ScreenAdopter
from .reality_camera import ACTION as REALITY_CAMERA_ACTION, RealityCameraConsumer, RealityCameraGuard


TOGETHER_CREATE_ACTION = "together.room.create"
_ERROR_CODE_RE = re.compile(r"[a-z][a-z0-9_]{0,95}")
_IMAGE_PREFLIGHT_LEASE_CODES = frozenset({
    "reference_ids_invalid", "reference_media_unavailable", "native_reference_limit",
    "reference_image_limit", "reference_image_invalid", "reference_fingerprint_mismatch",
    "reference_not_found", "reference_role_disabled", "reference_group_disabled",
    "photo_reference_disabled", "photo_reference_group_disabled",
})


def _normalize_error_code(code, state):
    if state == "succeeded":
        return None
    if isinstance(code, str) and _ERROR_CODE_RE.fullmatch(code):
        return code
    return "native_operation_failed" if state == "failed" else "native_result_unknown"


def together_execution_binding(settings):
    voice = settings.voice_reply_policy
    return {"model_provider_id": settings.provider_id,
            "tts_provider_id": voice.provider_for_language(),
            "tts_language": voice.language,
            "tts_timeout_seconds": voice.timeout_seconds}


def together_voice_policy(application, context, *, now=None):
    """Read the live Companion per-language voice policy for one role/window."""
    reply_settings = getattr(application, "reply_settings", None)
    capture = getattr(reply_settings, "capture", None)
    if not callable(capture) or context is None:
        return None
    try:
        from companion_v2.conversation.reply_settings import VOICE_FIELDS
        from companion_v2.conversation.voice_reply import VoiceReplyPolicy

        observed_at = now if isinstance(now, datetime) else datetime.now(timezone.utc)
        captured = capture(context, observed_at)
        values = captured.get("settings") if isinstance(captured, Mapping) else None
        if not isinstance(values, Mapping):
            return None
        defaults = VoiceReplyPolicy()
        return VoiceReplyPolicy(**{
            key: values.get("voice_" + key, getattr(defaults, key))
            for key in VOICE_FIELDS
        })
    except Exception:
        return None


def together_context_execution(base_binding, application, context, *, now=None):
    """Overlay live Companion per-language voice defaults onto the 4-key room execution binding."""
    execution = dict(base_binding or {})
    policy = together_voice_policy(application, context, now=now)
    if policy is None:
        return execution
    scope_kind = getattr(getattr(getattr(context, "scope", None), "kind", None), "value", "private")
    channel = "group" if scope_kind == "group" else "private"
    provider_id = policy.provider_for_language(channel)
    if provider_id:
        execution["tts_provider_id"] = provider_id
    execution["tts_language"] = policy.language
    execution["tts_timeout_seconds"] = policy.timeout_seconds
    return execution


def _together_provider_id(provider):
    try:
        meta = provider.meta() if callable(getattr(provider, "meta", None)) else None
    except Exception:
        meta = None
    config = getattr(provider, "provider_config", None) or getattr(provider, "config", None)
    for candidate in (
        meta.get("id") if isinstance(meta, dict) else getattr(meta, "id", ""),
        config.get("id") if isinstance(config, dict) else getattr(config, "id", ""),
        getattr(provider, "provider_id", ""),
        getattr(provider, "id", ""),
    ):
        cleaned = str(candidate or "").strip()
        if cleaned:
            return cleaned
    return ""


def _together_provider_available(provider_id, *, capability, context=None, service=None,
                                 provider_resolver=None):
    """Validate a room provider override when a host resolver is reachable.

    Returns ``True`` when the provider is registered and exposes *capability*,
    ``False`` when the host resolver checked it and found it missing or
    incompatible, and ``None`` when no host resolver is available.
    """
    resolver = provider_resolver if callable(provider_resolver) else None
    effective_context = context if context is not None else getattr(service, "context", None)
    if resolver is None and effective_context is not None:
        candidate = getattr(effective_context, "get_provider_by_id", None)
        if callable(candidate):
            resolver = candidate
    if resolver is None and effective_context is None:
        candidate = getattr(service, "_get_provider_by_id", None)
        if callable(candidate):
            resolver = candidate

    tts_lister = (
        getattr(effective_context, "get_all_tts_providers", None)
        if capability == "get_audio" and effective_context is not None else None
    )
    if resolver is None and not callable(tts_lister):
        return None

    if capability == "get_audio":
        from companion_v2.conversation.voice_reply import parse_tts_provider_chain

        candidates = parse_tts_provider_chain(provider_id)
        if not candidates:
            return False
        has_anonymous = False
        lister_succeeded = False
        if callable(tts_lister):
            try:
                tts_items = [
                    provider
                    for provider in list(tts_lister() or ())
                    if callable(getattr(provider, "get_audio", None))
                ]
                lister_succeeded = True
                live_ids = set()
                for provider in tts_items:
                    pid = _together_provider_id(provider)
                    if pid:
                        live_ids.add(pid)
                    else:
                        has_anonymous = True
                if any(pid in live_ids for pid in candidates):
                    return True
            except Exception as exc:
                logger.debug("[CompanionV2] 校验一起房间 TTS Provider 失败: id=%s error=%s",
                             provider_id[:160], exc)
            if len(candidates) > 1 or (lister_succeeded and not has_anonymous):
                return False
        if resolver is not None and len(candidates) == 1 and (not lister_succeeded or has_anonymous):
            try:
                provider = resolver(candidates[0])
            except Exception as exc:
                logger.debug("[CompanionV2] 校验一起房间 Provider 失败: id=%s error=%s",
                             candidates[0][:160], exc)
                provider = None
            if provider is not None and callable(getattr(provider, capability, None)):
                return True
        return False

    if resolver is not None:
        try:
            provider = resolver(provider_id)
        except Exception as exc:
            logger.debug("[CompanionV2] 校验一起房间 Provider 失败: id=%s error=%s",
                         provider_id[:160], exc)
            provider = None
        if provider is not None and callable(getattr(provider, capability, None)):
            return True
    return False


def together_room_execution(binding, service, *, context=None, provider_resolver=None):
    """Pin explicit room model choices while retaining the verified host defaults."""
    execution = dict(binding)
    for target, setting, capability in (
        ("model_provider_id", "chat_provider_id", "text_chat"),
        ("tts_provider_id", "tts_provider_id", "get_audio"),
    ):
        selected = str(getattr(service, setting, "") or "").strip()
        if not selected:
            continue
        fallback = str(execution.get(target) or "").strip()
        available = _together_provider_available(
            selected,
            capability=capability,
            context=context,
            service=service,
            provider_resolver=provider_resolver,
        )
        if available is False:
            if target == "model_provider_id" and not fallback:
                logger.warning(
                    "[CompanionV2] 一起房间配置的 %s=%s 无效或未注册，且主配置 %s 为空，无法回退",
                    setting,
                    selected[:160],
                    target,
                )
                execution[target] = selected
            elif selected != fallback:
                logger.warning(
                    "[CompanionV2] 一起房间配置的 %s=%s 无效或未注册，已回退到主配置 %s=%s",
                    setting,
                    selected[:160],
                    target,
                    fallback[:160] or "<默认>",
                )
            else:
                logger.warning(
                    "[CompanionV2] 一起房间配置的 %s=%s 无效或未注册（与主配置 %s 相同）",
                    setting,
                    selected[:160],
                    target,
                )
            continue
        execution[target] = selected
    timeout = getattr(service, "tts_timeout_seconds", None)
    if type(timeout) is int and 15 <= timeout <= 180:
        execution["tts_timeout_seconds"] = timeout
    return execution


class NativeExtensionRegistry(AstrBotToolPort):
    """Discovery never mutates storage; execution borrows the original task fence."""

    def __init__(self, context, *, result_handlers: Mapping[str, Callable] | None = None, now=None,
                 together_execution=None, image_settings_path=None, bundled_extensions=(),
                 bundled_issues=(), managed_extensions=()):
        self.context = context
        self.now = now or (lambda: datetime.now(timezone.utc))
        self.together_execution = dict(together_execution or {})
        self._default_handlers = result_handlers is None
        if result_handlers is None:
            result_handlers = {action: lambda invocation, result: image_result_handler(
                invocation, result, observed_at=self.now()) for action in IMAGE_ACTIONS}
            # Read-only providers (Reality, Live) have no artifact to adopt, but their
            # results still carry domain obligations: no credential may reach a model,
            # and a live cursor must advance instead of replaying delivered events.
            reader = NativeReadConsumer(self)
            result_handlers.update({action: reader.adopt for action in READ_ACTIONS})
            camera_reader = RealityCameraConsumer(self)
            result_handlers[REALITY_CAMERA_ACTION] = camera_reader.adopt
        self.result_handlers = MappingProxyType(dict(result_handlers))
        self.application = self.runtime = self.role_guard = self.persona_guard = None
        self.content = None
        self.screen = None
        self.screen_observer = None
        self.camera = None
        self._entries, discovered_issues = discover(context, excluded_extensions=managed_extensions)
        self.managed_extensions = frozenset(managed_extensions)
        self._bundled_extensions = tuple(bundled_extensions)
        for lease in self._bundled_extensions:
            self._entries.update({item.host_tool_id: (item, lease) for item in lease.declarations()})
        self.issues = tuple((*discovered_issues, *bundled_issues))
        self._blocked_extension_ids = frozenset()
        self.image_settings_path = image_settings_path
        self.image_enabled = read_image_settings(image_settings_path)
        self._enforcing_image_settings = False
        self._closed = False
        self._start_task = None
        self._services_lock = asyncio.Lock()

    def begin_start(self):
        if not self._closed and (self._start_task is None or self._start_task.done()):
            self._start_task = asyncio.create_task(self.start(), name="companion-v2:native-services")

    def _lease(self, extension_id):
        return next((lease for lease in self._bundled_extensions
                     if lease.manifest.package.extension_id == extension_id), None)

    def current_package(self, extension_id):
        """Return the loaded package even when one of its actions is dormant.

        A native package can be present while an individual action is withheld
        by its own backend settings (for example Image before an endpoint is
        configured).  Lifecycle management operates on the package identity;
        invocation catalogues operate on action readiness.
        """
        lease = self._lease(extension_id)
        if (self._closed or lease is None
                or extension_id in self._blocked_extension_ids
                or not lease.current(self.context)):
            return None
        return lease.manifest.package

    def api(self, extension_id):
        for lease in self._bundled_extensions:
            if lease.manifest.package.extension_id == extension_id and lease.current(self.context):
                return getattr(lease.instance, "extension_api", None) or lease.api or lease.port
        return None

    def service(self, extension_id):
        for lease in self._bundled_extensions:
            if lease.manifest.package.extension_id == extension_id and lease.current(self.context):
                return lease.instance
        return None

    def active_service(self, extension_id):
        lease = self._lease(extension_id)
        if lease is not None and self._should_start(lease) and lease.state == "running":
            return self.service(extension_id)
        return None

    def status(self, extension_id):
        lease = self._lease(extension_id)
        return {"state": lease.state if lease is not None else "unavailable",
                "error_code": lease.error_code if lease is not None else "native_extension_unavailable"}

    def _should_start(self, lease):
        if (self._closed or self.runtime is None or getattr(self.application, "state", None) != "running"
                or lease.manifest.package.extension_id in self._blocked_extension_ids):
            return False
        result = CapabilityRepository(self.runtime).installation(extension_id=lease.manifest.package.extension_id)
        if not result.is_success:
            return False
        installation, package = result.unwrap(), lease.manifest.package
        return installation.desired_state is CapabilityDesiredState.ACTIVE and (
            installation.package_id, installation.package_version, installation.artifact_hash) == (
            package.package_id, package.package_version, package.artifact_hash)

    async def _replace_service(self, lease):
        if lease.factory is None:
            return lease
        # Stop before rebuilding to release ports, save domain state and ensure
        # an old provider can never adopt a replacement's result.
        lease.close()
        if lease._close_task is not None:
            await lease._close_task
        else:
            await lease.aclose()
        replacement = lease.factory()
        if replacement.manifest != lease.manifest:
            await replacement.aclose()
            raise TaskError("native_settings_catalog_changed", "the capability catalog changed; reload the V2 host")
        self._entries.update({entry.host_tool_id: (entry, replacement) for entry in replacement.declarations()})
        self._bundled_extensions = tuple(replacement if item is lease else item for item in self._bundled_extensions)
        return replacement

    async def reconcile_service(self, extension_id):
        async with self._services_lock:
            lease = self._lease(extension_id)
            if lease is None or self._closed:
                return
            if self._should_start(lease):
                if not lease.current(self.context) or lease.state == "failed":
                    lease = await self._replace_service(lease)
                lease.begin_start()
            elif lease.state != "inactive":
                await self._replace_service(lease)
            if extension_id == "companion.screen.native" and self.screen_observer is not None:
                current_lease = self._lease(extension_id)
                active = current_lease is not None and self._should_start(current_lease)
                self.screen_observer.invalidate(scrub=not active)

    async def configure_service(self, extension_id, updates, revision):
        async with self._services_lock:
            lease = self._lease(extension_id)
            if self._closed or lease is None or extension_id not in ("reality", "together", "live"):
                raise TaskError("native_settings_unavailable", "this extension has its own settings page")
            settings = lease.instance.config
            if revision != settings.revision():
                raise TaskError("native_settings_conflict", "extension settings changed; reload before saving")
            settings.update_fields(updates)
            applied = (extension_id == "reality" and self.active_service(extension_id) is lease.instance
                       and lease.instance.apply_perception_settings(updates))
            if not applied:
                replacement = await self._replace_service(lease)
                if self._should_start(replacement):
                    replacement.begin_start()
            return {"extension_id": extension_id, "settings": settings.public(), "schema": settings.schema,
                    "revision": settings.revision(), "runtime": self.status(extension_id), "saved": True}

    async def start(self):
        for lease in self._bundled_extensions:
            if self._closed:
                break
            self._ensure_installation(lease)
            if self._should_start(lease):
                lease.begin_start()
        if not self._closed and self.screen_observer is not None:
            self.screen_observer.start()
        # 目录/准入排查用：一次打印自带的模块、声明数量与状态。
        summary = []
        for lease in self._bundled_extensions:
            extension_id = lease.manifest.package.extension_id
            declared = sum(1 for declaration in lease.declarations())
            summary.append(f"{extension_id}:{declared}:{lease.state}:"
                           f"{'blocked' if extension_id in self._blocked_extension_ids else 'ok'}")
        logger.info("[CompanionV2][native] bundled=%s issues=%s image_enabled=%s",
                    ",".join(summary), list(self.issues), self.image_enabled)

    # 只在插件自带的「生图」模块上自动补齐：它的接口配置已经存在，缺的只是装配记录。
    # 其他模块仍由用户显式装配，避免悄悄扩大能力授权。
    AUTO_INSTALL_EXTENSIONS = frozenset({"image"})

    def _ensure_installation(self, lease):
        """随插件一起发货的原生模块，配置好就应该能用。

        能力安装记录只由「装配」动作创建；如果用户只是在小屋里填好生图接口，
        安装记录一直缺着，模块永远不会启动，模型也就拿不到生图工具。这里对
        插件自带的生图模块做一次幂等补齐（已安装或未启用时什么都不做）。
        """
        extension_id = lease.manifest.package.extension_id
        if (self._closed or self.runtime is None or extension_id not in self.managed_extensions
                or extension_id not in self.AUTO_INSTALL_EXTENSIONS):
            return
        if extension_id == "image" and self.image_enabled is False:
            return
        repository = CapabilityRepository(self.runtime)
        installed = repository.installation(extension_id=extension_id)
        if installed.is_success:
            return
        if installed.failure is not None and installed.failure.code != "capability_not_installed":
            return
        package = lease.manifest.package
        observed_at = self.now()
        registered = repository.register_descriptor(package, registered_at=observed_at)
        if registered.failure is not None and registered.failure.code not in ("capability_descriptor_conflict",
                                                                             "capability_identity_conflict"):
            logging.getLogger(__name__).warning(
                "[CompanionV2] 原生模块装配登记失败 extension=%s code=%s",
                extension_id, registered.failure.code)
            return
        acquired = repository.acquire(extension_id=extension_id, package_id=package.package_id,
            package_version=package.package_version, expected_revision=0, observed_at=observed_at)
        if acquired.failure is not None:
            logging.getLogger(__name__).warning(
                "[CompanionV2] 原生模块自动装配失败 extension=%s code=%s",
                extension_id, acquired.failure.code)

    async def aclose(self):
        observer = self.screen_observer
        self.close()
        tasks = [lease._close_task for lease in self._bundled_extensions if lease._close_task is not None]
        tasks.extend(lease.aclose() for lease in self._bundled_extensions if lease._close_task is None)
        if observer is not None:
            tasks.append(observer.aclose())
        if self._start_task is not None:
            tasks.append(self._start_task)
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

    def declarations(self):
        return tuple(entry[0] for entry in self._entries.values()
                     if entry[0].descriptor.package.extension_id not in self._blocked_extension_ids) if not self._closed else ()

    def current_declaration(self, host_tool_id):
        if self.declaration_readiness(host_tool_id) != "ready":
            return None
        return self._entries[host_tool_id][0]

    def declaration_readiness(self, host_tool_id):
        """Explain whether a loaded declaration can currently be invoked."""
        entry = self._entries.get(host_tool_id)
        if (self._closed or entry is None
                or entry[0].descriptor.package.extension_id in self._blocked_extension_ids
                or not entry[1].current(self.context)):
            return "stale"
        if (self._enforcing_image_settings and entry[0].descriptor.tool.action in IMAGE_ACTIONS
                and not self.image_enabled[entry[0].descriptor.tool.action]):
            return "disabled"
        if self._enforcing_image_settings and entry[0].descriptor.tool.action in IMAGE_ACTIONS:
            action = entry[0].descriptor.tool.action
            backend = getattr(getattr(entry[1].port, "owner", None), "backend", None)
            operations = getattr(backend, "operations", None)
            if operations is not None and action.split(".", 1)[1] not in operations:
                return "unsupported"
        return "ready"

    def image_extension_api(self):
        "The management API pinned to a current V2-native Image declaration."
        if self._closed:
            return None
        for declaration, lease in self._entries.values():
            if declaration.descriptor.tool.action in IMAGE_ACTIONS and lease.current(self.context):
                return lease.api
        return None

    def set_image_enabled(self, settings):
        if self._closed or set(settings) != IMAGE_ACTIONS or any(type(value) is not bool for value in settings.values()):
            raise ValueError("image settings require both native actions")
        self.image_enabled = dict(settings)

    def attach(self, application):
        runtime = getattr(application, "runtime", None)
        if runtime is None or self._closed or (self.application is not None and self.application is not application):
            raise ValueError("native registry must attach to one V2 application")
        self.application, self.runtime = application, runtime
        if getattr(application, "daily_outfit", None) is not None:
            application.daily_outfit.port = self
        if getattr(application, "qzone_life_images", None) is not None:
            application.qzone_life_images.port = self
        if getattr(application, "work_covers", None) is not None:
            application.work_covers.port = self
        generated_images = getattr(getattr(application, "messages", None), "generated_images", None)
        if generated_images is not None:
            generated_images.read_qzone_life_image = self.read_qzone_life_image
            generated_images.read_qzone_life_image_prompt = self.read_qzone_life_image_prompt
        proactive_images = getattr(getattr(application, "proactive", None), "images", None)
        if proactive_images is not None:
            proactive_images.port = self
            proactive_images.read_proactive_image = self.read_proactive_image
        # The real V2 application always exposes ``tasks.identity``.  Keep
        # registry attachment tolerant of a lightweight host fixture (or a
        # partially constructed application) and defer the Screen consumer
        # until the authorization service is available.
        tasks = getattr(application, "tasks", None)
        if (self.screen is None and tasks is not None and getattr(tasks, "identity", None) is not None
                and any(entry[0].descriptor.tool.action == SCREEN_ACTION for entry in self._entries.values())):
            self.screen = ScreenAdopter(self, application)
        if (self.screen_observer is None
                and getattr(application, "configuration", None) is not None
                and self._lease("companion.screen.native") is not None):
            from .screen_observer import DesktopScreenObserver
            self.screen_observer = DesktopScreenObserver(self, application, now=self.now)
        if self.camera is None and any(entry[0].descriptor.tool.action == REALITY_CAMERA_ACTION
                                       for entry in self._entries.values()):
            self.camera = RealityCameraGuard(self, application)
        if (self.content is None and getattr(application, "messages", None) is not None
                and any(entry[0].descriptor.tool.action in CONTENT_ACTIONS for entry in self._entries.values())):
            self.content = ContentConsumer(self, application)
            from .scheduled_authoring import ScheduledAuthoring
            application.scheduled_authoring = ScheduledAuthoring(self.content)
        diagnostics = getattr(application, "diagnostics", None)
        if diagnostics is not None and callable(getattr(diagnostics, "register_capability_probe", None)):
            diagnostics.register_capability_probe("image", self._image_diagnostic_probe)
        return self

    def _image_diagnostic_probe(self, _context, _query):
        """Read-only local readiness report for companion_v2_diagnostics_inspect(extension_id='image')."""
        api = self.image_extension_api()
        reader = getattr(api, "output_configuration", None) if api is not None else None
        output_enabled = None
        active_backend = "unknown"
        enabled_endpoints = 0
        routes = {}
        nai_available = False
        if callable(reader):
            try:
                cfg_payload = reader()
                cfg = cfg_payload.get("settings") if isinstance(cfg_payload, dict) else {}
                nai = cfg_payload.get("nai") if isinstance(cfg_payload, dict) else {}
                if isinstance(cfg, dict):
                    output_enabled = bool(cfg.get("enabled"))
                    active_backend = str(cfg.get("backend") or "auto")
                    enabled_endpoints = sum(
                        1 for ep in (cfg.get("endpoints") or ())
                        if isinstance(ep, dict) and ep.get("enabled") and ep.get("base_url") and ep.get("model")
                    )
                    raw_routes = cfg.get("operation_routes")
                    if isinstance(raw_routes, dict):
                        routes = {
                            op: len(items) for op, items in raw_routes.items()
                            if isinstance(items, list)
                        }
                if isinstance(nai, dict):
                    nai_available = bool(nai.get("available"))
            except Exception:
                output_enabled = None
        declarations = [
            item for item in self.declarations()
            if item.descriptor.package.extension_id == "image"
            and item.descriptor.tool.action in IMAGE_ACTIONS
        ]
        external = getattr(self.application, "external", None) if self.application is not None else None
        providers = getattr(external, "providers", None) if external is not None else None
        declaration_readiness = {}
        registered_actions = []
        for item in declarations:
            action = item.descriptor.tool.action
            state = self.declaration_readiness(item.host_tool_id)
            declaration_readiness[action] = state
            provider = providers.get(action) if isinstance(providers, dict) else None
            if provider is not None and provider.descriptor == item.descriptor:
                registered_actions.append(action)
        ready_actions = sorted(action for action, state in declaration_readiness.items() if state == "ready")
        host_registered = bool(ready_actions and all(action in registered_actions for action in ready_actions))
        native_provider = api.companion_v2_native() if api is not None and callable(getattr(api, "companion_v2_native", None)) else None
        backend_obj = getattr(getattr(native_provider, "owner", None), "backend", None)
        operations = sorted(getattr(backend_obj, "operations", ()) or ())
        remediation = ""
        if output_enabled is False:
            status, code = "warn", "image_backend_disabled"
            remediation = "生图后端总开关未开启：请打开陪伴小屋「模型与连接 → 生图模型」，勾选「启用 V2 生图后端」并点击「保存模型配置」。"
        elif not operations and not ready_actions:
            status, code = "warn", "image_backend_unconfigured"
            remediation = "生图总开关已开启，但暂无可用模型：请在「模型与连接 → 生图模型」添加并启用在线模型，或配置本地 ComfyUI / SD WebUI / NAI 后保存。"
        elif not host_registered:
            status, code = "warn", "image_host_registration_missing"
            remediation = "生图后端已配置，但工具目录尚未接入当前 V2 执行器：请在「模型与连接 → 生图模型」点击「重连 V2 执行器」或重新保存一次配置。"
        else:
            status, code = "pass", "image_capability_ready"
            remediation = "生图后端与宿主工具目录均已就绪。"
        return {
            "status": status,
            "code": code,
            "details": {
                "runtime_ready": status == "pass",
                "output_enabled": output_enabled,
                "active_backend": active_backend,
                "enabled_endpoint_count": enabled_endpoints,
                "route_counts": routes,
                "nai_available": nai_available,
                "operations": operations,
                "declaration_readiness": declaration_readiness,
                "registered_actions": sorted(registered_actions),
                "host_registered": host_registered,
                "remediation": remediation,
            },
        }

    def bind_role_guard(self, guard, persona_guard=None):
        if (self._closed or not inspect.iscoroutinefunction(guard)
                or (persona_guard is not None and not inspect.iscoroutinefunction(persona_guard))):
            raise ValueError("native role attestation requires a cooperative host bridge")
        self.role_guard = guard
        self.persona_guard = persona_guard

    def register_catalog(self, *, observed_at):
        """Trusted management operation; declaration registration grants no use rights."""
        if self.runtime is None or self._closed:
            return Outcome.failed("native_registry_unattached", "attach the current registry to a V2 runtime first")
        try:
            repository = CapabilityRepository(self.runtime)
            blocked = {}
            with self.runtime.transaction():
                packages = {}
                for declaration in self.declarations():
                    package = declaration.descriptor.package
                    if package.extension_id in blocked:
                        continue
                    if self.current_declaration(declaration.host_tool_id) != declaration:
                        raise TaskError("native_provider_changed", "native declaration is no longer current")
                    if package.extension_id not in packages and package.package_id.startswith("astrbot_plugin_private_companion."):
                        from companion_v2.capabilities.native_catalog import register_native_replacement
                        predecessors = {"content": "astrbot_plugin_content_companion", "image": "astrbot_plugin_image_companion",
                            "reality": "astrbot_plugin_reality_companion", "together": "astrbot_plugin_together_companion",
                            "live": "astrbot_plugin_live_stream_companion",
                            "companion.screen.native": package.package_id}
                        previous = predecessors.get(package.extension_id)
                        if previous is not None:
                            # Bundled modules can already have a V2 owner without
                            # ever having installed the independent predecessor.
                            # Advance that pinned version too, retaining its state
                            # and existing grants rather than silently hiding it.
                            for predecessor in dict.fromkeys((previous, package.package_id)):
                                upgraded = register_native_replacement(self.runtime, package,
                                    previous_package_id=predecessor, observed_at=observed_at)
                                if not upgraded.is_success:
                                    blocked[package.extension_id] = (package.package_id, upgraded.failure.code)
                                    if upgraded.failure.code == "capability_descriptor_conflict":
                                        logger.warning(
                                            "[CompanionV2] 模块 %s（%s v%s）已被阻断：%s",
                                            package.extension_id, package.package_id,
                                            package.package_version, upgraded.failure.reason,
                                        )
                                    break
                            if package.extension_id in blocked:
                                continue
                    registered = repository.register_descriptor(package, registered_at=observed_at)
                    if registered.failure is not None and registered.failure.code in {
                            "capability_descriptor_conflict", "capability_identity_conflict"}:
                        # An optional provider cannot replace an immutable package
                        # identity or take the whole core offline.
                        # Retain its records and refuse every tool from this extension.
                        blocked[package.extension_id] = (
                            self._entries[declaration.host_tool_id][1].manifest.plugin_id,
                            registered.failure.code,
                        )
                        continue
                    packages[package.extension_id] = require(registered)
                if self.content is not None and "content" not in blocked and "content" not in self._blocked_extension_ids:
                    self.content.sources.synchronize()
            self._blocked_extension_ids = self._blocked_extension_ids | frozenset(blocked)
            self.issues = tuple(dict.fromkeys((*self.issues, *blocked.values())))
            self._enforcing_image_settings = True
            return Outcome.success(tuple(packages.values()))
        except TaskError as error:
            return Outcome.failed(error.code, str(error))
        except Exception as error:
            logging.getLogger(__name__).error("[Companion] 原生能力目录注册异常 error_type=%s\n%s",
                type(error).__name__, "".join(traceback.format_tb(error.__traceback__)))
            return Outcome.failed("native_catalog_registration_failed", "native catalog registration failed")

    def _guard(self, host_tool_id, invocation):
        if self.current_declaration(host_tool_id) is None:
            raise TaskError("native_provider_changed", "the pinned native provider is no longer loaded")
        lease = self._entries[host_tool_id][1]
        if callable(getattr(lease, 'factory', None)) and lease.state != 'running':
            raise TaskError('native_service_not_running', '此 V2 模块尚未启动完成，请稍后再调用该功能')
        if self.now() >= invocation.deadline_at:
            raise TaskError("native_deadline_expired", "the original native request has expired")
        if self.application is not None:
            self.application.require_running()
            if self.application.external is None or self.application.external.providers.get(
                    invocation.descriptor.tool.action) is None:
                raise TaskError("native_executor_unavailable", "this application did not assemble the native executor")
            self.application.external._admit(invocation.descriptor, invocation.context, self.now())
        if not callable(invocation.before_dispatch) or inspect.iscoroutinefunction(invocation.before_dispatch):
            raise TaskError("native_guard_missing", "native execution requires the original synchronous task fence")
        result = invocation.before_dispatch()
        if inspect.isawaitable(result):
            if inspect.iscoroutine(result):
                result.close()
            raise TaskError("native_guard_invalid", "native execution cannot defer authorization")

    async def _role(self, host_tool_id, invocation):
        self._guard(host_tool_id, invocation)
        if self.role_guard is not None:
            await self.role_guard(invocation.context.scope, invocation.context.role_binding)
            self._guard(host_tool_id, invocation)

    def outfit_image_route(self, context, identity=None):
        return self.role_image_route(context, identity)

    def image_prompt_backend_info(self, context=None, *, operation="generate", preferred_route=None):
        """Read-only summary of whether the active image route is tag-based or natural-language."""
        from companion_v2.references.prompt_authoring import (
            _profile_from_backend_object,
            _profile_from_output_configuration,
        )

        cleaned_route = preferred_route.strip() if isinstance(preferred_route, str) and preferred_route.strip() else None
        api = self.image_extension_api()
        if api is not None and callable(getattr(api, "output_configuration", None)):
            try:
                from companion_v2.conversation.media.output_settings import effective_settings
                preferences = effective_settings(self.runtime, context) if context is not None and self.runtime else {}
            except Exception:
                preferences = {}
            try:
                profile = _profile_from_output_configuration(
                    api.output_configuration(),
                    operation=operation,
                    preferred_route=cleaned_route,
                    comfy_fallback="natural" if preferences.get("prompt_format") == "natural" else "tag",
                )
                if profile is not None:
                    return {
                        "mode": profile.mode,
                        "backend": profile.backend,
                        "prompt_format": profile.prompt_format,
                        "tag_based": profile.is_tag_based,
                    }
            except Exception:
                pass
        for declaration, lease in self._entries.values():
            if declaration.descriptor.tool.action not in {"image.generate", "image.edit"}:
                continue
            backend = getattr(getattr(lease.port, "owner", None), "backend", None)
            profile = _profile_from_backend_object(
                backend,
                operation=operation,
                preferred_route=cleaned_route,
            )
            if profile is not None:
                return {
                    "mode": profile.mode,
                    "backend": profile.backend,
                    "prompt_format": profile.prompt_format,
                    "tag_based": profile.is_tag_based,
                }
        return {"mode": "natural", "backend": "unknown", "prompt_format": "", "tag_based": False}

    def read_qzone_life_image(self, spec, operation_id, receipt_ref, *, load_content=True):
        from companion_v2.qzone.life_images import CALL_ID

        return self._read_background_image(spec, operation_id, receipt_ref, CALL_ID, load_content=load_content)

    def read_work_cover_image(self, spec, operation_id, receipt_ref):
        from companion_v2.conversation.content.cover_generator import CALL_ID, KIND

        if spec.kind != KIND:
            raise TaskError("work_cover_invalid", "the task is not a work cover request")
        return self._read_background_image(spec, operation_id, receipt_ref, CALL_ID)

    def read_proactive_image(self, spec, operation_id, receipt_ref, *, contact_id=None, load_content=True):
        from companion_v2.proactive.generated_images import CALL_ID
        from companion_v2.proactive.persona_judge import KIND as JUDGE_KIND
        from companion_v2.proactive.service import CONTACT_KIND

        if spec.kind == CONTACT_KIND:
            invocation_id = "contact-" + digest(spec.task_id)
        elif spec.kind == JUDGE_KIND:
            invocation_id = getattr(spec, "idempotency_key", None)
            if not isinstance(invocation_id, str) or not invocation_id.strip():
                raise TaskError("proactive_image_invalid", "proactive judge task lacks idempotency key")
        else:
            raise TaskError("proactive_image_invalid", "the task is not a proactive image request")
        if contact_id is not None and contact_id != invocation_id:
            raise TaskError("proactive_image_invalid", "proactive contact binding mismatch")
        return self._read_background_image(spec, operation_id, receipt_ref, CALL_ID,
                                           invocation_id=invocation_id, load_content=load_content)

    def _read_background_image(self, spec, operation_id, receipt_ref, call_id, *, load_content=True, invocation_id=None):
        for declaration, lease in self._entries.values():
            if declaration.descriptor.tool.action not in {"image.generate", "image.edit"}:
                continue
            read = getattr(lease.port, "read_background_original", None)
            if callable(read):
                return read(json.loads(encode(spec.context)), origin_key=spec.context.key,
                            task_id=spec.task_id, invocation_id=spec.request_ref if invocation_id is None else invocation_id,
                            call_id=call_id, operation_id=operation_id, receipt_ref=receipt_ref, load_content=load_content)
        return None

    @staticmethod
    def _extract_background_prompt(operation) -> str:
        """Read the original generation prompt from a settled background image operation."""
        request = operation.get("request") if isinstance(operation, dict) else None
        if isinstance(request, dict):
            envelope = request.get("envelope")
            if isinstance(envelope, dict):
                arguments = envelope.get("arguments")
                if isinstance(arguments, dict) and isinstance(arguments.get("prompt"), str):
                    prompt = arguments["prompt"].strip()
                    if prompt:
                        return prompt
            if isinstance(request.get("prompt"), str) and request["prompt"].strip():
                return request["prompt"].strip()
        receipt = operation.get("receipt") if isinstance(operation, dict) else None
        backend = receipt.get("backend") if isinstance(receipt, dict) else None
        gen_prompt = backend.get("generation_prompt") if isinstance(backend, dict) else None
        if isinstance(gen_prompt, dict) and isinstance(gen_prompt.get("positive"), str):
            return gen_prompt["positive"].strip()
        return ""

    def read_qzone_life_image_prompt(self, spec, operation_id, receipt_ref) -> str:
        from companion_v2.qzone.life_images import CALL_ID

        context_doc = json.loads(encode(spec.context))
        for declaration, lease in self._entries.values():
            if declaration.descriptor.tool.action not in {"image.generate", "image.edit"}:
                continue
            read = getattr(lease.port, "read_background_prompt", None)
            if callable(read):
                try:
                    value = read(context_doc, origin_key=spec.context.key,
                                 task_id=spec.task_id, invocation_id=spec.request_ref, call_id=CALL_ID,
                                 operation_id=operation_id, receipt_ref=receipt_ref)
                    if isinstance(value, str) and value.strip():
                        return value
                except (NativeImageError, sqlite3.Error, OSError, ValueError, TypeError, KeyError, IndexError):
                    continue
            read_op = getattr(lease.port, "_read_background_operation", None)
            if callable(read_op):
                try:
                    operation, _artifact = read_op(
                        context_doc, origin_key=spec.context.key,
                        task_id=spec.task_id, invocation_id=spec.request_ref, call_id=CALL_ID,
                        operation_id=operation_id, receipt_ref=receipt_ref)
                    value = self._extract_background_prompt(operation)
                    if value:
                        return value
                except (NativeImageError, sqlite3.Error, OSError, ValueError, TypeError, KeyError, IndexError):
                    continue
        return ""

    def role_image_route(self, context, identity=None):
        external = self.application.external if self.application else None
        if external is None:
            return None
        actions = ("image.edit", "image.generate") if identity else ("image.generate",)
        for action in actions:
            for declaration in self.declarations():
                if declaration.descriptor.tool.action != action or not self.current_declaration(declaration.host_tool_id):
                    continue
                lease = self._entries[declaration.host_tool_id][1]
                if callable(getattr(lease, "factory", None)) and lease.state != "running":
                    continue
                if external.is_invokable(action, context, self.now()):
                    return declaration
        return None

    async def outfit_persona(self, context):
        if self.persona_guard is None:
            return ""
        persona = await self.persona_guard(context.scope, context.role_binding)
        return persona["prompt"]

    @staticmethod
    def _normalize_extra_references(extra_references, *, identity=None):
        if not extra_references:
            return ()
        seen = {identity} if isinstance(identity, str) and identity else set()
        max_extra = MAX_REFERENCE_IMAGES - (1 if seen else 0)
        normalized = []
        for entry in extra_references:
            if isinstance(entry, str):
                asset_id, role = entry, "outfit"
            elif isinstance(entry, (tuple, list)) and len(entry) == 2:
                asset_id, role = entry
            else:
                continue
            if (not isinstance(asset_id, str) or not asset_id.strip()
                    or not isinstance(role, str) or role not in EDIT_REFERENCE_ROLES):
                continue
            clean_id = asset_id.strip()
            if clean_id in seen:
                continue
            seen.add(clean_id)
            normalized.append((clean_id, role))
            if len(normalized) >= max_extra:
                break
        return tuple(normalized)

    async def generate_outfit_image(self, run, prompt, identity, *, outfit_references=()):
        extra = (
            ((outfit_references, "outfit"),)
            if isinstance(outfit_references, str)
            else tuple((asset_id, "outfit") for asset_id in (outfit_references or ()))
        )
        return await self.generate_role_image(
            run, prompt, identity,
            invocation_id=run.task.spec.request_ref,
            call_id=DAILY_OUTFIT_CALL_ID,
            extra_references=extra,
        )

    def outfit_generation_prompt(self, spec, result, content_hash):
        context = spec.context
        document = json.loads(encode(context))
        for declaration, lease in self._entries.values():
            if declaration.descriptor.tool.action not in {"image.generate", "image.edit"}:
                continue
            read = getattr(lease.port, "read_outfit_prompt", None)
            if callable(read):
                try:
                    return read(document, origin_key=context.key, task_id=spec.task_id,
                                invocation_id=spec.request_ref, operation_id=result.operation_id,
                                receipt_ref=result.receipt_ref, content_hash=content_hash)
                except (NativeImageError, sqlite3.Error, OSError, ValueError, TypeError, KeyError, IndexError):
                    continue
        return None

    async def generate_role_image(self, run, prompt, identity, *, invocation_id, call_id,
                                  on_dispatch=None, subject_mode=None, extra_references=(),
                                  preferred_route=None, message_body=""):
        context = run.task.spec.context
        normalized_extra = self._normalize_extra_references(extra_references, identity=identity)
        route_anchor = identity or (normalized_extra[0][0] if normalized_extra else None)
        declaration = self.role_image_route(context, route_anchor)
        if declaration is None:
            code = "daily_outfit_image_unavailable" if call_id == DAILY_OUTFIT_CALL_ID else "proactive_image_route_unavailable"
            raise TaskError(code, "the role has no active Image route")
        arguments = {"prompt": prompt}
        if preferred_route is not None and preferred_route != "":
            try:
                cleaned_route = normalize_preferred_route(preferred_route)
            except NativeImageError as exc:
                logger.debug(
                    "[CompanionV2] 忽略无效的指定生图路线并回退全局队列 preferred_route=%r reason=%s",
                    preferred_route,
                    exc,
                )
                cleaned_route = ""
            if cleaned_route:
                arguments["preferred_route"] = cleaned_route
        effective_subject_mode = subject_mode
        if (effective_subject_mode is None and not identity and normalized_extra
                and call_id == DAILY_OUTFIT_CALL_ID):
            effective_subject_mode = "character"
        if isinstance(effective_subject_mode, str) and effective_subject_mode in ("character", "scene_only", "edit_preserve"):
            arguments["subject_mode"] = effective_subject_mode
        if declaration.descriptor.tool.action == "image.edit":
            reference_ids = []
            reference_roles = []
            if identity:
                reference_ids.append(identity)
                reference_roles.append("identity")
            for asset_id, role in normalized_extra:
                reference_ids.append(asset_id)
                reference_roles.append(role)
            if reference_ids:
                arguments.update(
                    reference_ids=reference_ids,
                    reference_indices=[],
                    reference_roles=reference_roles,
                )
        if on_dispatch is None:
            run.begin_effect()
        invocation = ExternalToolInvocation(invocation_id, run.task.task_id, call_id,
            context, declaration.descriptor, encode_prompt(arguments), run.task.spec.deadline_at, run.validate, run)
        if message_body:
            from .image_enrichment import image_enrichment_context
            with image_enrichment_context({"message_body": message_body}, context):
                return await self.invoke(declaration.host_tool_id, invocation, role_references_only=True,
                                         on_dispatch=on_dispatch)
        return await self.invoke(declaration.host_tool_id, invocation, role_references_only=True,
                                 on_dispatch=on_dispatch)

    async def invoke(self, host_tool_id, invocation, *, role_references_only=False, on_dispatch=None):
        entry = self._entries.get(host_tool_id)
        if entry is None or entry[0].descriptor != invocation.descriptor:
            raise TaskError("native_provider_changed", "the original native declaration is unavailable")
        port = entry[1].port

        def guard():
            if self._entries.get(host_tool_id) is not entry:
                raise TaskError("native_provider_changed", "the original native service was restarted")
            self._guard(host_tool_id, invocation)

        await self._role(host_tool_id, invocation)
        guard()
        action = invocation.descriptor.tool.action
        reference_lease = None
        if action == "image.mask_edit" or (action == "image.edit"
                and json.loads(invocation.arguments_json).get("artifact_id", "") == ""):
            try:
                reference_lease = ImageReferenceLease(self, invocation, role_references_only=role_references_only)
                if (json.loads(invocation.arguments_json).get("use_identity_reference") is False
                        and "identity" in reference_lease.selected_roles()):
                    return self._preflight_failure(invocation, "image_identity_reference_conflict")
            except TaskError as error:
                if error.code in _IMAGE_PREFLIGHT_LEASE_CODES:
                    return self._preflight_failure(invocation, error.code)
                raise
        screen_check = self.screen.preflight(invocation) if self.screen is not None and invocation.descriptor.tool.action == SCREEN_ACTION else None
        camera_check = None
        if self.camera is not None and action == REALITY_CAMERA_ACTION:
            try:
                camera_check = self.camera.preflight(invocation)
            except TaskError as error:
                # This host denial happens before port.execute can capture a
                # frame. Keep its own receipt instead of poisoning later valid
                # camera requests with an unknown device effect.
                return self._preflight_failure(invocation, error.code, prefix="astrbot.camera-preflight.")
        request = invocation_request(invocation)
        if action in IMAGE_ACTIONS and self.runtime is not None:
            from companion_v2.conversation.media.output_settings import (
                apply_nai_prompts,
                apply_prompts,
                effective_settings,
                resolve_image_subject_intent,
            )
            preferences = effective_settings(self.runtime, invocation.context)
            effective_roles = ()
            if reference_lease is not None:
                effective_roles = reference_lease.selected_roles()
            elif action == "image.edit" and str(request["arguments"].get("artifact_id") or "").strip():
                effective_roles = ("edit_source",)
            intent = resolve_image_subject_intent(
                request["arguments"], action, preferences, reference_roles=effective_roles,
            )
            image_arguments = request["arguments"]
            if (action == "image.edit" and "outfit" in effective_roles
                    and any(parse_daily_outfit_image_id(value) for value in image_arguments.get("reference_ids", ()))):
                image_arguments = {**image_arguments, "prompt": image_arguments["prompt"] + (
                    "\nUse today's outfit reference to preserve the character's clothing, colors, layers and accessories, "
                    "following any requested wardrobe changes. Follow the requested framing, pose and setting.")}
            from .image_enrichment import fixed_prompt_is_guided
            guided = fixed_prompt_is_guided(invocation.context, action)
            prompts = apply_prompts(
                image_arguments, action, preferences, reference_roles=effective_roles, fixed_prompt_guided=guided,
            )
            request["image_prompt"] = {"positive": prompts["prompt"], "negative": prompts["negative_prompt"]}
            request["nai_prompt"] = apply_nai_prompts(
                image_arguments, action, preferences,
                reference_roles=effective_roles, fixed_prompt_guided=guided,
            )
            request["image_intent"] = {
                "subject_mode": intent["subject_mode"],
                "preserve_source_style": intent["preserve_source_style"],
                "allow_fallback_references": intent["allow_fallback_references"],
            }
            request["image_prompt_sources"] = {
                "style_prompt": str(preferences.get("style_prompt") or ""),
                "text2img_fixed_prompt": str(preferences.get("text2img_fixed_prompt") or ""),
                "selfie_fixed_prompt": str(preferences.get("selfie_fixed_prompt") or ""),
                "edit_fixed_prompt": str(preferences.get("edit_fixed_prompt") or ""),
                "prompt_format": str(preferences.get("prompt_format") or ""),
                "subject_mode": intent["subject_mode"],
                "inject_fixed_prompt": bool(intent["inject_fixed_prompt"]),
            }
            from .image_enrichment import enrich_image_prompts
            await enrich_image_prompts(self, invocation, request, reference_lease, guard=guard)
        if invocation.descriptor.tool.action == TOGETHER_CREATE_ACTION:
            if self.persona_guard is None:
                raise TaskError("native_persona_guard_missing", "room creation requires a verified host persona")
            request["host_persona"] = await self.persona_guard(
                invocation.context.scope, invocation.context.role_binding)
            live_execution = together_context_execution(
                self.together_execution, self.application, invocation.context, now=self.now())
            request["host_execution"] = together_room_execution(
                live_execution, entry[1].instance, context=self.context)
            guard()
        if self.content is not None and invocation.descriptor.tool.action in CONTENT_ACTIONS:
            self.content.sources.synchronize()
        # Providers receive a copy; mutation cannot alter receipt validation.
        # The synchronous closure expires with this single awaited provider call.
        async def call(method, document, *, image_references=None):
            if not inspect.iscoroutinefunction(method):
                raise TaskError("native_port_invalid", "native I/O must be cooperative asynchronous code")
            active, guarded = True, False

            def before_dispatch():
                nonlocal guarded
                if not active:
                    raise TaskError("native_guard_expired", "the original native dispatch boundary has closed")
                guard()
                if screen_check is not None:
                    self.screen.recheck(invocation, *screen_check)
                if camera_check is not None:
                    self.camera.recheck(invocation, camera_check)
                if image_references is not None:
                    image_references.recheck()
                if not guarded and on_dispatch is not None:
                    on_dispatch()
                guarded = True

            guard()
            try:
                binding = (self.content.bind(invocation, document, before_dispatch)
                    if self.content is not None and invocation.descriptor.tool.action in CONTENT_ACTIONS else nullcontext())
                with binding:
                    kwargs = {"before_dispatch": before_dispatch}
                    image_session = None
                    if (action in IMAGE_ACTIONS and self.application is not None
                            and "model_call" in inspect.signature(method).parameters):
                        image_session = self.application.gateway.image_session(invocation.task_run, invocation)
                        kwargs["model_call"] = image_session.execute
                    if image_references is not None:
                        parameters = inspect.signature(method).parameters
                        if {"host_references", "fetch_reference"}.issubset(parameters):
                            async def fetch_reference(handle, content_hash, *, role):
                                before_dispatch()
                                return image_references.fetch(handle, content_hash, role=role)
                            kwargs.update(host_references=image_references.offers, fetch_reference=fetch_reference)
                        elif invocation.descriptor.tool.action == "image.mask_edit":
                            raise TaskError("native_reference_reader_unavailable", "the image provider does not accept host image references")
                    try:
                        result = await method(json_document(document), **kwargs)
                    finally:
                        if image_session is not None:
                            image_session.close()
                return result, guarded
            finally:
                active = False

        try:
            raw, guarded = await call(port.execute, request, image_references=reference_lease)
        except NativeImageError as error:
            if not error.unconfirmed and error.code != "image_authority_revoked":
                return self._preflight_failure(invocation, error.code)
            raise
        # A receipt already returned by the provider is a fact about the original
        # operation. Later loss of access revokes materials, not that fact.
        native = parse_result(raw, request=request, side_effect=invocation.descriptor.side_effect)
        if native.state != "succeeded":
            return self._source_response(invocation, native,
                                         error_code=self._native_error_code(port, request, native),
                                         error_detail=self._native_error_detail(port, request, native))
        try:
            if not guarded:
                raise TaskError("native_guard_unused", "the native provider omitted its dispatch check")
            await self._role(host_tool_id, invocation)
            if reference_lease is not None:
                reference_lease.recheck()
            artifacts = []
            for metadata in native.artifacts:
                artifact_request = {**request, "operation_id": metadata.operation_id,
                                    "artifact_id": metadata.artifact_id, "content_hash": metadata.content_hash}
                content, guarded = await call(getattr(port, "read_artifact", None), artifact_request)
                if not guarded:
                    raise TaskError("native_guard_unused", "the native provider omitted its dispatch check")
                await self._role(host_tool_id, invocation)
                try:
                    artifacts.append(metadata.with_content(content))
                except ValueError as error:
                    raise TaskError("native_artifact_changed", "native bytes differ from the immutable artifact receipt") from error
            adopted = replace(native, artifacts=tuple(artifacts))
            guard()
            handler = self.result_handlers.get(invocation.descriptor.tool.action)
            if self._default_handlers and action in IMAGE_ACTIONS:
                handler = lambda original, received: image_result_handler(
                    original, received, observed_at=self.now(),
                    input_references=() if reference_lease is None else reference_lease.used_references)
            if self._default_handlers and self.content is not None and invocation.descriptor.tool.action in CONTENT_ACTIONS:
                handler = self.content.adopt
            if self._default_handlers and screen_check is not None:
                handler = lambda original, received: self.screen.adopt(original, received, *screen_check)
            # Keep Screen publication and the final host fence in one commit.
            # A failed fence must not leave a governed capture behind.
            adoption = self.runtime.transaction() if screen_check is not None else nullcontext()
            with adoption:
                if handler is None:
                    if artifacts:
                        raise TaskError("native_artifact_unadopted", "native artifacts require an explicit domain adopter")
                    result = self._source_response(invocation, adopted)
                else:
                    result = handler(invocation, adopted)
                    if inspect.isawaitable(result):
                        if inspect.iscoroutine(result):
                            result.close()
                        raise TaskError("native_handler_invalid", "native adoption must be synchronous")
                self._validate_response(invocation, adopted, result)
                guard()
                if camera_check is not None:
                    self.camera.recheck(invocation, camera_check)
            return result
        except (Exception, asyncio.CancelledError) as error:
            code = (error.code if isinstance(error, TaskError) else "native_adoption_cancelled"
                    if isinstance(error, asyncio.CancelledError) else "native_adoption_unavailable")
            return self._source_response(invocation, native, unavailable_code=code)

    @staticmethod
    def _validate_response(invocation, native, result):
        if not isinstance(result, ExternalToolResponse) or (
                result.invocation_id, result.origin_key, result.arguments_hash, result.binding,
                result.state, result.effect, result.operation_id, result.receipt_ref) != (
                invocation.invocation_id, invocation.context.key, invocation.arguments_hash, invocation.descriptor.binding,
                native.state, native.effect, native.operation_id, native.receipt_ref):
            raise TaskError("native_handler_invalid", "adoption must preserve the original native receipt")
        if native.state == "succeeded":
            source = result.source
            if (source.reference.scope != invocation.context.scope or source.audience != invocation.context.audience
                    or source.reference.owner != invocation.descriptor.source_owner
                    or source.content_hash != digest(source.payload)
                    or json.loads(source.payload).get("native") != native.metadata(invocation.descriptor.binding)):
                raise TaskError("native_handler_invalid", "adoption must preserve native metadata and exact audience")

    def _preflight_failure(self, invocation, code, *, prefix="astrbot.native-preflight."):
        normalized = _normalize_error_code(code, "failed")
        receipt_ref = prefix + invocation.invocation_id
        if self.runtime is not None:
            document = {"invocation_id": invocation.invocation_id, "origin_key": invocation.context.key,
                "arguments_hash": invocation.arguments_hash, "binding": invocation.descriptor.binding,
                "state": "failed", "effect": "not_committed", "code": normalized,
                "observed_at": self.now()}
            with self.runtime.transaction() as connection:
                connection.execute("INSERT OR IGNORE INTO runtime_metadata (key,value) VALUES (?,?)",
                                   (receipt_ref, encode(document)))
        return ExternalToolResponse(invocation.invocation_id, invocation.context.key,
            invocation.arguments_hash, invocation.descriptor.binding, "failed", "not_committed",
            receipt_ref=receipt_ref, error_code=normalized)

    @staticmethod
    def _native_error_code(port, request, native):
        code = None
        reader = getattr(port, "operation_error_code", None)
        if callable(reader) and native.operation_id:
            try:
                code = reader(request, native.operation_id)
            except Exception:
                code = None
        return _normalize_error_code(code, native.state)

    @staticmethod
    def _native_error_detail(port, request, native):
        if native.state != "failed" or not native.operation_id:
            return None
        reader = getattr(port, "operation_error_detail", None)
        if not callable(reader):
            return None
        try:
            detail = reader(request, native.operation_id)
        except Exception:
            return None
        if not isinstance(detail, str) or not detail.strip():
            return None
        from companion_v2.conversation.tool_failures import sanitize_upstream_detail
        cleaned = sanitize_upstream_detail(detail)
        return cleaned or None

    def _source_response(self, invocation, native, *, unavailable_code=None, error_code=None, error_detail=None):
        source = None
        if native.state == "succeeded":
            metadata = {"native": native.metadata(invocation.descriptor.binding)}
            if unavailable_code:
                metadata["adoption"] = {"state": "unavailable", "code": unavailable_code}
            payload = encode(metadata)
            reference = SourceRef("native:" + invocation.invocation_id, invocation.descriptor.source_owner,
                invocation.context.scope, VersionRef(invocation.invocation_id, 1), self.now())
            source = SourceRecord(reference, invocation.context.audience, digest(payload), payload,
                                  GovernanceState.REVOKED if unavailable_code else GovernanceState.ACTIVE)
        resolved_error = (_normalize_error_code(error_code, native.state) if native.state != "succeeded"
                          else unavailable_code if unavailable_code == "host_image_limit" else None)
        resolved_detail = None
        if native.state == "failed" and isinstance(error_detail, str) and error_detail.strip():
            from companion_v2.conversation.tool_failures import sanitize_upstream_detail
            resolved_detail = sanitize_upstream_detail(error_detail) or None
        return ExternalToolResponse(invocation.invocation_id, invocation.context.key, invocation.arguments_hash,
            invocation.descriptor.binding, native.state, native.effect, source=source,
            operation_id=native.operation_id, receipt_ref=native.receipt_ref, error_code=resolved_error,
            error_detail=resolved_detail)

    def executor(self, runtime):
        return map_tools(runtime, self) if self.declarations() else None

    def close(self):
        if self._start_task is not None and not self._start_task.done():
            self._start_task.cancel()
        if self.screen_observer is not None:
            self.screen_observer.close()
        if self.content is not None:
            self.content.close()
        for lease in self._bundled_extensions:
            try:
                lease.close()
            except Exception:
                pass
        self._closed = True
        self.application = self.runtime = self.role_guard = self.persona_guard = self.screen = self.screen_observer = None


__all__ = ["NativeExtensionRegistry"]
