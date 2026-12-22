"""Offscreen Qt tests: the measured-variables design, and the correlation and regression
dialogs and result panel (M5 slice 4, ADR-023)."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

from tests.fixtures.analysis import REAL_RSCRIPT, StubEngine
from tests.ui.test_analysis_view import make_window, prepare_reference
from tests.ui.test_data_grid import import_through_dialog, wait_until
from tests.ui.test_design_types_ui import choose, texts, write

pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("PySide6") is None, reason="PySide6 not installed"
)
needs_r = pytest.mark.skipif(REAL_RSCRIPT is None, reason="Rscript not on PATH: NOT RUN")
WATER = [180, 175, 190, 160, 200, 170, 185, 165, 195, 178]
AGE = [7, 28, 7, 28, 14, 14, 3, 56, 28, 3]
STRENGTH = [31.2, 44.9, 27.5, 52.3, 29.8, 41.0, 22.6, 55.4, 33.9, 24.1]


def measured_design(window, tmp_path, *, missing=False):
    """Import a dataset and create a measured-variables design through the dialog."""
    from pyr_stateplot.domain.dataset import ColumnRole
    from pyr_stateplot.domain.experiment import DesignType

    rows = [
        f"M{i},{s},{w},{'' if missing and i == 4 else a},lab"
        for i, (s, w, a) in enumerate(zip(STRENGTH, WATER, AGE, strict=True), start=1)
    ]
    source = write(tmp_path / "mixes.csv", "unit_id,strength,water,age,site", rows)
    import_through_dialog(
        window,
        source,
        "Mixes",
        c0={"role": ColumnRole.EXPERIMENTAL_UNIT_ID},
        c1={"role": ColumnRole.OUTCOME},
        c2={"role": ColumnRole.PREDICTOR},
        c3={"role": ColumnRole.PREDICTOR},
    )
    dialog = window.new_design()
    choose(dialog, "Measured variables", DesignType.MEASURED_VARIABLES)
    return dialog


def create(dialog):
    dialog.independent.setChecked(True)
    assert dialog.create_button.isEnabled()
    dialog.create()
    wait_until(lambda: not dialog.busy)
    assert dialog.result_experiment is not None


def ready(dialog):
    wait_until(lambda: dialog.plan is not None and not dialog.busy)
    return dialog


def finish(window):
    window.close()
    window.deleteLater()


def test_the_design_dialog_asks_for_variables_not_groups(app, tmp_path):
    from PySide6.QtCore import Qt

    window = make_window(tmp_path, StubEngine())
    try:
        dialog = measured_design(window, tmp_path)
        form = dialog._form
        for hidden in (dialog.group_column, dialog.levels, dialog.reference, dialog.outcome_column):
            assert not form.isRowVisible(hidden)
        assert form.isRowVisible(dialog.variables)
        # only numeric columns are offered; declared measurements start ticked
        assert [t.split("  ")[0] for t in texts(dialog.variables)] == ["strength", "water", "age"]
        assert len(dialog.chosen_variables()) == 3
        assert "10 experimental units" in dialog.summary.text()
        assert "measured once on each variable" in dialog.independent.text()
        dialog.independent.setChecked(True)
        for i in (0, 1):
            dialog.variables.item(i).setCheckState(Qt.CheckState.Unchecked)
        assert dialog.create_button.isEnabled()  # one variable is enough (ADR-029)
        dialog.variables.item(2).setCheckState(Qt.CheckState.Unchecked)
        assert not dialog.create_button.isEnabled()  # no variable at all
        dialog.variables.item(2).setCheckState(Qt.CheckState.Checked)
        for i in (0, 1):
            dialog.variables.item(i).setCheckState(Qt.CheckState.Checked)
        create(dialog)

        panel = window.design_panel
        assert "measured variables" in panel.title.text()
        assert "variables ← strength, water, age" in panel.mapping.text()
        assert "Design and data agree" in panel.status.text()
        assert (
            window.experiment_list.item(0).text(1) == "10 experimental units · measured variables"
        )
        # returning to a grouped design brings its rows back
        again = window.new_design()
        assert again._form.isRowVisible(again.group_column)
        assert not again._form.isRowVisible(again.variables)
        wait_until(lambda: not again.busy)
        again.reject()
    finally:
        finish(window)


@needs_r
def test_correlation_through_the_window(app, tmp_path):
    from pyr_stateplot.infrastructure.statistics.r_engine import REngine

    window = make_window(tmp_path, REngine(Path(REAL_RSCRIPT)))
    try:
        create(measured_design(window, tmp_path, missing=True))
        assert window.correlation_action in window.analysis_button.menu().actions()
        assert window.correlation_action.isEnabled()
        dialog = ready(window.run_correlation_dialog())
        assert dialog.windowTitle() == "Correlation"
        assert "variables strength and water" in dialog.target.text()
        assert "10 experimental units" in dialog.target.text()
        assert "not that one causes the other" in dialog.method.text()
        assert dialog.run_button.isEnabled()

        dialog.y_variable.setCurrentText("strength")
        ready(dialog)
        assert any("two different variables" in t for t in texts(dialog.issues))
        assert not dialog.run_button.isEnabled()

        dialog.y_variable.setCurrentText("age")
        ready(dialog)
        assert any("lack a value" in t for t in texts(dialog.issues))
        assert not dialog.run_button.isEnabled()
        dialog.policy.setCurrentIndex(1)
        dialog.method_choice.setCurrentIndex(1)
        ready(dialog)
        assert "9 experimental units (1 incomplete unit(s) left out)" in dialog.target.text()
        assert "Spearman" in dialog.method.text()
        dialog.start()
        wait_until(lambda: not dialog.busy, timeout=60)
        run = dialog.result_run
        assert run is not None and run.result is not None, run.execution.message
        assert run.result.excluded_units == ("M4",)
        panel = window.analysis_panel
        assert set(panel.tables) == {"test", "variables", "excluded", "diagnostics"}
        assert panel.tables["test"].item(0, 0).toolTip() == repr(run.result.estimate.value)
        assert "levels" not in panel.status.text()
        assert "Spearman's rank correlation" in panel.manuscript.toPlainText()
        method = dict(window.inspector.details.rows)["Method"]
        assert method == (
            "Spearman rank correlation of strength and age (incomplete units left out)"
        )
        assert window.rerun_current_analysis()
        wait_until(lambda: not window.analysis_running, timeout=60)
        assert window.analysis_list.count() == 2
    finally:
        finish(window)


@needs_r
def test_regression_through_the_window(app, tmp_path):
    from pyr_stateplot.infrastructure.statistics.r_engine import REngine

    window = make_window(tmp_path, REngine(Path(REAL_RSCRIPT)))
    try:
        create(measured_design(window, tmp_path))
        dialog = ready(window.run_regression_dialog())
        assert any("at least one predictor" in t for t in texts(dialog.issues))
        assert not dialog.run_button.isEnabled()
        assert dialog.predictors.item(0).isHidden()  # strength is the response
        dialog.set_predictors(["water", "age", "strength"])
        ready(dialog)
        assert len(dialog.chosen_predictors()) == 2  # the response is never a predictor
        assert "regression of strength on water, age" in dialog.target.text()
        dialog.response.setCurrentText("water")  # ticked before: unticked and hidden now
        ready(dialog)
        assert len(dialog.chosen_predictors()) == 1 and dialog.predictors.item(1).isHidden()
        dialog.response.setCurrentText("strength")
        dialog.set_predictors(["water", "age"])
        ready(dialog)
        assert dialog.run_button.isEnabled()
        dialog.start()
        wait_until(lambda: not dialog.busy, timeout=60)
        run = dialog.result_run
        assert run is not None and run.result is not None, run.execution.message
        panel = window.analysis_panel
        assert set(panel.tables) == {
            "coefficients", "fit", "variables", "influence", "diagnostics",
        }  # fmt: skip
        table = panel.tables["coefficients"]
        assert [table.item(i, 0).text() for i in range(3)] == ["Intercept", "water", "age"]
        assert table.item(1, 1).toolTip() == repr(run.result.coefficients[1].estimate)
        assert "ordinary least squares" in panel.manuscript.toPlainText()
        method = dict(window.inspector.details.rows)["Method"]
        assert method == "Linear regression of strength on water, age"
    finally:
        finish(window)


def test_a_grouped_design_is_refused_by_both_dialogs(app, tmp_path, data_files):
    window = make_window(tmp_path, StubEngine())
    try:
        prepare_reference(window, data_files).reject()
        for dialog in (window.run_correlation_dialog(), window.run_regression_dialog()):
            ready(dialog)
            assert any("pooling them can create or hide" in t for t in texts(dialog.issues))
            assert not dialog.run_button.isEnabled()
            dialog.reject()
    finally:
        finish(window)


def graph_rows(panel):
    """Option labels that can be seen."""
    form = panel._form
    from PySide6.QtWidgets import QFormLayout

    return [
        form.itemAt(i, QFormLayout.ItemRole.LabelRole).widget().text()
        for i in range(form.rowCount())
        if form.isRowVisible(i) and form.itemAt(i, QFormLayout.ItemRole.LabelRole) is not None
    ]


@needs_r
def test_scatter_plot_of_a_regression(app, tmp_path):
    """M6 slice 1, ADR-025: from the result to a saved graph, with only meaningful options."""
    from pyr_stateplot.domain.graph import AxisScale, FitDisplay, GraphType
    from pyr_stateplot.infrastructure.statistics.r_engine import REngine

    window = make_window(tmp_path, REngine(Path(REAL_RSCRIPT)))
    window.ask_unsaved = lambda _what: "discard"  # never wait for a person
    try:
        create(measured_design(window, tmp_path))
        dialog = ready(window.run_regression_dialog())
        dialog.set_predictors(["water"])
        ready(dialog)
        dialog.start()
        wait_until(lambda: not dialog.busy, timeout=60)
        assert window.new_graph_from_analysis(GraphType.SCATTER)
        panel = window.graph_panel
        wait_until(lambda: not panel.busy)
        assert not panel.image.pixmap().isNull()
        shown = graph_rows(panel)
        assert "Fitted line" in shown and "Horizontal axis" in shown and "Vertical label" in shown
        assert panel.overall.text() == "Show the stored result" and panel.overall.isChecked()
        assert not {"Centre", "Error bars", "p-values", "Group label"} & set(shown)
        assert not panel.kind.model().item(panel.kind.findData("line")).isEnabled()
        assert "confidence interval of the fitted mean" in panel.legend.toPlainText()
        panel.fit.setCurrentIndex(panel.fit.findData("line"))
        panel.x_scale.setCurrentIndex(panel.x_scale.findData("log10"))
        panel.x_min.setText("150")
        wait_until(lambda: not panel.busy)
        assert "Band" not in panel.legend.toPlainText()
        assert panel.save() and not panel.dirty
        spec = panel.current_spec()
        assert spec.fit is FitDisplay.LINE and spec.axes.x_min == 150
        assert spec.axes.x_scale is AxisScale.LOG10
        assert window.graph_list.item(0).text(1).startswith("Scatter plot")
        panel.fit.setCurrentIndex(panel.fit.findData("none"))
        wait_until(lambda: not panel.busy)
        assert "Fitted line" in graph_rows(panel)  # it can be shown again
    finally:
        window.graph_panel.clear()  # the last change is not kept
        finish(window)


def test_line_graph_from_a_dataset(app, tmp_path):
    from pyr_stateplot.domain.graph import GraphType
    from pyr_stateplot.presentation.qt.graph_view import NewDatasetGraphDialog

    window = make_window(tmp_path, StubEngine())
    window.ask_unsaved = lambda _what: "discard"
    try:
        create(measured_design(window, tmp_path))
        version = window._datasets.get_version(window.session, window._current_version)
        dialog = NewDatasetGraphDialog(version, window)
        ok = dialog.buttons.button(dialog.buttons.StandardButton.Ok)
        assert dialog.series_column() is None and not dialog._form.isRowVisible(dialog.series)
        dialog.kind.setCurrentIndex(dialog.kind.findData("line"))
        names = [dialog.x.itemText(i) for i in range(dialog.x.count())]
        assert names == ["strength", "water", "age"]  # numbers only
        assert dialog.x.currentData() != dialog.y.currentData() and ok.isEnabled()
        assert "never averaged" in dialog.hint.text()
        dialog.x.setCurrentIndex(dialog.x.findData(dialog.y.currentData()))
        assert not ok.isEnabled()  # the same column on both axes
        ids = {c.name: c.column_id for c in version.columns}
        dialog.reject()
        assert window.new_graph_from_dataset(
            ids["age"], ids["strength"], GraphType.LINE, ids["unit_id"]
        )
        panel = window.graph_panel
        wait_until(lambda: not panel.busy)
        assert panel.last_preview.png is not None and "10 series" in panel.banner.text()
        assert "Fitted line" not in graph_rows(panel)
        panel.kind.setCurrentIndex(panel.kind.findData("scatter"))
        wait_until(lambda: not panel.busy)
        assert "Warning" in panel.banner.text() and "not told apart" in panel.banner.text()
        assert window.new_graph_from_dataset(ids["age"], ids["strength"], GraphType.LINE)
        wait_until(lambda: not panel.busy)
        assert "Values are never averaged" in panel.banner.text()
        assert panel.last_preview.png is None and not panel.save()
        panel.clear()
    finally:
        finish(window)
