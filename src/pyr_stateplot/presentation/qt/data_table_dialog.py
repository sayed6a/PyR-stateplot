"""Data › New Data Table…: type a table into the app (M10 slice 2, ADR-029).

The kind of table decides which columns hold labels and which hold numbers. Cells are
kept exactly as typed or pasted; the dialog lists every reason the table cannot be
stored yet, and Create stays off until there is none. The table is stored by the
dataset service as a preserved original with its checksum.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from pyr_stateplot.application.dataset_service import DatasetService
from pyr_stateplot.application.project_service import ProjectSession
from pyr_stateplot.domain.data_tables import (
    KINDS,
    MAX_REPEATS_PER_GROUP,
    MAX_TYPED_COLUMNS,
    MAX_TYPED_ROWS,
    ColumnKind,
    DataTableDraft,
    ReplicateKind,
    TableColumn,
    TableKind,
    add_column,
    lost_cells,
    rename_group,
    with_repeats,
)
from pyr_stateplot.domain.dataset import DatasetVersionInfo
from pyr_stateplot.domain.errors import ProjectError
from pyr_stateplot.presentation.qt import background
from pyr_stateplot.presentation.qt.plain_text import plain, plain_label
from pyr_stateplot.presentation.texts import tr

STARTING_ROWS = 12
SHOWN_PROBLEMS = 4

_KIND_NAMES = {
    TableKind.GROUPS: lambda: tr("Groups"),
    TableKind.TWO_FACTORS: lambda: tr("Two factors"),
    TableKind.PAIRED: lambda: tr("Paired / before–after"),
    TableKind.XY: lambda: tr("X–Y and time course"),
    TableKind.MEASURED_VARIABLES: lambda: tr("Measured variables"),
    TableKind.BLANK: lambda: tr("Blank"),
}
_KIND_TEXTS = {
    TableKind.GROUPS: lambda: tr(
        "One column for each group; each row in a column is one independent unit."
    ),
    TableKind.TWO_FACTORS: lambda: tr(
        "One row for each unit: its level of each factor and its value."
    ),
    TableKind.PAIRED: lambda: tr(
        "One row for each unit, measured twice: before and after, or left and right."
    ),
    TableKind.XY: lambda: tr(
        "An X column (dose, time, concentration) and one or more Y columns of readings."
    ),
    TableKind.MEASURED_VARIABLES: lambda: tr(
        "One row for each unit and one column for each variable measured on it."
    ),
    TableKind.BLANK: lambda: tr(
        "Columns of your own; a column is stored as numbers when every filled cell is one."
    ),
}
_COLUMN_KIND_NAMES = {
    ColumnKind.LABEL: lambda: tr("text"),
    ColumnKind.VALUE: lambda: tr("numbers"),
    ColumnKind.X: lambda: tr("X, numbers"),
    ColumnKind.FREE: lambda: tr("numbers or text"),
}


class NewDataTableDialog(QDialog):
    def __init__(
        self, service: DatasetService, session: ProjectSession, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("New Data Table"))
        self.setMinimumSize(760, 520)
        self._service = service
        self._session = session
        self._task: background.BackgroundTask | None = None
        self.result_version: DatasetVersionInfo | None = None
        self.kind = TableKind.GROUPS

        self.kinds = QListWidget()
        self.kinds.setAccessibleName(tr("Kind of table"))
        for kind in TableKind:
            item = QListWidgetItem(_KIND_NAMES[kind]())
            item.setData(Qt.ItemDataRole.UserRole, kind.value)
            self.kinds.addItem(item)
        self.kinds.setMaximumWidth(220)
        self.kind_text = plain_label()
        self.kind_text.setWordWrap(True)

        self.dataset_name = QLineEdit(tr("New table"))
        self.dataset_name.setAccessibleName(tr("Dataset name"))
        self.description = QLineEdit()
        self.description.setAccessibleName(tr("Description"))
        self.column_name = QLineEdit()
        self.column_name.setAccessibleName(tr("Name of the selected column"))
        self.repeats = QSpinBox()
        self.repeats.setRange(1, MAX_REPEATS_PER_GROUP)
        self.repeats.setAccessibleName(tr("Replicate columns per group"))
        self.replicate_kind = QComboBox()
        self.replicate_kind.setAccessibleName(tr("What the replicate columns are"))
        self.replicate_kind.addItem(tr("Choose…"), None)
        self.replicate_kind.addItem(
            tr("Separate units: each column its own culture, animal or plant"),
            ReplicateKind.UNITS.value,
        )
        self.replicate_kind.addItem(
            tr("Technical repeats of one unit: wells, repeated readings"),
            ReplicateKind.TECHNICAL.value,
        )

        self.grid = QTableWidget(STARTING_ROWS, 0)
        self.grid.setAccessibleName(tr("Cells of the table"))
        self.grid.setSelectionMode(QAbstractItemView.SelectionMode.ContiguousSelection)
        self.grid.setTabKeyNavigation(False)  # arrows move between cells; Tab leaves (ADR-028)
        self.add_column_button = QPushButton(tr("Add Column"))
        self.remove_column_button = QPushButton(tr("Remove Column"))
        self.add_rows_button = QPushButton(tr("Add 10 Rows"))
        self.problems = plain_label()
        self.problems.setWordWrap(True)
        self.progress = QProgressBar()
        self.progress.setVisible(False)

        buttons = QDialogButtonBox()
        self.create_button = buttons.addButton(
            tr("Create Table"), QDialogButtonBox.ButtonRole.AcceptRole
        )
        self.cancel_button = buttons.addButton(QDialogButtonBox.StandardButton.Cancel)

        names = QFormLayout()
        names.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        names.addRow(tr("Dataset name"), self.dataset_name)
        names.addRow(tr("Description"), self.description)
        names.addRow(tr("Selected column"), self.column_name)
        names.addRow(tr("Replicates per group"), self.repeats)
        names.addRow(tr("Replicate columns are"), self.replicate_kind)
        self._names_form = names
        grid_buttons = QHBoxLayout()
        for button in (self.add_column_button, self.remove_column_button, self.add_rows_button):
            grid_buttons.addWidget(button)
        grid_buttons.addStretch(1)
        left = QVBoxLayout()
        left.addWidget(self.kinds)
        left.addWidget(self.kind_text)
        right = QVBoxLayout()
        right.addLayout(names)
        right.addWidget(self.grid, 1)
        right.addLayout(grid_buttons)
        right.addWidget(self.problems)
        body = QHBoxLayout()
        body.addLayout(left)
        body.addLayout(right, 1)
        layout = QVBoxLayout(self)
        layout.addLayout(body, 1)
        layout.addWidget(self.progress)
        layout.addWidget(buttons)

        self.setTabOrder(self.kinds, self.dataset_name)
        self.setTabOrder(self.dataset_name, self.description)
        self.setTabOrder(self.description, self.column_name)
        self.setTabOrder(self.column_name, self.repeats)
        self.setTabOrder(self.repeats, self.replicate_kind)
        self.setTabOrder(self.replicate_kind, self.grid)
        self.setTabOrder(self.grid, self.add_column_button)
        self.setTabOrder(self.add_column_button, self.remove_column_button)
        self.setTabOrder(self.remove_column_button, self.add_rows_button)

        paste = QShortcut(QKeySequence.StandardKey.Paste, self.grid)
        paste.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        paste.activated.connect(lambda: self.paste())
        clear = QShortcut(QKeySequence.StandardKey.Delete, self.grid)
        clear.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        clear.activated.connect(self.clear_selected)

        self.kinds.currentRowChanged.connect(self._kind_chosen)
        self.grid.itemChanged.connect(lambda _item: self._update())
        self.grid.currentCellChanged.connect(lambda *_: self._show_column())
        self.column_name.textEdited.connect(self._rename_column)
        self.dataset_name.textChanged.connect(lambda _t: self._update())
        self.repeats.valueChanged.connect(self._repeats_chosen)
        self.replicate_kind.currentIndexChanged.connect(lambda _i: self._update())
        self.add_column_button.clicked.connect(self.add_column)
        self.remove_column_button.clicked.connect(self.remove_column)
        self.add_rows_button.clicked.connect(lambda: self.add_rows(10))
        self.create_button.clicked.connect(self.create)
        self.cancel_button.clicked.connect(self._cancel)

        self.kinds.setCurrentRow(0)
        self.kinds.setFocus()

    # -------------------------------------------------------------- the table
    @property
    def busy(self) -> bool:
        return self._task is not None

    def draft(self) -> DataTableDraft:
        """The table as it stands in the grid, every cell as typed."""
        columns = []
        for c in range(self.grid.columnCount()):
            header = self.grid.horizontalHeaderItem(c)
            assert header is not None
            columns.append(
                TableColumn(
                    header.text(), ColumnKind(header.data(_KIND_ROLE)), header.data(_SET_ROLE)
                )
            )
        rows = []
        for r in range(self.grid.rowCount()):
            row = []
            for c in range(self.grid.columnCount()):
                item = self.grid.item(r, c)
                row.append(item.text() if item is not None else "")
            rows.append(tuple(row))
        chosen = self.replicate_kind.currentData()
        replicates = None if chosen is None else ReplicateKind(chosen)
        return DataTableDraft(self.kind, tuple(columns), tuple(rows), replicates)

    def _show(self, draft: DataTableDraft) -> None:
        self.grid.blockSignals(True)
        try:
            self.grid.clear()
            self.grid.setColumnCount(len(draft.columns))
            self.grid.setRowCount(max(len(draft.rows), STARTING_ROWS))
            for c, column in enumerate(draft.columns):
                self.grid.setHorizontalHeaderItem(c, _header(column))
            for r, row in enumerate(draft.rows):
                for c, cell in enumerate(row):
                    if cell:
                        self.grid.setItem(r, c, QTableWidgetItem(cell))
        finally:
            self.grid.blockSignals(False)
        if self.grid.currentColumn() < 0 and self.grid.columnCount():
            self.grid.setCurrentCell(0, 0)
        groups = self.kind is TableKind.GROUPS
        self._names_form.setRowVisible(self.repeats, groups)
        self._names_form.setRowVisible(self.replicate_kind, bool(draft.replicate_sets()))
        self.repeats.blockSignals(True)
        self.repeats.setValue(draft.repeats_per_group())
        self.repeats.blockSignals(False)
        self._show_column()
        self._update()

    def _repeats_chosen(self, repeats: int) -> None:
        draft = self.draft()
        if self.kind is not TableKind.GROUPS or repeats == draft.repeats_per_group():
            return
        if lost_cells(draft, repeats) and not self.confirm_discard(
            tr("Fewer replicate columns drop the cells typed in the columns that go.")
        ):
            self.repeats.blockSignals(True)
            self.repeats.setValue(draft.repeats_per_group())
            self.repeats.blockSignals(False)
            return
        self._show(with_repeats(draft, repeats))

    def _kind_chosen(self, row: int) -> None:
        if row < 0:
            return
        kind = TableKind(self.kinds.item(row).data(Qt.ItemDataRole.UserRole))
        if kind is self.kind and self.grid.columnCount():
            return
        if any(any(r) for r in self.draft().rows) and not self.confirm_discard():
            self.kinds.blockSignals(True)
            self.kinds.setCurrentRow(list(TableKind).index(self.kind))
            self.kinds.blockSignals(False)
            return
        self.kind = kind
        self.kind_text.setText(_KIND_TEXTS[kind]())
        self.replicate_kind.setCurrentIndex(0)  # chosen again for the new table, never kept
        self._show(DataTableDraft.starting(kind, STARTING_ROWS))

    def confirm_discard(self, text: str | None = None) -> bool:
        """Asked before typed cells are dropped; tests replace it."""
        answer = QMessageBox.question(
            self,
            tr("Drop typed cells?"),
            plain(
                text
                or tr("Another kind of table starts empty. The cells typed so far are not kept.")
            ),
        )
        return answer == QMessageBox.StandardButton.Yes

    def add_column(self) -> None:
        draft = self.draft()
        if KINDS[self.kind].new_column is None or len(draft.columns) >= MAX_TYPED_COLUMNS:
            return
        self._show(add_column(draft))
        self.grid.setCurrentCell(max(self.grid.currentRow(), 0), self.grid.columnCount() - 1)

    def _members(self, column: int) -> list[int]:
        """The columns removed with ``column``: its whole group of replicates in a Groups table."""
        header = self.grid.horizontalHeaderItem(column)
        group = header.data(_SET_ROLE) if header is not None else None
        if group is None or self.kind is not TableKind.GROUPS:
            return [column]
        return [
            c
            for c in range(self.grid.columnCount())
            if (h := self.grid.horizontalHeaderItem(c)) and h.data(_SET_ROLE) == group
        ]

    def _removable(self, column: int) -> bool:
        info = KINDS[self.kind]
        if info.new_column is None or column < 0:
            return False
        header = self.grid.horizontalHeaderItem(column)
        added = [
            c
            for c in range(self.grid.columnCount())
            if (h := self.grid.horizontalHeaderItem(c)) and h.data(_KIND_ROLE) == info.added_kind
        ]
        return (
            header is not None
            and header.data(_KIND_ROLE) == info.added_kind
            and len(added) > len(self._members(column))
        )

    def remove_column(self) -> None:
        column = self.grid.currentColumn()
        if self._removable(column):
            for member in reversed(self._members(column)):
                self.grid.removeColumn(member)
            self._show(self.draft())  # the question about replicates may no longer apply

    def add_rows(self, count: int) -> None:
        self.grid.setRowCount(min(self.grid.rowCount() + count, MAX_TYPED_ROWS + 1))

    def _show_column(self) -> None:
        column = self.grid.currentColumn()
        header = self.grid.horizontalHeaderItem(column) if column >= 0 else None
        self.column_name.setEnabled(header is not None)
        group = header.data(_SET_ROLE) if header is not None else None
        if group is not None and self.kind is TableKind.GROUPS:
            self.column_name.setText(group)  # the name of the whole group of replicates
        else:
            self.column_name.setText(header.text() if header is not None else "")
        self.remove_column_button.setEnabled(self._removable(column))
        can_add = KINDS[self.kind].new_column is not None
        self.add_column_button.setEnabled(can_add and self.grid.columnCount() < MAX_TYPED_COLUMNS)

    def _rename_column(self, text: str) -> None:
        column = self.grid.currentColumn()
        header = self.grid.horizontalHeaderItem(column) if column >= 0 else None
        if header is None:
            return
        if header.data(_SET_ROLE) is not None and self.kind is TableKind.GROUPS:
            renamed = rename_group(self.draft(), column, text.strip())
            for c, new in enumerate(renamed.columns):
                item = self.grid.horizontalHeaderItem(c)
                if item is not None:
                    item.setText(new.name)
                    item.setData(_SET_ROLE, new.replicate_set)
        else:
            header.setText(text.strip())
        self._update()

    def clear_selected(self) -> None:
        for item in self.grid.selectedItems():
            item.setText("")

    def paste(self, text: str | None = None) -> bool:
        """Paste tab-separated cells from the current cell, as they are; rows are added."""
        if text is None:
            from PySide6.QtGui import QGuiApplication

            text = QGuiApplication.clipboard().text()
        lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
        if lines and lines[-1] == "":
            lines.pop()  # spreadsheets end copied text with a line break
        if not lines:
            return False
        top, left = max(self.grid.currentRow(), 0), max(self.grid.currentColumn(), 0)
        width = max(len(line.split("\t")) for line in lines)
        while left + width > self.grid.columnCount():
            if KINDS[self.kind].new_column is None or self.grid.columnCount() >= MAX_TYPED_COLUMNS:
                self.problems.setText(
                    tr(
                        "The pasted cells reach beyond the columns of this table; "
                        "nothing was pasted."
                    )
                )
                return False
            self.add_column()
        if top + len(lines) > MAX_TYPED_ROWS:
            self.problems.setText(
                tr(
                    "A typed table can have at most {rows:,} rows; nothing was pasted.",
                    rows=MAX_TYPED_ROWS,
                )
            )
            return False
        if top + len(lines) > self.grid.rowCount():
            self.grid.setRowCount(top + len(lines))
        self.grid.blockSignals(True)
        try:
            for r, line in enumerate(lines):
                for c, cell in enumerate(line.split("\t")):
                    self.grid.setItem(top + r, left + c, QTableWidgetItem(cell))
        finally:
            self.grid.blockSignals(False)
        self._update()
        return True

    # ----------------------------------------------------------------- saving
    def _update(self) -> None:
        draft = self.draft()
        problems = draft.problems()
        if not self.dataset_name.text().strip():
            problems.insert(0, tr("Enter a dataset name"))
        if problems:
            shown = problems[:SHOWN_PROBLEMS]
            if len(problems) > SHOWN_PROBLEMS:
                shown.append(tr("… and {more} more", more=len(problems) - SHOWN_PROBLEMS))
            self.problems.setText("\n".join(shown))
        else:
            rows = len(draft.filled_rows())
            self.problems.setText(
                tr("Ready: {rows} rows × {columns} columns.", rows=rows, columns=len(draft.columns))
            )
        self.create_button.setEnabled(not problems and not self.busy)

    def create(self) -> None:
        if self.busy:
            return
        draft = self.draft()
        name, description = self.dataset_name.text(), self.description.text().strip() or None
        task = background.BackgroundTask(
            lambda progress, cancel: self._service.create_data_table(
                self._session, draft, name, description, progress=progress, cancel=cancel
            )
        )
        task.signals.progress.connect(self._on_progress)
        task.signals.succeeded.connect(self._on_created)
        task.signals.failed.connect(self._on_failed)
        self._task = task
        self._set_running(True)
        background.start(task)

    def _set_running(self, running: bool) -> None:
        self.progress.setVisible(running)
        self.progress.setValue(0)
        for widget in (self.kinds, self.grid, self.dataset_name, self.description):
            widget.setEnabled(not running)
        self._update()

    def _on_progress(self, _label: str, fraction: object) -> None:
        if isinstance(fraction, float):
            self.progress.setValue(int(fraction * 100))

    def _on_created(self, version: DatasetVersionInfo) -> None:
        self._task = None
        self.result_version = version
        self._set_running(False)
        self.accept()

    def _on_failed(self, exc: BaseException) -> None:
        self._task = None
        self._set_running(False)
        action = getattr(exc, "user_action", None) if isinstance(exc, ProjectError) else None
        self.problems.setText(
            tr("The table was not stored: {exc}", exc=exc) + (f" — {action}" if action else "")
        )

    def _cancel(self) -> None:
        if self._task is not None:
            self._task.cancel()
            return
        self.reject()


_KIND_ROLE = Qt.ItemDataRole.UserRole + 1
_SET_ROLE = Qt.ItemDataRole.UserRole + 2


def _header(column: TableColumn) -> QTableWidgetItem:
    item = QTableWidgetItem(column.name)
    item.setData(_KIND_ROLE, column.kind.value)
    item.setData(_SET_ROLE, column.replicate_set)
    item.setToolTip(plain(_COLUMN_KIND_NAMES[column.kind]()))
    return item
