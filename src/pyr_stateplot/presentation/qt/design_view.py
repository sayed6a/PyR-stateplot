"""Experimental design: create a design from a dataset's identifier columns, and inspect it.

The dialog proposes units from the distinct values of the column chosen as the
experimental-unit identifier (never from the row count) and assignments from the
factor columns, for independent groups, paired designs (the same unit under both
conditions, or matched units) and two crossed factors (ADR-008, ADR-019). A
measured-variables design has no factor columns: the variables are ticked instead
(ADR-023). The user must confirm independence before the design is stored. The panel shows
units by level, pair or combination, the dataset mapping and the stored validation result.
"""

from __future__ import annotations

import html
from collections.abc import Sequence

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from pyr_stateplot.application.experiment_service import ExperimentService
from pyr_stateplot.application.project_service import ProjectSession
from pyr_stateplot.domain.dataset import (
    IDENTIFIER_ROLES,
    NUMERIC_TYPES,
    ColumnRole,
    DatasetVersionInfo,
)
from pyr_stateplot.domain.errors import InvalidDesignError
from pyr_stateplot.domain.experiment import (
    MIN_MEASURED_VARIABLES,
    PAIRING_LABELS,
    DatasetMapping,
    DesignIssue,
    DesignProposal,
    DesignType,
    ExperimentDesign,
    ExperimentInfo,
    Factor,
    MappingInfo,
    PairingKind,
    StoredValidation,
    ValidationStatus,
    cell_label,
)
from pyr_stateplot.domain.project import Severity
from pyr_stateplot.presentation.qt import background
from pyr_stateplot.presentation.qt.plain_text import plain_label, rich_label
from pyr_stateplot.presentation.texts import tr

NONE_LABEL = "—"
INDEPENDENCE_TEXT = tr(
    "Each unit was assigned to one group independently of the others and measured once "
    "(independent experimental units, not repeated or technical measurements)"
)
# (label, design type, pairing, independence statement)
DESIGN_CHOICES: list[tuple[str, DesignType, PairingKind | None, str]] = [
    (tr("Independent groups"), DesignType.INDEPENDENT_GROUPS, None, INDEPENDENCE_TEXT),
    (
        tr("Paired: each unit measured under both conditions"),
        DesignType.PAIRED,
        PairingKind.SAME_UNIT,
        tr(
            "Each unit was measured once under each of the two conditions, and the units are "
            "independent of one another (no unit is a repeated or technical measurement of "
            "another)"
        ),
    ),
    (
        tr("Paired: matched units, one per condition"),
        DesignType.PAIRED,
        PairingKind.MATCHED_UNITS,
        tr(
            "Each pair is two different units matched before assignment, one under each "
            "condition, each measured once, and the pairs are independent of one another"
        ),
    ),
    (
        tr("Two crossed factors"),
        DesignType.TWO_FACTOR,
        None,
        tr(
            "Each unit received one combination of levels independently of the others and was "
            "measured once (independent experimental units, not repeated or technical "
            "measurements)"
        ),
    ),
    (
        tr("Measured variables (for correlation and regression)"),
        DesignType.MEASURED_VARIABLES,
        None,
        tr(
            "Each unit was measured once on each variable, and the units are independent of one "
            "another (no unit is a repeated or technical measurement of another)"
        ),
    ),
    (
        tr("Repeated measures: each unit measured at several times or conditions"),
        DesignType.REPEATED_MEASURES,
        None,
        tr(
            "Each unit was measured once at each time or condition, received at most one "
            "treatment, and the units are independent of one another (technical repeats are "
            "already summarised per unit)"
        ),
    ),
]
FACTOR_LABELS = {
    DesignType.INDEPENDENT_GROUPS: tr("Group column"),
    DesignType.PAIRED: tr("Condition column"),
    DesignType.TWO_FACTOR: tr("First factor column"),
    DesignType.MEASURED_VARIABLES: tr("Group column"),  # hidden: this design has no groups
    DesignType.REPEATED_MEASURES: tr("Time or condition column"),
}
SECOND_LABELS = {
    DesignType.TWO_FACTOR: (
        tr("Second factor column"),
        tr("Expected levels (second)"),
        tr("Reference level (second)"),
    ),
    DesignType.REPEATED_MEASURES: (
        tr("Treatment column (optional)"),
        tr("Treatment levels"),
        tr("Reference treatment"),
    ),
}
VARIABLE_ROLES = frozenset({ColumnRole.OUTCOME, ColumnRole.PREDICTOR, ColumnRole.COVARIATE})
STATUS_TEXT = {
    ValidationStatus.VALID: (tr("Design and data agree"), "#1b7f3b"),
    ValidationStatus.VALID_WITH_WARNINGS: (tr("Valid, with warnings to review"), "#9a6700"),
    ValidationStatus.INVALID: (tr("Not valid: the data do not match the design"), "#b00020"),
}


