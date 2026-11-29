"""Keep the QQ Zone session alive without a human, and say so when it is not.

页面上「刷新凭据」是一次**手动**重试：它绕过退避，也不管上一次失败了几次。这一层
补的是另一半——**没人点的时候**：凭据坏了就按 ``companion_v2/qzone/credential.py``
的梯子（1 分钟 → 24 小时）自己重取，恢复正常后回到 5 分钟一次的体检；连续失败
跨过一个新的档位时，私聊管理员一句话，恢复时补一句"已恢复"。

三条边界，和 ``private_notice`` 保持一致：

* **只读凭据，不碰业务**：这里只调 ``transport.credential(refresh=True)``，不刷
  空间、不发说说、不写账本；真正的动作仍走原有链路与授权。
* **不打印任何凭据**：日志只写次数、下次间隔与布尔位；发给管理员的那句话只带
  掩码账号，不带 cookie / skey / 请求体。
* **不重放**：发消息失败就是没发出去，记一条 warning，不补发、不循环重试。
"""

from __future__ import annotations

import asyncio
import logging

from companion_v2.capabilities.privacy import is_core
from companion_v2.foundation.refs import ScopeKind
from companion_v2.qzone.credential import CredentialWatch, disconnect_message, recovered_message

from .private_notice import send_text_notice
from .qzone_life_publish import QzoneLifePublisher
from .recalls import NativeNoticeRoute


logger = logging.getLogger(__name__)

# 凭据新鲜时多久体检一次。与 QzoneHttpClient 的 credential_ttl_seconds 同档：
# 缓存过期后再问一次宿主，正好覆盖"OneBot 悄悄换了会话"这种情况。
SUCCESS_CHECK_SECONDS = 300.0
# 扩展没装、宿主没跑起来、或刚启动还没有 session 时的空转间隔。
IDLE_SECONDS = 60.0
REASON_LIMIT = 160

def _short_reason(error) -> str:
    return {
        "qzone_credential_missing": "平台未返回可用凭据",
        "qzone_credential_invalid": "当前凭据缺少必要信息",
    }.get(getattr(error, "code", ""), "凭据暂不可用")


