"""P3-08 回归：陪伴小屋全局布尔开关白名单不得包含永不命中的 multi_host.enabled。

`pages/陪伴小屋/app.js` 的 `globalAllow` 只用于过滤搜索目录
`catalogPayload.plugin_config` 的条目；而 `_conf_schema.json` 的 `multi_host`
是 invisible 容器，不在 `astrbot_host/search_catalog.py` 的
`WEBUI_EXPOSED_SECTIONS` 中，`multi_host.*` 永远不会出现在 plugin_config 里
（tests/test_search_coverage_audit.py 也强制其不得泄漏）。因此该项是死项。
"""

from __future__ import annotations

import re
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
COTTAGE_APP_JS = ROOT / "pages" / "陪伴小屋" / "app.js"

GLOBAL_ALLOW_BLOCK_RE = re.compile(
    r"const\s+globalAllow\s*=\s*new\s+Set\s*\(\s*\[(.*?)\]\s*\)\s*;",
    re.DOTALL,
)
REQUIRED_GLOBAL_SWITCHES = (
    "storage.auto_backup_enabled",
    "model.fallback_on_refusal",
    "model.streaming",
    "runtime.enable_daily_model_hard_limit",
)


def _extract_global_allow_entries() -> list[str]:
    text = COTTAGE_APP_JS.read_text(encoding="utf-8")
    match = GLOBAL_ALLOW_BLOCK_RE.search(text)
    if match is None:
        raise AssertionError("pages/陪伴小屋/app.js 中未找到 globalAllow 白名单块")
    quoted = re.findall(r"'([^']+)'|\"([^\"]+)\"", match.group(1))
    return [single or double for single, double in quoted]


class GlobalSwitchWhitelistRegressionTests(unittest.TestCase):
    def test_global_allow_excludes_never_matching_multi_host_enabled(self):
        entries = _extract_global_allow_entries()
        self.assertNotIn("multi_host.enabled", entries)

    def test_global_allow_keeps_the_other_global_switches(self):
        entries = _extract_global_allow_entries()
        for path in REQUIRED_GLOBAL_SWITCHES:
            with self.subTest(path=path):
                self.assertIn(path, entries)
        self.assertEqual(set(entries), set(REQUIRED_GLOBAL_SWITCHES))


if __name__ == "__main__":
    unittest.main()
