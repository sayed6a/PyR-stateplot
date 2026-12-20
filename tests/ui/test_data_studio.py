"""Offscreen Qt tests of the Data Studio (M3): cell edits saved as versions, views, the
transformation dialogs, data-quality findings and reproduction (ADR-018)."""

from __future__ import annotations

import importlib.util

import pytest

# The ``window`` fixture is shared with the grid tests (used as a parameter below).
from tests.ui.test_data_grid import import_through_dialog, wait_until
from tests.ui.test_data_grid import window as window  # noqa: F401

pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("PySide6") is None, reason="PySide6 not installed"
)

# unit, group, dose (whole numbers), response (decimals, one missing in row 3)
CSV = (
    "unit,group,dose,response\nU1,A,1,2.5\nU2,A,2,3.5\nU3,B,4,\nU4,B,8,7.25\nU5,C,0,1\nU6,C,16,9\n"
)


@pytest.fixture
def studio(window, tmp_path):
    from pyr_stateplot.domain.dataset import ColumnRole

    path = tmp_path / "doses.csv"
    path.write_text(CSV, encoding="utf-8")
    dialog = import_through_dialog(
        window, path, "Doses", c0={"role": ColumnRole.EXPERIMENTAL_UNIT_ID}
    )
    assert dialog.result_version is not None
    studio = window.data_studio
    assert studio.version is not None and studio.latest
    yield studio
    # A failed test may leave changed cells; closing would then wait on a modal question.
    studio.discard()


def column_id(studio, name: str) -> str:
    return next(c.column_id for c in studio.version.columns if c.name == name)


def choose(box, value) -> None:
    index = box.findData(value)
    assert index >= 0, value
    box.setCurrentIndex(index)


def versions(window) -> list:
    studio = window.data_studio
    return window._datasets.list_versions(window.session, studio.version.dataset_id)


def run_dialog(dialog) -> bool:
    """Start a dialog's work and wait for it; True if it made a version."""
    if not dialog.start():
        return False
    wait_until(lambda: not dialog.busy)
    return dialog.result_version is not None


# ------------------------------------------------------------------------------ edits
def test_cell_edits_are_undoable_and_saved_as_a_new_version(window, studio):
    from PySide6.QtCore import Qt

    from pyr_stateplot.domain.transformation import TransformationKind
    from pyr_stateplot.presentation.qt.inspector import dataset_details

    model = studio.table_model
    first = studio.version
    assert model.flags(model.index(0, 3)) & Qt.ItemFlag.ItemIsEditable
    assert model.setData(model.index(0, 3), "4.5")
    assert studio.dirty and model.data(model.index(0, 3)) == "4.5"
    assert "1 changed cell" in studio.pending_label.text() and studio.save_button.isVisible()
    assert model.data(model.index(0, 3), Qt.ItemDataRole.BackgroundRole) is not None
    assert "was 2.5" in model.data(model.index(0, 3), Qt.ItemDataRole.ToolTipRole)
    # While cells wait to be saved, nothing else may make a version from this one.
    assert not window.derive_action.isEnabled() and not window.filter_action.isEnabled()
    studio.undo_stack.undo()
    assert not studio.dirty and model.data(model.index(0, 3)) == "2.5"
    studio.undo_stack.redo()
    assert studio.dirty
    # A value that does not fit the column is refused, and nothing changes.
    assert not model.setData(model.index(1, 2), "two")
    assert "two" in studio.table_state.text() and len(model.pending) == 1
    # Typing the stored value again is not a change.
    assert model.setData(model.index(1, 3), "3.5") is not None
    assert len(model.pending) == 1

    assert studio.save("Typo in the lab book")
    wait_until(lambda: not studio.busy and studio.version.version_number == 2)
    assert not studio.dirty and studio.latest
    assert model.data(model.index(0, 3)) == "4.5"
    assert studio.version_box.isVisible() and studio.version_box.count() == 2
    record = window._datasets.transformation_for(window.session, studio.version.dataset_version_id)
    assert record.kind is TransformationKind.CELL_EDIT
    assert record.parameters["note"] == "Typo in the lab book"
    assert record.parameters["results"]["changed_cells"] == 1
    rows = dict(dataset_details(studio.version, record).rows)
    assert rows["Made by"] == "Cells edited in version 1"
    assert rows["Reason"] == "Typo in the lab book" and rows["Cells changed"] == "1"

    # The earlier version is unchanged and read-only.
    assert window.show_dataset(first.dataset_version_id)
    assert not studio.latest and "Read-only" in studio.table_state.text()
    assert not model.flags(model.index(0, 3)) & Qt.ItemFlag.ItemIsEditable
    assert model.data(model.index(0, 3)) == "2.5"
    assert not studio.apply([(0, 3, 1.0)], "Edit cell") and not studio.paste("1")
    assert not window.column_details_action.isEnabled() and not window.derive_action.isEnabled()
    assert window.reshape_action.isEnabled() and window.quality_action.isEnabled()


