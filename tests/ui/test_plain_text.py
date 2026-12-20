"""Names from a project or file are shown as they are; markup in them is never followed."""

from __future__ import annotations

import ast
import importlib.util
from pathlib import Path

import pytest

from tests.fixtures.analysis import StubEngine

pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("PySide6") is None, reason="PySide6 not installed"
)
PRESENTATION = Path(__file__).resolve().parents[2] / "src/pyr_stateplot/presentation"
# 300 x 200 pixels: a label that followed the markup would be at least that high.
WIDTH, HEIGHT = 300, 200


@pytest.fixture
def hostile(app, tmp_path):
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImage

    picture = QImage(WIDTH, HEIGHT, QImage.Format.Format_RGB32)
    picture.fill(Qt.GlobalColor.red)
    assert picture.save(str(tmp_path / "p.png"))
    return f"<img src='{tmp_path / 'p.png'}'>"


def test_qt_follows_markup_unless_it_is_told_not_to(hostile):
    """Why this module exists. If the first line fails, Qt has changed and the rest is moot."""
    from PySide6.QtWidgets import QLabel

    from pyr_stateplot.presentation.qt.plain_text import plain, plain_label

    assert QLabel(hostile).sizeHint().height() >= HEIGHT
    assert plain_label(hostile).sizeHint().height() < 50
    assert plain_label(hostile).text() == hostile
    assert QLabel(plain(hostile)).sizeHint().height() < 50


def test_plain_text_survives_unchanged(app):
    from PySide6.QtGui import QTextDocument

    from pyr_stateplot.presentation.qt.plain_text import plain

    assert plain("R^2 of 'A' > 0.5") == "R^2 of 'A' > 0.5"
    for text in ("dose <0.5 & >0.1", "R&D  two spaces", "&lt;b&gt;", "a<b\nsecond line"):
        document = QTextDocument()
        document.setHtml(plain(text))
        assert document.toPlainText() == text


def shown_texts(window):
    """(where, text Qt would read as HTML) for every label, tooltip and item of the program."""
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import (
        QApplication,
        QLabel,
        QListWidget,
        QTableWidget,
        QTreeWidget,
        QTreeWidgetItemIterator,
    )

    for widget in QApplication.allWidgets():
        name = f"{type(widget.window()).__name__}.{widget.objectName() or type(widget).__name__}"
        yield f"{name} tooltip", widget.toolTip()
        if isinstance(widget, QLabel) and widget.textFormat() is not Qt.TextFormat.PlainText:
            yield name, widget.text()
        if isinstance(widget, QListWidget):
            for row in range(widget.count()):
                yield f"{name} item", widget.item(row).toolTip()
        if isinstance(widget, QTableWidget):
            for row in range(widget.rowCount()):
                for column in range(widget.columnCount()):
                    item = widget.item(row, column)
                    yield f"{name} cell", item.toolTip() if item else ""
        if isinstance(widget, QTreeWidget):
            items = QTreeWidgetItemIterator(widget)
            while items.value():
                for column in range(widget.columnCount()):
                    yield f"{name} item", items.value().toolTip(column)
                items += 1
    model = window.data_studio.table_model
    for column in range(model.columnCount()):
        role = Qt.ItemDataRole.ToolTipRole
        yield "table header", model.headerData(column, Qt.Orientation.Horizontal, role)


