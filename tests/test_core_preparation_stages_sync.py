"""Static AST contract and persistence tests for core preparation telemetry stages."""

from __future__ import annotations

import ast
from datetime import timedelta
from pathlib import Path
import re
import unittest

from companion_v2.execution.models import TaskContext
from companion_v2.foundation.refs import AudienceRef
from companion_v2.model_gateway.core_observations import (
    DECLARED_PREPARATION_STAGES,
    observations_for_role,
    record_observation,
)
from tests.test_host_application import HostFixture
from tests.test_management_access import NOW, SCOPE


REPO_ROOT = Path(__file__).resolve().parents[1]
MAINTENANCE_PAGE_JS = REPO_ROOT / "pages" / "陪伴小屋" / "maintenance-page.js"


def _production_python_files(root: Path = REPO_ROOT) -> list[Path]:
    files: list[Path] = []
    main_py = root / "main.py"
    if main_py.is_file():
        files.append(main_py)
    for folder in ("astrbot_host", "companion_v2"):
        base = root / folder
        if not base.is_dir():
            continue
        for path in sorted(base.rglob("*.py")):
            if "__pycache__" not in path.parts:
                files.append(path)
    return files


def _is_str_constant(node: ast.AST | None) -> bool:
    return isinstance(node, ast.Constant) and isinstance(node.value, str)


def _extract_dict_name_entries(
    expr: ast.AST | None,
    rel_path: str,
    stages: list[tuple[str, int, str]],
    non_literals: list[tuple[str, int, str]],
) -> None:
    if expr is None:
        return
    if isinstance(expr, (ast.Tuple, ast.List, ast.Set)):
        for element in expr.elts:
            _extract_dict_name_entries(element, rel_path, stages, non_literals)
        return
    if isinstance(expr, ast.BinOp) and isinstance(expr.op, ast.Add):
        _extract_dict_name_entries(expr.left, rel_path, stages, non_literals)
        _extract_dict_name_entries(expr.right, rel_path, stages, non_literals)
        return
    if isinstance(expr, ast.IfExp):
        _extract_dict_name_entries(expr.body, rel_path, stages, non_literals)
        _extract_dict_name_entries(expr.orelse, rel_path, stages, non_literals)
        return
    if isinstance(expr, ast.Dict):
        for key, value in zip(expr.keys, expr.values):
            if _is_str_constant(key) and key.value == "name":
                if _is_str_constant(value):
                    stages.append((rel_path, expr.lineno, value.value))
                else:
                    non_literals.append((rel_path, expr.lineno, ast.unparse(value)))


def _scan_source_for_preparation_stages(
    source: str,
    rel_path: str,
) -> tuple[list[tuple[str, int, str]], list[tuple[str, int, str]]]:
    """Scan Python AST for measure_core_preparation() calls and preparation_steps dict literals."""
    tree = ast.parse(source, filename=rel_path)
    stages: list[tuple[str, int, str]] = []
    non_literals: list[tuple[str, int, str]] = []

    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            func = node.func
            is_measure = (
                (isinstance(func, ast.Name) and func.id == "measure_core_preparation")
                or (isinstance(func, ast.Attribute) and func.attr == "measure_core_preparation")
            )
            if is_measure:
                stage_node: ast.AST | None = None
                if len(node.args) >= 2:
                    stage_node = node.args[1]
                else:
                    for kw in node.keywords:
                        if kw.arg == "name":
                            stage_node = kw.value
                            break
                if stage_node is None:
                    non_literals.append((rel_path, node.lineno, "<missing stage argument>"))
                elif _is_str_constant(stage_node):
                    stages.append((rel_path, node.lineno, stage_node.value))
                else:
                    non_literals.append((rel_path, node.lineno, ast.unparse(stage_node)))
                continue

            if isinstance(func, ast.Attribute) and func.attr in {"append", "extend"}:
                target = func.value
                is_prep_target = (
                    (isinstance(target, ast.Name) and target.id == "preparation_steps")
                    or (
                        isinstance(target, ast.Subscript)
                        and _is_str_constant(target.slice)
                        and target.slice.value == "preparation_steps"
                    )
                )
                if is_prep_target and node.args:
                    _extract_dict_name_entries(node.args[0], rel_path, stages, non_literals)

        elif isinstance(node, ast.Assign):
            for target in node.targets:
                if (
                    (isinstance(target, ast.Name) and target.id == "preparation_steps")
                    or (
                        isinstance(target, ast.Subscript)
                        and _is_str_constant(target.slice)
                        and target.slice.value == "preparation_steps"
                    )
                ):
                    _extract_dict_name_entries(node.value, rel_path, stages, non_literals)
                    break

        elif isinstance(node, ast.AnnAssign):
            target = node.target
            if (
                (isinstance(target, ast.Name) and target.id == "preparation_steps")
                or (
                    isinstance(target, ast.Subscript)
                    and _is_str_constant(target.slice)
                    and target.slice.value == "preparation_steps"
                )
            ):
                _extract_dict_name_entries(node.value, rel_path, stages, non_literals)

        elif isinstance(node, ast.Dict):
            for key, value in zip(node.keys, node.values):
                if _is_str_constant(key) and key.value == "preparation_steps":
                    _extract_dict_name_entries(value, rel_path, stages, non_literals)

    return stages, non_literals


