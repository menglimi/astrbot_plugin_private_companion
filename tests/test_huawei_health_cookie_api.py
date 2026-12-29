"""A missing required cookie keeps its specific reason in the panel response."""

from threading import get_ident
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

from astrbot_host.huawei_health import api as huawei_api
from astrbot_host.huawei_health.api import HuaweiHealthWebAPI
from companion_v2.execution.models import TaskError
from astrbot_host.huawei_health.vendor.hw_auth import HuaweiAuthError


class FakeService:
    async def import_cookie(self, text, fields):
        raise HuaweiAuthError("缺少必要的 cookie：CASTGC、sid。请把六项都填上，或改用整段 JSON 导出。")


class HuaweiCookieImportResponseTests(unittest.IsolatedAsyncioTestCase):
    async def test_scoped_login_verification_accepts_the_dashboard_window_fields(self):
        api = HuaweiHealthWebAPI(controller=object())
        service = AsyncMock()
        api._service = AsyncMock(return_value=service)
        for action, field, value in (("submit_sms", "code", "123456"), ("submit_trust", "choice", "later")):
            api._json_body = AsyncMock(return_value={"target_id": "private", "role_id": "role", field: value})
            getattr(service, action).return_value = {"state": "SUBMITTING"}
            response = await getattr(api, action)()
            self.assertEqual(response["status"], "ok")
            getattr(service, action).assert_awaited_once_with(value)

    async def test_missing_cookie_reason_is_not_collapsed_into_a_generic_failure(self):
        api = HuaweiHealthWebAPI(controller=object())

        async def json_body():
            return {"json": '[{"name":"CASLOGINSITE","value":"1"}]', "fields": {}}

        async def service():
            return FakeService()

        api._json_body = json_body
        api._selected_scope = lambda body: ("target-a", "role-a")
        api._service = service

        response = await api.import_cookie()
        self.assertEqual(response["status"], "error")
        self.assertEqual(response["message"], "huawei_health_cookie_invalid")
        self.assertIn("CASTGC", response["reason"])
        self.assertEqual(response["data"]["code"], "huawei_health_cookie_invalid")


    async def test_dashboard_permission_lookup_runs_on_worker_and_precedes_service(self):
        loop_thread = get_ident()
        runtime = object()
        api = HuaweiHealthWebAPI(
            controller=SimpleNamespace(_terminated=False, runtime=runtime, now=lambda: "test-time"),
        )

        def denied(actual_runtime, username, observed_at):
            self.assertIs(actual_runtime, runtime)
            self.assertEqual(username, "test-operator")
            self.assertEqual(observed_at, "test-time")
            self.assertNotEqual(get_ident(), loop_thread)
            raise TaskError("denied", "Access denied")

        service = AsyncMock()
        request = SimpleNamespace(username="test-operator")
        with patch.object(huawei_api, "request", request), \
                patch.object(api, "_authorize", side_effect=denied) as authorize, \
                patch.object(huawei_api, "ensure_huawei_health_service", service):
            with self.assertRaises(TaskError) as rejected:
                await api._service()
        self.assertEqual(rejected.exception.code, "denied")
        authorize.assert_called_once()
        service.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