def test_hostile_names_are_shown_as_text_everywhere(app, tmp_path, hostile, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    from pyr_stateplot.domain.dataset import ColumnRole
    from pyr_stateplot.domain.errors import ProjectError
    from pyr_stateplot.domain.graph import GraphType
    from tests.ui.test_analysis_view import make_window
    from tests.ui.test_data_grid import import_through_dialog, wait_until
    from tests.ui.test_graph_figure_view import new_graph

    boxes = []
    for name in ("warning", "information", "question"):
        monkeypatch.setattr(QMessageBox, name, lambda *args: boxes.append(args[2]))
    found = []

    def look(where):
        texts = [
            (w, t)
            for w, t in shown_texts(window)
            if t and any(m in t for m in ("<img", "<i>g</i>", "<i>y</i>"))
        ]
        found.extend(f"{where}: {w}: {t[:60]}" for w, t in texts)

    window = make_window(tmp_path, StubEngine())
    window.ask_unsaved = lambda _what: "discard"
    try:
        assert window.close_project()
        root = tmp_path / "Hostile"
        assert window.create_project_at(root, "Study", hostile)
        look("project")
        source = tmp_path / "groups.csv"
        rows = [
            f"u{n},{group},{n % 5 + 1.5}"
            for n, group in enumerate(["Control"] * 6 + ["Low"] * 6 + ["High"] * 6)
        ]
        source.write_text("\n".join([f"{hostile} id,<i>g</i>,<i>y</i>", *rows]) + "\n")
        import_through_dialog(
            window, source, hostile,
            c0={"role": ColumnRole.EXPERIMENTAL_UNIT_ID}, c1={"role": ColumnRole.GROUP},
            c2={"role": ColumnRole.OUTCOME},
        )  # fmt: skip
        look("dataset")
        design = window.new_design()
        design.name.setText(hostile)
        wait_until(lambda: design.proposal is not None and not design.busy)
        design.independent.setChecked(True)
        design.reference.setCurrentText("Control")
        look("design")
        design.create()
        wait_until(lambda: not design.busy)
        look("experiment")
        dialog = window.run_analysis_dialog()
        wait_until(lambda: dialog.plan is not None and not dialog.busy)
        look("analysis dialog")
        dialog.start()
        wait_until(lambda: not dialog.busy)
        look("analysis")
        panel = new_graph(window, GraphType.STRIP)
        assert panel.last_preview is not None, panel.banner.text()
        assert panel.last_preview.png is not None
        look("graph")
        window._error("Title", ProjectError(hostile))
        assert boxes and not any("<img" in text for text in boxes)
        assert window.project_hint.text() == hostile  # the name itself is kept
        assert hostile in window.table_title.text()
    finally:
        window.close()
        window.deleteLater()
    assert found == []


SAFE_CALLS = ("plain(", "issues_html(")


def is_tr(node):
    return isinstance(node, ast.Call) and getattr(node.func, "id", "") in ("tr", "trn")


def is_safe(node):
    """A constant, or a text that went through :func:`plain`."""
    if isinstance(node, ast.IfExp):
        return is_safe(node.body) and is_safe(node.orelse)
    if isinstance(node, ast.Constant) or ast.unparse(node).startswith(SAFE_CALLS):
        return True
    if is_tr(node):  # a text of the catalogue is safe, the values put into it are not
        return not node.keywords
    return isinstance(node, ast.BinOp) and is_safe(node.left) and is_safe(node.right)


# Tooltips made of the program's own words and colours.
OWN_TOOLTIPS = {"own_colours.py": 1, "figure_controls.py": 2}


def test_new_labels_tooltips_and_messages_must_choose():
    """A changing text needs ``plain``, ``plain_label`` or ``rich_label``."""
    problems, own = [], {}
    for path in sorted(PRESENTATION.rglob("*.py")):
        if path.name == "plain_text.py":
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(node, ast.Call):
                continue
            name = ast.unparse(node.func)
            where = f"{path.name}:{node.lineno}"
            if name.endswith(".setToolTip") and not is_safe(node.args[-1]):
                if path.name in OWN_TOOLTIPS:
                    own[path.name] = own.get(path.name, 0) + 1
                else:
                    problems.append(f"{where} {ast.unparse(node)}")
            if name == "QLabel" and node.args and not is_safe(node.args[0]):
                if isinstance(node.args[0], ast.JoinedStr) or is_tr(node.args[0]):
                    problems.append(f"{where} {ast.unparse(node)}")
            if name in {f"QMessageBox.{k}" for k in ("warning", "question", "information")}:
                text = node.args[2]
                counted = is_tr(text) and {k.arg for k in text.keywords} <= {"count", "what"}
                if not is_safe(text) and not counted:
                    problems.append(f"{where} {ast.unparse(node)[:100]}")
    assert problems == []
    assert own == OWN_TOOLTIPS
