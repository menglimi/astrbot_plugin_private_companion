#!/usr/bin/env python3
"""Zero-dependency AST ratchet gate preventing Chinese keyword/regex lexicon regressions.

Scans non-test Python modules (``companion_v2/``, ``astrbot_host/``, ``main.py``) for:
  1. Container literals (tuple / list / set / frozenset / dict keys) holding >= 5
     distinct short Chinese word entries (1..8 chars with CJK, no sentence punctuation).
  2. Regex call literals (``re.compile`` / ``re.search`` / ``re.match`` / ``re.fullmatch`` /
     ``re.findall`` / ``re.finditer``) containing >= 5 Chinese ``|`` alternation branches.

Escape hatch for legitimate A-class deterministic guards (hard safety floor, exact
protocol wire tags, or structured calendar/weekday parsers):
    # lexicon-guard: allow(A_SAFETY, reason="Acute self-harm hard override floor")
    # lexicon-guard: allow(A_PROTOCOL, reason="Wire enum normalization")
    # lexicon-guard: allow(A_CALENDAR, reason="ISO/Chinese weekday parser")

Ratchet discipline (``.lexicon-budget.json``):
  * Every file's finding count MUST be <= its recorded budget.
  * Any new file not listed in ``.lexicon-budget.json`` MUST have 0 findings.
  * Total findings MUST be <= recorded ``total_findings``.
  * ``--write-baseline`` initializes or tightens ``.lexicon-budget.json`` (refuses to
    loosen ceilings unless ``--force`` is explicitly supplied).
"""

from __future__ import annotations

import argparse
import ast
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import sys
import time


REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_BUDGET_PATH = REPO_ROOT / ".lexicon-budget.json"
DEFAULT_SCAN_TARGETS = ("companion_v2", "astrbot_host", "main.py")

ALLOWED_CATEGORIES = frozenset({"A_SAFETY", "A_PROTOCOL", "A_CALENDAR"})
MIN_LEXICON_ENTRIES = 5
MAX_SHORT_WORD_CHARS = 8

_CJK_RE = re.compile(r"[\u4e00-\u9fff]")
_SENTENCE_PUNCT_RE = re.compile(r"[。！？；\n]")
_QUICK_QUOTED_CJK_RE = re.compile(r"""['"][^'"\n]{0,8}[\u4e00-\u9fff][^'"\n]{0,8}['"]""")
_QUICK_PIPE_CJK_RE = re.compile(r"""[\u4e00-\u9fff][^'"\n]*\||\|[^'"\n]*[\u4e00-\u9fff]""")
_ALLOW_DIRECTIVE_RE = re.compile(
    r"#\s*lexicon-guard:\s*allow\(\s*([A-Z0-9_]+)\s*,\s*reason\s*=\s*\"([^\"]{4,200})\"\s*\)"
)
_REGEX_CALL_NAMES = frozenset({"compile", "search", "match", "fullmatch", "findall", "finditer", "sub", "subn"})


@dataclass(frozen=True)
class LexiconFinding:
    rel_path: str
    line: int
    kind: str  # "chinese_container" | "chinese_regex_alt" | "invalid_allow_directive"
    count: int
    preview: str


def _is_short_chinese_word(value: object) -> bool:
    if type(value) is not str:
        return False
    cleaned = value.strip()
    if not (1 <= len(cleaned) <= MAX_SHORT_WORD_CHARS):
        return False
    if _SENTENCE_PUNCT_RE.search(cleaned):
        return False
    return bool(_CJK_RE.search(cleaned))


def _count_chinese_regex_branches(pattern: str) -> int:
    if "|" not in pattern or not _CJK_RE.search(pattern):
        return 0
    # Split on unescaped pipe symbols and count branches containing CJK characters.
    branches = re.split(r"(?<!\\)\|", pattern)
    return sum(1 for branch in branches if _CJK_RE.search(branch))


def _extract_string_literal(node: ast.AST) -> str | None:
    if isinstance(node, ast.Constant) and type(node.value) is str:
        return node.value
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left = _extract_string_literal(node.left)
        right = _extract_string_literal(node.right)
        if left is not None and right is not None:
            return left + right
    return None


def _allow_lines(source_lines: list[str], rel_path: str) -> tuple[set[int], list[LexiconFinding]]:
    allowed: set[int] = set()
    invalid: list[LexiconFinding] = []
    for lineno, raw_line in enumerate(source_lines, start=1):
        if "lexicon-guard:" not in raw_line:
            continue
        match = _ALLOW_DIRECTIVE_RE.search(raw_line)
        if match is None:
            invalid.append(LexiconFinding(rel_path, lineno, "invalid_allow_directive", 1, raw_line.strip()[:80]))
            continue
        category = match.group(1)
        if category not in ALLOWED_CATEGORIES:
            invalid.append(LexiconFinding(rel_path, lineno, "invalid_allow_directive", 1, f"invalid category {category}"))
            continue
        # Applies to the same line and the immediately following statement line.
        allowed.add(lineno)
        allowed.add(lineno + 1)
    return allowed, invalid


