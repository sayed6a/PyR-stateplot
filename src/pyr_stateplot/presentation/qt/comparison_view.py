"""Two-group comparison run dialog (M5, ADR-020): the methods offered follow the design."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtWidgets import QComboBox, QFormLayout, QWidget

from pyr_stateplot.application.analysis_service import AnalysisPlan, AnalysisService
from pyr_stateplot.application.project_service import ProjectSession
from pyr_stateplot.domain.analysis import AnalysisMethod
from pyr_stateplot.domain.comparisons import (
    EFFECT_SIZE_DESCRIPTIONS,
    METHOD_DESCRIPTIONS,
    MissingOutcomePolicy,
    PairedInput,
)
from pyr_stateplot.presentation.qt.analysis_view import AnalysisDialog
from pyr_stateplot.presentation.texts import tr

INDEPENDENT_CHOICES = (
    (tr("Welch's t-test (recommended; unequal variances allowed)"), AnalysisMethod.WELCH_T),
    (tr("Student's t-test (assumes equal variances)"), AnalysisMethod.STUDENT_T),
    (tr("Mann–Whitney test (ranks; Hodges–Lehmann shift)"), AnalysisMethod.MANN_WHITNEY),
)
PAIRED_CHOICES = (
    (tr("Paired t-test (mean of the within-pair differences)"), AnalysisMethod.PAIRED_T),
    (
        tr("Wilcoxon signed-rank test (ranks of the differences)"),
        AnalysisMethod.WILCOXON_SIGNED_RANK,
    ),
)
POLICY_CHOICES = (
    (tr("Refuse to run if any pair is incomplete"), MissingOutcomePolicy.REFUSE),
    (
        tr("Leave out pairs without a value under both conditions (listed with the result)"),
        MissingOutcomePolicy.EXCLUDE_INCOMPLETE_PAIRS,
    ),
)


class ComparisonDialog(AnalysisDialog):
    TITLE = tr("Compare two groups")
    ALPHA_LABEL = tr("Alpha (confidence level 1 − alpha)")

    def __init__(
        self,
        service: AnalysisService,
        session: ProjectSession,
        experiment_id: str,
        dataset_version_id: str,
        *,
        paired: bool,
        parent: QWidget | None = None,
    ) -> None:
        self.paired = paired
        super().__init__(service, session, experiment_id, dataset_version_id, parent)

    def _add_choices(self, form: QFormLayout) -> None:
        self.method_choice = QComboBox()
        for label, method in PAIRED_CHOICES if self.paired else INDEPENDENT_CHOICES:
            self.method_choice.addItem(label, str(method))
        self.method_choice.currentIndexChanged.connect(self._test_changed)
        form.addRow(tr("Test"), self.method_choice)
        self.policy = QComboBox(self)
        for label, policy in POLICY_CHOICES:
            self.policy.addItem(label, str(policy))
        self.policy.currentIndexChanged.connect(lambda _i: self.refresh())
        if self.paired:
            form.addRow(tr("Incomplete pairs"), self.policy)
        else:
            self.policy.hide()

    def chosen_method(self) -> AnalysisMethod:
        return AnalysisMethod(self.method_choice.currentData())

    def chosen_policy(self) -> MissingOutcomePolicy:
        return MissingOutcomePolicy(self.policy.currentData())

    def _show_method(self) -> None:
        method = self.chosen_method()
        self.method.setText(
            tr(
                "{method}.<br>Effect size: {effect_size}.",
                method=METHOD_DESCRIPTIONS[method],
                effect_size=EFFECT_SIZE_DESCRIPTIONS[method],
            )
        )

    def _planner(self, alpha: float) -> Callable[[], AnalysisPlan]:
        method, policy = self.chosen_method(), self.chosen_policy()
        return lambda: self._service.plan_comparison(
            self._session, self._experiment_id, self._version_id, method=method, alpha=alpha,
            missing_outcome_policy=policy,
        )  # fmt: skip

    def _sample_text(self, plan: AnalysisPlan) -> str:
        data = plan.data
        if isinstance(data, PairedInput):
            text = tr("{n_pairs} complete pairs", n_pairs=len(data.pair_ids))
            if data.excluded_pairs:
                text += tr(
                    " ({n_excluded_pairs} incomplete pair(s) left out)",
                    n_excluded_pairs=len(data.excluded_pairs),
                )
            return text
        assert data is not None
        return tr("{n_values} experimental units in 2 groups", n_values=len(data.values))
