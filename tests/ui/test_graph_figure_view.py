"""Offscreen Qt tests for P5: graph editor, figure page, export, unsaved work, upgrade."""

from __future__ import annotations

import importlib.util
import sqlite3
import time

import pytest

from tests.fixtures.analysis import StubEngine

pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("PySide6") is None, reason="PySide6 not installed"
)


@pytest.fixture
def window(app, tmp_path, data_files):
    """The reference project with one analysis, through the window."""
    from tests.ui.test_analysis_view import make_window, prepare_reference
    from tests.ui.test_data_grid import wait_until

    main = make_window(tmp_path, StubEngine())
    main.asked = []

    def never_ask(what):
        main.asked.append(what)
        return main.answer

    main.answer = "discard"
    main.ask_unsaved = never_ask
    dialog = prepare_reference(main, data_files)
    dialog.start()
    wait_until(lambda: not dialog.busy)
    yield main
    main.answer = "discard"
    main.close()
    main.deleteLater()


def drawn(panel):
    from tests.ui.test_data_grid import wait_until

    wait_until(lambda: not panel.busy)


def new_graph(window, kind):
    assert window.new_graph_from_analysis(kind)
    drawn(window.graph_panel)
    return window.graph_panel


def saved_graphs(window):
    from pyr_stateplot.domain.graph import GraphType

    ids = []
    for kind in (GraphType.STRIP, GraphType.MEAN_CI):
        panel = new_graph(window, kind)
        assert panel.save()
        ids.append(panel.graph_id)
    return ids


def make_figure(window):
    a, b = saved_graphs(window)
    assert window.new_two_panel_figure("Figure 1", a, b, "Reference study")
    drawn(window.figure_panel)
    return window.figure_panel


def graph_items(panel):
    return [i for i in panel._items.values() if i.object.graph_id]


def scene_drag(panel, start, end):
    """Press, move and release the left button at scene positions (millimetres)."""
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    view = panel.view
    viewport = view.viewport()
    button = Qt.MouseButton.LeftButton
    none = Qt.KeyboardModifier.NoModifier
    QApplication.processEvents()  # finish any pending layout: it moves the page on screen
    first, last = (view.mapFromScene(QPointF(*p)) for p in (start, end))
    QTest.mouseMove(viewport, first)
    QTest.mousePress(viewport, button, none, first)
    for step in range(1, 6):
        QTest.mouseMove(viewport, first + (last - first) * (step / 5))
        QApplication.processEvents()
    QTest.mouseRelease(viewport, button, none, last)
    QApplication.processEvents()


def test_graph_is_drawn_from_the_selected_analysis(window):
    from pyr_stateplot.domain.graph import GraphType

    panel = new_graph(window, GraphType.MEAN_CI)
    assert window.tabs.currentWidget() is panel
    assert not panel.image.pixmap().isNull()
    assert "revision 1" in panel.source.text()
    assert "not been scientifically reviewed" in panel.banner.text()
    assert "95% confidence interval" in panel.legend.toPlainText()
    assert [panel.pairs.item(i).text() for i in range(panel.pairs.count())] == [
        "Treatment_A − Control", "Treatment_B − Control", "Treatment_B − Treatment_A",
    ]  # fmt: skip
    assert panel.save_button.isEnabled() and not panel.export_button.isEnabled()
    assert window.graph_list.count() == 0


