"""Discover optional providers without importing plugins or reading their stores.

The only invoked contract is companion_v2_status (metadata only). A readable
provider status and its own execution readiness are deliberately separate.
"""

from __future__ import annotations

import inspect
from pathlib import Path
from typing import Any

from companion_v2.product import CORE_COMPONENTS, PRODUCT_DISPLAY_NAME, PRODUCT_ID, PRODUCT_VERSION
from companion_v2.capabilities.models import CapabilityDesiredState
from companion_v2.capabilities.repositories import CapabilityRepository
from companion_v2.configuration.models import ConfigLayer, ConfigTarget
from companion_v2.adapters.astrbot.memory_providers import (
    PROVIDER_API_VERSION, shared_memory_provider_registry)
from companion_v2.diagnostics.extension_readonly import (
    READONLY_CONTEXT_API_VERSION,
    read_proactive_contact_status,
    read_role_context_snapshot,
    unavailable_proactive_contact_status,
)
from companion_v2.diagnostics.readonly_status import read_p6_readonly_status
from .content_access import CONTENT_EXTENSION, content_authorization_status
from .memory_page_api import MemoryPageAPI
from .integration_catalog import BUNDLED_EXTENSIONS, EXTERNAL_PROVIDERS
from .turn_semantics_bus import TurnSemanticsBus, get_turn_semantics, turn_semantics_bus_for

# Deprecated import surface for older host tests/extensions. It contains only
# genuine external providers; bundled modules are never placed here.
OPTIONAL_PROVIDERS = EXTERNAL_PROVIDERS


STATUS_SCHEMA = "companion.provider-status.v1"


