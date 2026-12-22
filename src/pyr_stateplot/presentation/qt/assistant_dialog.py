"""Experiment › Design Assistant…: questions in words that lead to a design (ADR-030).

The window asks what one unit is, whether a unit has several rows and what tells them apart,
and which columns hold the time and the group. The table is read on a worker thread to count
the rows of each unit; the advice comes from the domain rules. Open New Design hands the type
and columns to New Design, where the user reads the proposal and confirms it. Nothing is
stored here and the data are not changed.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from pyr_stateplot.application.experiment_service import ExperimentService
from pyr_stateplot.application.project_service import ProjectSession
from pyr_stateplot.domain.dataset import IDENTIFIER_ROLES, ColumnRole, DatasetVersionInfo
from pyr_stateplot.domain.design_assistant import (
    Advice,
    AssistantAnswers,
    RowsDiffer,
    TableProfile,
    advise,
)
from pyr_stateplot.presentation.qt import background
from pyr_stateplot.presentation.qt.design_view import DESIGN_CHOICES, choice_index
from pyr_stateplot.presentation.qt.plain_text import plain_label
from pyr_stateplot.presentation.texts import tr

NO_COLUMN = tr("— no such column")
ROW_CHOICES: list[tuple[str, RowsDiffer | None]] = [
    (tr("— choose"), None),
    (tr("The time or condition at which the unit was measured"), RowsDiffer.TIMES),
    (tr("Nothing: they are repeated readings of the same thing"), RowsDiffer.REPEATS),
    (tr("They are different measurements, one per row"), RowsDiffer.VARIABLES),
]
INTRO = tr(
    "A design counts units: the things that were treated or sampled independently, such as "
    "an animal, a plant, a culture or a patient. Answer in order; the advice below changes "
    "with each answer and with what the table holds."
)


class DesignAssistantDialog(QDialog):
    def __init__(
        self,
        service: ExperimentService,
        session: ProjectSession,
        version: DatasetVersionInfo,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(
            tr("Design assistant for {dataset_name}", dataset_name=version.dataset_name)
        )
        self.resize(720, 620)
        self._service = service
        self._session = session
        self._version = version
        self._profile: TableProfile | None = None
        self._profiled_unit: str | None = None
        self._generation = 0
        self._task: background.BackgroundTask | None = None
        self.advice = Advice()

        layout = QVBoxLayout(self)
        intro = plain_label(INTRO)
        intro.setWordWrap(True)
        layout.addWidget(intro)
        form = self._form = QFormLayout()
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapAllRows)  # questions above answers
        self.unit_column = self._column_box(IDENTIFIER_ROLES)
        self.rows_line = plain_label()
        self.rows_line.setWordWrap(True)
        self.rows = QComboBox()
        for label, value in ROW_CHOICES:
            self.rows.addItem(label, value)
        self.time_column = self._column_box(set())
        self.group_column = self._column_box({ColumnRole.GROUP, ColumnRole.FACTOR})
        self.second_column = self._column_box(set())
        self.pair_column = self._column_box(set())
        form.addRow(tr("Which column names each unit?"), self.unit_column)
        form.addRow("", self.rows_line)
        form.addRow(tr("What differs between the rows of one unit?"), self.rows)
        form.addRow(tr("Which column says the time or condition?"), self.time_column)
        form.addRow(tr("Which column says the group or treatment of each unit?"), self.group_column)
        form.addRow(tr("Is a second factor crossed with it? Which column?"), self.second_column)
        form.addRow(
            tr("Were units matched in pairs? Which column names the pair?"), self.pair_column
        )
        layout.addLayout(form)
        self.design_line = plain_label()
        self.design_line.setWordWrap(True)
        self.design_line.setAccessibleName(tr("Design"))
        font = self.design_line.font()
        font.setBold(True)
        self.design_line.setFont(font)
        layout.addWidget(self.design_line)
        self.advice_text = plain_label()
        self.advice_text.setWordWrap(True)
        self.advice_text.setAccessibleName(tr("Advice"))
        self.advice_text.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(self.advice_text, 1)
        buttons = QDialogButtonBox()
        self.open_button = QPushButton(tr("Open New Design"))
        self.open_button.clicked.connect(self.accept)
        close = QPushButton(tr("Close"))
        close.clicked.connect(self.reject)
        buttons.addButton(self.open_button, QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.addButton(close, QDialogButtonBox.ButtonRole.RejectRole)
        layout.addWidget(buttons)

        self.unit_column.currentIndexChanged.connect(self._unit_changed)
        for box in (
            self.rows,
            self.time_column,
            self.group_column,
            self.second_column,
            self.pair_column,
        ):
            box.currentIndexChanged.connect(self.update_advice)
        self._unit_changed()

    def _column_box(self, roles: set[ColumnRole] | frozenset[ColumnRole]) -> QComboBox:
        """The dataset's columns; preselects the first whose declared role matches."""
        box = QComboBox()
        box.addItem(NO_COLUMN, None)
        for column in self._version.columns:
            box.addItem(f"{column.name}  ({column.data_type})", column.column_id)
        matches = [i for i, c in enumerate(self._version.columns, start=1) if c.role in roles]
        if matches:
            box.setCurrentIndex(matches[0])
        return box

    @property
    def busy(self) -> bool:
        return self._task is not None

    def answers(self) -> AssistantAnswers:
        rows = self.rows.currentData()  # Qt keeps the enum's text, not the enum
        return AssistantAnswers(
            unit_column_id=self.unit_column.currentData(),
            rows=RowsDiffer(rows) if rows else None,
            time_column_id=self.time_column.currentData(),
            group_column_id=self.group_column.currentData(),
            second_column_id=self.second_column.currentData(),
            pair_column_id=self.pair_column.currentData(),
        )

    def _unit_changed(self, *_: object) -> None:
        self._generation += 1
        generation = self._generation
        self._profile = None
        unit = self.unit_column.currentData()
        self._profiled_unit = unit
        if unit is None:
            self.update_advice()
            return
        service, session = self._service, self._session
        version_id = self._version.dataset_version_id

        def work(_p: object, _c: object) -> TableProfile:
            return service.profile_for_assistant(session, version_id, unit)

        task = background.BackgroundTask(work)
        task.signals.succeeded.connect(lambda result: self._on_profile(generation, result))
        task.signals.failed.connect(lambda exc: self._on_failed(generation, exc))
        self._task = task
        self.update_advice()
        background.start(task)

    def _on_profile(self, generation: int, profile: TableProfile) -> None:
        if generation != self._generation:
            return
        self._task = None
        self._profile = profile
        self.update_advice()

    def _on_failed(self, generation: int, exc: BaseException) -> None:
        if generation != self._generation:
            return
        self._task = None
        self.design_line.setText(tr("The table could not be read."))
        self.advice_text.setText(str(exc))
        self.open_button.setEnabled(False)

    def _rows_text(self, profile: TableProfile | None) -> str:
        if self.unit_column.currentData() is None:
            return ""
        if profile is None:
            return tr("Reading the table…")
        if profile.most_rows_per_unit > 1:
            return tr(
                "{n_rows} rows, {n_units} units: {n_several} units have several rows "
                "(up to {n_most}).",
                n_rows=profile.rows,
                n_units=profile.units,
                n_several=profile.units_with_several_rows,
                n_most=profile.most_rows_per_unit,
            )
        return tr(
            "{n_rows} rows, {n_units} units: each unit has one row.",
            n_rows=profile.rows,
            n_units=profile.units,
        )

    def update_advice(self, *_: object) -> None:
        profile = self._profile
        answers = self.answers()
        several = profile is not None and profile.most_rows_per_unit > 1
        one = profile is not None and not several
        times = several and answers.rows is RowsDiffer.TIMES
        has_unit = answers.unit_column_id is not None
        self.rows_line.setText(self._rows_text(profile))
        self._form.setRowVisible(self.rows_line, has_unit)
        self._form.setRowVisible(self.rows, several)
        self._form.setRowVisible(self.time_column, times)
        self._form.setRowVisible(self.group_column, one or times)
        grouped = one and answers.group_column_id is not None
        self._form.setRowVisible(self.second_column, grouped)
        self._form.setRowVisible(self.pair_column, grouped)
        if not several:  # the hidden answers do not count
            answers = AssistantAnswers(
                answers.unit_column_id,
                group_column_id=answers.group_column_id,
                second_column_id=answers.second_column_id if grouped else None,
                pair_column_id=answers.pair_column_id if grouped else None,
            )
        elif not times:
            answers = AssistantAnswers(answers.unit_column_id, rows=answers.rows)
        self.advice = advise(answers, profile)
        self.design_line.setText(self._design_text(self.advice))
        self.advice_text.setText(self._advice_text(self.advice))
        self.open_button.setEnabled(self.advice.ready and not self.busy)

    @staticmethod
    def _design_text(advice: Advice) -> str:
        if advice.design_type is None:
            return advice.question or (tr("First, a step on the data") if advice.next_step else "")
        label = DESIGN_CHOICES[choice_index(advice.design_type, advice.pairing)][0]
        if advice.problems:
            return tr("{design}, but the data disagree:", design=label)
        return tr("Design: {design}", design=label)

    @staticmethod
    def _advice_text(advice: Advice) -> str:
        parts = [*advice.reasons]
        parts += [f"• {p}" for p in advice.problems]
        if advice.next_step:
            parts.append(advice.next_step)
        if advice.ready:
            parts.append(
                tr(
                    "Open New Design to see the units and levels it finds, read the "
                    "independence statement and create the design."
                )
            )
        return "\n\n".join(parts)
