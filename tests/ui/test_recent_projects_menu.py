"""M1 in the window: File › Open Recent, the toolbar's Open arrow, and the project lock."""

from __future__ import annotations

import importlib.util

import pytest

pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("PySide6") is None, reason="PySide6 not installed"
)


@pytest.fixture
def main(app, tmp_path, monkeypatch):
    from pyr_stateplot.presentation.qt.main_window import MainWindow

    monkeypatch.setenv("PYR_STATEPLOT_DATA_DIR", str(tmp_path / "data"))
    window = MainWindow()
    yield window
    window.close_project()
    window.close()
    window.deleteLater()


def labels(window) -> list[str]:
    window._fill_recent_menu()
    return [a.text() for a in window.recent_menu.actions() if not a.isSeparator()]


def test_opened_projects_are_listed_newest_first(main, tmp_path):
    first, second = tmp_path / "First", tmp_path / "Second & Co"
    assert labels(main) == ["No recent projects", "Clear Menu"]
    assert main.create_project_at(first, "First")
    assert main.create_project_at(second, "Second")
    assert labels(main) == [
        f"Second — {second.resolve()}".replace("&", "&&"),
        f"First — {first.resolve()}",
        "Clear Menu",
    ]
    # Choosing an entry opens that project.
    main.recent_menu.actions()[1].trigger()
    assert main.session.root == first.resolve()
    assert labels(main)[0].startswith("First — ")


def test_a_moved_project_is_marked_and_can_be_removed(main, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    root = tmp_path / "Study"
    assert main.create_project_at(root, "Study")
    main.close_project()
    root.rename(tmp_path / "Moved")
    assert labels(main)[0].endswith("(not found)")
    asked: list[str] = []

    def answer(*args):
        asked.append(args[2])
        return QMessageBox.StandardButton.Yes

    monkeypatch.setattr(QMessageBox, "question", answer)
    assert not main.open_recent(root.resolve())
    assert "Remove it from the recent projects?" in asked[0]
    assert labels(main) == ["No recent projects", "Clear Menu"]


def test_clear_menu(main, tmp_path):
    assert main.create_project_at(tmp_path / "Study", "Study")
    main._fill_recent_menu()
    clear = [a for a in main.recent_menu.actions() if a.text() == "Clear Menu"][0]
    assert clear.isEnabled()
    clear.trigger()
    assert labels(main) == ["No recent projects", "Clear Menu"]


def test_toolbar_open_button_lists_recent_projects(main):
    from PySide6.QtWidgets import QToolButton

    button = main.main_toolbar.widgetForAction(main.open_action)
    assert isinstance(button, QToolButton)
    assert button.menu() is main.recent_menu
    assert button.popupMode() is QToolButton.ToolButtonPopupMode.MenuButtonPopup


def test_a_second_window_cannot_open_the_same_project(main, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    from pyr_stateplot.presentation.qt.main_window import MainWindow

    root = tmp_path / "Study"
    assert main.create_project_at(root, "Study")
    shown: list[tuple] = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: shown.append(args[1:]))
    other = MainWindow()  # its own services, as a second copy of the app would have
    try:
        assert not other.open_project_at(root)
        assert other.session is None
        assert shown and shown[0][0] == "The project could not be opened"
        assert "another window of this copy" in shown[0][1]
        assert "Close the project there first" in shown[0][1]
    finally:
        other.close()
        other.deleteLater()
    assert main.session is not None and main.session.save()  # the first still works
    main.close_project()
    assert not (root / ".pyr-stateplot.lock").exists()
