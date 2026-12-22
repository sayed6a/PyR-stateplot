"""Offscreen Qt tests for P4: analysis dialog, result view, responsiveness, cancellation."""

from __future__ import annotations

import importlib.util
import time

import pytest

from tests.fixtures.analysis import REAL_RSCRIPT, StubEngine

pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("PySide6") is None, reason="PySide6 not installed"
)


def make_window(tmp_path, engine):
    from pyr_stateplot.application.analysis_service import AnalysisService
    from pyr_stateplot.application.dataset_service import DatasetService
    from pyr_stateplot.application.experiment_service import ExperimentService
    from pyr_stateplot.infrastructure.statistics.r_engine import REngine
    from pyr_stateplot.infrastructure.storage.analysis_store import FileSystemAnalysisStore
    from pyr_stateplot.infrastructure.storage.dataset_store import FileSystemDatasetStore
    from pyr_stateplot.infrastructure.storage.experiment_store import FileSystemExperimentStore
    from pyr_stateplot.presentation.qt.main_window import MainWindow
    from tests.fixtures.projects import make_service

    engine = engine if engine is not None else REngine(None)
    window = MainWindow(
        make_service(),
        DatasetService(FileSystemDatasetStore),
        ExperimentService(FileSystemExperimentStore, FileSystemDatasetStore),
        AnalysisService(
            FileSystemAnalysisStore, FileSystemExperimentStore, FileSystemDatasetStore, engine
        ),
    )
    window.show()
    assert window.create_project_at(tmp_path / "Study", "Study")
    return window


def prepare_reference(window, data_files):
    from pyr_stateplot.domain.dataset import ColumnRole
    from tests.ui.test_data_grid import import_through_dialog, wait_until

    import_through_dialog(
        window,
        data_files["reference_groups.csv"],
        "Reference",
        c0={"role": ColumnRole.EXPERIMENTAL_UNIT_ID},
        c1={"role": ColumnRole.GROUP},
        c2={"role": ColumnRole.OUTCOME},
    )
    design = window.new_design()
    wait_until(lambda: design.proposal is not None and not design.busy)
    design.independent.setChecked(True)
    design.reference.setCurrentText("Control")
    design.create()
    wait_until(lambda: not design.busy)
    assert window.run_anova_action.isEnabled()
    dialog = window.run_analysis_dialog()
    wait_until(lambda: dialog.plan is not None and not dialog.busy)
    return dialog


@pytest.mark.skipif(REAL_RSCRIPT is None, reason="Rscript not on PATH: NOT RUN")
def test_reference_analysis_through_the_window(app, tmp_path, data_files):
    from pathlib import Path

    from pyr_stateplot.infrastructure.statistics.r_engine import REngine
    from tests.ui.test_data_grid import wait_until

    window = make_window(tmp_path, REngine(Path(REAL_RSCRIPT)))
    try:
        dialog = prepare_reference(window, data_files)
        assert dialog.chosen_model() == "welch"  # the recommended test is preselected
        dialog.variance_model.setCurrentIndex(1)  # reference values are for the classical test
        assert not dialog.run_button.isEnabled()  # until the plan is remade
        wait_until(lambda: dialog.plan is not None and not dialog.busy)
        assert dialog.run_button.isEnabled()
        assert "18 experimental units in 3 groups" in dialog.target.text()
        assert dialog.runtime.text().startswith("R 4.")
        dialog.start()
        wait_until(lambda: not dialog.busy, timeout=60)
        run = dialog.result_run
        assert run is not None and str(run.execution.status) == "completed"
        panel = window.analysis_panel
        assert window.tabs.currentWidget() is window._analysis_tab
        assert "Completed" in panel.status.text() and "not reviewed" in panel.status.text()
        test = panel.tables["test"]
        assert test.item(0, 0).text() == "F = 61"
        assert [test.item(0, c).text() for c in (1, 2)] == ["2", "15"]
        assert test.item(0, 3).text() == "6.241e-08"
        assert test.horizontalHeaderItem(4).text() == "Mean square within"
        comparisons = panel.tables["comparisons"]
        assert comparisons.rowCount() == 3
        assert comparisons.item(0, 0).text() == "Treatment_A − Control"
        assert comparisons.horizontalHeaderItem(2).text() == "95% family-wise CI"
        assert comparisons.item(0, 1).text() == "5"
        assert panel.tables["groups"].rowCount() == 3
        assert window.analysis_list.count() == 1
        assert window.rerun_action.isEnabled()
        assert window.rerun_current_analysis()
        wait_until(lambda: not window.analysis_running, timeout=60)
        assert window.analysis_list.count() == 2
    finally:
        window.close()
        window.deleteLater()


