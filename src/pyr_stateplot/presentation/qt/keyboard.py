"""Using the window without a mouse (PRD v1.0 section 17.4, ADR-028).

* Tab reaches every control, whatever the system setting, and never stays in a table.
* A ring shows which control has the keyboard.
* A table with boxes and buttons in its cells is one stop: the arrow keys choose a cell and
  Space, Return or F2 uses it.
* The bars between the panes move with the arrow keys.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

from PySide6.QtCore import QEvent, QObject, QRect, Qt
from PySide6.QtGui import QColor, QKeyEvent, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import (
    QAbstractButton,
    QAbstractSpinBox,
    QApplication,
    QComboBox,
    QLayout,
    QLineEdit,
    QPlainTextEdit,
    QScrollArea,
    QSplitter,
    QSplitterHandle,
    QTableWidget,
    QWidget,
)

from pyr_stateplot.presentation.qt.theme import COLOURS

RING_WIDTH = 2
PANE_STEP = 20
USE_KEYS = (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_F2)


def set_up(app: QApplication) -> None:
    """Called once, at the start."""
    # macOS otherwise skips buttons, check boxes and lists of choices (a system setting).
    app.styleHints().setTabFocusBehavior(Qt.TabFocusBehavior.TabFocusAllControls)
    app.focusChanged.connect(_focus_changed)


# -------------------------------------------------------------------------- focus ring
class _Ring(QWidget):
    """A frame that lets clicks through."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        self.hide()

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 (Qt override name)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor(COLOURS["selection"]), RING_WIDTH))
        edge = RING_WIDTH // 2
        painter.drawRoundedRect(self.rect().adjusted(edge, edge, -edge, -edge), 5, 5)
        painter.end()

    def surround(self, area: QRect) -> None:
        self.setVisible(not area.isEmpty())
        if not area.isEmpty():
            self.setGeometry(area)
            self.raise_()


class FocusRing(_Ring):
    """The ring of one window. It belongs to the window and not to the control's parent,
    because a layout or splitter there would make room for it."""

    def __init__(self, window: QWidget) -> None:
        super().__init__(window)
        self._path: list[QWidget] = []

    def follow(self, target: QWidget | None) -> None:
        for widget in self._path:
            widget.removeEventFilter(self)
        self._path = []
        while target is not None:  # it moves when anything around it moves, as when scrolling
            self._path.append(target)
            target.installEventFilter(self)
            target = None if target.isWindow() else target.parentWidget()
        self._place()

    def _place(self) -> None:
        if not self._path or not self._path[0].isVisible():
            self.hide()
            return
        area = self._path[0].rect()
        for child, parent in zip(self._path, self._path[1:], strict=False):
            area = area.translated(child.pos()) & parent.rect()
        window = self._path[-1]
        if not area.isEmpty():
            margin = RING_WIDTH
            area = area.adjusted(-margin, -margin, margin, margin) & window.rect()
        self.surround(area)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802
        if event.type() in _MOVES:
            self._place()
        return False


_MOVES = (QEvent.Type.Move, QEvent.Type.Resize, QEvent.Type.Show, QEvent.Type.Hide)


def _focus_changed(old: QWidget | None, new: QWidget | None) -> None:
    """Show where the keyboard is. A click already shows it, except in a text field."""
    ring = None if new is None else ring_of(new.window())
    if old is not None and (new is None or old.window() is not new.window()):
        ring_of(old.window()).follow(None)
    if ring is None or new is None:
        return
    clicked = QApplication.mouseButtons() != Qt.MouseButton.NoButton
    if not clicked:
        _bring_into_view(new)
    typing = isinstance(new, (QLineEdit, QAbstractSpinBox))
    popup = new.window().windowType() is Qt.WindowType.Popup
    ring.follow(None if popup or (clicked and not typing) else new)


def _bring_into_view(widget: QWidget) -> None:
    """Qt does this for a step inside a scrolled pane, but not for a step into it."""
    pane = widget.parentWidget()
    while pane is not None:
        if isinstance(pane, QScrollArea) and pane.widget() is not None:
            pane.ensureWidgetVisible(widget)
        pane = None if pane.isWindow() else pane.parentWidget()


def ring_of(window: QWidget) -> FocusRing:
    ring = window.findChild(FocusRing, options=Qt.FindChildOption.FindDirectChildrenOnly)
    return ring if ring is not None else FocusRing(window)


# ------------------------------------------------------------------------------- order
def enter(pane: QWidget) -> bool:
    """Give the keyboard to a pane: to the control last used there, or else the first one."""
    last = pane.focusWidget()
    if last is not None and last.isVisible() and last.isEnabled():
        last.setFocus(Qt.FocusReason.ShortcutFocusReason)
        return True
    widget = pane
    while True:
        takes = widget.focusPolicy() & Qt.FocusPolicy.TabFocus
        if takes and widget.isVisible() and widget.isEnabled():
            widget.setFocus(Qt.FocusReason.ShortcutFocusReason)
            return True
        widget = widget.nextInFocusChain()
        if widget is pane or not pane.isAncestorOf(widget):
            return False