def choice_index(kind: DesignType, pairing: PairingKind | None) -> int:
    """The position in DESIGN_CHOICES of a design type and pairing."""
    return next(i for i, (_l, k, p, _s) in enumerate(DESIGN_CHOICES) if k is kind and p is pairing)


def describe(issue: DesignIssue) -> str:
    prefix = tr("Error") if issue.severity is Severity.ERROR else tr("Warning")
    action = f" — {issue.user_action}" if issue.user_action else ""
    return f"{prefix}: {issue.message}{action}"


def parse_levels(text: str) -> list[str]:
    return [t.strip() for t in text.split(",") if t.strip()]


def proposal_summary(design: ExperimentDesign, rows: int) -> str:
    """What the proposal found, stating the independent units (never the row count)."""
    text = tr(
        "{n_units} experimental units identified by distinct values of the "
        "unit-ID column ({rows} data rows)",
        n_units=len(design.units),
        rows=rows,
    )
    if not design.factors:
        return tr("{text}, each measured once on the ticked variables", text=text)
    factor = design.factors[0]
    if design.design_type is DesignType.TWO_FACTOR and len(design.factors) == 2:
        a, b = design.factors
        cells = design.cell_counts()
        return tr(
            "{text}, in {n_levels_a} × {n_levels_b} combinations of {a_name} and {b_name}: ",
            text=text,
            n_levels_a=len(a.levels),
            n_levels_b=len(b.levels),
            a_name=a.name,
            b_name=b.name,
        ) + ", ".join(
            f"{cell_label(a.name, la, b.name, lb)} {n}"
            for la, row in cells.items()
            for lb, n in row.items()
        )
    if design.design_type is DesignType.REPEATED_MEASURES:
        times = tr(
            "{text}, each measured at {n_levels} values of {time_name} ({levels}). "
            "Independent units: {independent_units}; the measurements of a unit are never "
            "counted as separate units",
            text=text,
            n_levels=len(factor.levels),
            time_name=factor.name,
            levels=", ".join(factor.levels),
            independent_units=design.independent_units,
        )
        if len(design.factors) < 2:
            return times
        treatment = design.factors[1]
        counts = design.level_counts()[treatment.name]
        return (
            times
            + tr("; {name}: ", name=treatment.name)
            + ", ".join(f"{level} {n}" for level, n in counts.items())
        )
    if design.pairing is PairingKind.SAME_UNIT:
        return tr(
            "{text}, each measured under both conditions ({levels}). "
            "Independent units: {independent_units}; the two measurements of a unit "
            "are a pair, never two units",
            text=text,
            levels=", ".join(factor.levels),
            independent_units=design.independent_units,
        )
    if design.pairing is PairingKind.MATCHED_UNITS:
        return tr(
            "{text}, in {independent_units} pairs ({levels}). "
            "Independent units: {independent_units} pairs; the two units of a pair "
            "are not independent",
            text=text,
            independent_units=design.independent_units,
            levels=", ".join(factor.levels),
        )
    counts = design.level_counts()[factor.name]
    return tr("{text}, in {n_levels} groups: ", text=text, n_levels=len(factor.levels)) + ", ".join(
        f"{level} {n}" for level, n in counts.items()
    )


