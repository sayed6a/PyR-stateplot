"""Qt application start-up and shutdown."""

from __future__ import annotations

import sys
import threading
from collections.abc import Sequence

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QApplication

from pyr_stateplot import APP_DISPLAY_NAME, __version__
from pyr_stateplot.bootstrap.app_config import AppConfig, load_config
from pyr_stateplot.bootstrap.dependency_check import CheckStatus, check_located_r, locate_rscript
from pyr_stateplot.bootstrap.services import create_dataset_service, create_project_service
from pyr_stateplot.presentation.qt import keyboard, theme
from pyr_stateplot.presentation.qt.main_window import MainWindow
from pyr_stateplot.shared.logging_config import configure_logging


class RuntimeProbe(QObject):
    """Runs the R check on a worker thread and reports back on the GUI thread."""

    finished = Signal(str, bool)

    def start(self, config: AppConfig) -> None:
        worker = threading.Thread(target=self._run, args=(config,), name="r-probe", daemon=True)
        worker.start()

    def _run(self, config: AppConfig) -> None:
        result = check_located_r(locate_rscript(config))
        self.finished.emit(result.summary, result.status is CheckStatus.OK)


def main(argv: Sequence[str] | None = None) -> int:
    config = load_config()
    logger = configure_logging(config.log_dir)
    logger.info("starting %s %s", APP_DISPLAY_NAME, __version__)

    app = QApplication.instance() or QApplication(list(sys.argv if argv is None else argv))
    app.setApplicationName(APP_DISPLAY_NAME)
    app.setApplicationVersion(__version__)
    theme.apply(app)
    keyboard.set_up(app)
    app.aboutToQuit.connect(lambda: logger.info("application shutting down"))

    window = MainWindow(create_project_service(), create_dataset_service())
    probe = RuntimeProbe()
    probe.finished.connect(window.show_environment_status)
    probe.finished.connect(lambda summary, ok: logger.info("R check (ok=%s): %s", ok, summary))
    probe.start(config)
    window.show()

    exit_code = app.exec()
    logger.info("exited with code %s", exit_code)
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
