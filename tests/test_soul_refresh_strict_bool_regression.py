"""Regression tests for strict boolean validation in SoulWebAPI.refresh_profile."""

from __future__ import annotations

import json
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from tests import astrbot_data_root as _astrbot_data_root  # noqa: F401
import astrbot_host.soul_api as soul_api
import astrbot_host.web_api as web_api
from astrbot_host.soul_api import SoulWebAPI


class _FakeRequest:
    def __init__(self, body: dict):
        self._raw = json.dumps(body, ensure_ascii=False).encode("utf-8")

    async def body(self):
        return self._raw


class SoulRefreshStrictBoolTests(unittest.IsolatedAsyncioTestCase):
    def _make_api(self):
        api = object.__new__(SoulWebAPI)
        api.controller = SimpleNamespace()
        api._authenticate = AsyncMock(return_value=SimpleNamespace())
        api._resolve_session_and_context_sync = MagicMock(
            side_effect=AssertionError("session must not be resolved on invalid boolean input")
        )
        return api

    async def test_refresh_profile_rejects_non_bool_force_and_use_llm(self):
        for field in ("force", "use_llm"):
            for bad in ("false", "0", 1, 0, None, []):
                with self.subTest(field=field, bad=bad):
                    api = self._make_api()
                    payload = {"edit_token": "tok-1", field: bad}
                    with (
                        patch.object(soul_api, "request", _FakeRequest(payload)),
                        patch.object(web_api, "outcome_response", side_effect=lambda o: o),
                    ):
                        outcome = await api.refresh_profile()
                    self.assertFalse(outcome.is_success)
                    self.assertEqual(outcome.failure.code, "soul_profile_refresh_invalid")
                    api._resolve_session_and_context_sync.assert_not_called()

    async def test_refresh_profile_accepts_strict_booleans_and_proceeds_to_context_resolution(self):
        api = self._make_api()
        sentinel_error = RuntimeError("resolved_after_bool_check")
        api._resolve_session_and_context_sync = MagicMock(side_effect=sentinel_error)
        with (
            patch.object(soul_api, "request", _FakeRequest({"edit_token": "tok-1", "force": False, "use_llm": False})),
            patch.object(web_api, "outcome_response", side_effect=lambda o: o),
        ):
            with self.assertRaises(RuntimeError) as caught:
                await api.refresh_profile()
        self.assertIs(caught.exception, sentinel_error)
        api._resolve_session_and_context_sync.assert_called_once()


if __name__ == "__main__":
    unittest.main()
