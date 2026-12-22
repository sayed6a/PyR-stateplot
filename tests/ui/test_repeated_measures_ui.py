"""The repeated-measures design in New Design and the design panel (M11 slice 1, ADR-030)."""

from __future__ import annotations

import importlib.util

import pytest

from tests.ui.test_data_grid import import_through_dialog, wait_until
from tests.ui.test_data_grid import window as window  # noqa: F401
from tests.ui.test_design_types_ui import choose, texts, write

pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("PySide6") is None, reason="PySide6 not installed"
)


def test_a_growth_curve_table_becomes_a_repeated_measures_design(window, tmp_path):  # noqa: F811
    from pyr_stateplot.domain.dataset import ColumnRole
    from pyr_stateplot.domain.experiment import DesignType

    rows = [
        f"C{c},{day},{'A' if c <= 2 else 'B'},{40 + c + day}"
        for c in range(1, 5)
        for day in (7, 0, 14)
    ]
    source = write(tmp_path / "growth.csv", "chick,day,diet,weight", rows)
    import_through_dialog(
        window,
        source,
        "Growth",
        c0={"role": ColumnRole.EXPERIMENTAL_UNIT_ID},
        c1={"role": ColumnRole.GROUP},
        c2={"role": ColumnRole.FACTOR},
        c3={"role": ColumnRole.OUTCOME},
    )
    dialog = window.new_design()
    wait_until(lambda: dialog.proposal is not None and not dialog.busy)
    # As independent groups by day, the rows of each chick are refused, with a pointer.
    assert any("choose a repeated-measures design" in t for t in texts(dialog.issues))

    dialog.second_column.setCurrentIndex(0)  # no treatment first
    choose(dialog, "Repeated measures", DesignType.REPEATED_MEASURES)
    form = dialog._form
    assert form.labelForField(dialog.group_column).text() == "Time or condition column"
    assert form.labelForField(dialog.second_column).text() == "Treatment column (optional)"
    assert form.isRowVisible(dialog.second_column) and not form.isRowVisible(dialog.reference)
    assert dialog.levels.isReadOnly() and dialog.levels.text() == "0, 7, 14"  # by value
    assert "4 experimental units" in dialog.summary.text()
    assert "(12 data rows)" in dialog.summary.text()
    assert "Independent units: 4" in dialog.summary.text()
    assert "independent of one another" in dialog.independent.text()

    dialog.second_column.setCurrentText("diet  (string)")
    wait_until(
        lambda: (
            not dialog._timer.isActive()
            and not dialog.busy
            and dialog.proposal is not None
            and len(dialog.proposal.design.factors) == 2
        )
    )
    assert "; diet: A 2, B 2" in dialog.summary.text()
    assert form.labelForField(dialog.reference_b).text() == "Reference treatment"
    dialog.reference_b.setCurrentText("A")
    assert not dialog.create_button.isEnabled()  # independence is the user's statement
    dialog.independent.setChecked(True)
    assert dialog.create_button.isEnabled(), texts(dialog.issues)
    dialog.create()
    wait_until(lambda: not dialog.busy)
    info = dialog.result_experiment
    assert info is not None
    assert [f.reference_level for f in info.design.factors] == [None, "A"]

    panel = window.design_panel
    assert "repeated measures" in panel.title.text()
    assert "each measured at day: 0, 7, 14" in panel.title.text()
    assert panel.units.headerItem().text(0) == "Treatment / unit"
    groups = [panel.units.topLevelItem(i) for i in range(panel.units.topLevelItemCount())]
    assert [(g.text(0), g.text(1)) for g in groups] == [("A", "2"), ("B", "2")]
    assert "Design and data agree" in panel.status.text()
    assert window.experiment_list.item(0).text(1) == (
        "4 experimental units · repeated measures at 3 day values · 2 treatments"
    )


