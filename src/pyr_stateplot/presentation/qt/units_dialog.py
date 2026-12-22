"""Data › One Row per Unit…: each filled cell of value columns becomes a unit (ADR-029), or
each value column is one unit measured on every row, as in a time course (ADR-030).

For tables with no unit column, such as a Groups table, an X–Y table, or a growth curve
with one row per time and one column per culture. The result is
a new dataset with a unit column, a group column and the values, with the roles set so
that New Design proposes the design. When the dataset came from a typed table, the
choices start from what the table declared; they can all be changed.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFormLayout,
    QGridLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QTableWidget,
    QTableWidgetItem,
)

from pyr_stateplot.domain.dataset import NUMERIC_TYPES, DatasetVersionInfo
from pyr_stateplot.domain.operations import UnitsFromColumns
from pyr_stateplot.presentation.qt.plain_text import plain_label
from pyr_stateplot.presentation.qt.transform_dialogs import (
    OperationDialog,
    checked,
    checklist,
    set_checked,
)
from pyr_stateplot.presentation.texts import tr

# Typed tables that already have a unit column: their cells are not separate units.
HAS_UNITS = {"paired", "measured_variables"}
_SEARCHED = 50  # versions walked back to find the typed table


class UnitsFromColumnsDialog(OperationDialog):
    accept_label = tr("Create Dataset")

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.setWindowTitle(
            tr("One Row per Unit · {dataset_name}", dataset_name=self.version.dataset_name)
        )
        self.resize(720, 600)
        self.mode = QComboBox()
        self.mode.addItem(tr("Each filled cell is one unit (a Groups or X–Y table)"), False)
        self.mode.addItem(
            tr("Each column is one unit, measured on every row (a time course)"), True
        )
        self.mode.setAccessibleName(tr("What is one unit?"))
        intro = self.intro = plain_label()
        intro.setWordWrap(True)
        self.advice = plain_label("")
        self.advice.setWordWrap(True)
        numeric = self.columns_of(NUMERIC_TYPES)
        self.values = QTableWidget(len(numeric), 2)
        self.values.setHorizontalHeaderLabels([tr("Value column"), tr("Group")])
        self.values.setAccessibleName(tr("Value columns and their groups"))
        self.values.setTabKeyNavigation(False)
        self.values.verticalHeader().hide()
        self.values.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.values.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        for row, column in enumerate(numeric):
            item = QTableWidgetItem(column.name)
            item.setData(Qt.ItemDataRole.UserRole, column.column_id)
            item.setFlags(
                Qt.ItemFlag.ItemIsEnabled
                | Qt.ItemFlag.ItemIsSelectable
                | Qt.ItemFlag.ItemIsUserCheckable
            )
            item.setCheckState(Qt.CheckState.Unchecked)
            self.values.setItem(row, 0, item)
            self.values.setItem(row, 1, QTableWidgetItem(column.name))
        self.keep = checklist(self.columns_of())
        self.keep.setAccessibleName(tr("Columns repeated on each row"))
        self.unit_to = QLineEdit(tr("Unit"))
        self.group_to = QLineEdit(tr("Group"))
        self.group_to.setPlaceholderText(tr("Leave empty when every value is one group"))
        self.value_to = QLineEdit(tr("Value"))
        self.dataset_name = QLineEdit(
            tr("{dataset_name} (one row per unit)", dataset_name=self.version.dataset_name)
        )

        self.keep_label = QLabel()
        grid = QGridLayout()
        grid.addWidget(QLabel(tr("Value columns (numbers, same unit), each with its group")), 0, 0)
        grid.addWidget(self.keep_label, 0, 1)
        grid.addWidget(self.values, 1, 0)
        grid.addWidget(self.keep, 1, 1)
        grid.setColumnStretch(0, 3)
        grid.setColumnStretch(1, 2)
        names = QFormLayout()
        names.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        names.addRow(tr("Unit column name"), self.unit_to)
        names.addRow(tr("Group column name"), self.group_to)
        names.addRow(tr("Value column name"), self.value_to)
        names.addRow(tr("New dataset name"), self.dataset_name)
        mode_row = QFormLayout()
        mode_row.addRow(tr("What is one unit?"), self.mode)
        self.body.addLayout(mode_row)
        self.body.addWidget(intro)
        self.body.addWidget(self.advice)
        self.body.addLayout(grid, 1)
        self.body.addLayout(names)
        self.layout_kind: str | None = None
        self.mode.currentIndexChanged.connect(self._mode_changed)
        self._mode_changed()
        self._prefill(typed_layout(self._datasets, self._session, self.version))

    @property
    def per_column(self) -> bool:
        return bool(self.mode.currentData())

    def _mode_changed(self, *_: object) -> None:
        if self.per_column:
            self.intro.setText(
                tr(
                    "Each ticked value column is one unit, such as one culture, measured on "
                    "every row; keep the column that says the time of each row. Each time must "
                    "appear once. A blank cell is a missing reading: it makes no row, is "
                    "recorded and is never filled in. Wells of one culture are technical "
                    "repeats: summarise them first with Data › Summarise Technical Repeats."
                )
            )
            self.keep_label.setText(tr("The time of each row (kept beside each value)"))
        else:
            self.intro.setText(
                tr(
                    "Each filled cell of the ticked value columns becomes one unit, labelled "
                    "by its column and row. A blank cell is not a unit: it makes no row, and "
                    "how many there were, and where, is recorded."
                )
            )
            self.keep_label.setText(tr("Columns repeated on each row, such as X"))

    # ------------------------------------------------------------------ prefill
    def _prefill(self, layout: dict[str, Any] | None) -> None:
        """Start from what the typed table declared, matched by column name."""
        self.advice.hide()
        if not layout:
            return
        kind = self.layout_kind = str(layout.get("kind"))
        if kind in HAS_UNITS:
            self.advice.setText(
                tr(
                    "This table already has one row for each unit, so its cells are not "
                    "separate units. To put two measurements of each unit in one column, "
                    "use Data › Reshape (wide to long) instead."
                )
            )
            self.advice.show()
            return
        columns = [c for c in layout.get("columns") or [] if isinstance(c, dict)]
        values = [c for c in columns if c.get("kind") == "value"]
        present = {c.name for c in self.version.columns}
        groups: dict[str, str] = {}
        if layout.get("replicates") == "technical":
            # Technical repeats are one unit: only their summaries are values.
            sets = {str(c.get("replicate_set")) for c in values if c.get("replicate_set")}
            groups = {s: s for s in sets if s in present}
            groups |= {
                str(c.get("name")): str(c.get("name")) for c in values if not c.get("replicate_set")
            }
            if any(str(c.get("name")) in present for c in values if c.get("replicate_set")):
                self.advice.setText(
                    tr(
                        "The table declared technical repeats. Summarise them first with "
                        "Data › Summarise Technical Repeats, then make one row per unit "
                        "from the summaries; the repeat columns are not ticked here."
                    )
                )
                self.advice.show()
        else:
            groups = {
                str(c.get("name")): str(c.get("replicate_set") or c.get("name")) for c in values
            }
        if kind == "groups":
            self._tick(groups)
        elif kind == "xy":
            self._tick({n: tr("Y") for n in groups})
            self.group_to.clear()
            self.value_to.setText(tr("Y"))
            if layout.get("replicates") != "technical":
                time_hint = tr(
                    "If X is a time and each Y column is one culture or animal followed over "
                    "time, choose that each column is one unit."
                )
                self.advice.setText(f"{self.advice.text()} {time_hint}".strip())
                self.advice.show()
        elif kind == "two_factors":
            self._tick(groups)
            self.group_to.clear()
        keep = {str(c.get("name")) for c in columns if c.get("kind") in ("x", "label")}
        set_checked(self.keep, {c.column_id for c in self.version.columns if c.name in keep})

    def _tick(self, groups: dict[str, str]) -> None:
        for row in range(self.values.rowCount()):
            item = self.values.item(row, 0)
            if item.text() in groups:
                item.setCheckState(Qt.CheckState.Checked)
                self.values.item(row, 1).setText(groups[item.text()])

    # -------------------------------------------------------------------- build
    def chosen(self) -> list[tuple[str, str]]:
        """The ticked value columns with their groups, in table order."""
        found = []
        for row in range(self.values.rowCount()):
            item = self.values.item(row, 0)
            if item.checkState() == Qt.CheckState.Checked:
                found.append((item.data(Qt.ItemDataRole.UserRole), self.values.item(row, 1).text()))
        return found

    def build(self) -> UnitsFromColumns:
        chosen = self.chosen()
        if not chosen:
            raise ValueError(tr("Tick at least one value column."))
        return UnitsFromColumns(
            self.version.dataset_version_id,
            tuple(i for i, _ in chosen),
            tuple(g for _, g in chosen),
            checked(self.keep),
            self.unit_to.text().strip(),
            self.group_to.text().strip() or None,
            self.value_to.text().strip(),
            self.dataset_name.text(),
            self.note(),
            self.per_column,
        )


def typed_layout(datasets: Any, session: Any, version: DatasetVersionInfo) -> dict[str, Any] | None:
    """The layout of the typed table this version came from, through steps with one input.

    ``None`` when the dataset was not typed in the app, or a step joined several inputs.
    """
    current: DatasetVersionInfo | None = version
    for _ in range(_SEARCHED):
        if current is None:
            return None
        layout = (current.transformation or {}).get("typed_table")
        if layout:
            return dict(layout)
        record = datasets.transformation_for(session, current.dataset_version_id)
        inputs = [i.dataset_version_id for i in record.inputs if i.dataset_version_id]
        if len(inputs) != 1:
            return None
        current = datasets.get_version(session, inputs[0])
    return None
