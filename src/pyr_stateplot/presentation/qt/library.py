"""The project library: a section list for the sidebar and a sortable item table for each section.

Three panes, as in the CloneOne design chosen on 2026-12-11: sections on the left, the
items of the chosen section in a table above the viewer, and the inspector on the right.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QColor, QPainter, QPaintEvent
from PySide6.QtWidgets import QAbstractItemView, QHeaderView, QTreeWidget, QTreeWidgetItem, QWidget

from pyr_stateplot.presentation.qt import icons
from pyr_stateplot.presentation.qt.plain_text import plain
from pyr_stateplot.presentation.texts import tr

IDENTIFIER_ROLE = Qt.ItemDataRole.UserRole


def short_time(iso: str) -> str:
    """'2026-12-12T08:31:44.529Z' → '2026-12-12 08:31 UTC' (the stored times are UTC)."""
    if len(iso) >= 16 and iso[10] == "T":
        return f"{iso[:10]} {iso[11:16]}" + (" UTC" if iso.endswith("Z") else "")
    return iso


class ItemTable(QTreeWidget):
    """Items of one section: Name, Details and a date, sortable by any column.

    The list-style helpers (``count``, ``item``, ``setCurrentRow``, ``identifier_at``)
    keep the window code independent of the table's column layout.
    """

    def __init__(self, title: str, columns: Sequence[str], empty_text: str) -> None:
        super().__init__()
        self.setObjectName("itemTable")
        self.setAccessibleName(title)
        self.title = title
        self.empty_text = empty_text
        self.setColumnCount(len(columns))
        self.setHeaderLabels(list(columns))
        self.setRootIsDecorated(False)
        self.setUniformRowHeights(True)
        self.setAllColumnsShowFocus(True)
        self.setAlternatingRowColors(True)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setTextElideMode(Qt.TextElideMode.ElideRight)
        header = self.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for column in range(1, len(columns)):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.ResizeToContents)
        # Oldest first, as the items were made; any column header re-sorts.
        self.sortByColumn(len(columns) - 1, Qt.SortOrder.AscendingOrder)
        self.setSortingEnabled(True)

    # ---------------------------------------------------------- list-style helpers
    def count(self) -> int:
        return self.topLevelItemCount()

    def item(self, row: int) -> QTreeWidgetItem:
        return self.topLevelItem(row)

    def identifier_at(self, row: int) -> Any:
        return self.topLevelItem(row).data(0, IDENTIFIER_ROLE)

    @staticmethod
    def identifier(item: QTreeWidgetItem) -> Any:
        return item.data(0, IDENTIFIER_ROLE)

    def setCurrentRow(self, row: int) -> None:  # noqa: N802 (the QListWidget name)
        if 0 <= row < self.count():
            self.setCurrentItem(self.topLevelItem(row))
        else:
            self.setCurrentItem(None)
            self.clearSelection()

    def sort_by(self, column: int) -> None:
        """Sort by one column; the other way round when it is sorted by it already."""
        header = self.header()
        same = header.sortIndicatorSection() == column
        down = same and header.sortIndicatorOrder() is Qt.SortOrder.AscendingOrder
        self.sortByColumn(
            column, Qt.SortOrder.DescendingOrder if down else Qt.SortOrder.AscendingOrder
        )

    def add_row(
        self, identifier: Any, values: Sequence[str], sort_keys: Sequence[str] | None = None
    ) -> QTreeWidgetItem:
        """Add one item; ``sort_keys`` sort a column by something other than its text."""
        row = QTreeWidgetItem([str(v) for v in values])
        row.setData(0, IDENTIFIER_ROLE, identifier)
        for column, value in enumerate(values):
            row.setToolTip(column, plain(str(value)))
        if sort_keys is not None:
            for column, key in enumerate(sort_keys):
                row.setData(column, Qt.ItemDataRole.InitialSortOrderRole, key)
        self.addTopLevelItem(row)
        return row

    # ---------------------------------------------------------------- empty state
    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 (Qt override)
        super().paintEvent(event)
        if self.count():
            return
        painter = QPainter(self.viewport())
        painter.setPen(QColor("#5F6570"))
        area = self.viewport().rect().adjusted(16, 12, -16, -12)
        flags = Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap
        painter.drawText(QRect(area), int(flags), self.empty_text)
        painter.end()


class SectionList(QTreeWidget):
    """The sidebar: one row per section with an icon and the number of its items."""

    def __init__(self, sections: Sequence[tuple[str, str]], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("sectionTree")
        self.setAccessibleName(tr("Project sections"))
        self.setColumnCount(2)
        self.setHeaderHidden(True)
        self.setRootIsDecorated(False)
        self.setIndentation(0)
        self.setUniformRowHeights(True)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        header = self.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        for title, icon_name in sections:
            row = QTreeWidgetItem([title, ""])
            row.setIcon(0, icons.icon(icon_name, "#4A4F57", 16))
            row.setTextAlignment(1, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            row.setForeground(1, QColor("#5F6570"))
            self.addTopLevelItem(row)
        rows = sum(self.sizeHintForRow(r) for r in range(self.topLevelItemCount()))
        self.setFixedHeight(rows + 2 * self.frameWidth() + 4)

    def set_count(self, index: int, count: int | None) -> None:
        self.topLevelItem(index).setText(1, "" if not count else str(count))

    def count_text(self, index: int) -> str:
        return self.topLevelItem(index).text(1)

    def current_index(self) -> int:
        item = self.currentItem()
        return self.indexOfTopLevelItem(item) if item is not None else -1

    def select_index(self, index: int) -> None:
        self.setCurrentItem(self.topLevelItem(index))
