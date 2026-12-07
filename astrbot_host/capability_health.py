"""Local readiness checks for the role state page."""

import logging

from .model_api import ModelWebAPI


logger = logging.getLogger(__name__)


def _platform_status(controller, scope):
    base = getattr(controller, "controller", controller)
    if not scope.account_id:
        return "unconfigured", "请在账号与会话中绑定 Bot 账号。"
    active = base.session
    if active is None or not base._accepting:
        return "degraded", "陪伴当前暂停接收消息。"
    if active.bridge.client(scope) is None:
        return "degraded", "当前会话的 Bot 账号未连接。"
    return "ready", "当前会话已连接消息平台。"


def _voice_status(api, session, operator):
    voice = api._voice_projection(session, operator)
    if not voice["effective_voice_enabled"]:
        return "disabled", "当前会话使用文字回复。"
    if voice["catalog_state"] == "unavailable":
        return "degraded", "暂时读不到语音服务，优先发送文字。"
    providers = {item["id"] for item in voice["providers"]}
    selected = voice["active_provider_id"]
    if selected and selected not in providers:
        return "degraded", "所选语音服务未加载，优先发送文字。"
    if not providers:
        return "unconfigured", "请先在 AstrBot 配置语音服务。"
    return "ready", "已加载语音服务。"


def _image_status(api):
    image = api._image_projection()
    generation = next((item for item in image["actions"] if item["action"] == "image.generate"), None)
    if generation is None:
        return "degraded", "暂时读不到生图状态。"
    if not generation["enabled"]:
        return "disabled", "生图已关闭。"
    if generation["state"] == "ready":
        return "ready", "生图能力已加载。"
    if not generation["loaded"]:
        return "unconfigured", "请在模型与连接中核对生图服务。"
    return "degraded", "生图服务已配置，当前暂时不可用。"


def _laya_status(api):
    service = api._laya_service()
    status = service.readiness_status()
    if not status["enabled"] or not any(status["decision_fields"].values()):
        return "disabled", "当前使用常规规则判断。"
    if status["mode"] == "local":
        if not status["package_installed"]:
            return "degraded", "AstrBot 环境缺少 Laya 依赖，当前使用常规规则。"
        if status.get("local_runtime_state") == "gpu_unavailable":
            return "degraded", "当前环境无法使用 CUDA，改用常规规则。"
        if not status["model_cache_ready"]:
            return "unconfigured", "请配置本地 Laya 模型权重。"
    if not status["endpoint_configured"] or (
        status["mode"] == "workers_ai" and not (
            status.get("api_key_set") or status.get("api_key_configured")
        )
    ):
        return "unconfigured", "请核对已选的决策服务配置。"
    if not service.is_ready_fast():
        return "degraded", "所选决策服务暂时不可用，当前使用常规规则。"
    return "ready", "已就绪，可参与对话判断。"


def read_capability_health(controller, session, operator):
    """Check the authorized role using existing configuration and local catalogs."""
    api = ModelWebAPI(controller)
    probes = (
        ("platform", _platform_status, (controller, session.profile.target.scope)),
        ("voice", _voice_status, (api, session, operator)),
        ("image", _image_status, (api,)),
        ("laya", _laya_status, (api,)),
    )
    result = []
    with session.application.runtime.read_only_snapshot():
        for capability, probe, args in probes:
            try:
                state, detail = probe(*args)
            except Exception as error:
                logger.debug("Capability readiness unavailable item=%s error_type=%s",
                             capability, type(error).__name__)
                state, detail = "degraded", "暂时读不到状态，可刷新后重试。"
            result.append({"id": capability, "state": state, "detail": detail})
    return result
