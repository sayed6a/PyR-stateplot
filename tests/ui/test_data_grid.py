"""Offscreen Qt tests: data grid model/view, import dialog and main-window workflow."""

from __future__ import annotations

import importlib.util
import time
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("PySide6") is None, reason="PySide6 not installed"
)


def wait_until(predicate, timeout: float = 30.0) -> None:
    from PySide6.QtWidgets import QApplication

    deadline = time.monotonic() + timeout
    while not predicate():
        if time.monotonic() > deadline:
            raise AssertionError("condition not met in time")
        QApplication.processEvents()
        time.sleep(0.01)


@pytest.fixture
def window(app, tmp_path):
    from pyr_stateplot.application.dataset_service import DatasetService
    from pyr_stateplot.infrastructure.storage.dataset_store import FileSystemDatasetStore
    from pyr_stateplot.presentation.qt.main_window import MainWindow
    from tests.fixtures.projects import fake_clock, make_service

    clock = fake_clock(2000)
    main = MainWindow(
        make_service(), DatasetService(lambda root: FileSystemDatasetStore(root, now=clock))
    )
    main.show()
    assert main.create_project_at(tmp_path / "Study", "Study", "Synthetic")
    yield main
    main.close()


def import_through_dialog(window, path: Path, name: str, **columns):
    dialog = window.import_file(path)
    wait_until(lambda: dialog.preview is not None and not dialog.busy)
    for row, values in columns.items():
        dialog.set_column(int(row.removeprefix("c")), **values)
    dialog.dataset_name.setText(name)
    dialog.start_import()
    wait_until(lambda: not dialog.busy)
    return dialog


def test_reference_import_and_grid_display(window, data_files):
    from PySide6.QtCore import Qt

    from pyr_stateplot.domain.dataset import ColumnRole

    dialog = import_through_dialog(
        window,
        data_files["reference_groups.csv"],
        "Reference",
        c0={"role": ColumnRole.EXPERIMENTAL_UNIT_ID},
    )
    assert dialog.result_version is not None and dialog.result() == 1
    assert dialog.preview_model.rowCount() == 18
    assert window.dataset_list.count() == 1
    model, view = window.table_model, window.table_view
    assert (model.rowCount(), model.columnCount()) == (18, 3)
    assert "18 rows × 3 columns" in window.table_title.text()
    assert model.headerData(2, Qt.Orientation.Horizontal) == "response"
    assert "int64" in model.headerData(2, Qt.Orientation.Horizontal, Qt.ItemDataRole.ToolTipRole)
    assert model.data(model.index(0, 0)) == "U01" and model.data(model.index(17, 2)) == "17"
    right = int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    assert model.data(model.index(0, 2), Qt.ItemDataRole.TextAlignmentRole) == right
    # The latest version is editable (M3); edits wait as pending values until saved.
    assert model.flags(model.index(0, 0)) & Qt.ItemFlag.ItemIsEditable
    view.selectAll()
    assert len(view.selectionModel().selectedIndexes()) == 54
    view.horizontalHeader().resizeSection(0, 222)
    assert view.columnWidth(0) == 222
    assert view.indexWidget(model.index(0, 0)) is None


def test_large_dataset_is_served_on_demand(window, tmp_path):
    from PySide6.QtWidgets import QWidget

    from tests.fixtures.data_files import write_large_csv

    rows = 100_000
    import_through_dialog(window, write_large_csv(tmp_path / "large.csv", rows), "Large")
    model, view = window.table_model, window.table_view
    assert model.rowCount() == rows
    window.resize(1200, 800)
    wait_until(lambda: view.isVisible())
    cache = model.cache
    child_widgets = len(view.viewport().findChildren(QWidget))
    view.scrollToBottom()
    wait_until(lambda: cache.blocks_loaded >= 1)
    last = model.index(rows - 1, 0)
    assert model.data(last) == f"U{rows - 1:07d}"
    # Only the visible blocks were converted to Python rows, and no per-cell widgets exist.
    assert cache.cached_rows <= 256 * 64
    assert cache.blocks_loaded <= 4
    assert len(view.viewport().findChildren(QWidget)) == child_widgets
    assert window._datasets  # service kept; reader closes when the model is reset
    window.close_project()
    assert model.rowCount() == 0 and model.cache is None


def test_missing_values_are_shown_distinctly(window, data_files):
    from PySide6.QtCore import Qt

    import_through_dialog(window, data_files["missing_response_blank.csv"], "Missing")
    model = window.table_model
    index = model.index(3, 2)
    assert model.data(index) == "NA"
    assert model.data(index, Qt.ItemDataRole.FontRole).italic()
    assert "Missing value" in model.data(index, Qt.ItemDataRole.ToolTipRole)
    assert model.data(model.index(0, 2), Qt.ItemDataRole.ToolTipRole) is None


def test_type_mismatch_is_reported_in_the_dialog(window, data_files):
    from pyr_stateplot.domain.dataset import DataType

    dialog = import_through_dialog(
        window,
        data_files["non_numeric_response.csv"],
        "Bad",
        c2={"data_type": DataType.INT64},
    )
    assert dialog.result_version is None
    texts = [dialog.issues.item(i).text() for i in range(dialog.issues.count())]
    assert any("'abc' (row 7)" in t for t in texts), texts
    assert "nothing was added" in dialog.stage.text()
    assert not (window.session.root / "data").exists()
    assert window.dataset_list.count() == 0


