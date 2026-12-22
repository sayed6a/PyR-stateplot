"""Settings dialog: choosing Rscript, checking it and saving the choice."""

from __future__ import annotations

import importlib.util
import os
import stat
from pathlib import Path

import pytest

from tests.ui.test_data_grid import wait_until

pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("PySide6") is None, reason="PySide6 not installed"
)


def fake_rscript(folder: Path) -> Path:
    path = folder / "bin" / "Rscript"
    path.parent.mkdir(parents=True)
    path.write_text("#!/bin/sh\n", encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return path


@pytest.fixture
def dialog_parts(app, tmp_path):
    from pyr_stateplot.bootstrap.dependency_check import (
        CheckResult,
        CheckStatus,
        RscriptLocation,
        RscriptSource,
    )

    located: list[object] = []

    def locate(choice):
        located.append(choice)
        if choice.rscript is None:
            return RscriptLocation(Path("/auto/Rscript"), RscriptSource.PATH)
        return RscriptLocation(choice.rscript, RscriptSource.SETTINGS)

    def check(location):
        return CheckResult(
            "R", CheckStatus.OK, f"R 4.5.2 ({location.describe()})", {"path": str(location.path)}
        )

    return tmp_path / "data" / "settings.json", locate, check, located


def make_dialog(parts, settings=None):
    from pyr_stateplot.bootstrap.user_settings import UserSettings
    from pyr_stateplot.presentation.qt.settings_dialog import SettingsDialog

    file, locate, check, _located = parts
    return SettingsDialog(settings or UserSettings(), file, locate, check)


def test_opening_checks_the_r_that_would_be_used(dialog_parts):
    dialog = make_dialog(dialog_parts)
    try:
        assert dialog.path_edit.text() == ""
        assert dialog.path_edit.placeholderText() == "Automatic"
        wait_until(lambda: dialog.result_label.text().startswith("Ready"))
        assert "found on PATH" in dialog.result_label.text()
        assert f"Rscript: {Path('/auto/Rscript')}" in dialog.result_label.text()
        dialog.path_edit.setText(os.path.abspath("/some/where/Rscript"))
        assert "Not checked yet" in dialog.result_label.text()
        dialog.check_now()
        wait_until(lambda: "chosen in Settings" in dialog.result_label.text())
        dialog.path_edit.setText("relative/Rscript")
        dialog.check_now()
        assert "full path" in dialog.result_label.text()
    finally:
        dialog.deleteLater()


def test_saving_a_chosen_rscript_and_going_back_to_automatic(dialog_parts, tmp_path):
    from pyr_stateplot.bootstrap.user_settings import UserSettings, load_settings

    file = dialog_parts[0]
    rscript = fake_rscript(tmp_path / "R")
    dialog = make_dialog(dialog_parts)
    try:
        dialog.path_edit.setText(str(rscript))
        dialog.save()
        assert dialog.saved == UserSettings(rscript=rscript)
        assert load_settings(file) == UserSettings(rscript=rscript)
    finally:
        dialog.deleteLater()

    dialog = make_dialog(dialog_parts, UserSettings(rscript=rscript))
    try:
        assert dialog.path_edit.text() == str(rscript)
        dialog.path_edit.setText("")
        dialog.save()
        assert load_settings(file) == UserSettings()
    finally:
        dialog.deleteLater()


def test_a_missing_file_is_not_saved(dialog_parts, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    shown: list[tuple] = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: shown.append(args[1:]))
    dialog = make_dialog(dialog_parts)
    try:
        dialog.path_edit.setText(str(tmp_path / "no" / "Rscript"))
        dialog.save()
        assert dialog.saved is None
        assert shown and "There is no file" in shown[0][1]
        assert not dialog_parts[0].exists()
    finally:
        dialog.deleteLater()


def test_main_window_settings_use_the_data_folder_and_refresh_r(app, tmp_path, monkeypatch):
    from PySide6.QtGui import QAction

    from pyr_stateplot.bootstrap.user_settings import UserSettings, save_settings
    from pyr_stateplot.presentation.qt.main_window import MainWindow

    data = tmp_path / "data"
    rscript = fake_rscript(tmp_path / "R")
    save_settings(data / "settings.json", UserSettings(rscript=rscript))
    monkeypatch.setenv("PYR_STATEPLOT_DATA_DIR", str(data))
    monkeypatch.delenv("PYR_STATEPLOT_RSCRIPT", raising=False)

    main = MainWindow()
    refreshed: list[bool] = []
    monkeypatch.setattr(
        main._analyses, "runtime_check", lambda *, refresh=False: refreshed.append(refresh)
    )
    try:
        assert main.settings_action.menuRole() is QAction.MenuRole.PreferencesRole
        dialog = main.settings_dialog()
        try:
            assert dialog.path_edit.text() == str(rscript)
            wait_until(lambda: dialog.check_button.isEnabled())
        finally:
            dialog.deleteLater()

        # The saved path points at a file that is not R, so the check reports a problem
        # and names where the path came from.
        main.refresh_r_status()
        wait_until(lambda: main.runtime_label.text() != "Checking R installation…")
        assert refreshed == [True]
        assert main.runtime_label.text().startswith("Setup warning:")
        assert "chosen in Settings" in main.runtime_label.text()
    finally:
        main.close()
        main.deleteLater()
