"""The dataset view: browse, sort, filter and search a version, and edit its cells.

Edits are held as pending values (highlighted, undoable) until they are saved together
as a new version with an optional reason; the stored version never changes (ADR-018).
Sorting, filtering and searching are views only. Only the latest version of a dataset
can be edited, so each dataset's history stays a line.
"""

from __future__ import annotations

import html
from typing import Any

from PySide6.QtCore import QItemSelection, QItemSelectionModel, QPoint, Qt, Signal
from PySide6.QtGui import QAction, QGuiApplication, QKeySequence, QUndoCommand, QUndoStack
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from pyr_stateplot.application.dataset_service import DatasetService
from pyr_stateplot.application.project_service import ProjectSession
from pyr_stateplot.application.table_window import RowWindowCache
from pyr_stateplot.domain.dataset import DatasetVersionInfo
from pyr_stateplot.domain.errors import ProjectError
from pyr_stateplot.domain.operations import CellEdit, EditCells, RowCondition
from pyr_stateplot.presentation.qt import background
from pyr_stateplot.presentation.qt.data_table.table_model import DatasetTableModel
from pyr_stateplot.presentation.qt.data_table.table_view import DataTableView
from pyr_stateplot.presentation.qt.plain_text import plain_label, rich_label
from pyr_stateplot.presentation.texts import tr

_STORED = object()  # an undo entry meaning "no pending value"
SHOWN_PROBLEMS = 5
SORT_LABELS = (tr("Sort Ascending"), tr("Sort Descending"), tr("Show Stored Order"))


def problem_text(exc: BaseException) -> str:
    """The message of an error with its listed problems and the suggested action."""
    if not isinstance(exc, ProjectError):
        return str(exc)
    lines = [exc.message]
    problems = list(getattr(exc, "problems", []) or [])
    lines += [f"• {p}" for p in problems[:SHOWN_PROBLEMS] if p != exc.message]
    if len(problems) > SHOWN_PROBLEMS:
        lines.append(tr("• … and {more} more", more=len(problems) - SHOWN_PROBLEMS))
    if exc.user_action:
        lines.append(exc.user_action)
    return "\n".join(lines)


class SetCellsCommand(QUndoCommand):
    """Pending values for some cells; undo restores what was pending before."""

    def __init__(
        self, model: DatasetTableModel, changes: list[tuple[int, int, object]], text: str
    ) -> None:
        super().__init__(text)
        self._model = model
        self._changes = changes
        pending = model.pending
        self._before = [(r, c, pending.get((r, c), _STORED)) for r, c, _ in changes]

    def redo(self) -> None:
        self._model.set_values(self._changes)

    def undo(self) -> None:
        self._model.set_values(
            [
                (r, c, self._model.stored_value(r, c) if before is _STORED else before)
                for r, c, before in self._before
            ]
        )