def test_options_change_the_preview(window, data_files):
    from pyr_stateplot.domain.dataset import DataType

    dialog = window.import_file(data_files["reference_semicolon_comma.csv"])
    wait_until(lambda: dialog.preview is not None and not dialog.busy)
    assert dialog.preview.has_errors and not dialog.import_button.isEnabled()
    dialog.delimiter.setCurrentIndex(1)  # semicolon
    dialog.decimal.setCurrentIndex(1)  # comma
    dialog.refresh_preview()
    wait_until(lambda: not dialog.busy and dialog.preview is not None)
    assert dialog.preview.column_count == 3
    assert dialog.column_specs()[2].data_type is DataType.FLOAT64
    assert dialog.import_button.isEnabled()
    dialog.reject()


def test_columns_can_be_left_out_in_the_dialog(window, data_files):
    from PySide6.QtCore import Qt

    from pyr_stateplot.presentation.qt.import_dialog import COL_NAME, COL_TYPE

    dialog = window.import_file(data_files["blank_columns.xlsx"])
    wait_until(lambda: dialog.preview is not None and not dialog.busy)
    # Columns blank in every row start unticked, with their settings greyed out.
    assert [dialog.is_included(r) for r in range(7)] == [
        False,
        True,
        True,
        False,
        True,
        False,
        True,
    ]
    assert not dialog.columns.cellWidget(0, COL_TYPE).isEnabled()
    assert not dialog.columns.item(0, COL_NAME).flags() & Qt.ItemFlag.ItemIsEnabled
    assert dialog.columns_label.text().startswith("Columns: 4 of 7 will be imported. 3 left out")
    assert [s.include for s in dialog.column_specs()] == [
        False,
        True,
        True,
        False,
        True,
        False,
        True,
    ]

    dialog.set_included(6, False)  # the user leaves out the notes column too
    assert dialog.columns_label.text().startswith("Columns: 3 of 7")
    assert not dialog.columns.cellWidget(6, COL_TYPE).isEnabled()
    for row in (1, 2, 4):
        dialog.set_included(row, False)
    assert not dialog.import_button.isEnabled()  # nothing left to import
    dialog.set_included(1, True)
    dialog.set_included(2, True)
    dialog.set_included(4, True)
    assert dialog.columns.cellWidget(4, COL_TYPE).isEnabled()
    assert dialog.import_button.isEnabled()

    dialog.dataset_name.setText("Chosen columns")
    dialog.start_import()
    wait_until(lambda: not dialog.busy)
    version = dialog.result_version
    assert [c.name for c in version.columns] == ["unit_id", "group", "response"]
    excluded = [c["source_position"] for c in version.transformation["excluded_columns"]]
    assert excluded == [0, 3, 5, 6]
    assert "3 columns; 4 source column(s) left out; 1 warning(s)" in (
        window.statusBar().currentMessage()
    )
    details = dict(window.inspector.details.rows)
    assert details["Columns left out (4 of 7)"].startswith("column 1, column 4, column 6 (notes)")
    assert "holds 2 value(s)" in details["Import warning"]


def test_workbook_sheet_choice(window, data_files):
    dialog = window.import_file(data_files["two_sheets.xlsx"])
    wait_until(lambda: dialog.preview is not None and not dialog.busy)
    assert [dialog.sheet.itemText(i) for i in range(dialog.sheet.count())] == [
        "Notes",
        "Measurements",
    ]
    assert dialog.preview.column_count == 1
    dialog.sheet.setCurrentIndex(1)
    dialog.refresh_preview()
    wait_until(lambda: not dialog.busy and dialog.preview.column_count == 3)
    assert dialog.preview.options.sheet == "Measurements"
    dialog.reject()


def test_damaged_dataset_shows_an_error_state(window, data_files):
    dialog = import_through_dialog(window, data_files["reference_groups.csv"], "Reference")
    version = dialog.result_version
    parquet = window.session.root / version.relative_path
    parquet.write_bytes(b"damaged")
    assert not window.show_dataset(version.dataset_version_id)
    assert "checksum" in window.table_state.text()
    assert window.table_model.rowCount() == 0


def test_project_errors_are_shown_not_raised(window, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    shown = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: shown.append(args[1:]))
    assert not window.open_project_at(tmp_path / "missing")
    assert shown and shown[0][0] == "The project could not be opened"
    assert window.session is None  # the previous project was closed first
    assert not window.import_action.isEnabled()


