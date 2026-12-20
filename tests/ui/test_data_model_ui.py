"""Offscreen Qt tests for M2: date formats and levels in the import dialog, the levels
dialog, dates in the grid, and versions and lineage in the inspector."""

from __future__ import annotations

import importlib.util
from dataclasses import replace

import pytest

from tests.ui.test_data_grid import wait_until, window  # noqa: F401 (fixture)

pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("PySide6") is None, reason="PySide6 not installed"
)

SOURCE = (
    "unit,dose,visit,taken_at,conc\n"
    "U01,low,05/01/2026,2026-01-05 08:30,0.12\n"
    "U02,high,31/01/2026,2026-01-31 17:05:09.25,0.80\n"
    "U03,medium,1/2/2026,,1.5\n"
)


@pytest.fixture
def visits(tmp_path):
    path = tmp_path / "visits.csv"
    path.write_text(SOURCE, encoding="utf-8")
    return path


def open_dialog(window, path):  # noqa: F811
    dialog = window.import_file(path)
    wait_until(lambda: dialog.preview is not None and not dialog.busy)
    return dialog


def test_natural_order_puts_numbers_by_size_first():
    from pyr_stateplot.presentation.qt.levels_dialog import natural_order

    assert natural_order(["10", "b", "2", "A", "2", "-1.5"]) == ["-1.5", "2", "10", "A", "b"]


def test_levels_dialog_edits_the_list(app):
    from pyr_stateplot.presentation.qt.levels_dialog import LevelsDialog

    dialog = LevelsDialog("dose", None, ["low", "high", "medium"], preview_rows=3, ordinal=True)
    assert dialog.windowTitle() == "Levels of dose"
    assert dialog.levels() == ("high", "low", "medium")  # alphabetical until ordered
    dialog.list.setCurrentRow(1)
    dialog.move(-1)
    assert dialog.levels() == ("low", "high", "medium")
    dialog.list.setCurrentRow(2)
    dialog.move(-1)
    dialog.move(-5)  # out of range: ignored
    assert dialog.levels() == ("low", "medium", "high")
    assert not dialog.add_level(" low ") and not dialog.add_level("  ")
    dialog.entry.setText(" very high ")
    dialog.entry.returnPressed.emit()
    assert dialog.levels()[-1] == "very high" and dialog.entry.text() == ""
    dialog.list.setCurrentRow(0)
    dialog.remove_selected()
    assert dialog.levels() == ("medium", "high", "very high")
    dialog.use_preview_values()
    assert dialog.levels() == ("high", "low", "medium")
    kept = LevelsDialog("dose", ("b", "a"), ["a", "b", "c"], preview_rows=3, ordinal=False)
    assert kept.levels() == ("b", "a")  # declared levels are not reordered
    dialog.deleteLater()
    kept.deleteLater()


def test_format_and_levels_controls_follow_type_and_level(window, visits):  # noqa: F811
    from pyr_stateplot.domain.dataset import DataType, MeasurementLevel
    from pyr_stateplot.presentation.qt.import_dialog import COL_FORMAT, COL_LEVELS, NO_LEVELS

    dialog = open_dialog(window, visits)
    specs = dialog.column_specs()
    assert specs[2].data_type is DataType.STRING  # day/month order is never guessed
    assert specs[3].data_type is DataType.DATETIME and specs[3].date_format == "YYYY-MM-DD"
    fmt, levels = dialog.columns.cellWidget(2, COL_FORMAT), dialog.columns.cellWidget(1, COL_LEVELS)
    assert not fmt.isEnabled() and not levels.isEnabled()
    dialog.set_column(2, data_type=DataType.DATE, date_format="DD/MM/YYYY")
    assert fmt.isEnabled() and dialog.column_specs()[2].date_format == "DD/MM/YYYY"

    dialog.set_column(1, level=MeasurementLevel.ORDINAL)
    assert levels.isEnabled() and levels.text() == NO_LEVELS
    assert dialog.preview_values(1) == ["low", "high", "medium"]
    dialog.set_column(1, levels=("low", "medium", "high"))
    assert levels.text() == "3 level(s)"
    assert dialog.column_specs()[1].levels == ("low", "medium", "high")
    # Levels are kept but not used while the level is not categorical.
    dialog.set_column(1, level=MeasurementLevel.INTERVAL)
    assert not levels.isEnabled() and dialog.column_specs()[1].levels is None
    dialog.set_column(1, level=MeasurementLevel.ORDINAL)
    assert dialog.column_specs()[1].levels == ("low", "medium", "high")
    # Leaving a column out greys its controls.
    dialog.set_included(2, False)
    assert not fmt.isEnabled()
    dialog.reject()