class DataStudio(QWidget):
    changed = Signal()  # pending edits, view or selection changed: refresh the actions
    saved = Signal(object)  # the new DatasetVersionInfo after edits were saved
    details_requested = Signal(str)  # column ID whose details the user wants to edit
    version_chosen = Signal(str)  # another version of the same dataset was picked

    def __init__(self, datasets: DatasetService, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._datasets = datasets
        self._session: ProjectSession | None = None
        self.version: DatasetVersionInfo | None = None
        self.latest = False
        self._sort: tuple[str, bool] | None = None
        self._filter: tuple[RowCondition, ...] | None = None
        self._matches: list[tuple[int, int]] = []
        self._match = -1
        self._task: background.BackgroundTask | None = None
        self.undo_stack = QUndoStack(self)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        self.table_title = plain_label(tr("No dataset selected"))
        self.table_title.setObjectName("viewTitle")
        self.table_title.setWordWrap(True)
        self.version_box = QComboBox()
        self.version_box.setAccessibleName(tr("Version"))
        self.version_box.setToolTip(tr("Every version is kept; earlier ones are read-only"))
        self.version_box.activated.connect(self._version_picked)
        self.version_box.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        heading = QHBoxLayout()
        heading.addWidget(self.table_title, 1)
        heading.addWidget(self.version_box)
        self.table_state = rich_label()
        self.table_state.setWordWrap(True)
        layout.addLayout(heading)
        layout.addWidget(self.table_state)

        tools = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText(tr("Find in this version…"))
        self.search.setAccessibleName(tr("Find in this version"))
        self.search.setClearButtonEnabled(True)
        self.search.setMinimumWidth(220)
        self.search.returnPressed.connect(lambda: self.find(self.search.text()))
        self.previous_button = QPushButton(tr("Previous"))
        self.previous_button.clicked.connect(lambda: self.find(self.search.text(), forward=False))
        self.next_button = QPushButton(tr("Next"))
        self.next_button.clicked.connect(lambda: self.find(self.search.text()))
        self.match_label = QLabel("")
        self.view_label = plain_label()
        self.clear_view_button = QPushButton(tr("Show all rows"))
        self.clear_view_button.clicked.connect(self.clear_view)
        for widget in (self.search, self.previous_button, self.next_button, self.match_label):
            tools.addWidget(widget)
        tools.addStretch(1)
        tools.addWidget(self.view_label)
        tools.addWidget(self.clear_view_button)
        layout.addLayout(tools)

        self.table_model = DatasetTableModel(self)
        self.table_model.edit_requested.connect(lambda c: self.apply(c, tr("Edit cell")))
        self.table_model.edit_refused.connect(self._refused)
        self.table_view = DataTableView()
        self.table_view.setModel(self.table_model)
        self.table_view.setAccessibleName(tr("Data"))
        header = self.table_view.horizontalHeader()
        header.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        header.customContextMenuRequested.connect(self._header_menu)
        self.table_view.selectionModel().selectionChanged.connect(lambda *_: self.changed.emit())
        layout.addWidget(self.table_view, 1)

        bar = QHBoxLayout()
        self.pending_label = QLabel("")
        self.save_button = QPushButton(tr("Save as New Version…"))
        self.save_button.clicked.connect(self.ask_save)
        self.discard_button = QPushButton(tr("Discard Changes"))
        self.discard_button.clicked.connect(self.discard)
        bar.addWidget(self.pending_label, 1)
        bar.addWidget(self.save_button)
        bar.addWidget(self.discard_button)
        layout.addLayout(bar)

        self.undo_action = self.undo_stack.createUndoAction(self, tr("&Undo"))
        self.undo_action.setShortcut(QKeySequence(QKeySequence.StandardKey.Undo))
        self.redo_action = self.undo_stack.createRedoAction(self, tr("&Redo"))
        self.redo_action.setShortcut(QKeySequence(QKeySequence.StandardKey.Redo))
        self.copy_action = self._action(tr("&Copy"), QKeySequence.StandardKey.Copy, self.copy)
        self.paste_action = self._action(tr("&Paste"), QKeySequence.StandardKey.Paste, self.paste)
        self.missing_action = self._action(
            tr("Set to &Missing"), QKeySequence.StandardKey.Delete, self.set_missing
        )
        self.missing_action.setShortcuts(
            [QKeySequence(QKeySequence.StandardKey.Delete), QKeySequence(Qt.Key.Key_Backspace)]
        )
        self.find_action = self._action(
            tr("&Find…"), QKeySequence.StandardKey.Find, self.focus_find
        )
        for action in (self.copy_action, self.paste_action, self.missing_action):
            self.table_view.addAction(action)
            action.setShortcutContext(Qt.ShortcutContext.WidgetShortcut)
        self.sort_actions = [QAction(text, self) for text in SORT_LABELS]
        for action, descending in zip(self.sort_actions, (False, True, None), strict=True):
            action.triggered.connect(lambda _on=False, d=descending: self.sort_current(d))
        self.addAction(self.find_action)
        self.find_action.setShortcutContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self.undo_stack.indexChanged.connect(lambda _i: self._refresh())
        self._refresh()

    def _action(self, text: str, key: QKeySequence.StandardKey, slot: Any) -> QAction:
        action = QAction(text, self)
        action.setShortcut(QKeySequence(key))
        action.triggered.connect(lambda: slot())
        return action

    # ------------------------------------------------------------------ show
    @property
    def dirty(self) -> bool:
        return bool(self.table_model.pending)

    @property
    def busy(self) -> bool:
        return self._task is not None

    def set_versions(self, versions: list[tuple[str, str]], current: str) -> None:
        """Fill the version picker with (version ID, label) pairs, oldest first."""
        self.version_box.blockSignals(True)
        self.version_box.clear()
        for version_id, label in versions:
            self.version_box.addItem(label, version_id)
        self.version_box.setCurrentIndex(max(0, self.version_box.findData(current)))
        self.version_box.setVisible(len(versions) > 1)
        self.version_box.blockSignals(False)

    def _version_picked(self, index: int) -> None:
        version_id = self.version_box.itemData(index)
        if self.version is not None and version_id != self.version.dataset_version_id:
            self.version_chosen.emit(version_id)

    def clear(self) -> None:
        self.version_box.clear()
        self.version_box.setVisible(False)
        self.table_model.set_source(None)
        self.undo_stack.clear()
        self.version = None
        self.latest = False
        self._sort = self._filter = None
        self._matches, self._match = [], -1
        self.table_title.setText(tr("No dataset selected"))
        self.table_state.setText("")
        self._refresh()

    def show_version(
        self, session: ProjectSession, version: DatasetVersionInfo, latest: bool
    ) -> None:
        """Show ``version``; raises ProjectError if its file cannot be read."""
        reader = self._datasets.open_table(session, version.dataset_version_id)
        self._session = session
        self.undo_stack.clear()
        self.table_model.set_source(RowWindowCache(reader), version.columns)
        self.version = version
        self.latest = latest
        self.table_model.editable = latest
        self.table_view.setEditTriggers(
            QAbstractItemView.EditTrigger.DoubleClicked
            | QAbstractItemView.EditTrigger.EditKeyPressed
            | QAbstractItemView.EditTrigger.AnyKeyPressed
            if latest
            else QAbstractItemView.EditTrigger.NoEditTriggers
        )
        self._sort = self._filter = None
        self._matches, self._match = [], -1
        self.match_label.setText("")
        self.table_state.setText(
            tr("Edit cells, then save them as a new version; this version never changes.")
            if latest
            else tr(
                "Read-only: version {version_number} is not the latest version "
                "of this dataset. Earlier versions are kept unchanged.",
                version_number=version.version_number,
            )
        )
        self._refresh()

    def _refresh(self) -> None:
        count = len(self.table_model.pending)
        self.pending_label.setText(
            tr("{count} changed cell(s), not saved yet", count=count) if count else ""
        )
        for widget in (self.pending_label, self.save_button, self.discard_button):
            widget.setVisible(bool(count))
        self.save_button.setEnabled(bool(count) and not self.busy)
        self.discard_button.setEnabled(bool(count) and not self.busy)
        for action in self.sort_actions[:2]:
            action.setEnabled(self.version is not None)
        self.sort_actions[2].setEnabled(self.table_model.order is not None)
        has_data = self.version is not None
        self.copy_action.setEnabled(has_data)
        editable = has_data and self.latest and not self.busy
        self.paste_action.setEnabled(editable)
        self.missing_action.setEnabled(editable)
        for widget in (self.search, self.previous_button, self.next_button):
            widget.setEnabled(has_data)
        model = self.table_model
        if model.order is None:
            self.view_label.setText("")
        else:
            parts = []
            if self._filter:
                parts.append(
                    tr(
                        "{n_order:,} of {row_count:,} rows",
                        n_order=len(model.order),
                        row_count=model.cache.row_count,
                    )
                )
            if self._sort:
                name = self._column_name(self._sort[0])
                parts.append(
                    tr(
                        "sorted by {name} {direction}",
                        name=name,
                        direction="↓" if self._sort[1] else "↑",
                    )
                )
            self.view_label.setText(tr("View only: ") + ", ".join(parts))
        self.clear_view_button.setVisible(model.order is not None)
        self.changed.emit()

    def _column_name(self, column_id: str) -> str:
        assert self.version is not None
        return next(c.name for c in self.version.columns if c.column_id == column_id)

    def _refused(self, message: str) -> None:
        self.table_state.setText(f"<span style='color:#b00020'>{html.escape(message)}</span>")

    # ----------------------------------------------------------------- edits
    def apply(self, changes: list[tuple[int, int, object]], label: str) -> bool:
        """Set pending values (by stored row) as one undoable step."""
        if not changes or not self.latest or self.busy:
            return False
        self.undo_stack.push(SetCellsCommand(self.table_model, changes, label))
        return True

    def _selected_cells(self) -> list[tuple[int, int]]:
        """(stored row, column) of the selected cells, in view order."""
        indexes = self.table_view.selectionModel().selectedIndexes()
        cells = sorted((i.row(), i.column()) for i in indexes)
        return [(self.table_model.stored_row(r), c) for r, c in cells]

    def set_missing(self) -> bool:
        cells = self._selected_cells()
        return self.apply([(r, c, None) for r, c in cells], tr("Set to missing"))

    def copy(self) -> str:
        """Copy the selection as tab-separated text (missing values as empty cells)."""
        indexes = self.table_view.selectionModel().selectedIndexes()
        if not indexes:
            return ""
        rows = sorted({i.row() for i in indexes})
        columns = sorted({i.column() for i in indexes})
        chosen = {(i.row(), i.column()) for i in indexes}
        model = self.table_model
        lines = []
        for view_row in rows:
            stored = model.stored_row(view_row)
            lines.append(
                "\t".join(model.text(stored, c) if (view_row, c) in chosen else "" for c in columns)
            )
        text = "\n".join(lines)
        QGuiApplication.clipboard().setText(text)
        return text

    def paste(self, text: str | None = None) -> bool:
        """Paste tab-separated text from the current cell; all cells convert, or none do."""
        if text is None:
            text = QGuiApplication.clipboard().text()
        current = self.table_view.currentIndex()
        if not text or not current.isValid() or not self.latest:
            return False
        lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
        if lines and lines[-1] == "":
            lines.pop()  # spreadsheets end copied text with a line break
        model = self.table_model
        if current.row() + len(lines) > model.rowCount() or any(
            current.column() + len(line.split("\t")) > model.columnCount() for line in lines
        ):
            self._refused(tr("The pasted cells reach beyond the table; nothing was pasted."))
            return False
        changes, problems = [], []
        for offset, line in enumerate(lines):
            stored = model.stored_row(current.row() + offset)
            for step, cell in enumerate(line.split("\t")):
                column = current.column() + step
                try:
                    changes.append((stored, column, model.parse(cell, column)))
                except ValueError as exc:
                    problems.append(tr("row {number}: {exc}", number=stored + 1, exc=exc))
        if problems:
            more = tr(" (and {more} more)", more=len(problems) - 3) if len(problems) > 3 else ""
            self._refused(tr("Nothing was pasted: ") + "; ".join(problems[:3]) + more)
            return False
        return self.apply(changes, tr("Paste"))

    def discard(self) -> None:
        self.table_model.clear_pending()
        self.undo_stack.clear()
        self._refresh()

    def edit_operation(self, note: str | None) -> EditCells:
        assert self.version is not None
        columns = self.version.columns
        edits = tuple(
            CellEdit(row, columns[column].column_id, value)
            for (row, column), value in sorted(self.table_model.pending.items())
        )
        return EditCells(self.version.dataset_version_id, edits, note)

    def ask_save(self) -> None:
        note, ok = QInputDialog.getText(
            self,
            tr("Save as a new version"),
            tr("Reason for these changes (kept with the new version; optional):"),
        )
        if ok:
            self.save(note)

    def save(self, note: str | None = None) -> bool:
        """Save the pending values as a new version, off the GUI thread."""
        if not self.dirty or self.busy or self._session is None:
            return False
        operation = self.edit_operation(note)
        session = self._session
        task = background.BackgroundTask(
            lambda _p, _c: self._datasets.transform(session, operation)
        )
        task.signals.succeeded.connect(self._saved)
        task.signals.failed.connect(self._save_failed)
        self._task = task
        self.table_state.setText(tr("Saving the new version…"))
        self._refresh()
        background.start(task)
        return True

    def _saved(self, version: DatasetVersionInfo) -> None:
        self._task = None
        self.table_model.clear_pending()
        self.undo_stack.clear()
        self._refresh()
        self.saved.emit(version)

    def _save_failed(self, exc: BaseException) -> None:
        self._task = None
        self._refused(tr("The changes were not saved; they are still here. ") + problem_text(exc))
        self._refresh()

    # ------------------------------------------------------------------ views
    def _header_menu(self, point: QPoint) -> None:
        column = self.table_view.horizontalHeader().logicalIndexAt(point)
        if column < 0 or self.version is None:
            return
        column_id = self.version.columns[column].column_id
        menu = QMenu(self)
        up, down, stored = SORT_LABELS
        menu.addAction(up, lambda: self.sort_by(column_id, False))
        menu.addAction(down, lambda: self.sort_by(column_id, True))
        clear = menu.addAction(stored, self.clear_view)
        clear.setEnabled(self.table_model.order is not None)
        menu.addSeparator()
        menu.addAction(tr("Column Details…"), lambda: self.details_requested.emit(column_id))
        menu.exec(self.table_view.horizontalHeader().mapToGlobal(point))

    def sort_current(self, descending: bool | None) -> None:
        """Sort by the column of the current cell, or show the stored order again."""
        if self.version is None:
            return
        column = max(0, self.table_view.currentIndex().column())
        if descending is None:
            self.clear_view()
        else:
            self.sort_by(self.version.columns[column].column_id, descending)
        # A new order loses the current cell; the next command is for the same column.
        self.table_view.setCurrentIndex(self.table_model.index(0, column))

    def sort_by(self, column_id: str, descending: bool) -> bool:
        self._sort = (column_id, descending)
        return self._apply_view()

    def show_filter(self, conditions: tuple[RowCondition, ...]) -> bool:
        self._filter = conditions
        return self._apply_view()

    def clear_view(self) -> None:
        self._sort = self._filter = None
        self.table_model.set_order(None)
        self._refresh()

    def _apply_view(self) -> bool:
        if self.version is None or self._session is None:
            return False
        version_id = self.version.dataset_version_id
        try:
            order = None
            if self._sort is not None:
                order = self._datasets.sort_order(self._session, version_id, *self._sort)
            if self._filter:
                rows = self._datasets.filtered_rows(self._session, version_id, self._filter)
                keep = set(rows)
                order = rows if order is None else [r for r in order if r in keep]
        except ProjectError as exc:
            self._refused(problem_text(exc))
            return False
        self.table_model.set_order(order)
        self._matches, self._match = [], -1
        self._refresh()
        return True

    # ----------------------------------------------------------------- search
    def focus_find(self) -> None:
        self.search.setFocus()
        self.search.selectAll()

    def find(self, text: str, forward: bool = True) -> bool:
        """Select the next (or previous) cell whose stored value contains ``text``."""
        if self.version is None or self._session is None or not text:
            return False
        if not self._matches or self._last_search != text:
            try:
                found = self._datasets.find_cells(
                    self._session, self.version.dataset_version_id, text
                )
            except ProjectError as exc:
                self._refused(problem_text(exc))
                return False
            model = self.table_model
            visible = []
            for row, column in found:
                view = model.view_row(row)
                if view is not None:
                    visible.append((view, column))
            self._matches = sorted(visible)
            self._match = -1
            self._last_search = text
        if not self._matches:
            self.match_label.setText(tr("Not found"))
            return False
        step = 1 if forward else -1
        self._match = (self._match + step) % len(self._matches)
        row, column = self._matches[self._match]
        index = self.table_model.index(row, column)
        self.table_view.setCurrentIndex(index)
        self.table_view.scrollTo(index)
        self.match_label.setText(
            tr("{number} of {total:,}", number=self._match + 1, total=len(self._matches))
        )
        return True

    _last_search = ""

    def select_rows(self, rows: list[int], column_names: list[str] | None = None) -> int:
        """Select stored rows (0-based) in the table, showing every row first if a view
        hides some; in the named columns only, if any. Returns how many were selected."""
        if self.version is None:
            return 0
        model = self.table_model
        if any(model.view_row(r) is None for r in rows):
            self.clear_view()
        names = [c.name for c in self.version.columns]
        columns = [names.index(n) for n in column_names or () if n in names]
        if not columns:
            columns = list(range(len(names)))
        selection = QItemSelection()
        shown = sorted(v for v in (model.view_row(r) for r in rows) if v is not None)
        for view in shown:
            for column in columns:
                index = model.index(view, column)
                selection.select(index, index)
        flags = QItemSelectionModel.SelectionFlag.ClearAndSelect
        self.table_view.selectionModel().select(selection, flags)
        if shown:
            first = model.index(shown[0], columns[0])
            self.table_view.scrollTo(first)
            self.table_view.selectionModel().setCurrentIndex(
                first, QItemSelectionModel.SelectionFlag.NoUpdate
            )
        return len(shown)