def _is_allowed(node: ast.AST, allowed_lines: set[int]) -> bool:
    start = getattr(node, "lineno", 0)
    end = getattr(node, "end_lineno", start) or start
    return any(line in allowed_lines for line in range(max(1, start - 1), end + 1))


def scan_file(path: Path, *, root: Path = REPO_ROOT) -> list[LexiconFinding]:
    rel_path = path.relative_to(root).as_posix()
    try:
        raw_bytes = path.read_bytes()
    except OSError:
        return []
    if raw_bytes.isascii() and b"lexicon-guard:" not in raw_bytes and b"\\u" not in raw_bytes:
        return []
    try:
        source = raw_bytes.decode("utf-8")
    except UnicodeDecodeError:
        return []
    # Mathematically lossless fast-path: skip AST parsing when the file has no
    # lexicon-guard directive and cannot possibly hold >= 5 short quoted Chinese
    # literals or a ``re.*`` call with >= 5 Chinese alternation branches.
    if "lexicon-guard:" not in source and "\\u" not in source:
        has_pipe_regex = "re." in source and bool(_QUICK_PIPE_CJK_RE.search(source))
        if not has_pipe_regex:
            quoted_hits = 0
            for _ in _QUICK_QUOTED_CJK_RE.finditer(source):
                quoted_hits += 1
                if quoted_hits >= MIN_LEXICON_ENTRIES:
                    break
            if quoted_hits < MIN_LEXICON_ENTRIES:
                return []
    try:
        tree = ast.parse(source, filename=rel_path)
    except SyntaxError:
        return []

    source_lines = source.splitlines()
    allowed_lines, findings = _allow_lines(source_lines, rel_path)
    reported_spans: set[tuple[int, str]] = set()

    def record(lineno: int, kind: str, count: int, preview: str) -> None:
        key = (lineno, kind)
        if key not in reported_spans:
            reported_spans.add(key)
            findings.append(LexiconFinding(rel_path, lineno, kind, count, preview))

    class _Visitor(ast.NodeVisitor):
        def _check_sequence(self, node: ast.AST, elts: list[ast.expr]) -> None:
            if _is_allowed(node, allowed_lines):
                return
            words: set[str] = set()
            for elt in elts:
                if isinstance(elt, ast.Constant) and _is_short_chinese_word(elt.value):
                    words.add(elt.value.strip())
                elif (
                    isinstance(elt, ast.Tuple)
                    and len(elt.elts) == 2
                    and isinstance(elt.elts[0], ast.Constant)
                    and _is_short_chinese_word(elt.elts[0].value)
                ):
                    words.add(elt.elts[0].value.strip())
            if len(words) >= MIN_LEXICON_ENTRIES:
                sample = ", ".join(sorted(words)[:4])
                record(getattr(node, "lineno", 1), "chinese_container", len(words), f"[{sample}, ...]")

        def visit_Tuple(self, node: ast.Tuple) -> None:
            self._check_sequence(node, node.elts)
            self.generic_visit(node)

        def visit_List(self, node: ast.List) -> None:
            self._check_sequence(node, node.elts)
            self.generic_visit(node)

        def visit_Set(self, node: ast.Set) -> None:
            self._check_sequence(node, node.elts)
            self.generic_visit(node)

        def visit_Dict(self, node: ast.Dict) -> None:
            if not _is_allowed(node, allowed_lines):
                key_words = {
                    k.value.strip()
                    for k in node.keys
                    if isinstance(k, ast.Constant) and _is_short_chinese_word(k.value)
                }
                if len(key_words) >= MIN_LEXICON_ENTRIES:
                    sample = ", ".join(sorted(key_words)[:4])
                    record(getattr(node, "lineno", 1), "chinese_container", len(key_words), f"{{{sample}, ...}}")
            self.generic_visit(node)

        def visit_Call(self, node: ast.Call) -> None:
            func = node.func
            call_name = ""
            is_re_call = False
            if isinstance(func, ast.Attribute) and func.attr in _REGEX_CALL_NAMES:
                call_name = func.attr
                if isinstance(func.value, ast.Name) and func.value.id == "re":
                    is_re_call = True
            elif isinstance(func, ast.Name) and func.id in {"frozenset", "set"}:
                if _is_allowed(node, allowed_lines):
                    return
                self.generic_visit(node)
                return

            if is_re_call and node.args and not _is_allowed(node, allowed_lines):
                pattern = _extract_string_literal(node.args[0])
                if pattern is not None:
                    branches = _count_chinese_regex_branches(pattern)
                    if branches >= MIN_LEXICON_ENTRIES:
                        record(
                            getattr(node, "lineno", 1),
                            "chinese_regex_alt",
                            branches,
                            f"re.{call_name}({pattern[:48]!r}...)",
                        )
            self.generic_visit(node)

    _Visitor().visit(tree)
    return findings


