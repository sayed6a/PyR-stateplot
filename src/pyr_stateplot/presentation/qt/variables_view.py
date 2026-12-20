"""Run dialogs for correlation and linear regression of measured variables (M5 slice 4,
ADR-023). The variables, the method and the handling of missing values are chosen before the
run; nothing is switched or dropped afterwards."""

from __future__ import annotations

from collections.abc import Callable, Sequence

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QComboBox, QFormLayout, QListWidget, QListWidgetItem, QWidget

from pyr_stateplot.application.analysis_service import AnalysisPlan, AnalysisService
from pyr_stateplot.application.project_service import ProjectSession
from pyr_stateplot.domain.analysis import AnalysisMethod
from pyr_stateplot.domain.correlation import ASSOCIATION_NOTE, METHOD_DESCRIPTIONS
from pyr_stateplot.domain.linear_regression import METHOD_DESCRIPTION, REGRESSION_NOTE
from pyr_stateplot.domain.measured_variables import MissingValuePolicy, VariablesInput
from pyr_stateplot.presentation.qt.analysis_view import AnalysisDialog
from pyr_stateplot.presentation.texts import tr

METHOD_CHOICES = (
    (tr("Pearson (linear association; t test and interval)"), AnalysisMethod.PEARSON),
    (tr("Spearman (monotonic association of ranks)"), AnalysisMethod.SPEARMAN),
)
POLICY_CHOICES = (
    (tr("Refuse to run if any unit lacks a value"), MissingValuePolicy.REFUSE),
    (
        tr("Leave out units without a value of every chosen variable (listed with the result)"),
        MissingValuePolicy.EXCLUDE_INCOMPLETE_UNITS,
    ),
)
Variables = Sequence[tuple[str, str]]  # (column id, name)


class VariablesDialog(AnalysisDialog):
    """What the two dialogs share: the design's variables and the missing-value choice."""

    OUTCOME_LABEL = "variables"

    def __init__(
        self,
        service: AnalysisService,
        session: ProjectSession,
        experiment_id: str,
        dataset_version_id: str,
        variables: Variables,
        parent: QWidget | None = None,
    ) -> None:
        self.variables = list(variables)
        super().__init__(service, session, experiment_id, dataset_version_id, parent)

    def _variable_box(self, index: int) -> QComboBox:
        box = QComboBox()
        for column_id, name in self.variables:
            box.addItem(name, column_id)
        box.setCurrentIndex(min(index, len(self.variables) - 1))
        return box

    def _add_policy(self, form: QFormLayout) -> None:
        self.policy = QComboBox()
        for label, policy in POLICY_CHOICES:
            self.policy.addItem(label, str(policy))
        self.policy.currentIndexChanged.connect(lambda _i: self.refresh())
        form.addRow(tr("Missing values"), self.policy)

    def chosen_policy(self) -> MissingValuePolicy:
        return MissingValuePolicy(self.policy.currentData())

    def _sample_text(self, plan: AnalysisPlan) -> str:
        assert isinstance(plan.data, VariablesInput)
        text = tr("{n_units} experimental units", n_units=len(plan.data.unit_ids))
        if plan.data.excluded_units:
            text += tr(
                " ({n_excluded_units} incomplete unit(s) left out)",
                n_excluded_units=len(plan.data.excluded_units),
            )
        return text


