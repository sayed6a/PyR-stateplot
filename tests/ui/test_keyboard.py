"""Every view and dialog can be used without a mouse (PRD v1.0 section 17.4, ADR-028)."""

from __future__ import annotations

import importlib.util

import pytest

from tests.fixtures.analysis import StubEngine
from tests.ui.test_graph_figure_view import (  # noqa: F401  (window: shared fixture)
    drawn,
    make_figure,
    new_graph,
    window,
)

pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("PySide6") is None, reason="PySide6 not installed"
)


@pytest.fixture
def keys(app):
    """The application as it is started, with its theme, Tab setting and focus ring."""
    from PySide6.QtCore import Qt

    from pyr_stateplot.presentation.qt import keyboard, theme

    hints = app.styleHints()
    before, styles = hints.tabFocusBehavior(), app.styleSheet()
    theme.apply(app)
    hints.setTabFocusBehavior(Qt.TabFocusBehavior(3))  # the macOS default: texts and lists only
    keyboard.set_up(app)
    yield app
    app.focusChanged.disconnect(keyboard._focus_changed)
    hints.setTabFocusBehavior(before)
    app.setStyleSheet(styles)


def press(widget, key, modifiers=None):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    QTest.keyClick(widget, key, modifiers or Qt.KeyboardModifier.NoModifier)
    QApplication.processEvents()


def controls(top):
    """What a user operates or reads with the keyboard, without the parts Qt makes."""
    from PySide6.QtWidgets import (
        QAbstractButton,
        QAbstractScrollArea,
        QAbstractSpinBox,
        QComboBox,
        QHeaderView,
        QLineEdit,
        QSplitterHandle,
        QTabBar,
        QTableView,
        QToolBar,
        QWidget,
    )

    from pyr_stateplot.presentation.qt.keyboard import CellTable

    kinds = (
        QAbstractButton, QAbstractScrollArea, QAbstractSpinBox, QComboBox, QLineEdit,
        QSplitterHandle,
    )  # fmt: skip
    for widget in top.findChildren(QWidget):
        parent = widget.parentWidget()
        if not isinstance(widget, kinds) or isinstance(widget, QHeaderView):
            continue
        if widget.window() is not top or not (widget.isVisible() and widget.isEnabled()):
            continue
        if isinstance(parent, (QAbstractSpinBox, QComboBox, QLineEdit, QTabBar, QToolBar)):
            continue  # part of another control, or a toolbar button that a menu repeats
        if isinstance(parent, QTableView):  # the button in the corner of a table
            continue
        if parent is not None and isinstance(parent.parentWidget(), CellTable):
            continue  # used from its cell
        yield widget


def describe(widget):
    text = widget.accessibleName()
    for source in ("text", "title", "placeholderText"):
        if not text and hasattr(widget, source):
            text = getattr(widget, source)()
    return f"{type(widget).__name__}[{text or widget.objectName()}]"


def has_name(widget):
    from PySide6.QtWidgets import QAbstractButton, QLabel, QSplitterHandle

    if widget.accessibleName() or isinstance(widget, QSplitterHandle):
        return True
    if isinstance(widget, QAbstractButton):
        return any(c.isalpha() for c in widget.text())
    labels = widget.window().findChildren(QLabel)
    return any(label.buddy() is widget and label.text() for label in labels)


def in_sight(widget):
    """Not cut off by the panes around it. (visibleRegion leaves out what children cover.)"""
    area = widget.rect()
    while not widget.isWindow() and not area.isEmpty():
        area = area.translated(widget.pos()) & widget.parentWidget().rect()
        widget = widget.parentWidget()
    return not area.isEmpty()


