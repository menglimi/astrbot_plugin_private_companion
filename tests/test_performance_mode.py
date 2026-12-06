"""Legacy performance.enabled config is ignored and never drops management routes."""

from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import json
import unittest

from astrbot_host.multi_api import MultiHostWebAPI
from astrbot_host.role_paths import HOST_PREFIX
from companion_v2.storage.tuning_config import normalize_tuning_config, resolve_performance_plan


class PerformanceModeRemovalTests(unittest.TestCase):
    def test_official_schema_renames_section_and_removes_ui_hiding_enabled_switch(self):
        schema = json.loads(
            (Path(__file__).resolve().parents[1] / "_conf_schema.json").read_text(encoding="utf-8")
        )
        self.assertEqual(next(iter(schema)), "performance")
        self.assertEqual(schema["performance"]["description"], "性能调优")
        self.assertNotIn("enabled", schema["performance"]["items"])
        self.assertEqual(schema["performance"]["items"]["profile"]["default"], "auto")
        self.assertTrue(schema["performance"]["items"]["profile"]["invisible"])
        self.assertTrue(schema["performance"]["items"]["overrides"]["invisible"])

    def test_legacy_performance_enabled_key_is_silently_ignored_by_tuning_config(self):
        legacy_cfg = {"performance": {"enabled": True, "profile": "balanced", "overrides": {"reader_pool_size": 3}}}
        profile, overrides = normalize_tuning_config(legacy_cfg)
        self.assertEqual(profile, "balanced")
        self.assertEqual(overrides, {"reader_pool_size": 3})
        plan = resolve_performance_plan(legacy_cfg)
        payload = plan.to_payload()
        self.assertNotIn("lite_page", payload)
        self.assertEqual(payload["profile"], "balanced")

    def test_legacy_performance_enabled_true_still_registers_all_management_routes(self):
        class Context:
            def __init__(self):
                self.registered_web_apis = []

            def register_web_api(self, route, handler, methods, description):
                self.registered_web_apis.append((route, handler, methods, description))

        with TemporaryDirectory(prefix="companion-perf-routes-") as tmp:
            controller = SimpleNamespace(
                config={"performance": {"enabled": True, "profile": "auto"}},
                context=Context(),
                data_root=Path(tmp),
            )
            api = MultiHostWebAPI(controller)
            api.target_inventory = lambda refresh_routes=False: []
            api.register()
            routes = [row[0] for row in controller.context.registered_web_apis]
            self.assertIn(HOST_PREFIX + "/status", routes)
            self.assertNotIn(HOST_PREFIX + "/performance", routes)
            self.assertTrue(any(route.endswith("/performance/tuning") for route in routes))
            self.assertGreater(len(routes), 20)


if __name__ == "__main__":
    unittest.main()
