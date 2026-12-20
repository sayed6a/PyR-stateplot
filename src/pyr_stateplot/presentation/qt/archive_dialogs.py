"""Export a project to a portable archive, and import one as a new project (P6)."""

from __future__ import annotations

import html
import re
from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices, QShowEvent
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from pyr_stateplot.application.archive_service import ArchiveService
from pyr_stateplot.application.project_service import ProjectSession
from pyr_stateplot.domain.archive import ArchiveExport, ArchiveManifest, ArchiveOptions
from pyr_stateplot.domain.errors import ArchiveCancelledError
from pyr_stateplot.domain.project import ProjectIdentity
from pyr_stateplot.presentation.qt import background
from pyr_stateplot.presentation.qt.keyboard import start_at_first
from pyr_stateplot.presentation.qt.plain_text import plain, rich_label
from pyr_stateplot.presentation.texts import tr

ARCHIVE_FILTER = tr("Project archives (*.zip)")
MAX_LISTED = 8
_FOLDER_UNSAFE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def folder_name(name: str) -> str:
    return _FOLDER_UNSAFE.sub("_", name.strip()).strip(" .") or tr("Project")


def size_text(count: int) -> str:
    if count < 1_000_000:
        return f"{max(1, round(count / 1000))} kB"
    return f"{count / 1e6:,.1f} MB"


def failure_html(exc: BaseException) -> str:
    action = getattr(exc, "user_action", None)
    text = html.escape(f"{exc}" + (f" — {action}" if action else ""))
    colour = "#555555" if isinstance(exc, ArchiveCancelledError) else "#b00020"
    return f"<span style='color:{colour}'>{text}</span>"


def list_html(title: str, lines: tuple[str, ...]) -> str:
    if not lines:
        return ""
    shown = "".join(f"<br>• {html.escape(line)}" for line in lines[:MAX_LISTED])
    more = (
        tr("<br>and {more} more", more=len(lines) - MAX_LISTED) if len(lines) > MAX_LISTED else ""
    )
    return f"<br><br>{html.escape(title)}{shown}{more}"


class _WorkDialog(QDialog):
    """A dialog around one long operation, with progress and a Stop button."""

    def __init__(self, title: str, parent: QWidget | None) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(600, 340)
        self._task: background.BackgroundTask | None = None
        self.form = QFormLayout()
        # The macOS default keeps path fields too narrow to read.
        self.form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        self.status = rich_label()
        self.status.setWordWrap(True)
        self.progress = QProgressBar()
        self.progress.setRange(0, 1000)
        self.progress.setVisible(False)
        self.start_button = QPushButton()
        self.start_button.setDefault(True)
        self.start_button.clicked.connect(lambda: self.start())
        self.stop_button = QPushButton(tr("Stop"))
        self.stop_button.setEnabled(False)
        self.stop_button.clicked.connect(self.stop)
        self.close_button = QPushButton(tr("Close"))
        self.close_button.clicked.connect(self.reject)
        self.buttons = QHBoxLayout()
        self.buttons.addStretch(1)
        for button in (self.start_button, self.stop_button, self.close_button):
            self.buttons.addWidget(button)
        layout = QVBoxLayout(self)
        layout.addLayout(self.form)
        layout.addWidget(self.status)
        layout.addWidget(self.progress)
        layout.addStretch(1)
        layout.addLayout(self.buttons)

    @property
    def busy(self) -> bool:
        return self._task is not None

    def start(self) -> None:
        raise NotImplementedError

    def update_buttons(self) -> None:
        raise NotImplementedError

    def _run(self, operation: background.Operation, done, label: str) -> None:
        task = background.BackgroundTask(operation)
        task.signals.progress.connect(self._progressed)
        task.signals.succeeded.connect(lambda result: self._ended(done, result))
        task.signals.failed.connect(lambda exc: self._ended(self.failed, exc))
        self._task = task
        self.status.setText(label)
        self.progress.setValue(0)
        self.progress.setVisible(True)
        self.stop_button.setEnabled(True)
        self.close_button.setEnabled(False)
        self.update_buttons()
        background.start(task)

    def _progressed(self, label: str, fraction: object) -> None:
        if self._task is not None and isinstance(fraction, float):
            self.status.setText(f"{label}…")
            self.progress.setValue(round(1000 * fraction))

    def _ended(self, callback, value: object) -> None:
        self._task = None
        self.progress.setVisible(False)
        self.stop_button.setEnabled(False)
        self.close_button.setEnabled(True)
        callback(value)
        self.update_buttons()

    def failed(self, exc: BaseException) -> None:
        self.status.setText(failure_html(exc))

    def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            self.stop_button.setEnabled(False)
            self.status.setText(tr("Stopping…"))

    def reject(self) -> None:
        if self.busy:
            self.stop()  # the dialog can be closed once the work has stopped
        else:
            super().reject()

    def _path_row(self, edit: QLineEdit, choose) -> QHBoxLayout:
        button = QPushButton(tr("Choose…"))
        button.clicked.connect(choose)
        row = QHBoxLayout()
        row.addWidget(edit, 1)
        row.addWidget(button)
        return row

    def showEvent(self, event: QShowEvent) -> None:  # noqa: N802 (Qt override name)
        super().showEvent(event)
        if not event.spontaneous():
            start_at_first(self)


