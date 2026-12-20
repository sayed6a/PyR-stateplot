"""Nothing that the window says is missing from its catalogue (section 17.5, ADR-028)."""

from __future__ import annotations

import ast
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PRESENTATION = ROOT / "src/pyr_stateplot/presentation"

pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("PySide6") is None, reason="PySide6 not installed"
)

# Shown as they are in every language, or the same word as a name inside the program.
SAME_EVERYWHERE = {
    "utf-8", "utf-8-sig", "windows-1252", "latin-1", "utf-16", "LOD", "LLOQ", "ULOQ", "#CC79A7",
    "experimental unit", "independent experimental unit",  # stored with the design
    "group", "outcome", "measure", "value",  # names of columns and roles
}  # fmt: skip


def literals_outside_the_catalogue():
    inside, every = set(), []
    for path in PRESENTATION.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call) and getattr(node.func, "id", "") in ("tr", "trn"):
                inside.update(id(a) for a in node.args)
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                every.append(node)
    return {node.value.strip() for node in every if id(node) not in inside}


def test_every_text_shown_comes_from_the_catalogue_or_the_core(tmp_path):
    """The whole window is run in a test language that marks each text of the catalogue."""
    result = tmp_path / "shown.json"
    run = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "--no-cov",
         "tests/ui/walk_in_test_language.py"],
        cwd=ROOT,
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen", "SHOWN_TEXTS": str(result)},
        capture_output=True,
        text=True,
        timeout=300,
    )  # fmt: skip
    assert run.returncode == 0, run.stdout[-3000:]
    shown = json.loads(result.read_text(encoding="utf-8"))
    assert len(shown) > 150  # the walk saw the window
    loose = literals_outside_the_catalogue() - SAME_EVERYWHERE
    assert {text: where for text, where in shown.items() if text in loose} == {}
