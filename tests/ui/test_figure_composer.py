"""Offscreen Qt tests for the Figure Composer (M7, ADR-026)."""

from __future__ import annotations

import importlib.util
import sys

import pytest

from tests.ui.test_graph_figure_view import drawn, graph_items, make_figure, scene_drag
from tests.ui.test_graph_figure_view import window as window  # noqa: PLC0414  (shared fixture)

pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("PySide6") is None, reason="PySide6 not installed"
)


def click(panel, x, y, modifier=None):
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    QApplication.processEvents()
    view = panel.view
    QTest.mouseClick(
        view.viewport(), Qt.MouseButton.LeftButton, modifier or Qt.KeyboardModifier.NoModifier,
        view.mapFromScene(QPointF(x, y)),
    )  # fmt: skip
    QApplication.processEvents()


def names(panel):
    return sorted(str(i.object.object_type) for i in panel.selected())


@pytest.fixture
def panel(window):  # noqa: F811
    return make_figure(window)


def state(panel):
    return panel._state()


def boxes(panel, *places):
    """Rectangles at these places, as a starting point without undo steps."""
    from pyr_stateplot.domain.figure import ObjectType

    items = []
    for x, y, w, h in places:
        panel.add_shape(ObjectType.RECTANGLE)
        [item] = panel.selected()
        item.set_rect(x, y, w, h)
        panel.commit("Place")
        items.append(item)
    panel.scene.clearSelection()
    panel.undo_stack.clear()
    return items


def test_shapes_are_added_edited_saved_and_reopened(window, panel):  # noqa: F811
    from pyr_stateplot.domain.figure import ObjectType

    before = len(panel.objects())
    menu = panel.shape_button.menu()
    assert [a.text() for a in menu.actions()] == ["Line", "Arrow", "Rectangle", "Ellipse"]
    for action in menu.actions():
        action.trigger()
    assert names(panel) == ["ellipse"] and len(panel.objects()) == before + 4
    form = panel._form
    assert form.isRowVisible(panel.line_width) and not form.isRowVisible(panel.text)
    assert form.isRowVisible(panel._fill_row) and not form.isRowVisible(panel.reverse_button)
    panel.line_width.setValue(2.5)
    panel.line_colour.ask = lambda _c: "#aa0000"
    panel.line_colour.click()
    panel.filled.setChecked(True)
    panel.fill_colour.ask = lambda _c: "#ddeeff"
    panel.fill_colour.click()
    [ellipse] = panel.selected()
    obj = ellipse.object
    assert (obj.line_width_pt, obj.line_colour, obj.fill_colour) == (2.5, "#aa0000", "#ddeeff")
    panel.h.setValue(0.2)  # smaller than allowed: the field shows what was kept
    assert ellipse.object.height_mm == 0.5 and panel.h.value() == 0.5

    arrow = next(i for i in panel._items.values() if i.object.object_type is ObjectType.ARROW)
    panel.scene.clearSelection()
    arrow.setSelected(True)
    start, end = arrow.object.ends
    panel.reverse_button.click()
    assert arrow.object.ends == (end, start) and form.isRowVisible(panel.reverse_button)
    drawn(panel)
    assert all(i.pixmap is not None for i in panel._items.values())
    assert panel.save()
    expected, figure_id, root = panel.objects(), panel.figure_id, window.session.root
    assert window.close_project() and window.open_project_at(root)
    assert window.show_figure(figure_id)
    drawn(panel)
    assert sorted(panel.objects(), key=lambda o: o.object_id) == sorted(
        expected, key=lambda o: o.object_id
    )
    assert not panel.dirty and not panel.actions_.undo.isEnabled()


