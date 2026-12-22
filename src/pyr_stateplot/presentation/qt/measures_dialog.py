"""Data › Summary Measures…: one value per unit from its measurements over time (ADR-030).

For a long table with one row per unit and time (a growth curve, a time course). The
summary and what happens when a time is missing are chosen here, never preset, and are
recorded with the new dataset, which has one row per unit and is ready for a Release 1
design and test.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtWidgets import (
    QButtonGroup,
    QFormLayout,
    QLineEdit,
    QRadioButton,
    QVBoxLayout,
)

from pyr_stateplot.domain.dataset import IDENTIFIER_ROLES, NUMERIC_TYPES, ColumnRole
from pyr_stateplot.domain.operations import (
    NUMERIC_TIME_MEASURES,
    MissingTimes,
    SummaryMeasure,
    SummaryMeasures,
)
from pyr_stateplot.presentation.qt.plain_text import plain_label
from pyr_stateplot.presentation.qt.transform_dialogs import (
    NONE_LABEL,
    OperationDialog,
    combo,
    number_or_none,
)
from pyr_stateplot.presentation.texts import tr

MEASURE_LABELS = {
    SummaryMeasure.AREA: tr("Area under the curve (trapezoid rule)"),
    SummaryMeasure.SLOPE: tr("Slope (least squares)"),
    SummaryMeasure.MAXIMUM: tr("Maximum"),
    SummaryMeasure.TIME_OF_MAXIMUM: tr("Time of the maximum"),
    SummaryMeasure.VALUE_AT: tr("Value at a chosen time"),
}
SHORT = {  # the default summary column name: "<value column> <short name>"
    SummaryMeasure.AREA: "AUC",
    SummaryMeasure.SLOPE: tr("slope"),
    SummaryMeasure.MAXIMUM: tr("maximum"),
    SummaryMeasure.TIME_OF_MAXIMUM: tr("time of maximum"),
    SummaryMeasure.VALUE_AT: tr("value at"),
}


class SummaryMeasuresDialog(OperationDialog):
    accept_label = tr("Create Dataset")

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.setWindowTitle(
            tr("Summary Measures · {dataset_name}", dataset_name=self.version.dataset_name)
        )
        self.resize(640, 640)
        intro = plain_label(
            tr(
                "Each unit's measurements over time become one value, such as the area under "
                "its curve. The values can then be compared between treatments with a "
                "Release 1 test. Choose the measure before looking at the results."
            )
        )
        intro.setWordWrap(True)
        self.unit_column = self._box(IDENTIFIER_ROLES)
        self.time_column = self._box({ColumnRole.TIME})
        self.value_column = self._box({ColumnRole.OUTCOME}, numeric=True)
        self.group_column = self._box({ColumnRole.GROUP})
        self.measure = QButtonGroup(self)
        self.measure_buttons: dict[SummaryMeasure, QRadioButton] = {}
        measures = QVBoxLayout()
        for kind, label in MEASURE_LABELS.items():
            button = QRadioButton(label)
            self.measure.addButton(button)
            self.measure_buttons[kind] = button
            measures.addWidget(button)
            button.toggled.connect(lambda _on: self._update())
        self.at = QLineEdit()
        self.at.setPlaceholderText(tr("a time that was measured"))
        self.range_start = QLineEdit()
        self.range_start.setPlaceholderText(tr("first time measured"))
        self.range_end = QLineEdit()
        self.range_end.setPlaceholderText(tr("last time measured"))
        self.require_all = QRadioButton(tr("Leave the summary missing when any time is missing"))
        self.use_present = QRadioButton(
            tr(
                "Use the times that have a value; their number is kept beside the summary (the "
                "area still needs both ends of the range)"
            )
        )
        self.missing = QButtonGroup(self)
        for button in (self.require_all, self.use_present):
            self.missing.addButton(button)
        missing = QVBoxLayout()
        missing.addWidget(self.require_all)
        missing.addWidget(self.use_present)
        self.summary_to = QLineEdit()
        self.dataset_name = QLineEdit(
            tr("{dataset_name} (summary per unit)", dataset_name=self.version.dataset_name)
        )

        form = self._form = QFormLayout()
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        form.addRow(tr("Unit column"), self.unit_column)
        form.addRow(tr("Time column"), self.time_column)
        form.addRow(tr("Value column"), self.value_column)
        form.addRow(tr("Treatment column (optional)"), self.group_column)
        form.addRow(tr("Summary measure"), measures)
        form.addRow(tr("Time"), self.at)
        form.addRow(tr("Range from"), self.range_start)
        form.addRow(tr("Range to"), self.range_end)
        form.addRow(tr("When a time is missing"), missing)
        form.addRow(tr("Summary column name"), self.summary_to)
        form.addRow(tr("New dataset name"), self.dataset_name)
        self.body.addWidget(intro)
        self.body.addLayout(form, 1)
        self.value_column.currentIndexChanged.connect(lambda _i: self._update())
        self._update()

    def _box(self, roles: frozenset[ColumnRole] | set[ColumnRole], numeric: bool = False):
        columns = self.columns_of(NUMERIC_TYPES if numeric else None)
        box = combo([(NONE_LABEL, None), *[(c.name, c.column_id) for c in columns]])
        found = next((c.column_id for c in columns if c.role in roles), None)
        box.setCurrentIndex(max(box.findData(found), 0))
        return box

    def chosen_measure(self) -> SummaryMeasure | None:
        return next((k for k, b in self.measure_buttons.items() if b.isChecked()), None)

    def _update(self) -> None:
        measure = self.chosen_measure()
        at = measure is SummaryMeasure.VALUE_AT
        self._form.setRowVisible(self.at, at)
        for field in (self.range_start, self.range_end):
            self._form.setRowVisible(field, measure is not None and not at)
        value = self.value_column.currentText()
        if measure is not None and not self.summary_to.isModified():
            self.summary_to.setText(f"{value} {SHORT[measure]}" if value != NONE_LABEL else "")

    def build(self) -> SummaryMeasures:
        ids = [self.unit_column.currentData(), self.time_column.currentData()]
        ids.append(self.value_column.currentData())
        if None in ids:
            raise ValueError(tr("Choose the unit, time and value columns."))
        measure = self.chosen_measure()
        if measure is None:
            raise ValueError(tr("Choose the summary measure."))
        if self.missing.checkedButton() is None:
            raise ValueError(tr("Choose what happens when a time is missing."))
        time = next(c for c in self.version.columns if c.column_id == ids[1])
        numeric_time = time.data_type in NUMERIC_TYPES
        at: float | str | None = None
        start = end = None
        if measure is SummaryMeasure.VALUE_AT:
            text = self.at.text().strip()
            at = number_or_none(text, tr("Time")) if numeric_time else text or None
        else:
            start = number_or_none(self.range_start.text(), tr("Range from"))
            end = number_or_none(self.range_end.text(), tr("Range to"))
        if measure in NUMERIC_TIME_MEASURES and not numeric_time:
            raise ValueError(
                tr(
                    "{measure} needs times stored as numbers; {time_name} holds text.",
                    measure=MEASURE_LABELS[measure],
                    time_name=time.name,
                )
            )
        return SummaryMeasures(
            self.version.dataset_version_id,
            ids[0],
            ids[1],
            ids[2],
            self.group_column.currentData(),
            measure,
            MissingTimes.REQUIRE_ALL if self.require_all.isChecked() else MissingTimes.USE_PRESENT,
            self.summary_to.text(),
            self.dataset_name.text(),
            at,
            start,
            end,
            self.note(),
        )
