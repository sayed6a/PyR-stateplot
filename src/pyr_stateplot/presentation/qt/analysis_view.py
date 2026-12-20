"""Analysis run dialog (off the GUI thread, cancellable) and result view.

The dialog plans one-way ANOVA; ``comparison_view.ComparisonDialog`` reuses it for the
two-group comparisons. The panel shows either kind of stored result.
"""

from __future__ import annotations

import html
from collections.abc import Callable

from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QLabel,
    QListWidget,
    QPlainTextEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from pyr_stateplot.application.analysis_service import AnalysisPlan, AnalysisService
from pyr_stateplot.application.project_service import ProjectSession
from pyr_stateplot.domain.analysis import (
    ALTERNATIVE_LABELS,
    DIAGNOSTICS_NOTE,
    DUNNETT_DESCRIPTION,
    GAMES_HOWELL_DESCRIPTION,
    MODEL_DESCRIPTION,
    POSTHOC_DESCRIPTION,
    WELCH_DESCRIPTION,
    Alternative,
    AnalysisIssue,
    AnalysisRun,
    ExecutionStatus,
    PostHocMethod,
    RuntimeCheck,
    VarianceModel,
)
from pyr_stateplot.domain.comparison_reporting import ResultTable
from pyr_stateplot.domain.project import Severity
from pyr_stateplot.domain.result_tables import result_tables
from pyr_stateplot.presentation.qt import background
from pyr_stateplot.presentation.qt.keyboard import read_only_text
from pyr_stateplot.presentation.qt.plain_text import plain, plain_label, rich_label
from pyr_stateplot.presentation.texts import tr

STATUS_TEXT = {
    ExecutionStatus.RUNNING: (tr("Running"), "#555555"),
    ExecutionStatus.COMPLETED: (tr("Completed"), "#1b7f3b"),
    ExecutionStatus.COMPLETED_WITH_WARNINGS: (tr("Completed with warnings"), "#9a6700"),
    ExecutionStatus.FAILED: (tr("Failed"), "#b00020"),
    ExecutionStatus.CANCELLED: (tr("Cancelled"), "#9a6700"),
    ExecutionStatus.TIMED_OUT: (tr("Timed out"), "#b00020"),
}


TEST_CHOICES = (
    (tr("Welch's F test with Games–Howell (recommended; unequal variances allowed)"),
     VarianceModel.WELCH, PostHocMethod.GAMES_HOWELL),
    (tr("Classical F test with Tukey HSD (assumes equal variances)"), VarianceModel.EQUAL,
     PostHocMethod.TUKEY_HSD),
    (tr("Classical F test with Dunnett: each group against the control (assumes equal "
     "variances)"), VarianceModel.EQUAL, PostHocMethod.DUNNETT),
)  # fmt: skip


def _item(text: str, tooltip: str | None = None) -> QTableWidgetItem:
    item = QTableWidgetItem(text)
    if tooltip:
        item.setToolTip(plain(tooltip))
    return item


def _table(headers: list[str], rows: list[list[tuple[str, str | None]]]) -> QTableWidget:
    table = QTableWidget(len(rows), len(headers))
    table.setHorizontalHeaderLabels(headers)
    table.setTabKeyNavigation(False)
    table.verticalHeader().setVisible(False)
    table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
    for r, row in enumerate(rows):
        for c, (text, tip) in enumerate(row):
            table.setItem(r, c, _item(text, tip))
    table.resizeColumnsToContents()
    table.resizeRowsToContents()
    table.horizontalHeader().setStretchLastSection(True)
    # Small result tables: show every row without reserving empty space. A long cell can make
    # the table scroll sideways; the height then grows by the scroll bar so no row is hidden.
    height = table.horizontalHeader().height() + table.verticalHeader().length()
    height += 2 * table.frameWidth() + 2
    bar = table.horizontalScrollBar()

    def fit(_minimum: int = 0, maximum: int = 0) -> None:
        table.setFixedHeight(height + (bar.sizeHint().height() if maximum > 0 else 0))

    bar.rangeChanged.connect(fit)
    fit(0, bar.maximum())
    return table


def describe_issue(issue: AnalysisIssue) -> str:
    prefix = tr("Error") if issue.severity is Severity.ERROR else tr("Warning")
    action = f" — {issue.user_action}" if issue.user_action else ""
    return f"{prefix}: {issue.message}{action}"


