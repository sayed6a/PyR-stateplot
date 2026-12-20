"""Enforce the layer import rules from ADR-002 by static inspection of the source tree."""

import ast
import unittest
from pathlib import Path

PACKAGE_ROOT = Path(__file__).resolve().parents[2] / "src" / "pyr_stateplot"

UI_AND_RUNTIME_LIBRARIES = {"PySide6", "shiboken6", "matplotlib", "rpy2", "tkinter", "webview"}
# ADR-003: data engines stay in infrastructure so their types never leak into the core.
DATA_ENGINES = {"pyarrow", "pandas", "polars", "openpyxl", "numpy", "scipy"}
# ADR-009: protocol schemas (Pydantic) live at the process boundary in infrastructure.
DATA_ENGINES |= {"pydantic"}

# layer -> forbidden import prefixes
RULES = {
    "domain": UI_AND_RUNTIME_LIBRARIES
    | DATA_ENGINES
    | {
        "sqlite3",
        "subprocess",
        "pyr_stateplot.application",
        "pyr_stateplot.infrastructure",
        "pyr_stateplot.presentation",
        "pyr_stateplot.bootstrap",
    },
    # ADR-002: the application layer depends on ports; concrete adapters are injected.
    "application": UI_AND_RUNTIME_LIBRARIES
    | DATA_ENGINES
    | {"sqlite3", "pyr_stateplot.presentation", "pyr_stateplot.infrastructure"},
    "infrastructure": {"PySide6", "shiboken6", "pyr_stateplot.presentation"},
    # ADR-014: a process boundary; it calls services and never another shell.
    "interfaces": UI_AND_RUNTIME_LIBRARIES
    | (DATA_ENGINES - {"pydantic"})
    | {"sqlite3", "subprocess", "pyr_stateplot.presentation", "pyr_stateplot.infrastructure"},
    "shared": UI_AND_RUNTIME_LIBRARIES
    | DATA_ENGINES
    | {
        "pyr_stateplot.application",
        "pyr_stateplot.infrastructure",
        "pyr_stateplot.presentation",
        "pyr_stateplot.bootstrap",
    },
    "bootstrap": UI_AND_RUNTIME_LIBRARIES | {"pyr_stateplot.presentation"},
}


def imported_modules(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            names.add(node.module)
    return names


def violates(module: str, forbidden: set[str]) -> bool:
    return any(module == prefix or module.startswith(prefix + ".") for prefix in forbidden)


class ArchitectureBoundaryTests(unittest.TestCase):
    def test_layers_exist(self):
        for layer in [*RULES, "presentation"]:
            self.assertTrue((PACKAGE_ROOT / layer / "__init__.py").is_file(), layer)

    def test_layer_import_rules(self):
        problems = []
        for layer, forbidden in RULES.items():
            for path in sorted((PACKAGE_ROOT / layer).rglob("*.py")):
                for module in sorted(imported_modules(path)):
                    if violates(module, forbidden):
                        problems.append(f"{path.relative_to(PACKAGE_ROOT)} imports {module}")
        self.assertEqual(problems, [])

    def test_ui_toolkit_only_imported_by_presentation(self):
        offenders = []
        for path in sorted(PACKAGE_ROOT.rglob("*.py")):
            if "presentation" in path.relative_to(PACKAGE_ROOT).parts:
                continue
            if any(violates(m, {"PySide6", "shiboken6"}) for m in imported_modules(path)):
                offenders.append(str(path.relative_to(PACKAGE_ROOT)))
        self.assertEqual(offenders, [])

    def test_plotting_library_only_imported_by_the_renderer(self):
        """ADR-010: what is drawn is decided in the domain; only the renderer knows Matplotlib."""
        users = {
            path.relative_to(PACKAGE_ROOT).parts[:2]
            for path in PACKAGE_ROOT.rglob("*.py")
            if any(violates(m, {"matplotlib"}) for m in imported_modules(path))
        }
        self.assertEqual(users, {("infrastructure", "rendering")})

    def test_no_call_passes_shell_true(self):
        """CLAUDE.md section 8: external programs must never be run with shell=True."""
        offenders = []
        for path in sorted(PACKAGE_ROOT.rglob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                for keyword in node.keywords:
                    if keyword.arg == "shell" and not (
                        isinstance(keyword.value, ast.Constant) and keyword.value.value is False
                    ):
                        offenders.append(f"{path.relative_to(PACKAGE_ROOT)}:{node.lineno}")
        self.assertEqual(offenders, [])

    def test_shell_check_detects_a_violation(self):
        tree = ast.parse("import subprocess\nsubprocess.run('ls', shell=True)\n")
        calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call)]
        flagged = [
            k for c in calls for k in c.keywords if k.arg == "shell" and k.value.value is not False
        ]
        self.assertEqual(len(flagged), 1)
