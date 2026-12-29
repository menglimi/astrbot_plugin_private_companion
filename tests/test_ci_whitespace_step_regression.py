"""CI whitespace step must check merge commits via -m --first-parent HEAD."""

from __future__ import annotations

from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "ci.yml"


class CiWhitespaceStepTests(unittest.TestCase):
    def _whitespace_step_lines(self) -> list[str]:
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

    def test_whitespace_step_uses_single_first_parent_command(self):
        block = self._whitespace_step_lines()
        text = "\n".join(block)
        self.assertIn("git show --check --oneline -m --first-parent HEAD", text)
        self.assertNotIn("git show --check --oneline HEAD", text)
        commands = [line for line in block if "git show" in line]
        self.assertEqual(len(commands), 1, block)


if __name__ == "__main__":
    unittest.main()