def test_background_tasks_report_results_failures_and_cancellation(app):
    from pyr_stateplot.domain.errors import ImportCancelledError
    from pyr_stateplot.presentation.qt import background

    outcomes = []

    def slow(progress, cancel):
        progress("working", 0.5)
        deadline = time.monotonic() + 10
        while not cancel():
            if time.monotonic() > deadline:
                return "not cancelled"
            time.sleep(0.01)
        raise ImportCancelledError("stopped")

    tasks = [
        background.BackgroundTask(lambda p, c: 42),
        background.BackgroundTask(lambda p, c: 1 / 0),
        background.BackgroundTask(slow),
    ]
    for task in tasks:
        task.signals.progress.connect(lambda label, fraction: outcomes.append((label, fraction)))
        task.signals.succeeded.connect(lambda value: outcomes.append(("ok", value)))
        task.signals.failed.connect(lambda exc: outcomes.append(("failed", type(exc).__name__)))
        background.start(task)
    wait_until(lambda: ("working", 0.5) in outcomes)
    background.cancel_all()
    assert background.wait_for_all(10_000)
    wait_until(lambda: len([o for o in outcomes if o[0] in ("ok", "failed")]) == 3)
    assert ("ok", 42) in outcomes
    assert ("failed", "ZeroDivisionError") in outcomes
    assert ("failed", "ImportCancelledError") in outcomes


def test_running_out_of_memory_is_shown_with_words(app):
    """Python's MemoryError has no text of its own, so the window would show an empty error."""
    from pyr_stateplot.presentation.qt import background
    from pyr_stateplot.presentation.qt.main_window import error_text

    def no_memory(_progress, _cancel):
        raise MemoryError

    shown = []
    task = background.BackgroundTask(no_memory)
    task.signals.failed.connect(shown.append)
    background.start(task)
    wait_until(lambda: bool(shown))
    assert "not enough memory" in error_text(shown[0])
    assert "Close other programs" in error_text(shown[0])


def test_new_project_folder_name_is_portable(app, tmp_path):
    from pyr_stateplot.presentation.qt.main_window import NewProjectDialog

    dialog = NewProjectDialog()
    dialog.name.setText(' Study: "A/B" ')
    dialog.location.setText(str(tmp_path))
    assert dialog.project_root() == tmp_path / "Study_ _A_B_"
    dialog.name.setText("...")
    assert dialog.project_root() == tmp_path / "Project"


def test_design_dialog_and_panel_for_the_reference(window, data_files):
    from pyr_stateplot.domain.dataset import ColumnRole

    import_through_dialog(
        window,
        data_files["reference_groups.csv"],
        "Reference",
        c0={"role": ColumnRole.EXPERIMENTAL_UNIT_ID},
        c1={"role": ColumnRole.GROUP},
        c2={"role": ColumnRole.OUTCOME},
    )
    assert window.new_design_action.isEnabled() and not window.validate_action.isEnabled()
    dialog = window.new_design()
    wait_until(lambda: dialog.proposal is not None and not dialog.busy)
    # Columns are preselected only from the roles declared at import.
    assert [dialog.unit_column.currentText(), dialog.group_column.currentText()] == [
        "unit_id  (string)",
        "group  (string)",
    ]
    assert dialog.outcome_column.currentText() == "response  (int64)"
    assert "18 experimental units" in dialog.summary.text()
    assert "(18 data rows)" in dialog.summary.text()
    assert dialog.levels.text() == "Control, Treatment_A, Treatment_B"
    assert not dialog.create_button.isEnabled()  # independence not yet confirmed
    dialog.independent.setChecked(True)
    dialog.reference.setCurrentText("Control")
    assert dialog.create_button.isEnabled()
    dialog.create()
    wait_until(lambda: not dialog.busy)
    assert dialog.result_experiment is not None

    panel = window.design_panel
    assert window.experiment_list.count() == 1
    assert window.tabs.currentWidget() is panel
    levels = [panel.units.topLevelItem(i) for i in range(panel.units.topLevelItemCount())]
    assert [(item.text(0), item.text(1), item.childCount()) for item in levels] == [
        ("Control", "6", 6),
        ("Treatment_A", "6", 6),
        ("Treatment_B", "6", 6),
    ]
    assert "Design and data agree" in panel.status.text()
    assert "unit ID ← unit_id" in panel.mapping.text()
    assert window.validate_action.isEnabled()
    assert window.validate_current_design()
    wait_until(lambda: not window.validating)
    assert "Design and data agree" in panel.status.text()
    rows = window._experiments.mappings(window.session, dialog.result_experiment.experiment_id)
    assert len(rows) == 1


def test_design_dialog_refuses_repeated_measures_as_independent_units(window, data_files):
    from pyr_stateplot.domain.dataset import ColumnRole

    import_through_dialog(
        window,
        data_files["repeated_measures.csv"],
        "Repeated",
        c0={"role": ColumnRole.EXPERIMENTAL_UNIT_ID},
        c1={"role": ColumnRole.GROUP},
        c3={"role": ColumnRole.OUTCOME},
    )
    dialog = window.new_design()
    wait_until(lambda: dialog.proposal is not None and not dialog.busy)
    assert "6 experimental units" in dialog.summary.text()
    assert "(18 data rows)" in dialog.summary.text()
    dialog.independent.setChecked(True)
    assert not dialog.create_button.isEnabled()
    texts = [dialog.issues.item(i).text() for i in range(dialog.issues.count())]
    assert any("6 units, not 18" in t for t in texts), texts
    dialog.reject()
