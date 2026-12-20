"""Undo steps, arranging commands and small controls of the figure editor (ADR-026)."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QAction, QColor, QKeySequence, QUndoCommand
from PySide6.QtWidgets import QColorDialog, QMenu, QPushButton, QToolButton, QWidget

from pyr_stateplot.domain.figure import FigureObject, PageSpec
from pyr_stateplot.domain.figure_layout import Direction, Edge, Order
from pyr_stateplot.presentation.texts import tr

if TYPE_CHECKING:
    from pyr_stateplot.presentation.qt.figure_view import FigurePanel

State = tuple[PageSpec, tuple[FigureObject, ...]]
CTRL, SHIFT = Qt.KeyboardModifier.ControlModifier, Qt.KeyboardModifier.ShiftModifier

ALIGN = (
    (Edge.LEFT, tr("Left Edges")),
    (Edge.CENTRE, tr("Centres, Left to Right")),
    (Edge.RIGHT, tr("Right Edges")),
    (Edge.TOP, tr("Top Edges")),
    (Edge.MIDDLE, tr("Middles, Top to Bottom")),
    (Edge.BOTTOM, tr("Bottom Edges")),
)
DISTRIBUTE = (
    (Direction.HORIZONTAL, tr("Equal Gaps, Left to Right")),
    (Direction.VERTICAL, tr("Equal Gaps, Top to Bottom")),
)
ORDER = (
    (Order.FRONT, tr("Bring to Front"), CTRL | SHIFT, Qt.Key.Key_BracketRight),
    (Order.FORWARD, tr("Bring Forward"), CTRL, Qt.Key.Key_BracketRight),
    (Order.BACKWARD, tr("Send Backward"), CTRL, Qt.Key.Key_BracketLeft),
    (Order.BACK, tr("Send to Back"), CTRL | SHIFT, Qt.Key.Key_BracketLeft),
)


STEPS = (
    (tr("Select Ne&xt Object"), 1, False, Qt.Key.Key_Down),
    (tr("Select &Previous Object"), -1, False, Qt.Key.Key_Up),
    (tr("Add Next Object to Selection"), 1, True, Qt.Key.Key_Down),
    (tr("Add Previous Object to Selection"), -1, True, Qt.Key.Key_Up),
)


class SnapshotEdit(QUndoCommand):
    """One step of a figure or report: its whole content before and after.

    ``panel`` has a ``restore`` method. Steps with the same ``merge`` key, such as repeated
    nudges or typing in one text, become one step.
    """

    def __init__(
        self, panel: Any, before: object, after: object, label: str, merge: object = None
    ) -> None:
        super().__init__(label)
        self._panel, self.before, self.after = panel, before, after
        self._merge = merge
        self._done = True  # pushing a command calls redo, but the change is already made

    def id(self) -> int:
        return -1 if self._merge is None else 1

    def mergeWith(self, other: QUndoCommand) -> bool:  # noqa: N802 (Qt override name)
        if not isinstance(other, SnapshotEdit) or other._merge != self._merge:
            return False
        self.after = other.after
        self.setObsolete(self.before == self.after)
        return True

    def undo(self) -> None:
        self._panel.restore(self.before)
        self._done = False

    def redo(self) -> None:
        if not self._done:
            self._panel.restore(self.after)
        self._done = True


class FigureActions:
    """The commands that the figure menu and the buttons beside the page share."""

    def __init__(self, panel: FigurePanel) -> None:
        self._panel = panel
        standard = QKeySequence.StandardKey
        self.undo = self._action(tr("&Undo"), panel.undo, QKeySequence(standard.Undo))
        self.redo = self._action(tr("&Redo"), panel.redo, QKeySequence(standard.Redo))
        self.select_all = self._action(
            tr("Select A&ll"), panel.select_all, QKeySequence(standard.SelectAll)
        )
        self.step = [
            self._action(
                text,
                lambda s=step, e=extend: panel.select_next(s, e),
                QKeySequence((CTRL | SHIFT if extend else CTRL) | key),
            )
            for text, step, extend, key in STEPS
        ]
        for action in self.step:  # elsewhere these keys move in a text or a list
            action.setShortcutContext(Qt.ShortcutContext.WidgetShortcut)
            panel.view.addAction(action)
        self.align = {
            edge: self._action(text, lambda e=edge: panel.align(e)) for edge, text in ALIGN
        }
        self.distribute = {
            way: self._action(text, lambda w=way: panel.distribute(w)) for way, text in DISTRIBUTE
        }
        self.order = {
            order: self._action(
                text, lambda o=order: panel.reorder(o), QKeySequence(modifiers | key)
            )
            for order, text, modifiers, key in ORDER
        }
        self.group = self._action(tr("&Group"), panel.group, QKeySequence(CTRL | Qt.Key.Key_G))
        self.ungroup = self._action(
            tr("&Ungroup"), panel.ungroup, QKeySequence(CTRL | SHIFT | Qt.Key.Key_G)
        )
        self.lock = self._action(tr("Loc&k"), panel.toggle_lock, QKeySequence(CTRL | Qt.Key.Key_L))

    def _action(
        self, text: str, slot: Callable[[], object], key: QKeySequence | None = None
    ) -> QAction:
        action = QAction(text, self._panel)
        action.triggered.connect(lambda _on=False: slot())
        if key is not None:
            action.setShortcut(key)
        return action

    def fill(self, menu: QMenu) -> None:
        """Add everything except undo and redo, which belong to the Edit menu."""
        for action in (self.select_all, *self.step):
            menu.addAction(action)
        for title, actions in (
            (tr("&Align"), self.align),
            (tr("&Distribute"), self.distribute),
            (tr("&Order"), self.order),
        ):
            menu.addMenu(self.menu(title, actions, menu))
        for action in (self.group, self.ungroup, self.lock):
            menu.addAction(action)

    @staticmethod
    def menu(title: str, actions: dict, parent: QWidget) -> QMenu:
        menu = QMenu(title, parent)
        for action in actions.values():
            menu.addAction(action)
        return menu


def menu_button(text: str, menu: QMenu, tip: str) -> QToolButton:
    button = QToolButton()
    button.setText(text)
    button.setToolTip(tip)
    button.setMenu(menu)
    button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
    button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
    button.setStyleSheet("QToolButton { padding-right: 14px; }")  # room for the menu arrow
    return button


def action_button(action: QAction) -> QToolButton:
    button = QToolButton()
    button.setDefaultAction(action)
    button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
    return button


class ColourButton(QPushButton):
    """A button that shows a colour and asks for another one."""

    chosen = Signal(str)

    def __init__(self, name: str) -> None:
        super().__init__()
        self.colour = ""
        self._name = name
        self.setAccessibleName(name)
        self.setFixedWidth(48)
        self.clicked.connect(lambda _on=False: self._choose())

    def set_colour(self, colour: str) -> None:
        self.colour = colour
        self.setStyleSheet(f"background-color: {colour};" if colour else "")
        self.setToolTip(f"{self._name}: {colour}" if colour else self._name)

    def ask(self, current: str) -> str | None:
        """The colour chosen in the system's dialog, or ``None`` when it was cancelled."""
        colour = QColorDialog.getColor(QColor(current or "white"), self, self._name)
        return colour.name() if colour.isValid() else None

    def _choose(self) -> None:
        colour = self.ask(self.colour)
        if colour is not None:
            self.set_colour(colour)
            self.chosen.emit(colour)