def test_gui_stays_responsive_while_an_analysis_runs(app, tmp_path, data_files):
    from PySide6.QtCore import QTimer

    from tests.ui.test_data_grid import wait_until

    window = make_window(tmp_path, StubEngine(seconds=1.5))
    try:
        dialog = prepare_reference(window, data_files)
        ticks = []
        timer = QTimer()
        timer.setInterval(50)
        timer.timeout.connect(lambda: ticks.append(time.monotonic()))
        timer.start()
        started = time.monotonic()
        dialog.start()
        assert dialog.busy and dialog.cancel_button.text() == "Stop"
        wait_until(lambda: not dialog.busy, timeout=30)
        elapsed = time.monotonic() - started
        timer.stop()
        assert elapsed >= 1.4
        # The event loop kept running: ticks from start to end of the run, never a gap
        # of half a second. (A count of ticks depends on the speed of the machine:
        # a GitHub macOS machine gave 19 in 1.5 s.)
        assert len(ticks) >= 3
        gaps = [b - a for a, b in zip([started, *ticks], [*ticks, started + elapsed], strict=True)]
        assert max(gaps) < 0.5, gaps
        assert dialog.result_run is not None
    finally:
        window.close()
        window.deleteLater()


def test_stopping_from_the_dialog_records_a_cancelled_run(app, tmp_path, data_files):
    from tests.ui.test_data_grid import wait_until

    window = make_window(tmp_path, StubEngine(seconds=30))
    try:
        dialog = prepare_reference(window, data_files)
        dialog.start()
        wait_until(lambda: dialog.stage.text() == "Running R", timeout=10)
        dialog.reject()  # the Stop button
        assert "Stopping" in dialog.stage.text()
        wait_until(lambda: not dialog.busy, timeout=10)
        run = dialog.result_run
        assert run is not None and str(run.execution.status) == "cancelled"
        assert run.result is None
        assert "Cancelled" in window.analysis_panel.status.text()
    finally:
        window.close()
        window.deleteLater()


def test_missing_r_is_shown_and_blocks_running(app, tmp_path, data_files):
    window = make_window(tmp_path, None)
    try:
        dialog = prepare_reference(window, data_files)
        assert not dialog.run_button.isEnabled()
        assert "R was not found" in dialog.runtime.text()
        texts = [dialog.issues.item(i).text() for i in range(dialog.issues.count())]
        assert any("R was not found" in t for t in texts)
        dialog.reject()
    finally:
        window.close()
        window.deleteLater()


@pytest.mark.skipif(REAL_RSCRIPT is None, reason="Rscript not on PATH: NOT RUN")
def test_recommended_welch_analysis_and_manuscript_text(app, tmp_path, data_files):
    from pathlib import Path

    from PySide6.QtGui import QGuiApplication
    from PySide6.QtWidgets import QPushButton

    from pyr_stateplot.infrastructure.statistics.r_engine import REngine
    from tests.ui.test_data_grid import wait_until

    window = make_window(tmp_path, REngine(Path(REAL_RSCRIPT)))
    try:
        dialog = prepare_reference(window, data_files)
        assert "Welch" in dialog.method.text() and "Games-Howell" in dialog.method.text()
        dialog.start()
        wait_until(lambda: not dialog.busy, timeout=60)
        run = dialog.result_run
        assert run.configuration.welch and run.result.test.test_name == "welch_f"
        assert run.name.startswith("Welch ANOVA")
        panel = window.analysis_panel
        assert panel.tables["effects"].rowCount() == 2
        # Welch's F does not use a pooled mean square, so none is shown.
        headers = [
            panel.tables["test"].horizontalHeaderItem(c).text()
            for c in range(panel.tables["test"].columnCount())
        ]
        assert headers == ["Statistic", "df1", "df2", "p", "Units", "Groups"]
        shown = panel.manuscript.toPlainText()
        assert "Welch's F(2, 10.0)" in shown and "not been scientifically reviewed" in shown
        [copy] = [b for b in panel.findChildren(QPushButton) if b.text() == "Copy text"]
        copy.click()
        assert QGuiApplication.clipboard().text() == shown
    finally:
        window.close()
        window.deleteLater()


