"""Settings dialog: choose which Rscript the app uses.

Empty means "search automatically" (environment variable, PATH, standard install
locations). A chosen path is checked in the background before it is saved, and
saving never happens silently: the user presses Save.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from pyr_stateplot.bootstrap.dependency_check import (
    CheckResult,
    CheckStatus,
    RscriptLocation,
    check_located_r,
)
from pyr_stateplot.bootstrap.user_settings import UserSettings, save_settings
from pyr_stateplot.presentation.qt import background
from pyr_stateplot.presentation.qt.plain_text import plain
from pyr_stateplot.presentation.texts import tr
from pyr_stateplot.shared.errors import ConfigurationError

# Given the saved choice (None = automatic), say which Rscript would be used.
Locate = Callable[[UserSettings], RscriptLocation]
CheckR = Callable[[RscriptLocation], CheckResult]

AUTOMATIC_HINT = tr(
    "Leave empty to search automatically: the PYR_STATEPLOT_RSCRIPT environment "
    "variable, then PATH, then the usual install folders. When the app is opened "
    "from Finder or the Start menu, PATH is short, so the install folders matter."
)


class SettingsDialog(QDialog):
    def __init__(
        self,
        settings: UserSettings,
        settings_file: Path,
        locate: Locate,
        check: CheckR = check_located_r,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Settings"))
        self.setMinimumWidth(560)
        self._settings_file = settings_file
        self._locate = locate
        self._check = check
        self._task: background.BackgroundTask | None = None
        self.saved: UserSettings | None = None

        heading = QLabel(tr("<b>R installation</b>"))
        hint = QLabel(AUTOMATIC_HINT)
        hint.setWordWrap(True)
        hint.setObjectName("projectHint")
        self.path_edit = QLineEdit("" if settings.rscript is None else str(settings.rscript))
        self.path_edit.setPlaceholderText(tr("Automatic"))
        self.path_edit.setAccessibleName(tr("Rscript path"))
        self.path_edit.textChanged.connect(lambda _text: self._forget_result())
        browse = QPushButton(tr("Browse…"))
        browse.clicked.connect(self._browse)
        automatic = QPushButton(tr("Use Automatic"))
        automatic.clicked.connect(lambda: self.path_edit.setText(""))
        self.check_button = QPushButton(tr("Check"))
        self.check_button.clicked.connect(self.check_now)
        row = QHBoxLayout()
        row.addWidget(self.path_edit, 1)
        row.addWidget(browse)
        row.addWidget(automatic)
        row.addWidget(self.check_button)

        self.result_label = QLabel("")
        self.result_label.setWordWrap(True)
        self.result_label.setTextFormat(Qt.TextFormat.PlainText)
        self.result_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.save)
        buttons.rejected.connect(self.reject)
        self.save_button = buttons.button(QDialogButtonBox.StandardButton.Save)

        layout = QVBoxLayout(self)
        layout.addWidget(heading)
        layout.addWidget(hint)
        layout.addLayout(row)
        layout.addWidget(self.result_label)
        layout.addStretch(1)
        layout.addWidget(buttons)
        self.check_now()

    # ----------------------------------------------------------------- choice
    def chosen(self) -> UserSettings:
        """The settings the form describes; raises ConfigurationError if invalid."""
        text = self.path_edit.text().strip()
        if not text:
            return UserSettings()
        path = Path(text).expanduser()
        if not path.is_absolute():
            raise ConfigurationError(tr("Enter the full path to Rscript, or leave it empty"))
        return UserSettings(rscript=path)

    def _browse(self) -> None:
        start = self.path_edit.text().strip() or str(Path.home())
        name, _filter = QFileDialog.getOpenFileName(self, tr("Choose Rscript"), start)
        if name:
            self.path_edit.setText(name)

    def _forget_result(self) -> None:
        self.result_label.setText(tr("Not checked yet. Press Check to try this R."))

    # ------------------------------------------------------------------ check
    def check_now(self) -> None:
        try:
            choice = self.chosen()
        except ConfigurationError as exc:
            self.result_label.setText(str(exc))
            return
        location = self._locate(choice)
        self.result_label.setText(tr("Checking R…"))
        self.check_button.setEnabled(False)
        task = background.BackgroundTask(lambda _progress, _cancel: self._check(location))
        task.signals.succeeded.connect(self._checked)
        task.signals.failed.connect(self._check_failed)
        self._task = task
        background.start(task)

    def _checked(self, result: CheckResult) -> None:
        self.check_button.setEnabled(True)
        path = result.details.get("path")
        prefix = tr("Ready") if result.status is CheckStatus.OK else tr("Problem")
        lines = [f"{prefix}: {result.summary}"]
        if path:
            lines.append(tr("Rscript: {path}", path=path))
        self.result_label.setText("\n".join(lines))

    def _check_failed(self, exc: BaseException) -> None:
        self.check_button.setEnabled(True)
        self.result_label.setText(tr("The check could not run: {exc}", exc=exc))

    # ------------------------------------------------------------------- save
    def save(self) -> None:
        try:
            choice = self.chosen()
            if choice.rscript is not None and not choice.rscript.is_file():
                raise ConfigurationError(
                    tr("There is no file at {rscript}", rscript=choice.rscript)
                )
            save_settings(self._settings_file, choice)
        except (ConfigurationError, OSError) as exc:
            QMessageBox.warning(self, tr("Settings not saved"), plain(str(exc)))
            return
        self.saved = choice
        self.accept()
