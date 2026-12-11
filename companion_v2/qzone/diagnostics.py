"""Read-only, bounded local capability diagnostic probe for QQ Zone.

Never performs network, OneBot RPC, or LLM calls, and never returns raw cookies,
``p_skey``, ``skey``, or ``g_tk`` tokens. Reports honest runtime readiness for
``companion_v2_diagnostics_inspect(check="capability", extension_id="qzone")``.
"""

from __future__ import annotations

from collections.abc import Mapping

from companion_v2.execution.models import TaskContext
from companion_v2.qzone.capability import (
    ACTIONS,
    COMMENT_ACTION,
    LIKE_ACTION,
    PUBLISH_ACTION,
)
from companion_v2.qzone.policy import block_reason
from companion_v2.qzone.protocol import redact_secret_text
from companion_v2.qzone.provisioning import is_qzone_action_enabled


def _safe_transport_snapshot(transport, *, account_id: str) -> dict:
    if transport is None:
        return {
            "source": "none",
            "state": "unknown",
            "uin_masked": "",
            "reason": "",
            "transport_ready": False,
            "manual_cookie_present": False,
            "onebot_present": False,
            "onebot_connected": False,
            "has_cached_credential": False,
        }
    snapshot_fn = getattr(transport, "diagnostic_snapshot", None)
    if callable(snapshot_fn):
        try:
            snap = snapshot_fn(self_id=account_id)
            if isinstance(snap, Mapping):
                return {
                    "source": str(snap.get("source") or "none"),
                    "state": str(snap.get("state") or "unknown"),
                    "uin_masked": str(snap.get("uin_masked") or ""),
                    "reason": redact_secret_text(snap.get("reason") or ""),
                    "transport_ready": bool(snap.get("transport_ready")),
                    "manual_cookie_present": bool(snap.get("manual_cookie_present")),
                    "onebot_present": bool(snap.get("onebot_present")),
                    "onebot_connected": bool(snap.get("onebot_connected")),
                    "has_cached_credential": bool(snap.get("has_cached_credential")),
                }
        except Exception:
            pass
    raw_state = getattr(transport, "last_credential_state", None)
    state_map = raw_state if isinstance(raw_state, Mapping) else {}
    ready_fn = getattr(transport, "is_transport_ready", None)
    transport_ready = True
    if callable(ready_fn):
        try:
            transport_ready = bool(ready_fn(self_id=account_id))
        except TypeError:
            try:
                transport_ready = bool(ready_fn())
            except Exception:
                transport_ready = False
        except Exception:
            transport_ready = False
    return {
        "source": str(state_map.get("source") or "none"),
        "state": str(state_map.get("state") or "unknown"),
        "uin_masked": str(state_map.get("uin_masked") or ""),
        "reason": redact_secret_text(state_map.get("reason") or ""),
        "transport_ready": transport_ready,
        "manual_cookie_present": str(state_map.get("source") or "") == "manual",
        "onebot_present": transport_ready,
        "onebot_connected": transport_ready,
        "has_cached_credential": str(state_map.get("state") or "") == "ready",
    }


