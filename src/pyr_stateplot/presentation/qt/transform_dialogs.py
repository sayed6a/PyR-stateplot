"""Dialogs that make a new version: column details, type changes, calculated columns,
row filters and reshapes (ADR-017, ADR-018).

Each dialog checks its request with the domain rules first, then runs it off the GUI
thread. If it is refused (for example a logarithm of zero), the dialog stays open with
the reasons and the rows, so nothing typed is lost.
"""

from __future__ import annotations

import html
import math
from dataclasses import replace
from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QShowEvent
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QRadioButton,
    QStackedWidget,
    QTableWidgetItem,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from pyr_stateplot.application.dataset_service import DatasetService
from pyr_stateplot.application.project_service import ProjectSession
from pyr_stateplot.domain.dataset import (
    CATEGORICAL_LEVELS,
    DATE_FORMATS,
    ISO_DATE_FORMAT,
    LEVEL_TYPES,
    NUMERIC_TYPES,
    TEMPORAL_TYPES,
    ColumnInfo,
    ColumnLimits,
    ColumnRole,
    DatasetVersionInfo,
    DataType,
    MeasurementLevel,
)
from pyr_stateplot.domain.errors import ProjectError
from pyr_stateplot.domain.operation_plans import plan
from pyr_stateplot.domain.operations import (
    ARITHMETIC,
    MISSING_OPS,
    ORDERING_OPS,
    ChangeType,
    ConditionOp,
    DeriveColumn,
    DeriveOperation,
    FilterRows,
    Operation,
    ReshapeLonger,
    ReshapeWider,
    RowCondition,
    parse_cell_text,
)
from pyr_stateplot.domain.quality import Concern, QualityReport
from pyr_stateplot.domain.transformation import (
    ColumnMetadata,
    MetadataRevision,
    validate_metadata_revision,
)
from pyr_stateplot.presentation.qt import background
from pyr_stateplot.presentation.qt.data_studio import problem_text
from pyr_stateplot.presentation.qt.data_table.table_model import TYPE_LABELS
from pyr_stateplot.presentation.qt.keyboard import CellTable, follow_layout, start_at_first
from pyr_stateplot.presentation.qt.levels_dialog import LevelsDialog
from pyr_stateplot.presentation.qt.plain_text import plain, plain_label, rich_label
from pyr_stateplot.presentation.texts import tr

NONE_LABEL = "—"
CALCULATIONS = {
    DeriveOperation.ADD: tr("Add (a + b)"),
    DeriveOperation.SUBTRACT: tr("Subtract (a − b)"),
    DeriveOperation.MULTIPLY: tr("Multiply (a × b)"),
    DeriveOperation.DIVIDE: tr("Divide (a ÷ b)"),
    DeriveOperation.LOG: tr("Natural logarithm, ln(a)"),
    DeriveOperation.LOG10: tr("Base-10 logarithm, log10(a)"),
    DeriveOperation.LOG2: tr("Base-2 logarithm, log2(a)"),
    DeriveOperation.STANDARDISE: tr("Standardise: (a − mean) ÷ SD (sample SD, n − 1)"),
}
CONDITION_LABELS = {
    ConditionOp.EQUAL: tr("is"),
    ConditionOp.NOT_EQUAL: tr("is not"),
    ConditionOp.LESS: tr("is less than"),
    ConditionOp.LESS_EQUAL: tr("is at most"),
    ConditionOp.GREATER: tr("is more than"),
    ConditionOp.GREATER_EQUAL: tr("is at least"),
    ConditionOp.IS_MISSING: tr("is missing"),
    ConditionOp.NOT_MISSING: tr("is not missing"),
}
CONCERN_LABELS = {
    Concern.PROBLEM: tr("Problem"),
    Concern.WARNING: tr("Warning"),
    Concern.NOTE: tr("Note"),
}


def combo(items: list[tuple[str, object]], current: object = None) -> QComboBox:
    box = QComboBox()
    for label, value in items:
        box.addItem(label, value)
    index = box.findData(current)
    box.setCurrentIndex(max(index, 0))
    return box


def optional(kind: type, box: QComboBox) -> Any:
    """Combo data converted back to its enum (Qt hands StrEnum data back as plain text)."""
    value = box.currentData()
    return None if value is None else kind(value)


