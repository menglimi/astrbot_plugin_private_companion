from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHANGELOG = ROOT / "CHANGELOG.md"
METADATA = ROOT / "metadata.yaml"

VERSION_HEADING = re.compile(r"^## (\d+)\.(\d+)\.(\d+)(?: - (\d{4}-\d{2}-\d{2}))?\s*$")
SOURCE_PR_SUFFIX = re.compile(r"（#\d+(?:、#\d+)*）$")
RECENT_VERSIONS = ((7, 6, 11), (7, 6, 10), (7, 6, 9), (7, 6, 8))


def _version_tuples_with_days():
    headings = []
    for line in CHANGELOG.read_text(encoding="utf-8").splitlines():
        if not line.startswith("## "):
            continue
        if line.startswith("## 未发布"):
            continue
        found = VERSION_HEADING.match(line)
        if found:
            major, minor, patch, day = found.groups()
            headings.append(((int(major), int(minor), int(patch)), day))
    return headings


def _release_section(version_text):
    text = CHANGELOG.read_text(encoding="utf-8")
    start = text.index("## " + version_text + " - ")
    following = text.find("\n## ", start + 1)
    return text[start:following if following != -1 else len(text)]


class ChangelogRecentReleasesRegressionTests(unittest.TestCase):
    def test_changelog_has_768_through_7611_version_headings(self):
        versions = [version for version, _ in _version_tuples_with_days()]
        for expected in RECENT_VERSIONS:
            self.assertIn(expected, versions, f"CHANGELOG 缺少版本标题 {expected}")

    def test_changelog_versions_are_in_strictly_decreasing_order(self):
        versions = [version for version, _ in _version_tuples_with_days()]
        self.assertGreater(len(versions), 10)
        for older, newer in zip(versions[1:], versions):
            self.assertGreater(newer, older, "版本标题必须按新到旧递减排列")
        # 新到旧依次为 7.6.11、7.6.10、7.6.9、7.6.8，7.6.7 紧随其后
        self.assertEqual(versions[:5], [(7, 6, 11), (7, 6, 10), (7, 6, 9), (7, 6, 8), (7, 6, 7)])

    def test_top_version_headings_carry_dates_and_dates_are_newest_first(self):
        recent = _version_tuples_with_days()[:5]
        for version, day in recent:
            self.assertIsNotNone(day, f"版本标题缺少日期: {version}")
        days = [day for _, day in recent]
        for older_day, newer_day in zip(days[1:], days):
            self.assertGreater(newer_day, older_day, "版本日期必须按新到旧排列")

    def test_top_version_heading_is_not_unreleased(self):
        lines = [line for line in CHANGELOG.read_text(encoding="utf-8").splitlines()
                 if VERSION_HEADING.match(line)]
        self.assertTrue(lines, "CHANGELOG 顶部应有带日期的版本标题")
        self.assertNotIn("未发布", lines[0])
        # 顶部版本至少覆盖到 7.6.11，且与 metadata.yaml 一致（见下一个用例）
        self.assertGreaterEqual(_version_tuples_with_days()[0][0], (7, 6, 11))

    def test_every_new_entry_cites_a_source_pr(self):
        text = CHANGELOG.read_text(encoding="utf-8")
        start = text.index("## 7.6.11 - ")
        end = text.index("## 7.6.7 - ")
        region = text[start:end]
        for version in ("## 7.6.11 - ", "## 7.6.10 - ", "## 7.6.9 - ", "## 7.6.8 - "):
            self.assertIn(version, region, f"缺少版本分节: {version}")
        bullets = [line for line in region.splitlines() if line.startswith("- ")]
        self.assertGreaterEqual(len(bullets), 20)
        for line in bullets:
            self.assertRegex(line, SOURCE_PR_SUFFIX, f"条目缺少来源 PR 号: {line[:60]}")

    def test_each_recent_release_has_its_own_source_entries(self):
        for version_text in ("7.6.11", "7.6.10", "7.6.9", "7.6.8"):
            section = _release_section(version_text)
            bullets = [line for line in section.splitlines() if line.startswith("- ")]
            self.assertTrue(bullets, f"{version_text} 分节没有条目")
            for line in bullets:
                self.assertRegex(line, SOURCE_PR_SUFFIX, f"{version_text} 条目缺少来源 PR 号: {line[:60]}")

    def test_changelog_top_version_matches_release_metadata(self):
        raw = METADATA.read_text(encoding="utf-8-sig")
        found = re.search(r"^version:\s*(.+)$", raw, re.MULTILINE)
        self.assertIsNotNone(found)
        metadata_version = found.group(1).strip().strip("\"'")
        top = _version_tuples_with_days()[0][0]
        top_version = ".".join(str(part) for part in top)
        self.assertEqual(metadata_version, top_version)
        self.assertGreaterEqual(top, (7, 6, 11))
        self.assertIn("## " + metadata_version + " - ", CHANGELOG.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
