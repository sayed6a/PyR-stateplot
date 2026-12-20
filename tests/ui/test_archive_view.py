"""Offscreen Qt tests for P6: export and import archives, check and repair a project."""

from __future__ import annotations

import importlib.util
import shutil

import pytest

from tests.fixtures.analysis import StubEngine

pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("PySide6") is None, reason="PySide6 not installed"
)


@pytest.fixture
def window(app, tmp_path, data_files):
    from tests.ui.test_analysis_view import make_window, prepare_reference
    from tests.ui.test_data_grid import wait_until

    main = make_window(tmp_path, StubEngine())
    main.ask_unsaved = lambda _what: "discard"
    main.checks = []
    main.on_check = lambda dialog: None

    def exec_check(dialog):
        wait_until(lambda: not dialog.busy)
        main.checks.append(dialog)
        main.on_check(dialog)

    main.exec_check = exec_check
    dialog = prepare_reference(main, data_files)
    dialog.start()
    wait_until(lambda: not dialog.busy)
    yield main
    main.close()
    main.deleteLater()


def settle(dialog):
    from tests.ui.test_data_grid import wait_until

    wait_until(lambda: not dialog.busy)


def exported(window, path):
    dialog = window.export_archive_dialog()
    dialog.destination.setText(str(path))
    dialog.start()
    settle(dialog)
    return dialog


def test_export_and_import_through_the_window(window, tmp_path):
    from tests.ui.test_graph_figure_view import make_figure

    make_figure(window)
    root = window.session.root
    (root / ".env").write_text("secret")
    dialog = window.export_archive_dialog()
    assert "not encrypted" in dialog.status.text()
    assert dialog.exports.isChecked() and dialog.hide_folders.isChecked()
    assert dialog.target() == root.parent / "Study.zip"
    dialog.destination.setText(str(tmp_path / "out"))
    dialog.start()
    assert dialog.busy and not dialog.start_button.isEnabled() and dialog.stop_button.isEnabled()
    settle(dialog)
    assert (tmp_path / "out.zip").is_file()
    assert "Exported and checked" in dialog.status.text() and ".env" in dialog.status.text()
    assert dialog.folder_button.isEnabled() and dialog.progress.isHidden()
    dialog.close()

    incoming = window.import_archive_dialog()
    assert not incoming.start_button.isEnabled()
    incoming.open_archive(tmp_path / "out.zip")
    settle(incoming)
    assert "Study" in incoming.status.text() and incoming.start_button.isEnabled()
    assert incoming.name.text() == "Study"
    incoming.start()  # the folder exists: refused, nothing replaced
    settle(incoming)
    assert "already exists" in incoming.status.text() and incoming.imported_root is None
    incoming.name.setText("Study copy")
    incoming.start()
    settle(incoming)
    assert incoming.result() == incoming.DialogCode.Accepted
    assert window.open_project_at(incoming.imported_root)
    assert window.session.root == (tmp_path / "Study copy").resolve()
    assert window.figure_list.count() == 1 and window.graph_list.count() == 2
    assert window.analysis_list.count() == 1


def test_replacing_an_archive_is_asked(window, tmp_path):
    target = tmp_path / "a.zip"
    target.write_text("something else")
    dialog = window.export_archive_dialog()
    dialog.destination.setText(str(target))
    dialog.ask_replace = lambda path: False
    dialog.start()
    assert not dialog.busy and target.read_text() == "something else"
    dialog.ask_replace = lambda path: True
    dialog.start()
    settle(dialog)
    assert target.read_bytes()[:2] == b"PK"


def test_stopping_an_export(window, tmp_path, monkeypatch):
    import threading

    from pyr_stateplot.domain.errors import ArchiveCancelledError

    entered = threading.Event()

    def slow(*_args, progress, cancel, **_kwargs):
        entered.set()
        while not cancel():
            pass
        raise ArchiveCancelledError("Stopped before it finished")

    monkeypatch.setattr(window._archives, "export", slow)
    dialog = window.export_archive_dialog()
    dialog.start()
    assert entered.wait(5)
    assert not window.close_project()  # the project stays open while it is being archived
    dialog.reject()  # the first attempt to close stops the work
    assert dialog.status.text() == "Stopping…"
    settle(dialog)
    assert "Stopped" in dialog.status.text() and dialog.start_button.isEnabled()


@pytest.fixture(autouse=True)
def quiet(monkeypatch):
    """Message boxes would wait for a click."""
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QMessageBox

    shown = []
    for name in ("information", "warning"):
        monkeypatch.setattr(QMessageBox, name, lambda *args: shown.append(args[1:]))
    return shown