def growth_design(window, tmp_path):  # noqa: F811
    """A growth table imported and declared as repeated measures with a treatment."""
    from pyr_stateplot.domain.dataset import ColumnRole
    from pyr_stateplot.domain.experiment import DesignType

    rows = [
        f"C{c},{day},{'A' if c <= 2 else 'B'},{40 + c + day * (2 if c <= 2 else 3)}"
        for c in range(1, 5)
        for day in (0, 7, 14)
        if (c, day) != (1, 7)
    ]
    source = write(tmp_path / "growth.csv", "chick,day,diet,weight", rows)
    import_through_dialog(
        window, source, "Growth",
        c0={"role": ColumnRole.EXPERIMENTAL_UNIT_ID}, c1={"role": ColumnRole.GROUP},
        c2={"role": ColumnRole.FACTOR}, c3={"role": ColumnRole.OUTCOME},
    )  # fmt: skip
    dialog = window.new_design()
    wait_until(lambda: dialog.proposal is not None and not dialog.busy)
    choose(dialog, "Repeated measures", DesignType.REPEATED_MEASURES)
    dialog.second_column.setCurrentText("diet  (string)")
    wait_until(
        lambda: (
            not dialog._timer.isActive()
            and not dialog.busy
            and dialog.proposal is not None
            and len(dialog.proposal.design.factors) == 2
        )
    )
    dialog.reference_b.setCurrentText("A")
    dialog.independent.setChecked(True)
    dialog.create()
    wait_until(lambda: not dialog.busy)
    assert dialog.result_experiment is not None, texts(dialog.issues)


@pytest.mark.skipif(
    __import__("tests.fixtures.analysis", fromlist=["REAL_RSCRIPT"]).REAL_RSCRIPT is None,
    reason="Rscript not on PATH: NOT RUN",
)
def test_each_time_is_described_and_drawn_over_time(app, tmp_path, monkeypatch):
    """M11 slice 3: Describe the Data, then Graph › New from Selected Analysis › Values over
    time, with only the options that mean something for it."""
    from pathlib import Path

    from PySide6.QtWidgets import QMessageBox

    from pyr_stateplot.domain.graph import GraphType
    from pyr_stateplot.infrastructure.statistics.r_engine import REngine
    from tests.fixtures.analysis import REAL_RSCRIPT
    from tests.ui.test_analysis_view import make_window
    from tests.ui.test_variables_view import finish, graph_rows, ready

    window = make_window(tmp_path, REngine(Path(REAL_RSCRIPT)))
    window.ask_unsaved = lambda _what: "discard"  # never wait for a person
    try:
        growth_design(window, tmp_path)
        dialog = ready(window.run_descriptives_dialog())
        assert "4 experimental units" in dialog.target.text()
        dialog.start()
        wait_until(lambda: not dialog.busy, timeout=60)
        assert dialog.result_run.result is not None, dialog.result_run.execution.message
        table = window.analysis_panel.tables["descriptives"]
        assert table.horizontalHeaderItem(0).text() == "diet × day"
        assert [table.item(r, 0).text() for r in range(table.rowCount())] == [
            "A × 0", "A × 7", "A × 14", "B × 0", "B × 7", "B × 14",
        ]  # fmt: skip
        assert [table.item(1, c).text() for c in (1, 2)] == ["1", "1"]  # C1 has no day 7

        warned = []
        monkeypatch.setattr(QMessageBox, "warning", lambda *a: warned.append(a[1:]))
        assert not window.new_graph_from_analysis(GraphType.MEAN_CI)  # explained, not drawn
        assert "Choose Values over time." in warned[0][1]
        assert window.new_graph_from_analysis(GraphType.TIME_COURSE)
        panel = window.graph_panel
        wait_until(lambda: not panel.busy)
        assert not panel.image.pixmap().isNull(), panel.banner.text()
        shown = graph_rows(panel)
        assert "Time label" in shown and "Error bars" in shown
        assert not {"p-values", "Test", "Group label", "Horizontal axis"} & set(shown)
        assert panel.points.text() == "Show each unit's curve" and panel.points.isChecked()
        for kind in ("strip", "box", "mean_ci", "line"):
            assert not panel.kind.model().item(panel.kind.findData(kind)).isEnabled()
        legend = panel.legend.toPlainText()
        assert (
            "each experimental unit's values joined in order of time (4 experimental units)"
            in legend
        )
        assert "A × 7 n = 1" in legend
        panel.error_bar.setCurrentIndex(panel.error_bar.findData("sem"))
        wait_until(lambda: not panel.busy)
        assert "standard error of the mean" in panel.legend.toPlainText()
        assert panel.save() and not panel.dirty
        assert window.graph_list.item(0).text(1).startswith("Values over time")
        assert panel.current_spec().graph_type is GraphType.TIME_COURSE
        from pyr_stateplot.presentation.qt.inspector import graph_details

        info = window._graphs.list(window.session)[0]
        found = dict(graph_details(info).rows)
        assert (found["Type"], found["Times"], found["Treatments"]) == (
            "Values over time", "0, 7, 14", "A, B",
        )  # fmt: skip
        assert found["Statistics from"].startswith("Analysis ")
    finally:
        window.graph_panel.clear()
        finish(window)