def qzone_capability_probe(application):
    """Build a bounded local diagnostic probe for ``DiagnosticService.register_capability_probe``."""

    def probe(context, query):
        now = application.now()
        task_context = TaskContext(context.actor, context.role_binding, context.audience)
        raw_account_id = str(getattr(getattr(context, "scope", None), "account_id", "") or "").strip()
        account_id = raw_account_id if raw_account_id.isdecimal() else ""
        service = getattr(application, "qzone", None)
        transport = getattr(service, "transport", None) if service is not None else None
        qzone_settings = getattr(application, "qzone_settings", None) or getattr(service, "settings", None)
        consumer_started = bool(
            qzone_settings is not None
            and callable(getattr(qzone_settings, "is_started", None))
            and qzone_settings.is_started()
        )
        try:
            settings = qzone_settings.read(task_context, now) if qzone_settings is not None else {}
        except Exception:
            settings = {}
        settings = settings if isinstance(settings, Mapping) else {}
        qzone_enabled = settings.get("enabled") is True
        publish_enabled = settings.get("publish_enabled") is True
        like_enabled = settings.get("like_enabled") is True
        comment_enabled = settings.get("comment_enabled") is True
        topic_auto_publish_ready = bool(
            settings.get("topic_auto_enabled") is True
            and settings.get("topic_require_confirmation") is False
        )

        transport_snap = _safe_transport_snapshot(transport, account_id=account_id)
        blocked = ""
        auth_status = ""
        if service is not None:
            try:
                runtime_state = service.state(task_context)
                blocked = redact_secret_text(block_reason(runtime_state, at=now))
                auth_status = str(getattr(runtime_state, "last_auth_status", "") or "")
            except Exception:
                blocked = ""
                auth_status = ""

        target_action = str(getattr(query, "capability_id", None) or PUBLISH_ACTION)
        external = getattr(application, "external", None)
        providers = getattr(external, "providers", None) if external is not None else None
        registered_actions = sorted(
            action for action in ACTIONS
            if isinstance(providers, Mapping) and action in providers
        )
        tool_registered = target_action in registered_actions

        exposed_actions: list[str] = []
        omission_reason = ""
        if external is not None and callable(getattr(external, "catalog_with_diagnostics", None)):
            try:
                available_specs, filtered_entries = external.catalog_with_diagnostics(task_context)
                available_qzone = [
                    spec.action for spec in available_specs
                    if spec.action in ACTIONS and is_qzone_action_enabled(spec.action, settings)
                ]
                exposed_actions = sorted(available_qzone)
                if target_action not in exposed_actions:
                    for entry in filtered_entries:
                        if isinstance(entry, Mapping) and entry.get("action") == target_action:
                            omission_reason = str(entry.get("reason") or "")
                            break
                    if not omission_reason and any(spec.action == target_action for spec in available_specs):
                        omission_reason = (
                            "qzone_disabled" if not qzone_enabled else "qzone_action_switch_disabled"
                        )
            except Exception:
                exposed_actions = []
                omission_reason = "catalog_check_failed"
        tool_exposed = target_action in exposed_actions

        action_switch_ok = is_qzone_action_enabled(target_action, settings) if target_action in ACTIONS else qzone_enabled
        if service is None:
            status, code = "fail", "qzone_transport_unavailable"
            runtime_ready, device_online = False, False
            remediation = (
                "QQ 空间宿主通道未激活：请确认已启用并连接 aiocqhttp（OneBot v11 / NapCat）平台适配器，"
                "或在数据目录配置 qzone_cookie.txt / 环境变量 QZONE_COOKIE 后重载。"
            )
        elif not qzone_enabled:
            status, code = "warn", "qzone_disabled"
            runtime_ready, device_online = False, bool(transport_snap["transport_ready"])
            remediation = "QQ 空间总开关未开启：请在「陪伴小屋 → 行动 → QQ 空间」开启空间能力。"
        elif not action_switch_ok:
            if target_action == PUBLISH_ACTION:
                code = "qzone_publish_disabled"
                remediation = "发说说开关未开启：请在「陪伴小屋 → 行动 → QQ 空间」开启允许发布说说。"
            elif target_action == LIKE_ACTION:
                code = "qzone_like_disabled"
                remediation = "空间点赞开关未开启：请在「陪伴小屋 → 行动 → QQ 空间」开启点赞能力。"
            elif target_action == COMMENT_ACTION:
                code = "qzone_comment_disabled"
                remediation = "空间评论开关未开启：请在「陪伴小屋 → 行动 → QQ 空间」开启评论能力。"
            else:
                code = "qzone_action_disabled"
                remediation = "对应 QQ 空间动作开关未开启，请在 QQ 空间设置中启用。"
            status = "warn"
            runtime_ready, device_online = False, bool(transport_snap["transport_ready"])
        elif blocked:
            status, code = "fail", "qzone_auth_blocked"
            runtime_ready, device_online = False, False
            remediation = (
                "QQ 空间凭据处于异常暂停状态：请检查 OneBot 登录态并执行「刷新凭据」，"
                "或更新有效 Cookie 后重试。"
            )
        elif not transport_snap["transport_ready"]:
            status, code = "warn", "qzone_host_channel_not_ready"
            runtime_ready, device_online = False, False
            remediation = (
                "已检测到 QQ 空间扩展，但 OneBot 反向 WebSocket 尚未就绪且未配置手动 Cookie："
                "请确认 NapCat / QQ 客户端已上线，或配置手动 Cookie。"
            )
        elif transport_snap["state"] in ("failed", "manual_failed"):
            status, code = "fail", "qzone_credential_failed"
            runtime_ready, device_online = False, False
            remediation = (
                "QQ 空间最近一次凭据获取失败：请确认 OneBot 客户端支持 get_cookies(domain=user.qzone.qq.com) "
                "或提供包含有效账号与会话票据的手动 Cookie，然后刷新凭据。"
            )
        elif not tool_registered:
            status, code = "fail", "qzone_tool_not_registered"
            runtime_ready, device_online = False, bool(transport_snap["transport_ready"])
            remediation = "QQ 空间工具端口未挂载到外部工具执行器，请重载宿主会话后再试。"
        elif not tool_exposed:
            status, code = "warn", "qzone_tool_not_exposed"
            runtime_ready, device_online = False, bool(transport_snap["transport_ready"])
            remediation = (
                "QQ 空间通道已就绪，但当前会话未获得该工具暴露授权（原因："
                f"{omission_reason or 'authorization_required'}）：请在当前私聊确认角色启用与会话授权。"
            )
        else:
            status, code = "pass", "qzone_capability_ready"
            runtime_ready, device_online = True, True
            if target_action == PUBLISH_ACTION and not topic_auto_publish_ready:
                remediation = (
                    "QQ 空间通道与工具入口已就绪；当前开启了发布前人工确认，"
                    "若希望角色在对话中直接发出说说，请开启主题自动发布并关闭人工确认。"
                )
            else:
                remediation = "QQ 空间宿主通道、配置消费者与模型工具入口均已就绪。"

        return {
            "status": status,
            "code": code,
            "details": {
                "runtime_ready": runtime_ready,
                "device_online": device_online,
                "service_assembled": service is not None,
                "transport_present": transport is not None,
                "transport_ready": bool(transport_snap["transport_ready"]),
                "manual_cookie_present": bool(transport_snap["manual_cookie_present"]),
                "onebot_present": bool(transport_snap["onebot_present"]),
                "onebot_connected": bool(transport_snap["onebot_connected"]),
                "consumer_started": consumer_started,
                "qzone_enabled": qzone_enabled,
                "publish_enabled": publish_enabled,
                "like_enabled": like_enabled,
                "comment_enabled": comment_enabled,
                "topic_auto_publish_ready": topic_auto_publish_ready,
                "credential_source": transport_snap["source"],
                "credential_state": transport_snap["state"],
                "credential_verified": transport_snap["state"] == "ready",
                "uin_masked": transport_snap["uin_masked"],
                "credential_reason": transport_snap["reason"],
                "auth_status": auth_status,
                "blocked_reason": blocked,
                "tool_registered": tool_registered,
                "tool_exposed": tool_exposed,
                "tool_omission_reason": omission_reason,
                "registered_actions": registered_actions,
                "exposed_actions": exposed_actions,
                "remediation": remediation,
            },
        }

    return probe


__all__ = ["qzone_capability_probe"]