def test_line_ends_are_dragged_with_the_mouse(panel):
    from pyr_stateplot.domain.figure import ObjectType

    for item in panel._items.values():
        item.setZValue(-5)
    panel.add_shape(ObjectType.LINE)
    [line] = panel.selected()
    start, end = line.object.ends
    scene_drag(panel, end, (end[0] + 20, end[1] + 15))
    new = line.object.ends
    assert new[0] == pytest.approx(start, abs=1e-9)
    assert new[1] == pytest.approx((end[0] + 20, end[1] + 15), abs=0.8)
    scene_drag(panel, new[1], (start[0] + 30, start[1] - 4))  # past the other end: it turns
    assert line.object.flip_y and line.object.ends[0] == pytest.approx(start, abs=1e-9)
    assert panel.undo_stack.undoText() == "Resize"
    panel.actions_.undo.trigger()
    assert [v for end in line.object.ends for v in end] == pytest.approx([*new[0], *new[1]])


def test_only_the_outline_of_an_unfilled_shape_is_clickable(panel):
    [item] = boxes(panel, (60, 40, 40, 30))
    click(panel, 80, 55)  # the middle: the graph beneath is meant
    assert names(panel) == ["graph"]
    click(panel, 60.2, 60)
    assert panel.selected() == [item]
    item.set_content(fill_colour="#ffffff")
    panel.scene.clearSelection()
    click(panel, 80, 55)
    assert panel.selected() == [item]


def test_several_objects_are_selected_moved_and_moved_back(panel):
    from PySide6.QtCore import Qt

    a, b = graph_items(panel)
    middle = [(i.object.x_mm + 30, i.object.y_mm + 30) for i in (a, b)]
    click(panel, *middle[0])
    click(panel, *middle[1], Qt.KeyboardModifier.ShiftModifier)
    assert panel.selected() == [a, b] and panel.selection.text() == "2 objects selected"
    assert not panel.properties.isEnabled() and not a.resizable
    before = state(panel)
    starts = [(i.object.x_mm, i.object.y_mm) for i in (a, b)]
    scene_drag(panel, middle[0], (middle[0][0] + 8, middle[0][1] + 5))
    shifts = [
        (i.object.x_mm - x, i.object.y_mm - y) for i, (x, y) in zip((a, b), starts, strict=True)
    ]
    assert shifts[0] == pytest.approx(shifts[1])
    assert shifts[0] == pytest.approx((8, 5), abs=0.8)
    assert panel.undo_stack.count() == 1  # one step for both
    panel.actions_.undo.trigger()
    assert state(panel) == before and not panel.dirty
    panel.actions_.redo.trigger()
    assert a.object.x_mm - starts[0][0] == pytest.approx(shifts[0][0])
    click(panel, *middle[0], Qt.KeyboardModifier.ShiftModifier)
    assert panel.selected() == [b]


def test_align_distribute_order_through_the_commands(panel):
    items = boxes(panel, (5, 5, 10, 10), (30, 20, 20, 5), (70, 40, 6, 12))
    commands = panel.actions_
    items[0].setSelected(True)
    assert not any(a.isEnabled() for a in commands.distribute.values())
    for item in items:
        item.setSelected(True)
    commands.distribute["horizontal"].trigger()
    assert [round(i.object.x_mm, 6) for i in items] == [5, 32.5, 70]
    commands.align["top"].trigger()
    assert [i.object.y_mm for i in items] == [5, 5, 5]
    assert panel.undo_stack.undoText() == "Align" and commands.undo.text() == "&Undo Align"
    commands.align["top"].trigger()  # nothing changes, so there is no empty step
    assert panel.undo_stack.count() == 2
    panel.scene.clearSelection()
    items[0].setSelected(True)
    commands.order["front"].trigger()
    assert items[0].zValue() == max(i.zValue() for i in panel._items.values())
    for _ in range(3):
        commands.undo.trigger()
    assert [(i.object.x_mm, i.object.y_mm) for i in items] == [(5, 5), (30, 20), (70, 40)]