def iter_python_files(root: Path = REPO_ROOT, targets: tuple[str, ...] = DEFAULT_SCAN_TARGETS) -> list[Path]:
    files: list[Path] = []
    for target in targets:
        candidate = root / target
        if candidate.is_file() and candidate.suffix == ".py":
            files.append(candidate)
        elif candidate.is_dir():
            for dirpath, dirnames, filenames in os.walk(candidate):
                dirnames[:] = sorted(d for d in dirnames if d != "__pycache__")
                base = Path(dirpath)
                for fname in sorted(filenames):
                    if fname.endswith(".py"):
                        files.append(base / fname)
    return sorted(files)


def scan_repository(
    root: Path = REPO_ROOT,
    targets: tuple[str, ...] = DEFAULT_SCAN_TARGETS,
) -> tuple[list[LexiconFinding], dict[str, int]]:
    all_findings: list[LexiconFinding] = []
    per_file: dict[str, int] = {}
    for py_file in iter_python_files(root, targets):
        hits = scan_file(py_file, root=root)
        if hits:
            all_findings.extend(hits)
            rel = py_file.relative_to(root).as_posix()
            per_file[rel] = len(hits)
    return all_findings, dict(sorted(per_file.items()))


def check_against_budget(
    findings: list[LexiconFinding],
    per_file: dict[str, int],
    budget: dict,
) -> list[str]:
    errors: list[str] = []
    for item in findings:
        if item.kind == "invalid_allow_directive":
            errors.append(f"{item.rel_path}:{item.line}: invalid lexicon-guard directive ({item.preview})")
    budget_files = budget.get("files") if isinstance(budget.get("files"), dict) else {}
    budget_total = int(budget.get("total_findings", 0))
    actual_total = sum(per_file.values())
    for rel_path, count in sorted(per_file.items()):
        allowed = int(budget_files.get(rel_path, 0))
        if count > allowed:
            file_hits = [f for f in findings if f.rel_path == rel_path]
            lines = ", ".join(f"L{f.line}({f.kind}:{f.count})" for f in file_hits[:6])
            errors.append(
                f"RATCHET EXCEEDED {rel_path}: {count} findings > budget {allowed} [{lines}]"
            )
    if actual_total > budget_total:
        errors.append(f"TOTAL RATCHET EXCEEDED: {actual_total} findings > budget {budget_total}")
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="AST ratchet gate for Chinese keyword/regex lexicons.")
    parser.add_argument("--root", type=Path, default=REPO_ROOT, help="Repository root to scan.")
    parser.add_argument("--budget", type=Path, default=None, help="Path to .lexicon-budget.json.")
    parser.add_argument(
        "--write-baseline",
        action="store_true",
        help="Write or tighten .lexicon-budget.json from current scan.",
    )
    parser.add_argument("--force", action="store_true", help="Allow loosening budget when writing baseline.")
    args = parser.parse_args(argv)

    root = args.root.resolve()
    budget_path = (args.budget or (root / ".lexicon-budget.json")).resolve()
    t0 = time.perf_counter()
    findings, per_file = scan_repository(root)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    total = sum(per_file.values())

    if args.write_baseline:
        invalid = [f for f in findings if f.kind == "invalid_allow_directive"]
        if invalid:
            for item in invalid:
                print(f"ERROR: {item.rel_path}:{item.line}: invalid directive {item.preview}", file=sys.stderr)
            return 1
        if budget_path.exists() and not args.force:
            existing = json.loads(budget_path.read_text(encoding="utf-8"))
            old_total = int(existing.get("total_findings", 0))
            if total > old_total:
                print(
                    f"ERROR: refusing to loosen ratchet ({total} > {old_total}); pass --force to override.",
                    file=sys.stderr,
                )
                return 1
        payload = {
            "version": 1,
            "min_entries": MIN_LEXICON_ENTRIES,
            "allowed_categories": sorted(ALLOWED_CATEGORIES),
            "total_findings": total,
            "files": per_file,
        }
        budget_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"Wrote {budget_path.name}: {total} findings across {len(per_file)} files ({elapsed_ms:.1f}ms)")
        return 0

    if not budget_path.exists():
        print(f"ERROR: budget file missing: {budget_path}", file=sys.stderr)
        return 1

    budget = json.loads(budget_path.read_text(encoding="utf-8"))
    errors = check_against_budget(findings, per_file, budget)
    if errors:
        for err in errors:
            print(f"FAIL: {err}", file=sys.stderr)
        print(f"Lexicon hygiene ratchet FAILED ({len(errors)} violations, {elapsed_ms:.1f}ms)", file=sys.stderr)
        return 1

    budget_total = int(budget.get("total_findings", 0))
    headroom = budget_total - total
    print(
        f"OK: lexicon hygiene ratchet passed ({total}/{budget_total} findings, "
        f"headroom={headroom}, {elapsed_ms:.1f}ms)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