def _parse_frontend_preparation_labels(js_path: Path = MAINTENANCE_PAGE_JS) -> dict[str, str]:
    text = js_path.read_text(encoding="utf-8-sig")
    match = re.search(r"const\s+preparationLabels\s*=\s*\{(?P<body>[^}]*)\}\s*;", text, flags=re.S)
    if not match:
        raise AssertionError(f"preparationLabels object not found in {js_path}")
    body = re.sub(r"//[^\n]*", "", match.group("body"))
    body = re.sub(r"/\*.*?\*/", "", body, flags=re.S)
    labels: dict[str, str] = {}
    for entry in re.finditer(
        r"""(?:['"](?P<qkey>[A-Za-z0-9_]+)['"]|(?P<key>[A-Za-z_][A-Za-z0-9_]*))\s*:\s*(['"])(?P<val>[^'"]*)\3""",
        body,
    ):
        key = entry.group("qkey") or entry.group("key")
        labels[key] = entry.group("val")
    return labels


def _sample_observation_record(revision: int, preparation_steps: list[dict]) -> dict:
    return {
        "version": 1,
        "revision": revision,
        "turn_id": f"core-reply:prep-stage-sync-{revision}",
        "event_id": f"evt-prep-stage-{revision}",
        "execution_path": "astrbot_core",
        "received_at": NOW.isoformat(),
        "observed_at": (NOW + timedelta(seconds=1)).isoformat(),
        "generation_state": "completed",
        "generation_finished_at": (NOW + timedelta(seconds=1)).isoformat(),
        "request_observation_available": True,
        "request_observation_complete": True,
        "tool_requery_observed": False,
        "preparation_steps": preparation_steps,
        "requests": [],
    }


