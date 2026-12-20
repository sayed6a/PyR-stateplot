"""Run by test_texts_shown.py in a process of its own, because the texts are read at the start.

The catalogue is replaced by one that puts every text in brackets. What the window shows
without brackets did not come from the catalogue.
"""

from __future__ import annotations

import gettext
import json
import os
import re
from pathlib import Path

from pyr_stateplot.presentation import texts


class Marked(gettext.NullTranslations):
    def gettext(self, message):
        return f"⟦{message}⟧"

    def ngettext(self, msgid1, msgid2, n):
        return f"⟦{msgid1 if n == 1 else msgid2}⟧"


texts._texts = Marked()  # before any module of the window is imported

from tests.ui.test_graph_figure_view import make_figure, new_graph, window  # noqa: E402, F401

FOUND: dict[str, str] = {}


def unmarked(text: str) -> str:
    """What is left without the marked parts and the markup."""
    while "⟦" in text:
        shorter = re.sub(r"⟦[^⟦⟧]*⟧", " ", text)
        if shorter == text:
            break
        text = shorter
    return " ".join(re.sub(r"<[^>]*>", " ", text).split())


def shown(widget):
    from PySide6.QtWidgets import QComboBox, QListWidget, QTableWidget, QTreeWidget

    yield widget.toolTip()
    yield widget.accessibleName()
    if widget.isWindow():
        yield widget.windowTitle()
    for name in ("text", "title", "placeholderText", "toPlainText"):
        if callable(getattr(widget, name, None)):
            yield getattr(widget, name)()
    if isinstance(widget, QComboBox):
        yield from (widget.itemText(i) for i in range(widget.count()))
    if isinstance(widget, QListWidget):
        yield from (widget.item(i).text() for i in range(widget.count()))
    if isinstance(widget, QTreeWidget):
        columns = range(widget.columnCount())
        yield from (widget.headerItem().text(c) for c in columns)
        for i in range(widget.topLevelItemCount()):
            yield from (widget.topLevelItem(i).text(c) for c in columns)
    if isinstance(widget, QTableWidget):
        for column in range(widget.columnCount()):
            for row in range(-1, widget.rowCount()):
                item = widget.horizontalHeaderItem(column) if row < 0 else widget.item(row, column)
                yield item.text() if item is not None else ""
    for action in widget.actions():
        yield action.text()
        yield action.iconText()


def look(where):
    from PySide6.QtWidgets import QApplication, QWidget

    QApplication.processEvents()
    for top in QApplication.topLevelWidgets():
        for widget in (top, *top.findChildren(QWidget)):
            for text in shown(widget):
                rest = unmarked(text or "")
                if re.search(r"[A-Za-z]{2}", rest):
                    FOUND.setdefault(rest, f"{where}: {type(widget).__name__}")


def test_walk(window, data_files, monkeypatch):  # noqa: F811
    from PySide6.QtWidgets import QDialog

    from pyr_stateplot.domain.graph import GraphType
    from pyr_stateplot.presentation.qt.import_dialog import ImportDialog
    from pyr_stateplot.presentation.qt.levels_dialog import LevelsDialog
    from pyr_stateplot.presentation.qt.project_check import ProjectCheckDialog
    from tests.ui.test_data_grid import wait_until

    def visit(dialog):
        wait_until(lambda: not getattr(dialog, "busy", False))
        look(type(dialog).__name__)
        dialog.done(0)
        return 0

    monkeypatch.setattr(QDialog, "exec", visit)
    assert window.save_action.text() == "⟦&Save⟧"
    for index in range(3):
        window.go_to_section(index)
        look(f"section {index}")
    for kind in (GraphType.MEAN_CI, GraphType.BAR, GraphType.BOX, GraphType.STRIP):
        new_graph(window, kind)
        look(f"graph {kind}")
        window.graph_panel.save()
    panel = make_figure(window)
    for _ in panel.objects():
        panel.select_next(1)
        look("figure")
    panel.save()
    window.analysis_list.setCurrentRow(0)
    window.new_report(linked=True)
    for row in range(window.report_panel.blocks.count()):
        window.report_panel.blocks.setCurrentRow(row)
        look("report")
    window.report_panel.save()
    for name in ("new", "settings", "export_archive", "import_archive", "column_details",
                 "change_type", "derive", "filter", "reshape", "new_design", "guidance",
                 "descriptives", "compare", "run_anova", "two_way", "kruskal", "correlation",
                 "regression", "dataset_graph", "new_figure"):  # fmt: skip
        getattr(window, f"{name}_action").trigger()
    visit(window.quality_dialog())
    visit(ImportDialog(window._datasets, window.session, data_files["reference_groups.csv"]))
    visit(LevelsDialog("dose", ["low"], ["low"], preview_rows=2, ordinal=True))
    visit(ProjectCheckDialog(window._projects, window.session.root))
    Path(os.environ["SHOWN_TEXTS"]).write_text(json.dumps(FOUND, ensure_ascii=False, indent=1))
