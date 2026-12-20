"""Offscreen Qt tests: paired and two-factor designs in the design dialog and panel (M4)."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

from tests.ui.test_data_grid import import_through_dialog, wait_until
from tests.ui.test_data_grid import window as window  # noqa: F401

pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("PySide6") is None, reason="PySide6 not installed"
)


def write(path: Path, header: str, rows: list[str]) -> Path:
    path.write_text("\n".join([header, *rows]) + "\n", encoding="utf-8")
    return path


def choose(dialog, label_start: str, design_type, pairing=None):
    index = next(
        i
        for i in range(dialog.design_type.count())
        if dialog.design_type.itemText(i).startswith(label_start)
    )
    dialog.design_type.setCurrentIndex(index)
    wait_until(
        lambda: (
            dialog.proposal is not None
            and not dialog.busy
            and not dialog._timer.isActive()
            and dialog.proposal.design.design_type is design_type
            and dialog.proposal.design.pairing is pairing
        )
    )


def texts(widget) -> list[str]:
    return [widget.item(i).text() for i in range(widget.count())]


def test_same_unit_paired_design_in_the_dialog_and_panel(window, tmp_path):  # noqa: F811
    from pyr_stateplot.domain.dataset import ColumnRole
    from pyr_stateplot.domain.experiment import DesignType, PairingKind

    rows = [f"S{i},{t},{i + d}" for i in range(1, 5) for t, d in (("before", 0), ("after", 2))]
    source = write(tmp_path / "paired.csv", "unit_id,time,response", rows)
    import_through_dialog(
        window,
        source,
        "Paired",
        c0={"role": ColumnRole.EXPERIMENTAL_UNIT_ID},
        c1={"role": ColumnRole.GROUP},
        c2={"role": ColumnRole.OUTCOME},
    )
    dialog = window.new_design()
    wait_until(lambda: dialog.proposal is not None and not dialog.busy)
    # As independent groups the same data are refused, with a pointer to the paired design.
    assert any("choose a paired design" in t for t in texts(dialog.issues))
    dialog.independent.setChecked(True)
    assert not dialog.create_button.isEnabled()

    choose(dialog, "Paired: each unit", DesignType.PAIRED, PairingKind.SAME_UNIT)
    assert not dialog.independent.isChecked()  # a new design states a new independence
    assert "measured once under each of the two conditions" in dialog.independent.text()
    assert not dialog._form.isRowVisible(dialog.pair_column)
    assert not dialog._form.isRowVisible(dialog.second_column)
    assert dialog._form.labelForField(dialog.group_column).text() == "Condition column"
    summary = dialog.summary.text()
    assert "4 experimental units" in summary and "(8 data rows)" in summary
    assert "Independent units: 4" in summary
    dialog.independent.setChecked(True)
    dialog.reference.setCurrentText("before")
    assert dialog.create_button.isEnabled()
    dialog.create()
    wait_until(lambda: not dialog.busy)
    assert dialog.result_experiment is not None
    assert dialog.result_experiment.design.factors[0].reference_level == "before"

    panel = window.design_panel
    assert "paired (each unit measured under both conditions)" in panel.title.text()
    assert panel.units.headerItem().text(1) == "Measured under"
    first = panel.units.topLevelItem(0)
    assert (first.text(0), first.text(1)) == ("S1", "before, after")
    assert "Design and data agree" in panel.status.text()
    assert window.experiment_list.item(0).text(1) == (
        "4 experimental units · paired, measured under both conditions"
    )


def test_matched_pairs_need_a_pair_column(window, tmp_path):  # noqa: F811
    from pyr_stateplot.domain.dataset import ColumnRole
    from pyr_stateplot.domain.experiment import DesignType, PairingKind

    rows = []
    for p in range(1, 4):
        rows += [f"A{p},L{p},placebo,{p}", f"B{p},L{p},active,{p + 1}"]
    source = write(tmp_path / "matched.csv", "unit_id,litter,drug,response", rows)
    import_through_dialog(
        window,
        source,
        "Matched",
        c0={"role": ColumnRole.EXPERIMENTAL_UNIT_ID},
        c2={"role": ColumnRole.GROUP},
        c3={"role": ColumnRole.OUTCOME},
    )
    dialog = window.new_design()
    wait_until(lambda: dialog.proposal is not None and not dialog.busy)
    index = next(
        i for i in range(dialog.design_type.count()) if "matched" in dialog.design_type.itemText(i)
    )
    dialog.design_type.setCurrentIndex(index)
    wait_until(lambda: not dialog._timer.isActive() and not dialog.busy)
    assert dialog._form.isRowVisible(dialog.pair_column)
    assert dialog.proposal is None and "pair IDs" in dialog.summary.text()
    dialog.pair_column.setCurrentText("litter  (string)")
    choose(dialog, "Paired: matched", DesignType.PAIRED, PairingKind.MATCHED_UNITS)
    assert "in 3 pairs" in dialog.summary.text()
    assert "Independent units: 3 pairs" in dialog.summary.text()
    dialog.independent.setChecked(True)
    dialog.create()
    wait_until(lambda: not dialog.busy)
    assert dialog.result_experiment is not None

    panel = window.design_panel
    pairs = [panel.units.topLevelItem(i) for i in range(panel.units.topLevelItemCount())]
    assert [(p.text(0), p.text(1), p.childCount()) for p in pairs] == [
        ("L1", "2", 2),
        ("L2", "2", 2),
        ("L3", "2", 2),
    ]
    assert (pairs[0].child(0).text(0), pairs[0].child(0).text(1)) == ("A1", "placebo")
    assert "pair ← litter" in panel.mapping.text()
    assert "3 pairs of" in panel.title.text()
    assert window.experiment_list.item(0).text(1) == "3 pairs of experimental units · paired"
    from pyr_stateplot.presentation.qt.inspector import experiment_details

    rows = dict(experiment_details(dialog.result_experiment).rows)
    assert rows["Design"] == "Paired"
    assert rows["Pairing"] == "Matched pairs of units, one unit per condition"
    assert rows["Independent units"] == "3 pairs"
    assert rows["Pairs independent"] == "Confirmed"


def test_two_crossed_factors(window, tmp_path):  # noqa: F811
    from pyr_stateplot.domain.dataset import ColumnRole
    from pyr_stateplot.domain.experiment import DesignType

    cells = [("none", "none"), ("none", "yes"), ("yes", "none"), ("yes", "yes")]
    rows = [f"U{i},{d},{li},{i}" for i, (d, li) in enumerate(cells * 2)]
    source = write(tmp_path / "crossed.csv", "unit_id,drug,light,response", rows)
    import_through_dialog(
        window,
        source,
        "Crossed",
        c0={"role": ColumnRole.EXPERIMENTAL_UNIT_ID},
        c1={"role": ColumnRole.GROUP},
        c2={"role": ColumnRole.FACTOR},
        c3={"role": ColumnRole.OUTCOME},
    )
    dialog = window.new_design()
    wait_until(lambda: dialog.proposal is not None and not dialog.busy)
    choose(dialog, "Two crossed", DesignType.TWO_FACTOR)
    assert dialog._form.isRowVisible(dialog.second_column)
    assert dialog.second_column.currentText() == "light  (string)"
    assert "in 2 × 2 combinations of drug and light" in dialog.summary.text()
    assert dialog.levels_b.text() == "none, yes"
    dialog.reference.setCurrentText("none")
    dialog.reference_b.setCurrentText("none")
    dialog.independent.setChecked(True)
    design, mapping = dialog.design_and_mapping()
    assert [f.reference_level for f in design.factors] == ["none", "none"]
    assert [f for f, _ in mapping.factor_columns] == ["drug", "light"]
    dialog.create()
    wait_until(lambda: not dialog.busy)
    assert dialog.result_experiment is not None

    panel = window.design_panel
    combos = [panel.units.topLevelItem(i) for i in range(panel.units.topLevelItemCount())]
    assert [(c.text(0), c.text(1)) for c in combos] == [
        ("drug none × light none", "2"),
        ("drug none × light yes", "2"),
        ("drug yes × light none", "2"),
        ("drug yes × light yes", "2"),
    ]
    assert "two crossed factors" in panel.title.text()
    assert window.experiment_list.item(0).text(1) == "8 experimental units · 2 × 2 combinations"
