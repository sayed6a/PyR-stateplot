"""Data › Summarise Technical Repeats… (M10 slice 3, ADR-029)."""

from __future__ import annotations

import importlib.util

import pytest

from tests.ui.test_data_table_dialog import window  # noqa: F401  (shared fixture)

pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("PySide6") is None, reason="PySide6 not installed"
)

ROWS = [("S1", "0.10", "0.12", "0.11"), ("S2", "0.20", "", "0.26"), ("S3", "0.3", "0.3", "0.6")]


def wells(window):  # noqa: F811
    from pyr_stateplot.domain.data_tables import (
        ColumnKind,
        DataTableDraft,
        TableColumn,
        TableKind,
    )

    columns = (
        TableColumn("Sample", ColumnKind.LABEL),
        TableColumn("OD 1", ColumnKind.VALUE),
        TableColumn("OD 2", ColumnKind.VALUE),
        TableColumn("OD 3", ColumnKind.VALUE),
    )
    draft = DataTableDraft(TableKind.MEASURED_VARIABLES, columns, tuple(ROWS))
    version = window._datasets.create_data_table(window.session, draft, "Wells")
    window.refresh_datasets(select=version.dataset_version_id)
    return version


def tick(dialog, *names):
    from PySide6.QtCore import Qt

    for i in range(dialog.columns.count()):
        item = dialog.columns.item(i)
        if item.text().split("  ")[0] in names:
            item.setCheckState(Qt.CheckState.Checked)


def test_repeats_are_summarised_only_after_both_choices(window):  # noqa: F811
    from pyr_stateplot.presentation.qt.repeats_dialog import SummariseRepeatsDialog
    from tests.ui.test_data_grid import wait_until

    wells(window)
    assert window.summarise_action.isEnabled()
    dialog = window.transform_dialog(SummariseRepeatsDialog)
    # only number columns are offered
    assert [
        dialog.columns.item(i).text().split("  ")[0] for i in range(dialog.columns.count())
    ] == [
        "OD 1",
        "OD 2",
        "OD 3",
    ]
    assert not dialog.add_set_button.isEnabled()
    tick(dialog, "OD 1", "OD 2", "OD 3")
    assert dialog.set_name.text() == "OD"  # the common start of the names
    dialog.add_set()
    assert dialog.chosen_sets.item(0).text() == "OD: OD 1, OD 2, OD 3"
    assert not dialog.columns.item(0).flags() & dialog.columns.item(0).flags().ItemIsEnabled
    assert not dialog.start()
    assert "mean or the median" in dialog.error.text()
    dialog.median.setChecked(True)
    assert not dialog.start()
    assert "repeat is missing" in dialog.error.text()
    dialog.use_present.setChecked(True)
    dialog.reason.setText("three wells per sample")
    assert dialog.start()
    wait_until(lambda: not dialog.busy)
    version = dialog.result_version
    assert version is not None, dialog.error.text()
    assert [c.name for c in version.columns] == ["Sample", "OD", "OD (repeats used)"]
    assert window.data_studio.version.dataset_version_id == version.dataset_version_id
    from pyr_stateplot.presentation.qt.inspector import _operation_rows

    record = window._datasets.transformation_for(window.session, version.dataset_version_id)
    rows = dict(_operation_rows(record))
    assert rows["Made by"] == "Technical repeats summarised in version 1"
    assert rows["Summary"].startswith("the median of each unit's technical repeats")
    assert rows["Reason"] == "three wells per sample"
    assert rows["Units with a repeat missing"] == "1"


def test_a_set_can_be_removed_and_its_columns_offered_again(window):  # noqa: F811
    from pyr_stateplot.presentation.qt.repeats_dialog import SummariseRepeatsDialog

    wells(window)
    dialog = window.transform_dialog(SummariseRepeatsDialog)
    tick(dialog, "OD 1", "OD 2")
    dialog.set_name.setText("First two")
    dialog.set_name.setModified(True)
    dialog.add_set()
    dialog.chosen_sets.setCurrentRow(0)
    dialog.remove_set()
    assert dialog.sets == [] and dialog.chosen_sets.count() == 0
    item = dialog.columns.item(0)
    assert item.flags() & item.flags().ItemIsEnabled
    assert not dialog.start()
    assert "at least one set" in dialog.error.text()
    dialog.done(0)
