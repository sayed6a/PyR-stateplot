"""Offscreen Qt tests for the report editor (M8): blocks, drafts, undo, save and export."""

from __future__ import annotations

import importlib.util

import pytest

from pyr_stateplot.domain.report import BlockKind
from tests.ui.test_graph_figure_view import drawn, make_figure, window  # noqa: F401 (fixture)

pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("PySide6") is None, reason="PySide6 not installed"
)


@pytest.fixture
def report(window):  # noqa: F811
    """An unsaved report of the reference analysis."""
    from PySide6.QtWidgets import QApplication

    window.analysis_report_action.trigger()
    drawn(window.report_panel)
    QApplication.processEvents()  # the new pages take their places
    return window.report_panel


def kinds(panel):
    return [b.kind for b in panel.spec.blocks]


def choose(panel, kind):
    block = next(b for b in panel.spec.blocks if b.kind is kind)
    panel.select(block.block_id)
    return block


def entries(panel):
    return [panel.blocks.item(i).text() for i in range(panel.blocks.count())]


def test_a_report_of_the_selected_analysis(window, report):  # noqa: F811
    assert window.tabs.currentWidget() is report and report.dirty
    assert len(report.pages.labels) == len(report.preview.pages) >= 2
    assert report.banner.text() == f"{len(report.preview.pages)} pages"
    widths = {label.width() for label in report.pages.labels}
    assert len(widths) == 1 and all(not label.pixmap().isNull() for label in report.pages.labels)
    tops = [(label.y(), label.height()) for label in report.pages.labels]
    assert all(b[0] >= a[0] + a[1] for a, b in zip(tops, tops[1:], strict=False))  # no overlap
    choose(report, BlockKind.METHODS)
    assert "Generated draft" in report.state.text()
    assert "one-way" in report.text.toPlainText().lower()
    assert not report.complete.isHidden() and "Only you can add" in report.complete.text()
    assert not report.draft_button.isEnabled() and report.keep_button.isHidden()
    assert "revision 1" in report.source.text()
    choose(report, BlockKind.REPRODUCIBILITY)
    assert report.text.isHidden() and report.tables.isHidden()


def test_a_draft_is_edited_emptied_and_restored(report):
    block = choose(report, BlockKind.METHODS)
    draft = report.text.toPlainText()
    report.text.setPlainText("Our own methods.")
    assert report.spec.block(block.block_id).edited
    assert "Your text" in report.state.text() and report.draft_button.isEnabled()
    assert any(e.startswith("Methods") and e.endswith("(edited)") for e in entries(report))
    drawn(report)
    report.draft_button.click()
    assert report.text.toPlainText() == draft
    assert not report.spec.block(block.block_id).edited

    report.text.setPlainText("")  # nothing is put back while the author is still typing
    drawn(report)
    assert report.text.toPlainText() == ""
    report.text.setPlainText("New")
    assert report.spec.block(block.block_id).text == "New"
    report.undo_action.trigger()
    assert not report.spec.block(block.block_id).edited and report.text.toPlainText() == draft


def test_typing_is_one_step_to_undo(report):
    report.add(BlockKind.TEXT)
    added = report.current_block()
    for text in ("A", "Ai", "Aim"):
        report.text.setPlainText(text)
    assert report.spec.block(added.block_id).text == "Aim"
    assert "Text: Aim" in entries(report)
    report.undo_action.trigger()
    assert report.spec.block(added.block_id).text == ""
    report.undo_action.trigger()
    assert added.block_id not in [b.block_id for b in report.spec.blocks]
    assert not report.undo_action.isEnabled()
    report.redo_action.trigger()
    report.redo_action.trigger()
    assert report.spec.block(added.block_id).text == "Aim"


def test_blocks_are_added_after_the_selected_one_moved_and_removed(window, report):  # noqa: F811
    from pyr_stateplot.domain.graph import GraphType
    from tests.ui.test_graph_figure_view import new_graph

    graph = new_graph(window, GraphType.STRIP)
    graph.name.setText("Dose & time")
    assert graph.save()
    window.tabs.setCurrentWidget(report)
    choose(report, BlockKind.RESULTS)
    report.add_menu.aboutToShow.emit()
    menus = {a.text(): a.menu() for a in report.add_menu.actions() if a.menu()}
    assert [a.text() for a in menus["Graph"].actions()] == ["Dose && time"]
    assert not menus["Figure"].isEnabled()
    menus["Graph"].actions()[0].trigger()
    at = kinds(report).index(BlockKind.RESULTS)
    assert kinds(report)[at + 1] is BlockKind.GRAPH
    assert report.current_block().graph_id == graph.graph_id
    drawn(report)
    assert "Graph: Dose & time" in entries(report)
    report.up_button.click()
    assert kinds(report)[at] is BlockKind.GRAPH and report.current_block().kind is BlockKind.GRAPH
    before = len(report.spec.blocks)
    report.remove_button.click()
    assert len(report.spec.blocks) == before - 1 and BlockKind.GRAPH not in kinds(report)
    assert report.current_id() is not None
    report.blocks.setCurrentRow(0)
    assert not report.up_button.isEnabled() and report.down_button.isEnabled()
    report.blocks.setCurrentRow(report.blocks.count() - 1)
    assert report.up_button.isEnabled() and not report.down_button.isEnabled()


def test_tables_are_chosen_and_one_always_stays(report):
    from PySide6.QtCore import Qt

    block = choose(report, BlockKind.TABLES)
    assert report.text.isHidden() and report.tables.count() == 5
    report.tables.item(0).setCheckState(Qt.CheckState.Unchecked)
    chosen = report.spec.block(block.block_id).tables
    assert len(chosen) == 4
    report.tables.item(0).setCheckState(Qt.CheckState.Checked)
    assert report.spec.block(block.block_id).tables == ()  # all of them
    for row in range(5):
        report.tables.item(row).setCheckState(Qt.CheckState.Unchecked)
    assert len(report.spec.block(block.block_id).tables) == 1
    assert "at least one table" in report.banner.text()
    assert report.tables.item(4).checkState() is Qt.CheckState.Checked