def walk(top, backwards=False):
    """Press Tab until the first control comes round again."""
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication, QTextBrowser

    from pyr_stateplot.presentation.qt.keyboard import ring_of

    key = Qt.Key.Key_Backtab if backwards else Qt.Key.Key_Tab
    stops, links = [], 0
    press(QApplication.focusWidget() or top, key)
    while True:
        here = QApplication.focusWidget()
        assert here is not None, f"nothing has the keyboard after {describe(stops[-1])}"
        if stops and here is stops[-1] and isinstance(here, QTextBrowser):
            links += 1  # Tab goes through the links of a text before it leaves the text
            assert links < 100, f"Tab stays at {describe(here)}"
            press(here, key)
            continue
        if here in stops:
            assert here is stops[0], f"Tab stays at {describe(here)}"
            return stops
        assert in_sight(here), f"{describe(here)} is out of sight"
        assert ring_of(top).isVisible(), f"no ring at {describe(here)}"
        stops.append(here)
        press(here, key)


def check(top, where):
    """Every control is reached, in both directions, and has a name."""
    from PySide6.QtWidgets import QAbstractScrollArea, QApplication, QRadioButton, QToolBar

    QApplication.processEvents()
    stops = walk(top)
    problems = []
    for widget in controls(top):
        # One button of a group is a stop; the arrow keys choose another.
        radio = isinstance(widget, QRadioButton) and any(
            isinstance(s, QRadioButton) and s.parent() is widget.parent() for s in stops
        )
        # A pane of controls needs no stop of its own.
        pane = isinstance(widget, QAbstractScrollArea) and any(
            widget is not s and widget.isAncestorOf(s) for s in stops
        )
        if widget not in stops and not radio and not pane:
            problems.append(f"{where}: {describe(widget)} is not reached")
        if not has_name(widget) and not pane:
            problems.append(f"{where}: {describe(widget)} has no name")
    assert problems == []
    assert not any(isinstance(s.parentWidget(), QToolBar) for s in stops)  # the menus have it all
    assert set(walk(top, backwards=True)) == set(stops)
    return stops


def test_every_view_can_be_used_with_the_keyboard(keys, window):  # noqa: F811
    from pyr_stateplot.domain.graph import GraphType

    window.show()
    window.activateWindow()
    for index, name in enumerate(("data", "design", "analysis")):
        window.go_to_section(index)
        check(window, name)
    new_graph(window, GraphType.MEAN_CI)
    check(window, "graph")
    panel = make_figure(window)
    check(window, "figure")
    panel.select_next(1)
    check(window, "figure with one object selected")
    window.figure_panel.save()
    window.analysis_list.setCurrentRow(0)
    window.new_report(linked=True)
    check(window, "report")


def test_every_dialog_can_be_used_with_the_keyboard(
    keys,
    window,  # noqa: F811
    data_files,
    monkeypatch,
):
    from PySide6.QtWidgets import QApplication, QDialog, QDialogButtonBox

    from pyr_stateplot.domain.graph import GraphType
    from pyr_stateplot.presentation.qt.import_dialog import ImportDialog
    from pyr_stateplot.presentation.qt.levels_dialog import LevelsDialog
    from pyr_stateplot.presentation.qt.project_check import ProjectCheckDialog
    from tests.ui.test_data_grid import wait_until

    shown = []

    def look(dialog):
        name = type(dialog).__name__
        dialog.show()
        dialog.activateWindow()
        wait_until(lambda: not getattr(dialog, "busy", False))
        if name == "FilterDialog":
            dialog.add_condition()  # a row made after everything else
        QApplication.processEvents()
        opens = dialog.focusWidget()
        stops = check(dialog, name)
        assert stops[-1] is opens, f"{name} opens at {opens and describe(opens)}"
        order = [opens, *stops[:-1]]  # the walk began one step after it
        # It opens at a field, and the buttons that close the dialog come last.
        boxes = dialog.findChildren(QDialogButtonBox)
        ends = [getattr(dialog, b, None) for b in ("start_button", "close_button")]
        last = [s in ends or any(b.isAncestorOf(s) for b in boxes) for s in order]
        assert any(last) and not last[0], f"{name} opens at {describe(opens)}"
        assert last == sorted(last), f"{name}: {[describe(s) for s in order]}"
        if name == "FilterDialog":
            rows = [[i for i, s in enumerate(order) if r.isAncestorOf(s)] for r in dialog.rows]
            assert len(rows) == 2 and rows[0][-1] + 1 == rows[1][0], [describe(s) for s in order]
        shown.append(name)
        dialog.done(0)

    monkeypatch.setattr(QDialog, "exec", lambda self: look(self) or 0)
    for name in ("new", "settings", "export_archive", "import_archive", "new_data_table",
                 "column_details", "change_type", "derive", "filter", "reshape", "summarise",
                 "units", "measures",
                 "new_design", "guidance",
                 "descriptives", "compare", "run_anova", "two_way", "kruskal", "correlation",
                 "regression", "dataset_graph"):  # fmt: skip
        window.show()
        window.activateWindow()
        action = getattr(window, f"{name}_action")
        assert action.isEnabled(), name
        action.trigger()
    panel = new_graph(window, GraphType.MEAN_CI)
    assert panel.save()
    look(panel.export_dialog())
    window.new_figure_action.trigger()
    look(window.quality_dialog())
    look(ImportDialog(window._datasets, window.session, data_files["reference_groups.csv"]))
    look(LevelsDialog("dose", ["low", "high"], ["low"], preview_rows=2, ordinal=True))
    look(ProjectCheckDialog(window._projects, window.session.root))
    look(window.show_help("guide"))
    look(window.show_help("notices"))
    assert len(set(shown)) == 30, sorted(set(shown))