@pytest.mark.skipif(REAL_RSCRIPT is None, reason="Rscript not on PATH: NOT RUN")
def test_dunnett_through_the_window(app, tmp_path, data_files):
    """The third test choice plans and runs Dunnett against the declared control (ADR-022)."""
    from pathlib import Path

    from pyr_stateplot.domain.analysis import PostHocMethod
    from pyr_stateplot.infrastructure.statistics.r_engine import REngine
    from tests.ui.test_data_grid import wait_until

    window = make_window(tmp_path, REngine(Path(REAL_RSCRIPT)))
    try:
        dialog = prepare_reference(window, data_files)
        dialog.variance_model.setCurrentIndex(2)
        assert dialog.chosen_posthoc() is PostHocMethod.DUNNETT
        assert "control" in dialog.method.text() and "Dunnett" in dialog.method.text()
        wait_until(lambda: dialog.plan is not None and not dialog.busy)
        assert dialog.plan.configuration.dunnett
        dialog.start()
        wait_until(lambda: not dialog.busy, timeout=60)
        run = dialog.result_run
        assert run is not None and str(run.execution.status) == "completed"
        comparisons = window.analysis_panel.tables["comparisons"]
        assert [comparisons.item(r, 0).text() for r in range(comparisons.rowCount())] == [
            "Treatment_A − Control",
            "Treatment_B − Control",
        ]
        assert window.analysis_panel.tables["test"].item(0, 0).text() == "F = 61"
    finally:
        window.close()
        window.deleteLater()


@pytest.mark.skipif(REAL_RSCRIPT is None, reason="Rscript not on PATH: NOT RUN")
def test_one_sided_dunnett_through_the_window(app, tmp_path, data_files):
    """The direction is offered only with Dunnett; an open limit is shown as infinite."""
    from pathlib import Path

    from pyr_stateplot.domain.analysis import Alternative
    from pyr_stateplot.infrastructure.statistics.r_engine import REngine
    from tests.ui.test_data_grid import wait_until

    window = make_window(tmp_path, REngine(Path(REAL_RSCRIPT)))
    try:
        dialog = prepare_reference(window, data_files)
        assert dialog.direction.isHidden()  # hidden with its label (QFormLayout row)
        dialog.direction.setCurrentIndex(1)  # ignored unless Dunnett is chosen
        assert dialog.chosen_alternative() is Alternative.TWO_SIDED
        dialog.variance_model.setCurrentIndex(2)
        assert not dialog.direction.isHidden()
        assert dialog.chosen_alternative() is Alternative.GREATER
        wait_until(lambda: dialog.plan is not None and not dialog.busy)
        assert dialog.plan.configuration.alternative is Alternative.GREATER
        dialog.start()
        wait_until(lambda: not dialog.busy, timeout=60)
        run = dialog.result_run
        assert run is not None and str(run.execution.status) == "completed"
        comparisons = window.analysis_panel.tables["comparisons"]
        limits = [comparisons.item(r, 2).text() for r in range(comparisons.rowCount())]
        assert limits and all(text.endswith(" to ∞") for text in limits)
        dialog.variance_model.setCurrentIndex(1)  # Tukey: the direction row is hidden again
        assert dialog.direction.isHidden()
        assert dialog.chosen_alternative() is Alternative.TWO_SIDED
    finally:
        window.close()
        window.deleteLater()
