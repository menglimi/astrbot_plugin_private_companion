"""Regression: template_list subfields must enter the search catalog and the audit gate.

P2-03 (S4-01): ``cep_v2_activity_grants`` is a ``template_list`` whose 4 row
subfields (``templates.activity_reader.items``) were previously hidden behind a
pseudo leaf. Both the catalog walker and the audit's independent walker now
flatten ``templates.*.items`` symmetrically.
"""

from __future__ import annotations

import json
from pathlib import Path
import unittest

from astrbot_host.search_catalog import (
    CONF_SCHEMA_PATH,
    WEBUI_EXPOSED_SECTIONS,
    build_search_catalog,
    build_static_cold_search_catalog,
)
from tools.audit_search_coverage import _independent_walk_leaves


REPO_ROOT = Path(__file__).resolve().parents[1]
GENERATED_CATALOG = REPO_ROOT / "pages" / "陪伴小屋" / "search-catalog.generated.js"
CEP_CHILDREN = {
    "cep_v2_activity_grants.extension_id",
    "cep_v2_activity_grants.user_id",
    "cep_v2_activity_grants.role_id",
    "cep_v2_activity_grants.window_id",
}
LIVE_TEMPLATE_CHILDREN = {
    "l2d_hotkeys.name",
    "l2d_hotkeys.tag",
    "l2d_hotkeys.enabled",
    "l2d_hotkeys.hotkey_id",
    "l2d_hotkeys.description",
    "l2d_hotkeys.duration",
    "l2d_hotkeys.release_after_duration",
}


def _expected_template_list_children(schema: dict) -> set[str]:
    """Reference expansion: template_list children that are visible in the UI."""
    paths: set[str] = set()

    def visit(node: dict, prefix: str = "", root_section: str = "") -> None:
        for key, raw in node.items():
            if not isinstance(raw, dict):
                continue
            dotted = f"{prefix}.{key}" if prefix else key
            section = root_section or key
            if raw.get("invisible") is True and section not in WEBUI_EXPOSED_SECTIONS:
                continue
            field_type = raw.get("type")
            if field_type == "template_list" and isinstance(raw.get("templates"), dict):
                for template in raw["templates"].values():
                    if not isinstance(template, dict) or not isinstance(template.get("items"), dict):
                        continue
                    for child_key, child_raw in template["items"].items():
                        if isinstance(child_raw, dict) and child_raw.get("invisible") is True:
                            continue
                        paths.add(f"{dotted}.{child_key}")
            elif field_type == "object" and isinstance(raw.get("items"), dict):
                visit(raw["items"], dotted, section)

    visit(schema)
    return paths


class TemplateListCatalogRegressionTests(unittest.TestCase):
    def test_plugin_schema_children_cover_cep_v2_activity_grants(self) -> None:
        catalog = build_search_catalog()
        paths = {item["path"] for item in catalog["plugin_config"]}
        self.assertTrue(CEP_CHILDREN <= paths, CEP_CHILDREN - paths)
        self.assertNotIn("cep_v2_activity_grants", paths)
        schema = json.loads(CONF_SCHEMA_PATH.read_text(encoding="utf-8-sig"))
        visible_template_children = _expected_template_list_children(schema)
        self.assertEqual(visible_template_children, CEP_CHILDREN)
        for child in sorted(visible_template_children):
            self.assertIn(child, paths)
        for item in catalog["plugin_config"]:
            self.assertNotEqual(item.get("type"), "template_list", item["path"])
            if item["path"] in CEP_CHILDREN:
                self.assertEqual(item["section"], "cep_v2_activity_grants")
                self.assertEqual(item["type"], "string")
                self.assertNotIn("current_value", item)

    def test_generated_static_catalog_contains_template_list_children(self) -> None:
        static_catalog = build_static_cold_search_catalog()
        generated_text = GENERATED_CATALOG.read_text(encoding="utf-8")
        for child in sorted(CEP_CHILDREN):
            self.assertIn(f'"path":"{child}"', generated_text)
        self.assertNotIn('"path":"cep_v2_activity_grants"', generated_text)
        static_paths = {item["path"] for item in static_catalog["plugin_config"]}
        self.assertTrue(CEP_CHILDREN <= static_paths, CEP_CHILDREN - static_paths)
        for child in sorted(LIVE_TEMPLATE_CHILDREN):
            self.assertIn(f'"path":"{child}"', generated_text)
        live = next(ext for ext in static_catalog["native_extensions"] if ext["id"] == "live")
        live_paths = {item["path"] for item in live["items"]}
        self.assertTrue(LIVE_TEMPLATE_CHILDREN <= live_paths, LIVE_TEMPLATE_CHILDREN - live_paths)
        self.assertEqual(live["field_count"], len(live["items"]))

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
        self.assertTrue(CEP_CHILDREN <= expected, CEP_CHILDREN - expected)
        self.assertNotIn("cep_v2_activity_grants", expected)

    def test_audit_walker_flattens_nested_template_items(self) -> None:
        schema = {
            "demo": {
                "type": "template_list",
                "templates": {
                    "first": {"items": {"alpha": {"type": "string"}, "shared": {"type": "string"}}},
                    "second": {"items": {"beta": {"type": "int"}, "shared": {"type": "string"}}},
                },
            },
            "plain": {"type": "string"},
        }
        leaves = _independent_walk_leaves(schema)
        self.assertEqual(
            [leaf["path"] for leaf in leaves],
            ["demo.alpha", "demo.shared", "demo.beta", "plain"],
        )


if __name__ == "__main__":
    unittest.main()