class ExportArchiveDialog(_WorkDialog):
    def __init__(
        self, service: ArchiveService, session: ProjectSession, parent: QWidget | None = None
    ) -> None:
        super().__init__(tr("Export project archive"), parent)
        self._service = service
        self._session = session
        self._replace: str | None = None  # the file the user agreed to replace
        self.result_: ArchiveExport | None = None
        name = folder_name(session.identity.name) + ".zip"
        self.destination = QLineEdit(str(session.root.parent / name))
        self.destination.textChanged.connect(lambda _t: self.update_buttons())
        self.form.addRow(tr("Archive file"), self._path_row(self.destination, self._choose))
        self.destination.setAccessibleName(tr("Archive file"))
        self.exports = QCheckBox(tr("Include exported graphs, figures and reports"))
        self.exports.setChecked(True)
        self.hide_folders = QCheckBox(tr("Leave out where files were on this computer"))
        self.hide_folders.setChecked(True)
        self.hide_folders.setToolTip(
            tr(
                "Clears the original location of each imported file and the name of your home "
                "folder from the copy in the archive. Your project keeps them."
            )
        )
        self.form.addRow("", self.exports)
        self.form.addRow("", self.hide_folders)
        self.status.setText(
            tr(
                "The archive holds the whole project: the original data files, analyses, graphs "
                "and figures. Anyone who receives it can read all of it; it is not encrypted."
            )
        )
        self.start_button.setText(tr("Export"))
        self.folder_button = QPushButton(tr("Show in Folder"))
        self.folder_button.setEnabled(False)
        self.folder_button.clicked.connect(self._show_folder)
        self.buttons.insertWidget(0, self.folder_button)
        self.update_buttons()

    def update_buttons(self) -> None:
        self.start_button.setEnabled(not self.busy and bool(self.destination.text().strip()))
        for widget in (self.destination, self.exports, self.hide_folders):
            widget.setEnabled(not self.busy)

    def _choose(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self, tr("Export project archive"), self.destination.text(), ARCHIVE_FILTER,
            options=QFileDialog.Option.DontConfirmOverwrite,
        )  # fmt: skip
        if path:
            self.destination.setText(path)

    def target(self) -> Path:
        path = Path(self.destination.text().strip()).expanduser()
        return path if path.suffix.lower() == ".zip" else path.with_name(path.name + ".zip")

    def ask_replace(self, path: Path) -> bool:
        answer = QMessageBox.question(
            self,
            tr("Replace the archive?"),
            plain(tr("{path_name} already exists. Replace it?", path_name=path.name)),
        )
        return answer is QMessageBox.StandardButton.Yes

    def start(self) -> None:
        if self.busy:
            return
        target = self.target()
        overwrite = target.is_file()
        if overwrite and not self.ask_replace(target):
            return
        options = ArchiveOptions(self.exports.isChecked(), self.hide_folders.isChecked())
        service, session = self._service, self._session
        self.folder_button.setEnabled(False)
        self._run(
            lambda progress, cancel: service.export(
                session, target, options, overwrite=overwrite, progress=progress, cancel=cancel
            ),
            self._done,
            tr("Preparing…"),
        )

    def _done(self, result: ArchiveExport) -> None:
        self.result_ = result
        self.folder_button.setEnabled(True)
        self.status.setText(
            tr(
                "<span style='color:#1b7f3b'><b>Exported and checked</b></span><br>"
                "{name}: "
                "{n_project_files} project files, {size_text}",
                name=html.escape(Path(result.path).name),
                n_project_files=len(result.manifest.project_files),
                size_text=size_text(result.size_bytes),
            )
            + list_html(tr("Please note:"), result.manifest.notes)
            + list_html(tr("Not included, because it is not part of the project:"), result.left_out)
        )

    def _show_folder(self) -> None:
        if self.result_ is not None:
            folder = str(Path(self.result_.path).parent)
            QDesktopServices.openUrl(QUrl.fromLocalFile(folder))


