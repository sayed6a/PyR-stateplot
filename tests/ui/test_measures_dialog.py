"""Data › Summary Measures… (M11 slice 2, ADR-030)."""

from __future__ import annotations

import importlib.util

import pytest

from tests.ui.test_data_table_dialog import window  # noqa: F401  (shared fixture)

pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("PySide6") is None, reason="PySide6 not installed"
)


def curves(window, tmp_path):  # noqa: F811
    from tests.fixtures.demo import import_csv
    from tests.integration.test_measured_variables_design import write
    from tests.integration.test_summary_measures import ROWS

    source = write(tmp_path / "curves.csv", "chick,day,diet,weight", ROWS)
    version = import_csv(window.session, source, "Curves")
    window.refresh_datasets(select=version.dataset_version_id)
    return version


def choose(box, name):
    box.setCurrentIndex(box.findText(name))


def test_the_measure_and_missing_times_are_chosen_then_recorded(window, tmp_path):  # noqa: F811
    from pyr_stateplot.domain.dataset import ColumnRole
    from pyr_stateplot.presentation.qt.inspector import _operation_rows
    from pyr_stateplot.presentation.qt.measures_dialog import SummaryMeasuresDialog
    from tests.ui.test_data_grid import wait_until

    curves(window, tmp_path)
    dialog = window.transform_dialog(SummaryMeasuresDialog)
    for box, name in (
        (dialog.unit_column, "chick"),
        (dialog.time_column, "day"),
        (dialog.value_column, "weight"),
        (dialog.group_column, "diet"),
    ):
        choose(box, name)
    assert [dialog.value_column.itemText(i) for i in range(dialog.value_column.count())] == [
        "—", "day", "weight",
    ]  # fmt: skip
    assert not dialog._form.isRowVisible(dialog.range_start)  # no measure chosen yet
    assert not dialog.start()
    assert "summary measure" in dialog.error.text()
    dialog.measure_buttons[next(iter(dialog.measure_buttons))].setChecked(True)  # the area
    assert dialog._form.isRowVisible(dialog.range_start) and not dialog._form.isRowVisible(
        dialog.at
    )
    assert dialog.summary_to.text() == "weight AUC"
    assert not dialog.start()
    assert "time is missing" in dialog.error.text()
    dialog.use_present.setChecked(True)
    dialog.range_start.setText("x")
    assert not dialog.start()
    assert "not a number" in dialog.error.text()
    dialog.range_start.setText("")
    dialog.reason.setText("planned: growth over the whole study")
    assert dialog.start()
    wait_until(lambda: not dialog.busy)
    made = dialog.result_version
    assert made is not None, dialog.error.text()
    assert [c.name for c in made.columns] == [
        "chick",
        "diet",
        "weight AUC",
        "weight AUC (times used)",
    ]
    assert [c.role for c in made.columns][:3] == [
        ColumnRole.EXPERIMENTAL_UNIT_ID, ColumnRole.GROUP, ColumnRole.OUTCOME,
    ]  # fmt: skip
    record = window._datasets.transformation_for(window.session, made.dataset_version_id)
    rows = dict(_operation_rows(record))
    assert rows["Made by"] == "Summary measure per unit from Curves version 1"
    assert rows["Summary"].startswith("the area under the curve (trapezoid rule)")
    assert rows["Units without a summary (missing)"] == "1"
    assert rows["Times missing (unit: times)"] == "C2: 4; C3: 0"
    assert rows["Reason"] == "planned: growth over the whole study"

    window.refresh_datasets(select=made.dataset_version_id)
    design = window.new_design()
    assert design.unit_column.currentData() == made.columns[0].column_id
    assert design.group_column.currentData() == made.columns[1].column_id
    assert design.outcome_column.currentData() == made.columns[2].column_id
    design.reject()


def test_the_value_at_a_time_asks_for_the_time(window, tmp_path):  # noqa: F811
    from pyr_stateplot.domain.operations import SummaryMeasure
    from pyr_stateplot.presentation.qt.measures_dialog import SummaryMeasuresDialog

    curves(window, tmp_path)
    dialog = window.transform_dialog(SummaryMeasuresDialog)
    for box, name in ((dialog.unit_column, "chick"), (dialog.time_column, "day")):
        choose(box, name)
    choose(dialog.value_column, "weight")
    dialog.measure_buttons[SummaryMeasure.VALUE_AT].setChecked(True)
    dialog.require_all.setChecked(True)
    assert dialog._form.isRowVisible(dialog.at) and not dialog._form.isRowVisible(dialog.range_end)
    dialog.at.setText("4")
    operation = dialog.build()
    assert (operation.at, operation.start, operation.end) == (4.0, None, None)
    assert operation.group_column_id is None and operation.summary_to == "weight value at"
    dialog.reject()
