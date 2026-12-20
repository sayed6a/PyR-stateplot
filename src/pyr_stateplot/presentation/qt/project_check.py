"""Check a project's files and database, and repair what can be repaired safely (P6)."""

from __future__ import annotations

import html
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from pyr_stateplot.application.project_service import MANIFEST_CODES, ProjectService
from pyr_stateplot.domain.project import IntegrityReport, RestoreResult, Severity
from pyr_stateplot.presentation.qt import background
from pyr_stateplot.presentation.qt.plain_text import plain, rich_label
from pyr_stateplot.presentation.texts import tr

FILE_CODES = frozenset({"data_file_missing", "data_file_checksum_mismatch"})
STATUS = {
    "data_file_missing": tr("Missing file"),
    "data_file_checksum_mismatch": tr("Changed file"),
}


class ProjectCheckDialog(QDialog):
    """``open_requested`` is True when the user chose to open the checked project."""

    def __init__(self, service: ProjectService, root: Path, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._service = service
        self.root = root
        self.report: IntegrityReport | None = None
        self.open_requested = False
        self._task: background.BackgroundTask | None = None
        self._note = ""
        self.setWindowTitle(tr("Check project"))
        self.resize(900, 420)
        layout = QVBoxLayout(self)
        self.summary = rich_label()
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels([tr("Problem"), tr("File"), tr("Details")])
        self.table.setTabKeyNavigation(False)
        self.table.setAccessibleName(tr("Problems"))
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.table.setColumnWidth(1, 300)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setWordWrap(True)
        self.table.verticalHeader().setVisible(False)
        layout.addWidget(self.table, 1)
        row = QHBoxLayout()
        self.recover_button = QPushButton(tr("Recover Database"))
        self.recover_button.setToolTip(
            tr(
                "Undoes the unfinished change and keeps everything saved before it. Copies of "
                "the files are kept in the project's backups folder first."
            )
        )
        self.recover_button.clicked.connect(lambda: self.recover())
        self.find_button = QPushButton(tr("Find Files in Folder…"))
        self.find_button.setToolTip(
            tr(
                "Looks through a folder, for example an imported archive or a backup, for files "
                "whose checksum is the recorded one. A changed file is moved to the project's "
                "backups folder; nothing is deleted."
            )
        )
        self.find_button.clicked.connect(lambda: self._choose_folder())
        self.manifest_button = QPushButton(tr("Rebuild File List"))
        self.manifest_button.setToolTip(tr("Writes manifest.json again from the database."))
        self.manifest_button.clicked.connect(lambda: self.rebuild())
        self.again_button = QPushButton(tr("Check Again"))
        self.again_button.clicked.connect(lambda: self.check())
        for button in (
            self.recover_button, self.find_button, self.manifest_button, self.again_button,
        ):  # fmt: skip
            row.addWidget(button)
        row.addStretch(1)
        self.open_button = QPushButton(tr("Open Project"))
        self.open_button.clicked.connect(self._open)
        self.close_button = QPushButton(tr("Close"))
        self.close_button.clicked.connect(self.reject)
        row.addWidget(self.open_button)
        row.addWidget(self.close_button)
        layout.addLayout(row)
        self.check()

    @property
    def busy(self) -> bool:
        return self._task is not None

    def reject(self) -> None:
        if not self.busy:
            super().reject()
        elif self._task is not None:
            self._task.cancel()

    # ------------------------------------------------------------------- tasks
    def _run(self, work, done, label: str) -> None:
        if self.busy:
            return
        task = background.BackgroundTask(lambda _progress, cancel: work(cancel))

        def ended(callback, value) -> None:
            self._task = None
            callback(value)

        task.signals.succeeded.connect(lambda result: ended(done, result))
        task.signals.failed.connect(lambda exc: ended(self._failed, exc))
        self._task = task
        self.summary.setText(label)
        self._update()
        background.start(task)

    def _failed(self, exc: BaseException) -> None:
        action = getattr(exc, "user_action", None)
        text = html.escape(f"{exc}" + (f" — {action}" if action else ""))
        self._note = f"<br><span style='color:#b00020'>{text}</span>"
        if self.report is None:
            self.summary.setText(self._note)
            self._update()
        else:
            self._show(self.report)

    def check(self, note: str = "") -> None:
        self._note = note
        self._run(
            lambda _cancel: self._service.inspect_project(self.root), self._show,
            tr("Checking every file…"),
        )  # fmt: skip

    def recover(self) -> None:
        self._run(
            lambda _cancel: self._service.recover_database(self.root),
            lambda copies: self.check(
                tr("<br>Recovered. Copies of the files as they were found are in ")
                + html.escape(tr("backups/{copies_name}.", copies_name=copies.name))
            ),
            tr("Recovering the database…"),
        )

    def rebuild(self) -> None:
        self._run(
            lambda _cancel: self._service.rebuild_manifest(self.root),
            lambda _none: self.check(tr("<br>The file list was rebuilt.")),
            tr("Rebuilding the file list…"),
        )

    def _choose_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, tr("Look for files in"), str(Path.home()))
        if folder:
            self.find_files(Path(folder))

    def find_files(self, folder: Path) -> None:
        def done(result: RestoreResult) -> None:
            self.check(
                tr(
                    "<br>{n_restored} file(s) put back; {n_unresolved} still to find.",
                    n_restored=len(result.restored),
                    n_unresolved=len(result.unresolved),
                )
            )

        self._run(
            lambda cancel: self._service.restore_files(self.root, folder, cancel), done,
            tr("Looking for files with the recorded checksums…"),
        )  # fmt: skip

    # ----------------------------------------------------------------- showing
    def _show(self, report: IntegrityReport) -> None:
        self.report = report
        errors, warnings = report.errors(), report.warnings()
        if errors:
            text = tr(
                "<b style='color:#b00020'>{n_errors} problem(s) found</b>", n_errors=len(errors)
            )
        elif warnings:
            text = tr(
                "<b style='color:#9a6700'>No errors, {n_warnings} warning(s)</b>",
                n_warnings=len(warnings),
            )
        else:
            text = tr("<b style='color:#1b7f3b'>No problems found</b>")
        text += f"<br>{html.escape(str(self.root))}"
        if not errors and report.pending_migrations:
            text += tr(
                "<br>The project is from an earlier version; opening it offers to upgrade it."
            )
        is_open = self._service.is_open(self.root)
        if errors and is_open:
            text += tr("<br>Close the project to repair it.")
        self.summary.setText(text + self._note)
        self.table.setRowCount(len(report.issues))
        for row, issue in enumerate([*errors, *warnings]):
            kind = STATUS.get(
                issue.code, tr("Error") if issue.severity is Severity.ERROR else tr("Warning")
            )
            for column, value in enumerate((kind, issue.path or "", issue.message)):
                item = QTableWidgetItem(value)
                item.setToolTip(plain(value))
                item.setTextAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
                self.table.setItem(row, column, item)
        self.table.resizeRowsToContents()
        self._update()

    def _update(self) -> None:
        codes = {i.code for i in self.report.errors()} if self.report is not None else set()
        free = not self.busy and not self._service.is_open(self.root)
        self.recover_button.setEnabled(free and "database_needs_recovery" in codes)
        self.find_button.setEnabled(free and bool(codes & FILE_CODES))
        self.manifest_button.setEnabled(free and bool(codes) and codes <= MANIFEST_CODES)
        self.again_button.setEnabled(not self.busy)
        self.open_button.setEnabled(free and self.report is not None and not codes)

    def _open(self) -> None:
        self.open_requested = True
        self.accept()
