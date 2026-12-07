"""CI guard ensuring zero copy-pasted duplicate frontend files across pages/."""

from __future__ import annotations

import collections
import hashlib
import json
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(ROOT / "tools"))

import sync_framework_page  # noqa: E402

PAGES = ROOT / "pages"
COTTAGE = PAGES / "陪伴小屋"


class FrontendDedupGuardTests(unittest.TestCase):
    def test_zero_exact_duplicate_js_css_html_files_under_pages(self):
        by_hash: dict[str, list[str]] = collections.defaultdict(list)
        for path in sorted(PAGES.rglob("*")):
            if not path.is_file() or path.suffix.lower() not in {".js", ".css", ".html"}:
                continue
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            by_hash[digest].append(path.relative_to(PAGES).as_posix())
        duplicates = [paths for paths in by_hash.values() if len(paths) > 1]
        self.assertEqual(
            duplicates,
            [],
            f"Found copy-pasted duplicate frontend files under pages/: {duplicates}",
        )

    def test_legacy_workspace_mirror_directories_removed_and_bundles_fresh(self):
        for name, canonical_dir in sync_framework_page.WORKSPACES.items():
            mirror_dir = COTTAGE / "workspaces" / name
            self.assertFalse(
                mirror_dir.exists(),
                f"Legacy duplicate workspace mirror directory still exists: {mirror_dir}",
            )
            canonical = PAGES / canonical_dir
            self.assertTrue((canonical / "workspace.html").is_file(), canonical)
            self.assertTrue((canonical / "app.js").is_file(), canonical)
            self.assertTrue((canonical / "style.css").is_file(), canonical)
            bundle = COTTAGE / "workspace-bundles" / f"{name}.js"
            self.assertTrue(bundle.is_file(), bundle)
            text = bundle.read_text(encoding="utf-8")
            self.assertIn(f"window.CompanionWorkspaceBundle[{json.dumps(name)}]=", text)
            self.assertIn("companion-workspace", text)

        # Shared non-duplicate CSS stays intact.
        self.assertTrue((COTTAGE / "workspaces" / "appearance-dimensions.css").is_file())
        # Sync check must report zero drift.
        self.assertEqual(sync_framework_page.publish(check=True), [])


if __name__ == "__main__":
    unittest.main()