def test_the_ring_follows_the_control_and_yields_to_the_mouse(keys):
    from PySide6.QtCore import QPoint, QRect, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QLineEdit, QPushButton, QScrollArea, QVBoxLayout, QWidget

    from pyr_stateplot.presentation.qt.keyboard import ring_of

    area, inner = QScrollArea(), QWidget()
    layout = QVBoxLayout(inner)
    buttons = [QPushButton(str(i)) for i in range(30)]
    for button in buttons:
        layout.addWidget(button)
    field = QLineEdit()
    layout.addWidget(field)
    area.setWidget(inner)
    area.resize(200, 160)
    area.show()
    area.activateWindow()
    keys.processEvents()
    ring = ring_of(area)
    try:
        buttons[1].setFocus(Qt.FocusReason.TabFocusReason)
        keys.processEvents()
        middle = buttons[1].rect().center()  # wide buttons can begin outside the area
        assert ring.isVisible() and ring.geometry().contains(buttons[1].mapTo(area, middle))
        # Around the part of the button that can be seen: on Windows the scroll bar takes
        # room, so a button wider than the rest is cut at the edge of the scrolled area.
        port = area.viewport()
        seen = QRect(buttons[1].mapTo(area, QPoint()), buttons[1].size()) & QRect(
            port.mapTo(area, QPoint()), port.size()
        )
        assert ring.geometry() == seen.adjusted(-2, -2, 2, 2) & area.rect()
        area.verticalScrollBar().setValue(10)
        assert ring.geometry().contains(buttons[1].mapTo(area, middle))
        area.verticalScrollBar().setValue(area.verticalScrollBar().maximum())
        assert ring.isHidden()  # scrolled out of sight
        QTest.mouseClick(field, Qt.MouseButton.LeftButton)
        assert field.hasFocus() and ring.isVisible()  # a text field always shows it
        buttons[29].setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        QTest.mouseClick(buttons[29], Qt.MouseButton.LeftButton)
        assert buttons[29].hasFocus() and ring.isHidden()
        shown = ring.grab().toImage()
        assert not shown.isNull()
    finally:
        area.close()
        area.deleteLater()


def test_layout_items_are_never_fetched():
    """``itemAt`` now and then gave a new list the type of a deleted space, in 3 of 20 runs."""
    from pathlib import Path

    from pyr_stateplot.presentation import qt

    for file in Path(qt.__file__).parent.rglob("*.py"):
        assert ".itemAt(" not in file.read_text(encoding="utf-8"), file.name


