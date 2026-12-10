"""The mirrored B站 package stays internally consistent.

``tools/sync_bili_source.py`` copies a subset of the upstream package. A wrong
exclusion leaves a package that only fails at the first ``from core import ...``
— long after the sync looked successful. These checks run on the mirror itself
and treat the sync script's exclusion list as the single source of truth, so an
intentional exclusion is accepted while an accidental one fails here.
"""

import ast
from importlib import util as importlib_util
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "astrbot_host" / "native_extensions" / "bili" / "source"
CORE = SOURCE / "core"
SYNC_SCRIPT = ROOT / "tools" / "sync_bili_source.py"


def _sync_module():
    spec = importlib_util.spec_from_file_location("_bili_sync_probe", SYNC_SCRIPT)
    module = importlib_util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _excluded():
    """Basenames of the deliberately excluded core modules."""
    return {Path(name).stem for name in _sync_module().EXCLUDED_FILES}


def _lazy_exports():
    """Read the PEP 562 export table without importing the mirrored package."""
    tree = ast.parse((CORE / "__init__.py").read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) \
                and node.target.id == "_EXPORTS" and node.value is not None:
            return ast.literal_eval(node.value)
    raise AssertionError("core/__init__.py no longer declares its export table")


def _relative_imports(path):
    """Map every relative import to the file / package it must resolve to.

    ``from ..security import x`` inside ``core/adapter/events.py`` means
    ``core/security``: the level counts dots, and the first dot is the package
    that already contains the module.
    """
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    targets = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.ImportFrom) or not node.level or not node.module:
            continue
        base = path.parent
        for _ in range(node.level - 1):
            base = base.parent
        parts = node.module.split(".")
        for part in parts[:-1]:
            base = base / part
        targets.append((base / parts[-1], node.module))
    return targets


class BiliSourceMirrorTests(unittest.TestCase):
    def test_mirror_is_a_package(self):
        self.assertTrue((SOURCE / "__init__.py").is_file(),
                        "source/__init__.py must exist or core/ cannot be imported")
        self.assertTrue((CORE / "__init__.py").is_file())

    def test_every_exported_module_exists_unless_excluded(self):
        excluded = _excluded()
        missing = sorted(name for name in _lazy_exports().values()
                         if name not in excluded
                         and not (CORE / (name + ".py")).is_file()
                         and not (CORE / name / "__init__.py").is_file())
        self.assertEqual(missing, [],
                         "core/__init__.py exports a module the mirror lacks and the sync "
                         "script does not exclude")

    def test_every_relative_import_resolves_unless_excluded(self):
        excluded = _excluded()
        missing = []
        for path in sorted(CORE.rglob("*.py")):
            if "__pycache__" in path.parts:
                continue
            for target, module in _relative_imports(path):
                if (target.with_suffix(".py")).is_file() or (target / "__init__.py").is_file():
                    continue
                if target.name in excluded and target.parent == CORE:
                    continue
                missing.append(f"{path.relative_to(SOURCE).as_posix()} -> .{module}")
        self.assertEqual(sorted(missing), [],
                         "the mirror imports something it does not contain")

    def test_data_root_patch_is_applied(self):
        config = (CORE / "config.py").read_text(encoding="utf-8")
        self.assertIn("ASTRBOT_BILI_DATA_DIR", config,
                      "the data-root patch is what keeps tests out of the repository root")

    def test_no_fstring_reuses_its_own_quote(self):
        """f-string 表达式里不能复用外层引号——那是 Python 3.12+ 才允许的写法。

        本仓库声明 ``requires-python >=3.10`` 而 CI 跑 3.11，这类写法在 3.11 的
        tokenizer 上直接 SyntaxError，但**本机是新版本，跑测试和 build 都是绿的**。
        所以只能靠这条扫描兜住：它命中过 ``proactive.py`` 的池权重日志一行。
        """
        import re

        # 每个 f 字符串限定在同一行内（跨行 f-string 极少见，宁可漏检不误报）。
        doubles = re.compile(r'f"(?:[^"\n]|\\.)*?\{(?:[^}\n])*?"')
        singles = re.compile(r"f'(?:[^'\n]|\\.)*?\{(?:[^}\n])*?'")
        offenders = []
        for path in sorted(CORE.rglob("*.py")):
            if "__pycache__" in path.parts:
                continue
            for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                for pattern, quote in ((doubles, '"'), (singles, "'")):
                    for match in pattern.finditer(line):
                        if quote in match.group(0).rsplit("{", 1)[-1]:
                            offenders.append(f"{path.name}:{number}")
        self.assertEqual(offenders, [],
                         "f-string 里复用了外层引号，Python 3.10/3.11 会 SyntaxError")