class IntegrationRegistry:
    def __init__(self, context: Any):
        self.context = context

    def snapshot(self, *, host_status=None, application=None, native_extensions=None,
                 terminated=False, native_issues=()):
        discovery = "available"
        try:
            stars = self.context.get_all_stars()
        except Exception:
            stars, discovery = (), "unavailable"
        installed = {}
        for star in stars:
            # Match exact directory metadata, never a display-name substring.
            identifier = getattr(star, "root_dir_name", None) or getattr(star, "name", None)
            installed.setdefault(identifier, []).append(star)
        extensions = [self._bundled_extension(spec, application, native_extensions, terminated)
                      for spec in BUNDLED_EXTENSIONS]
        providers = [self._provider(spec, installed.get(spec["plugin_id"], []), discovery, terminated)
                     for spec in OPTIONAL_PROVIDERS]
        conflicts = {plugin_id for plugin_id, code in native_issues if code == "capability_descriptor_conflict"}
        for item in (*extensions, *providers):
            identity = {item.get("plugin_id"), item.get("package_id"), item.get("extension_id")}
            if conflicts.intersection(value for value in identity if value):
                item.update(integration_state="degraded", execution_issue="capability_descriptor_conflict",
                    reason="能力声明或模块代码校验哈希与同版本已登记记录冲突，当前不能在对话中调用。"
                           "若刚本地修改或热修了模块文件，请递增插件版本号或更新完整安装包后重载并重新启用。")
        host = dict(host_status or {})
        core = [{**item, "routes": list(item["routes"]), "owner": "companion_v2",
                 "implementation": "included", "runtime_state": getattr(application, "state", "unloaded")}
                for item in CORE_COMPONENTS]
        return {
            "product": {"id": PRODUCT_ID, "display_name": PRODUCT_DISPLAY_NAME, "version": PRODUCT_VERSION,
                        "release_channel": "integrated", "direct_replacement": False,
                        "data_policy": "V2 独立运行库；旧版资料尚未迁移。"},
            "host": host, "core": core, "extensions": extensions, "providers": providers,
            "discovery": discovery,
            "summary": {"core_count": len(core), "extension_count": len(extensions),
                        "provider_count": len(providers),
                        "connected_count": sum(p["status_connected"] for p in providers),
                        "extension_ready_count": sum(p["runtime_ready"] is True for p in extensions),
                        "installed_count": sum(p["installed"] for p in providers),
                        "missing_count": sum(p["integration_state"] == "missing" for p in providers),
                        "unassembled_extension_count": sum(
                            p["integration_state"] == "unassembled" for p in extensions)},
        }

    @staticmethod
    def _bundled_extension(spec, application, native_extensions, terminated):
        item = {**spec, "kind": "native_extension", "owner": "companion_v2",
                "host_plugin_id": "astrbot_plugin_private_companion", "assembled": False,
                "version": PRODUCT_VERSION, "status_connected": True, "enabled": False,
                "runtime_ready": False, "integration_state": "unassembled",
                "reason": "V2 本体拓展尚未装配", "pages": [], "update_available": False,
                "package_id": None, "installed_package_version": None}
        if terminated:
            item.update(integration_state="stopped", reason="V2 宿主已停止")
            return item
        extension_id = spec["extension_id"]
        # Lifecycle metadata is package-scoped.  A package may be loaded while
        # one or more of its actions are dormant (Image has no current action
        # before an output endpoint is configured), so action-level catalog
        # readiness must not make the package look missing.
        declarations = [entry[0] for entry in getattr(native_extensions, "_entries", {}).values()
                        if entry[0].descriptor.package.extension_id == extension_id]
        package = (native_extensions.current_package(extension_id)
                   if native_extensions is not None and callable(getattr(native_extensions, "current_package", None))
                   else None)
        current = package is not None
        runtime_status = native_extensions.status(extension_id) if native_extensions is not None else {"state": "unavailable"}
        item["runtime"] = runtime_status
        item["runtime_ready"] = current and runtime_status["state"] == "running"
        if package is not None:
            item["package_id"] = package.package_id
            item["version"] = package.package_version
        if not current:
            item.update(integration_state="degraded", reason="V2 拓展执行器未就绪")
            return item
        runtime = getattr(application, "runtime", None)
        if runtime is None:
            item.update(integration_state="unknown", reason="V2 数据运行库尚未就绪")
            return item
        installation = CapabilityRepository(runtime).installation(extension_id=extension_id)
        if not installation.is_success:
            if installation.failure.code != "capability_not_installed":
                item.update(integration_state="degraded", reason="拓展安装状态无法读取")
            return item
        installed = installation.unwrap()
        same_package = bool(package and (installed.package_id, installed.package_version,
            installed.artifact_hash) == (package.package_id, package.package_version,
            package.artifact_hash))
        item.update(assembled=installed.desired_state is not CapabilityDesiredState.DISCARDED,
                    enabled=installed.desired_state is CapabilityDesiredState.ACTIVE,
                    installed_revision=installed.revision, desired_state=installed.desired_state.value,
                    installed_package_version=installed.package_version)
        if installed.desired_state is CapabilityDesiredState.DISCARDED:
            item.update(integration_state="unassembled", reason="拓展已卸载；V2 数据保留，可重新装配")
        elif not same_package:
            update_available = installed.desired_state in (
                CapabilityDesiredState.ACTIVE, CapabilityDesiredState.PAUSED,
            )
            item.update(integration_state="degraded", update_available=update_available,
                reason="已装配内容与当前 V2 内置版不同；可同步内置版，拓展数据会保留")
        elif installed.desired_state is CapabilityDesiredState.ACTIVE:
            if runtime_status["state"] == "failed":
                item.update(integration_state="degraded", execution_issue=runtime_status.get("error_code"),
                            reason="模块启动失败，请检查该模块设置后保存并重试")
            elif getattr(application, "state", None) != "running" and runtime_status["state"] != "starting":
                item.update(integration_state="stopped", reason="模块已装配，等待 V2 启动")
            else:
                if extension_id == CONTENT_EXTENSION:
                    authorization = content_authorization_status(runtime)
                    item["authorization"] = authorization
                    if not authorization["ready"]:
                        reason = (
                            "模块已装配，但尚未对角色启用 Content 权限；请保存创作设置或在私聊中自动补齐授权"
                            if authorization["issue"] == "capability_role_not_enabled"
                            else "模块已装配且角色已启用，但尚无已授权的私聊会话；请保存创作设置或在私聊中完成授权"
                        )
                        item.update(integration_state="waiting", reason=reason)
                        return item
                if extension_id == "image" and runtime_status["state"] != "starting":
                    image_state = IntegrationRegistry._image_output_readiness(
                        native_extensions, application, declarations
                    )
                    if image_state is not None:
                        item["output_readiness"] = image_state["output_readiness"]
                        if not image_state["ready"]:
                            item.update(
                                integration_state=image_state["integration_state"],
                                reason=image_state["reason"],
                            )
                            return item
                if runtime_status["state"] == "starting":
                    item.update(integration_state="connected", reason="模块正在后台启动")
                else:
                    item.update(integration_state="connected", reason="V2 原生模块已启用")
        elif installed.desired_state is CapabilityDesiredState.PAUSED:
            item.update(integration_state="disabled", reason="拓展已暂停")
        else:
            item.update(integration_state="degraded", reason="拓展正在移除")
        return item

    @staticmethod
    def _image_output_readiness(native_extensions, application, declarations):
        """Align the overview badge with real image backend & host registration readiness."""
        api_getter = getattr(native_extensions, "image_extension_api", None)
        api = api_getter() if callable(api_getter) else None
        reader = getattr(api, "output_configuration", None) if api is not None else None
        if not callable(reader):
            return None
        try:
            payload = reader()
        except Exception:
            return None
        settings_doc = payload.get("settings") if isinstance(payload, dict) else None
        if not isinstance(settings_doc, dict):
            return None
        output_enabled = bool(settings_doc.get("enabled"))
        readiness_fn = getattr(native_extensions, "declaration_readiness", None)
        external = getattr(application, "external", None)
        providers = getattr(external, "providers", None) if external is not None else None
        ready_actions = []
        registered_actions = []
        for declaration in declarations:
            action = declaration.descriptor.tool.action
            state = readiness_fn(declaration.host_tool_id) if callable(readiness_fn) else "ready"
            if state == "ready":
                ready_actions.append(action)
                provider = providers.get(action) if isinstance(providers, dict) else None
                if provider is not None and provider.descriptor == declaration.descriptor:
                    registered_actions.append(action)
        summary = {
            "output_enabled": output_enabled,
            "ready_actions": sorted(ready_actions),
            "registered_actions": sorted(registered_actions),
            "host_registered": bool(ready_actions and len(registered_actions) == len(ready_actions)),
        }
        if not output_enabled:
            return {
                "ready": False,
                "integration_state": "disabled",
                "reason": "生图后端总开关未开启，请在「模型与连接 → 生图模型」开启「启用 V2 生图后端」并保存",
                "output_readiness": summary,
            }
        if not ready_actions:
            return {
                "ready": False,
                "integration_state": "waiting",
                "reason": "已开启生图总开关，但尚未配置可用的生图模型或本地后端",
                "output_readiness": summary,
            }
        if isinstance(providers, dict) and not registered_actions:
            return {
                "ready": False,
                "integration_state": "waiting",
                "reason": "生图后端已配置，但尚未接入当前 V2 执行器，请点击「重连 V2 执行器」或重新保存配置",
                "output_readiness": summary,
            }
        return {"ready": True, "integration_state": "connected", "reason": "生图后端已就绪", "output_readiness": summary}

    # Compatibility for code that called the old private helper directly.
    _bundled_provider = _bundled_extension

    @staticmethod
    def _provider(spec, matches, discovery, terminated):
        item = {**spec, "owner": "external", "installed": bool(matches), "activated": False,
                "version": None, "status_connected": False, "enabled": None, "runtime_ready": None,
                "execution_owner": spec["plugin_id"], "execution_integrated": False,
                "integration_state": "missing", "reason": "插件未安装", "pages": []}
        if discovery == "unavailable":
            item.update(integration_state="unknown", reason="宿主没有提供插件目录")
        if terminated:
            item.update(integration_state="stopped", reason="V2 宿主已停止")
            return item
        if not matches:
            return item
        if len(matches) != 1:
            item.update(integration_state="conflict", reason="检测到重复提供方，请重新加载插件")
            return item
        star = matches[0]
        item["dashboard_name"] = str(getattr(star, "name", None) or spec["plugin_id"])
        item["version"] = str(getattr(star, "version", "") or "unknown")[:80]
        item["activated"] = getattr(star, "activated", False) is True
        if not item["activated"]:
            item.update(integration_state="disabled", reason="插件已停用")
            return item
        for page in (getattr(star, "pages", None) or []):
            name = page.get("name") if isinstance(page, dict) else getattr(page, "name", None)
            if isinstance(name, str) and name and len(name) <= 128:
                item["pages"].append(name)
        # Read only packaged page entry names. Never inspect provider data roots.
        pages_root = Path(__file__).resolve().parents[2] / spec["plugin_id"] / "pages"
        try:
            if pages_root.is_dir():
                for page in sorted(pages_root.iterdir()):
                    if (page.name != "framework-preview-v1" and page.is_dir()
                            and page.resolve().is_relative_to(pages_root.resolve())
                            and (page / "index.html").is_file() and page.name not in item["pages"]):
                        item["pages"].append(page.name)
        except OSError:
            # A page directory may disappear during a provider update. Metadata
            # discovery remains useful even when its optional page list fails.
            pass
        # An inactive Star must not be invoked even when a stale instance remains.
        api = getattr(getattr(star, "star_cls", None), "extension_api", None)
        method = getattr(api, "companion_v2_status", None)
        if not callable(method) or inspect.iscoroutinefunction(method):
            item.update(integration_state="installed", reason="已安装；需要加载新版状态适配器")
            return item
        try:
            status = method()
            if inspect.isawaitable(status):
                if inspect.iscoroutine(status):
                    status.close()
                raise ValueError("asynchronous status is not supported")
            if (type(status) is not dict or status.get("schema") != STATUS_SCHEMA
                    or status.get("plugin_id") != spec["plugin_id"]
                    or type(status.get("enabled")) is not bool
                    or (status.get("runtime_ready") is not None and type(status["runtime_ready"]) is not bool)):
                raise ValueError("invalid status contract")
            # Only these typed scalar fields can cross into the manifest. No raw
            # configuration, private error text, paths, tokens or user data.
            item.update(status_connected=True, enabled=status["enabled"], runtime_ready=status.get("runtime_ready"))
            if status["enabled"] is False:
                item.update(integration_state="disabled", reason="提供方配置已关闭")
            elif status.get("runtime_ready") is False:
                item.update(integration_state="waiting", reason="状态已接入；提供方尚未就绪")
            else:
                item.update(integration_state="connected", reason="状态已接入；功能由原提供方执行")
        except Exception:
            item.update(integration_state="degraded", reason="提供方状态读取失败，可重新检查")
        return item