class CorrelationDialog(VariablesDialog):
    TITLE = tr("Correlation")
    ALPHA_LABEL = tr("Alpha (Pearson's interval is at 1 − alpha)")

    def _add_choices(self, form: QFormLayout) -> None:
        self.x_variable = self._variable_box(0)
        self.y_variable = self._variable_box(1)
        self.method_choice = QComboBox()
        for label, method in METHOD_CHOICES:
            self.method_choice.addItem(label, str(method))
        for box in (self.x_variable, self.y_variable):
            box.currentIndexChanged.connect(lambda _i: self.refresh())
        self.method_choice.currentIndexChanged.connect(self._test_changed)
        form.addRow(tr("First variable"), self.x_variable)
        form.addRow(tr("Second variable"), self.y_variable)
        form.addRow(tr("Coefficient"), self.method_choice)
        self._add_policy(form)

    def chosen_method(self) -> AnalysisMethod:
        return AnalysisMethod(self.method_choice.currentData())

    def _show_method(self) -> None:
        self.method.setText(f"{METHOD_DESCRIPTIONS[self.chosen_method()]}.<br>{ASSOCIATION_NOTE}.")

    def _planner(self, alpha: float) -> Callable[[], AnalysisPlan]:
        method, policy = self.chosen_method(), self.chosen_policy()
        x, y = self.x_variable.currentData(), self.y_variable.currentData()
        return lambda: self._service.plan_correlation(
            self._session, self._experiment_id, self._version_id, x, y, method=method,
            alpha=alpha, missing_value_policy=policy,
        )  # fmt: skip


class RegressionDialog(VariablesDialog):
    TITLE = tr("Linear regression")
    ALPHA_LABEL = tr("Alpha (confidence level 1 − alpha)")
    OUTCOME_LABEL = tr("regression of")

    def _add_choices(self, form: QFormLayout) -> None:
        self.response = self._variable_box(0)
        self.predictors = QListWidget()
        self.predictors.setMaximumHeight(130)
        self.predictors.setAccessibleName(tr("Predictors"))
        for column_id, name in self.variables:
            item = QListWidgetItem(name)
            item.setData(Qt.ItemDataRole.UserRole, column_id)
            item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Unchecked)
            self.predictors.addItem(item)
        if len(self.variables) == 2:  # the only possible predictor
            self.predictors.item(1).setCheckState(Qt.CheckState.Checked)
        self._hide_response()
        self.response.currentIndexChanged.connect(self._response_changed)
        self.predictors.itemChanged.connect(lambda _item: self.refresh())
        form.addRow(tr("Response"), self.response)
        form.addRow(tr("Predictors (all entered together)"), self.predictors)
        self._add_policy(form)

    def _hide_response(self) -> None:
        """The response cannot be a predictor: its row is unticked and hidden."""
        self.predictors.blockSignals(True)
        for i in range(self.predictors.count()):
            item = self.predictors.item(i)
            is_response = item.data(Qt.ItemDataRole.UserRole) == self.response.currentData()
            if is_response:
                item.setCheckState(Qt.CheckState.Unchecked)
            item.setHidden(is_response)
        self.predictors.blockSignals(False)

    def _response_changed(self, _index: int) -> None:
        self._hide_response()
        self.refresh()

    def set_predictors(self, names: Sequence[str]) -> None:
        """Tick exactly these variables (one refresh)."""
        self.predictors.blockSignals(True)
        for i in range(self.predictors.count()):
            item = self.predictors.item(i)
            ticked = item.text() in names and not item.isHidden()
            item.setCheckState(Qt.CheckState.Checked if ticked else Qt.CheckState.Unchecked)
        self.predictors.blockSignals(False)
        self.refresh()

    def chosen_predictors(self) -> list[str]:
        items = [self.predictors.item(i) for i in range(self.predictors.count())]
        return [
            item.data(Qt.ItemDataRole.UserRole)
            for item in items
            if item.checkState() is Qt.CheckState.Checked
        ]

    def _show_method(self) -> None:
        self.method.setText(f"{METHOD_DESCRIPTION}.<br>{REGRESSION_NOTE}.")

    def _planner(self, alpha: float) -> Callable[[], AnalysisPlan]:
        response, predictors = self.response.currentData(), self.chosen_predictors()
        policy = self.chosen_policy()
        return lambda: self._service.plan_linear_regression(
            self._session, self._experiment_id, self._version_id, response, predictors,
            alpha=alpha, missing_value_policy=policy,
        )  # fmt: skip
