"""Data › One Row per Unit… (M10 slice 4, ADR-029)."""

from __future__ import annotations

import importlib.util

import pytest

from tests.ui.test_data_table_dialog import window  # noqa: F401  (shared fixture)

pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("PySide6") is None, reason="PySide6 not installed"
)


def typed(window, kind, rows, name, replicates=None, repeats=1):  # noqa: F811
    from pyr_stateplot.domain.data_tables import DataTableDraft

    start = DataTableDraft.starting(kind, repeats=repeats)
    draft = DataTableDraft(kind, start.columns, tuple(rows), replicates)
    version = window._datasets.create_data_table(window.session, draft, name)
    window.refresh_datasets(select=version.dataset_version_id)
    return version


def ticked(dialog):
    from PySide6.QtCore import Qt

    rows = range(dialog.values.rowCount())
    return {
        dialog.values.item(r, 0).text(): dialog.values.item(r, 1).text()
        for r in rows
        if dialog.values.item(r, 0).checkState() == Qt.CheckState.Checked
    }


def kept(dialog):
    from pyr_stateplot.presentation.qt.transform_dialogs import checked

    names = {c.column_id: c.name for c in dialog.version.columns}
    return [names[i] for i in checked(dialog.keep)]


def show(window, version):  # noqa: F811
    window.refresh_datasets(select=version.dataset_version_id)
    assert window.data_studio.version.dataset_version_id == version.dataset_version_id


def test_technical_repeats_are_summarised_before_units_are_made(window):  # noqa: F811
    from pyr_stateplot.domain.data_tables import ReplicateKind, TableKind
    from pyr_stateplot.domain.dataset import ColumnRole
    from pyr_stateplot.domain.operations import (
        MissingRepeats,
        RepeatSet,
        RepeatStatistic,
        SummariseRepeats,
    )
    from pyr_stateplot.presentation.qt.inspector import _operation_rows
    from pyr_stateplot.presentation.qt.units_dialog import UnitsFromColumnsDialog
    from tests.ui.test_data_grid import wait_until

    rows = [tuple(str(c + 1) for c in range(6)), ("1.5", "2.5", "", "", "5.5", "6.5")]
    version = typed(window, TableKind.GROUPS, rows, "Wells", ReplicateKind.TECHNICAL, 2)
    dialog = window.transform_dialog(UnitsFromColumnsDialog)
    assert ticked(dialog) == {}  # repeats of one unit are never offered as units
    assert "Summarise them first" in dialog.advice.text() and not dialog.advice.isHidden()
    dialog.reject()

    ids = {c.name: c.column_id for c in version.columns}
    sets = tuple(RepeatSet(f"Group {g}", (ids[f"Group {g} 1"], ids[f"Group {g} 2"])) for g in "ABC")
    summary = window._datasets.transform(
        window.session,
        SummariseRepeats(
            version.dataset_version_id, sets, RepeatStatistic.MEAN, MissingRepeats.USE_PRESENT
        ),
    )
    show(window, summary)
    dialog = window.transform_dialog(UnitsFromColumnsDialog)
    assert dialog.advice.isHidden()
    assert ticked(dialog) == {"Group A": "Group A", "Group B": "Group B", "Group C": "Group C"}
    assert kept(dialog) == []
    assert dialog.dataset_name.text() == "Wells (one row per unit)"
    dialog.reason.setText("one row per sample")
    assert dialog.start()
    wait_until(lambda: not dialog.busy)
    made = dialog.result_version
    assert made is not None, dialog.error.text()
    assert [c.name for c in made.columns] == ["Unit", "Group", "Value"]
    assert [c.role for c in made.columns] == [
        ColumnRole.EXPERIMENTAL_UNIT_ID,
        ColumnRole.GROUP,
        ColumnRole.OUTCOME,
    ]
    assert made.row_count == 5  # the sample of Group B with no repeat at all is no unit
    record = window._datasets.transformation_for(window.session, made.dataset_version_id)
    found = dict(_operation_rows(record))
    assert found["Made by"] == "One row per unit from Wells version 2"
    assert found["Blank cells left out (no unit)"] == "1"
    assert found["Blank cells (column and row)"] == "Group B row 2"
    assert found["Reason"] == "one row per sample"

    show(window, made)
    design = window.new_design()
    assert design.unit_column.currentData() == made.columns[0].column_id
    assert design.group_column.currentData() == made.columns[1].column_id
    assert design.outcome_column.currentData() == made.columns[2].column_id
    design.reject()


