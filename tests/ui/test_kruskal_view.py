"""Offscreen Qt tests: the Kruskal–Wallis dialog and result panel (M5 slice 3, ADR-022)."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

from tests.fixtures.analysis import REAL_RSCRIPT, StubEngine
from tests.ui.test_analysis_view import make_window, prepare_reference
from tests.ui.test_data_grid import wait_until
from tests.ui.test_design_types_ui import texts
from tests.ui.test_two_way_view import crossed_design

pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("PySide6") is None, reason="PySide6 not installed"
)


def kruskal_dialog(window):
    dialog = window.run_kruskal_dialog()
    wait_until(lambda: dialog.plan is not None and not dialog.busy)
    return dialog


@pytest.mark.skipif(REAL_RSCRIPT is None, reason="Rscript not on PATH: NOT RUN")
def test_kruskal_wallis_through_the_window(app, tmp_path, data_files):
    from pyr_stateplot.infrastructure.statistics.r_engine import REngine

    window = make_window(tmp_path, REngine(Path(REAL_RSCRIPT)))
    try:
        prepare_reference(window, data_files).reject()
        assert window.kruskal_action.isEnabled()
        assert window.kruskal_action in window.analysis_button.menu().actions()
        dialog = kruskal_dialog(window)
        assert dialog.windowTitle() == "Kruskal–Wallis test"
        assert "18 experimental units in 3 groups" in dialog.target.text()
        assert "Holm" in dialog.method.text() and "same shape" in dialog.method.text()
        assert dialog.run_button.isEnabled()
        dialog.start()
        wait_until(lambda: not dialog.busy, timeout=60)
        run = dialog.result_run
        assert run is not None and run.name.startswith("Kruskal–Wallis: ")
        panel = window.analysis_panel
        assert set(panel.tables) == {"test", "effects", "groups", "comparisons", "diagnostics"}
        test = panel.tables["test"]
        assert test.item(0, 0).toolTip() == repr(run.result.test.statistic)
        assert panel.tables["comparisons"].rowCount() == 3
        assert "Dunn's comparisons" in panel.manuscript.toPlainText()
        method = dict(window.inspector.details.rows)["Method"]
        assert method == "Kruskal–Wallis test with Dunn's comparisons (Holm)"
        assert window.rerun_current_analysis()
        wait_until(lambda: not window.analysis_running, timeout=60)
        assert window.analysis_list.count() == 2
    finally:
        window.close()
        window.deleteLater()


def test_a_crossed_design_is_refused_by_the_kruskal_dialog(app, tmp_path):
    window = make_window(tmp_path, StubEngine())
    try:
        crossed_design(window, tmp_path)
        dialog = kruskal_dialog(window)
        assert any("crosses two factors" in t for t in texts(dialog.issues))
        assert not dialog.run_button.isEnabled()
    finally:
        window.close()
        window.deleteLater()