def test_export_failure_is_explained(window, tmp_path):
    dialog = exported(window, tmp_path / "missing folder" / "a.zip")
    assert "does not exist" in dialog.status.text() and "Exported" not in dialog.status.text()


def test_unsaved_work_is_asked_about(window):
    from pyr_stateplot.domain.graph import GraphType
    from tests.ui.test_graph_figure_view import new_graph

    new_graph(window, GraphType.STRIP)
    window.ask_unsaved = lambda _what: "cancel"
    assert window.export_archive_dialog() is None
    window.ask_unsaved = lambda _what: "save"
    assert window.export_archive_dialog() is not None
    assert window.graph_list.count() == 1


def test_not_an_archive(window, tmp_path):
    bad = tmp_path / "bad.zip"
    bad.write_text("nothing")
    dialog = window.import_archive_dialog()
    dialog.open_archive(bad)
    settle(dialog)
    assert "not a complete ZIP" in dialog.status.text() and not dialog.start_button.isEnabled()


def test_menu_follows_the_project(window):
    assert window.export_archive_action.isEnabled()
    assert window.close_project()
    assert not window.export_archive_action.isEnabled()
    assert window.import_archive_action.isEnabled() and window.check_action.isEnabled()
    assert window.export_archive_dialog() is None


def test_checking_a_healthy_open_project(window):
    window._check_chosen_project()
    [dialog] = window.checks
    assert "No problems found" in dialog.summary.text() and dialog.table.rowCount() == 0
    assert not dialog.open_button.isEnabled()  # it is open already
    assert window.session is not None


def test_missing_file_is_found_again_and_the_project_opens(window, tmp_path):
    root = window.session.root
    raw = next((root / "data" / "raw").rglob("*.csv"))
    window.close_project()
    (tmp_path / "elsewhere").mkdir()
    shutil.move(raw, tmp_path / "elsewhere" / "moved.csv")
    (tmp_path / "nothing here").mkdir()

    def repair(dialog):
        assert dialog.table.item(0, 0).text() == "Missing file"
        assert dialog.table.item(0, 1).text() == raw.relative_to(root).as_posix()
        assert dialog.find_button.isEnabled() and not dialog.recover_button.isEnabled()
        assert not dialog.open_button.isEnabled() and not dialog.manifest_button.isEnabled()
        dialog.find_files(tmp_path / "nothing here")
        settle(dialog)
        assert "1 still to find" in dialog.summary.text() and dialog.table.rowCount() == 1
        dialog.find_files(tmp_path / "elsewhere")
        settle(dialog)
        assert "1 file(s) put back" in dialog.summary.text()
        dialog._open()

    window.on_check = repair
    assert window.open_project_at(root)
    assert window.session.root == root and raw.is_file()


def test_interrupted_write_is_recovered(window):
    from tests.integration.test_recovery import interrupt

    root = window.session.root
    window.close_project()
    interrupt(root, "journal")

    def repair(dialog):
        assert dialog.recover_button.isEnabled()
        dialog.recover()
        settle(dialog)
        assert "Recovered" in dialog.summary.text()
        assert "backups/recovery-" in dialog.summary.text()
        dialog._open()

    window.on_check = repair
    assert window.open_project_at(root)
    assert window.analysis_list.count() == 1


def test_broken_file_list_is_rebuilt(window):
    root = window.session.root
    window.close_project()
    (root / "manifest.json").write_text("{")

    def repair(dialog):
        assert dialog.manifest_button.isEnabled() and not dialog.find_button.isEnabled()
        dialog.rebuild()
        settle(dialog)
        assert "No problems" in dialog.summary.text()

    window.on_check = repair
    assert not window.open_project_at(root)  # repaired, but the user did not ask to open it
    assert window.session is None
    window.on_check = lambda dialog: None
    assert window.open_project_at(root)


def test_open_project_cannot_be_repaired(window):
    root = window.session.root
    next((root / "data" / "raw").rglob("*.csv")).unlink()
    window._check_chosen_project()
    [dialog] = window.checks
    assert "Close the project to repair it" in dialog.summary.text()
    assert not dialog.find_button.isEnabled()


def test_a_failed_repair_is_explained(window, monkeypatch):
    from pyr_stateplot.domain.errors import RecoveryError

    window._check_chosen_project()
    [dialog] = window.checks

    def fail(_root):
        raise RecoveryError("It did not work", user_action="Import an archive.")

    monkeypatch.setattr(window._projects, "recover_database", fail)
    dialog.recover()
    settle(dialog)
    assert "It did not work — Import an archive." in dialog.summary.text()
