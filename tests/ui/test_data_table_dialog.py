"""Data › New Data Table… (M10 slice 2, ADR-029)."""

from __future__ import annotations

import importlib.util

import pytest

from tests.fixtures.analysis import StubEngine

pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("PySide6") is None, reason="PySide6 not installed"
)


@pytest.fixture
def window(app, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    from tests.ui.test_analysis_view import make_window

    def unexpected(*args, **kwargs):  # a question box would wait for ever offscreen
        raise AssertionError(f"unexpected question: {args[1:3]}")

    monkeypatch.setattr(QMessageBox, "question", unexpected)
    window = make_window(tmp_path, StubEngine())
    yield window
    window.close()
    window.deleteLater()


def type_cell(dialog, row, column, text):
    from PySide6.QtWidgets import QTableWidgetItem

    dialog.grid.setItem(row, column, QTableWidgetItem(text))


def headers(dialog):
    return [dialog.grid.horizontalHeaderItem(c).text() for c in range(dialog.grid.columnCount())]


def choose_kind(dialog, title):
    rows = [dialog.kinds.item(i).text() for i in range(dialog.kinds.count())]
    dialog.kinds.setCurrentRow(rows.index(title))


def test_a_groups_table_is_typed_created_and_shown(window):
    from tests.ui.test_data_grid import wait_until

    assert window.new_data_table_action.isEnabled()
    dialog = window.new_data_table_dialog()
    assert headers(dialog) == ["Group A", "Group B", "Group C"]
    assert not dialog.create_button.isEnabled()
    assert "no values yet" in dialog.problems.text()
    dialog.dataset_name.setText("Plant height")
    type_cell(dialog, 0, 0, "4.1")
    type_cell(dialog, 1, 0, "3,9")  # a decimal comma: refused, not changed
    assert not dialog.create_button.isEnabled()
    assert "'3,9' is not a number" in dialog.problems.text()
    type_cell(dialog, 1, 0, "3.9")
    type_cell(dialog, 0, 1, "5.0")
    type_cell(dialog, 0, 2, "6.25")
    assert dialog.create_button.isEnabled()
    assert "Ready: 2 rows × 3 columns" in dialog.problems.text()
    dialog.create()
    wait_until(lambda: not dialog.busy)
    version = dialog.result_version
    assert version is not None, dialog.problems.text()
    assert version.transformation["typed_table"]["kind"] == "groups"
    assert version.row_count == 2
    assert window.data_studio.version.dataset_version_id == version.dataset_version_id
    assert "Created Plant height" in window.statusBar().currentMessage()


def test_columns_can_be_added_renamed_and_removed_where_the_kind_allows(window):
    dialog = window.new_data_table_dialog()
    dialog.add_column()
    assert headers(dialog)[-1] == "Group D"
    dialog.grid.setCurrentCell(0, 0)
    dialog.column_name.setText("Control")
    dialog.column_name.textEdited.emit("Control")
    assert headers(dialog)[0] == "Control"
    dialog.remove_column()
    assert headers(dialog) == ["Group B", "Group C", "Group D"]
    dialog.grid.setCurrentCell(0, 0)
    dialog.remove_column()
    dialog.grid.setCurrentCell(0, 0)
    dialog.remove_column()
    assert headers(dialog) == ["Group D"]  # the last group stays
    assert not dialog.remove_column_button.isEnabled()

    choose_kind(dialog, "Paired / before–after")
    assert headers(dialog) == ["Unit", "Before", "After"]
    assert not dialog.add_column_button.isEnabled()
    dialog.grid.setCurrentCell(0, 1)
    assert not dialog.remove_column_button.isEnabled()

    choose_kind(dialog, "X–Y and time course")
    dialog.grid.setCurrentCell(0, 0)
    assert not dialog.remove_column_button.isEnabled()  # the X column stays
    dialog.add_column()
    assert headers(dialog) == ["X", "Y 1", "Y 2", "Y 3"]
    dialog.done(0)


def test_pasted_cells_are_kept_as_they_are_and_add_rows(window):
    dialog = window.new_data_table_dialog()
    choose_kind(dialog, "Measured variables")
    dialog.grid.setCurrentCell(0, 0)
    rows = "\n".join(f"plot {i}\t{i}.5\t{i * 2}" for i in range(1, 21)) + "\n"
    assert dialog.paste(rows)
    assert dialog.grid.rowCount() == 20
    assert dialog.grid.item(19, 1).text() == "20.5"
    assert dialog.create_button.isEnabled(), dialog.problems.text()
    assert dialog.paste("a\t1\t2\t3")  # one column more: a variable column is added
    assert headers(dialog)[-1] == "Variable 3"
    assert dialog.paste(" 7\t1\t2")
    assert "' 7' starts or ends with a space" in dialog.problems.text()
    dialog.done(0)


def test_another_kind_asks_before_the_typed_cells_go(window):
    dialog = window.new_data_table_dialog()
    type_cell(dialog, 0, 0, "1")
    dialog.confirm_discard = lambda: False
    choose_kind(dialog, "Blank")
    assert dialog.kind.value == "groups"
    assert dialog.kinds.currentItem().text() == "Groups"
    assert dialog.grid.item(0, 0).text() == "1"
    dialog.confirm_discard = lambda: True
    choose_kind(dialog, "Blank")
    assert headers(dialog) == ["Column 1", "Column 2", "Column 3"]
    assert dialog.grid.item(0, 0) is None
    dialog.done(0)


def test_paste_beyond_fixed_columns_is_refused_whole(window):
    dialog = window.new_data_table_dialog()
    dialog.confirm_discard = lambda: True
    choose_kind(dialog, "Two factors")
    dialog.grid.setCurrentCell(0, 1)
    assert not dialog.paste("a\tb\tc")
    assert "nothing was pasted" in dialog.problems.text()
    assert dialog.grid.item(0, 1) is None
    dialog.done(0)


def test_a_failed_store_says_so_and_keeps_the_dialog(window, monkeypatch):
    from pyr_stateplot.domain.errors import DuplicateDatasetNameError
    from tests.ui.test_data_grid import wait_until

    def refuse(*args, **kwargs):
        raise DuplicateDatasetNameError("A dataset named 'x' already exists", user_action="Rename.")

    dialog = window.new_data_table_dialog()
    type_cell(dialog, 0, 0, "1")
    monkeypatch.setattr(window._datasets, "create_data_table", refuse)
    dialog.create()
    wait_until(lambda: not dialog.busy)
    assert dialog.result_version is None
    assert "not stored" in dialog.problems.text() and "Rename." in dialog.problems.text()
    assert dialog.create_button.isEnabled()
    dialog.done(0)


def choose_replicates(dialog, kind):
    index = dialog.replicate_kind.findData(kind.value)
    dialog.replicate_kind.setCurrentIndex(index)


def test_a_groups_table_with_technical_repeats_is_created_then_summarised(window):
    from pyr_stateplot.domain.data_tables import ReplicateKind
    from pyr_stateplot.presentation.qt.repeats_dialog import SummariseRepeatsDialog
    from tests.ui.test_data_grid import wait_until

    dialog = window.new_data_table_dialog()
    assert not dialog._names_form.isRowVisible(dialog.replicate_kind)  # no replicates yet
    dialog.repeats.setValue(3)
    assert headers(dialog)[:3] == ["Group A 1", "Group A 2", "Group A 3"]
    assert dialog._names_form.isRowVisible(dialog.replicate_kind)
    dialog.dataset_name.setText("Wells")
    for column in range(9):
        type_cell(dialog, 0, column, str(column + 1))
        type_cell(dialog, 1, column, f"{column + 1}.5")
    assert not dialog.create_button.isEnabled()  # what the replicates are is not said yet
    assert "separate units or technical repeats" in dialog.problems.text()
    choose_replicates(dialog, ReplicateKind.TECHNICAL)
    assert dialog.create_button.isEnabled(), dialog.problems.text()
    dialog.create()
    wait_until(lambda: not dialog.busy)
    version = dialog.result_version
    assert version is not None, dialog.problems.text()
    layout = version.transformation["typed_table"]
    assert layout["replicates"] == "technical"
    assert layout["replicate_sets"]["Group B"] == ["Group B 1", "Group B 2", "Group B 3"]
    assert "Summarise Technical Repeats" in window.statusBar().currentMessage()

    summary = window.transform_dialog(SummariseRepeatsDialog)
    assert [summary.chosen_sets.item(i).text() for i in range(3)] == [
        f"Group {g}: Group {g} 1, Group {g} 2, Group {g} 3" for g in "ABC"
    ]
    assert not summary.start()  # the statistic is still the user's choice
    summary.mean.setChecked(True)
    summary.use_present.setChecked(True)
    assert summary.start()
    wait_until(lambda: not summary.busy)
    assert summary.result_version is not None, summary.error.text()
    assert [c.name for c in summary.result_version.columns] == [
        name for g in "ABC" for name in (f"Group {g}", f"Group {g} (repeats used)")
    ]


def test_replicate_groups_are_renamed_removed_and_resized_together(window):
    dialog = window.new_data_table_dialog()
    dialog.repeats.setValue(2)
    dialog.grid.setCurrentCell(0, 3)  # the second replicate of Group B
    assert dialog.column_name.text() == "Group B"
    dialog.column_name.setText("Control")
    dialog.column_name.textEdited.emit("Control")
    assert headers(dialog)[2:4] == ["Control 1", "Control 2"]
    dialog.remove_column()
    assert headers(dialog) == ["Group A 1", "Group A 2", "Group C 1", "Group C 2"]
    type_cell(dialog, 0, 1, "5")  # a second replicate holds a value
    asked = []
    dialog.confirm_discard = lambda text=None: asked.append(text) or False
    dialog.repeats.setValue(1)
    assert asked and "Fewer replicate columns" in asked[0]
    assert dialog.repeats.value() == 2 and dialog.grid.item(0, 1).text() == "5"
    dialog.confirm_discard = lambda text=None: True
    dialog.repeats.setValue(1)
    assert headers(dialog) == ["Group A", "Group C"]
    assert not dialog._names_form.isRowVisible(dialog.replicate_kind)
    dialog.done(0)


def test_the_y_columns_of_an_x_y_table_are_declared(window):
    from pyr_stateplot.domain.data_tables import ReplicateKind
    from pyr_stateplot.presentation.qt.repeats_dialog import SummariseRepeatsDialog
    from tests.ui.test_data_grid import wait_until

    dialog = window.new_data_table_dialog()
    choose_kind(dialog, "X–Y and time course")
    assert not dialog._names_form.isRowVisible(dialog.repeats)
    assert dialog._names_form.isRowVisible(dialog.replicate_kind)
    for row, (x, y1, y2) in enumerate([("0", "1.0", "1.2"), ("1", "2.0", "2.4")]):
        for column, text in enumerate((x, y1, y2)):
            type_cell(dialog, row, column, text)
    assert not dialog.create_button.isEnabled()
    choose_replicates(dialog, ReplicateKind.UNITS)
    dialog.create()
    wait_until(lambda: not dialog.busy)
    assert dialog.result_version.transformation["typed_table"]["replicates"] == "units"
    summary = window.transform_dialog(SummariseRepeatsDialog)
    assert summary.chosen_sets.count() == 0  # separate units are not offered as repeats
    summary.done(0)


def test_another_kind_of_table_asks_again_what_its_replicates_are(window):
    from pyr_stateplot.domain.data_tables import ReplicateKind

    dialog = window.new_data_table_dialog()
    dialog.repeats.setValue(2)
    choose_replicates(dialog, ReplicateKind.TECHNICAL)
    dialog.confirm_discard = lambda text=None: True
    choose_kind(dialog, "X–Y and time course")
    assert dialog.replicate_kind.currentData() is None  # the Y columns are declared afresh
    assert dialog.draft().replicates is None
    dialog.done(0)
