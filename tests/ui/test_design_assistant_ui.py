"""Experiment › Design Assistant…: questions in words that lead to New Design (M11 slice 4)."""

from __future__ import annotations

import importlib.util

import pytest

from tests.ui.test_data_grid import import_through_dialog, wait_until
from tests.ui.test_data_grid import window as window  # noqa: F401
from tests.ui.test_design_types_ui import texts, write

pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("PySide6") is None, reason="PySide6 not installed"
)


def pick(box, column_name: str) -> None:
    index = next(i for i in range(box.count()) if box.itemText(i).startswith(column_name))
    box.setCurrentIndex(index)


def answer(box, value) -> None:
    box.setCurrentIndex(box.findData(value))


def profiled(assistant) -> None:
    wait_until(lambda: not assistant.busy and assistant._profile is not None)


def test_a_growth_table_is_led_to_a_repeated_measures_design(window, tmp_path):  # noqa: F811
    from pyr_stateplot.domain.dataset import ColumnRole
    from pyr_stateplot.domain.design_assistant import RowsDiffer
    from pyr_stateplot.domain.experiment import DesignType

    rows = [
        f"C{c},{day},{'A' if c <= 2 else 'B'},{40 + c + day}"
        for c in range(1, 5)
        for day in (0, 7, 14)
    ]
    source = write(tmp_path / "growth.csv", "chick,day,diet,weight", rows)
    import_through_dialog(window, source, "Growth", c0={"role": ColumnRole.EXPERIMENTAL_UNIT_ID})
    assert window.assistant_action.isEnabled()
    assistant = window.design_assistant()
    form = assistant._form
    assert assistant.unit_column.currentText().startswith("chick")  # from its declared role
    profiled(assistant)
    assert assistant.rows_line.text() == "12 rows, 4 units: 4 units have several rows (up to 3)."
    assert form.isRowVisible(assistant.rows) and not form.isRowVisible(assistant.time_column)
    assert assistant.design_line.text() == "What differs between the rows of one unit?"
    assert not assistant.open_button.isEnabled()

    answer(assistant.rows, RowsDiffer.TIMES)
    assert form.isRowVisible(assistant.time_column) and form.isRowVisible(assistant.group_column)
    assert not form.isRowVisible(assistant.pair_column)
    pick(assistant.time_column, "diet")  # a wrong answer is shown, not corrected
    assert "same on every row of a unit" in assistant.advice_text.text()
    assert not assistant.open_button.isEnabled()
    pick(assistant.time_column, "day")
    pick(assistant.group_column, "diet")
    assert assistant.design_line.text().startswith("Design: Repeated measures")
    assert "keeps one treatment of diet throughout" in assistant.advice_text.text()
    assert assistant.open_button.isEnabled()

    assistant.open_button.click()
    dialog = window.last_design_dialog
    assert dialog is not None and dialog.isVisible()
    wait_until(lambda: dialog.proposal is not None and not dialog.busy)
    assert dialog.choice[1] is DesignType.REPEATED_MEASURES
    assert dialog.unit_column.currentText().startswith("chick")
    assert dialog.group_column.currentText().startswith("day")
    assert dialog.second_column.currentText().startswith("diet")
    assert [f.name for f in dialog.proposal.design.factors] == ["day", "diet"]
    assert not dialog.independent.isChecked()  # the user still confirms independence
    assert not dialog.create_button.isEnabled()
    assert not dialog.create_button.isEnabled()
    pick(dialog.outcome_column, "weight")  # New Design asks for the outcome
    dialog.independent.setChecked(True)
    dialog.reference_b.setCurrentText("A")
    assert dialog.create_button.isEnabled(), texts(dialog.issues)
    dialog.create()
    wait_until(lambda: not dialog.busy and dialog.result_experiment is not None)
    assert window.experiment_list.item(0).text(1) == (
        "4 experimental units · repeated measures at 3 day values · 2 treatments"
    )


def test_one_row_per_unit_leads_to_groups_factors_or_pairs(window, tmp_path):  # noqa: F811
    from pyr_stateplot.domain.experiment import DesignType, PairingKind

    rows = ["m1,low,F,L1,3.1", "m2,high,F,L1,4.0", "m3,low,M,L2,2.9", "m4,high,M,L2,4.4"]
    source = write(tmp_path / "mice.csv", "mouse,dose,sex,litter,weight", rows)
    import_through_dialog(window, source, "Mice")
    assistant = window.design_assistant()
    form = assistant._form
    assert assistant.unit_column.currentData() is None  # no declared role: nothing guessed
    assert "One Row per Unit" in assistant.advice_text.text()
    pick(assistant.unit_column, "mouse")
    profiled(assistant)
    assert assistant.rows_line.text() == "4 rows, 4 units: each unit has one row."
    assert not form.isRowVisible(assistant.rows) and form.isRowVisible(assistant.group_column)
    assert assistant.design_line.text().startswith("Design: Measured variables")
    pick(assistant.group_column, "dose")
    assert assistant.design_line.text() == "Design: Independent groups"
    assert form.isRowVisible(assistant.second_column)
    pick(assistant.second_column, "sex")
    assert assistant.advice.design_type is DesignType.TWO_FACTOR
    answer(assistant.second_column, None)
    pick(assistant.pair_column, "litter")
    assert (assistant.advice.design_type, assistant.advice.pairing) == (
        DesignType.PAIRED,
        PairingKind.MATCHED_UNITS,
    )
    assistant.open_button.click()
    dialog = window.last_design_dialog
    wait_until(lambda: dialog.proposal is not None and not dialog.busy)
    assert dialog.choice[2] is PairingKind.MATCHED_UNITS
    assert dialog.pair_column.currentText().startswith("litter")
    assert "in 2 pairs (low, high)" in dialog.summary.text()
    dialog.reject()


def test_repeated_readings_lead_to_a_data_step_and_no_design(window, tmp_path):  # noqa: F811
    from pyr_stateplot.domain.design_assistant import RowsDiffer

    rows = ["w1,A,0.51", "w1,A,0.49", "w2,B,0.70", "w2,B,0.72"]
    source = write(tmp_path / "wells.csv", "well,drug,absorbance", rows)
    import_through_dialog(window, source, "Wells")
    assistant = window.design_assistant()
    pick(assistant.unit_column, "well")
    profiled(assistant)
    answer(assistant.rows, RowsDiffer.REPEATS)
    assert assistant.design_line.text() == "First, a step on the data"
    assert "Summarise Technical Repeats" in assistant.advice_text.text()
    assert not assistant.open_button.isEnabled()
    assert not assistant._form.isRowVisible(assistant.group_column)
    earlier = assistant._generation
    old_profile = assistant._profile
    pick(assistant.unit_column, "drug")  # another unit column: a new profile is read
    profiled(assistant)
    current = assistant._profile
    assistant._on_profile(earlier, old_profile)  # the earlier read arriving late is ignored
    assert assistant._profile is current and current.units == 2
    assert assistant.rows_line.text() == "4 rows, 2 units: 2 units have several rows (up to 2)."
    assistant.reject()
    assert window.last_design_dialog is None
