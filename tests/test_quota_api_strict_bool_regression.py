"""Regression tests: quota HTTP routes must only accept real JSON booleans for ``allow_http`` / ``force``.

Previously ``bool(body.get(...))`` coerced strings such as ``"false"`` / ``"0"`` into ``True``, so a
request could silently enable ``allow_http=True`` and walk past the SSRF / plain-HTTP gate in
``validate_target_url`` (or turn ``force: "false"`` into a forced refresh).
"""

from __future__ import annotations

import asyncio
import json
import sys
import types
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from companion_v2.model_gateway.quota import QuotaSettingsError


class _FakeQuery(dict):
    def getlist(self, key):
        return [self[key]] if key in self else []


class _FakeRequest:
    """Mutable request double: ``quota_api`` calls ``await request.body()``."""

    def __init__(self, *, body: dict | bytes | None = None, query: dict | None = None, username: str = "admin"):
        self.username = username
        self.query = _FakeQuery(query or {})
        self.path = "/api/plugin/page"
        self.path_params: dict = {}
        self.set_body(body)

    def set_body(self, body: dict | bytes | None) -> None:
        if isinstance(body, dict):
            self._body = json.dumps(body).encode("utf-8")
        elif isinstance(body, bytes):
            self._body = body
        else:
            self._body = b""

    async def body(self):
        return self._body


class _RecordingService:
    """QuotaWatchService double: records every call that reaches the service layer."""

    def __init__(self):
        self.calls: list[tuple[str, dict]] = []

    async def detect(self, **kwargs):
        self.calls.append(("detect", kwargs))
        return {"adapter_id": "newapi"}

    async def exchange_token(self, **kwargs):
        self.calls.append(("exchange_token", kwargs))
        return {"access_token": "tok", "user_id": "1"}

    async def refresh_all(self, **kwargs):
        self.calls.append(("refresh_all", kwargs))
        return None

    async def refresh_station(self, station_id, **kwargs):
        self.calls.append(("refresh_station", {"station_id": station_id, **kwargs}))
        return None

    def get_dashboard_payload(self, **kwargs):
        return {}

    def method_names(self) -> list[str]:
        return [name for name, _kwargs in self.calls]


def _outcome_response(result, *, message=""):
    if result.failure is not None:
        return {
            "status": "error",
            "message": result.failure.code,
            "reason": result.failure.reason,
            "data": {"code": result.failure.code},
        }
    return {"status": "ok", "message": message, "data": result.unwrap()}


def _astrbot_stubs():
    """Synthetic seams so ``astrbot_host.quota_api`` imports without the AstrBot SDK."""
    request = _FakeRequest()
    astrbot = types.ModuleType("astrbot")
    astrbot.__path__ = []
    astrbot_api = types.ModuleType("astrbot.api")
    astrbot_api.__path__ = []
    astrbot_web = types.ModuleType("astrbot.api.web")
    astrbot_web.request = request
    astrbot.api = astrbot_api
    astrbot_api.web = astrbot_web
    host_web_api = types.ModuleType("astrbot_host.web_api")
    host_web_api.outcome_response = _outcome_response
    return request, {
        "astrbot": astrbot,
        "astrbot.api": astrbot_api,
        "astrbot.api.web": astrbot_web,
        "astrbot_host.web_api": host_web_api,
    }