class AnalysisDialog(QDialog):
    TITLE = tr("One-way ANOVA")
    ALPHA_LABEL = tr("Alpha (family-wise)")
    OUTCOME_LABEL = "outcome"

    def __init__(
        self,
        service: AnalysisService,
        session: ProjectSession,
        experiment_id: str,
        dataset_version_id: str,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(self.TITLE)
        self.resize(760, 600)
        self._service = service
        self._session = session
        self._experiment_id = experiment_id
        self._version_id = dataset_version_id
        self._plan: AnalysisPlan | None = None
        self._runtime: RuntimeCheck | None = None
        self._plan_task: background.BackgroundTask | None = None
        self._run_task: background.BackgroundTask | None = None
        self._generation = 0
        self.result_run: AnalysisRun | None = None

        layout = QVBoxLayout(self)
        form = QFormLayout()
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        self.target = plain_label(tr("Reading the design…"))
        self.target.setWordWrap(True)
        self.alpha = QDoubleSpinBox()
        self.alpha.setDecimals(3)
        self.alpha.setRange(0.001, 0.5)
        self.alpha.setSingleStep(0.01)
        self.alpha.setValue(0.05)
        self.alpha.valueChanged.connect(lambda _v: self.refresh())
        self.runtime = plain_label(tr("Checking R…"))
        self.runtime.setWordWrap(True)
        self.method = QLabel()
        self.method.setWordWrap(True)
        form.addRow(tr("Analysis of"), self.target)
        self._add_choices(form)
        self._show_method()
        form.addRow(tr("Method"), self.method)
        form.addRow(self.ALPHA_LABEL, self.alpha)
        form.addRow(tr("Statistics engine"), self.runtime)
        layout.addLayout(form)
        self.issues = QListWidget()
        self.issues.setAccessibleName(tr("Notes on this analysis"))
        self.issues.setWordWrap(True)
        layout.addWidget(self.issues, 1)
        self.stage = plain_label()
        layout.addWidget(self.stage)
        buttons = QDialogButtonBox()
        self.run_button = QPushButton(tr("Run in R"))
        self.run_button.clicked.connect(self.start)
        self.cancel_button = QPushButton(tr("Close"))
        self.cancel_button.clicked.connect(self.reject)
        buttons.addButton(self.run_button, QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.addButton(self.cancel_button, QDialogButtonBox.ButtonRole.RejectRole)
        layout.addWidget(buttons)
        self._update_button()
        self.refresh()

    @property
    def busy(self) -> bool:
        return self._plan_task is not None or self._run_task is not None

    @property
    def plan(self) -> AnalysisPlan | None:
        return self._plan

    def _add_choices(self, form: QFormLayout) -> None:
        self.variance_model = QComboBox()
        for label, model, posthoc in TEST_CHOICES:
            self.variance_model.addItem(label, (str(model), str(posthoc)))
        self.variance_model.currentIndexChanged.connect(self._test_changed)
        form.addRow(tr("Test"), self.variance_model)
        # Dunnett only: the direction must be chosen before the data are seen (dunnett-1955).
        self.direction = QComboBox()
        for alternative in Alternative:
            self.direction.addItem(ALTERNATIVE_LABELS[alternative].capitalize(), str(alternative))
        self.direction.setToolTip(
            tr(
                "Choose one-sided only if a difference in the other direction would not matter "
                "and the direction was decided before the data were seen"
            )
        )
        self.direction.currentIndexChanged.connect(lambda _i: self.refresh())
        form.addRow(tr("Direction"), self.direction)
        form.setRowVisible(self.direction, False)
        self.variance_model.currentIndexChanged.connect(
            lambda _i: form.setRowVisible(
                self.direction, self.chosen_posthoc() is PostHocMethod.DUNNETT
            )
        )

    def _planner(self, alpha: float) -> Callable[[], AnalysisPlan]:
        """The planning call for the current choices (run on a worker thread)."""
        model, posthoc = self.chosen_model(), self.chosen_posthoc()
        alternative = self.chosen_alternative()
        return lambda: self._service.plan_one_way_anova(
            self._session, self._experiment_id, self._version_id, alpha=alpha,
            variance_model=model, posthoc=posthoc, alternative=alternative,
        )  # fmt: skip

    def _sample_text(self, plan: AnalysisPlan) -> str:
        assert plan.data is not None and plan.configuration is not None
        return tr(
            "{n_values} experimental units in {n_levels} groups",
            n_values=len(plan.data.values),
            n_levels=len(plan.configuration.levels),
        )

    def chosen_model(self) -> VarianceModel:
        return VarianceModel(self.variance_model.currentData()[0])

    def chosen_posthoc(self) -> PostHocMethod:
        return PostHocMethod(self.variance_model.currentData()[1])

    def chosen_alternative(self) -> Alternative:
        """Two-sided unless Dunnett is chosen with a one-sided direction."""
        if self.chosen_posthoc() is not PostHocMethod.DUNNETT:
            return Alternative.TWO_SIDED
        return Alternative(self.direction.currentData())

    def _show_method(self) -> None:
        if self.chosen_model() is VarianceModel.WELCH:
            self.method.setText(f"{WELCH_DESCRIPTION}.<br>{GAMES_HOWELL_DESCRIPTION}.")
        elif self.chosen_posthoc() is PostHocMethod.DUNNETT:
            self.method.setText(f"{MODEL_DESCRIPTION}.<br>{DUNNETT_DESCRIPTION}.")
        else:
            self.method.setText(f"{MODEL_DESCRIPTION}.<br>{POSTHOC_DESCRIPTION}.")

    def _test_changed(self, _index: int) -> None:
        self._show_method()
        self.refresh()

    def refresh(self) -> None:
        self._generation += 1
        generation = self._generation
        planner = self._planner(self.alpha.value())
        self._plan = None  # never run a plan made for the previous settings

        def work(_p: object, _c: object) -> tuple[RuntimeCheck, AnalysisPlan]:
            return self._service.runtime_check(), planner()

        task = background.BackgroundTask(work)
        task.signals.succeeded.connect(lambda result: self._on_plan(generation, result))
        task.signals.failed.connect(lambda exc: self._on_plan_failed(generation, exc))
        self._plan_task = task
        self._update_button()
        background.start(task)

    def _on_plan(self, generation: int, result: tuple[RuntimeCheck, AnalysisPlan]) -> None:
        if generation != self._generation:
            return
        self._plan_task = None
        self._runtime, self._plan = result
        plan = self._plan
        self.target.setText(
            f"{plan.experiment_name} · {plan.dataset_label} · {self.OUTCOME_LABEL} "
            f"{plan.outcome_name}"
            + (f" · {self._sample_text(plan)}" if plan.data and plan.configuration else "")
        )
        self.runtime.setText(self._runtime.message)
        self.issues.clear()
        for issue in plan.issues:
            self.issues.addItem(describe_issue(issue))
        if not self._runtime.ok:
            self.issues.addItem(tr("Error: {message}", message=self._runtime.message))
        if not plan.issues and self._runtime.ok:
            self.issues.addItem(tr("Ready: the design validation and the input checks passed."))
        self._update_button()

    def _on_plan_failed(self, generation: int, exc: BaseException) -> None:
        if generation != self._generation:
            return
        self._plan_task = None
        self._plan = None
        self.issues.clear()
        action = getattr(exc, "user_action", None)
        self.issues.addItem(tr("Error: {exc}", exc=exc) + (f" — {action}" if action else ""))
        self._update_button()

    def _update_button(self) -> None:
        self.run_button.setEnabled(
            self._plan is not None
            and self._plan.ready
            and self._runtime is not None
            and self._runtime.ok
            and not self.busy
        )
        self.cancel_button.setText(tr("Stop") if self._run_task is not None else tr("Close"))

    def start(self) -> None:
        if not self.run_button.isEnabled() or self._plan is None:
            return
        plan = self._plan
        task = background.BackgroundTask(
            lambda progress, cancel: self._service.run(
                self._session, plan, progress=progress, cancel=cancel
            )
        )
        task.signals.progress.connect(lambda label, _f: self.stage.setText(label))
        task.signals.succeeded.connect(self._on_run)
        task.signals.failed.connect(self._on_run_failed)
        self._run_task = task
        self.stage.setText(tr("Starting…"))
        self._update_button()
        background.start(task)

    def _on_run(self, run: AnalysisRun) -> None:
        self._run_task = None
        self.result_run = run
        self._update_button()
        self.accept()

    def _on_run_failed(self, exc: BaseException) -> None:
        self._run_task = None
        self.stage.setText(tr("The analysis could not start."))
        self.issues.clear()
        action = getattr(exc, "user_action", None)
        self.issues.addItem(tr("Error: {exc}", exc=exc) + (f" — {action}" if action else ""))
        self._update_button()

    def reject(self) -> None:
        if self._run_task is not None:
            self._run_task.cancel()
            self.stage.setText(tr("Stopping R…"))
            return
        super().reject()


class AnalysisPanel(QWidget):
    """Read-only view of one analysis revision."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._layout = QVBoxLayout(self)
        self.title = rich_label(tr("No analysis selected"))
        self.title.setWordWrap(True)
        self.status = rich_label()
        self.status.setWordWrap(True)
        self._layout.addWidget(self.title)
        self._layout.addWidget(self.status)
        self.body = QWidget()
        self._body_layout = QVBoxLayout(self.body)
        self._body_layout.setContentsMargins(0, 0, 0, 0)
        self._layout.addWidget(self.body, 1)
        self.tables: dict[str, QTableWidget] = {}
        self.manuscript: QPlainTextEdit | None = None

    def clear(self) -> None:
        self.title.setText(tr("No analysis selected"))
        self.status.setText("")
        self._reset_body()

    def _reset_body(self) -> None:
        while self._body_layout.count():
            widget = self._body_layout.takeAt(0).widget()
            if widget is not None:
                widget.deleteLater()
        self.tables = {}
        self.manuscript = None

    def _add(self, heading: str, widget: QWidget) -> None:
        label = rich_label(f"<b>{html.escape(heading)}</b>")
        self._body_layout.addWidget(label)
        self._body_layout.addWidget(widget)
        if not isinstance(widget, QLabel):
            widget.setAccessibleName(heading)

    def show_run(self, run: AnalysisRun, manuscript: str | None = None) -> None:
        self._reset_body()
        config = run.configuration
        execution = run.execution
        text, colour = STATUS_TEXT[execution.status]
        self.title.setText(
            tr(
                "<b>{run_name}</b> · revision {revision} · {created_at}",
                run_name=html.escape(run.name),
                revision=run.revision,
                created_at=html.escape(run.created_at),
            )
        )
        detail = ""
        if execution.message:
            detail = f" — {html.escape(execution.message)}"
        self.status.setText(
            tr(
                "<span style='color:{colour}'><b>{text}</b></span>{detail}<br>"
                "Scientific review: <b>not reviewed</b> (a completed run is not a reviewed result)"
                " · alpha {alpha:g}",
                colour=colour,
                text=text,
                detail=detail,
                alpha=config.alpha,
            )
            + (
                tr(" · levels {levels}", levels=html.escape(", ".join(config.levels)))
                if config.levels
                else ""
            )
        )
        if run.result is not None:
            self._show_tables(result_tables(run), run.result.warnings)
        self._show_footer(run, manuscript)

    def _show_tables(self, tables: list[ResultTable], warnings: tuple[str, ...]) -> None:
        for table in tables:
            widget = _table(list(table.headers), [list(row) for row in table.rows])
            self.tables[table.key] = widget
            if table.key == "diagnostics":
                note = QLabel(DIAGNOSTICS_NOTE)
                note.setWordWrap(True)
                self._add(tr("Diagnostics"), note)
                widget.setAccessibleName(table.title)
                self._body_layout.addWidget(widget)
            else:
                self._add(table.title, widget)
        if warnings:
            shown = QListWidget()
            shown.addItems(list(warnings))
            self._add(tr("Warnings from R"), shown)

    def _show_footer(self, run: AnalysisRun, manuscript: str | None) -> None:
        execution = run.execution
        if manuscript:
            self.manuscript = read_only_text()
            self.manuscript.setPlainText(manuscript)
            self.manuscript.setMinimumHeight(220)
            self._add(tr("Draft text for a manuscript"), self.manuscript)
            copy = QPushButton(tr("Copy text"))
            copy.clicked.connect(lambda: QGuiApplication.clipboard().setText(manuscript))
            self._body_layout.addWidget(copy)
        runtime = execution.runtime
        packages = ", ".join(f"{k} {v}" for k, v in sorted(runtime.get("packages", {}).items()))
        folder = (
            execution.artifacts[0].relative_path.rsplit("/", 1)[0] if execution.artifacts else "—"
        )
        provenance = rich_label(
            tr(
                "Engine: {version_string} "
                "({platform}); packages: {packages}<br>"
                "Executable: {executable}<br>"
                "Run files: {folder} ({n_artifacts} checksummed files)",
                version_string=html.escape(runtime.get("version_string") or execution.engine),
                platform=html.escape(runtime.get("platform", "")),
                packages=html.escape(packages),
                executable=html.escape(runtime.get("executable", "—")),
                folder=html.escape(folder),
                n_artifacts=len(execution.artifacts),
            )
        )
        provenance.setWordWrap(True)
        self._add(tr("Provenance"), provenance)
        self._body_layout.addStretch(1)
