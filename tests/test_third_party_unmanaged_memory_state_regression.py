"""Regression: setup health recognizes third_party_unmanaged memory state (#pageattr-1).

The backend memory_owner reports ``state="third_party_unmanaged"`` when LivingMemory/Hindsight/MemOS
is active but 「我会牢牢记住你」 is not owning memory. ``_health_document`` used to fall through to
the generic warn branch, telling the user to install 「我会牢牢记住你」 even though a third-party
memory plugin already took over.
"""

from __future__ import annotations

from types import SimpleNamespace as NS
import unittest

from astrbot_host.setup_api import SetupWebAPI
from companion_v2.adapters.astrbot.memory_owner import (
    REASON_THIRD_PARTY_UNMANAGED,
    read_memory_companion_status,
)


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
    def _third_party_status(self):
        lm_star = NS(
            name="astrbot_plugin_livingmemory",
            module_path="data.plugins.astrbot_plugin_livingmemory.main",
            root_dir_name="astrbot_plugin_livingmemory",
            activated=True,
        )
        return read_memory_companion_status(NS(get_all_stars=lambda: [lm_star]))

    def test_third_party_unmanaged_memory_status_is_ok_without_install_warning(self):
        status = self._third_party_status()
        self.assertEqual(status["state"], REASON_THIRD_PARTY_UNMANAGED)
        self.assertEqual(status["external_name"], "LivingMemory")

        health, check = _health_for(status)
        self.assertEqual(check["status"], "ok")
        self.assertIn("第三方记忆插件", check["summary"])
        self.assertIn("LivingMemory", check["summary"])
        self.assertNotIn("强烈建议安装", check["summary"])
        self.assertNotIn("当前仅启用轻量内置记忆", check["summary"])
        self.assertEqual(health["memory_companion"]["state"], REASON_THIRD_PARTY_UNMANAGED)
        self.assertEqual(health["memory_companion"]["external_name"], "LivingMemory")

    def test_third_party_unmanaged_without_external_name_uses_generic_fallback(self):
        _, check = _health_for({"state": "third_party_unmanaged", "external_name": ""})
        self.assertEqual(check["status"], "ok")
        self.assertIn("第三方记忆插件", check["summary"])
        self.assertNotIn("强烈建议安装", check["summary"])

    def test_missing_and_external_other_memory_states_keep_existing_classification(self):
        _, missing = _health_for({"state": "missing"})
        self.assertEqual(missing["status"], "warn")
        self.assertIn("强烈建议安装", missing["summary"])

        _, external = _health_for({"state": "external_other", "external_name": "LivingMemory"})
        self.assertEqual(external["status"], "ok")
        self.assertIn("外部记忆插件", external["summary"])
        self.assertIn("LivingMemory", external["summary"])


if __name__ == "__main__":
    unittest.main()