def role_box(current: ColumnRole | None = None) -> QComboBox:
    return combo([(NONE_LABEL, None), *[(str(r), r) for r in ColumnRole]], current)


def level_box(current: MeasurementLevel | None = None) -> QComboBox:
    return combo([(NONE_LABEL, None), *[(str(m), m) for m in MeasurementLevel]], current)


def number_or_none(text: str, label: str) -> float | None:
    text = text.strip()
    if not text:
        return None
    try:
        value = float(text)
    except ValueError:
        raise ValueError(
            tr("{label}: {text!r} is not a number (use '.' for decimals)", label=label, text=text)
        ) from None
    if not math.isfinite(value):
        raise ValueError(tr("{label} must be finite", label=label))
    return value


class OperationDialog(QDialog):
    """Common frame: a form, a reason, an error area and a background run."""

    accept_label = tr("Save as New Version")
    reason_required = False

    def __init__(
        self,
        datasets: DatasetService,
        session: ProjectSession,
        version: DatasetVersionInfo,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._datasets = datasets
        self._session = session
        self.version = version
        self.result_version: DatasetVersionInfo | None = None
        self._task: background.BackgroundTask | None = None
        self.body = QVBoxLayout()
        self.reason = QLineEdit()
        self.reason.setPlaceholderText(
            tr("Required: why this is done") if self.reason_required else tr("Optional")
        )
        self.error = rich_label()
        self.error.setWordWrap(True)
        self.error.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.run_button = self.buttons.addButton(
            self.accept_label, QDialogButtonBox.ButtonRole.AcceptRole
        )
        self.run_button.clicked.connect(self.start)
        self.buttons.rejected.connect(self.reject)
        reason_row = QFormLayout()
        reason_row.addRow(tr("Reason"), self.reason)
        layout = QVBoxLayout(self)
        layout.addLayout(self.body, 1)
        layout.addLayout(reason_row)
        layout.addWidget(self.error)
        layout.addWidget(self.buttons)

    def showEvent(self, event: QShowEvent) -> None:  # noqa: N802 (Qt override name)
        super().showEvent(event)
        if not event.spontaneous():  # not when it is only uncovered again
            start_at_first(self)

    @property
    def busy(self) -> bool:
        return self._task is not None

    def columns_of(self, types: frozenset[DataType] | None = None) -> list[ColumnInfo]:
        return [c for c in self.version.columns if types is None or c.data_type in types]

    def column_box(self, types: frozenset[DataType] | None = None) -> QComboBox:
        return combo([(c.name, c.column_id) for c in self.columns_of(types)])

    def note(self) -> str | None:
        return self.reason.text().strip() or None

    def build(self) -> Operation:  # pragma: no cover - every dialog overrides it
        raise NotImplementedError

    def work(self) -> Any:
        """What runs off the GUI thread; checked with the domain rules first."""
        operation = self.build()
        plan(operation, self.version)
        datasets, session = self._datasets, self._session
        return lambda _p, _c: datasets.transform(session, operation)

    def show_error(self, message: str) -> None:
        escaped = html.escape(message).replace("\n", "<br>")
        self.error.setText(f"<span style='color:#b00020'>{escaped}</span>")

    def start(self) -> bool:
        if self.busy:
            return False
        try:
            operation = self.work()
        except (ProjectError, ValueError) as exc:
            self.show_error(problem_text(exc))
            return False
        self.error.setText(tr("Working…"))
        self.run_button.setEnabled(False)
        task = background.BackgroundTask(operation)
        task.signals.succeeded.connect(self._done)
        task.signals.failed.connect(self._failed)
        self._task = task
        background.start(task)
        return True

    def _done(self, version: DatasetVersionInfo) -> None:
        self._task = None
        self.result_version = version
        self.accept()

    def _failed(self, exc: BaseException) -> None:
        self._task = None
        self.run_button.setEnabled(True)
        self.show_error(problem_text(exc))

    def reject(self) -> None:
        if not self.busy:
            super().reject()


# ------------------------------------------------------------------- column details
COL_NAME, COL_TYPE, COL_ROLE, COL_LEVEL, COL_UNIT, COL_DESCRIPTION = range(6)
COL_LEVELS, COL_LOD, COL_LLOQ, COL_ULOQ = range(6, 10)


class ColumnDetailsDialog(OperationDialog):
    """Revise names, roles, measurement levels, units, descriptions, levels and limits."""

    def __init__(self, *args: Any, focus: str | None = None, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.setWindowTitle(
            tr("Column details · {dataset_name}", dataset_name=self.version.dataset_name)
        )
        self.resize(1100, 520)
        intro = QLabel(
            tr(
                "Changes make a new version that shares the same data file: values and types "
                "never change here. Levels must include every value stored in the column."
            )
        )
        intro.setWordWrap(True)
        self.table = CellTable(len(self.version.columns), 10)
        self.table.setAccessibleName(tr("Columns"))
        self.table.setHorizontalHeaderLabels(
            [
                tr("Name"),
                tr("Type"),
                tr("Role"),
                tr("Measurement"),
                tr("Unit"),
                tr("Description"),
                tr("Levels"),
                "LOD",
                "LLOQ",
                "ULOQ",
            ]
        )  # fmt: skip
        self._levels: dict[int, tuple[str, ...] | None] = {}
        for row, column in enumerate(self.version.columns):
            self.table.setItem(row, COL_NAME, QTableWidgetItem(column.name))
            kind = QTableWidgetItem(TYPE_LABELS[column.data_type])
            kind.setFlags(kind.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self.table.setItem(row, COL_TYPE, kind)
            self.table.setCellWidget(row, COL_ROLE, role_box(column.role))
            box = level_box(column.measurement_level)
            box.currentIndexChanged.connect(lambda _i, r=row: self._update_row(r))
            self.table.setCellWidget(row, COL_LEVEL, box)
            self.table.setItem(row, COL_UNIT, QTableWidgetItem(column.unit or ""))
            self.table.setItem(row, COL_DESCRIPTION, QTableWidgetItem(column.description or ""))
            self._levels[row] = column.levels
            button = QPushButton()
            button.clicked.connect(lambda _c=False, r=row: self.edit_levels(r))
            self.table.setCellWidget(row, COL_LEVELS, button)
            limits = column.limits or ColumnLimits()
            for col, value in (
                (COL_LOD, limits.detection),
                (COL_LLOQ, limits.lower_quantification),
                (COL_ULOQ, limits.upper_quantification),
            ):
                self.table.setItem(
                    row, col, QTableWidgetItem("" if value is None else f"{value:g}")
                )
            self._update_row(row)
            if column.column_id == focus:
                self.table.setCurrentCell(row, COL_NAME)
        self.table.resizeColumnsToContents()
        self.body.addWidget(intro)
        self.body.addWidget(self.table, 1)

    def _update_row(self, row: int) -> None:
        column = self.version.columns[row]
        level = optional(MeasurementLevel, self.table.cellWidget(row, COL_LEVEL))
        button = self.table.cellWidget(row, COL_LEVELS)
        allowed = column.data_type in LEVEL_TYPES and level in CATEGORICAL_LEVELS
        button.setEnabled(allowed)
        levels = self._levels.get(row)
        button.setText(
            tr("{n_levels} levels", n_levels=len(levels)) if levels and allowed else tr("Set…")
        )
        numeric = column.data_type in NUMERIC_TYPES
        for col in (COL_LOD, COL_LLOQ, COL_ULOQ):
            item = self.table.item(row, col)
            if item is not None:
                flags = item.flags() | Qt.ItemFlag.ItemIsEditable
                item.setFlags(flags if numeric else flags & ~Qt.ItemFlag.ItemIsEditable)

    def edit_levels(self, row: int) -> LevelsDialog:
        column = self.version.columns[row]
        reader = self._datasets.open_table(self._session, self.version.dataset_version_id)
        try:
            found = sorted({str(v) for v in reader.column_values([column.name])[column.name]
                            if v is not None})  # fmt: skip
        finally:
            reader.close()
        level = optional(MeasurementLevel, self.table.cellWidget(row, COL_LEVEL))
        dialog = LevelsDialog(
            column.name,
            self._levels.get(row),
            found,
            preview_rows=self.version.row_count,
            ordinal=level is MeasurementLevel.ORDINAL,
            parent=self,
            intro=tr(
                "The column holds {n_found} different value(s); every one must be a level.",
                n_found=len(found),
            ),
        )
        dialog.accepted.connect(lambda: self._set_levels(row, dialog.levels()))
        dialog.open()
        return dialog

    def _set_levels(self, row: int, levels: tuple[str, ...]) -> None:
        self._levels[row] = levels or None
        self._update_row(row)

    def revision(self) -> MetadataRevision:
        columns = []
        for row, column in enumerate(self.version.columns):
            level = optional(MeasurementLevel, self.table.cellWidget(row, COL_LEVEL))
            keep_levels = column.data_type in LEVEL_TYPES and level in CATEGORICAL_LEVELS
            limits = None
            if column.data_type in NUMERIC_TYPES:
                limits = ColumnLimits(
                    number_or_none(self.table.item(row, COL_LOD).text(), f"{column.name} LOD"),
                    number_or_none(self.table.item(row, COL_LLOQ).text(), f"{column.name} LLOQ"),
                    number_or_none(self.table.item(row, COL_ULOQ).text(), f"{column.name} ULOQ"),
                )
            columns.append(
                replace(
                    ColumnMetadata.of(column),
                    name=self.table.item(row, COL_NAME).text(),
                    role=optional(ColumnRole, self.table.cellWidget(row, COL_ROLE)),
                    measurement_level=level,
                    unit=self.table.item(row, COL_UNIT).text().strip() or None,
                    description=self.table.item(row, COL_DESCRIPTION).text().strip() or None,
                    levels=self._levels.get(row) if keep_levels else None,
                    limits=None if limits is None or limits.is_empty() else limits,
                )
            )
        return MetadataRevision(self.version.dataset_version_id, tuple(columns), self.note())

    def work(self) -> Any:
        revision = self.revision()
        validate_metadata_revision(self.version, revision)
        datasets, session = self._datasets, self._session
        return lambda _p, _c: datasets.revise_metadata(session, revision)


# ----------------------------------------------------------------------- type change
class ChangeTypeDialog(OperationDialog):
    def __init__(self, *args: Any, focus: str | None = None, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.setWindowTitle(
            tr("Change column type · {dataset_name}", dataset_name=self.version.dataset_name)
        )
        self.resize(560, 360)
        intro = QLabel(
            tr(
                "Every value must convert exactly; otherwise nothing changes and the rows are "
                "listed. Text is the way between other types (for example TRUE/FALSE to text)."
            )
        )
        intro.setWordWrap(True)
        self.column = self.column_box()
        if focus is not None:
            self.column.setCurrentIndex(max(0, self.column.findData(focus)))
        self.target = combo([(TYPE_LABELS[t], t) for t in DataType])
        self.date_format = combo([(label, code) for code, label in DATE_FORMATS.items()])
        self.date_format.setCurrentIndex(self.date_format.findData(ISO_DATE_FORMAT))
        self.level = level_box()
        self.keep_levels = QCheckBox(tr("Keep the declared levels"))
        self.keep_limits = QCheckBox(tr("Keep the detection and quantification limits"))
        self.current = QLabel("")
        form = QFormLayout()
        form.addRow(tr("Column"), self.column)
        form.addRow(tr("Now stored as"), self.current)
        form.addRow(tr("Store as"), self.target)
        form.addRow(tr("Text is written"), self.date_format)
        form.addRow(tr("Measurement level after"), self.level)
        form.addRow("", self.keep_levels)
        form.addRow("", self.keep_limits)
        self.body.addWidget(intro)
        self.body.addLayout(form)
        self.column.currentIndexChanged.connect(lambda _i: self._column_changed())
        self.target.currentIndexChanged.connect(lambda _i: self._update())
        self._column_changed()

    def selected(self) -> ColumnInfo:
        column_id = self.column.currentData()
        return next(c for c in self.version.columns if c.column_id == column_id)

    def _column_changed(self) -> None:
        column = self.selected()
        self.current.setText(TYPE_LABELS[column.data_type])
        self.level.setCurrentIndex(max(0, self.level.findData(column.measurement_level)))
        self.keep_levels.setChecked(column.levels is not None)
        self.keep_limits.setChecked(column.limits is not None)
        self._update()

    def _update(self) -> None:
        column = self.selected()
        target = optional(DataType, self.target)
        self.date_format.setEnabled(
            target in TEMPORAL_TYPES and column.data_type is DataType.STRING
        )
        self.keep_levels.setEnabled(column.levels is not None and target in LEVEL_TYPES)
        self.keep_limits.setEnabled(column.limits is not None and target in NUMERIC_TYPES)

    def build(self) -> ChangeType:
        column = self.selected()
        target = optional(DataType, self.target)
        keep_levels = self.keep_levels.isEnabled() and self.keep_levels.isChecked()
        keep_limits = self.keep_limits.isEnabled() and self.keep_limits.isChecked()
        return ChangeType(
            self.version.dataset_version_id,
            column.column_id,
            target,
            self.date_format.currentData() if self.date_format.isEnabled() else None,
            optional(MeasurementLevel, self.level),
            column.levels if keep_levels else None,
            column.limits if keep_limits else None,
            self.note(),
        )


# --------------------------------------------------------------------- derived column
class DeriveColumnDialog(OperationDialog):
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.setWindowTitle(
            tr("Calculate a new column · {dataset_name}", dataset_name=self.version.dataset_name)
        )
        self.resize(600, 440)
        intro = QLabel(
            tr(
                "The new column is added at the end as a decimal number. A missing input gives a "
                "missing result; a value the calculation is not defined for (a logarithm of zero, "
                "a division by zero) stops it with the rows listed, and nothing is made up. "
                "Units are never guessed: give the new column's unit."
            )
        )
        intro.setWordWrap(True)
        self.name = QLineEdit()
        self.calculation = combo([(label, op) for op, label in CALCULATIONS.items()])
        self.first = self.column_box(NUMERIC_TYPES)
        self.use_column = QRadioButton(tr("Column"))
        self.use_number = QRadioButton(tr("Number"))
        self.use_number.setChecked(True)
        group = QButtonGroup(self)
        group.addButton(self.use_column)
        group.addButton(self.use_number)
        self.second = self.column_box(NUMERIC_TYPES)
        self.number = QLineEdit()
        self.number.setPlaceholderText(tr("for example 1000"))
        self.second.setAccessibleName(tr("Second column"))
        self.number.setAccessibleName(tr("Number"))
        second = QGridLayout()
        second.addWidget(self.use_column, 0, 0)
        second.addWidget(self.second, 0, 1)
        second.addWidget(self.use_number, 1, 0)
        second.addWidget(self.number, 1, 1)
        self.second_box = QWidget()
        self.second_box.setLayout(second)
        self.unit = QLineEdit()
        self.role = role_box()
        self.level = level_box()
        self.description = QLineEdit()
        form = QFormLayout()
        form.addRow(tr("New column name"), self.name)
        form.addRow(tr("Calculation"), self.calculation)
        form.addRow("a", self.first)
        form.addRow("b", self.second_box)
        form.addRow(tr("Unit of the result"), self.unit)
        form.addRow(tr("Role"), self.role)
        form.addRow(tr("Measurement level"), self.level)
        form.addRow(tr("Description"), self.description)
        self.body.addWidget(intro)
        self.body.addLayout(form)
        self.calculation.currentIndexChanged.connect(lambda _i: self._update())
        self._update()

    def _update(self) -> None:
        kind = optional(DeriveOperation, self.calculation)
        self.second_box.setEnabled(kind in ARITHMETIC)

    def build(self) -> DeriveColumn:
        kind = optional(DeriveOperation, self.calculation)
        other, constant = None, None
        if kind in ARITHMETIC:
            if self.use_column.isChecked():
                other = self.second.currentData()
            else:
                constant = number_or_none(self.number.text(), "b")
                if constant is None:
                    raise ValueError(tr("Give the number b, or choose a column"))
        return DeriveColumn(
            self.version.dataset_version_id,
            self.name.text(),
            kind,
            self.first.currentData(),
            other,
            constant,
            self.unit.text().strip() or None,
            optional(ColumnRole, self.role),
            optional(MeasurementLevel, self.level),
            self.description.text().strip() or None,
            self.note(),
        )


# ----------------------------------------------------------------------------- filter
class ConditionRow(QWidget):
    removed = Signal(object)

    def __init__(self, version: DatasetVersionInfo, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.version = version
        self.column = combo([(c.name, c.column_id) for c in version.columns])
        self.op = combo([(label, op) for op, label in CONDITION_LABELS.items()])
        self.value = QLineEdit()
        self.value.setPlaceholderText(tr("value, as shown in the table"))
        self.column.setAccessibleName(tr("Column"))
        self.op.setAccessibleName(tr("Condition"))
        self.value.setAccessibleName(tr("Value"))
        remove = QPushButton(tr("Remove"))
        remove.clicked.connect(lambda: self.removed.emit(self))
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        for widget in (self.column, self.op):
            layout.addWidget(widget)
        layout.addWidget(self.value, 1)
        layout.addWidget(remove)
        self.op.currentIndexChanged.connect(
            lambda _i: self.value.setEnabled(optional(ConditionOp, self.op) not in MISSING_OPS)
        )

    def condition(self) -> RowCondition:
        column_id = self.column.currentData()
        column = next(c for c in self.version.columns if c.column_id == column_id)
        op = optional(ConditionOp, self.op)
        value = None
        if op not in MISSING_OPS:
            text = self.value.text()
            if text == "":
                raise ValueError(
                    tr(
                        "{column_name} {condition}: give a value",
                        column_name=column.name,
                        condition=CONDITION_LABELS[op],
                    )
                )
            probe = replace(column, levels=None) if op in ORDERING_OPS else column
            value = parse_cell_text(text, probe)
        return RowCondition(column_id, op, value)


class FilterDialog(OperationDialog):
    """Show the matching rows (a view) or save them as a new version with a reason."""

    reason_required = True

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.setWindowTitle(
            tr("Filter rows · {dataset_name}", dataset_name=self.version.dataset_name)
        )
        self.resize(760, 420)
        intro = QLabel(
            tr(
                "Rows must meet every condition. A missing value never meets a comparison, only "
                "'is missing'. Showing the rows changes nothing; saving makes a new version and "
                "records the reason and every removed row."
            )
        )
        intro.setWordWrap(True)
        self.rows: list[ConditionRow] = []
        self.rows_box = QVBoxLayout()
        add = QPushButton(tr("Add Condition"))
        add.clicked.connect(lambda: self.add_condition())
        self.keep = QRadioButton(tr("Keep the rows that meet the conditions"))
        self.remove = QRadioButton(tr("Remove the rows that meet the conditions"))
        self.keep.setChecked(True)
        self.count_label = QLabel("")
        count = QPushButton(tr("Count Matching Rows"))
        count.clicked.connect(lambda: self.count())
        self.show_button = self.buttons.addButton(
            tr("Show Matching Rows (view only)"), QDialogButtonBox.ButtonRole.ActionRole
        )
        self.show_button.clicked.connect(self._show_view)
        self.view_conditions: tuple[RowCondition, ...] | None = None
        self.body.addWidget(intro)
        self.body.addLayout(self.rows_box)
        self.body.addWidget(add, 0, Qt.AlignmentFlag.AlignLeft)
        self.body.addWidget(self.keep)
        self.body.addWidget(self.remove)
        counting = QHBoxLayout()
        counting.addWidget(count)
        counting.addWidget(self.count_label, 1)
        self.body.addLayout(counting)
        self.body.addStretch(1)
        self.add_condition()

    def add_condition(self) -> ConditionRow:
        row = ConditionRow(self.version, self)
        row.removed.connect(self._remove_condition)
        self.rows.append(row)
        self.rows_box.addWidget(row)
        follow_layout(self)
        return row

    def _remove_condition(self, row: ConditionRow) -> None:
        if len(self.rows) > 1:
            self.rows.remove(row)
            row.setParent(None)
            row.deleteLater()

    def conditions(self) -> tuple[RowCondition, ...]:
        return tuple(row.condition() for row in self.rows)

    def count(self) -> int | None:
        try:
            rows = self._datasets.filtered_rows(
                self._session, self.version.dataset_version_id, self.conditions()
            )
        except (ProjectError, ValueError) as exc:
            self.show_error(problem_text(exc))
            return None
        self.error.setText("")
        self.count_label.setText(
            tr(
                "{n_rows:,} of {row_count:,} rows meet them",
                n_rows=len(rows),
                row_count=self.version.row_count,
            )
        )
        return len(rows)

    def _show_view(self) -> None:
        try:
            self.view_conditions = self.conditions()
        except ValueError as exc:
            self.show_error(str(exc))
            return
        self.done(QDialog.DialogCode.Accepted)

    def build(self) -> FilterRows:
        return FilterRows(
            self.version.dataset_version_id,
            self.conditions(),
            self.keep.isChecked(),
            self.reason.text(),
        )


# ---------------------------------------------------------------------------- reshape
def checklist(columns: list[ColumnInfo]) -> QListWidget:
    widget = QListWidget()
    for column in columns:
        item = QListWidgetItem(f"{column.name}  ({TYPE_LABELS[column.data_type]})")
        item.setData(Qt.ItemDataRole.UserRole, column.column_id)
        item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
        item.setCheckState(Qt.CheckState.Unchecked)
        widget.addItem(item)
    return widget


def checked(widget: QListWidget) -> tuple[str, ...]:
    return tuple(
        widget.item(i).data(Qt.ItemDataRole.UserRole)
        for i in range(widget.count())
        if widget.item(i).checkState() == Qt.CheckState.Checked
    )


def set_checked(widget: QListWidget, column_ids: set[str]) -> None:
    for i in range(widget.count()):
        item = widget.item(i)
        on = item.data(Qt.ItemDataRole.UserRole) in column_ids
        item.setCheckState(Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)


class ReshapeDialog(OperationDialog):
    accept_label = tr("Create Dataset")

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.setWindowTitle(tr("Reshape · {dataset_name}", dataset_name=self.version.dataset_name))
        self.resize(760, 560)
        self.longer = QRadioButton(tr("Wide to long: several columns become rows"))
        self.wider = QRadioButton(tr("Long to wide: the values of one column become columns"))
        self.longer.setChecked(True)
        self.pages = QStackedWidget()
        columns = list(self.version.columns)
        # Wide to long
        long_page = QWidget()
        self.long_ids = checklist(columns)
        self.long_values = checklist(columns)
        self.long_ids.setAccessibleName(tr("Identifier columns"))
        self.long_values.setAccessibleName(tr("Value columns"))
        self.names_to = QLineEdit("measure")
        self.values_to = QLineEdit("value")
        grid = QGridLayout(long_page)
        grid.addWidget(QLabel(tr("Identifier columns (repeated on each row)")), 0, 0)
        grid.addWidget(QLabel(tr("Value columns (same type, unit and limits)")), 0, 1)
        grid.addWidget(self.long_ids, 1, 0)
        grid.addWidget(self.long_values, 1, 1)
        form = QFormLayout()
        form.addRow(tr("Name of the column holding the former column names"), self.names_to)
        form.addRow(tr("Name of the column holding the values"), self.values_to)
        grid.addLayout(form, 2, 0, 1, 2)
        # Long to wide
        wide_page = QWidget()
        self.wide_ids = checklist(columns)
        self.wide_ids.setAccessibleName(tr("Identifier columns"))
        self.names_from = self.column_box(frozenset({DataType.STRING, DataType.INT64}))
        self.values_from = self.column_box()
        wide = QVBoxLayout(wide_page)
        wide.addWidget(QLabel(tr("Identifier columns (one output row per combination)")))
        wide.addWidget(self.wide_ids)
        wide_form = QFormLayout()
        wide_form.addRow(tr("New column names from"), self.names_from)
        wide_form.addRow(tr("Values from"), self.values_from)
        wide.addLayout(wide_form)
        self.pages.addWidget(long_page)
        self.pages.addWidget(wide_page)
        self.dataset_name = QLineEdit(
            tr("{dataset_name} (reshaped)", dataset_name=self.version.dataset_name)
        )
        note = QLabel(
            tr(
                "The result is a new dataset; columns not chosen are left out of it (they stay "
                "in this dataset). Values are never combined: a repeated identifier and name "
                "stops the reshape with the rows listed."
            )
        )
        note.setWordWrap(True)
        self.body.addWidget(self.longer)
        self.body.addWidget(self.wider)
        self.body.addWidget(self.pages, 1)
        name_row = QFormLayout()
        name_row.addRow(tr("New dataset name"), self.dataset_name)
        self.body.addLayout(name_row)
        self.body.addWidget(note)
        self.longer.toggled.connect(lambda on: self.pages.setCurrentIndex(0 if on else 1))

    def build(self) -> Operation:
        source = self.version.dataset_version_id
        if self.longer.isChecked():
            return ReshapeLonger(
                source,
                checked(self.long_ids),
                checked(self.long_values),
                self.names_to.text(),
                self.values_to.text(),
                self.dataset_name.text(),
                self.note(),
            )
        return ReshapeWider(
            source,
            checked(self.wide_ids),
            self.names_from.currentData(),
            self.values_from.currentData(),
            self.dataset_name.text(),
            self.note(),
        )


# ---------------------------------------------------------------------------- quality
class QualityDialog(QDialog):
    """Findings of the data-quality checks; double-click one to select its rows."""

    rows_requested = Signal(object, object)  # 0-based stored rows, column names

    def __init__(
        self,
        datasets: DatasetService,
        session: ProjectSession,
        version: DatasetVersionInfo,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(
            tr(
                "Data quality · {dataset_name} v{version_number}",
                dataset_name=version.dataset_name,
                version_number=version.version_number,
            )
        )
        self.resize(820, 480)
        self.report: QualityReport | None = None
        self.summary = plain_label(tr("Checking…"))
        self.summary.setWordWrap(True)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels([tr("Concern"), tr("Check"), tr("Finding")])
        self.tree.setWordWrap(True)
        self.tree.setAccessibleName(tr("Findings"))
        self.tree.itemDoubleClicked.connect(lambda item, _c: self._show_rows(item))
        self.detail = plain_label()
        self.detail.setWordWrap(True)
        self.detail.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.tree.currentItemChanged.connect(lambda item, _p: self._show_detail(item))
        self.rows_button = QPushButton(tr("Select Rows in Table"))
        self.rows_button.setEnabled(False)
        self.rows_button.clicked.connect(lambda: self._show_rows(self.tree.currentItem()))
        note = QLabel(
            tr(
                "The checks only report; nothing is changed. Double-click a finding, or choose "
                "Select Rows in Table, to select its rows."
            )
        )
        note.setWordWrap(True)
        close = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        close.addButton(self.rows_button, QDialogButtonBox.ButtonRole.ActionRole)
        close.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(self.summary)
        layout.addWidget(self.tree, 1)
        layout.addWidget(self.detail)
        layout.addWidget(note)
        layout.addWidget(close)
        self._task = background.BackgroundTask(
            lambda _p, _c: datasets.check_quality(session, version.dataset_version_id)
        )
        self._task.signals.succeeded.connect(self.show_report)
        self._task.signals.failed.connect(
            lambda exc: self.summary.setText(tr("The checks could not run: ") + problem_text(exc))
        )
        background.start(self._task)

    @property
    def busy(self) -> bool:
        return self.report is None and not self._task.done.is_set()

    def show_report(self, report: QualityReport) -> None:
        self.report = report
        self.tree.clear()
        counts = {c: len(report.by_concern(c)) for c in Concern}
        if not report.issues:
            self.summary.setText(
                tr("No findings in {row_count:,} rows.", row_count=report.row_count)
            )
        else:
            self.summary.setText(
                tr(
                    "{row_count:,} rows checked: {problems} problem(s), "
                    "{warnings} warning(s), {notes} note(s).",
                    row_count=report.row_count,
                    problems=counts[Concern.PROBLEM],
                    warnings=counts[Concern.WARNING],
                    notes=counts[Concern.NOTE],
                )
            )
        for issue in report.issues:
            text = issue.message + (f"\n{issue.user_action}" if issue.user_action else "")
            item = QTreeWidgetItem([CONCERN_LABELS[issue.concern], issue.title, text])
            item.setToolTip(2, plain(text))
            item.setData(0, Qt.ItemDataRole.UserRole, issue)
            self.tree.addTopLevelItem(item)
        self.tree.resizeColumnToContents(0)
        self.tree.resizeColumnToContents(1)
        if self.tree.topLevelItemCount():
            self.tree.setCurrentItem(self.tree.topLevelItem(0))

    def _show_detail(self, item: QTreeWidgetItem | None) -> None:
        """The whole finding of the current item; the list shortens long text."""
        self.detail.setText("" if item is None else item.text(2))
        issue = None if item is None else item.data(0, Qt.ItemDataRole.UserRole)
        self.rows_button.setEnabled(issue is not None and bool(issue.rows))

    def _show_rows(self, item: QTreeWidgetItem) -> None:
        issue = item.data(0, Qt.ItemDataRole.UserRole)
        if issue is not None and issue.rows:
            self.rows_requested.emit(list(issue.rows), list(issue.columns))