def test_controls_are_found_in_the_order_of_nested_layouts(app):
    from PySide6.QtWidgets import QFormLayout, QHBoxLayout, QLineEdit, QVBoxLayout, QWidget

    from pyr_stateplot.presentation.qt.keyboard import _controls

    pane = QWidget()
    made = [QLineEdit(str(i), pane) for i in range(6)]  # made in another order than laid out
    outer, row, form = QVBoxLayout(pane), QHBoxLayout(), QFormLayout()
    outer.addWidget(made[3])
    outer.addStretch(1)
    outer.addLayout(row)
    row.addWidget(made[5])
    row.addStretch(1)
    row.addWidget(made[1])
    outer.addWidget(made[4])
    outer.addLayout(form)
    form.addRow("a", made[2])
    form.addRow("b", made[0])
    assert [w.text() for w in _controls(pane)] == ["3", "5", "1", "4", "2", "0"]


def test_the_ring_stays_inside_the_pane(keys):
    """Around the visible part of a control, not over what stands beside the pane."""
    from PySide6.QtCore import QPoint, QRect, Qt
    from PySide6.QtWidgets import QLabel, QPushButton, QScrollArea, QVBoxLayout, QWidget

    from pyr_stateplot.presentation.qt.keyboard import RING_WIDTH, ring_of

    top, pane, tall = QWidget(), QScrollArea(), QPushButton("tall")
    layout = QVBoxLayout(top)
    layout.addWidget(QLabel("above"))
    layout.addWidget(pane)
    layout.addWidget(QLabel("below"))
    tall.setFixedSize(100, 600)
    pane.setWidget(tall)
    top.resize(200, 200)
    top.show()
    top.activateWindow()
    try:
        tall.setFocus(Qt.FocusReason.TabFocusReason)
        pane.verticalScrollBar().setValue(100)  # cut off above and below
        keys.processEvents()
        seen = QRect(pane.mapTo(top, QPoint(0, 0)), pane.size())
        edge = RING_WIDTH
        ring = ring_of(top)
        assert ring.isVisible()
        assert seen.adjusted(-edge, -edge, edge, edge).contains(ring.geometry())
    finally:
        top.close()
        top.deleteLater()


def test_boxes_and_buttons_in_cells_are_used_from_the_cell(keys):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QComboBox, QPushButton, QTableWidgetItem

    from pyr_stateplot.presentation.qt.keyboard import CellTable

    table = CellTable(1, 3)
    table.setItem(0, 0, QTableWidgetItem("name"))
    box, button, clicks = QComboBox(), QPushButton("Set…"), []
    box.addItems(["a", "b"])
    button.clicked.connect(lambda: clicks.append(1))
    table.setCellWidget(0, 1, box)
    table.setCellWidget(0, 2, button)
    table.show()
    table.activateWindow()
    table.setFocus(Qt.FocusReason.TabFocusReason)
    keys.processEvents()
    try:
        assert (table.currentRow(), table.currentColumn()) == (0, 0)
        assert table._mark.isHidden()  # the selected cell itself is seen
        press(table, Qt.Key.Key_Right)
        assert table._mark.isVisible()
        assert table._mark.geometry() == table.visualItemRect(table.item(0, 1) or _cell(table))
        press(table, Qt.Key.Key_Space)
        assert box.view().isVisible()
        press(box.view(), Qt.Key.Key_Down)
        press(box.view(), Qt.Key.Key_Return)
        assert box.currentText() == "b" and table.window().focusWidget() is table
        press(table, Qt.Key.Key_Right)
        press(table, Qt.Key.Key_Return)
        assert clicks == [1]
        button.setEnabled(False)
        press(table, Qt.Key.Key_F2)
        assert clicks == [1]
        box.setEnabled(False)  # Qt would open it all the same
        press(table, Qt.Key.Key_Left)
        press(table, Qt.Key.Key_Space)
        assert not box.view().isVisible()
    finally:
        table.close()
        table.deleteLater()


def _cell(table):
    from PySide6.QtWidgets import QTableWidgetItem

    item = QTableWidgetItem()
    table.setItem(0, 1, item)
    return item


