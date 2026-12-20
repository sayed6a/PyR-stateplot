"""Offscreen Qt tests: the descriptive statistics dialog and the guided choice of a method
(M5 slice 5, ADR-024)."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

from tests.fixtures.analysis import REAL_RSCRIPT, StubEngine
from tests.ui.test_analysis_view import make_window, prepare_reference
from tests.ui.test_data_grid import wait_until
from tests.ui.test_design_types_ui import texts
from tests.ui.test_variables_view import create, finish, measured_design, ready

pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("PySide6") is None, reason="PySide6 not installed"
)
needs_r = pytest.mark.skipif(REAL_RSCRIPT is None, reason="Rscript not on PATH: NOT RUN")


def close(dialog):
    wait_until(lambda: not dialog.busy)
    dialog.reject()


@needs_r
def test_descriptives_through_the_window(app, tmp_path, data_files):
    from pyr_stateplot.infrastructure.statistics.r_engine import REngine

    window = make_window(tmp_path, REngine(Path(REAL_RSCRIPT)))
    try:
        close(prepare_reference(window, data_files))
        for action in (window.descriptives_action, window.guidance_action):
            assert action.isEnabled() and action in window.analysis_button.menu().actions()
        dialog = ready(window.run_descriptives_dialog())
        assert "18 experimental units" in dialog.target.text()
        assert "no hypothesis test" in dialog.method.text()
        dialog.summary.setCurrentIndex(1)
        ready(dialog)
        dialog.start()
        wait_until(lambda: not dialog.busy, timeout=60)
        assert dialog.result_run.result is not None, dialog.result_run.execution.message
        table = window.analysis_panel.tables["descriptives"]
        assert [table.item(r, 0).text() for r in range(3)] == [
            "Control", "Treatment_A", "Treatment_B",
        ]  # fmt: skip
        assert [table.item(r, 3).text() for r in range(3)] == ["10", "15", "19"]
        assert table.item(0, 4).text() == "1.41421"
        assert "median (lower to upper quartile" in window.analysis_panel.manuscript.toPlainText()
        (method,) = [v for k, v in window.inspector.details.rows if k == "Method"]
        assert method.startswith("Descriptive statistics of ")
    finally:
        finish(window)


def test_guidance_asks_first_then_opens_the_ordinary_dialog(app, tmp_path, data_files):
    from pyr_stateplot.domain.analysis import PostHocMethod, VarianceModel
    from pyr_stateplot.domain.guidance import Aim, Feature, Method, OutcomeKind

    window = make_window(tmp_path, StubEngine())
    try:
        close(prepare_reference(window, data_files))
        guidance = window.guidance_dialog()
        assert "independent groups, 3 levels · 18 independent units" in guidance.design.text()
        # the measurement level is not declared, so nothing is assumed
        assert guidance.outcome.currentData() is None
        assert "No method is recommended" in guidance.verdict.text()
        assert not guidance.open_button.isEnabled()

        guidance.outcome.setCurrentIndex(guidance.outcome.findData(str(OutcomeKind.QUANTITY)))
        assert guidance.selected().method is Method.WELCH_ANOVA
        assert [t.split(":")[0] for t in texts(guidance.methods)] == [
            "Recommended", "Alternative", "Alternative",
        ]  # fmt: skip
        assert "delacre-2019-welch-anova" in guidance.details.text()
        assert "Rule G12" in guidance.details.text()
        assert "does not look at the measured values" in guidance.details.text()

        guidance.features[Feature.CLUSTERED].setChecked(True)
        assert "No method is recommended" in guidance.verdict.text()
        assert guidance.selected() is None and not guidance.open_button.isEnabled()
        guidance.features[Feature.CLUSTERED].setChecked(False)

        guidance.aim.setCurrentIndex(guidance.aim.findData(str(Aim.COMPARE_WITH_CONTROL)))
        guidance.open_chosen()
        assert guidance.chosen is Method.DUNNETT
        dialog = ready(window.method_dialog(guidance.chosen))
        assert dialog.chosen_posthoc() is PostHocMethod.DUNNETT
        assert dialog.plan.configuration.variance_model is VarianceModel.EQUAL
        dialog.variance_model.setCurrentIndex(0)  # still the user's to change
        ready(dialog)
        assert dialog.plan.configuration.welch
        close(dialog)
        for method, title in (
            (Method.CLASSICAL_ANOVA, "One-way ANOVA"),
            (Method.KRUSKAL_WALLIS, "Kruskal–Wallis test"),
            (Method.DESCRIPTIVES, "Descriptive statistics"),
        ):
            dialog = window.method_dialog(method)
            assert dialog.windowTitle() == title
            close(dialog)
    finally:
        finish(window)


def test_guidance_for_measured_variables(app, tmp_path):
    from pyr_stateplot.domain.analysis import AnalysisMethod
    from pyr_stateplot.domain.guidance import Aim, Method, OutcomeKind

    window = make_window(tmp_path, StubEngine())
    try:
        create(measured_design(window, tmp_path, missing=True))
        guidance = window.guidance_dialog()
        assert guidance.aim.currentData() == str(Aim.ASSOCIATION)
        guidance.outcome.setCurrentIndex(guidance.outcome.findData(str(OutcomeKind.ORDERED)))
        assert guidance.selected().method is Method.SPEARMAN
        assert "1 value(s) are missing" in guidance.details.text()
        assert "No source is catalogued" in guidance.details.text()
        dialog = window.method_dialog(Method.SPEARMAN)
        assert dialog.chosen_method() is AnalysisMethod.SPEARMAN
        close(dialog)
        guidance.aim.setCurrentIndex(guidance.aim.findData(str(Aim.COMPARE)))
        assert "no groups or conditions" in guidance.verdict.text()
        guidance.reject()
        assert guidance.chosen is None
    finally:
        finish(window)


def test_comparison_methods_are_preselected(app, tmp_path):
    from pyr_stateplot.domain.guidance import Method
    from pyr_stateplot.presentation.qt.comparison_view import ComparisonDialog
    from pyr_stateplot.presentation.qt.guidance_view import COMPARISON_METHODS, preselect

    class Offline(ComparisonDialog):
        def refresh(self) -> None:
            """No planning: only the selection is under test."""

    for paired, methods in (
        (False, (Method.WELCH_T, Method.STUDENT_T, Method.MANN_WHITNEY)),
        (True, (Method.PAIRED_T, Method.WILCOXON)),
    ):
        dialog = Offline(None, None, "e", "v", paired=paired)
        for method in methods:
            preselect(dialog, method)
            assert dialog.chosen_method() is COMPARISON_METHODS[method]
        with pytest.raises(ValueError, match="not offered"):
            preselect(dialog, Method.WELCH_T if paired else Method.PAIRED_T)
        dialog.deleteLater()
