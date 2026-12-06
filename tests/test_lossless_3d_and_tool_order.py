"""Unit tests for lossless 3D toggle preferences, deterministic tool ordering, and literal None dedup."""

from __future__ import annotations

import ast
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, patch

from astrbot_host.page_api import PageWebAPI
from tests.test_main_no_reply import ENTRY as PLUGIN_MAIN


ROOT = Path(__file__).resolve().parents[1]


class PrivateDeliveryDedupLiteralNoneTests(unittest.TestCase):
    def test_literal_none_null_and_blank_message_ids_are_never_swallowed_by_dedup(self):
        plugin = object.__new__(PLUGIN_MAIN.PrivateCompanionV2StagingPlugin)
        target = NS(target_id="wechat:private:u-1")
        for raw_id in (None, "", "   ", "None", "none", " NONE ", "null", "NULL"):
            ev1 = NS(message_obj=NS(message_id=raw_id))
            ev2 = NS(message_obj=NS(message_id=raw_id))
            self.assertFalse(plugin._private_delivery_duplicate(ev1, target), f"first failed for {raw_id!r}")
            self.assertFalse(plugin._private_delivery_duplicate(ev2, target), f"second swallowed for {raw_id!r}")
        real1 = NS(message_obj=NS(message_id="msg-real-42"))
        real2 = NS(message_obj=NS(message_id=" msg-real-42 "))
        self.assertFalse(plugin._private_delivery_duplicate(real1, target))
        self.assertTrue(plugin._private_delivery_duplicate(real2, target))


class ToolOrderCacheGuardAndDisplayPrefsTests(unittest.IsolatedAsyncioTestCase):
    async def test_stabilize_request_tool_order_sorts_deterministically_without_touching_system_prompt(self):
        plugin = object.__new__(PLUGIN_MAIN.PrivateCompanionV2StagingPlugin)
        sys_prompt = "STATIC_SYSTEM_PROMPT_FOR_CACHE_GUARD"
        before_hash = hashlib.sha256(sys_prompt.encode("utf-8")).hexdigest()
        req = NS(
            system_prompt=sys_prompt,
            func_tool=NS(tools=[NS(name="z_tool"), NS(name="a_tool"), NS(name="m_tool")]),
        )
        shared = req.func_tool
        await plugin.stabilize_companion_request_tool_order(NS(), req)
        self.assertEqual([t.name for t in req.func_tool.tools], ["a_tool", "m_tool", "z_tool"])
        self.assertEqual([t.name for t in shared.tools], ["z_tool", "a_tool", "m_tool"])
        self.assertEqual(hashlib.sha256(req.system_prompt.encode("utf-8")).hexdigest(), before_hash)

    async def test_display_preferences_optional_lite_room_3d_round_trip(self):
        with TemporaryDirectory(prefix="companion-display-lite3d-") as tmp:
            ctrl = NS(data_root=Path(tmp), _terminated=False)
            api = PageWebAPI(ctrl)
            prefs = {
                "appearance": {"theme": "courtyard", "density": "standard", "radius": "standard",
                               "typeScale": "m", "motion": "full"},
                "followLight": False,
                "largeText": False,
                "liteRoom3D": True,
            }
            req = NS(
                username="admin",
                plugin_name="astrbot_plugin_private_companion",
                query={},
                body=AsyncMock(return_value=json.dumps(prefs).encode("utf-8")),
            )
            with patch("astrbot_host.page_api.request", req):
                saved = await api.save_display_preferences()
            self.assertEqual(saved["status"], "ok")
            self.assertEqual(saved["data"]["preferences"]["liteRoom3D"], True)

            req_bad = NS(
                username="admin",
                plugin_name="astrbot_plugin_private_companion",
                query={},
                body=AsyncMock(return_value=json.dumps({**prefs, "liteRoom3D": "yes"}).encode("utf-8")),
            )
            with patch("astrbot_host.page_api.request", req_bad):
                rejected = await api.save_display_preferences()
            self.assertEqual(rejected["data"]["code"], "display_preferences_invalid")


class CompanionV2AstPurityTests(unittest.TestCase):
    def test_companion_v2_has_zero_host_imports(self):
        violations = []
        for path in sorted((ROOT / "companion_v2").rglob("*.py")):
            rel = path.relative_to(ROOT).as_posix()
            in_astrbot_adapter = rel.startswith("companion_v2/adapters/astrbot/")
            forbidden = {"astrbot_host"} if in_astrbot_adapter else {"astrbot", "astrbot_host"}
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=rel)
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        if alias.name.split(".")[0] in forbidden:
                            violations.append((rel, node.lineno, alias.name))
                elif isinstance(node, ast.ImportFrom):
                    if (node.module or "").split(".")[0] in forbidden:
                        violations.append((rel, node.lineno, node.module))
        self.assertEqual(violations, [])


if __name__ == "__main__":
    unittest.main()