class CorePreparationStagesSyncTests(unittest.TestCase):
    def test_all_production_preparation_stages_are_literals_and_declared(self):
        discovered: list[tuple[str, int, str]] = []
        non_literals: list[tuple[str, int, str]] = []
        for path in _production_python_files():
            rel = path.relative_to(REPO_ROOT).as_posix()
            stages, bad = _scan_source_for_preparation_stages(path.read_text(encoding="utf-8-sig"), rel)
            discovered.extend(stages)
            non_literals.extend(bad)

        self.assertEqual(
            non_literals,
            [],
            f"Non-literal core preparation stages found: {non_literals}",
        )
        stage_names = {stage for _, _, stage in discovered}
        self.assertTrue(
            {"context_build", "passive_cadence", "group_turn_notes"} <= stage_names,
            f"AST scanner missed expected core preparation stages; discovered={sorted(stage_names)}",
        )
        undeclared = [
            f"{rel}:{lineno} -> {stage}"
            for rel, lineno, stage in discovered
            if stage not in DECLARED_PREPARATION_STAGES
        ]
        self.assertEqual(
            undeclared,
            [],
            "Undeclared core preparation stages found in production code:\n" + "\n".join(undeclared),
        )
        self.assertEqual(stage_names, set(DECLARED_PREPARATION_STAGES))

    def test_ast_scanner_catches_undeclared_and_non_literal_stages(self):
        sample = (
            "def f(event, dyn):\n"
            "    with measure_core_preparation(event, 'typo_stage'):\n"
            "        pass\n"
            "    with measure_core_preparation(event, name=dyn):\n"
            "        pass\n"
            "    preparation_steps = ({'name': 'ghost_step', 'state': 'returned'},)\n"
        )
        stages, non_literals = _scan_source_for_preparation_stages(sample, "synthetic.py")
        self.assertEqual(
            [s for _, _, s in sorted(stages, key=lambda item: item[1])],
            ["typo_stage", "ghost_step"],
        )
        self.assertEqual(len(non_literals), 1)
        self.assertEqual(non_literals[0][2], "dyn")

    def test_frontend_preparation_labels_cover_all_declared_stages(self):
        labels = _parse_frontend_preparation_labels()
        missing = sorted(DECLARED_PREPARATION_STAGES - set(labels))
        self.assertEqual(
            missing,
            [],
            f"maintenance-page.js preparationLabels missing stages: {missing}",
        )
        for stage in DECLARED_PREPARATION_STAGES:
            self.assertTrue(labels[stage].strip(), f"empty preparation label for stage {stage!r}")


class CorePreparationStagePersistenceTests(HostFixture, unittest.IsolatedAsyncioTestCase):
    def _context(self) -> TaskContext:
        return TaskContext(
            self.important,
            self.identity.resolve_role(SCOPE, observed_at=NOW).unwrap(),
            AudienceRef(SCOPE, (self.important.subject,)),
        )

    async def test_group_turn_notes_and_passive_cadence_persist(self):
        host = self.host()
        runtime = host.application.runtime
        context = self._context()
        steps = [
            {
                "name": "passive_cadence",
                "state": "returned",
                "started_at": NOW.isoformat(),
                "finished_at": NOW.isoformat(),
                "elapsed_ms": 3,
            },
            {
                "name": "group_turn_notes",
                "state": "returned",
                "started_at": NOW.isoformat(),
                "finished_at": NOW.isoformat(),
                "elapsed_ms": 5,
            },
        ]
        record_observation(runtime, context, _sample_observation_record(1, steps))
        rows = observations_for_role(runtime, context)
        self.assertEqual(len(rows), 1)
        self.assertEqual([item["name"] for item in rows[0]["preparation_steps"]], ["passive_cadence", "group_turn_notes"])

    async def test_all_declared_stages_persist_and_undeclared_stage_error_names_stage(self):
        host = self.host()
        runtime = host.application.runtime
        context = self._context()
        steps = [
            {
                "name": stage,
                "state": "returned",
                "started_at": NOW.isoformat(),
                "finished_at": NOW.isoformat(),
                "elapsed_ms": idx,
            }
            for idx, stage in enumerate(sorted(DECLARED_PREPARATION_STAGES))
        ]
        record_observation(runtime, context, _sample_observation_record(1, steps))
        rows = observations_for_role(runtime, context)
        self.assertEqual(len(rows), 1)
        self.assertEqual({item["name"] for item in rows[0]["preparation_steps"]}, set(DECLARED_PREPARATION_STAGES))

        bad_step = {
            "name": "undeclared_custom_stage",
            "state": "returned",
            "started_at": NOW.isoformat(),
            "finished_at": NOW.isoformat(),
            "elapsed_ms": 1,
        }
        with self.assertRaises(ValueError) as ctx:
            record_observation(runtime, context, _sample_observation_record(2, [bad_step]))
        self.assertIn("undeclared_custom_stage", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
