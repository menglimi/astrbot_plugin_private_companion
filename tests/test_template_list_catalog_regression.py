"""Regression: template_list stays a single real leaf entry with visible subfield aliases.

``cep_v2_activity_grants`` and ``l2d_hotkeys`` are dynamic array settings (``template_list``).
They must remain single real leaf entries in ``search_catalog.py`` and ``audit_search_coverage.py``
(preserving parent title/hint and accurate ``bool_count``), while harvesting visible template
names and subfield labels/keys into ``aliases`` (skipping ``invisible: true`` children).
"""

from __future__ import annotations

import json
from pathlib import Path
import unittest

from astrbot_host.search_catalog import (
    CONF_SCHEMA_PATH,
    WEBUI_EXPOSED_SECTIONS,
    _template_list_aliases,
    build_search_catalog,
    build_static_cold_search_catalog,
)
from tools.audit_search_coverage import _independent_walk_leaves


REPO_ROOT = Path(__file__).resolve().parents[1]
GENERATED_CATALOG = REPO_ROOT / "pages" / "陪伴小屋" / "search-catalog.generated.js"


class TemplateListCatalogRegressionTests(unittest.TestCase):
    def test_cep_v2_activity_grants_stays_single_leaf_with_subfield_aliases(self) -> None:
        catalog = build_search_catalog()
        entries = [item for item in catalog["plugin_config"] if item["path"].startswith("cep_v2_activity_grants")]
        self.assertEqual([item["path"] for item in entries], ["cep_v2_activity_grants"])
        entry = entries[0]
        self.assertEqual(entry["type"], "template_list")
        for expected_alias in (
            "授权读取私聊角色活动",
            "扩展注册 ID",
            "extension_id",
            "私聊参与者 ID",
            "user_id",
            "角色 ID",
            "role_id",
            "限定窗口 ID（可选）",
            "window_id",
        ):
            self.assertIn(expected_alias, entry["aliases"])

    def test_live_l2d_hotkeys_stays_single_leaf_with_subfield_aliases_and_accurate_bool_count(self) -> None:
        static_catalog = build_static_cold_search_catalog()
        live = next(ext for ext in static_catalog["native_extensions"] if ext["id"] == "live")
        l2d_entries = [item for item in live["items"] if item["path"].startswith("l2d_hotkeys")]
        self.assertEqual([item["path"] for item in l2d_entries], ["l2d_hotkeys"])
        l2d = l2d_entries[0]
        self.assertEqual(l2d["type"], "template_list")
        self.assertEqual(l2d["label"], "Live2D 表情按键条目")
        for expected_alias in ("表情名称", "name", "标签名", "tag", "VTS 热键 ID/名称", "hotkey_id", "持续时间（秒）", "duration"):
            self.assertIn(expected_alias, l2d["aliases"])
        self.assertEqual(live["field_count"], len(live["items"]))
        self.assertEqual(live["bool_count"], sum(1 for item in live["items"] if item["type"] == "bool"))

        generated_text = GENERATED_CATALOG.read_text(encoding="utf-8")
        self.assertIn('"path":"cep_v2_activity_grants"', generated_text)
        self.assertIn('"path":"l2d_hotkeys"', generated_text)
        self.assertNotIn('"path":"l2d_hotkeys.name"', generated_text)

    def test_template_list_aliases_skip_invisible_children_and_templates(self) -> None:
        node = {
            "type": "template_list",
            "templates": {
                "hidden_tpl": {
                    "name": "隐藏模板",
                    "invisible": True,
                    "items": {"secret_field": {"description": "隐藏字段", "type": "string"}},
                },
                "visible_tpl": {
                    "name": "可见模板",
                    "items": {
                        "invisible_child": {"description": "不应收录", "type": "string", "invisible": True},
                        "visible_child": {"description": "可见子字段", "type": "string"},
                    },
                },
            },
        }
        aliases = _template_list_aliases(node)
        self.assertEqual(aliases, ["可见模板", "可见子字段", "visible_child"])

    def test_audit_walker_matches_catalog_for_template_list(self) -> None:
        schema = json.loads(CONF_SCHEMA_PATH.read_text(encoding="utf-8-sig"))
        expected = {
            leaf["path"]
            for leaf in _independent_walk_leaves(
                schema,
                require_type=False,
                expose_invisible_sections=WEBUI_EXPOSED_SECTIONS,
            )
        }
        actual = {item["path"] for item in build_search_catalog()["plugin_config"]}
        self.assertEqual(expected, actual)
        self.assertIn("cep_v2_activity_grants", expected)


if __name__ == "__main__":
    unittest.main()
