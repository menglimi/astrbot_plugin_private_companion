"""Regression: setup health and page memory-companion handle third_party_unmanaged honestly.

When a third-party memory plugin (e.g. LivingMemory) is active in ``auto`` mode without
explicit handoff (``owner == "self"``), V2 built-in memory is still injecting alongside it.
Both ``SetupWebAPI`` and ``PageWebAPI`` must report ``third_party_unmanaged`` as a
non-blocking coexistence ``warn`` guiding the user to ``memory.ownership_mode =
external_passthrough``, and transition cleanly to ``external_other`` (``ok``) once the
active role's ``memory.ownership_mode`` is switched to ``external_passthrough``.
"""

from __future__ import annotations

import asyncio
import json
from contextlib import nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, patch

from astrbot_host.page_api import PageWebAPI
from astrbot_host.setup_api import SetupWebAPI, resolve_readonly_health_context
from companion_v2.adapters.astrbot import memory_owner
from companion_v2.adapters.astrbot.memory_owner import (
    REASON_THIRD_PARTY_UNMANAGED,
    read_memory_companion_status,
)


PLUGIN_NAME = "astrbot_plugin_private_companion"


def _living_memory_context():
    lm_star = NS(
        name="astrbot_plugin_livingmemory",
        module_path="data.plugins.astrbot_plugin_livingmemory.main",
        root_dir_name="astrbot_plugin_livingmemory",
        activated=True,
    )
    return NS(get_all_stars=lambda: [lm_star])


def _health_for(memory_companion):
    api = SetupWebAPI.__new__(SetupWebAPI)
    api.controller = NS(session=None, last_session=None, session_topology=None, settings=None, config={})
    api._status_document = lambda *, username="": {
        "binding": {}, "binding_confirmed": False, "prepared": False,
        "host": {}, "model": {}, "memory_companion": memory_companion,
    }
    health = api._health_document(username="")
    check = next(item for item in health["checks"] if item["id"] == "memory")
    return health, check


class ThirdPartyUnmanagedSetupHealthTests(unittest.TestCase):
    def test_third_party_unmanaged_is_coexistence_warn_guiding_to_external_passthrough(self):
        status = read_memory_companion_status(_living_memory_context())
        self.assertEqual(status["state"], REASON_THIRD_PARTY_UNMANAGED)
        self.assertEqual(status["owner"], "self")
        self.assertEqual(status["external_name"], "LivingMemory")

        health, check = _health_for(status)
        self.assertEqual(check["status"], "warn")
        self.assertIn("LivingMemory", check["summary"])
        self.assertIn("external_passthrough", check["summary"])
        self.assertNotIn("强烈建议安装", check["summary"])
        self.assertNotIn("第三方记忆插件〈LivingMemory〉接管", check["summary"])
        self.assertEqual(health["memory_companion"]["state"], REASON_THIRD_PARTY_UNMANAGED)

    def test_third_party_unmanaged_without_external_name_uses_generic_fallback(self):
        _, check = _health_for({"state": "third_party_unmanaged", "external_name": ""})
        self.assertEqual(check["status"], "warn")
        self.assertIn("external_passthrough", check["summary"])
        self.assertNotIn("强烈建议安装", check["summary"])

    def test_missing_and_external_other_keep_existing_classification(self):
        _, missing = _health_for({"state": "missing"})
        self.assertEqual(missing["status"], "warn")
        self.assertIn("强烈建议安装", missing["summary"])

        _, external = _health_for({"state": "external_other", "external_name": "LivingMemory"})
        self.assertEqual(external["status"], "ok")
        self.assertIn("外部记忆插件", external["summary"])
        self.assertIn("LivingMemory", external["summary"])

    def test_setup_api_honors_active_role_ownership_mode_external_passthrough(self):
        mode = {"value": "auto"}
        target = NS(key="win-1")
        memory_ctx = NS(
            _ownership_settings=lambda ctx: {"memory.ownership_mode": mode["value"]},
            ownership=lambda: {"owner": "self", "reason": "owner_module_absent", "module": "", "provider": "", "display_name": ""},
        )
        session = NS(
            profile=NS(target=target),
            application=NS(memory=NS(context=memory_ctx)),
        )
        api = SetupWebAPI.__new__(SetupWebAPI)
        api.controller = NS(
            context=_living_memory_context(),
            session=session,
            last_session=None,
            _multi_host=False,
            data_root=None,
        )

        unmanaged = api._memory_companion_document()
        self.assertEqual(unmanaged["state"], "third_party_unmanaged")
        self.assertEqual(unmanaged["owner"], "self")

        mode["value"] = "external_passthrough"
        delegated = api._memory_companion_document()
        self.assertEqual(delegated["state"], "external_other")
        self.assertEqual(delegated["owner"], "external")
        self.assertEqual(delegated["external_name"], "LivingMemory")