class ImportArchiveDialog(_WorkDialog):
    """``imported_root`` is the new project folder once the dialog is accepted."""

    def __init__(
        self, service: ArchiveService, folder: Path, parent: QWidget | None = None
    ) -> None:
        super().__init__(tr("Import project archive"), parent)
        self._service = service
        self.manifest: ArchiveManifest | None = None
        self.imported_root: Path | None = None
        self._archive: Path | None = None
        self.archive = QLineEdit()
        self.archive.setReadOnly(True)
        self.form.addRow(tr("Archive file"), self._path_row(self.archive, self._choose))
        self.archive.setAccessibleName(tr("Archive file"))
        self.location = QLineEdit(str(folder))
        self.location.setAccessibleName(tr("Create in folder"))
        self.form.addRow(tr("Create in folder"), self._path_row(self.location, self._choose_folder))
        self.name = QLineEdit()
        self.form.addRow(tr("New folder name"), self.name)
        for edit in (self.location, self.name):
            edit.textChanged.connect(lambda _t: self.update_buttons())
        self.status.setText(tr("Choose an archive made with File › Export Archive."))
        self.start_button.setText(tr("Import"))
        self.update_buttons()

    def update_buttons(self) -> None:
        ready = self.manifest is not None and bool(folder_name(self.name.text()))
        self.start_button.setEnabled(not self.busy and ready and bool(self.location.text().strip()))
        for widget in (self.location, self.name):
            widget.setEnabled(not self.busy)

    def _choose(self) -> None:
        if self.busy:
            return
        path, _ = QFileDialog.getOpenFileName(
            self, tr("Import project archive"), str(Path.home()), ARCHIVE_FILTER
        )
        if path:
            self.open_archive(Path(path))

    def _choose_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(
            self, tr("Create the project in"), self.location.text()
        )
        if folder:
            self.location.setText(folder)

    def open_archive(self, path: Path) -> None:
        """Look into an archive; nothing is unpacked yet."""
        self._archive, self.manifest = path, None
        self.archive.setText(str(path))
        self._run(
            lambda _progress, _cancel: self._service.inspect(path), self._inspected, tr("Reading…")
        )

    def _inspected(self, manifest: ArchiveManifest) -> None:
        self.manifest = manifest
        self.name.setText(folder_name(manifest.project_name))
        self.status.setText(
            tr(
                "<b>{project_name}</b><br>"
                "Archived {created_at} with version "
                "{app_version}: {n_project_files} project files, "
                "{size_text} when unpacked.",
                project_name=html.escape(manifest.project_name),
                created_at=html.escape(manifest.created_at[:10]),
                app_version=html.escape(manifest.app_version),
                n_project_files=len(manifest.project_files),
                size_text=size_text(manifest.total_bytes),
            )
            + list_html(tr("Please note:"), manifest.notes)
        )

    def destination(self) -> Path:
        return Path(self.location.text().strip()).expanduser() / folder_name(self.name.text())

    def start(self) -> None:
        if self.busy or self.manifest is None or self._archive is None:
            return
        archive, destination = self._archive, self.destination()
        service = self._service

        def done(_identity: ProjectIdentity) -> None:
            self.imported_root = destination
            self.accept()

        self._run(
            lambda progress, cancel: service.import_archive(
                archive, destination, progress=progress, cancel=cancel
            ),
            done,
            tr("Unpacking and checking…"),
        )
