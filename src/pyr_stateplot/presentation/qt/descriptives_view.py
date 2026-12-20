"""Descriptive statistics run dialog (M5 slice 5, ADR-024): any design, no test."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtWidgets import QComboBox, QFormLayout

from pyr_stateplot.application.analysis_service import AnalysisPlan
from pyr_stateplot.domain.descriptives import (
    DESCRIPTIVES_NOTE,
    METHOD_DESCRIPTION,
    DescriptivesInput,
    Summary,
)
from pyr_stateplot.presentation.qt.analysis_view import AnalysisDialog
from pyr_stateplot.presentation.texts import tr

SUMMARY_CHOICES = (
    (tr("Mean and standard deviation"), Summary.MEAN_SD),
    (tr("Median and quartiles"), Summary.MEDIAN_QUARTILES),
)


class DescriptivesDialog(AnalysisDialog):
    TITLE = tr("Descriptive statistics")
    ALPHA_LABEL = tr("Alpha (interval of the mean is at 1 − alpha)")

    def _add_choices(self, form: QFormLayout) -> None:
        self.summary = QComboBox()
        for label, summary in SUMMARY_CHOICES:
            self.summary.addItem(label, str(summary))
        self.summary.setToolTip(tr("The table always shows both"))
        self.summary.currentIndexChanged.connect(lambda _i: self.refresh())
        form.addRow(tr("Report in the draft text"), self.summary)

    def chosen_summary(self) -> Summary:
        return Summary(self.summary.currentData())

    def _show_method(self) -> None:
        self.method.setText(f"{METHOD_DESCRIPTION}.<br>{DESCRIPTIVES_NOTE}.")

    def _planner(self, alpha: float) -> Callable[[], AnalysisPlan]:
        summary = self.chosen_summary()
        return lambda: self._service.plan_descriptives(
            self._session, self._experiment_id, self._version_id, alpha=alpha, summary=summary
        )

    def _sample_text(self, plan: AnalysisPlan) -> str:
        assert isinstance(plan.data, DescriptivesInput)
        kind = getattr(plan.configuration, "independent_unit", "unit")
        counted = tr("matched pairs") if kind == "pair" else tr("experimental units")
        return f"{plan.data.independent_units} {counted}"
