"""The user guide and the licence notices inside the program."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QUrl

from pyr_stateplot.presentation.qt import help_view
from pyr_stateplot.presentation.qt.help_view import USER_GUIDE, TextWindow


def shown(app, window):
    window.show()
    app.processEvents()
    return window


def test_the_help_menu_opens_both_texts(app):
    from pyr_stateplot.bootstrap.services import create_dataset_service, create_project_service
    from pyr_stateplot.presentation.qt.main_window import MainWindow

    main = MainWindow(create_project_service(), create_dataset_service())
    try:
        main.guide_action.trigger()
        guide = main._help_windows["guide"]
        assert guide.isVisible() and "experimental unit" in guide.page.toPlainText()
        main.notices_action.trigger()
        notices = main._help_windows["notices"]
        assert "Lesser General Public License" in notices.page.toPlainText()
        assert not hasattr(notices, "folder_button")  # the checkout has no folder of licences
        main.guide_action.trigger()
        assert main._help_windows["guide"] is guide  # not a second window
    finally:
        main.close()


def test_about_names_qt_and_its_licence(app, monkeypatch):
    """The LGPL asks for a prominent notice."""
    from pyr_stateplot.bootstrap.services import create_dataset_service, create_project_service
    from pyr_stateplot.presentation.qt import main_window

    said = []
    monkeypatch.setattr(main_window.QMessageBox, "about", lambda *a: said.append(a[-1]))
    main = main_window.MainWindow(create_project_service(), create_dataset_service())
    main._show_about()
    main.close()
    assert "Qt for Python" in said[0] and "Lesser General Public License" in said[0]


def test_a_heading_goes_to_the_top_of_the_page(app):
    window = shown(app, TextWindow("Guide", USER_GUIDE))
    try:
        names = [window.contents.item(i).text().strip() for i in range(window.contents.count())]
        assert names[0] == "PyR stateplot User Guide" and "Importing" in names
        index = names.index("Graphs")
        window.contents.setCurrentRow(index)
        app.processEvents()
        block = window._headings[index]
        top = window.page.document().documentLayout().blockBoundingRect(block).top()
        assert abs(window.page.verticalScrollBar().value() - top) <= 1 and top > 500
        assert "<b>" not in window.page.toPlainText() and "**" not in window.page.toPlainText()
    finally:
        window.close()


def test_only_web_addresses_are_opened(app, monkeypatch):
    opened = []
    monkeypatch.setattr(help_view.QDesktopServices, "openUrl", lambda u: opened.append(u.scheme()))
    window = TextWindow("Guide", USER_GUIDE)
    window.page.anchorClicked.emit(QUrl("file:///etc/hosts"))
    window.page.anchorClicked.emit(QUrl("https://cran.r-project.org"))
    assert opened == ["https"]
    window.close()


def test_a_missing_text_is_said_and_the_licence_folder_is_offered(app, tmp_path, monkeypatch):
    opened = []
    monkeypatch.setattr(
        help_view.QDesktopServices, "openUrl", lambda u: opened.append(u.toLocalFile())
    )
    window = TextWindow("Notices", tmp_path / "gone.md", folder=tmp_path)
    assert "missing from the installation" in window.page.toPlainText()
    assert window.contents.count() == 0
    window.folder_button.click()
    assert [Path(p) for p in opened] == [tmp_path]
    window.close()
