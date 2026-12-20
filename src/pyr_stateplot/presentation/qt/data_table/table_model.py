"""Qt table models. Cells are produced on demand; no widget is created per cell."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QPersistentModelIndex, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QFont

from pyr_stateplot.application.table_window import RowWindowCache, cell_text
from pyr_stateplot.domain.dataset import NUMERIC_TYPES, ColumnInfo, DataType
from pyr_stateplot.domain.operations import parse_cell_text, value_text
from pyr_stateplot.presentation.qt.plain_text import plain
from pyr_stateplot.presentation.texts import tr

MISSING_TEXT = "NA"
MISSING_TOOLTIP = tr("Missing value: a blank cell or a declared missing-value token in the source")
TYPE_LABELS = {
    DataType.STRING: tr("text"),
    DataType.INT64: tr("whole number (int64)"),
    DataType.FLOAT64: tr("decimal number (float64)"),
    DataType.BOOLEAN: tr("TRUE/FALSE"),
    DataType.DATE: tr("date"),
    DataType.DATETIME: tr("date and time (no time zone)"),
}

Index = QModelIndex | QPersistentModelIndex
_ROOT = QModelIndex()


def format_value(value: object) -> str:
    text = cell_text(value)
    return MISSING_TEXT if text is None else text


class DatasetTableModel(QAbstractTableModel):
    """A stored dataset version served through a :class:`RowWindowCache`.

    The model can show the rows in another order or a subset of them (a *view*: the
    stored data are unchanged) and can hold *pending* cell values, shown highlighted
    until they are saved as a new version or discarded. Row headers always show the
    stored row number, so a sorted or filtered view never hides where a row is.
    """

    edit_requested = Signal(object)  # list of (row, column, value) from a typed edit
    edit_refused = Signal(str)

    def __init__(self, parent: Any = None) -> None:
        super().__init__(parent)
        self._cache: RowWindowCache | None = None
        self._columns: tuple[ColumnInfo, ...] = ()
        self._order: list[int] | None = None
        self._positions: dict[int, int] | None = None
        self._pending: dict[tuple[int, int], object] = {}
        self.editable = False
        self._missing_brush = QBrush(QColor(128, 128, 128))
        self._missing_font = QFont()
        self._missing_font.setItalic(True)
        self._pending_brush = QBrush(QColor(255, 236, 179))

    @property
    def cache(self) -> RowWindowCache | None:
        return self._cache

    @property
    def columns(self) -> tuple[ColumnInfo, ...]:
        return self._columns

    def set_source(
        self, cache: RowWindowCache | None, columns: tuple[ColumnInfo, ...] = ()
    ) -> None:
        self.beginResetModel()
        old, self._cache = self._cache, cache
        self._columns = columns
        self._order = self._positions = None
        self._pending = {}
        self.editable = False
        self.endResetModel()
        if old is not None and old is not cache:
            old.close()

    # ------------------------------------------------------------------- view
    @property
    def order(self) -> list[int] | None:
        return self._order

    def set_order(self, order: list[int] | None) -> None:
        """Show these stored rows, in this order (None: every row in stored order)."""
        self.beginResetModel()
        self._order = None if order is None else list(order)
        self._positions = None if order is None else {r: i for i, r in enumerate(self._order)}
        self.endResetModel()

    def stored_row(self, view_row: int) -> int:
        return view_row if self._order is None else self._order[view_row]

    def view_row(self, stored_row: int) -> int | None:
        if self._positions is None:
            return stored_row
        return self._positions.get(stored_row)

    # ---------------------------------------------------------------- pending
    @property
    def pending(self) -> dict[tuple[int, int], object]:
        """Unsaved values by (stored row, column)."""
        return dict(self._pending)

    def stored_value(self, row: int, column: int) -> object:
        assert self._cache is not None
        return self._cache.value(row, column)

    def value(self, row: int, column: int) -> object:
        """The value shown for a stored cell: pending if there is one."""
        key = (row, column)
        return self._pending[key] if key in self._pending else self.stored_value(row, column)

    def set_values(self, changes: list[tuple[int, int, object]]) -> None:
        """Set pending values by stored row; a value equal to the stored one clears it."""
        for row, column, value in changes:
            stored = self.stored_value(row, column)
            if value == stored and type(value) is type(stored):
                self._pending.pop((row, column), None)
            else:
                self._pending[(row, column)] = value
            view = self.view_row(row)
            if view is not None:
                index = self.index(view, column)
                self.dataChanged.emit(index, index)

    def clear_pending(self) -> None:
        self.beginResetModel()
        self._pending = {}
        self.endResetModel()

    def parse(self, text: str, column: int) -> object:
        """The typed value of ``text`` for a column; raises ValueError naming the column."""
        return parse_cell_text(text, self._columns[column])

    def text(self, row: int, column: int) -> str:
        """Plain text of a stored cell as copied: the shown value, empty when missing."""
        return value_text(self.value(row, column))

    # ---------------------------------------------------------------- Qt API
    def rowCount(self, parent: Index = _ROOT) -> int:  # noqa: N802 (Qt API)
        if parent.isValid() or self._cache is None:
            return 0
        return self._cache.row_count if self._order is None else len(self._order)

    def columnCount(self, parent: Index = _ROOT) -> int:  # noqa: N802 (Qt API)
        return 0 if parent.isValid() or self._cache is None else self._cache.column_count

    def data(self, index: Index, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        if not index.isValid() or self._cache is None:
            return None
        row, column = self.stored_row(index.row()), index.column()
        key = (row, column)
        is_pending = key in self._pending
        value = self._pending[key] if is_pending else self._cache.value(row, column)
        if role == Qt.ItemDataRole.DisplayRole:
            return format_value(value)
        if role == Qt.ItemDataRole.EditRole:
            return value_text(value)
        if is_pending:
            if role == Qt.ItemDataRole.BackgroundRole:
                return self._pending_brush
            if role == Qt.ItemDataRole.ToolTipRole:
                was = format_value(self._cache.value(row, column))
                return plain(tr("Changed, not saved yet (was {was})", was=was))
        if value is None:
            if role == Qt.ItemDataRole.ForegroundRole:
                return self._missing_brush
            if role == Qt.ItemDataRole.FontRole:
                return self._missing_font
            if role == Qt.ItemDataRole.ToolTipRole:
                return MISSING_TOOLTIP
        if role == Qt.ItemDataRole.TextAlignmentRole:
            if self._cache.data_types[column] in NUMERIC_TYPES:
                return int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        return None

    def setData(  # noqa: N802 (Qt API)
        self, index: Index, value: Any, role: int = Qt.ItemDataRole.EditRole
    ) -> bool:
        if role != Qt.ItemDataRole.EditRole or not index.isValid() or not self.editable:
            return False
        try:
            typed = self.parse(str(value), index.column())
        except ValueError as exc:
            self.edit_refused.emit(str(exc))
            return False
        self.edit_requested.emit([(self.stored_row(index.row()), index.column(), typed)])
        return True

    def headerData(  # noqa: N802 (Qt API)
        self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole
    ) -> Any:
        if self._cache is None:
            return None
        if orientation == Qt.Orientation.Horizontal:
            if role == Qt.ItemDataRole.DisplayRole:
                return self._cache.column_names[section]
            if role == Qt.ItemDataRole.ToolTipRole:
                name = self._cache.column_names[section]
                return plain(f"{name}: {TYPE_LABELS[self._cache.data_types[section]]}")
        elif role == Qt.ItemDataRole.DisplayRole:
            return str(self.stored_row(section) + 1)
        return None

    def flags(self, index: Index) -> Qt.ItemFlag:
        if not index.isValid():
            return Qt.ItemFlag.NoItemFlags
        flags = Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable
        if self.editable:
            flags |= Qt.ItemFlag.ItemIsEditable
        return flags


class TextRowsModel(QAbstractTableModel):
    """Raw text of the first rows of a source file, shown in the import preview."""

    def __init__(self, parent: Any = None) -> None:
        super().__init__(parent)
        self._headers: list[str] = []
        self._rows: tuple[tuple[str, ...], ...] = ()

    def set_rows(self, headers: list[str], rows: tuple[tuple[str, ...], ...]) -> None:
        self.beginResetModel()
        self._headers, self._rows = headers, rows
        self.endResetModel()

    def rowCount(self, parent: Index = _ROOT) -> int:  # noqa: N802 (Qt API)
        return 0 if parent.isValid() else len(self._rows)

    def columnCount(self, parent: Index = _ROOT) -> int:  # noqa: N802 (Qt API)
        return 0 if parent.isValid() else len(self._headers)

    def data(self, index: Index, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        if index.isValid() and role == Qt.ItemDataRole.DisplayRole:
            return self._rows[index.row()][index.column()]
        return None

    def headerData(  # noqa: N802 (Qt API)
        self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole
    ) -> Any:
        if role != Qt.ItemDataRole.DisplayRole:
            return None
        if orientation == Qt.Orientation.Horizontal:
            return self._headers[section]
        return str(section + 1)
