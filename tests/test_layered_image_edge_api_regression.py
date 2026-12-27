"""回归：media.layered_image_active_max_edge 的 API/页面范围必须与 schema、后端一致（256–1024）。

P2-02：host-options API 的 MODEL_RUNTIME_SPECS 与页面 LAYERED_IMAGE_FIELDS 曾经把上限
写成 2048，而 _conf_schema.json 与 core_reply_media 后端常量都是 1024；用户在 1025–2048
之间保存会成功落盘，但运行期解析越界静默回落 640。本测试直接读源码/配置真值做三方比对。
"""

from __future__ import annotations

import ast
import hashlib
import json
import re
from pathlib import Path
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCHEMA_PATH = REPO_ROOT / "_conf_schema.json"
API_PATH = REPO_ROOT / "astrbot_host" / "host_options_api.py"
MEDIA_PATH = REPO_ROOT / "astrbot_host" / "core_reply_media.py"
PAGE_PATH = REPO_ROOT / "pages" / "陪伴小屋" / "host-options-page.js"
PAGE_BUILD_PATH = REPO_ROOT / "pages" / "陪伴小屋" / "page-build.json"
FIELD = "layered_image_active_max_edge"


def _literal_assignments(path: Path) -> dict:
    """收集模块顶层 `NAME = <字面量>` 赋值（不导入模块，避免依赖 AstrBot 运行时）。"""
    tree = ast.parse(path.read_text(encoding="utf-8-sig"), filename=str(path))
    values = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            try:
                values[node.targets[0].id] = ast.literal_eval(node.value)
            except ValueError:
                continue
    return values


def _api_spec() -> tuple:
    specs = _literal_assignments(API_PATH).get("MODEL_RUNTIME_SPECS", {})
    return specs.get(FIELD)


def _page_field() -> tuple[int, int, str]:
    source = PAGE_PATH.read_text(encoding="utf-8-sig")
    match = re.search(
        r'field:\s*"%s".*?min:\s*(\d+),\s*max:\s*(\d+).*?help:\s*"([^"]*)"' % re.escape(FIELD),
        source,
        flags=re.DOTALL,
    )
    if not match:
        raise AssertionError(f"{PAGE_PATH.name} 中找不到 {FIELD} 的字段定义")
    return int(match.group(1)), int(match.group(2)), match.group(3)


def _laya_runtime_value_ok():
    """取 host_options_api 里真实的 `_laya_runtime_value_ok` 函数实现单独编译执行。"""
    tree = ast.parse(API_PATH.read_text(encoding="utf-8-sig"), filename=str(API_PATH))
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name == "_laya_runtime_value_ok":
            module = ast.Module(body=[node], type_ignores=[])
            namespace = {"isfinite": __import__("math").isfinite}
            exec(compile(module, str(API_PATH), "exec"), namespace)
            return namespace["_laya_runtime_value_ok"]
    raise AssertionError("host_options_api.py 中找不到 _laya_runtime_value_ok")


class LayeredImageEdgeBoundsRegressionTests(unittest.TestCase):
    def test_api_spec_upper_bound_is_1024_and_matches_schema_and_backend(self) -> None:
        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8-sig"))
        edge = schema["media"]["items"][FIELD]
        spec = _api_spec()
        self.assertIsNotNone(spec, f"MODEL_RUNTIME_SPECS 缺少 {FIELD}")
        section, key, kind, low, high, default = spec
        self.assertEqual((section, key, kind), ("media", FIELD, "int"))
        self.assertEqual(high, 1024)
        self.assertEqual(high, edge["max"], "API 上限必须等于 _conf_schema.json 的 max")
        self.assertEqual(low, edge["min"], "API 下限必须等于 _conf_schema.json 的 min")
        self.assertEqual(default, edge["default"])

        constants = _literal_assignments(MEDIA_PATH)
        self.assertEqual(edge["max"], constants["MAX_LAYERED_IMAGE_ACTIVE_MAX_EDGE"])
        self.assertEqual(edge["min"], constants["MIN_LAYERED_IMAGE_ACTIVE_MAX_EDGE"])
        self.assertEqual(edge["default"], constants["DEFAULT_LAYERED_IMAGE_ACTIVE_MAX_EDGE"])
        self.assertEqual(high, constants["MAX_LAYERED_IMAGE_ACTIVE_MAX_EDGE"])

    def test_api_rejects_values_above_1024_and_accepts_boundary(self) -> None:
        _, _, _, low, high, _ = _api_spec()
        ok = _laya_runtime_value_ok()
        self.assertTrue(ok("int", high, low, high))
        self.assertTrue(ok("int", 1024, low, high))
        self.assertTrue(ok("int", low, low, high))
        self.assertFalse(ok("int", high + 1, low, high))
        self.assertFalse(ok("int", 2048, low, high), "1025–2048 不得再被 API 当作合法值放行")
        self.assertFalse(ok("int", low - 1, low, high))

    def test_page_field_bounds_and_help_text_match_api_and_schema(self) -> None:
        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8-sig"))
        edge = schema["media"]["items"][FIELD]
        _, _, _, low, high, _ = _api_spec()
        page_min, page_max, help_text = _page_field()
        self.assertEqual(page_min, low)
        self.assertEqual(page_max, high)
        self.assertEqual(page_max, edge["max"])
        self.assertIn("256–1024 px", help_text)
        self.assertNotIn("2048", help_text)
        self.assertNotIn("2048", PAGE_PATH.read_text(encoding="utf-8-sig").split("LAYERED_IMAGE_FIELDS", 1)[1].split("MODEL_RESILIENCE_FIELDS", 1)[0])

    def test_generated_page_build_hash_tracks_host_options_page(self) -> None:
        text = PAGE_PATH.read_bytes().decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")
        digest = hashlib.sha256((text.rstrip("\n") + "\n").encode("utf-8")).hexdigest()
        manifest = json.loads(PAGE_BUILD_PATH.read_text(encoding="utf-8-sig"))
        self.assertEqual(manifest["files"]["host-options-page.js"], digest)


if __name__ == "__main__":
    unittest.main()
