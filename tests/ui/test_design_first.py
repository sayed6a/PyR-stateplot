"""Analysis commands without a design, and two designs of one dataset (M10 slice 1, ADR-029)."""

from __future__ import annotations

import importlib.util

import pytest

from tests.fixtures.analysis import StubEngine

pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("PySide6") is None, reason="PySide6 not installed"
)

ANALYSES = (
    "guidance_action",
    "descriptives_action",
    "compare_action",
    "run_anova_action",
    "two_way_action",
    "kruskal_action",
    "correlation_action",
    "regression_action",
)


def make_design(window, name: str, *, measured: bool = False):
    from tests.ui.test_data_grid import wait_until

    design = window.new_design()
    wait_until(lambda: design.proposal is not None and not design.busy)
    design.name.setText(name)
    if measured:
        from pyr_stateplot.domain.experiment import DesignType
        from tests.ui.test_design_types_ui import choose

        choose(design, "Measured variables", DesignType.MEASURED_VARIABLES)
        assert len(design.chosen_variables()) == 1  # the outcome column, ticked already
    design.independent.setChecked(True)
    assert design.create_button.isEnabled()
    design.create()
    wait_until(lambda: not design.busy)
    assert design.result_experiment is not None
    return design.result_experiment


def test_analysis_commands_say_what_is_needed_without_a_design(app, tmp_path, data_files):
    from pyr_stateplot.domain.dataset import ColumnRole
    from tests.ui.test_analysis_view import make_window
    from tests.ui.test_data_grid import import_through_dialog

    window = make_window(tmp_path, StubEngine())
    asked, opened = [], []
    window.ask_for_design = lambda *, has_dataset: asked.append(has_dataset) or has_dataset
    window._exec_design_dialog = lambda: opened.append(True)
    try:
        for name in ANALYSES:  # nothing imported yet: available, and they say what is needed
            assert getattr(window, name).isEnabled(), name
            getattr(window, name).trigger()
        assert (asked, opened) == ([False] * len(ANALYSES), [])
        import_through_dialog(
            window,
            data_files["reference_groups.csv"],
            "Reference",
            c0={"role": ColumnRole.EXPERIMENTAL_UNIT_ID},
            c1={"role": ColumnRole.GROUP},
            c2={"role": ColumnRole.OUTCOME},
        )
        asked.clear()
        for name in ANALYSES:  # with a dataset selected, each offers to make the design
            getattr(window, name).trigger()
        assert asked == opened == [True] * len(ANALYSES)
    finally:
        window.close()
        window.deleteLater()


@pytest.mark.parametrize("has_dataset", [True, False])
def test_the_explanation_offers_a_design_only_when_there_is_a_dataset(app, tmp_path, has_dataset):
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication, QMessageBox

    from tests.ui.test_analysis_view import make_window

    window = make_window(tmp_path, StubEngine())
    seen = {}

    def answer():
        box = QApplication.activeModalWidget()
        assert isinstance(box, QMessageBox)
        seen["text"] = box.text() + " " + box.informativeText()
        seen["buttons"] = [b.text() for b in box.buttons()]
        chosen = [b for b in box.buttons() if b.text() == "New Design…"]
        (chosen[0] if chosen else box.buttons()[0]).click()

    try:
        QTimer.singleShot(0, answer)
        assert window.ask_for_design(has_dataset=has_dataset) is has_dataset
        assert "independent unit" in seen["text"]
        assert ("New Design…" in seen["buttons"]) is has_dataset
    finally:
        window.close()
        window.deleteLater()


def test_one_dataset_with_two_designs_and_a_single_described_variable(app, tmp_path, data_files):
    from pyr_stateplot.domain.dataset import ColumnRole
    from tests.ui.test_analysis_view import make_window
    from tests.ui.test_data_grid import import_through_dialog, wait_until

    window = make_window(tmp_path, StubEngine())
    try:
        import_through_dialog(
            window,
            data_files["reference_groups.csv"],
            "Reference",
            c0={"role": ColumnRole.EXPERIMENTAL_UNIT_ID},
            c1={"role": ColumnRole.GROUP},
            c2={"role": ColumnRole.OUTCOME},
        )
        version = window._current_version
        groups = make_design(window, "By group")
        assert window.show_dataset(version)
        measured = make_design(window, "Response alone", measured=True)
        assert groups.experiment_id != measured.experiment_id
        assert measured.design.design_type.value == "measured_variables"
        dialog = window.run_descriptives_dialog()
        wait_until(lambda: dialog.plan is not None and not dialog.busy)
        assert dialog.plan.ready, [i.message for i in dialog.plan.issues]
        correlation = window.run_correlation_dialog()
        wait_until(lambda: correlation.plan is not None and not correlation.busy)
        assert not correlation.plan.ready
        assert "too_few_variables" in {i.code for i in correlation.plan.issues}
    finally:
        window.close()
        window.deleteLater()