def test_save_reopen_and_export(window, report):  # noqa: F811
    from tests.ui.test_data_grid import wait_until

    assert not report.export_button.isEnabled()
    report.name.setText("Growth report")
    report.title.textEdited.emit("Growth of plants")
    window.save_report_action.trigger()
    assert not report.dirty and not report.save_button.isEnabled()
    assert window.report_list.item(0).text(0) == "Growth report"
    assert window.inspector.details.kind == "Report"
    saved, spec = report.report_id, report.spec
    assert window.new_report(linked=False)
    assert kinds(report) == [BlockKind.TEXT] and report.report_id is None
    assert window.show_report(saved)
    drawn(report)
    assert report.spec == spec and report.title.text() == "Growth of plants"
    assert not report.undo_action.isEnabled()
    dialog = report.export_dialog()
    assert len(dialog.formats) == 1 and dialog.dpi.isHidden()
    dialog.start()
    wait_until(lambda: not dialog.busy)
    [record] = dialog.records
    assert (window.session.root / record.relative_path).stat().st_size == record.size_bytes
    dialog.reject()
    report.page_size.setCurrentText("US Letter")
    report.page_size.activated.emit(1)
    assert report.dirty and not report.export_button.isEnabled()
    assert not window.export_report_action.isEnabled()


def test_a_new_revision_is_offered_and_must_be_accepted(window, report):  # noqa: F811
    from tests.ui.test_data_grid import wait_until

    block = choose(report, BlockKind.RESULTS)
    report.text.setPlainText("Growth differed between the groups.")
    assert report.save()
    dialog = window.run_analysis_dialog()
    wait_until(lambda: dialog.plan is not None and not dialog.busy)
    dialog.start()
    wait_until(lambda: not dialog.busy)
    drawn(report)
    assert "revision 2 is newer" in report.banner.text()
    assert report.newest_button.text() == "Use Revision 2" and not report.newest_button.isHidden()
    export = report.export_dialog()
    export.start()
    wait_until(lambda: not export.busy)
    assert export.records == [] and not export.accept_warnings.isHidden()
    export.reject()
    report.newest_button.click()
    drawn(report)
    assert report.spec.block(block.block_id).analysis.revision == 2
    assert report.text.toPlainText() == "Growth differed between the groups."
    others = [b.analysis.revision for b in report.spec.blocks
              if b.analysis and b.block_id != block.block_id]  # fmt: skip
    assert set(others) == {1}
    report.newest_action.trigger()
    drawn(report)
    assert {b.analysis.revision for b in report.spec.blocks if b.analysis} == {2}


def test_a_changed_draft_asks_the_author(report):
    import dataclasses

    from pyr_stateplot.domain.report import replace_block

    block = choose(report, BlockKind.RESULTS)
    old = dataclasses.replace(block, text="Mine", draft_sha256="0" * 64)  # of an earlier draft
    report._change(replace_block(report.spec, old), "Test")
    drawn(report)
    assert "draft changed" in report.state.text() and not report.keep_button.isHidden()
    report.keep_button.click()
    drawn(report)
    assert report.keep_button.isHidden() and report.text.toPlainText() == "Mine"
    assert "draft" not in report.banner.text()


def test_unsaved_reports_are_not_lost_silently(window, report):  # noqa: F811
    window.answer = "cancel"
    spec = report.spec
    assert not window.new_report(linked=False)
    assert window.asked == ["report"] and report.spec == spec
    assert not window.close() and window.isVisible()
    window.answer = "save"
    assert window.new_report(linked=False)
    assert window.report_list.count() == 1


def test_undo_belongs_to_the_view_in_front(window, report):  # noqa: F811
    figure = make_figure(window)
    assert not report.undo_action.isVisible() and figure.actions_.undo.isVisible()
    window.tabs.setCurrentWidget(report)
    report.add(BlockKind.HEADING)
    assert report.undo_action.isVisible() and not figure.actions_.undo.isVisible()
    assert report.undo_action.isEnabled() and "Add Heading" in report.undo_action.text()


def test_what_cannot_be_shown_is_said_and_closing_clears(window, report):  # noqa: F811
    pages = len(report.pages.labels)
    for block in report.spec.blocks:
        report.select(block.block_id)
        report.remove()
    drawn(report)
    assert report.spec.blocks == () and "no blocks" in report.banner.text()
    assert not report.remove_button.isEnabled() and pages
    assert not report.add(BlockKind.METHODS, ("nothing", 1))
    assert "#b00020" in report.banner.text()
    report.name.setText(" ")
    assert not report.save() and "empty" in report.banner.text()
    window.close_project()
    assert report.spec is None and report.pages.labels == [] and not report.dirty
    assert not window.empty_report_action.isEnabled()


def test_a_saved_figure_updates_the_open_report(window):  # noqa: F811
    figure = make_figure(window)
    window.analysis_report_action.trigger()
    panel = window.report_panel
    drawn(panel)
    if BlockKind.FIGURE not in kinds(panel):  # the figure was made but not saved
        assert figure.save()
        panel.add(BlockKind.FIGURE, figure.figure_id)
        drawn(panel)
    before = [png for _, png in panel.preview.pages]
    window.show_graph(window.graph_list.item(0).data(0, 256))
    drawn(window.graph_panel)
    window.graph_panel.point_size.setValue(9)
    assert window.graph_panel.save()
    drawn(panel)
    assert [png for _, png in panel.preview.pages] != before