def test_options_change_the_graph_and_are_saved_and_reopened(window):
    from PySide6.QtCore import Qt

    from pyr_stateplot.domain.graph import AnnotationKind, ErrorBar, GraphType

    panel = new_graph(window, GraphType.MEAN_CI)
    panel.name.setText("Growth")
    panel.error_bar.setCurrentIndex(panel.error_bar.findData("sd"))
    panel.pairs.item(0).setCheckState(Qt.CheckState.Unchecked)
    panel.y_label.setText("Response (mm)")
    panel.y_min.setText("0")
    panel.width.setValue(100)
    drawn(panel)
    assert "standard deviation" in panel.legend.toPlainText()
    assert panel.save() and not panel.dirty
    assert window.graph_list.count() == 1 and window.graph_list.item(0).text(0) == "Growth"
    assert panel.export_button.isEnabled() and not panel.save_button.isEnabled()

    graph_id, root = panel.graph_id, window.session.root
    assert window.close_project()
    assert not panel.has_graph and window.graph_list.count() == 0
    assert window.open_project_at(root)
    assert window.show_graph(graph_id)
    drawn(panel)
    spec = panel.current_spec()
    assert spec.error_bar is ErrorBar.SD and spec.style.width_mm == 100
    assert (spec.axes.y_label, spec.axes.y_min, spec.axes.y_max) == ("Response (mm)", 0.0, None)
    pairs = [a for a in spec.annotations if a.kind is AnnotationKind.PAIRWISE_P]
    assert [(a.group_a, a.group_b) for a in pairs] == [
        ("Control", "Treatment_B"), ("Treatment_A", "Treatment_B"),
    ]  # fmt: skip
    assert not panel.dirty
    assert window.asked == []


def test_only_meaningful_options_are_offered(window):
    from pyr_stateplot.domain.graph import ErrorBar, GraphType

    panel = new_graph(window, GraphType.MEAN_CI)
    assert panel.error_bar.isEnabled() and not panel.centre.isEnabled()
    panel.kind.setCurrentIndex(panel.kind.findData(str(GraphType.BOX)))
    drawn(panel)
    assert not panel.error_bar.isEnabled()
    assert panel.current_spec().error_bar is ErrorBar.NONE
    assert panel.last_preview.png is not None


def test_bad_input_is_explained_and_cannot_be_saved(window):
    from pyr_stateplot.domain.graph import GraphType

    panel = new_graph(window, GraphType.STRIP)
    panel.y_min.setText("abc")
    drawn(panel)
    assert "not a number" in panel.banner.text()
    assert not panel.save() and panel.graph_id is None
    panel.y_min.setText("50")
    panel.y_max.setText("10")
    drawn(panel)
    assert "below the upper" in panel.banner.text() and panel.last_preview.png is None
    panel.y_min.clear()
    panel.y_max.clear()
    drawn(panel)
    assert panel.last_preview.png is not None


def test_stale_graph_warns_and_can_be_updated(window):
    from pyr_stateplot.domain.graph import GraphType
    from tests.ui.test_data_grid import wait_until

    panel = new_graph(window, GraphType.MEAN_CI)
    panel.save()
    graph_id = panel.graph_id
    window.rerun_current_analysis()
    wait_until(lambda: not window.analysis_running)
    window.show_graph(graph_id)
    drawn(panel)
    assert "Warning" in panel.banner.text() and "revision 2" in panel.banner.text()
    assert not panel.revision_button.isHidden()
    assert panel.revision_button.text() == "Use Revision 2"
    export = panel.export_dialog()
    export.start()
    wait_until(lambda: not export.busy)
    assert export.records == [] and not export.accept_warnings.isHidden()
    assert not export.export_button.isEnabled()
    export.reject()
    panel.revision_button.click()
    drawn(panel)
    assert "Warning" not in panel.banner.text() and panel.revision_button.isHidden()
    assert panel.dirty and panel.save()
    assert panel.current_spec().analysis.revision == 2