def test_levels_dialog_from_the_import_dialog_offers_preview_values(window, visits):  # noqa: F811
    from PySide6.QtWidgets import QLabel

    from pyr_stateplot.domain.dataset import MeasurementLevel

    dialog = open_dialog(window, visits)
    dialog.set_column(1, level=MeasurementLevel.ORDINAL)
    levels = dialog.levels_dialog(1)
    assert levels.levels() == ("high", "low", "medium")
    intro = levels.findChildren(QLabel)[0].text()
    assert "lowest to highest" in intro and "first 3 preview rows: 3" in intro
    levels.deleteLater()
    dialog.reject()


def test_an_ordinal_text_column_without_levels_cannot_be_imported(window, visits):  # noqa: F811
    from pyr_stateplot.domain.dataset import MeasurementLevel

    dialog = open_dialog(window, visits)
    dialog.set_column(1, level=MeasurementLevel.ORDINAL)
    dialog.start_import()
    wait_until(lambda: not dialog.busy)
    assert dialog.result_version is None
    shown = [dialog.issues.item(i).text() for i in range(dialog.issues.count())]
    assert any("levels in order" in text for text in shown), shown
    dialog.reject()


def test_dates_and_levels_import_and_show_in_grid_and_inspector(window, visits):  # noqa: F811
    from pyr_stateplot.domain.dataset import ColumnLimits, DataType, MeasurementLevel
    from pyr_stateplot.domain.transformation import ColumnMetadata, MetadataRevision
    from pyr_stateplot.presentation.qt.inspector import dataset_details

    dialog = open_dialog(window, visits)
    dialog.set_column(1, level=MeasurementLevel.ORDINAL, levels=("low", "medium", "high"))
    dialog.set_column(2, data_type=DataType.DATE, date_format="DD/MM/YYYY")
    dialog.set_column(4, unit="ng/mL")
    dialog.dataset_name.setText("Visits")
    dialog.start_import()
    wait_until(lambda: not dialog.busy)
    version = dialog.result_version
    assert version is not None, [dialog.issues.item(i).text() for i in range(dialog.issues.count())]

    model = window.table_model
    wait_until(lambda: model.rowCount() == 3)
    # Dates are shown in ISO form whatever the source format, so they are never ambiguous.
    assert [model.data(model.index(r, 2)) for r in range(3)] == [
        "2026-01-05",
        "2026-01-31",
        "2026-02-01",
    ]
    assert model.data(model.index(1, 3)) == "2026-01-31 17:05:09.250000"
    assert model.data(model.index(2, 3)) == "NA"

    shown = dict(window.inspector.details.rows)
    assert shown["Made by"] == "Import of the preserved original file"
    assert shown["Column: dose"] == "ordinal levels: low < medium < high"
    assert shown["Column: visit"] == "date written DD/MM/YYYY"
    assert shown["Column: taken_at"] == "date and time written YYYY-MM-DD HH:MM[:SS]"
    assert "upgraded" not in shown["Recorded"]

    datasets = window._datasets
    columns = tuple(
        replace(ColumnMetadata.of(c), limits=ColumnLimits(0.05, 0.1, 2))
        if c.name == "conc"
        else ColumnMetadata.of(c)
        for c in version.columns
    )
    revised = datasets.revise_metadata(
        window.session, MetadataRevision(version.dataset_version_id, columns, "assay limits")
    )
    record = datasets.transformation_for(window.session, revised.dataset_version_id)
    rows = dict(dataset_details(revised, record).rows)
    assert rows["Made by"] == "Metadata revision of version 1"
    assert rows["Reason"] == "assay limits"
    assert rows["Changed: conc · limits"] == (
        "none → detection 0.05, lower quantification 0.1, upper quantification 2"
    )
    assert rows["Data file"].startswith("Shared with the earlier version")
    assert rows["Column: conc"] == "LOD 0.05 ng/mL · LLOQ 0.1 ng/mL · ULOQ 2 ng/mL"


def test_backfilled_and_unrecorded_origins_are_explained(window, data_files):  # noqa: F811
    from pyr_stateplot.domain.transformation import TransformationKind
    from pyr_stateplot.presentation.qt.inspector import dataset_details
    from tests.ui.test_data_grid import import_through_dialog

    dialog = import_through_dialog(window, data_files["reference_groups.csv"], "Reference")
    version = dialog.result_version
    record = window._datasets.transformation_for(window.session, version.dataset_version_id)
    upgraded = dict(dataset_details(version, replace(record, backfilled=True)).rows)
    assert upgraded["Recorded"].endswith("record written when the project was upgraded")
    early = replace(record, kind=TransformationKind.UNRECORDED, backfilled=True)
    assert dict(dataset_details(version, early).rows)["Made by"].startswith("Not recorded")
    assert "Made by" not in dict(dataset_details(version).rows)