class UnifiedCompanionExtensionAPI:
    """Public extension facade; conversation/operation authority stays in the host."""
    api_version = "companion.product.v1"
    memory_provider_api_version = PROVIDER_API_VERSION
    readonly_context_api_version = READONLY_CONTEXT_API_VERSION

    def __init__(self, controller, *, claim=False):
        self.controller = controller
        self._memory_page = MemoryPageAPI(controller)
        from .mobile_together import MobileTogetherBridge
        self._mobile_together = MobileTogetherBridge(controller)
        from .mobile_game import MobileGameBridge
        self._mobile_game = MobileGameBridge(controller)
        from .native_extensions.reality.host_context import RealityHostContext
        from .native_extensions.reality.host_delivery import RealityHostDelivery
        self._reality_context = RealityHostContext(controller, self._mobile_together)
        self._reality_delivery = RealityHostDelivery(self._reality_context)
        # Only active host startup should claim and replace a live registry owned
        # by another controller (claim=True). Lazy or secondary facades default to
        # claim=False, and later register/unregister/list/close calls stay bound to
        # this instance so a stale or draining controller never overwrites a newer
        # host's active registry.
        self._memory_providers = shared_memory_provider_registry(
            self.controller.context,
            host_active=lambda: not getattr(self.controller, "_terminated", False),
            owner=self.controller,
            claim=claim,
        )

    def register_memory_provider(self, provider_id, *, plugin, read=None, write=None, summary=None,
                                 display_name="", priority=0, handles_model_memory=False,
                                 is_active=None, timeout_seconds=5.0, linked_memory_read=False):
        """Register callbacks owned by a live Star; return an opaque removal token."""
        if getattr(self.controller, "_terminated", False):
            raise ValueError("memory provider host is stopped")
        return self._memory_providers.register(provider_id, plugin=plugin, read=read,
            write=write, summary=summary, display_name=display_name, priority=priority,
            handles_model_memory=handles_model_memory, is_active=is_active, timeout_seconds=timeout_seconds,
            linked_memory_read=linked_memory_read)

    def unregister_memory_provider(self, registration_id):
        return self._memory_providers.unregister(registration_id)

    def list_memory_providers(self):
        return self._memory_providers.snapshot()

    def close_memory_providers(self):
        # A stale facade may shut down after a replacement registry is installed.
        self._memory_providers.close()

    async def generate_reality_touch_text(self, prompt, **kwargs):
        return await self._reality_context.generate(prompt, **kwargs)

    def _task_model_route(self, application, context, kind):
        router = getattr(application, "router", None)
        if router is not None and callable(getattr(router, "resolve_effective_route", None)):
            route = router.resolve_effective_route(context, str(kind or "").strip(), at=application.now())
            if route:
                return route
        group = "model." + str(kind or "").strip()
        target = ConfigTarget(context.scope.installation_id, ConfigLayer.WINDOW,
                              context.role_binding.role, context.scope, subject=context.actor.subject)
        snapshot = application.configuration.read(
            context.actor, target=target, group_id=group, observed_at=application.now())
        if not snapshot.is_success:
            return {}
        values = snapshot.unwrap().values
        raw_fallback = str(values.get(group + ".fallback") or "").strip()
        fallback_items = tuple(
            dict.fromkeys(
                part.strip()
                for part in raw_fallback.replace("，", ",").replace(";", ",").replace("；", ",").replace("\n", ",").split(",")
                if part.strip()
            )
        )
        return {
            "provider": str(values.get(group + ".provider") or "").strip(),
            "fallback": fallback_items[0] if fallback_items else "",
            "fallbacks": fallback_items,
        }

    def task_model_route(self, user_id, kind):
        """Read any task route for a user's active V2 window, without module checks."""
        try:
            resolved = self._mobile_together._target_context(str(user_id or "").strip())
            if resolved is None:
                return {}
            _session, application, context = resolved
            return self._task_model_route(application, context, kind)
        except Exception:
            return {}

    def reality_model_route(self, user_id, kind="screen.interpretation"):
        """Read a model route from the task panel for the active private window.

        Reality's camera used to keep a second provider id in its own config, so
        the model panel showed one visual model while the camera called another
        (often a retired endpoint).  Reading the same group here keeps the panel
        authoritative; unavailable routes simply return empty and the camera's
        local fallback still applies.
        """
        try:
            _session, application, context, _service = self._reality_context.target(user_id)
            return self._task_model_route(application, context, kind)
        except Exception:
            return {}

    async def get_realtime_context(self, user_id, **kwargs):
        return await self._reality_context.realtime(user_id, **kwargs)

    async def get_scene_context(self, user_id, **kwargs):
        return await self._reality_context.realtime(user_id, **kwargs)

    async def send_reality_touch_chat(self, umo, text, **kwargs):
        return await self._reality_delivery.send(umo, text, **kwargs)

    async def record_reality_touch_output(self, user_id, text, **kwargs):
        return await self._reality_delivery.record(user_id, text, **kwargs)

    def get_reality_touch_cron_manager(self):
        return self._reality_context.cron()

    async def delete_reality_touch_cron_job(self, job_id):
        return await self._reality_context.delete_job(job_id)

    async def synthesize_realtime_voice(self, text, **kwargs):
        return await self._reality_context.synthesize(text, **kwargs)

    async def notify_mobile_location_update(self, user_id):
        return await self._reality_delivery.location(user_id)

    async def mobile_location_diagnostic_candidate(self, user_id, *, test_id, diagnostic_origin):
        return await self._reality_delivery.location_diagnostic_candidate(user_id,
            test_id=test_id, diagnostic_origin=diagnostic_origin)

    def mobile_target_context(self, user_id):
        return self._mobile_together._target_context(user_id)

    def mobile_pairing_candidates(self):
        return self._mobile_together.pairing_candidates()

    def mobile_core_pairing_candidates(self):
        return self._mobile_together.core_pairing_candidates()

    def reality_mobile_context(self, user_id):
        """Return the verified V2 identity used by the native Reality gateway.

        The mobile bridge may retain this attestation for a session, but it
        must resolve the exact active private target every time it is checked.
        No legacy plugin object or mutable user record crosses this boundary.
        """
        if type(user_id) is not str or not user_id.strip() or len(user_id) > 160:
            return None
        try:
            resolved = self.mobile_target_context(user_id.strip())
        except Exception:
            return None
        if not isinstance(resolved, tuple) or len(resolved) != 3:
            return None
        _session, application, context = resolved
        scope = getattr(context, "scope", None)
        actor = getattr(context, "actor", None)
        principal = getattr(actor, "principal", None)
        subject = getattr(actor, "subject", None)
        if (getattr(scope, "kind", None) is None
                or getattr(scope.kind, "value", None) != "private"
                or getattr(scope, "native_scope_id", None) != user_id.strip()
                or getattr(principal, "native_account_id", None) != user_id.strip()
                or not getattr(subject, "subject_id", None)):
            return None
        registry = getattr(self.controller, "native_extensions", None)
        snapshot_authorized = False
        camera_authorized = False
        if registry is not None and getattr(registry, "application", None) is application:
            external = getattr(application, "external", None)
            if external is not None:
                try:
                    actions = {tool.action for tool in external.catalog_for(context)}
                    snapshot_authorized = "reality.snapshot.read" in actions
                    camera_authorized = "reality.camera.observe" in actions
                except Exception:
                    pass
        return {
            "schema": "companion.reality-mobile-context.v1",
            "user_id": user_id.strip(),
            "context_key": getattr(context, "key", ""),
            "scope_key": getattr(scope, "key", ""),
            "subject_ref": f"{getattr(subject.kind, 'value', 'subject')}:{subject.subject_id}",
            "snapshot_authorized": snapshot_authorized,
            "camera_authorized": camera_authorized,
        }

    def companion_v2_mobile_game_status(self, session_token):
        return self._mobile_game.status(session_token)

    async def companion_v2_mobile_game_create(self, session_token, request_id, game_type,
                                              *, via_mobile_gateway=False):
        return await self._mobile_game.create(session_token, request_id, game_type,
                                             via_mobile_gateway=via_mobile_gateway)

    async def companion_v2_mobile_game_rematch(self, session_token, room_id, *, force=False,
                                               via_mobile_gateway=False):
        return await self._mobile_game.rematch(session_token, room_id, force=force,
                                               via_mobile_gateway=via_mobile_gateway)

    def companion_v2_mobile_session_user(self, session_token: str) -> dict[str, str]:
        return self._mobile_together.mobile_session_user(session_token)

    async def companion_v2_mobile_reality_snapshot(self, session_token: str):
        return await self._reality_context.mobile_snapshot(session_token)

    def companion_v2_mobile_together_status(self, session_token: str, *, via_mobile_gateway: bool = False):
        return self._mobile_together.status(session_token)

    async def companion_v2_mobile_together_create(self, session_token: str, request_id: str, mode: str,
                                                  *, via_mobile_gateway: bool = False):
        result = await self._mobile_together.invoke(
            session_token,
            request_id=request_id,
            operation="create",
            arguments={"mode": mode},
            via_mobile_gateway=via_mobile_gateway,
        )
        return self._mobile_together.mobile_result("create", result)

    async def companion_v2_mobile_together_invite(self, session_token: str, request_id: str,
                                                  expires_in_seconds: int | None = None,
                                                  *, via_mobile_gateway: bool = False):
        arguments = {} if expires_in_seconds is None else {"expires_in_seconds": expires_in_seconds}
        result = await self._mobile_together.invoke(
            session_token,
            request_id=request_id,
            operation="invite",
            arguments=arguments,
            via_mobile_gateway=via_mobile_gateway,
        )
        return self._mobile_together.mobile_result("invite", result)

    async def companion_v2_mobile_together_join(self, session_token: str, request_id: str,
                                                invitation_id: str,
                                                *, via_mobile_gateway: bool = False):
        result = await self._mobile_together.invoke(
            session_token,
            request_id=request_id,
            operation="join",
            arguments={"invitation_id": invitation_id},
            via_mobile_gateway=via_mobile_gateway,
        )
        return self._mobile_together.mobile_result("join", result)

    def manifest(self):
        controller = self.controller
        session = controller.session or controller.last_session
        return controller.integration.snapshot(host_status=controller.status(),
            application=session.application if session else None, terminated=controller._terminated,
            native_extensions=getattr(controller, "native_extensions", None),
            native_issues=getattr(getattr(controller, "native_extensions", None), "issues", ()))

    def status(self):
        return self.manifest()

    def get_p6_readonly_status(self):
        """Expose bounded registry counts to the memory-companion P6 bridge."""
        runtime = getattr(self.controller, "runtime", None)
        if runtime is None:
            session = getattr(self.controller, "session", None) or getattr(self.controller, "last_session", None)
            runtime = getattr(getattr(session, "application", None), "runtime", None)
        return read_p6_readonly_status(runtime)

    def memory_page_capabilities(self):
        """Publish the formal memory-page descriptor without host internals."""
        return self._memory_page.capabilities()

    async def export_memory_page_snapshot(self, *, target_plugin_id="", selected_date=""):
        return await self._memory_page.export_snapshot(
            target_plugin_id=target_plugin_id, selected_date=selected_date)

    async def read_memory_page_photo(self, *, target_plugin_id="", photo_ref=""):
        return await self._memory_page.read_photo(
            target_plugin_id=target_plugin_id, photo_ref=photo_ref)

    def turn_semantics_bus(self) -> TurnSemanticsBus:
        """Return the neutral per-turn semantic bus (bridges to CEP v1 when installed)."""
        return turn_semantics_bus_for(getattr(self.controller, "context", None))

    def get_turn_semantics(self, turn_id: str) -> dict[str, Any] | None:
        """Read the shared ``turn_semantics.v1`` snapshot for ``turn_id`` without re-parsing."""
        return get_turn_semantics(turn_id, host_context=getattr(self.controller, "context", None))

    def subscribe_turn_semantics(self, callback, *, subscriber_id: str | None = None) -> str:
        """Subscribe to neutral ``turn.semantics_resolved`` events (CEP or standalone)."""
        return self.turn_semantics_bus().subscribe(callback, subscriber_id=subscriber_id)

    def capabilities(self):
        return {"api_version": self.api_version, "product_id": PRODUCT_ID,
                "implemented_domains": [item["id"] for item in CORE_COMPONENTS],
                "lifecycle_state": "stopped" if getattr(self.controller, "_terminated", False) else "ready"}

    def get_companion_snapshot(self, *, context=None, now=None):
        """Expose active continuity snapshot (life_lease / active_episode) for external world bridges."""
        from datetime import datetime, timezone
        from companion_v2.role_work.state.continuity import continuity_snapshot

        session = getattr(self.controller, "session", None) or getattr(self.controller, "last_session", None)
        app = getattr(session, "application", None)
        runtime = getattr(app, "runtime", None) or getattr(self.controller, "runtime", None)
        observed_at = now if isinstance(now, datetime) else (
            app.tasks.now() if app is not None and getattr(app, "tasks", None) is not None
            else datetime.now(timezone.utc)
        )
        target_ctx = context
        if target_ctx is None and app is not None:
            bindings = getattr(getattr(app, "state_maintenance", None), "bindings", None) or {}
            # Only fall back to the sole binding on single-role hosts; multi-role hosts
            # must pass an explicit context so one role's snapshot never leaks to another.
            if len(bindings) == 1:
                only = next(iter(bindings.values()), None)
                target_ctx = only[0] if isinstance(only, tuple) and only else None
        if runtime is None or target_ctx is None:
            return {"life_lease": None, "active_episode": None}
        return continuity_snapshot(runtime, target_ctx, now=observed_at)

    def should_guard_external_presence_override(self, *, context=None, now=None) -> bool:
        """True when an active ``life_lease`` guards against external presence/room overrides."""
        snap = self.get_companion_snapshot(context=context, now=now)
        return snap.get("life_lease") is not None

    @staticmethod
    def _context_role_id(cand: Any) -> str:
        return str(
            getattr(getattr(getattr(cand, "role_binding", None), "role", None), "subject_id", "") or ""
        ).strip()

    def _active_private_application_context(self, user_id: str = "", role_id: str = ""):
        cleaned_user = str(user_id or "").strip()
        raw_role = str(role_id or "").strip()
        cleaned_role = "" if raw_role.casefold() in ("", "default", "companion", "primary", "main") else raw_role
        if cleaned_user:
            try:
                resolved = self.mobile_target_context(cleaned_user)
            except Exception:
                resolved = None
            if isinstance(resolved, tuple) and len(resolved) == 3:
                _session, application, context = resolved
                return application, getattr(application, "runtime", None), context
        controller = self.controller
        session = getattr(controller, "session", None) or getattr(controller, "last_session", None)
        application = getattr(session, "application", None) if session is not None else None
        runtime = getattr(application, "runtime", None) or getattr(controller, "runtime", None)
        candidates: list[Any] = []
        if application is not None:
            life_runtime = getattr(application, "life_runtime", None)
            routines = getattr(life_runtime, "routines", None)
            if isinstance(routines, dict):
                for routine in routines.values():
                    ctx = getattr(routine, "context", None)
                    if (ctx is not None and not getattr(routine, "_retired", False)
                            and not getattr(routine, "_closed", False)):
                        candidates.append(ctx)
            bindings = getattr(getattr(application, "state_maintenance", None), "bindings", None)
            if isinstance(bindings, dict):
                for entry in bindings.values():
                    if isinstance(entry, tuple) and entry and entry[0] is not None:
                        candidates.append(entry[0])
        if cleaned_role:
            matched = next((ctx for ctx in candidates if self._context_role_id(ctx) == cleaned_role), None)
            if matched is not None:
                return application, runtime, matched
        context = candidates[0] if candidates else None
        if context is None and session is not None:
            context = getattr(getattr(session, "profile", None), "target", None)
        return application, runtime, context

    def _active_private_context(self, user_id: str = "", role_id: str = ""):
        _application, runtime, context = self._active_private_application_context(user_id=user_id, role_id=role_id)
        return runtime, context

    @staticmethod
    def _project_live_mood(state_doc: Any) -> dict[str, Any] | None:
        if not isinstance(state_doc, dict):
            return None
        values = state_doc.get("values")
        if not isinstance(values, dict):
            return None
        raw_mood = values.get("mood")
        if raw_mood is None:
            return None
        updated_at = str(state_doc.get("updated_at") or "").strip() or None
        if isinstance(raw_mood, str):
            summary = " ".join(raw_mood.split())[:256]
            if not summary:
                return None
            return {
                "mood": "calm",
                "mood_label": "平静",
                "mood_summary": summary,
                "mood_axes": None,
                "baseline": None,
                "intensity": None,
                "updated_at": updated_at,
            }
        if not isinstance(raw_mood, dict):
            return None
        dynamics = state_doc.get("mood_dynamics") if isinstance(state_doc.get("mood_dynamics"), dict) else {}
        effective = dynamics.get("effective") if isinstance(dynamics.get("effective"), dict) else {}

        def _axis_val(key: str, default: int = 1) -> int:
            raw = effective.get(key, raw_mood.get(key, default))
            try:
                return max(1, min(10, int(round(float(raw)))))
            except (TypeError, ValueError):
                return default

        baseline = _axis_val("baseline", 6)
        joy = _axis_val("joy", baseline)
        anger = _axis_val("anger", 1)
        sorrow = _axis_val("sorrow", 1)
        fear = _axis_val("fear", 1)
        summary = " ".join(str(raw_mood.get("description") or "").split())[:256]
        intensity_raw = raw_mood.get("intensity")
        intensity = intensity_raw if intensity_raw in ("mild", "moderate", "strong") else None

        if anger >= 6 and anger >= max(sorrow, fear):
            mood_key, mood_label, dominant_axis = ("annoyed", "烦躁", "anger")
        elif sorrow >= 6 and sorrow >= fear:
            mood_key, mood_label, dominant_axis = ("sad", "低落", "sadness")
        elif fear >= 6:
            mood_key, mood_label, dominant_axis = ("anxious", "不安", "fear")
        elif joy >= max(7, baseline + 1):
            mood_key, mood_label, dominant_axis = ("happy", "开心", "joy")
        elif joy >= 5:
            mood_key, mood_label, dominant_axis = ("warm", "舒心", "joy")
        else:
            mood_key, mood_label, dominant_axis = ("calm", "平静", "joy")

        return {
            "mood": mood_key,
            "mood_label": mood_label,
            "mood_summary": summary,
            "mood_axes": {
                "joy": joy,
                "anger": anger,
                "sadness": sorrow,
                "sorrow": sorrow,
                "fear": fear,
            },
            "dominant_axis": dominant_axis,
            "baseline": baseline,
            "intensity": intensity,
            "updated_at": updated_at,
        }

    def get_companion_mood(self, user_id: str = "", role_id: str = "") -> dict[str, Any] | None:
        """Read-only live companion mood snapshot for companion extensions."""
        if getattr(self.controller, "_terminated", False):
            return None
        application, _runtime, context = self._active_private_application_context(
            user_id=user_id, role_id=role_id,
        )
        role_state = getattr(application, "role_state", None) if application is not None else None
        if role_state is None or context is None:
            return None
        now_fn = getattr(application, "now", None) or getattr(self.controller, "now", None)
        at = now_fn() if callable(now_fn) else None
        state_doc = None
        try:
            state_doc = role_state.read(context, at=at, injection=True)
        except Exception:
            try:
                state_doc = role_state.read(context, at=at)
            except Exception:
                return None
        return self._project_live_mood(state_doc)

    def get_live_mood(self, user_id: str = "", role_id: str = "") -> dict[str, Any] | None:
        return self.get_companion_mood(user_id=user_id, role_id=role_id)

    @staticmethod
    def _fallback_timezone_policy_document(runtime: Any, context: Any) -> dict[str, Any]:
        """Derive a compatible timezone policy document when ``timezone_policy`` is absent."""
        from zoneinfo import ZoneInfo

        default_tz = "Asia/Shanghai"

        def _valid_tz(value: Any) -> str | None:
            if not isinstance(value, str) or not value.strip() or len(value.strip()) > 128:
                return None
            cleaned = value.strip()
            try:
                ZoneInfo(cleaned)
            except Exception:
                return None
            return cleaned

        user_tz: str | None = None
        explicit_role_tz: str | None = None
        if runtime is not None and context is not None:
            try:
                from companion_v2.proactive.configuration import (
                    GROUP as CONTACT_GROUP,
                    ContactConfigurationOwner,
                    configuration_fields as contact_fields,
                    target_for as contact_target_for,
                )
                c_snap = ContactConfigurationOwner(runtime).read(contact_target_for(context), contact_fields())
                c_field = c_snap.fields.get(CONTACT_GROUP + ".quiet_timezone")
                user_tz = _valid_tz(c_field.value if c_field is not None else None)
            except Exception:
                user_tz = None
            try:
                from companion_v2.role_work.life.configuration import (
                    GROUP as LIFE_GROUP,
                    LifeConfigurationOwner,
                    configuration_fields as life_fields,
                    target_for as life_target_for,
                )
                l_snap = LifeConfigurationOwner(runtime).read(life_target_for(context), life_fields())
                for suffix in (".timezone", ".sleep_timezone"):
                    field = l_snap.fields.get(LIFE_GROUP + suffix)
                    cand = _valid_tz(field.value if field is not None else None)
                    if cand and getattr(field, "source", None) is not None:
                        explicit_role_tz = cand
                        break
            except Exception:
                explicit_role_tz = None
            if explicit_role_tz is None:
                try:
                    from companion_v2.role_work.state.configuration import (
                        GROUP as STATE_GROUP,
                        StateConfigurationOwner,
                        configuration_fields as state_fields,
                        target_for as state_target_for,
                    )
                    s_snap = StateConfigurationOwner(runtime).read(state_target_for(context), state_fields())
                    s_field = s_snap.fields.get(STATE_GROUP + ".planning_timezone")
                    cand = _valid_tz(s_field.value if s_field is not None else None)
                    if cand and getattr(s_field, "source", None) is not None:
                        explicit_role_tz = cand
                except Exception:
                    pass

        resolved_user_tz = user_tz or default_tz
        configured_role_tz = explicit_role_tz or resolved_user_tz
        effective_mode = "role_city" if (explicit_role_tz and explicit_role_tz != resolved_user_tz) else "follow_user"
        effective_role_tz = configured_role_tz if effective_mode == "role_city" else resolved_user_tz
        return {
            "timezone_mode": effective_mode,
            "configured_mode": "follow_user",
            "mode_explicit": False,
            "user_timezone": resolved_user_tz,
            "configured_role_timezone": configured_role_tz,
            "effective_role_timezone": effective_role_tz,
            "role_timezone": effective_role_tz,
            "is_cross_timezone": effective_role_tz != resolved_user_tz,
            "effective_timezone": effective_role_tz,
            "planning_timezone": effective_role_tz,
        }

    def get_timezone_policy(self, user_id: str = "", role_id: str = "") -> dict[str, Any]:
        """Expose the single-source role timezone policy to companion extensions."""
        runtime, context = (
            (None, None)
            if getattr(self.controller, "_terminated", False)
            else self._active_private_context(user_id=user_id, role_id=role_id)
        )
        try:
            from companion_v2.role_work.life.timezone_policy import resolve_role_timezone_policy
        except (ImportError, ModuleNotFoundError):
            resolve_role_timezone_policy = None
        if callable(resolve_role_timezone_policy):
            try:
                policy = resolve_role_timezone_policy(runtime, context)
                return {"schema": "companion.timezone-policy.v1", **policy.document()}
            except Exception:
                pass
        return {
            "schema": "companion.timezone-policy.v1",
            **self._fallback_timezone_policy_document(runtime, context),
        }

    def get_role_timezone_policy(self, user_id: str = "", role_id: str = "") -> dict[str, Any]:
        return self.get_timezone_policy(user_id=user_id, role_id=role_id)
    def _verified_private_target(self, user_id):
        if getattr(self.controller, "_terminated", False):
            return None
        if type(user_id) is not str or not user_id.strip() or len(user_id) > 160:
            return None
        uid = user_id.strip()
        try:
            resolved = self.mobile_target_context(uid)
        except Exception:
            return None
        if not isinstance(resolved, tuple) or len(resolved) != 3:
            return None
        _session, application, context = resolved
        scope = getattr(context, "scope", None)
        actor = getattr(context, "actor", None)
        principal = getattr(actor, "principal", None)
        if (application is None
                or getattr(scope, "kind", None) is None
                or getattr(scope.kind, "value", None) != "private"
                or getattr(scope, "native_scope_id", None) != uid
                or getattr(principal, "native_account_id", None) != uid):
            return None
        return application, context

    async def get_role_context_snapshot(self, user_id: str, *, purpose: str = "chat", now=None):
        """Return a bounded, privacy-safe read-only role & proactive policy snapshot.

        Executed off the event loop inside a read-only snapshot. Never exposes
        raw private chat transcripts, raw persona instructions, or write authority.
        """
        import asyncio

        resolved = self._verified_private_target(user_id)
        if resolved is None:
            return None
        application, context = resolved
        runtime = getattr(application, "runtime", None)
        run_async = getattr(runtime, "run_read_async", None) if runtime is not None else None
        if callable(run_async):
            return await run_async(read_role_context_snapshot, application, context, purpose=purpose, now=now)
        return await asyncio.to_thread(read_role_context_snapshot, application, context, purpose=purpose, now=now)

    async def get_proactive_contact_status(self, user_id: str, contact_id: str):
        """Return bounded delivery status for one proactive contact owned by ``user_id``.

        Scoped strictly to the verified private target's ``origin_key`` so a caller
        cannot probe another window's contact IDs or read raw message bodies.
        """
        import asyncio

        resolved = self._verified_private_target(user_id)
        if resolved is None:
            return unavailable_proactive_contact_status(contact_id, status="unavailable", reason="target_unavailable")
        application, context = resolved
        runtime = getattr(application, "runtime", None)
        origin_key = str(getattr(context, "key", "") or "")
        run_async = getattr(runtime, "run_read_async", None) if runtime is not None else None
        if callable(run_async):
            return await run_async(read_proactive_contact_status, runtime, origin_key=origin_key, contact_id=contact_id)
        return await asyncio.to_thread(
            read_proactive_contact_status, runtime, origin_key=origin_key, contact_id=contact_id
        )

    def room_furniture_catalog(self):
        manifest = self.manifest()
        items = [{**item["furniture"],
                  "plugin_id": "astrbot_plugin_private_companion",
                  "extension_id": item["extension_id"],
                  "integration_state": item["integration_state"],
                  "owner": "companion_v2"}
                 for item in manifest.get("extensions", [])]
        return {"items": items}
