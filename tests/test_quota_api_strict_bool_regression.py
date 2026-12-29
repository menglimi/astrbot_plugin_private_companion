"""Regression tests for strict boolean validation in QuotaWebEndpoints."""

from __future__ import annotations

import json
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from tests import astrbot_data_root as _astrbot_data_root  # noqa: F401
import astrbot_host.quota_api as quota_api
from astrbot_host.quota_api import QuotaWebEndpoints


class _FakeRequest:
    def __init__(self, body: dict):
        self._raw = json.dumps(body, ensure_ascii=False).encode("utf-8")

    async def body(self):
        return self._raw


class QuotaApiStrictBoolTests(unittest.IsolatedAsyncioTestCase):
    def _make_endpoints(self):
        service = SimpleNamespace(
            detect=AsyncMock(return_value={"kind": "newapi"}),
            exchange_token=AsyncMock(return_value={"token": "tok"}),
            upsert_station=MagicMock(
                return_value=(SimpleNamespace(id="st-1", enabled=True), [], {}, "next-tok")
            ),
            invalidate_upstream_logs=MagicMock(),
            refresh_station=AsyncMock(),
            refresh_all=AsyncMock(),
            get_dashboard_payload=MagicMock(return_value={"stations": []}),
        )
        model_api = SimpleNamespace(
            controller=SimpleNamespace(runtime=SimpleNamespace(data_root=".")),
            _run_authorized_read=AsyncMock(return_value=(SimpleNamespace(), None, None, None)),
        )
        endpoints = QuotaWebEndpoints(model_api)
        endpoints._service = MagicMock(return_value=(service, SimpleNamespace(data_root=".")))
        endpoints._sync_live_balance_port = MagicMock()
        endpoints._response = staticmethod(lambda outcome: outcome)
        return endpoints, service

    async def test_detect_rejects_non_bool_allow_http_before_resolving_service(self):
        for bad in ("false", "0", 1, None, []):
            with self.subTest(bad=bad):
                endpoints, service = self._make_endpoints()
                with patch.object(quota_api, "request", _FakeRequest({"base_url": "http://127.0.0.1:3000", "allow_http": bad})):
                    outcome = await endpoints.detect()
                self.assertFalse(outcome.is_success)
                self.assertEqual(outcome.failure.code, "quota_request_invalid")
                endpoints._service.assert_not_called()
                service.detect.assert_not_awaited()

    async def test_exchange_token_rejects_non_bool_allow_http_before_resolving_service(self):
        for bad in ("false", "0", 1, None):
            with self.subTest(bad=bad):
                endpoints, service = self._make_endpoints()
                with patch.object(quota_api, "request", _FakeRequest({"base_url": "http://127.0.0.1:3000", "allow_http": bad})):
                    outcome = await endpoints.exchange_token()
                self.assertFalse(outcome.is_success)
                self.assertEqual(outcome.failure.code, "quota_request_invalid")
                endpoints._service.assert_not_called()
                service.exchange_token.assert_not_awaited()

    async def test_save_station_rejects_non_bool_probe_after_save_before_mutating_state(self):
        for bad in ("false", "0", 0, 1, None):
            with self.subTest(bad=bad):
                endpoints, service = self._make_endpoints()
                payload = {"edit_token": "tok", "station": {"id": "st-1"}, "probe_after_save": bad}
                with patch.object(quota_api, "request", _FakeRequest(payload)):
                    outcome = await endpoints.save_station()
                self.assertFalse(outcome.is_success)
                self.assertEqual(outcome.failure.code, "quota_request_invalid")
                endpoints._service.assert_not_called()
                service.upsert_station.assert_not_called()
                service.refresh_station.assert_not_awaited()

        endpoints, service = self._make_endpoints()
        with patch.object(
            quota_api,
            "request",
            _FakeRequest({"edit_token": "tok", "station": {"id": "st-1"}, "probe_after_save": False}),
        ):
            outcome = await endpoints.save_station()
        self.assertTrue(outcome.is_success)
        service.upsert_station.assert_called_once()
        service.refresh_station.assert_not_awaited()

    async def test_refresh_rejects_non_bool_force_before_resolving_service(self):
        for bad in ("false", "0", 1, None):
            with self.subTest(bad=bad):
                endpoints, service = self._make_endpoints()
                with patch.object(quota_api, "request", _FakeRequest({"force": bad})):
                    outcome = await endpoints.refresh()
                self.assertFalse(outcome.is_success)
                self.assertEqual(outcome.failure.code, "quota_request_invalid")
                endpoints._service.assert_not_called()
                service.refresh_all.assert_not_awaited()

        endpoints, service = self._make_endpoints()
        with patch.object(quota_api, "request", _FakeRequest({"force": False})):
            outcome = await endpoints.refresh()
        self.assertTrue(outcome.is_success)
        service.refresh_all.assert_awaited_once()
        self.assertIs(service.refresh_all.await_args.kwargs["force"], False)


if __name__ == "__main__":
    unittest.main()
