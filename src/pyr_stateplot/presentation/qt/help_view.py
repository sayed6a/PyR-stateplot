"""The user guide and the licence notices, read inside the program and without a network."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices, QTextBlock, QTextCursor
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QListWidget,
    QPushButton,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from pyr_stateplot.presentation.qt.keyboard import PaneSplitter
from pyr_stateplot.presentation.texts import tr

USER_GUIDE = Path(__file__).resolve().parents[1] / "help" / "user-guide.md"


class TextWindow(QDialog):
    """A Markdown file of the program with its headings beside it."""

    def __init__(
        self, title: str, file: Path, folder: Path | None = None, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(900, 680)
        self.contents = QListWidget()
        self.contents.setAccessibleName(tr("Contents"))
        self.contents.setWordWrap(True)
        self.page = QTextBrowser()
        self.page.setAccessibleName(title)
        self.page.setOpenLinks(False)  # only web addresses are opened, and in the browser
        self.page.anchorClicked.connect(self._open)
        try:
            self.page.setMarkdown(file.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError):
            self.page.setPlainText(
                tr("This text is missing from the installation. Install the program again.")
            )
        self._headings: list[QTextBlock] = []
        block = self.page.document().begin()
        while block.isValid():
            level = block.blockFormat().headingLevel()
            if level in (1, 2, 3):
                self._headings.append(block)
                self.contents.addItem("    " * max(level - 2, 0) + block.text())
            block = block.next()
        self.contents.currentRowChanged.connect(self.go_to)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        if folder is not None and folder.is_dir():
            self.folder_button = QPushButton(tr("Show Licence Files"))
            self.folder_button.clicked.connect(
                lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))
            )
            buttons.addButton(self.folder_button, QDialogButtonBox.ButtonRole.ActionRole)
        splitter = PaneSplitter(Qt.Orientation.Horizontal)
        splitter.addWidget(self.contents)
        splitter.addWidget(self.page)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([240, 660])
        layout = QVBoxLayout(self)
        layout.addWidget(splitter, 1)
        layout.addWidget(buttons)

    def go_to(self, index: int) -> None:
        """Show the heading at the top of the page."""
        if not 0 <= index < len(self._headings):
            return
        block = self._headings[index]
        self.page.setTextCursor(QTextCursor(block))
        top = self.page.document().documentLayout().blockBoundingRect(block).top()
        self.page.verticalScrollBar().setValue(round(top))

    def _open(self, address: QUrl) -> None:
        if address.scheme() == "https":
            QDesktopServices.openUrl(address)
