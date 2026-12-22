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