class QuotaStrictBoolRegressionTests(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.request, stubs = _astrbot_stubs()
        cls.enterClassContext(patch.dict(sys.modules, stubs))
        import astrbot_host.quota_api as quota_api

        cls.quota_api = quota_api
        cls.enterClassContext(patch.object(quota_api, "request", cls.request))

    def setUp(self):
        self.service = _RecordingService()
        controller = SimpleNamespace(runtime=SimpleNamespace(data_root="."))
        model_api = SimpleNamespace(controller=controller)

        async def fake_authorize(allow_query_keys=()):
            session = SimpleNamespace(application=SimpleNamespace(runtime=SimpleNamespace(data_root=".")))
            return session, None, None, None

        model_api._run_authorized_read = fake_authorize
        self.api = self.quota_api.QuotaWebEndpoints(model_api)
        self._service_patch = patch.object(self.api, "_service", lambda session: (self.service, SimpleNamespace(data_root=".")))
        self._service_patch.start()
        self.addCleanup(self._service_patch.stop)

    async def _post(self, method: str, body: dict | bytes):
        self.request.set_body(body)
        return await getattr(self.api, method)()

    # ---- allow_http on detect -------------------------------------------------

    async def test_detect_rejects_non_bool_allow_http_without_touching_service(self):
        for raw in ('"false"', '"0"', "1", "0", "[]", "null", '"true"', "{}"):
            with self.subTest(allow_http=raw):
                self.service.calls.clear()
                result = await self._post("detect", b'{"base_url": "http://127.0.0.1:3000", "allow_http": ' + raw.encode() + b"}")
                self.assertEqual(result["status"], "error")
                self.assertEqual(result["message"], "quota_request_invalid")
                self.assertEqual(result["data"]["code"], "quota_request_invalid")
                self.assertEqual(result["reason"], "allow_http 必须是布尔值")
                self.assertEqual(self.service.calls, [], "invalid allow_http must not reach service.detect")

    async def test_detect_rejects_legacy_string_false_that_used_to_enable_http(self):
        """The exact bypass from the hunt report: {"allow_http":"false"} used to pass allow_http=True."""
        result = await self._post("detect", '{"base_url": "http://127.0.0.1:3000", "allow_http": "false"}'.encode())
        self.assertEqual(result["message"], "quota_request_invalid")
        self.assertEqual(self.service.calls, [])

    async def test_detect_accepts_real_booleans_and_omitted_default(self):
        for body, expected in (
            ({"base_url": "https://relay.example.test"}, False),
            ({"base_url": "https://relay.example.test", "allow_http": False}, False),
            ({"base_url": "http://127.0.0.1:3000", "allow_http": True}, True),
        ):
            with self.subTest(body=body):
                self.service.calls.clear()
                result = await self._post("detect", body)
                self.assertEqual(result["status"], "ok")
                self.assertEqual(len(self.service.calls), 1)
                name, kwargs = self.service.calls[0]
                self.assertEqual(name, "detect")
                self.assertIs(kwargs["allow_http"], expected)

    # ---- allow_http on exchange_token -----------------------------------------------

    async def test_exchange_token_rejects_non_bool_allow_http_without_touching_service(self):
        for raw in ('"false"', '"0"', "1", "0", "[]", "null"):
            with self.subTest(allow_http=raw):
                self.service.calls.clear()
                payload = b'{"username": "u", "password": "p", "allow_http": ' + raw.encode() + b"}"
                result = await self._post("exchange_token", payload)
                self.assertEqual(result["status"], "error")
                self.assertEqual(result["message"], "quota_request_invalid")
                self.assertEqual(result["reason"], "allow_http 必须是布尔值")
                self.assertEqual(self.service.calls, [], "invalid allow_http must not reach service.exchange_token")

    async def test_exchange_token_accepts_real_booleans_and_omitted_default(self):
        for body, expected in (
            ({"username": "u", "password": "p"}, False),
            ({"username": "u", "password": "p", "allow_http": False}, False),
            ({"username": "u", "password": "p", "allow_http": True}, True),
        ):
            with self.subTest(body=body):
                self.service.calls.clear()
                result = await self._post("exchange_token", body)
                self.assertEqual(result["status"], "ok")
                self.assertEqual([name for name, _kwargs in self.service.calls], ["exchange_token"])
                self.assertIs(self.service.calls[0][1]["allow_http"], expected)

    # ---- force on refresh -----------------------------------------------------------

    async def test_refresh_rejects_non_bool_force_without_touching_service(self):
        for raw in ('"false"', '"true"', '"0"', "0", "1", "[]", "null", "{}"):
            with self.subTest(force=raw):
                self.service.calls.clear()
                result = await self._post("refresh", b'{"force": ' + raw.encode() + b"}")
                self.assertEqual(result["status"], "error")
                self.assertEqual(result["message"], "quota_request_invalid")
                self.assertEqual(result["reason"], "force 必须是布尔值")
                self.assertEqual(self.service.calls, [], "invalid force must not reach the refresh path")

    async def test_refresh_accepts_real_booleans_and_omitted_default(self):
        for body, expected in (
            ({}, True),
            ({"force": True}, True),
            ({"force": False}, False),
        ):
            with self.subTest(body=body):
                self.service.calls.clear()
                result = await self._post("refresh", body)
                self.assertEqual(result["status"], "ok")
                self.assertEqual([name for name, _kwargs in self.service.calls], ["refresh_all"])
                self.assertIs(self.service.calls[0][1]["force"], expected)

    async def test_refresh_with_station_id_still_validates_force_before_dispatch(self):
        self.service.calls.clear()
        result = await self._post("refresh", {"station_id": "syuan", "force": "false"})
        self.assertEqual(result["message"], "quota_request_invalid")
        self.assertEqual(self.service.calls, [])

    # ---- helper contract --------------------------------------------------------------

    def test_strict_bool_helper_contract(self):
        helper = self.quota_api._strict_bool
        self.assertIs(helper({}, "allow_http", False), False)
        self.assertIs(helper({}, "force", True), True)
        self.assertIs(helper({"allow_http": True}, "allow_http", False), True)
        self.assertIs(helper({"allow_http": False}, "allow_http", True), False)
        for bad in ("false", "0", 0, 1, None, [], {}, 1.0):
            with self.subTest(bad=bad):
                with self.assertRaises(QuotaSettingsError) as error:
                    helper({"allow_http": bad}, "allow_http", False)
                self.assertEqual(error.exception.code, "quota_request_invalid")
                self.assertEqual(error.exception.reason, "allow_http 必须是布尔值")


if __name__ == "__main__":
    unittest.main()
