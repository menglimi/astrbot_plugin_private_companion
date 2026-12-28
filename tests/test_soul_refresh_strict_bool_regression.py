"""Regression (#api-3): SoulWebAPI.refresh_profile must reject non-boolean force/use_llm.

``bool(data.get("force", False))`` / ``bool(data.get("use_llm", True))`` coerced
JSON strings such as ``"false"`` into ``True``: ``use_llm`` entered the offline
LLM branch (``_build_offline_llm_caller`` called) and ``force`` bypassed the
``manual_override_lock`` guard.  The handler now requires real JSON booleans and
maps any other type to its existing ``soul_profile_refresh_invalid`` envelope.

The test runs without the AstrBot SDK: ``astrbot.api.web`` and
``astrbot_host.web_api.outcome_response`` are replaced with minimal shims for
the duration of this test class only.
"""
from __future__ import annotations

import asyncio
from contextlib import contextmanager
from datetime import datetime, timezone
import json
import sys
import types
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

from companion_v2.role_work.soul_profile import PersonaSoulProfile, soul_profile_edit_token


def _outcome_response(result, *, message=""):
    if result.failure is not None:
        return {
            "status": "error",
            "message": result.failure.code,
            "reason": result.failure.reason,
            "data": {"code": result.failure.code},
        }
    return {"status": "ok", "message": message, "data": result.unwrap()}


class _FakeRequest:
    def __init__(self, raw: bytes):
        self._raw = raw
        self.query = {}
        self.username = "admin"

    async def body(self):
        return self._raw


class _FakeRuntime:
    def __init__(self):
        self.transactions = 0

    @contextmanager
    def transaction(self):
        self.transactions += 1
        yield self


class _FakeStore:
    def __init__(self):
        self.stored = None
        self.revision = 0
        self.saved = []
        self.get_calls = 0

    def get_with_revision(self, owner_key):
        self.get_calls += 1
        return self.stored, self.revision

    def _lookup_compiled_card(self, owner_key, persona_hash, persona_text="", role_id=""):
        return None

    def save_checked(self, owner_key, profile, expected_edit_token=None):
        self.saved.append(profile)
        return profile, self.revision + 1, None


class SoulRefreshStrictBoolTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        astrbot = types.ModuleType("astrbot")
        astrbot.__path__ = []
        astrbot_api = types.ModuleType("astrbot.api")
        astrbot_api.__path__ = []
        astrbot_web = types.ModuleType("astrbot.api.web")
        astrbot_web.request = SimpleNamespace(username="admin", query={})
        astrbot.api = astrbot_api
        astrbot_api.web = astrbot_web
        host_web_api = types.ModuleType("astrbot_host.web_api")
        host_web_api.outcome_response = _outcome_response
        stubs = {
            "astrbot": astrbot,
            "astrbot.api": astrbot_api,
            "astrbot.api.web": astrbot_web,
            "astrbot_host.web_api": host_web_api,
        }
        patcher = patch.dict(sys.modules, stubs)
        patcher.start()
        cls.addClassCleanup(patcher.stop)
        was_loaded = "astrbot_host.soul_api" in sys.modules
        import astrbot_host.soul_api as soul_api

        cls.soul_api = soul_api
        if not was_loaded:
            # Do not leave a shim-bound soul_api module behind for other tests.
            cls.addClassCleanup(sys.modules.pop, "astrbot_host.soul_api", None)

    def setUp(self):
        self.controller = SimpleNamespace(_terminated=False)
        self.api = self.soul_api.SoulWebAPI(self.controller)
        self.context = SimpleNamespace(
            scope=None,
            role_binding=SimpleNamespace(role=SimpleNamespace(subject_id="role-x")),
        )
        self.session = SimpleNamespace()
        self.runtime = _FakeRuntime()
        self.application = SimpleNamespace(
            configuration=None, runtime=self.runtime, now=lambda: datetime.now(timezone.utc),
        )
        self.store = _FakeStore()
        self.resolve_calls = []

        async def fake_auth():
            return SimpleNamespace(subject=SimpleNamespace(subject_id="dashboard:admin"))

        def fake_resolve(**kwargs):
            self.resolve_calls.append(kwargs)
            return self.session, self.application, self.context

        self.api._authenticate = fake_auth
        self.api._resolve_session_and_context_sync = fake_resolve
        self.api._store_for = lambda application: self.store

    def _token(self, stored, revision):
        owner_key = self.soul_api.soul_owner_key(context=self.context)
        return soul_profile_edit_token(
            owner_key, stored, revision, profile_enabled=False, config_revision=0,
        )

    def _call(self, payload):
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        builder = patch.object(
            self.soul_api, "_build_offline_llm_caller", return_value="offline-llm-caller",
        )
        extract = patch.object(
            self.soul_api, "extract_soul_profile_async", new_callable=AsyncMock,
            return_value=PersonaSoulProfile(role_id="role-x", source="llm"),
        )
        with patch.object(self.soul_api, "request", _FakeRequest(raw)), \
                builder as self.builder, extract as self.extract:
            return asyncio.run(self.api.refresh_profile())

    def test_non_boolean_force_and_use_llm_are_rejected_with_existing_error_code(self):
        # A matching edit_token proves the rejection comes from the boolean type
        # check itself, before any store lookup / offline LLM branch / extraction.
        token = self._token(None, 0)
        bad_payloads = [
            {"force": "false", "use_llm": "false", "edit_token": token},
            {"force": "false", "edit_token": token},
            {"use_llm": "false", "edit_token": token},
            {"force": "true", "use_llm": "true", "edit_token": token},
            {"force": 0, "use_llm": 0, "edit_token": token},
            {"force": 1, "edit_token": token},
            {"use_llm": 1, "edit_token": token},
            {"force": None, "edit_token": token},
            {"use_llm": None, "edit_token": token},
            {"force": [], "edit_token": token},
            {"use_llm": {}, "edit_token": token},
            {"force": "false", "use_llm": "false", "edit_token": "x"},
        ]
        for payload in bad_payloads:
            with self.subTest(payload=payload):
                self.store.get_calls = 0
                result = self._call(payload)
                self.assertEqual(result["status"], "error")
                self.assertEqual(result["message"], "soul_profile_refresh_invalid")
                # Rejected before any lookup / LLM branch / extraction.
                self.builder.assert_not_called()
                self.extract.assert_not_awaited()
                self.assertEqual(self.resolve_calls, [])
                self.assertEqual(self.store.get_calls, 0)

    def test_use_llm_false_still_skips_offline_llm_branch(self):
        result = self._call({"use_llm": False, "edit_token": self._token(None, 0)})
        self.assertEqual(result["status"], "ok")
        self.assertTrue(result["data"]["refreshed"])
        self.builder.assert_not_called()
        self.extract.assert_awaited_once()
        self.assertIsNone(self.extract.await_args.kwargs["llm_caller"])

    def test_use_llm_true_and_default_select_offline_llm_branch(self):
        token = self._token(None, 0)
        for payload in ({"use_llm": True, "edit_token": token}, {"edit_token": token}):
            with self.subTest(payload=payload):
                result = self._call(payload)
                self.assertEqual(result["status"], "ok")
                self.builder.assert_called_once_with(self.controller, self.session)
                self.extract.assert_awaited_once()
                self.assertEqual(self.extract.await_args.kwargs["llm_caller"], "offline-llm-caller")

    def test_force_false_and_default_honor_manual_override_lock(self):
        locked = PersonaSoulProfile(role_id="role-x", manual_override_lock=True, source="manual")
        self.store.stored = locked
        self.store.revision = 2
        token = self._token(locked, 2)
        for payload in (
            {"force": False, "use_llm": False, "edit_token": token},
            {"use_llm": False, "edit_token": token},
        ):
            with self.subTest(payload=payload):
                self.store.saved.clear()
                result = self._call(payload)
                self.assertEqual(result["status"], "ok")
                self.assertFalse(result["data"]["refreshed"])
                self.assertTrue(result["data"]["profile"]["manual_override_lock"])
                self.extract.assert_not_awaited()
                self.assertEqual(self.store.saved, [])

    def test_explicit_force_true_releases_manual_override_lock(self):
        locked = PersonaSoulProfile(role_id="role-x", manual_override_lock=True, source="manual")
        self.store.stored = locked
        self.store.revision = 2
        result = self._call({"force": True, "use_llm": False, "edit_token": self._token(locked, 2)})
        self.assertEqual(result["status"], "ok")
        self.assertTrue(result["data"]["refreshed"])
        self.extract.assert_awaited_once()
        self.assertEqual(len(self.store.saved), 1)
        self.assertFalse(self.store.saved[0].manual_override_lock)


if __name__ == "__main__":
    unittest.main()
