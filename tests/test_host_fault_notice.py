import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from astrbot_host.diagnostic_recipient import DiagnosticRecipientStore
from astrbot_host.host_fault_notice import notify_host_fault
from astrbot_host.multi_settings import PrivateTarget
from companion_v2.foundation.refs import ScopeKind


class HostFaultNoticeTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.target = PrivateTarget("admin", "tg-bot", "12", "bot-a", "201")
        self.account = SimpleNamespace(bot_id="bot-a")
        self.platform = SimpleNamespace(meta=lambda: SimpleNamespace(name="telegram"))
        self.connections = SimpleNamespace(
            acquire=Mock(return_value=SimpleNamespace(client=object(), platform=self.platform)),
            assert_current=Mock(),
        )
        self.session = SimpleNamespace(
            bridge=SimpleNamespace(accounts={("tg-bot", "12"): self.account}, connections=self.connections),
            application=SimpleNamespace(state="faulted"),
        )
        self.controller = SimpleNamespace(
            config={"host_fault_notice_enabled": True}, data_root=Path(temporary.name),
            session=self.session, _terminated=False, _configured_private_session=Mock(return_value="201"),
            proactive_diagnostic_targets=AsyncMock(return_value=[self.target]),
        )
        self.store = DiagnosticRecipientStore(self.controller.data_root)
        self.detail = {"code": "host_dispatch_failed", "error_type": "ValueError",
                       "location": "private upstream exception details"}
        sender = patch("astrbot_host.host_fault_notice.send_private_notice",
                       new_callable=AsyncMock, return_value={"state": "delivered"})
        self.send = sender.start()
        self.addCleanup(sender.stop)

    async def test_sends_through_the_pinned_admin_privately(self):
        await notify_host_fault(self.controller, self.session, self.detail)

        self.connections.acquire.assert_called_once_with(self.account)
        self.connections.assert_current.assert_called_once()
        self.send.assert_awaited_once()
        route = self.send.await_args.kwargs["route"]
        self.assertEqual((route.kind, route.platform_id, route.login, route.peer),
                         (ScopeKind.PRIVATE, "tg-bot", "12", "201"))
        self.assertIs(route.platform, self.platform)
        text = self.send.await_args.kwargs["text"]
        self.assertIn("host_dispatch_failed（ValueError）", text)
        self.assertNotIn("private upstream", text)

    async def test_does_not_send_without_opt_in_or_after_a_session_change(self):
        self.controller.config.clear()
        await notify_host_fault(self.controller, self.session, self.detail)
        self.controller.proactive_diagnostic_targets.assert_not_awaited()

        self.controller.config["host_fault_notice_enabled"] = True
        self.controller.session = object()
        await notify_host_fault(self.controller, self.session, self.detail)
        self.controller.proactive_diagnostic_targets.assert_not_awaited()
        self.send.assert_not_awaited()

    async def test_saved_recipient_is_revalidated_and_never_replaced_silently(self):
        self.store.write(self.store.identity(self.target))
        self.controller.proactive_diagnostic_targets.return_value = [
            PrivateTarget("other", "tg-bot", "12", "bot-a", "202")
        ]
        await notify_host_fault(self.controller, self.session, self.detail)
        self.send.assert_not_awaited()
        self.connections.acquire.assert_not_called()

    async def test_replaced_session_cannot_send_after_resolving_the_recipient(self):
        def configured_session(*_args):
            self.controller.session = object()
            return "201"

        self.controller._configured_private_session.side_effect = configured_session
        await notify_host_fault(self.controller, self.session, self.detail)
        self.send.assert_not_awaited()