class DesignDialog(QDialog):
    def __init__(
        self,
        service: ExperimentService,
        session: ProjectSession,
        version: DatasetVersionInfo,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("New design from {dataset_name}", dataset_name=version.dataset_name))
        self.resize(780, 700)
        self._service = service
        self._session = session
        self._version = version
        self._proposal: DesignProposal | None = None
        self._generation = 0
        self._task: background.BackgroundTask | None = None
        self._edited: set[QLineEdit] = set()
        self.result_experiment: ExperimentInfo | None = None

        layout = QVBoxLayout(self)
        form = self._form = QFormLayout()
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        self.name = QLineEdit(tr("{dataset_name} experiment", dataset_name=version.dataset_name))
        self.design_type = QComboBox()
        for index, (label, *_rest) in enumerate(DESIGN_CHOICES):
            self.design_type.addItem(label, index)
        groups = {ColumnRole.GROUP, ColumnRole.FACTOR}
        self.unit_column = self._column_box(IDENTIFIER_ROLES)
        self.group_column = self._column_box(groups)
        self.second_column = self._column_box(groups, skip=1)
        self.pair_column = self._column_box(set())
        self.outcome_column = self._column_box({ColumnRole.OUTCOME})
        self.variables = self._variable_list()
        self.unit_type = QLineEdit("experimental unit")
        self.replicate_role = QLineEdit("independent experimental unit")
        self.levels = QLineEdit()
        self.levels.setPlaceholderText(tr("expected levels, comma-separated"))
        self.reference = QComboBox()
        self.levels_b = QLineEdit()
        self.levels_b.setPlaceholderText(
            tr("expected levels of the second factor, comma-separated")
        )
        self.reference_b = QComboBox()
        self.independent = QCheckBox(INDEPENDENCE_TEXT)
        self.independent.setStyleSheet("QCheckBox { spacing: 8px; }")
        form.addRow(tr("Experiment name"), self.name)
        form.addRow(tr("Design"), self.design_type)
        form.addRow(tr("Experimental-unit ID column"), self.unit_column)
        form.addRow(tr("Pair ID column"), self.pair_column)
        form.addRow(FACTOR_LABELS[DesignType.INDEPENDENT_GROUPS], self.group_column)
        form.addRow(tr("Expected levels"), self.levels)
        form.addRow(tr("Reference level"), self.reference)
        form.addRow(tr("Second factor column"), self.second_column)
        form.addRow(tr("Expected levels (second)"), self.levels_b)
        form.addRow(tr("Reference level (second)"), self.reference_b)
        form.addRow(tr("Outcome column"), self.outcome_column)
        form.addRow(tr("Variables (one or more)"), self.variables)
        form.addRow(tr("Unit type (your term)"), self.unit_type)
        form.addRow(tr("Replicate role"), self.replicate_role)
        layout.addLayout(form)
        layout.addWidget(self.independent)
        self.summary = plain_label(tr("Choose the identifier and group columns."))
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)
        self.issues = QListWidget()
        self.issues.setAccessibleName(tr("Findings"))
        self.issues.setWordWrap(True)
        layout.addWidget(self.issues, 1)
        buttons = QDialogButtonBox()
        self.create_button = QPushButton(tr("Create design"))
        self.create_button.clicked.connect(self.create)
        cancel = QPushButton(tr("Cancel"))
        cancel.clicked.connect(self.reject)
        buttons.addButton(self.create_button, QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.addButton(cancel, QDialogButtonBox.ButtonRole.RejectRole)
        layout.addWidget(buttons)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(250)
        self._timer.timeout.connect(self.refresh)
        for box in (self.unit_column, self.group_column, self.second_column, self.pair_column):
            box.currentIndexChanged.connect(self._schedule)
        self.design_type.currentIndexChanged.connect(self._type_changed)
        for field in (self.levels, self.levels_b):
            field.textEdited.connect(lambda _t, f=field: self._levels_edited(f))
        for signal in (
            self.outcome_column.currentIndexChanged,
            self.independent.toggled,
            self.name.textChanged,
            self.variables.itemChanged,
        ):
            signal.connect(self._update_button)
        self._show_type_rows()
        self.refresh()

    def _column_box(
        self, roles: set[ColumnRole] | frozenset[ColumnRole], skip: int = 0
    ) -> QComboBox:
        """Columns of the dataset; preselects the (skip+1)-th column whose declared role
        matches, and nothing if none does."""
        box = QComboBox()
        box.addItem(NONE_LABEL, None)
        for column in self._version.columns:
            box.addItem(f"{column.name}  ({column.data_type})", column.column_id)
        matches = [i for i, c in enumerate(self._version.columns, start=1) if c.role in roles]
        if len(matches) > skip:
            box.setCurrentIndex(matches[skip])
        return box

    def _variable_list(self) -> QListWidget:
        """The dataset's numeric columns; those declared as measurements start ticked."""
        shown = QListWidget()
        shown.setMaximumHeight(130)
        shown.setAccessibleName(tr("Variables"))
        for column in self._version.columns:
            if column.data_type not in NUMERIC_TYPES:
                continue
            item = QListWidgetItem(f"{column.name}  ({column.data_type})")
            item.setData(Qt.ItemDataRole.UserRole, column.column_id)
            item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsUserCheckable)
            ticked = column.role in VARIABLE_ROLES
            item.setCheckState(Qt.CheckState.Checked if ticked else Qt.CheckState.Unchecked)
            shown.addItem(item)
        return shown

    def preset(
        self,
        kind: DesignType,
        pairing: PairingKind | None,
        unit_column_id: str,
        factor_column_ids: Sequence[str] = (),
        pair_column_id: str | None = None,
    ) -> None:
        """Fill in the type and columns the design assistant chose. The independence box
        stays unticked: the user still reads and confirms the statement here."""
        self.design_type.setCurrentIndex(choice_index(kind, pairing))
        factors = [*factor_column_ids, None, None]
        for box, column_id in (
            (self.unit_column, unit_column_id),
            (self.group_column, factors[0]),
            (self.second_column, factors[1]),
            (self.pair_column, pair_column_id),
        ):
            box.setCurrentIndex(max(box.findData(column_id), 0))
        self._timer.stop()
        self.refresh()

    def chosen_variables(self) -> tuple[str, ...]:
        """Ticked columns in dataset order."""
        items = [self.variables.item(i) for i in range(self.variables.count())]
        return tuple(
            item.data(Qt.ItemDataRole.UserRole)
            for item in items
            if item.checkState() is Qt.CheckState.Checked
        )

    @property
    def measured(self) -> bool:
        return self.choice[1] is DesignType.MEASURED_VARIABLES

    @property
    def choice(self) -> tuple[str, DesignType, PairingKind | None, str]:
        return DESIGN_CHOICES[self.design_type.currentIndex()]

    @property
    def repeated(self) -> bool:
        return self.choice[1] is DesignType.REPEATED_MEASURES

    def _show_type_rows(self) -> None:
        _, kind, pairing, statement = self.choice
        two = kind in SECOND_LABELS
        for widget in (self.second_column, self.levels_b, self.reference_b):
            self._form.setRowVisible(widget, two)
        if two:
            fields = (self.second_column, self.levels_b, self.reference_b)
            for widget, text in zip(fields, SECOND_LABELS[kind], strict=True):
                second = self._form.labelForField(widget)
                if isinstance(second, QLabel):
                    second.setText(text)
        self._form.setRowVisible(self.pair_column, pairing is PairingKind.MATCHED_UNITS)
        for widget in (self.group_column, self.levels, self.reference, self.outcome_column):
            self._form.setRowVisible(widget, not self.measured)
        self._form.setRowVisible(self.variables, self.measured)
        self._form.setRowVisible(self.reference, not self.measured and not self.repeated)
        self.levels.setReadOnly(self.repeated)  # the times come from the data, in order
        label = self._form.labelForField(self.group_column)
        if isinstance(label, QLabel):
            label.setText(FACTOR_LABELS[kind])
        self.independent.setText(statement)
        self.independent.setChecked(False)  # each design states a different independence

    def _type_changed(self, *_: object) -> None:
        self._show_type_rows()
        self._schedule()

    def _levels_edited(self, field: QLineEdit) -> None:
        self._edited.add(field)
        self._schedule()

    def _schedule(self, *_: object) -> None:
        self._timer.start()

    @property
    def busy(self) -> bool:
        return self._task is not None

    @property
    def proposal(self) -> DesignProposal | None:
        return self._proposal

    def _expected(self, field: QLineEdit) -> list[str] | None:
        return parse_levels(field.text()) if field in self._edited else None

    def _columns_problem(self) -> str | None:
        _, kind, pairing, _ = self.choice
        if self.measured:
            return None if self.unit_column.currentData() else tr("Choose the column of unit IDs.")
        columns = [self.unit_column.currentData(), self.group_column.currentData()]
        what = tr("unit IDs and groups")
        if kind is DesignType.TWO_FACTOR:
            columns.append(self.second_column.currentData())
            what = tr("unit IDs and the two factors")
        if kind is DesignType.REPEATED_MEASURES:
            what = tr("unit IDs and times or conditions")
            if self.second_column.currentData() is not None:
                columns.append(self.second_column.currentData())
                what = tr("unit IDs, times or conditions, and treatments")
        if pairing is PairingKind.MATCHED_UNITS:
            columns.append(self.pair_column.currentData())
            what = tr("unit IDs, pair IDs and conditions")
        if None in columns or len(set(columns)) != len(columns):
            return tr(
                "Choose {n_columns} different columns for {what}.",
                n_columns=len(columns),
                what=what,
            )
        return None

    def refresh(self) -> None:
        self._generation += 1
        generation = self._generation
        problem = self._columns_problem()
        if problem:
            self._proposal = None
            self.summary.setText(problem)
            self.issues.clear()
            self._update_button()
            return
        _, kind, pairing, _ = self.choice
        version_id = self._version.dataset_version_id
        unit, group = self.unit_column.currentData(), self.group_column.currentData()
        name = self.name.text().strip() or tr("Experiment")
        service, session = self._service, self._session
        if kind is DesignType.TWO_FACTOR:
            second = self.second_column.currentData()
            expected = (self._expected(self.levels), self._expected(self.levels_b))

            def work(_p: object, _c: object) -> DesignProposal:
                return service.propose_two_factor_design(
                    session, version_id, unit, (group, second), name=name, expected_levels=expected
                )
        elif kind is DesignType.PAIRED:
            pair = self.pair_column.currentData() if pairing is PairingKind.MATCHED_UNITS else None
            levels = self._expected(self.levels)

            def work(_p: object, _c: object) -> DesignProposal:
                return service.propose_paired_design(
                    session,
                    version_id,
                    unit,
                    group,
                    name=name,
                    pair_column_id=pair,
                    expected_levels=levels,
                )
        elif kind is DesignType.REPEATED_MEASURES:
            treatment = self.second_column.currentData()
            treatment_levels = self._expected(self.levels_b)

            def work(_p: object, _c: object) -> DesignProposal:
                return service.propose_repeated_measures_design(
                    session,
                    version_id,
                    unit,
                    group,
                    name=name,
                    treatment_column_id=treatment,
                    expected_levels=treatment_levels,
                )
        elif kind is DesignType.MEASURED_VARIABLES:

            def work(_p: object, _c: object) -> DesignProposal:
                return service.propose_measured_variables_design(
                    session, version_id, unit, name=name
                )
        else:
            levels = self._expected(self.levels)

            def work(_p: object, _c: object) -> DesignProposal:
                return service.propose_design(
                    session, version_id, unit, group, name=name, expected_levels=levels
                )

        task = background.BackgroundTask(work)
        task.signals.succeeded.connect(lambda result: self._on_proposal(generation, result))
        task.signals.failed.connect(lambda exc: self._on_failed(generation, exc))
        self._task = task
        self.summary.setText(tr("Reading the identifier columns…"))
        self._update_button()
        background.start(task)

    @staticmethod
    def _fill_levels(field: QLineEdit, box: QComboBox, levels: Sequence[str], edited: bool) -> None:
        if not edited:
            field.setText(", ".join(levels))
        current = box.currentText()
        box.clear()
        box.addItem(NONE_LABEL, None)
        for level in levels:
            box.addItem(level, level)
        if current in levels:
            box.setCurrentText(current)

    def _on_proposal(self, generation: int, proposal: DesignProposal) -> None:
        if generation != self._generation:
            return
        self._task = None
        self._proposal = proposal
        factors = proposal.design.factors
        pairs = [(self.levels, self.reference), (self.levels_b, self.reference_b)]
        for factor, (field, box) in zip(factors, pairs, strict=False):
            self._fill_levels(field, box, factor.levels, field in self._edited)
        self.summary.setText(proposal_summary(proposal.design, proposal.row_count))
        self.issues.clear()
        for issue in proposal.issues:
            self.issues.addItem(describe(issue))
        if not proposal.issues:
            self.issues.addItem(tr("No problems found."))
        self._update_button()

    def _on_failed(self, generation: int, exc: BaseException) -> None:
        if generation != self._generation:
            return
        self._task = None
        self._proposal = None
        self.issues.clear()
        self.issues.addItem(tr("Error: {exc}", exc=exc))
        self._update_button()

    def _measurements_chosen(self) -> bool:
        if not self.measured:
            return self.outcome_column.currentData() is not None
        chosen = self.chosen_variables()
        return (
            len(chosen) >= MIN_MEASURED_VARIABLES and self.unit_column.currentData() not in chosen
        )

    def _update_button(self, *_: object) -> None:
        self.create_button.setEnabled(
            self._proposal is not None
            and not self._proposal.has_errors
            and not self.busy
            and self.independent.isChecked()
            and self._measurements_chosen()
            and bool(self.name.text().strip())
        )

    def design_and_mapping(self) -> tuple[ExperimentDesign, DatasetMapping]:
        assert self._proposal is not None
        proposed = self._proposal.design
        first = None if self.repeated else self.reference.currentData()  # times have none
        references = (first, self.reference_b.currentData())
        factors = tuple(
            Factor(f.name, f.levels, reference, f.kind)
            for f, reference in zip(proposed.factors, references, strict=False)
        )
        design = ExperimentDesign(
            name=self.name.text().strip(),
            design_type=proposed.design_type,
            factors=factors,
            units=proposed.units,
            unit_type=self.unit_type.text().strip() or "experimental unit",
            replicate_role=self.replicate_role.text().strip() or "independent experimental unit",
            independence_confirmed=self.independent.isChecked(),
            pairing=proposed.pairing,
        )
        columns = (self.group_column.currentData(), self.second_column.currentData())
        matched = proposed.pairing is PairingKind.MATCHED_UNITS
        outcomes = (
            self.chosen_variables() if self.measured else (self.outcome_column.currentData(),)
        )
        mapping = DatasetMapping(
            self._version.dataset_version_id,
            self.unit_column.currentData(),
            tuple((f.name, c) for f, c in zip(factors, columns, strict=False)),
            outcomes,
            self.pair_column.currentData() if matched else None,
        )
        return design, mapping

    def create(self) -> None:
        if not self.create_button.isEnabled():
            return
        design, mapping = self.design_and_mapping()
        task = background.BackgroundTask(
            lambda _p, _c: self._service.create_experiment(self._session, design, mapping)
        )
        task.signals.succeeded.connect(self._on_created)
        task.signals.failed.connect(self._on_create_failed)
        self._task = task
        self._update_button()
        background.start(task)

    def _on_created(self, info: ExperimentInfo) -> None:
        self._task = None
        self.result_experiment = info
        self.accept()

    def _on_create_failed(self, exc: BaseException) -> None:
        self._task = None
        self.issues.clear()
        issues = exc.issues if isinstance(exc, InvalidDesignError) else []
        for issue in issues:
            self.issues.addItem(describe(issue))
        if not issues:
            action = getattr(exc, "user_action", None)
            self.issues.addItem(tr("Error: {exc}", exc=exc) + (f" — {action}" if action else ""))
        self._update_button()


