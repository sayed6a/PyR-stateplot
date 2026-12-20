"""Application logging configuration (standard library ``logging``).

Logs go to standard error and, when a directory is given, to a size-limited
rotating file. Configuration is idempotent: calling it again replaces the
handlers this module installed instead of adding duplicates.
"""

from __future__ import annotations

import logging
import logging.handlers
import traceback
from pathlib import Path

LOGGER_NAME = "pyr_stateplot"
LOG_FILE_NAME = "pyr_stateplot.log"
_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"
_HANDLER_MARK = "_pyr_stateplot_handler"


def failure_text(exc: BaseException) -> str:
    """An error for the log: what kind and where, without its message.

    Messages can quote cells, names and folders of a project. They are shown to the user; a
    log that is sent along with a problem report must not contain them (PRD v1.0 section 18.5).
    """
    text = f"{type(exc).__name__} [{getattr(exc, 'code', 'unexpected')}]"
    frames = traceback.extract_tb(exc.__traceback__)
    return f"{text} at {Path(frames[-1].filename).name}:{frames[-1].lineno}" if frames else text


def configure_logging(log_dir: Path | None = None, level: int = logging.INFO) -> logging.Logger:
    """Configure and return the application root logger."""
    logger = logging.getLogger(LOGGER_NAME)
    logger.setLevel(level)
    logger.propagate = False

    for handler in [h for h in logger.handlers if getattr(h, _HANDLER_MARK, False)]:
        logger.removeHandler(handler)
        handler.close()

    formatter = logging.Formatter(_FORMAT)
    handlers: list[logging.Handler] = [logging.StreamHandler()]
    if log_dir is not None:
        log_dir.mkdir(parents=True, exist_ok=True)
        handlers.append(
            logging.handlers.RotatingFileHandler(
                log_dir / LOG_FILE_NAME, maxBytes=2_000_000, backupCount=3, encoding="utf-8"
            )
        )
    for handler in handlers:
        handler.setFormatter(formatter)
        setattr(handler, _HANDLER_MARK, True)
        logger.addHandler(handler)
    return logger
