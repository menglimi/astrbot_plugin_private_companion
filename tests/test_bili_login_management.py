"""扫码登录：出码、轮询、落盘、以及「没登过」这几种状态。

这一层不碰网络：B 站协议那半边在客户端里，这里测的是宿主侧的责任——票据不外泄、
成功后真的写进配置、过期了不留着死码、缺续期凭据时如实告诉人。
"""

import time
import unittest

from astrbot_host.native_extensions.bili.management import (
    LOGIN_TTL_SECONDS,
    _qr_data_uri,
    action,
    snapshot,
)
from companion_v2.execution.models import TaskError

SESSION = {"SESSDATA": "sd", "bili_jct": "jct", "DedeUserID": "4242",
           "REFRESH_TOKEN": "rt"}


class FakeConfig(dict):
    def __init__(self):
        super().__init__({"sessdata": "", "bili_jct": "", "refresh_token": "", "dede_user_id": ""})
        self.saves = 0

    def save_config(self):
        self.saves += 1


class FakeHost:
    def __init__(self, *, url="https://passport.bilibili.com/h5?key=abc", key="KEY",
                 poll=(0, "登录成功", dict(SESSION))):
        self.url, self.key, self.poll_result = url, key, poll
        self.polled = []

    async def _qr_login_generate(self):
        return self.url, self.key

    async def _qr_login_poll(self, key):
        self.polled.append(key)
        return self.poll_result


class FakeService:
    def __init__(self, host=None):
        self.host = host or FakeHost()
        self.config = FakeConfig()
        self.maintenance_starts = 0

    def ensure_host(self):
        return self.host

    def start_cookie_maintenance(self):
        self.maintenance_starts += 1


def allowed():
    """宿主的运行实例检查。测试里永远是「还是这一个」。"""


class LoginStartTests(unittest.IsolatedAsyncioTestCase):
    async def test_it_returns_a_png_data_uri_and_hides_the_login_key(self):
        service = FakeService()
        result = await action(service, "login_start", {}, allowed)
        self.assertEqual(result["status"], 86101)
        self.assertTrue(result["qr"].startswith("data:image/png;base64,"), result["qr"][:32])
        self.assertEqual(result["url"], service.host.url)
        # 票据留在服务对象上，不进响应——前端拿不到就没法重放过期登录
        self.assertNotIn("qrcode_key", result)
        self.assertEqual(service._bili_login["key"], "KEY")
        self.assertTrue(snapshot(service)["pending"])

    async def test_frontend_login_start_action_name_is_accepted(self):
        service = FakeService()
        result = await action(service, "bili_login_start", {}, allowed)
        self.assertEqual(result["status"], 86101)
        self.assertTrue(snapshot(service)["pending"])
        self.assertEqual(service.host.polled, [])

    async def test_frontend_login_poll_action_name_is_accepted(self):
        service = FakeService()
        await action(service, "bili_login_start", {}, allowed)
        result = await action(service, "bili_login_poll", {}, allowed)
        self.assertEqual(result["status"], 0)
        self.assertEqual(service.host.polled, ["KEY"])
        self.assertEqual(service.config["sessdata"], "sd")

    async def test_a_failed_generate_is_reported_not_swallowed(self):
        service = FakeService(FakeHost(url="", key=""))
        with self.assertRaises(TaskError) as caught:
            await action(service, "login_start", {}, allowed)
        self.assertEqual(caught.exception.code, "bili_login_unavailable")
        self.assertFalse(snapshot(service)["pending"])


class LoginPollTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.service = FakeService()
        await action(self.service, "login_start", {}, allowed)

    async def test_success_writes_every_credential_and_starts_renewal(self):
        result = await action(self.service, "login_poll", {}, allowed)
        self.assertEqual(result["status"], 0)
        self.assertEqual(self.service.config["sessdata"], "sd")
        self.assertEqual(self.service.config["bili_jct"], "jct")
        self.assertEqual(self.service.config["dede_user_id"], "4242")
        self.assertEqual(self.service.config["refresh_token"], "rt")
        self.assertEqual(self.service.config.saves, 1)
        # 有了 refresh_token 才值得挂续期
        self.assertEqual(self.service.maintenance_starts, 1)
        self.assertIsNone(self.service._bili_login)
        self.assertTrue(result["logged_in"])
        self.assertTrue(result["can_refresh"])
        self.assertEqual(self.service.host.polled, ["KEY"])

    async def test_waiting_for_confirmation_keeps_the_code(self):
        self.service.host.poll_result = (86090, "已扫码，请在手机上确认", {})
        result = await action(self.service, "login_poll", {}, allowed)
        self.assertEqual(result["status"], 86090)
        self.assertIn("确认", result["message"])
        self.assertEqual(self.service.config.saves, 0)
        self.assertIsNotNone(self.service._bili_login)

    async def test_an_expired_code_is_dropped(self):
        self.service.host.poll_result = (86038, "二维码已失效", {})
        await action(self.service, "login_poll", {}, allowed)
        self.assertIsNone(self.service._bili_login)

    async def test_polling_without_starting_is_refused(self):
        with self.assertRaises(TaskError) as caught:
            await action(FakeService(), "login_poll", {}, allowed)
        self.assertEqual(caught.exception.code, "bili_login_not_started")

    async def test_a_stale_pending_login_is_refused(self):
        self.service._bili_login["at"] = time.monotonic() - LOGIN_TTL_SECONDS - 1
        with self.assertRaises(TaskError) as caught:
            await action(self.service, "login_poll", {}, allowed)
        self.assertEqual(caught.exception.code, "bili_login_not_started")

    async def test_a_success_without_sessdata_is_refused(self):
        self.service.host.poll_result = (0, "登录成功", {"DedeUserID": "4242"})
        with self.assertRaises(TaskError) as caught:
            await action(self.service, "login_poll", {}, allowed)
        self.assertEqual(caught.exception.code, "bili_login_incomplete")
        self.assertEqual(self.service.config.saves, 0)
        self.assertEqual(self.service.maintenance_starts, 0)


class SurfaceTests(unittest.IsolatedAsyncioTestCase):
    async def test_an_unknown_action_is_rejected(self):
        with self.assertRaises(ValueError):
            await action(FakeService(), "logout_everything", {}, allowed)

    async def test_snapshot_reports_what_is_missing(self):
        service = FakeService()
        self.assertEqual(snapshot(service),
                         {"logged_in": False, "self_mid": "", "can_refresh": False, "pending": False})
        await action(service, "login_start", {}, allowed)
        await action(service, "login_poll", {}, allowed)
        self.assertEqual(snapshot(service),
                         {"logged_in": True, "self_mid": "4242", "can_refresh": True, "pending": False})

    async def test_a_session_without_a_refresh_token_says_so(self):
        service = FakeService()
        service.config["sessdata"] = "sd"
        self.assertEqual(snapshot(service)["can_refresh"], False)

    def test_an_empty_payload_makes_no_image(self):
        self.assertEqual(_qr_data_uri(""), "")