def test_a_group_is_selected_moved_and_deleted_as_a_whole(panel):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    a, b, c = boxes(panel, (5, 5, 10, 10), (30, 20, 20, 5), (70, 40, 6, 12))
    a.setSelected(True)
    assert not panel.actions_.group.isEnabled()
    b.setSelected(True)
    panel.actions_.group.trigger()
    assert a.object.group_id == b.object.group_id is not None and c.object.group_id is None
    panel.scene.clearSelection()
    a.setSelected(True)
    assert panel.selected() == [a, b]
    QTest.keyClick(panel.view, Qt.Key.Key_Down)
    assert (a.object.y_mm, b.object.y_mm) == (5.5, 20.5)
    c.setSelected(True)
    panel.toggle_selected(a)
    assert panel.selected() == [c]
    count = len(panel.objects())
    panel.scene.clearSelection()
    b.setSelected(True)
    QTest.keyClick(panel.view, Qt.Key.Key_Delete)
    assert len(panel.objects()) == count - 2
    panel.actions_.undo.trigger()
    assert len(panel.objects()) == count and {i.object.group_id for i in panel.selected()} <= {
        a.object.group_id
    }
    drawn(panel)
    assert all(i.pixmap is not None for i in panel._items.values())  # restored ones are drawn
    item = next(i for i in panel._items.values() if i.object.group_id)
    item.setSelected(True)
    panel.actions_.ungroup.trigger()
    assert not any(i.object.group_id for i in panel._items.values())


def test_a_locked_object_is_neither_moved_nor_changed_nor_deleted(panel):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    item = graph_items(panel)[0]
    item.setSelected(True)
    panel.actions_.lock.trigger()
    assert item.object.locked and panel.actions_.lock.text() == "Unloc&k"
    before = state(panel)
    obj = item.object
    centre = (obj.x_mm + obj.width_mm / 2, obj.y_mm + obj.height_mm / 2)
    scene_drag(panel, centre, (centre[0] + 20, centre[1]))
    scene_drag(panel, (obj.right_mm, obj.bottom_mm), (obj.right_mm - 10, obj.bottom_mm - 10))
    item.setSelected(True)
    for key in (Qt.Key.Key_Left, Qt.Key.Key_Delete):
        QTest.keyClick(panel.view, key)
    assert state(panel) == before and item.isSelected()
    assert not panel.properties.isEnabled() and not panel.remove_button.isEnabled()
    assert panel.selection.text() == "Graph (locked)"
    panel.actions_.lock.trigger()
    assert not item.object.locked
    QTest.keyClick(panel.view, Qt.Key.Key_Left)
    assert item.object.x_mm == obj.x_mm - 0.5


def test_every_kind_of_change_can_be_undone_and_redone(panel, tmp_path):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    from pyr_stateplot.domain.figure import ObjectType

    states = [state(panel)]

    def step(action):
        action()
        states.append(state(panel))

    item = graph_items(panel)[0]
    step(lambda: panel.add_shape(ObjectType.RECTANGLE))
    step(lambda: panel.line_width.setValue(3))
    step(lambda: panel.x.setValue(20))
    step(lambda: panel.add_text(ObjectType.TEXT, "Note"))
    step(lambda: panel.bold.setChecked(True))
    step(lambda: panel.page_height.setValue(120))
    panel.scene.clearSelection()
    item.setSelected(True)
    step(lambda: [QTest.keyClick(panel.view, Qt.Key.Key_Right) for _ in range(4)])  # one step
    step(panel.remove_selected)
    assert panel.undo_stack.count() == len(states) - 1 == len(set(states)) - 1
    for wanted in reversed(states[:-1]):
        panel.actions_.undo.trigger()
        assert state(panel) == wanted
    assert not panel.dirty and not panel.actions_.undo.isEnabled()
    for wanted in states[1:]:
        panel.actions_.redo.trigger()
        assert state(panel) == wanted
    drawn(panel)
    assert panel.save() and panel.actions_.undo.isEnabled()
    panel.actions_.undo.trigger()
    assert panel.dirty  # undo reaches back beyond the last save


def test_page_sizes(panel):
    assert panel.page_size.currentText() == "Own size"
    panel.page_size.setCurrentText("A4")
    panel.page_size.activated.emit(panel.page_size.currentIndex())
    assert (panel.page.width_mm, panel.page.height_mm) == (210, 297)
    assert panel.undo_stack.count() == 1
    panel.turn_button.click()
    assert (panel.page.width_mm, panel.page.height_mm) == (297, 210)
    assert panel.page_size.currentText() == "A4" and panel.page_item.rect().width() == 297
    panel.page_width.setValue(100)
    assert panel.page_size.currentText() == "Own size"
    for _ in range(3):
        panel.actions_.undo.trigger()
    assert (panel.page.width_mm, panel.page.height_mm) == (180, 95) and not panel.dirty
    assert panel.page_item.rect().width() == 180


