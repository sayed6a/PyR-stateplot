"""Edit the levels of a categorical column: which values are allowed, and their order.

The order matters for ordinal columns (lowest first). Values found in the preview are
offered, but only the first rows were read, so the list may be incomplete; a value
outside the levels stops the import with the rows listed, so nothing is lost silently.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from pyr_stateplot.presentation.qt.plain_text import plain_label
from pyr_stateplot.presentation.texts import tr

_NUMBER = re.compile(r"^[+-]?[0-9]+(\.[0-9]+)?$")


def natural_order(values: Iterable[str]) -> list[str]:
    """Distinct values, numbers by size first, then text alphabetically."""

    def key(value: str) -> tuple[int, float, str]:
        if _NUMBER.match(value):
            return (0, float(value), value)
        return (1, 0.0, value.casefold())

    return sorted(dict.fromkeys(values), key=key)


class LevelsDialog(QDialog):
    def __init__(
        self,
        column: str,
        levels: Sequence[str] | None,
        found: Sequence[str],
        *,
        preview_rows: int,
        ordinal: bool,
        parent: QWidget | None = None,
        intro: str | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Levels of {column}", column=column))
        self.setMinimumSize(420, 420)
        self._found = list(found)
        order_note = (
            tr("Order them from lowest to highest: the order is part of an ordinal measurement.")
            if ordinal
            else tr("Only these values will be accepted.")
        )
        text = intro or (
            tr(
                "Values in the first {preview_rows} preview rows: {n_found}. Rows after "
                "those were not read, so add any level they use; a value that is not listed "
                "stops the import and the rows are shown.",
                preview_rows=preview_rows,
                n_found=len(self._found),
            )
        )
        intro_label = plain_label(f"{order_note} {text}")
        intro_label.setWordWrap(True)
        self.list = QListWidget()
        self.list.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.list.setAccessibleName(tr("Levels, in order"))
        for value in levels if levels is not None else natural_order(self._found):
            self.add_level(value)

        self.entry = QLineEdit()
        self.entry.setPlaceholderText(tr("New level"))
        self.entry.setAccessibleName(tr("New level"))
        self.entry.returnPressed.connect(self._add_typed)
        add = QPushButton(tr("Add"))
        add.clicked.connect(self._add_typed)
        entry_row = QHBoxLayout()
        entry_row.addWidget(self.entry, 1)
        entry_row.addWidget(add)

        up, down, remove, refill = (
            QPushButton(tr("Move Up")),
            QPushButton(tr("Move Down")),
            QPushButton(tr("Remove")),
            QPushButton(tr("Use Preview Values")),
        )
        up.clicked.connect(lambda: self.move(-1))
        down.clicked.connect(lambda: self.move(1))
        remove.clicked.connect(self.remove_selected)
        refill.clicked.connect(self.use_preview_values)
        side = QVBoxLayout()
        for button in (up, down, remove, refill):
            side.addWidget(button)
        side.addStretch(1)
        body = QHBoxLayout()
        body.addWidget(self.list, 1)
        body.addLayout(side)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(intro_label)
        layout.addLayout(body, 1)
        layout.addLayout(entry_row)
        layout.addWidget(buttons)

    def levels(self) -> tuple[str, ...]:
        return tuple(self.list.item(i).text() for i in range(self.list.count()))

    def add_level(self, value: str) -> bool:
        text = value.strip()
        if not text or text in self.levels():
            return False
        item = QListWidgetItem(text)
        item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsDropEnabled)
        self.list.addItem(item)
        return True

    def _add_typed(self) -> None:
        if self.add_level(self.entry.text()):
            self.entry.clear()

    def move(self, step: int) -> None:
        row = self.list.currentRow()
        target = row + step
        if row < 0 or not 0 <= target < self.list.count():
            return
        item = self.list.takeItem(row)
        self.list.insertItem(target, item)
        self.list.setCurrentRow(target)

    def remove_selected(self) -> None:
        row = self.list.currentRow()
        if row >= 0:
            self.list.takeItem(row)

    def use_preview_values(self) -> None:
        self.list.clear()
        for value in natural_order(self._found):
            self.add_level(value)
