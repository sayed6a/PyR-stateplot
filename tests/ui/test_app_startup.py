"""Run the real Qt start-up path offscreen: launch, R probe, quit, exit code."""

import importlib.util
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

HAVE_QT = importlib.util.find_spec("PySide6") is not None
INITIAL_MESSAGE = "Checking R installation…"
PROBE_DEADLINE_SECONDS = 30.0


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class AppStartupTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def test_main_launches_reports_r_status_and_exits_cleanly(self):
        from PySide6.QtCore import Qt, QTimer
        from PySide6.QtWidgets import QApplication

        from pyr_stateplot.presentation.qt import keyboard
        from pyr_stateplot.presentation.qt import main as qt_main
        from pyr_stateplot.presentation.qt.main_window import MainWindow
        from pyr_stateplot.shared.logging_config import configure_logging

        captured: dict[str, str] = {}
        started = time.monotonic()
        poller = QTimer()
        poller.setInterval(100)

        def poll() -> None:
            windows = [
                w
                for w in QApplication.topLevelWidgets()
                if isinstance(w, MainWindow) and w.isVisible()  # not windows of other tests
            ]
            message = windows[0].statusBar().currentMessage() if windows else ""
            timed_out = time.monotonic() - started > PROBE_DEADLINE_SECONDS
            if (message and message != INITIAL_MESSAGE) or timed_out:
                captured["message"] = message
                poller.stop()
                for window in windows:
                    window.close()
                QApplication.instance().quit()

        poller.timeout.connect(poll)
        poller.start()

        with tempfile.TemporaryDirectory() as tmp:
            env = {"PYR_STATEPLOT_DATA_DIR": str(Path(tmp) / "data")}
            with mock.patch.dict(os.environ, env):
                hints = self.app.styleHints()
                hints.setTabFocusBehavior(Qt.TabFocusBehavior.TabFocusTextControls)
                exit_code = qt_main.main(["pyr-stateplot"])
            log_file = Path(tmp) / "data" / "logs" / "pyr_stateplot.log"
            log_text = log_file.read_text(encoding="utf-8")
            configure_logging()  # closes the file: Windows deletes no open file

        self.assertEqual(exit_code, 0)
        # Tab reaches buttons too, whatever the system setting (ADR-028).
        self.assertEqual(hints.tabFocusBehavior(), Qt.TabFocusBehavior.TabFocusAllControls)
        self.assertTrue(self.app.focusChanged.disconnect(keyboard._focus_changed))
        self.assertNotEqual(captured.get("message", INITIAL_MESSAGE), INITIAL_MESSAGE)
        self.assertTrue(
            captured["message"].startswith(("R ", "Setup warning:")), captured["message"]
        )
        self.assertIn("starting PyR stateplot", log_text)
        self.assertIn("application shutting down", log_text)
        self.assertIn("exited with code 0", log_text)
