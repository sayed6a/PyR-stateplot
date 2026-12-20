"""Offscreen Qt tests: the two-group comparison dialog and result panel (M5, ADR-020)."""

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


def comparison_dialog(window):
    dialog = window.run_comparison_dialog()
    wait_until(lambda: dialog.plan is not None and not dialog.busy)
    return dialog


@pytest.mark.skipif(REAL_RSCRIPT is None, reason="Rscript not on PATH: NOT RUN")
def test_two_independent_groups_through_the_window(app, tmp_path):
    from pyr_stateplot.domain.dataset import ColumnRole
    from pyr_stateplot.infrastructure.statistics.r_engine import REngine

    window = make_window(tmp_path, REngine(Path(REAL_RSCRIPT)))
    try:
        rows = [f"C{i},ctrl,{10 + i % 4}" for i in range(8)]
        rows += [f"T{i},trt,{12.5 + (i * 7) % 5}" for i in range(9)]
        source = write(tmp_path / "two.csv", "unit_id,group,response", rows)
        import_through_dialog(
            window, source, "Two groups",
            c0={"role": ColumnRole.EXPERIMENTAL_UNIT_ID}, c1={"role": ColumnRole.GROUP},
            c2={"role": ColumnRole.OUTCOME},
        )  # fmt: skip
        design = window.new_design()
        wait_until(lambda: design.proposal is not None and not design.busy)
        design.independent.setChecked(True)
        design.reference.setCurrentText("ctrl")
        design.create()
        wait_until(lambda: not design.busy)
        assert window.compare_action.isEnabled()
        assert window.compare_action in window.analysis_button.menu().actions()

        dialog = comparison_dialog(window)
        assert dialog.windowTitle() == "Compare two groups"
        assert dialog.method_choice.currentText().startswith("Welch's t-test (recommended")
        assert dialog.method_choice.count() == 3 and dialog.policy.isHidden()
        assert "delacre-2017-welch-default" in dialog.method.text()
        assert "17 experimental units in 2 groups" in dialog.target.text()
        dialog.method_choice.setCurrentIndex(2)  # Mann-Whitney
        assert not dialog.run_button.isEnabled()  # until the plan is remade
        wait_until(lambda: dialog.plan is not None and not dialog.busy)
        assert "Hodges-Lehmann" in dialog.method.text()
        dialog.method_choice.setCurrentIndex(0)
        wait_until(lambda: dialog.plan is not None and not dialog.busy)
        dialog.start()
        wait_until(lambda: not dialog.busy, timeout=60)
        run = dialog.result_run
        assert run is not None and run.name.startswith("Welch's t-test")
        panel = window.analysis_panel
        assert set(panel.tables) == {"test", "estimate", "effects", "groups", "diagnostics"}
        test = panel.tables["test"]
        assert test.item(0, 0).text().startswith("t = ")
        assert test.item(0, 3).text() == "t distribution" and test.item(0, 4).text() == "17"
        estimate = panel.tables["estimate"]
        assert estimate.item(0, 0).text() == "Difference in means"
        assert estimate.horizontalHeaderItem(2).text() == "95% CI"
        assert estimate.item(0, 1).toolTip() == repr(run.result.estimate.value)
        assert "trt − ctrl" in panel.manuscript.toPlainText()
        assert window.rerun_current_analysis()
        wait_until(lambda: not window.analysis_running, timeout=60)
        assert window.analysis_list.count() == 2
    finally:
        window.close()
        window.deleteLater()


def test_paired_design_offers_paired_methods_and_the_pair_policy(app, tmp_path):
    from pyr_stateplot.domain.dataset import ColumnRole
    from pyr_stateplot.domain.experiment import DesignType, PairingKind

    window = make_window(tmp_path, StubEngine())
    try:
        rows = [f"S{i},{t},{i + d}" for i in range(1, 6) for t, d in (("before", 0), ("after", 2))]
        rows.pop()  # S5 has no 'after' value
        source = write(tmp_path / "paired.csv", "unit_id,time,response", rows)
        import_through_dialog(
            window, source, "Paired",
            c0={"role": ColumnRole.EXPERIMENTAL_UNIT_ID}, c1={"role": ColumnRole.GROUP},
            c2={"role": ColumnRole.OUTCOME},
        )  # fmt: skip
        design = window.new_design()
        wait_until(lambda: design.proposal is not None and not design.busy)
        choose(design, "Paired: each unit", DesignType.PAIRED, PairingKind.SAME_UNIT)
        design.independent.setChecked(True)
        design.reference.setCurrentText("before")
        design.create()
        wait_until(lambda: not design.busy)

        dialog = comparison_dialog(window)
        labels = [dialog.method_choice.itemText(i) for i in range(dialog.method_choice.count())]
        assert labels[0].startswith("Paired t-test") and len(labels) == 2
        assert not dialog.policy.isHidden()
        assert any("never dropped silently" in t for t in texts(dialog.issues))
        assert not dialog.run_button.isEnabled()
        dialog.policy.setCurrentIndex(1)  # leave incomplete pairs out, recorded
        wait_until(lambda: dialog.plan is not None and not dialog.busy)
        assert "4 complete pairs (1 incomplete pair(s) left out)" in dialog.target.text()
        assert any(t.startswith("Warning:") and "S5" in t for t in texts(dialog.issues))
        assert dialog.run_button.isEnabled()
        dialog.start()
        wait_until(lambda: not dialog.busy, timeout=30)
        run = dialog.result_run
        assert run.configuration.missing_outcome_policy == "exclude_incomplete_pairs"
        panel = window.analysis_panel
        assert {"differences", "groups"} <= set(panel.tables)
        assert panel.tables["groups"].item(0, 0).text() == "before"
        method = dict(window.inspector.details.rows)["Method"]
        assert method == "Paired t-test (incomplete pairs left out)"
    finally:
        window.close()
        window.deleteLater()


def test_anova_dialog_still_plans_through_the_shared_dialog(app, tmp_path, data_files):
    window = make_window(tmp_path, StubEngine())
    try:
        dialog = prepare_reference(window, data_files)
        assert dialog.windowTitle() == "One-way ANOVA"
        assert "18 experimental units in 3 groups" in dialog.target.text()
        comparison = comparison_dialog(window)
        assert any("one-way ANOVA" in t for t in texts(comparison.issues))
        assert not comparison.run_button.isEnabled()
    finally:
        window.close()
        window.deleteLater()


def test_a_wide_result_table_keeps_every_row_visible(app):
    from PySide6.QtWidgets import QVBoxLayout, QWidget

    from pyr_stateplot.presentation.qt.analysis_view import _table

    host = QWidget()
    host.resize(300, 200)
    layout = QVBoxLayout(host)
    table = _table(["Name", "Basis"], [[("d", None), ("a very long explanation " * 8, None)]])
    layout.addWidget(table)
    host.show()
    wait_until(lambda: table.horizontalScrollBar().maximum() > 0)
    rows = table.horizontalHeader().height() + table.verticalHeader().length()
    assert table.height() >= rows + table.horizontalScrollBar().sizeHint().height()
    host.close()