def test_an_x_y_table_keeps_x_and_has_no_group_column(window):  # noqa: F811
    from pyr_stateplot.domain.data_tables import ReplicateKind, TableKind
    from pyr_stateplot.presentation.qt.units_dialog import UnitsFromColumnsDialog

    typed(window, TableKind.XY, [("0", "1", "2"), ("5", "3", "")], "Dose", ReplicateKind.UNITS)
    dialog = window.transform_dialog(UnitsFromColumnsDialog)
    assert ticked(dialog) == {"Y 1": "Y", "Y 2": "Y"}
    assert kept(dialog) == ["X"]
    assert not dialog.per_column  # cells stay units unless the user says otherwise
    assert "choose that each column is one unit" in dialog.advice.text()
    assert dialog.group_to.text() == "" and dialog.value_to.text() == "Y"
    operation = dialog.build()
    assert operation.group_to is None and operation.groups == ("Y", "Y")
    dialog.reject()


def test_a_table_with_a_unit_column_is_pointed_to_reshape(window):  # noqa: F811
    from pyr_stateplot.domain.data_tables import TableKind
    from pyr_stateplot.presentation.qt.units_dialog import UnitsFromColumnsDialog

    typed(window, TableKind.PAIRED, [("P1", "1", "2"), ("P2", "3", "4")], "Pairs")
    dialog = window.transform_dialog(UnitsFromColumnsDialog)
    assert ticked(dialog) == {}
    assert "Data › Reshape" in dialog.advice.text()
    assert not dialog.start()
    assert "Tick at least one value column" in dialog.error.text()
    dialog.reject()


def test_an_imported_dataset_starts_with_nothing_chosen(window, data_files):  # noqa: F811
    from PySide6.QtCore import Qt

    from pyr_stateplot.presentation.qt.units_dialog import UnitsFromColumnsDialog
    from tests.fixtures.demo import import_csv
    from tests.ui.test_data_grid import wait_until

    imported = import_csv(window.session, data_files["reference_groups.csv"], "Reference")
    show(window, imported)
    dialog = window.transform_dialog(UnitsFromColumnsDialog)
    assert ticked(dialog) == {} and dialog.advice.isHidden()
    dialog.values.item(0, 0).setCheckState(Qt.CheckState.Checked)
    dialog.values.item(0, 1).setText("All")
    dialog.group_to.clear()
    assert dialog.start()
    wait_until(lambda: not dialog.busy)
    assert dialog.result_version is not None, dialog.error.text()
    assert dialog.result_version.row_count == imported.row_count


def test_a_plate_reader_curve_makes_one_unit_per_culture_column(window, tmp_path):  # noqa: F811
    from PySide6.QtCore import Qt

    from pyr_stateplot.presentation.qt.inspector import _operation_rows
    from pyr_stateplot.presentation.qt.units_dialog import UnitsFromColumnsDialog
    from tests.fixtures.demo import import_csv
    from tests.integration.test_measured_variables_design import write
    from tests.ui.test_data_grid import wait_until

    rows = ["0,0.05,0.06,0.04", "5,0.09,,0.05", "10,0.20,0.18,0.07"]
    source = write(tmp_path / "plate.csv", "time_min,C1,C2,T1", rows)
    imported = import_csv(window.session, source, "Plate")
    show(window, imported)
    dialog = window.transform_dialog(UnitsFromColumnsDialog)
    assert "labelled by its column and row" in dialog.intro.text()
    dialog.mode.setCurrentIndex(1)
    assert dialog.per_column and "Each ticked value column is one unit" in dialog.intro.text()
    assert "Summarise Technical Repeats" in dialog.intro.text()
    assert dialog.keep_label.text() == "The time of each row (kept beside each value)"
    groups = {"C1": "Control", "C2": "Control", "T1": "Treated"}
    for row in range(dialog.values.rowCount()):
        name = dialog.values.item(row, 0).text()
        if name in groups:
            dialog.values.item(row, 0).setCheckState(Qt.CheckState.Checked)
            dialog.values.item(row, 1).setText(groups[name])
    assert not dialog.start()  # the time column is needed
    assert "keep the column that says the time" in dialog.error.text()
    dialog.keep.item(0).setCheckState(Qt.CheckState.Checked)
    assert dialog.start()
    wait_until(lambda: not dialog.busy)
    made = dialog.result_version
    assert made is not None, dialog.error.text()
    assert made.row_count == 8  # 3 cultures at 3 times, one reading missing
    found = dict(_operation_rows(window._datasets.transformation_for(
        window.session, made.dataset_version_id
    )))  # fmt: skip
    assert found["Units"] == "3"
    assert found["Missing readings (left out, not filled in)"] == "1"
    assert found["Blank cells (column and row)"] == "C2 row 2"
