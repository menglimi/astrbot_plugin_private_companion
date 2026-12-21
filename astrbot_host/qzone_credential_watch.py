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
import inspect
import logging
import time

from companion_v2.capabilities.privacy import is_core
from companion_v2.foundation.refs import ScopeKind
from companion_v2.qzone.credential import CredentialWatch, disconnect_message, recovered_message

from .private_notice import send_text_notice
from .qzone_client import (BACKGROUND_ACTION_TIMEOUT_SECONDS, BACKGROUND_PROBE_BUDGET_SECONDS,
                           bot_ws_ready)
from .qzone_life_publish import QzoneLifePublisher
from .recalls import NativeNoticeRoute


logger = logging.getLogger(__name__)

# 凭据新鲜时多久体检一次。与 QzoneHttpClient 的 credential_ttl_seconds 同档：
# 缓存过期后再问一次宿主，正好覆盖"OneBot 悄悄换了会话"这种情况。
SUCCESS_CHECK_SECONDS = 300.0
# 扩展没装、宿主没跑起来、或反向 WS 尚未连上时的空转间隔。
IDLE_SECONDS = 60.0
# 启动或反向 WS 刚建立时的静默宽限窗口：允许协议端完成初始化，不计数、不告警。
STARTUP_GRACE_SECONDS = 90.0
# 2-strike 告警防抖：首次抖动静默短重试，连续失败满 2 次后再私聊告警。
ALERT_AFTER_FAILURES = 2
FIRST_RETRY_SECONDS = 30.0
WATCH_PROBE_BUDGET_SECONDS = BACKGROUND_PROBE_BUDGET_SECONDS
WATCH_ACTION_TIMEOUT_SECONDS = BACKGROUND_ACTION_TIMEOUT_SECONDS
REASON_LIMIT = 160


def _short_reason(error) -> str:
    return {
        "qzone_credential_missing": "平台未返回可用凭据",
        "qzone_credential_invalid": "当前凭据缺少必要信息",
        "qzone_credential_timeout": "协议端响应超时，稍后重试",
    }.get(getattr(error, "code", ""), "凭据暂不可用")


def _accepts_kwarg(func, name: str) -> bool:
    try:
        params = inspect.signature(func).parameters
    except (TypeError, ValueError):
        return False
    if name in params:
        return True
    return any(param.kind is inspect.Parameter.VAR_KEYWORD for param in params.values())


