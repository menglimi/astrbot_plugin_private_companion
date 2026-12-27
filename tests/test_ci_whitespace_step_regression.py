"""CI whitespace step must check merge commits on both the push and pull_request paths.

A merge commit carries no diff against its parents by default, so
``git show --check --oneline HEAD`` silently checks nothing. Both branches of the
``Check patch whitespace`` step have to pass ``-m --first-parent`` so the pushed
commit is compared against its first parent.
"""

from __future__ import annotations

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "ci.yml"


class CiWhitespaceStepTests(unittest.TestCase):
    def _whitespace_step_lines(self):
        lines = WORKFLOW.read_text(encoding="utf-8").splitlines()
        start = next(
            index for index, line in enumerate(lines) if line.strip() == "- name: Check patch whitespace"
        )
        block = []
        for line in lines[start + 1:]:
            if line.strip().startswith("- "):
                break
            block.append(line)
        return [line.strip() for line in block if line.strip()]

    def test_both_event_branches_check_against_first_parent(self):
        block = self._whitespace_step_lines()
        commands = [line for line in block if line.startswith("git show --check --oneline")]
        self.assertEqual(len(commands), 2, block)
        for command in commands:
            self.assertTrue(command.endswith("-m --first-parent HEAD"), command)

    def test_step_keeps_the_pull_request_and_push_branches(self):
        text = "\n".join(self._whitespace_step_lines())
        self.assertIn('"pull_request"', text)
        self.assertIn("else", text)
        self.assertTrue(text.endswith("fi"))

    def test_no_branch_uses_the_bare_head_form(self):
        text = "\n".join(self._whitespace_step_lines())
        self.assertNotIn("git show --check --oneline HEAD", text)


if __name__ == "__main__":
    unittest.main()