def experiment_line(design: ExperimentDesign) -> str:
    """Short description for the experiment list, counting independent units."""
    units = f"{len(design.units)} {design.unit_type}s"
    if design.design_type is DesignType.TWO_FACTOR:
        sizes = " × ".join(str(len(f.levels)) for f in design.factors)
        return tr("{units} · {sizes} combinations", units=units, sizes=sizes)
    if design.pairing is PairingKind.MATCHED_UNITS:
        return tr(
            "{independent_units} pairs of {unit_type}s · paired",
            independent_units=design.independent_units,
            unit_type=design.unit_type,
        )
    if design.pairing is PairingKind.SAME_UNIT:
        return tr("{units} · paired, measured under both conditions", units=units)
    if design.design_type is DesignType.MEASURED_VARIABLES:
        return tr("{units} · measured variables", units=units)
    if design.design_type is DesignType.REPEATED_MEASURES:
        line = tr(
            "{units} · repeated measures at {n_levels} {time_name} values",
            units=units,
            n_levels=len(design.factors[0].levels),
            time_name=design.factors[0].name,
        )
        if len(design.factors) == 2:
            line += tr(" · {n_groups} treatments", n_groups=len(design.factors[1].levels))
        return line
    groups = " × ".join(str(len(f.levels)) for f in design.factors) or "no"
    return tr("{units} · {groups} groups", units=units, groups=groups)