def test_two_panel_figure_select_move_resize_save_reopen(window):
    panel = make_figure(window)
    assert len(panel.objects()) == 5 and len(graph_items(panel)) == 2
    assert all(i.pixmap is not None and not i.pixmap.isNull() for i in panel._items.values())
    assert "(A) Points" in panel.legend.toPlainText()
    assert "not been scientifically reviewed" in panel.banner.text()
    item = graph_items(panel)[0]
    start = item.object
    centre = (start.x_mm + start.width_mm / 2, start.y_mm + start.height_mm / 2)

    scene_drag(panel, centre, (centre[0] + 10, centre[1] + 4))  # select and move
    assert item.isSelected()
    moved = item.object
    assert moved.x_mm - start.x_mm == pytest.approx(10, abs=0.6)
    assert moved.y_mm - start.y_mm == pytest.approx(4, abs=0.6)
    assert (moved.width_mm, moved.height_mm) == (start.width_mm, start.height_mm)

    corner = (moved.x_mm + moved.width_mm, moved.y_mm + moved.height_mm)
    scene_drag(panel, corner, (corner[0] - 15, corner[1] - 12))  # resize by a corner handle
    drawn(panel)
    resized = item.object
    assert moved.width_mm - resized.width_mm == pytest.approx(15, abs=0.8)
    assert moved.height_mm - resized.height_mm == pytest.approx(12, abs=0.8)
    assert (resized.x_mm, resized.y_mm) == (moved.x_mm, moved.y_mm)
    assert panel.w.value() == pytest.approx(resized.width_mm, abs=0.05)

    panel.y.setValue(25.5)  # typed coordinates
    assert item.object.y_mm == 25.5 and item.object.x_mm == resized.x_mm
    assert panel.dirty and panel.save() and not panel.dirty

    expected = {o.object_id: o for o in panel.objects()}
    figure_id, root = panel.figure_id, window.session.root
    assert window.close_project() and window.open_project_at(root)
    assert window.show_figure(figure_id)
    drawn(panel)
    assert {o.object_id: o for o in panel.objects()} == expected
    assert not panel.dirty


def test_positions_do_not_depend_on_zoom_or_window_size(window):
    panel = make_figure(window)
    before = panel.objects()
    window.resize(900, 600)
    panel.view.scale(3.0, 3.0)
    drawn(panel)
    assert panel.objects() == before and not panel.dirty


def test_resize_from_the_top_left_keeps_the_opposite_corner(window):
    panel = make_figure(window)
    item = graph_items(panel)[1]
    start = item.object
    item.setSelected(True)
    for other in panel._items.values():
        if other is not item:
            other.setZValue(-5)  # the panel label covers this corner
    scene_drag(panel, (start.x_mm, start.y_mm), (start.x_mm + 9, start.y_mm + 7))
    now = item.object
    assert now.x_mm + now.width_mm == pytest.approx(start.x_mm + start.width_mm, abs=1e-9)
    assert now.y_mm + now.height_mm == pytest.approx(start.y_mm + start.height_mm, abs=1e-9)
    assert now.width_mm < start.width_mm - 6
    drawn(panel)


def test_the_page_does_not_shift_under_the_mouse_during_a_drag(window):
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    from pyr_stateplot.presentation.qt import figure_view
    from tests.ui.test_data_grid import wait_until

    panel = make_figure(window)
    QApplication.processEvents()
    viewport = panel.view.viewport()
    item = graph_items(panel)[0]
    obj = item.object
    centre = QPointF(obj.x_mm + obj.width_mm / 2, obj.y_mm + obj.height_mm / 2)
    point = panel.view.mapFromScene(centre)
    button, none = Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier
    QTest.mousePress(viewport, button, none, point)
    QTest.mouseMove(viewport, point + (panel.view.mapFromScene(centre + QPointF(150, 0)) - point))
    assert panel.scene.mouseGrabberItem() is item
    panel.banner.setText(before := "unchanged during the drag")
    QApplication.processEvents()
    assert item.object.x_mm > obj.x_mm + 100  # off the page, which is worth a warning
    # Not QTest.qWait: the background check never finished while it waited.
    end = time.monotonic() + 4 * figure_view.STATUS_DELAY_MS / 1000
    wait_until(lambda: time.monotonic() > end)
    assert panel.banner.text() == before
    QTest.mouseRelease(viewport, button, none, point)
    wait_until(lambda: panel.banner.text() != before)