class QzoneCredentialWatch:
    """One background loop per plugin instance; safe to start before a session exists."""

    def __init__(
        self,
        controller,
        *,
        notify_admin=True,
        sleep=asyncio.sleep,
        clock=time.monotonic,
        startup_grace_seconds=STARTUP_GRACE_SECONDS,
        alert_after_failures=ALERT_AFTER_FAILURES,
        first_retry_seconds=FIRST_RETRY_SECONDS,
        probe_budget_seconds=WATCH_PROBE_BUDGET_SECONDS,
        action_timeout_seconds=WATCH_ACTION_TIMEOUT_SECONDS,
    ):
        self.controller = controller
        self._sleep = sleep
        self._clock = clock
        self._notify_admin = notify_admin
        self._startup_grace_seconds = max(0.0, float(startup_grace_seconds))
        self._alert_after_failures = max(1, int(alert_after_failures))
        self._first_retry_seconds = max(1.0, float(first_retry_seconds))
        self._probe_budget_seconds = max(1.0, float(probe_budget_seconds))
        self._action_timeout_seconds = max(1.0, float(action_timeout_seconds))
        self._watch = CredentialWatch()
        self._unknown_delivery_guard: tuple[int, int] | None = None
        self._stopped = False
        self._task = None
        self._active_service = None
        self._destination = None
        self._boot_monotonic = float(self._clock())
        self._grace_started_at = self._boot_monotonic
        self._grace_cleared = False
        self._ws_ready = True
        self._last_seen_success_monotonic = 0.0
        try:
            setattr(controller, "_qzone_credential_watch", self)
        except Exception:
            pass

    # -- lifecycle -------------------------------------------------------------------

    def start(self):
        if self._task is None and not self._stopped:
            self._task = asyncio.create_task(self.run(), name="companion:qzone-credentials")
        return self

    async def close(self):
        self.stop()
        if getattr(self.controller, "_qzone_credential_watch", None) is self:
            try:
                setattr(self.controller, "_qzone_credential_watch", None)
            except Exception:
                pass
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

    def note_manual_refresh_success(self, *, at_monotonic: float | None = None) -> None:
        """Silently reset failure state after a manual WebUI credential refresh."""
        stamp = float(self._clock()) if at_monotonic is None else float(at_monotonic)
        self._watch = CredentialWatch()
        self._unknown_delivery_guard = None
        self._grace_cleared = True
        if stamp > self._last_seen_success_monotonic:
            self._last_seen_success_monotonic = stamp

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

    def _in_startup_grace(self) -> bool:
        if self._grace_cleared or self._startup_grace_seconds <= 0.0:
            return False
        if self._grace_started_at is None:
            self._grace_started_at = float(self._clock())
        return (float(self._clock()) - self._grace_started_at) < self._startup_grace_seconds

    @staticmethod
    def _transport_ws_ready(transport, *, self_id: str = "") -> bool:
        ready_check = getattr(transport, "is_transport_ready", None)
        if callable(ready_check):
            if self_id and _accepts_kwarg(ready_check, "self_id"):
                return bool(ready_check(self_id=self_id))
            return bool(ready_check())
        connection = getattr(transport, "_connection", None)
        if callable(connection):
            manual_text = getattr(transport, "_manual_text", None)
            if callable(manual_text) and manual_text():
                return True
            return bot_ws_ready(connection(), self_id=self_id)
        return True

    def _sync_external_success(self, transport) -> float | None:
        """Observe manual or foreground refreshes and silently clear any failure streak."""
        raw = getattr(transport, "last_success_monotonic", 0.0)
        try:
            transport_ok_at = float(raw or 0.0)
        except (TypeError, ValueError):
            transport_ok_at = 0.0
        if transport_ok_at <= 0.0 or transport_ok_at <= self._last_seen_success_monotonic:
            return None
        self._last_seen_success_monotonic = transport_ok_at
        self._grace_cleared = True
        if self._watch.failures > 0 or self._watch.notified_step >= 0:
            self._watch = CredentialWatch()
            self._unknown_delivery_guard = None
            logger.info("V2 qzone credential.watch: status=synced_external_success")
        now = float(self._clock())
        elapsed = now - transport_ok_at
        if 0.0 <= elapsed < SUCCESS_CHECK_SECONDS:
            return max(1.0, SUCCESS_CHECK_SECONDS - elapsed)
        return None

    async def _probe_credential(self, transport, *, self_id: str = ""):
        credential_fn = transport.credential
        kwargs = {"refresh": True}
        if _accepts_kwarg(credential_fn, "budget_seconds"):
            kwargs["budget_seconds"] = self._probe_budget_seconds
        if _accepts_kwarg(credential_fn, "action_timeout_seconds"):
            kwargs["action_timeout_seconds"] = self._action_timeout_seconds
        if self_id and _accepts_kwarg(credential_fn, "self_id"):
            kwargs["self_id"] = self_id
        return await credential_fn(**kwargs)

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
        enabled, destination, account_id = await asyncio.to_thread(self._policy, session, transport, at)
        if self.controller.session is not session:
            return IDLE_SECONDS
        if self._active_service is not service or not enabled:
            switched = self._active_service is not None and self._active_service is not service
            self._watch = CredentialWatch()
            self._unknown_delivery_guard = None
            self._active_service = service if enabled else None
            self._grace_cleared = False
            if switched or not enabled:
                self._grace_started_at = float(self._clock())
        self._destination = (session, destination) if destination is not None else None
        if not enabled:
            return IDLE_SECONDS
        if not self._transport_ws_ready(transport, self_id=account_id):
            # 反向 WS 尚未连接时不探测、不计数，等连接建立后重新进入启动宽限期。
            self._ws_ready = False
            self._grace_started_at = None
            logger.info("V2 qzone credential.watch: status=ws_waiting")
            return IDLE_SECONDS
        if not self._ws_ready:
            self._ws_ready = True
            self._grace_cleared = False
            self._grace_started_at = float(self._clock())
        synced_delay = self._sync_external_success(transport)
        if synced_delay is not None:
            return synced_delay
        try:
            await self._probe_credential(transport, self_id=account_id)
        except Exception as error:
            if self.controller.session is session:
                return await self._failed(transport, error)
            return IDLE_SECONDS
        if self.controller.session is not session:
            return IDLE_SECONDS
        return await self._recovered(transport)

    async def _failed(self, transport, error) -> float:
        if self._in_startup_grace():
            now = float(self._clock())
            remaining = max(0.0, self._startup_grace_seconds - (now - float(self._grace_started_at or now)))
            delay = min(self._first_retry_seconds, max(5.0, remaining)) if remaining > 0 else self._first_retry_seconds
            logger.info("V2 qzone credential.watch: status=startup_grace remaining=%s error_code=%s",
                        int(remaining), getattr(error, "code", "unknown"))
            return float(delay)
        self._watch = self._watch.failed()
        if self._watch.failures < self._alert_after_failures:
            delay = float(self._first_retry_seconds)
            logger.info("V2 qzone credential.watch: status=failed_debounced failures=%s next_in=%s error_code=%s",
                        self._watch.failures, int(delay), getattr(error, "code", "unknown"))
            return delay
        delay = self._watch.next_delay_seconds()
        step = self._watch.pending_step(min_failures=self._alert_after_failures)
        notified = False
        delivery_unknown = False
        guard = self._unknown_delivery_guard
        same_unknown_rung = (
            guard is not None
            and step == guard[0]
            and self._watch.failures > guard[1]
        )
        if step is not None and not same_unknown_rung:
            notified, delivery_unknown = await self._notify(transport, error, delay)
            if notified:
                self._watch = self._watch.noticed(step)
                self._unknown_delivery_guard = None
            elif delivery_unknown:
                # Avoid re-sending on the exact same failure rung without marking noticed,
                # so recovery never sends an orphan "已恢复" notice when disconnect was unconfirmed.
                self._unknown_delivery_guard = (step, self._watch.failures)
        logger.info("V2 qzone credential.watch: status=failed failures=%s next_in=%s notified=%s delivery_unknown=%s error_code=%s",
                    self._watch.failures, int(delay), notified, delivery_unknown, getattr(error, "code", "unknown"))
        return float(delay)

    async def _recovered(self, transport=None) -> float:
        previous = self._watch
        self._watch = CredentialWatch()
        self._unknown_delivery_guard = None
        self._grace_cleared = True
        now = float(self._clock())
        raw_ok = getattr(transport, "last_success_monotonic", 0.0) if transport is not None else 0.0
        try:
            transport_ok = float(raw_ok or 0.0)
        except (TypeError, ValueError):
            transport_ok = 0.0
        self._last_seen_success_monotonic = max(self._last_seen_success_monotonic, transport_ok, now)
        if previous.failures > 0 and previous.notified_step >= 0:
            delivered, _delivery_unknown = await self._send_detail(recovered_message(failures=previous.failures))
            logger.info("V2 qzone credential.watch: status=recovered failures=%s notified=%s",
                        previous.failures, delivered)
        elif previous.failures > 0:
            logger.info("V2 qzone credential.watch: status=recovered_silent failures=%s", previous.failures)
        return SUCCESS_CHECK_SECONDS

    # -- telling the administrator ---------------------------------------------------

    async def _notify(self, transport, error, delay) -> tuple[bool, bool]:
        if self._destination is None:
            return False, False
        state = getattr(transport, "last_credential_state", None) or {}
        masked = state.get("uin_masked", "") if isinstance(state, dict) else ""
        masked = masked if isinstance(masked, str) and "*" in masked else ""
        text = disconnect_message(watch=self._watch, reason=_short_reason(error),
                                  uin_masked=masked, delay_seconds=delay)
        return await self._send_detail(text)

    def _policy(self, session, transport, at):
        application = session.application
        read = application.qzone_settings.read
        enabled = False
        account_id = ""
        connection = getattr(transport, "_connection", None)
        selected_client = connection() if callable(connection) else None
        for context in QzoneLifePublisher._target_contexts(session, at):
            try:
                if read(context, at).get("enabled") is not True:
                    continue
                enabled = True
                candidate_id = str(getattr(getattr(context, "scope", None), "account_id", "") or "").strip()
                if self._notify_admin and self._route(session, context, transport) is not None:
                    return True, context, candidate_id if candidate_id.isdecimal() else ""
                if (not account_id and candidate_id.isdecimal()
                        and (not callable(connection) or (
                            selected_client is not None and session.bridge.client(context.scope) is selected_client
                        ))):
                    account_id = candidate_id
            except (AttributeError, ValueError, OSError, RuntimeError):
                continue
        return enabled, None, account_id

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
        delivered, _delivery_unknown = await self._send_detail(text)
        return delivered

    async def _send_detail(self, text) -> tuple[bool, bool]:
        if self._destination is None:
            return False, False
        session, context = self._destination
        if self.controller.session is not session:
            return False, False
        try:
            route = await asyncio.to_thread(self._route, session, context, session.application.qzone.transport)
            if route is None or self.controller.session is not session:
                return False, False
            receipt = await send_text_notice(self.controller, route, text=text)
        except Exception as error:
            logger.warning("V2 qzone credential.watch: status=notice_failed error_type=%s",
                           type(error).__name__)
            return False, False
        delivered = isinstance(receipt, dict) and receipt.get("state") == "delivered"
        delivery_unknown = isinstance(receipt, dict) and bool(receipt.get("delivery_unknown"))
        if not delivered:
            logger.info("V2 qzone credential.watch: status=notice_skipped reason=%s error_type=%s delivery_unknown=%s",
                        (receipt or {}).get("reason", "unknown") if isinstance(receipt, dict) else "unknown",
                        (receipt or {}).get("error_type", "") if isinstance(receipt, dict) else "",
                        delivery_unknown)
        return delivered, delivery_unknown


__all__ = [
    "ALERT_AFTER_FAILURES",
    "FIRST_RETRY_SECONDS",
    "IDLE_SECONDS",
    "QzoneCredentialWatch",
    "STARTUP_GRACE_SECONDS",
    "SUCCESS_CHECK_SECONDS",
    "WATCH_ACTION_TIMEOUT_SECONDS",
    "WATCH_PROBE_BUDGET_SECONDS",
]
