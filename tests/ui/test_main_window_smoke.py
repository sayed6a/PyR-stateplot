"""Offscreen Qt smoke test (skipped when PySide6 is not installed)."""

import importlib.util
import os
import unittest

HAVE_QT = importlib.util.find_spec("PySide6") is not None


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class MainWindowSmokeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def test_window_builds_and_closes(self):
        from pyr_stateplot.presentation.qt.main_window import WINDOW_TITLE, MainWindow

        window = MainWindow()
        window.show()
        self.assertEqual(window.windowTitle(), WINDOW_TITLE)
        menu_titles = [action.text() for action in window.menuBar().actions()]
        self.assertEqual(
            menu_titles,
            [
                "&File",
                "&Edit",
                "&Data",
                "E&xperiment",
                "&Analysis",
                "&Graph",
                "F&igure",
                "&Report",
                "&View",
                "&Help",
            ],
        )
        window.show_environment_status("R was not found", ok=False)
        self.assertTrue(window.statusBar().currentMessage().startswith("Setup warning:"))
        self.assertTrue(window.close())

    def test_about_box_names_the_licence(self):
        from unittest import mock

        from pyr_stateplot.presentation.qt.main_window import MainWindow, QMessageBox

        window = MainWindow()
        with mock.patch.object(QMessageBox, "about") as about:
            window._show_about()
        text = about.call_args.args[2]
        self.assertIn("Sayed Abdullah and PyR stateplot contributors", text)
        self.assertIn("GNU General Public License", text)
        self.assertIn("NO WARRANTY", text)
        self.assertNotIn("All rights reserved", text)
        window.close()