def test_paste_is_all_or_nothing_and_cells_can_be_set_missing(window, studio, monkeypatch):
    from PySide6.QtCore import QItemSelectionModel

    model, view = studio.table_model, studio.table_view
    view.setCurrentIndex(model.index(0, 2))
    assert not studio.paste("5\t6.5\n7\tseven")
    assert not studio.dirty and "Nothing was pasted" in studio.table_state.text()
    assert studio.paste("5\t6.5\n7\t8\n")  # a trailing line break, as spreadsheets copy
    assert len(model.pending) == 4 and model.data(model.index(1, 3)) == "8.0"
    studio.undo_stack.undo()  # one paste, one undo step
    assert not studio.dirty
    view.setCurrentIndex(model.index(5, 3))
    assert not studio.paste("1\n2")  # would reach below the last row
    assert "beyond the table" in studio.table_state.text()

    view.setCurrentIndex(model.index(1, 3))
    assert studio.set_missing()
    assert model.value(1, 3) is None and model.data(model.index(1, 3)) == "NA"

    selection = view.selectionModel()
    selection.select(model.index(0, 0), QItemSelectionModel.SelectionFlag.ClearAndSelect)
    selection.select(model.index(1, 1), QItemSelectionModel.SelectionFlag.Select)
    assert studio.copy() == "U1\t\n\tA"

    # Unsaved cells are not dropped without asking.
    monkeypatch.setattr(window, "ask_discard_edits", lambda count: False)
    assert not window.close_project() and studio.dirty
    monkeypatch.setattr(window, "ask_discard_edits", lambda count: True)
    assert window.close_project() and window.session is None


# ------------------------------------------------------------------------------ views
def test_sort_filter_and_find_are_views_that_change_nothing(window, studio):
    from PySide6.QtCore import Qt

    from pyr_stateplot.domain.operations import ConditionOp, RowCondition

    model = studio.table_model
    assert studio.sort_by(column_id(studio, "response"), True)
    shown = [model.data(model.index(r, 0)) for r in range(model.rowCount())]
    assert shown == ["U6", "U4", "U2", "U1", "U5", "U3"]  # missing last
    assert model.headerData(0, Qt.Orientation.Vertical) == "6"  # the stored row number
    assert "sorted by response ↓" in studio.view_label.text()
    condition = RowCondition(column_id(studio, "group"), ConditionOp.EQUAL, "B")
    assert studio.show_filter((condition,))
    assert [model.data(model.index(r, 0)) for r in range(model.rowCount())] == ["U4", "U3"]
    assert "2 of 6 rows" in studio.view_label.text() and studio.clear_view_button.isVisible()
    # Edits in a view land on the stored row.
    assert model.setData(model.index(0, 3), "7.5")
    assert model.pending == {(3, 3): 7.5}
    studio.discard()

    assert not studio.find("u5")  # hidden by the filter
    assert studio.match_label.text() == "Not found"
    studio.clear_view()
    assert model.rowCount() == 6 and not studio.clear_view_button.isVisible()
    assert studio.find("u5")
    assert studio.table_view.currentIndex().row() == 4 and studio.match_label.text() == "1 of 1"
    assert len(versions(window)) == 1


# ---------------------------------------------------------------------------- dialogs
def test_calculated_column_refuses_undefined_values_and_keeps_the_dialog(window, studio):
    from pyr_stateplot.domain.operations import DeriveOperation
    from pyr_stateplot.presentation.qt.transform_dialogs import DeriveColumnDialog

    dialog = window.transform_dialog(DeriveColumnDialog)
    dialog.name.setText("log dose")
    choose(dialog.calculation, DeriveOperation.LOG10)
    choose(dialog.first, column_id(studio, "dose"))
    assert not dialog.second_box.isEnabled()
    assert not run_dialog(dialog)
    error = dialog.error.text()
    assert "only for values above zero" in error and "&#x27;0.0&#x27; (row 5)" in error
    assert dialog.result() == 0 and len(versions(window)) == 1  # nothing was made

    choose(dialog.calculation, DeriveOperation.MULTIPLY)
    assert dialog.second_box.isEnabled()
    dialog.number.setText("1000")
    dialog.unit.setText("µg")
    dialog.reason.setText("Dose in micrograms")
    assert run_dialog(dialog)
    wait_until(lambda: studio.version.version_number == 2)
    assert [c.name for c in studio.version.columns][-1] == "log dose"
    assert studio.version.columns[-1].unit == "µg"
    model = studio.table_model
    assert model.data(model.index(5, 4)) == "16000.0"


