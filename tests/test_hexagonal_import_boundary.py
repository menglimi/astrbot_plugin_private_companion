"""AST standalone import-boundary guard for companion_v2 hexagonal architecture."""

from __future__ import annotations

import ast
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parent.parent
DOMAIN_ROOT = ROOT / "companion_v2"
ADAPTER_ROOT = DOMAIN_ROOT / "adapters" / "astrbot"
FORBIDDEN_PREFIXES = ("astrbot", "astrbot_host")


def _forbidden_imports(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    hits: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                top = alias.name.split(".", 1)[0]
                if top in FORBIDDEN_PREFIXES:
                    hits.append(f"{path.relative_to(ROOT)}:{node.lineno}: import {alias.name}")
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            top = node.module.split(".", 1)[0]
            if top in FORBIDDEN_PREFIXES:
                hits.append(f"{path.relative_to(ROOT)}:{node.lineno}: from {node.module} import ...")
    return hits


class HexagonalImportBoundaryTests(unittest.TestCase):
    def test_companion_v2_domain_has_zero_astrbot_and_astrbot_host_imports(self) -> None:
        violations: list[str] = []
        scanned = 0
        for path in sorted(DOMAIN_ROOT.rglob("*.py")):
            if ADAPTER_ROOT in path.parents or path == ADAPTER_ROOT:
                continue
            scanned += 1
            violations.extend(_forbidden_imports(path))
        self.assertGreater(scanned, 200, "expected to scan companion_v2 domain modules")
        self.assertEqual(
            violations,
            [],
            "companion_v2/ (excluding adapters/astrbot/) must not import astrbot or astrbot_host:\n"
            + "\n".join(violations),
        )


if __name__ == "__main__":
    unittest.main()