def _controls(widget: QWidget) -> Iterator[QWidget]:
    if widget.focusPolicy() & Qt.FocusPolicy.TabFocus:
        yield widget
    if isinstance(widget, QScrollArea):
        if widget.widget() is not None:
            yield from _controls(widget.widget())
        return
    layout = widget.layout()
    if layout is not None:
        yield from _laid_out(layout)


def _laid_out(layout: QLayout) -> Iterator[QWidget]:
    """Without ``itemAt``: it makes Python objects for the empty spaces too. Qt deletes those
    spaces unseen, and Python then gave a new control the type of an old space (ADR-028)."""
    parts: list[QWidget | QLayout] = [
        c for c in layout.parentWidget().children() if isinstance(c, QWidget)
    ]
    parts += [c for c in layout.children() if isinstance(c, QLayout)]
    places = [layout.indexOf(part) for part in parts]
    for k in sorted(range(len(parts)), key=places.__getitem__):
        part = parts[k]
        if places[k] >= 0:
            yield from _laid_out(part) if isinstance(part, QLayout) else _controls(part)


def follow_layout(window: QWidget) -> None:
    """Let Tab follow the layout from top to bottom. Qt uses the order of creation, which
    differs when a common frame has its buttons before the fields are added."""
    controls = list(_controls(window))
    for before, after in zip(controls, controls[1:], strict=False):
        QWidget.setTabOrder(before, after)


def start_at_first(dialog: QWidget) -> None:
    """For a dialog that is being shown: open it at its first control, not at the one that was
    made first, which may be below the fields."""
    follow_layout(dialog)
    first = next((c for c in _controls(dialog) if c.isVisible() and c.isEnabled()), None)
    if first is not None:
        first.setFocus(Qt.FocusReason.OtherFocusReason)


# ------------------------------------------------------------------- tables, text, panes
def read_only_text() -> QPlainTextEdit:
    """Text to read and copy: the arrow keys move and select in it, and Tab leaves it."""
    edit = QPlainTextEdit()
    edit.setReadOnly(True)
    edit.setTextInteractionFlags(
        Qt.TextInteractionFlag.TextSelectableByMouse
        | Qt.TextInteractionFlag.TextSelectableByKeyboard
    )
    return edit


class CellTable(QTableWidget):
    """A table with boxes or buttons in some cells, used as one stop of the Tab key."""

    def __init__(self, rows: int, columns: int) -> None:
        super().__init__(rows, columns)
        self.setTabKeyNavigation(False)
        self._mark = _Ring(self.viewport())  # a box hides the selected cell behind it
        self.currentCellChanged.connect(lambda *_: self._show_mark())

    def setCellWidget(self, row: int, column: int, widget: QWidget) -> None:  # noqa: N802
        widget.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        super().setCellWidget(row, column, widget)

    def _show_mark(self) -> None:
        row, column = self.currentRow(), self.currentColumn()
        marked = self.hasFocus() and self.cellWidget(row, column) is not None
        self._mark.surround(self.visualRect(self.model().index(row, column)) if marked else QRect())

    def focusInEvent(self, event: Any) -> None:  # noqa: N802
        super().focusInEvent(event)
        if self.currentRow() < 0 < self.rowCount():
            self.setCurrentCell(0, 0)
        self._show_mark()

    def focusOutEvent(self, event: Any) -> None:  # noqa: N802
        super().focusOutEvent(event)
        self._show_mark()

    def updateGeometries(self) -> None:  # noqa: N802
        super().updateGeometries()
        if hasattr(self, "_mark"):  # Qt also calls this while the table is being made
            self._show_mark()

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        widget = self.cellWidget(self.currentRow(), self.currentColumn())
        if widget is None or event.key() not in USE_KEYS:
            super().keyPressEvent(event)
        elif widget.isEnabled():
            if isinstance(widget, QComboBox):
                widget.showPopup()
            elif isinstance(widget, QAbstractButton):
                widget.click()


class _PaneHandle(QSplitterHandle):
    def __init__(self, orientation: Qt.Orientation, splitter: QSplitter) -> None:
        super().__init__(orientation, splitter)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        across = self.orientation() is Qt.Orientation.Horizontal
        back, on = (
            (Qt.Key.Key_Left, Qt.Key.Key_Right) if across else (Qt.Key.Key_Up, Qt.Key.Key_Down)
        )
        if event.key() not in (back, on):
            super().keyPressEvent(event)
            return
        step = PANE_STEP if event.key() == on else -PANE_STEP
        self.moveSplitter((self.x() if across else self.y()) + step)


class PaneSplitter(QSplitter):
    """A splitter whose bars can be reached with Tab and moved with the arrow keys."""

    def createHandle(self) -> QSplitterHandle:  # noqa: N802
        return _PaneHandle(self.orientation(), self)