def test_text_to_copy_can_be_read_and_left_with_the_keyboard(keys):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QLineEdit, QVBoxLayout, QWidget

    from pyr_stateplot.presentation.qt.keyboard import read_only_text

    window, text, after = QWidget(), read_only_text(), QLineEdit()  # noqa: F811
    layout = QVBoxLayout(window)
    layout.addWidget(text)
    layout.addWidget(after)
    text.setPlainText("Points: one unit each")
    window.show()
    window.activateWindow()
    text.setFocus()
    keys.processEvents()
    try:
        for _ in range(6):
            press(text, Qt.Key.Key_Right, Qt.KeyboardModifier.ShiftModifier)
        assert text.textCursor().selectedText() == "Points"
        press(text, Qt.Key.Key_X)
        assert text.toPlainText() == "Points: one unit each"
        press(text, Qt.Key.Key_Tab)
        assert after.hasFocus()
    finally:
        window.close()
        window.deleteLater()


def test_panes_and_sections_have_keys(keys, window):  # noqa: F811
    from PySide6.QtCore import Qt

    window.show()
    window.activateWindow()
    control = Qt.KeyboardModifier.ControlModifier
    press(window, Qt.Key.Key_2, control)
    assert window.sections.current_index() == 1 and window.experiment_list.hasFocus()
    press(window, Qt.Key.Key_1, control)
    assert window.dataset_list.hasFocus()
    view = window.data_studio
    press(window.dataset_list, Qt.Key.Key_F6)
    assert view.isAncestorOf(keys.focusWidget())
    view.table_view.setFocus()
    press(view.table_view, Qt.Key.Key_F6)
    assert window.inspector.hasFocus()
    press(window.inspector, Qt.Key.Key_F6)
    assert window.sections.hasFocus()
    press(window.sections, Qt.Key.Key_F6, Qt.KeyboardModifier.ShiftModifier)
    assert window.inspector.hasFocus()  # backwards, round to the last pane
    press(window.inspector, Qt.Key.Key_F6, Qt.KeyboardModifier.ShiftModifier)
    assert view.table_view.hasFocus()  # the control last used there

    splitter = window.workspace_splitter
    before = splitter.sizes()
    handle = splitter.handle(1)
    press(handle, Qt.Key.Key_Right)
    assert splitter.sizes()[0] == before[0] + 20
    press(handle, Qt.Key.Key_Left)
    assert splitter.sizes()[0] == before[0]
    press(handle, Qt.Key.Key_Up)  # not its direction
    assert splitter.sizes()[0] == before[0]


def test_sorting_needs_no_mouse(keys, window):  # noqa: F811
    from PySide6.QtCore import Qt

    studio = window.data_studio
    up, down, stored = studio.sort_actions
    assert up.isEnabled() and not stored.isEnabled()
    column = [c.name for c in studio.version.columns].index("response")
    studio.table_view.setCurrentIndex(studio.table_model.index(0, column))

    def values():
        model = studio.table_model
        return [float(model.text(model.stored_row(r), column)) for r in range(model.rowCount())]

    original = values()
    down.trigger()
    assert values() == sorted(original, reverse=True) != original
    up.trigger()
    assert values() == sorted(original)
    stored.trigger()
    assert values() == original and not stored.isEnabled()

    window.go_to_section(0)
    table = window.dataset_list
    table.add_row("x", ["AAA", "", "9999"])
    window.sort_list_menu.aboutToShow.emit()
    by_name = window.sort_list_menu.actions()[0]
    assert by_name.text() == "Name" and not by_name.isChecked()
    by_name.trigger()
    assert table.identifier_at(0) == "x"
    table.sort_by(0)
    assert table.identifier_at(table.count() - 1) == "x"
    assert table.header().sortIndicatorOrder() is Qt.SortOrder.DescendingOrder