def design_title(design: ExperimentDesign) -> str:
    """One line naming the design, its independent units and its factors."""
    units = f"{len(design.units)} {html.escape(design.unit_type)}(s)"
    role = f"({html.escape(design.replicate_role)})"
    name = f"<b>{html.escape(design.name)}</b>"
    if not design.factors:
        return tr("{name} · measured variables · {units} {role}", name=name, units=units, role=role)
    factor = design.factors[0]
    reference = (
        tr(" · reference {reference_level}", reference_level=html.escape(factor.reference_level))
        if factor.reference_level
        else ""
    )
    if design.design_type is DesignType.TWO_FACTOR and len(design.factors) == 2:
        a, b = design.factors
        return tr(
            "{name} · two crossed factors · {units} {role} in {n_levels_a} × "
            "{n_levels_b} combinations of {a_name} and {b_name}",
            name=name,
            units=units,
            role=role,
            n_levels_a=len(a.levels),
            n_levels_b=len(b.levels),
            a_name=html.escape(a.name),
            b_name=html.escape(b.name),
        )
    if design.design_type is DesignType.REPEATED_MEASURES:
        title = tr(
            "{name} · repeated measures · {units} {role}, each measured at {time_name}: {levels}",
            name=name,
            units=units,
            role=role,
            time_name=html.escape(factor.name),
            levels=html.escape(", ".join(factor.levels)),
        )
        if len(design.factors) == 2:
            treatment = design.factors[1]
            title += tr(
                " · treatment {treatment_name} ({n_levels} levels){reference}",
                treatment_name=html.escape(treatment.name),
                n_levels=len(treatment.levels),
                reference=tr(
                    " · reference {reference_level}",
                    reference_level=html.escape(treatment.reference_level),
                )
                if treatment.reference_level
                else "",
            )
        return title
    if design.pairing is not None:
        how = html.escape(PAIRING_LABELS[design.pairing])
        independent = (
            tr(
                "{independent_units} pairs of {units}",
                independent_units=design.independent_units,
                units=units,
            )
            if design.pairing is PairingKind.MATCHED_UNITS
            else units
        )
        return tr(
            "{name} · paired ({how}) · {independent} {role}, {factor_name}: {levels}{reference}",
            name=name,
            how=how,
            independent=independent,
            role=role,
            factor_name=html.escape(factor.name),
            levels=html.escape(", ".join(factor.levels)),
            reference=reference,
        )
    return tr(
        "{name} · independent groups · {units} {role} in {n_levels} levels of "
        "{factor_name}{reference}",
        name=name,
        units=units,
        role=role,
        n_levels=len(factor.levels),
        factor_name=html.escape(factor.name),
        reference=reference,
    )


