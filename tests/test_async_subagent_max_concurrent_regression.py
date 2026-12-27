"""P2-01 回归：runtime.async_subagent_max_concurrent 上限三处对齐为 8。

schema（_conf_schema.json）、host 后端（astrbot_host/settings.py、
companion_v2/execution/background_research.py）、host-options 页面与 API
（host-options-page.js / host_options_api.py）必须保持同一上限，避免
1–3 与 1–8 的上限漂移。
"""

from __future__ import annotations

import ast
import hashlib
import json
from pathlib import Path
import re
import unittest

from astrbot_host.settings import (
    ASYNC_SUBAGENT_MAX_CONCURRENT_MAX,
    ASYNC_SUBAGENT_MAX_CONCURRENT_MIN,
    DEFAULT_ASYNC_SUBAGENT_MAX_CONCURRENT,
    read_async_subagent_research_settings,
)
from companion_v2.execution.background_research import (
    BACKGROUND_RESEARCH_CONFIG_SPEC,
    CONFIG_KEY_MAX_CONCURRENT,
    MAX_CONCURRENT_PER_ROLE,
    MIN_CONCURRENT_PER_ROLE,
    BackgroundResearchConfig,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
EXPECTED_MAX = 8


def _read(relative: str) -> str:
    return (REPO_ROOT / relative).read_text(encoding="utf-8-sig")


def _schema_field() -> dict:
    schema = json.loads(_read("_conf_schema.json"))
    return schema["runtime"]["items"]["async_subagent_max_concurrent"]


def _api_spec() -> tuple:
    tree = ast.parse(_read("astrbot_host/host_options_api.py"))
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assign) or len(node.targets) != 1:
            continue
        target = node.targets[0]
        if not (isinstance(target, ast.Name) and target.id == "MODEL_RUNTIME_SPECS"):
            continue
        if not isinstance(node.value, ast.Dict):
            continue
        for key, value in zip(node.value.keys, node.value.values):
            if isinstance(key, ast.Constant) and key.value == "async_subagent_max_concurrent":
                return ast.literal_eval(value)
    raise AssertionError("MODEL_RUNTIME_SPECS 缺少 async_subagent_max_concurrent")


def _page_field() -> dict:
    js = _read("pages/陪伴小屋/host-options-page.js")
    match = re.search(r'\{field: "async_subagent_max_concurrent"[^}]*\}', js, re.S)
    if not match:
        raise AssertionError("host-options-page.js 缺少 async_subagent_max_concurrent 字段")
    block = match.group(0)
    low = int(re.search(r"min:\s*(\d+)", block).group(1))
    high = int(re.search(r"max:\s*(\d+)", block).group(1))
    help_text = re.search(r'help:\s*"([^"]*)"', block).group(1)
    return {"min": low, "max": high, "help": help_text}


def _generated_catalog() -> dict:
    raw = _read("pages/陪伴小屋/search-catalog.generated.js")
    match = re.search(r"window\.CompanionStaticSearchCatalog=(\{.*\});", raw, re.S)
    if not match:
        raise AssertionError("search-catalog.generated.js 不含 CompanionStaticSearchCatalog")
    return json.loads(match.group(1))


class AsyncSubagentMaxConcurrentLimitTests(unittest.TestCase):
    def test_schema_settings_api_and_backend_caps_all_equal_8(self):
        field = _schema_field()
        self.assertEqual(field["max"], EXPECTED_MAX)
        self.assertEqual(field["min"], 1)
        self.assertEqual(field["default"], 3)
        self.assertIn("1–8", field["hint"])
        self.assertNotIn("1–3", field["hint"])

        self.assertEqual(ASYNC_SUBAGENT_MAX_CONCURRENT_MAX, EXPECTED_MAX)
        self.assertEqual(ASYNC_SUBAGENT_MAX_CONCURRENT_MIN, 1)
        self.assertEqual(DEFAULT_ASYNC_SUBAGENT_MAX_CONCURRENT, 3)

        self.assertEqual(MAX_CONCURRENT_PER_ROLE, EXPECTED_MAX)
        self.assertEqual(MIN_CONCURRENT_PER_ROLE, 1)
        spec = BACKGROUND_RESEARCH_CONFIG_SPEC[CONFIG_KEY_MAX_CONCURRENT]
        self.assertEqual(spec["max"], EXPECTED_MAX)
        self.assertEqual(spec["min"], 1)
        self.assertEqual(spec["default"], 3)
        self.assertIn("1–8", spec["description"])
        self.assertNotIn("1–3", spec["description"])

        section, key, kind, low, high, default = _api_spec()
        self.assertEqual((section, key, kind), ("runtime", "async_subagent_max_concurrent", "int"))
        self.assertEqual((low, high, default), (1, EXPECTED_MAX, 3))

        page = _page_field()
        self.assertEqual((page["min"], page["max"]), (1, EXPECTED_MAX))
        self.assertIn("1–8", page["help"])
        self.assertNotIn("1–3", page["help"])

        self.assertEqual(field["max"], ASYNC_SUBAGENT_MAX_CONCURRENT_MAX)
        self.assertEqual(field["max"], MAX_CONCURRENT_PER_ROLE)
        self.assertEqual(field["max"], high)
        self.assertEqual(field["max"], page["max"])

    def test_backend_readers_accept_values_up_to_8_and_clamp_above(self):
        for value in (1, 3, 5, 8):
            self.assertEqual(read_async_subagent_research_settings({"runtime": {"async_subagent_max_concurrent": value}}), (True, value))
        self.assertEqual(read_async_subagent_research_settings({"runtime": {"async_subagent_max_concurrent": 9}}), (True, 8))
        self.assertEqual(read_async_subagent_research_settings({"runtime": {"async_subagent_max_concurrent": 0}}), (True, 1))
        self.assertEqual(BackgroundResearchConfig(max_concurrent_per_role=8).max_concurrent_per_role, 8)
        self.assertEqual(BackgroundResearchConfig(max_concurrent_per_role=12).max_concurrent_per_role, 8)

    def test_generated_catalog_and_page_build_track_8_cap(self):
        catalog = _generated_catalog()
        entry = next(
            item for item in catalog["plugin_config"] if item.get("path") == "runtime.async_subagent_max_concurrent"
        )
        self.assertTrue(entry["hint"].startswith("范围 1–8，默认 3"), entry["hint"][:40])

        generated = REPO_ROOT / "pages" / "陪伴小屋" / "search-catalog.generated.js"
        text = generated.read_bytes().decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")
        digest = hashlib.sha256((text.rstrip("\n") + "\n").encode("utf-8")).hexdigest()
        manifest = json.loads(_read("pages/陪伴小屋/page-build.json"))
        self.assertEqual(manifest["files"]["search-catalog.generated.js"], digest)


if __name__ == "__main__":
    unittest.main()
