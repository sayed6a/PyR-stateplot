"""Data › Summarise Technical Repeats…: one value per unit from its repeats (ADR-029).

Sets of columns that are technical repeats of one measurement (wells of one sample,
repeated readings) are each replaced by their mean or median and the number of repeats
used. The statistic and what happens when a repeat is missing are chosen here, never
preset, and are recorded with the new version.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QButtonGroup,
    QFormLayout,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QRadioButton,
    QVBoxLayout,
)

from pyr_stateplot.domain.dataset import NUMERIC_TYPES
from pyr_stateplot.domain.operations import (
    MissingRepeats,
    RepeatSet,
    RepeatStatistic,
    SummariseRepeats,
)
from pyr_stateplot.presentation.qt.plain_text import plain_label
from pyr_stateplot.presentation.qt.transform_dialogs import OperationDialog, checked, checklist
from pyr_stateplot.presentation.texts import tr


class SummariseRepeatsDialog(OperationDialog):
    accept_label = tr("Save as New Version")

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.setWindowTitle(
            tr(
                "Summarise Technical Repeats · {dataset_name}",
                dataset_name=self.version.dataset_name,
            )
        )
        self.resize(720, 560)
        self.sets: list[RepeatSet] = []
        names = {c.column_id: c.name for c in self.version.columns}
        self._names = names

        intro = plain_label(
            tr(
                "Only for technical repeats: readings of the same unit, such as three wells "
                "of one sample. Replicates that are separate units (cultures, animals, "
                "plants) are the n of the experiment and must not be summarised."
            )
        )
        intro.setWordWrap(True)
        self.columns = checklist(self.columns_of(NUMERIC_TYPES))
        self.columns.setAccessibleName(tr("Repeat columns of the new set"))
        self.set_name = QLineEdit()
        self.set_name.setAccessibleName(tr("Name of the summary column"))
        self.add_set_button = QPushButton(tr("Add Set"))
        self.chosen_sets = QListWidget()
        self.chosen_sets.setAccessibleName(tr("Sets to summarise"))
        self.remove_set_button = QPushButton(tr("Remove Set"))

        self.mean = QRadioButton(tr("Mean of the repeats"))
        self.median = QRadioButton(tr("Median of the repeats"))
        self.statistic = QButtonGroup(self)
        self.use_present = QRadioButton(
            tr("Use the repeats that have a value; their number is kept beside the summary")
        )
        self.require_all = QRadioButton(tr("Leave the summary missing when any repeat is missing"))
        self.missing = QButtonGroup(self)
        for group, buttons in (
            (self.statistic, (self.mean, self.median)),
            (self.missing, (self.use_present, self.require_all)),
        ):
            for button in buttons:
                group.addButton(button)

        grid = QGridLayout()
        grid.addWidget(QLabel(tr("Repeat columns (numbers, same unit)")), 0, 0)
        grid.addWidget(QLabel(tr("Sets to summarise")), 0, 1)
        grid.addWidget(self.columns, 1, 0)
        grid.addWidget(self.chosen_sets, 1, 1)
        new_set = QFormLayout()
        new_set.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        new_set.addRow(tr("Summary column name"), self.set_name)
        left = QVBoxLayout()
        left.addLayout(new_set)
        left.addWidget(self.add_set_button)
        right = QHBoxLayout()
        right.addWidget(self.remove_set_button)
        right.addStretch(1)
        grid.addLayout(left, 2, 0)
        grid.addLayout(right, 2, 1)
        choices = QFormLayout()
        choices.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapAllRows)
        statistic_box = QVBoxLayout()
        statistic_box.addWidget(self.mean)
        statistic_box.addWidget(self.median)
        missing_box = QVBoxLayout()
        missing_box.addWidget(self.use_present)
        missing_box.addWidget(self.require_all)
        choices.addRow(tr("Summary of each unit's repeats"), statistic_box)
        choices.addRow(tr("When a repeat is missing"), missing_box)
        self.body.addWidget(intro)
        self.body.addLayout(grid, 1)
        self.body.addLayout(choices)

        self.columns.itemChanged.connect(lambda _item: self._suggest_name())
        self.add_set_button.clicked.connect(self.add_set)
        self.remove_set_button.clicked.connect(self.remove_set)
        for name, column_ids in self.declared_sets():
            self._add(name, column_ids)
        self._update()

    def declared_sets(self) -> list[tuple[str, tuple[str, ...]]]:
        """The technical repeats a typed table declared, when this is still that table."""
        layout = (self.version.transformation or {}).get("typed_table") or {}
        if layout.get("replicates") != "technical":
            return []
        by_name = {c.name: c for c in self.columns_of(NUMERIC_TYPES)}
        found = []
        for name, columns in (layout.get("replicate_sets") or {}).items():
            if all(c in by_name for c in columns):
                found.append((name, tuple(by_name[c].column_id for c in columns)))
        return found

    def _suggest_name(self) -> None:
        """The common start of the chosen names, such as "OD" for "OD 1", "OD 2"."""
        chosen = [self._names[i] for i in checked(self.columns)]
        if len(chosen) < 2 or self.set_name.isModified():
            self._update()
            return
        stem = chosen[0]
        for name in chosen[1:]:
            while not name.startswith(stem):
                stem = stem[:-1]
        self.set_name.setText(stem.rstrip(" _-:.") or tr("Summary"))
        self._update()

    def add_set(self) -> None:
        column_ids = checked(self.columns)
        name = self.set_name.text().strip()
        if len(column_ids) < 2 or not name:
            self.show_error(tr("Tick two or more repeat columns and name their summary."))
            return
        self._add(name, column_ids)

    def _add(self, name: str, column_ids: tuple[str, ...]) -> None:
        self.sets.append(RepeatSet(name, column_ids))
        item = QListWidgetItem(f"{name}: " + ", ".join(self._names[i] for i in column_ids))
        self.chosen_sets.addItem(item)
        taken = {i for s in self.sets for i in s.column_ids}
        for row in range(self.columns.count()):
            box = self.columns.item(row)
            box.setCheckState(Qt.CheckState.Unchecked)
            if box.data(Qt.ItemDataRole.UserRole) in taken:
                box.setFlags(box.flags() & ~Qt.ItemFlag.ItemIsEnabled)
        self.set_name.clear()
        self.set_name.setModified(False)
        self.error.clear()
        self._update()

    def remove_set(self) -> None:
        row = self.chosen_sets.currentRow()
        if row < 0:
            return
        removed = self.sets.pop(row)
        self.chosen_sets.takeItem(row)
        for i in range(self.columns.count()):
            box = self.columns.item(i)
            if box.data(Qt.ItemDataRole.UserRole) in removed.column_ids:
                box.setFlags(box.flags() | Qt.ItemFlag.ItemIsEnabled)
        self._update()

    def _update(self) -> None:
        self.add_set_button.setEnabled(len(checked(self.columns)) >= 2)
        self.remove_set_button.setEnabled(bool(self.sets))

    def build(self) -> SummariseRepeats:
        if not self.sets:
            raise ValueError(tr("Add at least one set of technical repeats."))
        if self.statistic.checkedButton() is None:
            raise ValueError(tr("Choose the mean or the median of the repeats."))
        if self.missing.checkedButton() is None:
            raise ValueError(tr("Choose what happens when a repeat is missing."))
        return SummariseRepeats(
            self.version.dataset_version_id,
            tuple(self.sets),
            RepeatStatistic.MEAN if self.mean.isChecked() else RepeatStatistic.MEDIAN,
            MissingRepeats.USE_PRESENT
            if self.use_present.isChecked()
            else MissingRepeats.REQUIRE_ALL,
            self.note(),
        )