TreeRow = tuple[str, str, list[tuple[str, str]]]


def unit_tree(design: ExperimentDesign) -> tuple[list[str], list[TreeRow]]:
    """Header labels and rows (label, count, children) for the units view."""
    if not design.factors:
        return [tr("Unit"), ""], [(u.label, "", []) for u in design.units]
    factor = design.factors[0]
    if design.design_type is DesignType.TWO_FACTOR and len(design.factors) == 2:
        a, b = design.factors
        cells: dict[tuple[str, str], list[str]] = {
            (la, lb): [] for la in a.levels for lb in b.levels
        }
        for unit in design.units:
            levels = dict(unit.assignments)
            key = (levels.get(a.name, ""), levels.get(b.name, ""))
            if key in cells:
                cells[key].append(unit.label)
        return [tr("Combination / unit"), tr("Units")], [
            (cell_label(a.name, la, b.name, lb), str(len(labels)), [(x, "") for x in labels])
            for (la, lb), labels in cells.items()
        ]
    if design.pairing is PairingKind.MATCHED_UNITS:
        return [tr("Pair / unit"), tr("Units / condition")], [
            (
                pair,
                str(len(units)),
                [(u.label, dict(u.assignments).get(factor.name, "")) for u in units],
            )
            for pair, units in design.pairs().items()
        ]
    if design.design_type is DesignType.REPEATED_MEASURES:
        if len(design.factors) == 2:
            treatment = design.factors[1].name
            groups: dict[str, list[str]] = {lv: [] for lv in design.factors[1].levels}
            for unit in design.units:
                level = dict(unit.assignments).get(treatment, "")
                groups.setdefault(level, []).append(unit.label)
            return [tr("Treatment / unit"), tr("Units")], [
                (level, str(len(labels)), [(x, "") for x in labels])
                for level, labels in groups.items()
            ]
        return [tr("Unit"), tr("Measured at")], [
            (u.label, ", ".join(lv for f, lv in u.assignments if f == factor.name), [])
            for u in design.units
        ]
    if design.pairing is PairingKind.SAME_UNIT:
        return [tr("Unit"), tr("Measured under")], [
            (u.label, ", ".join(level for _, level in u.assignments), []) for u in design.units
        ]
    by_level: dict[str, list[str]] = {level: [] for level in factor.levels}
    for unit in design.units:
        for name, level in unit.assignments:
            if name == factor.name and level in by_level:
                by_level[level].append(unit.label)
    return [tr("Level / unit"), tr("Units")], [
        (level, str(len(labels)), [(x, "") for x in labels]) for level, labels in by_level.items()
    ]