def test_text_is_editable_and_objects_can_be_added_and_removed(window, tmp_path):
    import numpy as np
    from PIL import Image

    from pyr_stateplot.domain.figure import ObjectType

    panel = make_figure(window)
    title = next(i for i in panel._items.values() if i.object.object_type is ObjectType.TEXT)
    title.setSelected(True)
    panel.text.setText("Better title")
    panel.text.editingFinished.emit()
    panel.bold.setChecked(True)
    assert (title.object.text, title.object.bold) == ("Better title", True)

    panel.add_text(ObjectType.PANEL_LABEL, panel._next_label())
    [label] = panel.selected()
    assert label.object.text == "C"
    panel.remove_selected()
    picture = tmp_path / "p.png"
    Image.fromarray(np.zeros((400, 800), dtype=np.uint8)).save(picture)
    assert panel.add_image(picture)
    panel.graphs.setCurrentIndex(0)
    panel.add_graph_button.click()
    drawn(panel)
    assert len(panel.objects()) == 7
    assert panel.save()
    stored = window._figures.get(window.session, panel.figure_id)
    assert sorted(str(o.object_type) for o in stored.objects) == [
        "graph", "graph", "graph", "image", "panel_label", "panel_label", "text",
    ]  # fmt: skip
    assert "Better title" in {o.text for o in stored.objects}
    broken = tmp_path / "broken.png"
    broken.write_bytes(b"no")
    assert not panel.add_image(broken) and "cannot be read" in panel.banner.text()
    drawn(panel)


def test_arrow_and_delete_keys(window):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    panel = make_figure(window)
    item = graph_items(panel)[0]
    item.setSelected(True)
    x = item.object.x_mm
    QTest.keyClick(panel.view, Qt.Key.Key_Right)
    assert item.object.x_mm == pytest.approx(x + 0.5)
    QTest.keyClick(panel.view, Qt.Key.Key_Delete)
    assert len(graph_items(panel)) == 1


def test_figure_export_through_the_dialog(window):
    from tests.ui.test_data_grid import wait_until

    panel = make_figure(window)
    dialog = panel.export_dialog()
    dialog.start()
    wait_until(lambda: not dialog.busy)
    assert [str(r.format) for r in dialog.records] == ["pdf", "png"]
    for record in dialog.records:
        assert (window.session.root / record.relative_path).stat().st_size == record.size_bytes
    assert "Exported" in dialog.status.text() and dialog.folder_button.isEnabled()
    dialog.reject()


def test_saving_a_graph_updates_the_open_figure(window):
    panel = make_figure(window)
    item = graph_items(panel)[0]
    generation = item.generation
    window.show_graph(item.object.graph_id)
    drawn(window.graph_panel)
    window.graph_panel.point_size.setValue(8)
    assert window.graph_panel.save()
    drawn(panel)
    assert item.generation > generation and not panel.dirty


def test_unsaved_work_is_not_lost_silently(window):
    from pyr_stateplot.domain.graph import GraphType

    panel = new_graph(window, GraphType.STRIP)
    root = window.session.root
    window.answer = "cancel"
    assert not window.close_project() and window.session is not None
    assert not window.close()
    assert not window.new_graph_from_analysis(GraphType.BOX)
    assert window.asked == ["graph"] * 3 and panel.has_graph
    window.answer = "save"
    assert window.close_project()
    assert window.asked == ["graph"] * 4
    assert window.open_project_at(root)
    assert window.graph_list.count() == 1


def test_older_project_is_upgraded_only_when_the_user_agrees(app, tmp_path):
    from pyr_stateplot.application.project_service import ProjectService
    from pyr_stateplot.infrastructure.database.migrator import load_migrations
    from pyr_stateplot.infrastructure.storage.project_store import FileSystemProjectStore
    from pyr_stateplot.presentation.qt.main_window import MainWindow

    root = tmp_path / "Old"
    old = ProjectService(FileSystemProjectStore(migrations=load_migrations()[:4]))
    old.create_project(root, "Old")
    window = MainWindow()
    try:
        window.ask_upgrade = lambda _root: False
        assert not window.open_project_at(root)
        assert schema(root) == 4
        window.ask_upgrade = lambda _root: True
        assert window.open_project_at(root)
        assert schema(root) == len(load_migrations())  # the latest
        assert len(list((root / "backups").iterdir())) == 1
    finally:
        window.close()
        window.deleteLater()


def schema(root):
    conn = sqlite3.connect(root / "project.sqlite")
    try:
        return conn.execute("SELECT max(version) FROM schema_migrations").fetchone()[0]
    finally:
        conn.close()