class ThirdPartyUnmanagedPageApiTests(unittest.IsolatedAsyncioTestCase):
    async def test_page_memory_companion_transitions_to_external_other_on_external_passthrough(self):
        mode = {"value": "auto"}
        target = NS(key="win-1")
        memory_ctx = NS(
            _ownership_settings=lambda ctx: {"memory.ownership_mode": mode["value"]},
            ownership=lambda: {"owner": "self", "reason": "owner_module_absent", "module": "", "provider": "", "display_name": ""},
        )
        session = NS(
            profile=NS(target=target),
            application=NS(memory=NS(context=memory_ctx)),
        )
        with TemporaryDirectory(prefix="companion-mc-unmanaged-") as tmp:
            controller = NS(
                data_root=Path(tmp),
                _terminated=False,
                _multi_host=False,
                session=session,
                last_session=None,
                context=_living_memory_context(),
            )
            api = PageWebAPI(controller)
            req = NS(username="administrator", plugin_name=PLUGIN_NAME, query={}, body=AsyncMock(return_value=b"{}"))
            with patch("astrbot_host.page_api.request", req):
                res_auto = await api.memory_companion()
                self.assertEqual(res_auto["status"], "ok")
                self.assertEqual(res_auto["data"]["state"], "third_party_unmanaged")
                self.assertEqual(res_auto["data"]["owner"], "self")

                mode["value"] = "external_passthrough"
                res_pass = await api.memory_companion()
                self.assertEqual(res_pass["status"], "ok")
                self.assertEqual(res_pass["data"]["state"], "external_other")
                self.assertEqual(res_pass["data"]["owner"], "external")
                self.assertEqual(res_pass["data"]["external_name"], "LivingMemory")

    async def test_page_memory_companion_multi_host_handles_none_data_root_off_event_loop(self):
        self.assertIn("resolve_session_memory_companion_status", memory_owner.__all__)
        mode = {"value": "auto"}
        loop_thread = threading.current_thread()
        observed_threads = []
        resolved_target = NS(key="multi-win-1")

        def _read_ownership(ctx):
            self.assertIs(ctx, resolved_target)
            return {"memory.ownership_mode": mode["value"]}

        memory_ctx = NS(
            _ownership_settings=_read_ownership,
            ownership=lambda: {"owner": "self", "reason": "owner_module_absent", "module": "", "provider": "", "display_name": ""},
        )
        session = NS(
            profile=NS(target=NS(key="single-fallback")),
            application=NS(memory=NS(context=memory_ctx)),
        )
        controller = NS(
            data_root=None,
            _terminated=False,
            _multi_host=True,
            session=session,
            last_session=None,
            context=_living_memory_context(),
            authority=None,
            settings=None,
            runtime=None,
        )
        api = PageWebAPI(controller)
        req = NS(username="administrator", plugin_name=PLUGIN_NAME, query={}, body=AsyncMock(return_value=b"{}"))

        def _fake_resolve(ctrl, sess, binding):
            observed_threads.append(threading.current_thread())
            self.assertIs(ctrl, controller)
            self.assertIs(sess, session)
            self.assertEqual(binding, {})
            return resolved_target

        with (
            patch("astrbot_host.page_api.request", req),
            patch("astrbot_host.setup_api.resolve_readonly_health_context", side_effect=_fake_resolve),
        ):
            res_auto = await api.memory_companion()
            self.assertEqual(res_auto["status"], "ok")
            self.assertEqual(res_auto["data"]["state"], "third_party_unmanaged")
            self.assertEqual(res_auto["data"]["owner"], "self")
            self.assertFalse(res_auto["data"]["hint_dismissed"])

            mode["value"] = "external_passthrough"
            res_pass = await api.memory_companion()
            self.assertEqual(res_pass["status"], "ok")
            self.assertEqual(res_pass["data"]["state"], "external_other")
            self.assertEqual(res_pass["data"]["owner"], "external")
            self.assertEqual(res_pass["data"]["external_name"], "LivingMemory")

        self.assertEqual(len(observed_threads), 2)
        self.assertTrue(all(t is not loop_thread for t in observed_threads),
                        "multi-host readonly health resolution must run off the event loop")

        # Also exercise real resolve_readonly_health_context directly when authority/runtime are absent.
        self.assertIsNone(resolve_readonly_health_context(controller, session, {}))
        controller.runtime = NS(read_snapshot=lambda: nullcontext())
        self.assertIsNone(resolve_readonly_health_context(controller, session, {}))


if __name__ == "__main__":
    unittest.main()