class DesignPanel(QWidget):
    """Read-only view of one experiment: units by level, pair or combination, mapping and
    validation."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        self.title = rich_label(tr("No experiment selected"))
        self.title.setWordWrap(True)
        self.units = QTreeWidget()
        self.units.setAccessibleName(tr("Units"))
        self.units.setHeaderLabels([tr("Level / unit"), tr("Units")])
        self.mapping = rich_label()
        self.mapping.setWordWrap(True)
        self.status = rich_label()
        self.status.setWordWrap(True)
        self.issues = QListWidget()
        self.issues.setAccessibleName(tr("Findings"))
        self.issues.setWordWrap(True)
        self.validate_button = QPushButton(tr("Validate again"))
        self.validate_button.setEnabled(False)
        for widget in (self.title, self.units, self.mapping, self.status, self.issues):
            layout.addWidget(widget, 1 if widget in (self.units, self.issues) else 0)
        layout.addWidget(self.validate_button)

    def clear(self) -> None:
        self.title.setText(tr("No experiment selected"))
        self.units.clear()
        self.mapping.setText("")
        self.status.setText("")
        self.issues.clear()
        self.validate_button.setEnabled(False)

    def show_experiment(
        self,
        info: ExperimentInfo,
        mappings: list[MappingInfo],
        validation: StoredValidation | None,
        column_names: dict[str, str],
        dataset_names: dict[str, str],
    ) -> None:
        design = info.design
        self.title.setText(design_title(design))
        self.units.clear()
        headers, rows = unit_tree(design)
        self.units.setHeaderLabels(headers)
        for label, count, children in rows:
            parent = QTreeWidgetItem([label, count])
            for child in children:
                parent.addChild(QTreeWidgetItem(list(child)))
            self.units.addTopLevelItem(parent)
        self.units.expandAll()
        self.units.resizeColumnToContents(0)
        if mappings:
            lines = []
            for info_mapping in mappings:
                m = info_mapping.mapping
                outcomes = ", ".join(column_names.get(c, c) for c in m.outcome_column_ids)
                factors = ", ".join(f"{f} ← {column_names.get(c, c)}" for f, c in m.factor_columns)
                pair = (
                    tr("pair ← {column}; ", column=column_names.get(m.pair_column_id, "?"))
                    if m.pair_column_id
                    else ""
                )
                measured = tr("{factors}; outcome", factors=factors) if factors else "variables"
                lines.append(
                    tr(
                        "Mapped to {dataset}: unit ID ← {unit}; {pair}{measured} ← {outcomes}",
                        dataset=html.escape(dataset_names.get(m.dataset_version_id, "?")),
                        unit=html.escape(column_names.get(m.unit_column_id, "?")),
                        pair=html.escape(pair),
                        measured=html.escape(measured),
                        outcomes=html.escape(outcomes),
                    )
                )
            self.mapping.setText("<br>".join(lines))
        else:
            self.mapping.setText(tr("Not mapped to a dataset."))
        self.issues.clear()
        if validation is None:
            self.status.setText(tr("Not validated yet."))
        else:
            text, colour = STATUS_TEXT[validation.validation.status]
            self.status.setText(
                tr(
                    "<span style='color:{colour}'><b>{text}</b></span> (validated {created_at})",
                    colour=colour,
                    text=text,
                    created_at=html.escape(validation.created_at),
                )
            )
            for issue in validation.validation.issues:
                self.issues.addItem(describe(issue))
            if not validation.validation.issues:
                self.issues.addItem(tr("No problems found."))
        self.validate_button.setEnabled(bool(mappings))
