"""Export a saved graph, figure or report: formats, warnings to accept, files written."""

from __future__ import annotations

import html
from collections.abc import Callable, Sequence
from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from pyr_stateplot.domain.errors import UnacknowledgedWarningsError
from pyr_stateplot.domain.graphics import MAX_DPI, MIN_DPI, ExportFormat, ExportRecord
from pyr_stateplot.domain.report import ReportExport
from pyr_stateplot.presentation.qt import background
from pyr_stateplot.presentation.qt.plain_text import rich_label
from pyr_stateplot.presentation.texts import tr

# (formats, dpi, accept warnings) -> the files written
Record = ExportRecord | ReportExport
ExportCall = Callable[[list[ExportFormat], int, bool], Sequence[Record]]
LABELS = {
    ExportFormat.PDF: tr("PDF (vector, editable text)"),
    ExportFormat.PNG: tr("PNG (pixels)"),
    ExportFormat.SVG: tr("SVG (vector, text as outlines)"),
    ExportFormat.TIFF: tr("TIFF (pixels, LZW)"),
}


class ExportDialog(QDialog):
    def __init__(
        self,
        title: str,
        export: ExportCall,
        root: Path,
        parent: QWidget | None = None,
        formats: Sequence[ExportFormat] = tuple(LABELS),
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(560, 320)
        self._export = export
        self._root = root
        self._task: background.BackgroundTask | None = None
        self.records: Sequence[Record] = []
        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.formats: dict[ExportFormat, QCheckBox] = {}
        boxes = QVBoxLayout()
        for format in formats:
            box = QCheckBox(LABELS[format])
            box.setChecked(format in (ExportFormat.PDF, ExportFormat.PNG))
            box.toggled.connect(lambda _on: self._update())
            self.formats[format] = box
            boxes.addWidget(box)
        form.addRow(tr("Formats"), boxes)
        self.dpi = QSpinBox()
        self.dpi.setRange(MIN_DPI, MAX_DPI)
        self.dpi.setValue(300)
        self.dpi.setSuffix(" dpi")
        form.addRow(tr("Resolution"), self.dpi)
        if not any(f.is_raster for f in formats):
            form.setRowVisible(self.dpi, False)
        layout.addLayout(form)
        self.status = rich_label(tr("Files are written to the project's exports folder."))
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.accept_warnings = QCheckBox(tr("I have read this; export anyway"))
        self.accept_warnings.setVisible(False)
        self.accept_warnings.toggled.connect(lambda _on: self._update())
        layout.addWidget(self.accept_warnings)
        layout.addStretch(1)
        row = QHBoxLayout()
        self.folder_button = QPushButton(tr("Show in Folder"))
        self.folder_button.setEnabled(False)
        self.folder_button.clicked.connect(self._show_folder)
        row.addWidget(self.folder_button)
        row.addStretch(1)
        buttons = QDialogButtonBox()
        self.export_button = QPushButton(tr("Export"))
        self.export_button.clicked.connect(self.start)
        close = QPushButton(tr("Close"))
        close.clicked.connect(self.reject)
        buttons.addButton(self.export_button, QDialogButtonBox.ButtonRole.ActionRole)
        buttons.addButton(close, QDialogButtonBox.ButtonRole.RejectRole)
        row.addWidget(buttons)
        layout.addLayout(row)

    @property
    def busy(self) -> bool:
        return self._task is not None

    def _chosen(self) -> list[ExportFormat]:
        return [f for f, box in self.formats.items() if box.isChecked()]

    def _update(self) -> None:
        waiting = not self.accept_warnings.isHidden() and not self.accept_warnings.isChecked()
        self.export_button.setEnabled(bool(self._chosen()) and not self.busy and not waiting)

    def start(self) -> None:
        if self.busy or not self._chosen():
            return
        formats, dpi = self._chosen(), self.dpi.value()
        accept = not self.accept_warnings.isHidden() and self.accept_warnings.isChecked()
        task = background.BackgroundTask(lambda _p, _c: self._export(formats, dpi, accept))
        task.signals.succeeded.connect(self._done)
        task.signals.failed.connect(self._failed)
        self._task = task
        self.status.setText(tr("Exporting…"))
        self._update()
        background.start(task)

    def _done(self, records: Sequence[Record]) -> None:
        self._task = None
        self.records = records
        names = "<br>".join(html.escape(r.relative_path) for r in records)
        self.status.setText(
            tr("<span style='color:#1b7f3b'><b>Exported</b></span><br>{names}", names=names)
        )
        self.accept_warnings.setVisible(False)
        self.accept_warnings.setChecked(False)
        self.folder_button.setEnabled(True)
        self._update()

    def _failed(self, exc: BaseException) -> None:
        self._task = None
        if isinstance(exc, UnacknowledgedWarningsError):
            lines = "<br>".join(f"• {html.escape(i.message)}" for i in exc.issues)
            self.status.setText(
                tr("<span style='color:#9a6700'><b>Please check</b></span><br>{lines}", lines=lines)
            )
            self.accept_warnings.setVisible(True)
        else:
            action = getattr(exc, "user_action", None)
            text = html.escape(f"{exc}" + (f" — {action}" if action else ""))
            self.status.setText(f"<span style='color:#b00020'>{text}</span>")
        self._update()

    def _show_folder(self) -> None:
        if self.records:
            folder = (self._root / self.records[0].relative_path).parent
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    def reject(self) -> None:
        if not self.busy:  # an export takes seconds and cannot be interrupted safely
            super().reject()
