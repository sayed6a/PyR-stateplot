"""Up to four colours that the user chooses for the things a graph tells apart."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QColorDialog, QHBoxLayout, QPushButton, QWidget

from pyr_stateplot.domain.graph_options import MAX_COLOURS
from pyr_stateplot.presentation.texts import tr

STARTING_COLOURS = ("#0072B2", "#D55E00", "#009E73", "#CC79A7")  # Okabe–Ito


BUTTON_WIDTH = 34  # five in a row must not widen the settings


class OwnColours(QWidget):
    changed = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._colours: list[str] = []
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(4)
        self.buttons = []
        for i in range(MAX_COLOURS):
            button = QPushButton()
            button.setAccessibleName(tr("Colour {number}", number=i + 1))
            button.clicked.connect(lambda _on=False, k=i: self._choose(k))
            button.setFixedWidth(BUTTON_WIDTH)
            row.addWidget(button)
            self.buttons.append(button)
        self.fewer = QPushButton("−")
        self.fewer.setToolTip(tr("Remove the last colour"))
        self.fewer.setAccessibleName(tr("Remove the last colour"))
        self.fewer.clicked.connect(self._remove)
        self.fewer.setFixedWidth(BUTTON_WIDTH)
        row.addWidget(self.fewer)
        row.addStretch(1)
        self.set_colours(())

    def colours(self) -> tuple[str, ...]:
        return tuple(self._colours)

    def set_colours(self, colours: tuple[str, ...]) -> None:
        self._colours = list(colours)
        for i, button in enumerate(self.buttons):
            chosen = i < len(self._colours)
            button.setVisible(i <= len(self._colours))
            button.setText("" if chosen else "+")
            button.setToolTip(self._colours[i] if chosen else tr("Add a colour"))
            button.setStyleSheet(f"background-color: {self._colours[i]};" if chosen else "")
        self.fewer.setEnabled(len(self._colours) > 1)

    def ask(self, current: str) -> str | None:
        """The colour chosen in the system's dialog, or ``None`` when it was cancelled."""
        colour = QColorDialog.getColor(QColor(current), self, tr("Choose a colour"))
        return colour.name() if colour.isValid() else None

    def _choose(self, index: int) -> None:
        new = index >= len(self._colours)
        colour = self.ask(STARTING_COLOURS[index] if new else self._colours[index])
        if colour is None:
            return
        self.set_colours((*self._colours[:index], colour, *self._colours[index + 1 :]))
        self.changed.emit()

    def _remove(self) -> None:
        self.set_colours(tuple(self._colours[:-1]))
        self.changed.emit()