def test_objects_on_the_page_are_selected_with_the_keyboard(keys, window):  # noqa: F811
    from PySide6.QtCore import Qt

    panel = make_figure(window)
    window.show()
    window.activateWindow()
    control = Qt.KeyboardModifier.ControlModifier
    both = control | Qt.KeyboardModifier.ShiftModifier
    order = sorted(panel.objects(), key=lambda o: (o.y_mm, o.x_mm, o.object_id))
    ids = [o.object_id for o in order]
    assert len(ids) >= 4
    panel.scene.clearSelection()
    panel.view.setFocus()
    press(panel.view, Qt.Key.Key_Down, control)
    assert panel.selected_ids() == {ids[0]}
    press(panel.view, Qt.Key.Key_Down, control)
    assert panel.selected_ids() == {ids[1]}
    press(panel.view, Qt.Key.Key_Down, both)
    assert panel.selected_ids() == {ids[1], ids[2]}
    press(panel.view, Qt.Key.Key_Up, control)
    assert panel.selected_ids() == {ids[1]}
    press(panel.view, Qt.Key.Key_Up, control)
    press(panel.view, Qt.Key.Key_Up, control)  # round to the last one
    assert panel.selected_ids() == {ids[-1]}
    panel.scene.clearSelection()
    panel.select_next(1)
    panel.select_next(1, extend=True)
    panel.group()
    press(panel.view, Qt.Key.Key_Down, control)
    assert panel.selected_ids() == {ids[2]}
    press(panel.view, Qt.Key.Key_Up, control)
    assert panel.selected_ids() == {ids[0], ids[1]}  # a group is one stop
    panel.scene.clearSelection()
    press(panel.view, Qt.Key.Key_Down, control)
    assert panel.selected_ids() == {ids[0], ids[1]}
    press(panel.view, Qt.Key.Key_Down, control)
    assert panel.selected_ids() == {ids[2]}  # and not the group's second member
    press(panel.view, Qt.Key.Key_Up, control)
    x = panel.item(ids[0]).pos().x()
    press(panel.view, Qt.Key.Key_Right)
    assert panel.item(ids[0]).pos().x() == x + 0.5


def test_save_acts_on_the_view_in_front(keys, window):  # noqa: F811
    from pyr_stateplot.domain.graph import GraphType

    window.show()
    window.activateWindow()
    assert not window.save_action.isEnabled()
    panel = new_graph(window, GraphType.STRIP)
    assert window.save_action.isEnabled()
    window.go_to_section(0)
    assert not window.save_action.isEnabled()  # the graph is not in front
    window.go_to_section(3)
    window.save_action.trigger()
    assert not panel.dirty and window.graph_list.count() == 1
    assert not window.save_action.isEnabled()


def test_menus_have_distinct_keys(app):
    """On Windows Alt and a letter opens a menu; a letter used twice only moves between them."""
    import re
    from collections import Counter

    from pyr_stateplot.presentation.qt.main_window import MainWindow

    main = MainWindow()
    try:
        problems, shortcuts = [], Counter()

        def look(name, actions):
            letters = Counter(
                m[1].lower()
                for a in actions
                if a.isVisible() and (m := re.search(r"&(\w)", a.text()))
            )
            problems.extend(f"{name}: {k}" for k, n in letters.items() if n > 1)
            for action in actions:
                shortcuts.update(s.toString() for s in action.shortcuts())
                if action.menu() is not None:
                    look(action.text(), action.menu().actions())

        look("menu bar", main.menuBar().actions())
        assert problems == []
        # Each of the three editors has its own undo and redo, and only one is shown.
        repeated = {k for k, n in shortcuts.items() if n > 1}
        assert len(repeated) == 2, repeated
    finally:
        main.close()


def test_every_toolbar_command_is_in_a_menu(app):
    from PySide6.QtWidgets import QToolButton

    from pyr_stateplot.presentation.qt.main_window import MainWindow

    main = MainWindow()
    try:

        def inside(actions):
            for action in actions:
                yield action
                if action.menu() is not None:
                    yield from inside(action.menu().actions())

        in_menus = list(inside(main.menuBar().actions()))
        for button in main.main_toolbar.findChildren(QToolButton):
            actions = button.menu().actions() if button.menu() else button.actions()
            for action in actions:
                assert action.isSeparator() or action in in_menus, action.text()
    finally:
        main.close()


assert StubEngine  # used by the shared fixture