def test_type_change_filter_reshape_and_column_details(window, studio):
    from pyr_stateplot.domain.dataset import DataType
    from pyr_stateplot.domain.operations import ConditionOp
    from pyr_stateplot.presentation.qt.transform_dialogs import (
        ChangeTypeDialog,
        ColumnDetailsDialog,
        FilterDialog,
        ReshapeDialog,
    )

    # An identifier column stays text: the domain check refuses before any work starts.
    dialog = window.transform_dialog(ChangeTypeDialog, focus=column_id(studio, "unit"))
    choose(dialog.target, DataType.INT64)
    assert not dialog.start() and dialog.error.text()
    choose(dialog.column, column_id(studio, "dose"))
    assert dialog.current.text() and not dialog.date_format.isEnabled()
    choose(dialog.target, DataType.FLOAT64)
    assert run_dialog(dialog)
    wait_until(lambda: studio.version.version_number == 2)
    assert studio.version.columns[2].data_type is DataType.FLOAT64

    # Filter: the view changes nothing; saving needs a reason.
    dialog = window.transform_dialog(FilterDialog)
    row = dialog.rows[0]
    choose(row.column, column_id(studio, "group"))
    choose(row.op, ConditionOp.NOT_EQUAL)
    row.value.setText("C")
    assert dialog.count() == 4 and "4 of 6" in dialog.count_label.text()
    dialog._show_view()
    assert dialog.result() == 1 and studio.table_model.rowCount() == 4
    assert len(versions(window)) == 2
    studio.clear_view()

    dialog = window.transform_dialog(FilterDialog)
    row = dialog.rows[0]
    choose(row.column, column_id(studio, "response"))
    choose(row.op, ConditionOp.IS_MISSING)
    assert not row.value.isEnabled()
    dialog.remove.setChecked(True)
    assert not dialog.start() and "reason" in dialog.error.text().lower()
    dialog.reason.setText("U3 failed the assay")
    assert run_dialog(dialog)
    wait_until(lambda: studio.version.version_number == 3)
    assert studio.version.row_count == 5

    # Long to wide makes a new dataset; this one is unchanged.
    dialog = window.transform_dialog(ReshapeDialog)
    dialog.wider.setChecked(True)
    assert dialog.pages.currentIndex() == 1
    from pyr_stateplot.presentation.qt.transform_dialogs import set_checked

    set_checked(dialog.wide_ids, {column_id(studio, "unit")})
    choose(dialog.names_from, column_id(studio, "group"))
    choose(dialog.values_from, column_id(studio, "response"))
    dialog.dataset_name.setText("Doses wide")
    assert run_dialog(dialog)
    wait_until(lambda: studio.version.dataset_name == "Doses wide")
    assert studio.version.version_number == 1 and window.dataset_list.count() == 2
    assert [c.name for c in studio.version.columns] == ["unit", "A", "B", "C"]

    # Column details: a new version sharing the data file.
    dialog = window.transform_dialog(ColumnDetailsDialog)
    dialog.table.item(1, 4).setText("mg/L")
    dialog.table.item(1, 0).setText("A response")
    dialog.reason.setText("Units from the protocol")
    assert run_dialog(dialog)
    wait_until(lambda: studio.version.version_number == 2)
    assert studio.version.columns[1].name == "A response"
    assert studio.version.columns[1].unit == "mg/L"


def test_quality_findings_select_their_rows(window, studio):
    from pyr_stateplot.domain.operations import ConditionOp, RowCondition
    from pyr_stateplot.domain.quality import QualityCheck

    # Hide row 3 first: selecting a finding's rows shows every row again.
    group = column_id(studio, "group")
    assert studio.show_filter((RowCondition(group, ConditionOp.EQUAL, "A"),))
    dialog = window.quality_dialog()
    wait_until(lambda: dialog.report is not None)
    assert "rows checked" in dialog.summary.text()
    item = next(
        dialog.tree.topLevelItem(i)
        for i in range(dialog.tree.topLevelItemCount())
        if dialog.tree.topLevelItem(i).data(0, 256).check is QualityCheck.MISSING_VALUES
    )
    dialog.tree.setCurrentItem(item)
    assert dialog.detail.text() == item.text(2) and "row 3" in dialog.detail.text()
    assert dialog.rows_button.isEnabled()
    dialog.rows_button.click()
    model = studio.table_model
    assert model.rowCount() == 6  # the view was cleared to show the row
    selected = studio.table_view.selectionModel().selectedIndexes()
    assert {(i.row(), i.column()) for i in selected} == {(2, 3)}
    dialog.close()
    assert len(versions(window)) == 1  # the checks change nothing


def test_reproduce_reports_the_outcome(window, studio):
    from pyr_stateplot.domain.transformation import ReproductionStatus

    assert studio.save() is False  # nothing to save
    model = studio.table_model
    assert model.setData(model.index(4, 2), "3")
    assert studio.save()
    wait_until(lambda: not studio.busy and studio.version.version_number == 2)
    assert window.reproduce_current()
    assert not window.reproduce_action.isEnabled()
    wait_until(lambda: not window._reproducing)
    assert window.last_reproduction.status is ReproductionStatus.REPRODUCED
    assert window.message_box.text() == "Reproduced"
    assert "exactly the stored version" in window.message_box.informativeText()
    window.message_box.close()
    assert window.reproduce_action.isEnabled()