def test_commands_belong_to_the_view_in_front(window, panel):  # noqa: F811
    from PySide6.QtGui import QKeySequence

    item = graph_items(panel)[0]
    item.setSelected(True)
    item.moveBy(3, 0)
    panel.commit("Move")
    commands, studio = panel.actions_, window.data_studio
    assert commands.undo.isVisible() and not studio.undo_action.isVisible()
    assert commands.undo.isEnabled() and commands.lock.isEnabled()
    assert commands.undo.shortcut() == QKeySequence(QKeySequence.StandardKey.Undo)
    window.tabs.setCurrentIndex(0)
    assert studio.undo_action.isVisible() and not commands.undo.isVisible()
    assert not commands.undo.isEnabled() and not commands.lock.isEnabled()
    window.tabs.setCurrentWidget(panel)
    assert commands.undo.isEnabled() and commands.lock.isEnabled()
    menus = {a.text(): a.menu() for a in window.menuBar().actions()}
    assert commands.group in menus["F&igure"].actions()
    assert commands.undo in menus["&Edit"].actions()


def widest_controls(side, count=5):
    """Name the widest visible controls, so a failure on another system says which one."""
    from PySide6.QtWidgets import QWidget

    shown = [w for w in side.findChildren(QWidget) if w.isVisibleTo(side)]
    shown.sort(key=lambda w: w.minimumSizeHint().width(), reverse=True)
    return [
        (
            type(w).__name__,
            w.objectName() or getattr(w, "text", lambda: "")()[:30],
            w.minimumSizeHint().width(),
        )
        for w in shown[:count]
    ]


def test_the_controls_fit_in_their_pane(window, panel):  # noqa: F811
    from PySide6.QtWidgets import QScrollArea

    from pyr_stateplot.domain.figure import ObjectType

    panel.graphs.addItem("a graph with a very long name that goes on and on", "x")
    [pane] = panel.findChildren(QScrollArea)
    for kind in ObjectType:
        if kind in (ObjectType.GRAPH, ObjectType.IMAGE):
            continue
        add = panel.add_shape if kind.value in "line arrow rectangle ellipse" else None
        _ = add(kind) if add else panel.add_text(kind, "Text")
        width = panel._side.minimumSizeHint().width()
        assert width <= pane.minimumWidth() - 16, (kind, width, widest_controls(panel._side))
        assert pane.maximumWidth() >= pane.minimumWidth()
        if sys.platform == "darwin":  # the designed width, where the controls fit in it
            assert (pane.minimumWidth(), pane.maximumWidth()) == (310, 330), (
                kind,
                width,
                widest_controls(panel._side),
            )
    panel.select_all()
    assert panel.properties.isHidden()  # no stale values of one of them


def test_the_pane_widens_when_its_controls_are_drawn_wider(window, panel):  # noqa: F811
    """As on Windows, where text and buttons are drawn much wider than on macOS."""
    from PySide6.QtWidgets import QScrollArea

    from pyr_stateplot.domain.figure import ObjectType

    [pane] = panel.findChildren(QScrollArea)
    # (A larger font would do the same, but the application's style sheet overrides it.)
    panel.remove_button.setMinimumWidth(380)
    panel.reverse_button.setMinimumWidth(420)  # a row shown for arrows only
    for kind in (ObjectType.TEXT, ObjectType.ARROW, ObjectType.RECTANGLE):
        _ = panel.add_text(kind, "Text") if kind is ObjectType.TEXT else panel.add_shape(kind)
        width = panel._side.minimumSizeHint().width()
        assert pane.minimumWidth() > (430 if kind is ObjectType.ARROW else 380), kind
        assert width <= pane.minimumWidth() - 16, (kind, width, widest_controls(panel._side))
