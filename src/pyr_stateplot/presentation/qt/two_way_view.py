"""Two-way ANOVA run dialog (M5, ADR-021): the type of sums of squares is chosen up front."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtWidgets import QComboBox, QFormLayout

from pyr_stateplot.application.analysis_service import AnalysisPlan
from pyr_stateplot.domain.two_way import (
    EFFECT_DESCRIPTION,
    INTERACTION_NOTE,
    METHOD_DESCRIPTION,
    SS_DESCRIPTIONS,
    SumsOfSquares,
    TwoWayConfiguration,
    TwoWayInput,
)
from pyr_stateplot.presentation.qt.analysis_view import AnalysisDialog
from pyr_stateplot.presentation.texts import tr

SS_CHOICES = (
    (tr("Type II (main effects adjusted for each other)"), SumsOfSquares.TYPE_II),
    (tr("Type III (every term adjusted for all others)"), SumsOfSquares.TYPE_III),
)


class TwoWayDialog(AnalysisDialog):
    TITLE = tr("Two-way ANOVA")
    ALPHA_LABEL = tr("Alpha (confidence level 1 − alpha)")

    def _add_choices(self, form: QFormLayout) -> None:
        self.ss_choice = QComboBox()
        for label, ss in SS_CHOICES:
            self.ss_choice.addItem(label, str(ss))
        self.ss_choice.currentIndexChanged.connect(self._test_changed)
        form.addRow(tr("Sums of squares"), self.ss_choice)

    def chosen_ss(self) -> SumsOfSquares:
        return SumsOfSquares(self.ss_choice.currentData())

    def _show_method(self) -> None:
        self.method.setText(
            tr(
                "{method_description}.<br>{ss_descriptions}.<br>"
                "Effect size: {effect_description}.<br>{interaction_note} No pairwise "
                "comparisons are computed.",
                method_description=METHOD_DESCRIPTION,
                ss_descriptions=SS_DESCRIPTIONS[self.chosen_ss()],
                effect_description=EFFECT_DESCRIPTION,
                interaction_note=INTERACTION_NOTE,
            )
        )

    def _planner(self, alpha: float) -> Callable[[], AnalysisPlan]:
        ss = self.chosen_ss()
        return lambda: self._service.plan_two_way_anova(
            self._session, self._experiment_id, self._version_id, alpha=alpha,
            sums_of_squares=ss,
        )  # fmt: skip

    def _sample_text(self, plan: AnalysisPlan) -> str:
        data, config = plan.data, plan.configuration
        assert isinstance(data, TwoWayInput) and isinstance(config, TwoWayConfiguration)
        return tr(
            "{n_values} experimental units in {n_levels} combinations of "
            "levels ({n_levels_a} × {n_levels_b})",
            n_values=len(data.values),
            n_levels=len(config.levels),
            n_levels_a=len(config.levels_a),
            n_levels_b=len(config.levels_b),
        )
