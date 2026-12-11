"""Send an opted-in driver fault notice through its configured native account."""

from __future__ import annotations

import asyncio
import logging
import re

from companion_v2.foundation.refs import ScopeKind

from .diagnostic_recipient import DiagnosticRecipientStore
from .private_notice import send_private_notice
from .recalls import NativeNoticeRoute


logger = logging.getLogger(__name__)


async def notify_host_fault(controller, session, detail):
    if controller.config.get("host_fault_notice_enabled") is not True:
        return
    if controller.session is not session or controller._terminated:
        return

    store = DiagnosticRecipientStore(controller.data_root)
    saved = await asyncio.to_thread(store.read)
    targets = await controller.proactive_diagnostic_targets()
    if saved is None and len(targets) == 1:
        target = targets[0]
    else:
        target = next((target for target in targets if store.identity(target) == saved), None)
    if target is None:
        logger.info("[CompanionV2] 宿主故障通知已跳过，未选定可用的核心管理员私聊")
        return

    bridge = session.bridge
    account = bridge.accounts.get((target.platform_id, target.account_id))
    if account is None or account.bot_id != target.bot_id:
        return
    lease = bridge.connections.acquire(account)
    platform_name = lease.platform.meta().name
    peer = target.participant_id
    if platform_name != "aiocqhttp":
        peer = await asyncio.to_thread(controller._configured_private_session, *target.route_key)
    if not peer or controller._terminated or controller.session is not session or session.application.state != "faulted":
        return
    bridge.connections.assert_current(lease)

    code = str(detail.get("code") or "")
    if not re.fullmatch(r"[a-z][a-z0-9_]{0,127}", code):
        code = "host_dispatch_failed"
    error_type = str(detail.get("error_type") or "")
    label = f"（{error_type}）" if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,63}", error_type) else ""
    text = (
        f"陪伴宿主的后台循环已用尽自动恢复次数，陪伴功能暂停。错误码 {code}{label}。"
        "请在「陪伴小屋 → 账号与会话」查看状态，检查 AstrBot 日志并修正原因后重新启动宿主。"
    )
    route = NativeNoticeRoute(
        kind=ScopeKind.PRIVATE, platform_id=target.platform_id, bot_id=target.bot_id,
        login=target.account_id, sender=target.participant_id, peer=peer,
        session_id=peer, client=lease.client, platform=lease.platform,
        platform_name=platform_name, connection_lease=lease, connections=bridge.connections,
    )
    receipt = await send_private_notice(controller, None, text=text, route=route)
    if receipt.get("state") != "delivered":
        logger.warning("[CompanionV2] 宿主故障通知未确认投递")