class QzoneCredentialWatch:
    """One background loop per plugin instance; safe to start before a session exists."""

    def __init__(self, controller, *, notify_admin=True, sleep=asyncio.sleep):
        self.controller = controller
        self._sleep = sleep
        self._notify_admin = notify_admin
        self._watch = CredentialWatch()
        self._stopped = False
        self._task = None
        self._active_service = None
        self._destination = None

    # -- lifecycle -------------------------------------------------------------------

    def start(self):
        if self._task is None and not self._stopped:
            self._task = asyncio.create_task(self.run(), name="companion:qzone-credentials")
        return self

    async def close(self):
        self.stop()
        task, self._task = self._task, None
        if task is not None:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    def stop(self) -> None:
        """Ask the loop to finish after the current cycle."""
        self._stopped = True

    @property
    def state(self) -> CredentialWatch:
        return self._watch

    async def run(self) -> None:
        while not self._stopped:
            try:
                delay = await self._cycle()
            except asyncio.CancelledError:
                raise
            except Exception as error:  # noqa: BLE001 - 一轮出错不能带走整个任务
                logger.warning("V2 qzone credential.watch: status=error error_type=%s",
                               type(error).__name__)
                delay = IDLE_SECONDS
            if self._stopped:
                return
            await self._sleep(max(1.0, float(delay)))

    # -- one cycle -------------------------------------------------------------------

    async def _cycle(self) -> float:
        session = getattr(self.controller, "session", None)
        application = getattr(session, "application", None)
        service = getattr(application, "qzone", None)
        if service is None or getattr(application, "state", "") != "running":
            # 没装扩展、或运行档还没起来：这不是"凭据坏了"，不该发通知。
            return IDLE_SECONDS
        transport = getattr(service, "transport", None)
        if transport is None or not hasattr(transport, "credential"):
            return IDLE_SECONDS
        at = self.controller.now()
        enabled, destination = await asyncio.to_thread(self._policy, session, transport, at)
        if self.controller.session is not session:
            return IDLE_SECONDS
        if self._active_service is not service or not enabled:
            self._watch = CredentialWatch()
            self._active_service = service if enabled else None
        self._destination = (session, destination) if destination is not None else None
        if not enabled:
            return IDLE_SECONDS
        try:
            await transport.credential(refresh=True)
        except Exception as error:
            if self.controller.session is session:
                return await self._failed(transport, error)
            return IDLE_SECONDS
        if self.controller.session is not session:
            return IDLE_SECONDS
        return await self._recovered()

    async def _failed(self, transport, error) -> float:
        self._watch = self._watch.failed()
        delay = self._watch.next_delay_seconds()
        step = self._watch.pending_step()
        notified = False
        if step is not None:
            notified = await self._notify(transport, error, delay)
            if notified:
                self._watch = self._watch.noticed(step)
        logger.info("V2 qzone credential.watch: status=failed failures=%s next_in=%s notified=%s",
                    self._watch.failures, int(delay), notified)
        return float(delay)

    async def _recovered(self) -> float:
        failures = self._watch.failures
        self._watch = CredentialWatch()
        if failures > 0:
            delivered = await self._send(recovered_message(failures=failures))
            logger.info("V2 qzone credential.watch: status=recovered failures=%s notified=%s",
                        failures, delivered)
        return SUCCESS_CHECK_SECONDS

    # -- telling the administrator ---------------------------------------------------

    async def _notify(self, transport, error, delay) -> bool:
        if self._destination is None:
            return False
        state = getattr(transport, "last_credential_state", None) or {}
        masked = state.get("uin_masked", "") if isinstance(state, dict) else ""
        masked = masked if isinstance(masked, str) and "*" in masked else ""
        text = disconnect_message(watch=self._watch, reason=_short_reason(error),
                                  uin_masked=masked, delay_seconds=delay)
        return await self._send(text)

    def _policy(self, session, transport, at):
        application = session.application
        read = application.qzone_settings.read
        enabled = False
        for context in QzoneLifePublisher._target_contexts(session, at):
            try:
                if read(context, at).get("enabled") is not True:
                    continue
                enabled = True
                if self._notify_admin and self._route(session, context, transport) is not None:
                    return True, context
            except (AttributeError, ValueError, OSError, RuntimeError):
                continue
        return enabled, None

    @staticmethod
    def _route(session, context, transport):
        scope = context.scope
        if (scope.kind is not ScopeKind.PRIVATE or not scope.native_scope_id.isdigit()
                or not is_core(session.application.runtime, context.actor.subject)):
            return None
        connection = getattr(transport, "_connection", None)
        if not callable(connection):
            return None
        client = session.bridge.client(scope)
        if client is None or client is not connection():
            return None
        peer = scope.native_scope_id
        return NativeNoticeRoute(platform_id=scope.platform, bot_id=scope.bot_id, login=scope.account_id,
                                 kind=ScopeKind.PRIVATE, sender=peer, peer=peer,
                                 session_id=scope.session_id, client=client)

    async def _send(self, text) -> bool:
        if self._destination is None:
            return False
        session, context = self._destination
        if self.controller.session is not session:
            return False
        try:
            route = await asyncio.to_thread(self._route, session, context, session.application.qzone.transport)
            if route is None or self.controller.session is not session:
                return False
            receipt = await send_text_notice(self.controller, route, text=text)
        except Exception as error:
            logger.warning("V2 qzone credential.watch: status=notice_failed error_type=%s",
                           type(error).__name__)
            return False
        delivered = isinstance(receipt, dict) and receipt.get("state") == "delivered"
        if not delivered:
            logger.info("V2 qzone credential.watch: status=notice_skipped reason=%s",
                        (receipt or {}).get("reason", "unknown") if isinstance(receipt, dict) else "unknown")
        return delivered


__all__ = ["IDLE_SECONDS", "QzoneCredentialWatch", "SUCCESS_CHECK_SECONDS"]
