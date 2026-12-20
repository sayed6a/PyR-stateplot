"""Offscreen Qt tests: the two-way ANOVA dialog and result panel (M5 slice 2, ADR-021)."""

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


def two_way_dialog(window):
    dialog = window.run_two_way_dialog()
    wait_until(lambda: dialog.plan is not None and not dialog.busy)
    return dialog


def crossed_design(window, tmp_path):
    from pyr_stateplot.domain.dataset import ColumnRole
    from pyr_stateplot.domain.experiment import DesignType

    sizes = {("none", "dark"): 3, ("none", "light"): 4, ("drug", "dark"): 3, ("drug", "light"): 5}
    rows = []
    for k, ((d, li), n) in enumerate(sizes.items()):
        rows += [f"{d}-{li}-{i},{d},{li},{10 + k + (i * 7) % 5 / 2}" for i in range(n)]
    source = write(tmp_path / "crossed.csv", "unit_id,drug,light,response", rows)
    import_through_dialog(
        window, source, "Crossed",
        c0={"role": ColumnRole.EXPERIMENTAL_UNIT_ID}, c1={"role": ColumnRole.GROUP},
        c2={"role": ColumnRole.FACTOR}, c3={"role": ColumnRole.OUTCOME},
    )  # fmt: skip
    design = window.new_design()
    wait_until(lambda: design.proposal is not None and not design.busy)
    choose(design, "Two crossed", DesignType.TWO_FACTOR)
    design.reference.setCurrentText("none")
    design.reference_b.setCurrentText("dark")
    design.independent.setChecked(True)
    design.create()
    wait_until(lambda: not design.busy)
    assert window.validate_current_design()
    wait_until(lambda: not window.validating)
    return sum(sizes.values())


@pytest.mark.skipif(REAL_RSCRIPT is None, reason="Rscript not on PATH: NOT RUN")
def test_two_way_anova_through_the_window(app, tmp_path):
    from pyr_stateplot.infrastructure.statistics.r_engine import REngine

    window = make_window(tmp_path, REngine(Path(REAL_RSCRIPT)))
    try:
        n = crossed_design(window, tmp_path)
        assert window.two_way_action.isEnabled()
        assert window.two_way_action in window.analysis_button.menu().actions()
        dialog = two_way_dialog(window)
        assert dialog.windowTitle() == "Two-way ANOVA"
        assert dialog.ss_choice.currentText().startswith("Type II")
        assert f"{n} experimental units in 4 combinations of levels (2 × 2)" in (
            dialog.target.text()
        )
        assert "No pairwise comparisons" in dialog.method.text()
        dialog.ss_choice.setCurrentIndex(1)
        assert not dialog.run_button.isEnabled()  # until the plan is remade
        wait_until(lambda: dialog.plan is not None and not dialog.busy)
        assert "sum-to-zero coding" in dialog.method.text()
        dialog.start()
        wait_until(lambda: not dialog.busy, timeout=60)
        run = dialog.result_run
        assert run is not None and run.name.startswith("Two-way ANOVA (Type III)")
        panel = window.analysis_panel
        assert set(panel.tables) == {"anova", "effects", "cells", "diagnostics"}
        anova = panel.tables["anova"]
        assert [anova.item(r, 0).text() for r in range(anova.rowCount())] == [
            "drug",
            "light",
            "drug × light",
            "Residual",
        ]
        assert anova.item(0, 4).toolTip() == repr(run.result.terms[0].f)
        assert panel.tables["cells"].rowCount() == 4
        assert "partial η²" in panel.manuscript.toPlainText()
        method = dict(window.inspector.details.rows)["Method"]
        assert method == "Two-way ANOVA (Type III sums of squares)"
        assert window.rerun_current_analysis()
        wait_until(lambda: not window.analysis_running, timeout=60)
        assert window.analysis_list.count() == 2
    finally:
        window.close()
        window.deleteLater()


def test_a_one_factor_design_is_refused_by_the_two_way_dialog(app, tmp_path, data_files):
    window = make_window(tmp_path, StubEngine())
    try:
        prepare_reference(window, data_files).reject()
        dialog = two_way_dialog(window)
        assert any("crosses two factors" in t for t in texts(dialog.issues))
        assert not dialog.run_button.isEnabled()
    finally:
        window.close()
        window.deleteLater()


def test_the_one_way_dialog_points_a_crossed_design_to_two_way_anova(app, tmp_path):
    window = make_window(tmp_path, StubEngine())
    try:
        crossed_design(window, tmp_path)
        dialog = window.run_analysis_dialog()
        wait_until(lambda: dialog.plan is not None and not dialog.busy)
        assert any("Run Two-way ANOVA" in t for t in texts(dialog.issues))
        dialog.reject()
        two_way = two_way_dialog(window)
        assert two_way.run_button.isEnabled()
        two_way.start()
        wait_until(lambda: not two_way.busy, timeout=30)
        assert two_way.result_run.result is not None
    finally:
        window.close()
        window.deleteLater()
