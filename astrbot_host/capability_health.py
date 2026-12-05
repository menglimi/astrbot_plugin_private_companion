"""Strictly read-only capability health matrix for the Companion dashboard.

Aggregates core capabilities into four user-facing states:
  - ready        (已就绪)
  - attention    (需关注)
  - disabled     (未启用)
  - unconfigured (待配置)

Design invariants:
  - Strictly ZERO SQLite writes (all DB reads run inside ``read_only_snapshot``).
  - Strictly ZERO network calls (pure in-memory / local config inspection).
  - Fail-closed per capability so one unavailable probe never breaks the page.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from companion_v2.adapters.astrbot.memory_owner import read_memory_companion_status
from companion_v2.configuration.models import ConfigLayer
from companion_v2.conversation.reply_management import ReplyManagement
from companion_v2.decision import LayaSettingsStore
from companion_v2.execution.models import require
from companion_v2.model_gateway.management import ModelManagement

from .laya_client import astrbot_decision_catalog
from .model_api import (
    CHANNEL_VOICE_FIELDS,
    IMAGE_SETTINGS,
    LANGUAGES,
    VOICE_CHANNELS,
    VOICE_FIELDS,
    read_global_model_defaults,
)
from .native_extensions.image_settings import read_image_settings
from .reply_api import ReplyWebAPI


STATE_LABELS = {
    "ready": "已就绪",
    "attention": "需关注",
    "disabled": "未启用",
    "unconfigured": "待配置",
}

VISION_TASKS = (
    "conversation.image_narration",
    "conversation.context_image_caption",
    "screen.interpretation",
    "conversation.image_review",
)


def _card(
    item_id: str,
    label: str,
    icon: str,
    state: str,
    summary: str,
    hint: str,
    route: dict[str, str],
) -> dict[str, Any]:
    resolved_state = state if state in STATE_LABELS else "attention"
    return {
        "id": item_id,
        "label": label,
        "icon": icon,
        "state": resolved_state,
        "state_label": STATE_LABELS[resolved_state],
        "summary": summary,
        "hint": hint,
        "route": dict(route),
    }


def _probe_platform(base_controller: Any) -> dict[str, Any]:
    route = {"section": "manage", "tab": "host", "subtab": ""}
    try:
        accounts = []
        topology = getattr(base_controller, "session_topology", None)
        if topology is not None and callable(getattr(topology, "accounts", None)):
            accounts = list(topology.accounts() or [])
        accepting = bool(getattr(base_controller, "session", None) is not None)
        settings = getattr(base_controller, "settings", None)
        targets = list(getattr(settings, "targets", ()) or ()) if settings is not None else []
        if not accounts and not targets:
            return _card(
                "platform", "平台连接", "plug-zap", "unconfigured",
                "还没连上在线的 Bot 账号，请先在 AstrBot 中启用消息平台。",
                "点击前往「账号与会话」检查账号与私聊窗口",
                route,
            )
        if accepting:
            count_note = f"{len(accounts)} 个在线账号" if accounts else f"{len(targets)} 个已配置会话"
            return _card(
                "platform", "平台连接", "plug-zap", "ready",
                f"已连接（{count_note}），伴侣正在正常接收和回复消息。",
                "可随时前往「账号与会话」增减私聊或群聊窗口",
                route,
            )
        return _card(
            "platform", "平台连接", "plug-zap", "attention",
            "已检测到 Bot 账号，但伴侣当前未处于接收消息状态。",
            "点此进入「账号与会话」查看或一键重新连接",
            route,
        )
    except Exception:
        return _card(
            "platform", "平台连接", "plug-zap", "attention",
            "暂时读不到平台连接详情，可点击核对账号与会话。",
            "点击前往「账号与会话」刷新检查",
            route,
        )


def _probe_models_and_vision(
    base_controller: Any,
    session: Any,
    operator: Any,
) -> tuple[dict[str, Any], dict[str, Any]]:
    model_route = {"section": "manage", "tab": "models", "subtab": ""}
    live_providers: dict[str, Any] = {}
    try:
        router = getattr(getattr(session, "application", None), "router", None)
        if router is not None and callable(getattr(router, "live_providers", None)):
            live_providers = dict(router.live_providers() or {})
    except Exception:
        live_providers = {}

    defaults: dict[str, Any] = {}
    try:
        defaults = read_global_model_defaults(base_controller) or {}
    except Exception:
        defaults = {}

    configured_pid = str(defaults.get("provider_id") or "").strip()
    effective_pid = str(defaults.get("effective_provider_id") or "").strip()

    if not effective_pid:
        text_card = _card(
            "text_model", "通用文本模型", "cpu", "unconfigured",
            "还没选定陪伴通用模型，选好后主动联系、日记和状态才会自动运行。",
            "点击前往「模型与连接」选一个已加载的文本模型",
            model_route,
        )
    elif live_providers and effective_pid not in live_providers:
        text_card = _card(
            "text_model", "通用文本模型", "cpu", "attention",
            f"当前指向的模型 {effective_pid} 未加载或已从 AstrBot 移除。",
            "点此进入「模型与连接」替换为可用模型",
            model_route,
        )
    else:
        source_note = "手动固定" if configured_pid else "跟随 AstrBot 当前对话模型"
        text_card = _card(
            "text_model", "通用文本模型", "cpu", "ready",
            f"正在使用 {effective_pid}（{source_note}），后台与陪伴任务可正常调度。",
            "点击查看主备路由、高峰分流或单任务覆写",
            model_route,
        )

    # Vision probe (strictly read-only).
    try:
        primary_obj = live_providers.get(effective_pid) if effective_pid else None
        primary_caps = set(getattr(primary_obj, "capabilities", ()) or ()) if primary_obj is not None else set()
        vision_available_ids = [
            pid for pid, item in live_providers.items()
            if "image" in set(getattr(item, "capabilities", ()) or ())
        ]
        if effective_pid and "image" in primary_caps:
            vision_card = _card(
                "vision", "图片理解 / 识图", "eye", "ready",
                f"通用模型 {effective_pid} 原生支持看图，发图片和截图都能直接理解。",
                "如想单独指定省钱识图模型，可点击调整",
                model_route,
            )
        else:
            dedicated_pid = ""
            dedicated_stale = ""
            if session is not None and operator is not None and getattr(session, "application", None) is not None:
                try:
                    mstatus = require(
                        ModelManagement(session.application, session.profile.target).status(operator, layer="role")
                    )
                    for task in mstatus.get("tasks") or ():
                        if task.get("kind") not in VISION_TASKS:
                            continue
                        pid = str(((task.get("fields") or {}).get("provider") or {}).get("value") or "").strip()
                        if not pid:
                            continue
                        if pid in vision_available_ids:
                            dedicated_pid = pid
                            break
                        if ((task.get("fields") or {}).get("provider") or {}).get("explicit"):
                            dedicated_stale = pid
                except Exception:
                    pass
            if dedicated_pid:
                vision_card = _card(
                    "vision", "图片理解 / 识图", "eye", "ready",
                    f"已由专属识图模型 {dedicated_pid} 接管，发图和看图体验完整。",
                    "点击查看或更换识图相关任务路由",
                    model_route,
                )
            elif dedicated_stale:
                vision_card = _card(
                    "vision", "图片理解 / 识图", "eye", "attention",
                    f"已指定的识图模型 {dedicated_stale} 当前不可用或不支持图片输入。",
                    "点此前往「模型与连接」更换支持看图的模型",
                    model_route,
                )
            elif vision_available_ids:
                vision_card = _card(
                    "vision", "图片理解 / 识图", "eye", "unconfigured",
                    f"当前通用模型不支持看图；AstrBot 里有 {len(vision_available_ids)} 个视觉模型可选配。",
                    "只用纯文字聊天可忽略；想发图互动点此指定",
                    model_route,
                )
            else:
                vision_card = _card(
                    "vision", "图片理解 / 识图", "eye", "unconfigured",
                    "当前未加载支持图片的模型，日常纯文字陪伴不受影响。",
                    "需要发图互动时，先在 AstrBot 添加多模态模型",
                    model_route,
                )
    except Exception:
        vision_card = _card(
            "vision", "图片理解 / 识图", "eye", "unconfigured",
            "暂未检测到识图模型配置，纯文字聊天可正常使用。",
            "点击前往「模型与连接」核对视觉模型",
            model_route,
        )

    return text_card, vision_card


def _probe_laya(base_controller: Any) -> dict[str, Any]:
    route = {"section": "manage", "tab": "models", "subtab": "laya"}
    try:
        data_root = getattr(base_controller, "data_root", None)
        if data_root is None:
            return _card(
                "laya", "Laya 决策引擎", "brain", "disabled",
                "未启用 Laya 决策，当前按常规对话与主动节奏运行。",
                "需要更细腻的氛围/插话判断时可点击开启",
                route,
            )
        store = LayaSettingsStore(Path(data_root))
        settings = store.read()
        if not bool(settings.get("enabled")):
            return _card(
                "laya", "Laya 决策引擎", "brain", "disabled",
                "未启用；日常一对一私聊直接用大语言模型即可，想做群聊/氛围精细判断时再开。",
                "点击前往「模型与连接 → Laya 决策」查看",
                route,
            )
        mode = str(settings.get("mode") or "local").strip().lower()
        mode_names = {
            "astrbot": "AstrBot 原生决策",
            "local": "本地推理",
            "remote": "远程 HTTP",
            "jev": "OpenAI 兼容网关",
            "workers_ai": "Cloudflare Workers AI",
            "gemini_decision": "Gemini Decision",
        }
        mode_label = mode_names.get(mode, mode)
        if mode == "astrbot":
            catalog = astrbot_decision_catalog(getattr(base_controller, "context", None))
            providers = catalog.get("providers") or []
            chosen = str(settings.get("astrbot_provider_id") or "").strip()
            provider_ids = {str(item.get("id") or "") for item in providers if isinstance(item, dict)}
            ready = bool(catalog.get("supported")) and bool(providers) and (
                (not chosen and bool(catalog.get("default_provider_id") or providers))
                or (chosen in provider_ids)
            )
            if ready:
                return _card(
                    "laya", "Laya 决策引擎", "brain", "ready",
                    f"已启用（{mode_label}），正在自动判断回应时机与群聊氛围。",
                    "点击查看决策字段与实时日志",
                    route,
                )
            return _card(
                "laya", "Laya 决策引擎", "brain", "attention",
                "已开启 AstrBot 原生决策，但当前没有可用的 Decision Provider。",
                "点此检查或改选其他决策后端",
                route,
            )
        if mode == "local":
            return _card(
                "laya", "Laya 决策引擎", "brain", "ready",
                f"已启用（{mode_label}），运行在本地决策通道。",
                "点击可测试连通性或切换远程后端",
                route,
            )
        endpoint = str(settings.get("endpoint") or "").strip()
        needs_key = mode == "workers_ai"
        has_key = bool(settings.get("api_key"))
        if endpoint and (not needs_key or has_key):
            return _card(
                "laya", "Laya 决策引擎", "brain", "ready",
                f"已启用（{mode_label}），配置完整可参与对话与氛围判断。",
                "点击前往查看测试与开关明细",
                route,
            )
        return _card(
            "laya", "Laya 决策引擎", "brain", "attention",
            f"已开启（{mode_label}），但接口地址或密钥尚未填写完整。",
            "点此补齐地址或暂时关闭 Laya 决策",
            route,
        )
    except Exception:
        return _card(
            "laya", "Laya 决策引擎", "brain", "disabled",
            "未启用或暂未配置 Laya 决策，日常聊天不受影响。",
            "点击前往「Laya 决策」查看",
            route,
        )


def _probe_memory(base_controller: Any, session: Any) -> dict[str, Any]:
    route = {"section": "manage", "tab": "memory", "subtab": ""}
    try:
        ownership = None
        if session is not None and getattr(session, "application", None) is not None:
            try:
                ownership = session.application.memory.context.ownership()
            except Exception:
                ownership = None
        info = read_memory_companion_status(getattr(base_controller, "context", None), ownership=ownership)
        mc_state = str(info.get("state") or "missing")
        if mc_state == "connected":
            return _card(
                "memory_companion", "长期记忆搭档", "orbit", "ready",
                "已连接「我会牢牢记住你」，长期回忆、人物与细节都会持续沉淀。",
                "点击前往「事实与经历」查看或管理记忆",
                route,
            )
        if mc_state == "external_other":
            ext_name = str(info.get("external_name") or "外部记忆插件")
            return _card(
                "memory_companion", "长期记忆搭档", "orbit", "ready",
                f"已由外部记忆插件〈{ext_name}〉接管长期记忆。",
                "点击前往「事实与经历」查看记忆归属",
                route,
            )
        if mc_state in ("disabled", "bridge_disabled"):
            reason = "已安装但尚未启用" if mc_state == "disabled" else "已启用但协作桥接未打开"
            return _card(
                "memory_companion", "长期记忆搭档", "orbit", "attention",
                f"「我会牢牢记住你」{reason}，目前仅靠轻量内置记忆撑着。",
                "点此查看启用指引，开启完整长期记忆",
                route,
            )
        return _card(
            "memory_companion", "长期记忆搭档", "orbit", "unconfigured",
            "当前仅使用轻量内置记忆；装上搭档插件「我会牢牢记住你」就能记住更久。",
            "点击查看记忆设置与搭档安装入口",
            route,
        )
    except Exception:
        return _card(
            "memory_companion", "长期记忆搭档", "orbit", "unconfigured",
            "当前使用默认内置记忆，暂未检测到外部记忆搭档。",
            "点击前往「事实与经历」核对",
            route,
        )


def _probe_voice(base_controller: Any, session: Any, operator: Any) -> dict[str, Any]:
    route = {"section": "manage", "tab": "models", "subtab": "voice"}
    try:
        if session is None or operator is None or getattr(session, "application", None) is None:
            return _card(
                "voice", "语音合成 TTS", "volume-2", "disabled",
                "语音回复尚未开启，伴侣目前以文字形式和你聊天。",
                "想听 TA 发语音时，点击配置 TTS 音色",
                route,
            )
        status = require(
            ReplyManagement(session.application, session.profile.target, layer=ConfigLayer.ROLE).status(operator)
        )
        settings = status.get("settings") or {}
        voice_enabled = bool(settings.get("voice_enabled", False))
        if not voice_enabled:
            return _card(
                "voice", "语音合成 TTS", "volume-2", "disabled",
                "语音回复当前关闭，聊天仅发送文字消息。",
                "想让角色发语音，点击开启并绑定音色",
                route,
            )
        catalog = ReplyWebAPI(base_controller)._tts_catalog()
        providers = catalog.get("providers") or []
        loaded_ids = {str(item.get("id") or "") for item in providers if isinstance(item, dict) and item.get("id")}
        bound_ids = []
        for field in (
            "voice_provider_id",
            *VOICE_FIELDS.values(),
            *(f for ch in VOICE_CHANNELS for f in CHANNEL_VOICE_FIELDS[ch].values()),
        ):
            pid = str(settings.get(field) or "").strip()
            if pid and pid not in bound_ids:
                bound_ids.append(pid)
        missing = [pid for pid in bound_ids if pid not in loaded_ids]
        if missing:
            return _card(
                "voice", "语音合成 TTS", "volume-2", "attention",
                f"语音已开启，但绑定的 {len(missing)} 个音色（{missing[0]}）当前未加载。",
                "点此更换为已启用的 TTS 音色",
                route,
            )
        if not loaded_ids:
            return _card(
                "voice", "语音合成 TTS", "volume-2", "attention",
                "语音已开启，但 AstrBot 中还没有已加载的 TTS 服务。",
                "先在 AstrBot 启用一个 TTS Provider，或点此查看",
                route,
            )
        return _card(
            "voice", "语音合成 TTS", "volume-2", "ready",
            f"已就绪（{len(loaded_ids)} 个可用音色），聊天时可按规则自然发语音。",
            "点击调整语言音色、触发概率或试听",
            route,
        )
    except Exception:
        return _card(
            "voice", "语音合成 TTS", "volume-2", "disabled",
            "暂未开启语音合成，纯文字陪伴可正常使用。",
            "点击前往「语音模型」查看或绑定音色",
            route,
        )


def _probe_image(base_controller: Any, session: Any) -> dict[str, Any]:
    route = {"section": "manage", "tab": "models", "subtab": "image"}
    try:
        registry = getattr(base_controller, "native_extensions", None)
        data_root = getattr(base_controller, "data_root", None)
        path = Path(data_root) / IMAGE_SETTINGS if data_root is not None else None
        enabled_map = (
            dict(getattr(registry, "image_enabled", None) or {})
            if registry is not None and getattr(registry, "image_enabled", None) is not None
            else read_image_settings(path)
        )
        enabled_actions = [name for name, on in enabled_map.items() if on]
        if not enabled_actions:
            return _card(
                "image", "生图与穿搭视觉", "image", "disabled",
                "画图与穿搭生图开关已关闭，纯文字互动不受影响。",
                "需要角色发自拍/穿搭图时，点击开启并配置生图后端",
                route,
            )
        declarations = list(registry.declarations() or ()) if registry is not None else []
        external = getattr(getattr(session, "application", None), "external", None)
        ready_count = 0
        declared_count = 0
        for action in enabled_actions:
            owners = [item for item in declarations if item.descriptor.tool.action == action]
            owner = owners[0] if len(owners) == 1 else None
            if owner is None:
                continue
            declared_count += 1
            current = registry.current_declaration(owner.host_tool_id) == owner
            registered = bool(
                external and external.providers.get(action)
                and external.providers[action].descriptor == owner.descriptor
            )
            if current and registered:
                ready_count += 1
        if ready_count > 0:
            return _card(
                "image", "生图与穿搭视觉", "image", "ready",
                f"已有 {ready_count} 项生图能力就绪，角色可正常出图与换装。",
                "点击管理在线生图模型、ComfyUI 或测试出图",
                route,
            )
        if declared_count == 0:
            return _card(
                "image", "生图与穿搭视觉", "image", "unconfigured",
                "生图总开关开着，但还没配置在线画图接口或 ComfyUI 后端。",
                "不用画图可忽略；想让 TA 发图点此填一个画图接口",
                route,
            )
        return _card(
            "image", "生图与穿搭视觉", "image", "attention",
            "生图扩展已声明但执行器暂未就绪，可能正等待连接或装配。",
            "点此查看生图执行器状态并检查连接",
            route,
        )
    except Exception:
        return _card(
            "image", "生图与穿搭视觉", "image", "unconfigured",
            "尚未配置生图后端，日常文字聊天不受影响。",
            "需要生图功能时点击配置",
            route,
        )


def build_capability_health_matrix(
    controller: Any,
    *,
    session: Any = None,
    operator: Any = None,
) -> dict[str, Any]:
    """Build the 4-state site-wide capability health matrix with zero SQLite writes."""
    base = getattr(controller, "controller", controller)
    active_session = session or getattr(base, "session", None) or getattr(base, "last_session", None)
    runtime = getattr(getattr(active_session, "application", None), "runtime", None) or getattr(base, "runtime", None)

    def _collect() -> list[dict[str, Any]]:
        platform_card = _probe_platform(base)
        text_card, vision_card = _probe_models_and_vision(base, active_session, operator)
        laya_card = _probe_laya(base)
        memory_card = _probe_memory(base, active_session)
        voice_card = _probe_voice(base, active_session, operator)
        image_card = _probe_image(base, active_session)
        return [
            platform_card,
            text_card,
            vision_card,
            laya_card,
            memory_card,
            voice_card,
            image_card,
        ]

    read_only = getattr(runtime, "read_only_snapshot", None)
    if callable(read_only):
        with read_only():
            items = _collect()
    else:
        items = _collect()

    counts = {state: 0 for state in STATE_LABELS}
    for item in items:
        counts[item["state"]] = counts.get(item["state"], 0) + 1
    return {
        "counts": counts,
        "total": len(items),
        "items": items,
    }
