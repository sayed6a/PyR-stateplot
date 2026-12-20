"""Reads requests, runs them on the right thread and writes responses.

The host owns this process. When its end of standard input closes (the normal way to stop,
and what happens if the host crashes), running work is cancelled, the project is closed and
the process ends, so neither this process nor R outlives the window.
"""

from __future__ import annotations

import logging
import threading
from concurrent.futures import Future, ThreadPoolExecutor
from typing import Any, BinaryIO

from pyr_stateplot import __version__
from pyr_stateplot.domain.errors import ProjectError
from pyr_stateplot.interfaces.jsonl import protocol
from pyr_stateplot.interfaces.jsonl.backend import USES_PROJECT, Backend
from pyr_stateplot.shared.errors import PyrStateplotError

MAX_ACTIVE_REQUESTS = 64
_log = logging.getLogger(__name__)


class RequestCancelledError(ProjectError):
    code = "cancelled"


class Server:
    def __init__(self, backend: Backend, source: BinaryIO, sink: BinaryIO) -> None:
        self._backend = backend
        self._source = source
        self._sink = sink
        self._write_lock = threading.Lock()
        self._lock = threading.Lock()
        # request ID -> (operation, cancel)
        self._active: dict[str, tuple[str, threading.Event]] = {}
        self._lanes = {
            name: ThreadPoolExecutor(1, thread_name_prefix=name)
            for name in ("main", "analysis", "graphics")
        }

    # ------------------------------------------------------------------ messages
    def _send(self, message: dict[str, Any]) -> None:
        request_id = message.get("request_id")
        try:
            line = protocol.encode(message)
        except (TypeError, ValueError):
            _log.exception("a message could not be written as JSON")
            line = protocol.encode(
                protocol.failure(request_id, "internal_error", "The answer could not be sent")
            )
        if len(line) > protocol.MAX_RESPONSE_BYTES:
            line = protocol.encode(
                protocol.failure(request_id, "response_too_large", "The answer is too large")
            )
        with self._write_lock:
            try:
                self._sink.write(line)
                self._sink.flush()
            except (OSError, ValueError):  # the host has gone; end of input follows
                _log.warning("the host is no longer reading")

    def serve(self) -> None:
        self._send({"type": "ready", "app_version": __version__})
        try:
            while True:
                line = self._source.readline(protocol.MAX_REQUEST_BYTES + 1)
                if not line:
                    break
                if not line.endswith(b"\n"):  # too long: skip the rest of it
                    while (rest := self._source.readline(65536)) and not rest.endswith(b"\n"):
                        pass
                if line.strip():
                    self._accept(line)
        finally:
            self.close()

    def close(self) -> None:
        with self._lock:
            for _, event in self._active.values():
                event.set()
        for name in ("analysis", "graphics"):
            self._lanes[name].shutdown(wait=True)
        # SQLite connections belong to the thread that opened them.
        self._lanes["main"].submit(self._backend.close).add_done_callback(self._log_crash)
        self._lanes["main"].shutdown(wait=True)

    # ------------------------------------------------------------------ requests
    def _accept(self, line: bytes) -> None:
        try:
            request = protocol.parse_request(line)
        except protocol.ProtocolError as exc:
            self._send(protocol.failure(exc.request_id, exc.code, exc.message))
            return
        if request.operation == "cancel":
            with self._lock:
                target = self._active.get(request.params.target_request_id)
            if target is not None:
                target[1].set()
            self._send(protocol.response(request.request_id, {"found": target is not None}))
            return
        lane = self._backend.lane(request.operation)
        event = threading.Event()
        problem = None
        with self._lock:
            if request.request_id in self._active:
                # Not answered under the same ID, which belongs to the first request.
                problem = (None, "duplicate_request", "This request ID is in use")
            elif len(self._active) >= MAX_ACTIVE_REQUESTS:
                problem = (request.request_id, "busy", "Too many requests are waiting")
            elif request.operation in ("project.open", "project.close") and any(
                operation in USES_PROJECT for operation, _ in self._active.values()
            ):
                problem = (request.request_id, "busy", "An analysis or a graph is still running")
            else:
                self._active[request.request_id] = (request.operation, event)
        if problem is not None:
            self._send(protocol.failure(*problem))
            return
        future = self._lanes[lane].submit(self._run, request, event)
        future.add_done_callback(self._log_crash)

    @staticmethod
    def _log_crash(future: Future[None]) -> None:
        if not future.cancelled() and (exc := future.exception()) is not None:
            _log.error("request handling failed", exc_info=exc)

    def _run(self, request: protocol.Request, event: threading.Event) -> None:
        def report(label: str, fraction: float | None) -> None:
            self._send(protocol.progress(request.request_id, label, fraction))

        try:
            if event.is_set():
                raise RequestCancelledError("Cancelled")
            answer = protocol.response(
                request.request_id, self._backend.run(request, report, event.is_set)
            )
        except PyrStateplotError as exc:
            action = getattr(exc, "user_action", None)
            answer = protocol.failure(request.request_id, exc.code, exc.message, action)
        except Exception:
            _log.exception("unexpected error in %s", request.operation)
            answer = protocol.failure(
                request.request_id,
                "internal_error",
                "Something unexpected went wrong",
                "Try again; the details are in the log.",
            )
        with self._lock:
            del self._active[request.request_id]
        self._send(answer)
