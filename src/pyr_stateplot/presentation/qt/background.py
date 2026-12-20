"""Run long operations off the GUI thread and report back with Qt signals.

Every task ends in exactly one of ``succeeded`` or ``failed``; cancellation is
cooperative (the operation checks ``cancel()`` between safe steps) and arrives
as a failure carrying the operation's cancellation error.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal

from pyr_stateplot.domain.errors import OutOfMemoryError

Operation = Callable[[Callable[[str, float | None], None], Callable[[], bool]], Any]


class TaskSignals(QObject):
    progress = Signal(str, object)
    succeeded = Signal(object)
    failed = Signal(object)


class BackgroundTask(QRunnable):
    def __init__(self, operation: Operation) -> None:
        super().__init__()
        self.setAutoDelete(False)  # the owner keeps a reference until it finishes
        self.signals = TaskSignals()
        self._operation = operation
        self._cancel = threading.Event()
        self.done = threading.Event()

    def cancel(self) -> None:
        self._cancel.set()

    def run(self) -> None:
        try:
            result = self._operation(self._report, self._cancel.is_set)
        except BaseException as exc:  # reported to the GUI thread, never swallowed
            self.done.set()
            self.signals.failed.emit(OutOfMemoryError() if isinstance(exc, MemoryError) else exc)
            return
        self.done.set()
        self.signals.succeeded.emit(result)

    def _report(self, label: str, fraction: float | None) -> None:
        self.signals.progress.emit(label, fraction)


_RUNNING: set[BackgroundTask] = set()


def start(task: BackgroundTask) -> None:
    """Start ``task`` on the shared thread pool, keeping it alive until it finishes."""
    _RUNNING.add(task)
    task.signals.succeeded.connect(lambda _result: _RUNNING.discard(task))
    task.signals.failed.connect(lambda _exc: _RUNNING.discard(task))
    QThreadPool.globalInstance().start(task)


def cancel_all() -> None:
    for task in list(_RUNNING):
        task.cancel()


def wait_for_all(timeout_ms: int = 30_000) -> bool:
    return QThreadPool.globalInstance().waitForDone(timeout_ms)
