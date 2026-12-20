"""The JSON Lines backend as a real child process: workflow, errors, cancelling, shutting down."""

from __future__ import annotations

import io
import json
import os
import queue
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from pyr_stateplot.bootstrap import services
from pyr_stateplot.interfaces.jsonl import protocol
from pyr_stateplot.interfaces.jsonl.server import MAX_ACTIVE_REQUESTS, Server
from tests.fixtures.analysis import FAKE_SUPPORTED, REAL_RSCRIPT, make_fake_rscript
from tests.fixtures.demo import create_reference_project

SRC = Path(__file__).resolve().parents[2] / "src"
needs_r = pytest.mark.skipif(REAL_RSCRIPT is None, reason="Rscript not on PATH: NOT RUN")
needs_fake = pytest.mark.skipif(not FAKE_SUPPORTED, reason="needs executable scripts")


class Child:
    def __init__(self, preview: Path, **env: str) -> None:
        self.process = subprocess.Popen(
            [sys.executable, "-m", "pyr_stateplot.interfaces.jsonl", "--preview-dir", str(preview)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=dict(os.environ, PYTHONPATH=str(SRC), **env),
        )
        self.messages: queue.Queue = queue.Queue()
        self.stderr = b""
        self._threads = [
            threading.Thread(target=self._read, daemon=True),
            threading.Thread(target=self._drain, daemon=True),
        ]
        for thread in self._threads:
            thread.start()
        self.count = 0
        assert self.next()["type"] == "ready"

    def _read(self) -> None:
        for text in self.process.stdout:
            self.messages.put(json.loads(text))  # anything but JSON fails the test
        self.messages.put(None)

    def _drain(self) -> None:
        self.stderr = self.process.stderr.read()

    def next(self, timeout: float = 60):
        return self.messages.get(timeout=timeout)

    def raw(self, data: bytes) -> None:
        self.process.stdin.write(data)
        self.process.stdin.flush()

    def send(self, operation: str, **params) -> str:
        self.count += 1
        request_id = f"t{self.count}"
        self.raw(
            json.dumps(
                {
                    "protocol_version": "1.0",
                    "request_id": request_id,
                    "operation": operation,
                    "params": params,
                }
            ).encode()
            + b"\n"
        )
        return request_id

    def answer(self, request_id: str) -> dict:
        """The answer to one request; other messages that arrive first are dropped."""
        while True:
            message = self.next()
            assert message is not None, self.stderr
            if message["type"] == "response" and message["request_id"] == request_id:
                return message

    def ok(self, operation: str, **params) -> dict:
        message = self.answer(self.send(operation, **params))
        assert message["ok"], message
        return message["result"]

    def error(self, operation: str, **params) -> str:
        message = self.answer(self.send(operation, **params))
        assert not message["ok"], message
        return message["error"]["code"]

    def close(self) -> int:
        if not self.process.stdin.closed:
            self.process.stdin.close()
        code = self.process.wait(timeout=30)
        for thread in self._threads:
            thread.join(timeout=10)
        self.process.stdout.close()
        self.process.stderr.close()
        return code


@pytest.fixture(scope="module")
def template(tmp_path_factory, data_files):
    root = tmp_path_factory.mktemp("jsonl") / "Reference"
    return create_reference_project(root, data_files["reference_groups.csv"])


@pytest.fixture
def reference(template, tmp_path):
    root = tmp_path / "Reference"
    shutil.copytree(template["root"], root)
    return template | {"root": str(root)}


@pytest.fixture
def preview(tmp_path):
    folder = tmp_path / "previews"
    folder.mkdir()
    return folder


@pytest.fixture
def start(preview):
    children = []

    def launch(**env):
        children.append(Child(preview, **env))
        return children[-1]

    yield launch
    for child in children:
        child.close()


def run_params(reference, model="equal"):
    return {
        "experiment_id": reference["experiment_id"],
        "dataset_version_id": reference["dataset_version_id"],
        "variance_model": model,
    }


@needs_r
def test_the_reference_workflow_gives_the_stored_reference_result(start, reference, preview):
    child = start()
    opened = child.ok("project.open", path=reference["root"])
    assert opened["name"] == "Reference"
    [dataset] = child.ok("dataset.list")["datasets"]
    assert (dataset["row_count"], [c["name"] for c in dataset["columns"]]) == (
        18,
        ["unit_id", "group", "response"],
    )
    rows = child.ok(
        "dataset.rows", dataset_version_id=dataset["dataset_version_id"], start=0, count=512
    )
    source = Path("prototype_data/reference_groups.csv").read_text(encoding="utf-8").split()
    assert [",".join(r) for r in rows["rows"]] == source[1:]
    [experiment] = child.ok("experiment.list")["experiments"]
    assert experiment["units"] == 18
    assert experiment["mappings"] == [
        {"dataset_version_id": dataset["dataset_version_id"], "validation": "valid"}
    ]

    request_id = child.send("analysis.run", **run_params(reference))
    progress = []
    while (message := child.next())["type"] == "progress":
        assert message["request_id"] == request_id
        progress.append(message["label"])
    assert progress == ["Recording the analysis revision", "Running R", "Storing the result"]
    run = message["result"]["run"]
    assert run["status"] == "completed" and run["review_status"] == "not_reviewed"
    assert run["result"]["test"]["statistic"] == pytest.approx(61.0, abs=1e-10)
    assert run["result"]["test"]["p_value"] == pytest.approx(6.2413737382227e-08, abs=1e-12)
    assert run["tables"][0]["rows"][0][:4] == ["F = 61", "2", "15", "6.241e-08"]

    graph = child.ok(
        "graph.from_analysis", analysis_id=run["analysis_id"], revision=1, graph_type="mean_ci"
    )
    picture = (preview / graph["image"]).read_bytes()
    assert picture.startswith(b"\x89PNG")
    sharp = child.ok(
        "graph.from_analysis",
        analysis_id=run["analysis_id"],
        revision=1,
        graph_type="mean_ci",
        dpi=288,
    )
    sharper = (preview / sharp["image"]).read_bytes()
    wide, wider = (int.from_bytes(image[16:20]) for image in (picture, sharper))
    assert wider == pytest.approx(2 * wide, abs=2)  # pixels
    assert graph["issues"] == [] and "n = 6" in graph["legend"]
    assert child.close() == 0

    # The same stored result, read by the services the Qt shell uses.
    projects, analyses = services.create_project_service(), services.create_analysis_service()
    assert projects.inspect_project(Path(reference["root"])).ok
    with projects.open_project(Path(reference["root"])) as session:
        [stored] = analyses.list_runs(session)
        assert json.loads(json.dumps(stored.result.to_dict())) == run["result"]


def test_errors_are_typed_and_the_backend_keeps_working(start, reference, tmp_path):
    child = start()
    assert child.error("dataset.list") == "project_closed"
    assert child.error("project.open", path="relative") == "invalid_params"
    assert child.error("project.open", path=str(tmp_path / "none")) == "project_not_found"
    (tmp_path / "empty").mkdir()
    assert child.error("project.open", path=str(tmp_path / "empty")) == "project_integrity_error"
    assert child.error("project.delete") == "unknown_operation"
    child.raw(b"not json\n")
    assert child.next()["error"]["code"] == "malformed_message"
    child.raw(b"x" * (3 * protocol.MAX_REQUEST_BYTES) + b"\n")
    assert child.next()["error"]["code"] == "message_too_large"
    child.ok("project.open", path=reference["root"])
    unknown = "00000000-0000-4000-8000-000000000000"
    assert child.error("dataset.rows", dataset_version_id=unknown, start=0, count=1)
    assert child.error("analysis.get", analysis_id=unknown, revision=1) == "analysis_not_found"
    assert len(child.ok("dataset.list")["datasets"]) == 1


def test_a_damaged_project_is_not_opened(start, reference):
    [parquet] = Path(reference["root"]).rglob("*.parquet")
    parquet.write_bytes(parquet.read_bytes()[:-1] + b"x")
    assert start().error("project.open", path=reference["root"]) == "project_integrity_error"


def test_rows_past_the_end_are_empty_and_missing_values_are_null(start, reference, tmp_path):
    from tests.fixtures.demo import import_csv

    source = tmp_path / "gaps.csv"
    source.write_text("a,b\n1.50,x\n,\n", encoding="utf-8")
    projects = services.create_project_service()
    with projects.open_project(Path(reference["root"])) as session:
        version = import_csv(session, source, "Gaps")
    child = start()
    child.ok("project.open", path=reference["root"])
    ask = {"dataset_version_id": version.dataset_version_id}
    assert child.ok("dataset.rows", **ask, start=0, count=9)["rows"] == [["1.5", "x"], [None, None]]
    assert child.ok("dataset.rows", **ask, start=100, count=9)["rows"] == []


@needs_fake
def test_stop_ends_a_run_while_the_grid_keeps_answering(start, reference, tmp_path):
    script = make_fake_rscript(tmp_path / "fake", "timeout")
    child = start(PYR_STATEPLOT_RSCRIPT=str(script))
    child.ok("project.open", path=reference["root"])
    run = child.send("analysis.run", **run_params(reference))
    while child.next()["label"] != "Running R":
        pass
    began = time.monotonic()
    ask = {"dataset_version_id": reference["dataset_version_id"], "start": 0, "count": 18}
    assert len(child.ok("dataset.rows", **ask)["rows"]) == 18
    assert time.monotonic() - began < 2
    assert child.error("project.close") == "busy"
    assert child.ok("cancel", target_request_id=run) == {"found": True}
    stopped = child.answer(run)["result"]["run"]
    assert (stopped["status"], stopped["result"]) == ("cancelled", None)
    assert child.ok("cancel", target_request_id=run) == {"found": False}
    child.ok("project.close")


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


@needs_fake
def test_when_the_host_disappears_the_backend_and_r_stop_too(start, reference, tmp_path):
    script = make_fake_rscript(tmp_path / "fake", "timeout")
    marker = tmp_path / "r.pid"
    text = script.read_text(encoding="utf-8")
    script.write_text(
        text.replace(
            'if mode == "timeout":',
            f'if mode == "timeout":\n    Path({str(marker)!r}).write_text(str(os.getpid()))',
        ),
        encoding="utf-8",
    )
    child = start(PYR_STATEPLOT_RSCRIPT=str(script))
    child.ok("project.open", path=reference["root"])
    child.send("analysis.run", **run_params(reference))
    deadline = time.monotonic() + 20
    while not (marker.exists() and marker.read_text()) and time.monotonic() < deadline:
        time.sleep(0.02)
    r_pid = int(marker.read_text())
    assert alive(r_pid)
    began = time.monotonic()
    assert child.close() == 0
    assert time.monotonic() - began < 15
    assert not alive(r_pid)
    # The run is stored as cancelled, not left running, and the project is healthy.
    projects, analyses = services.create_project_service(), services.create_analysis_service()
    with projects.open_project(Path(reference["root"])) as session:
        assert [str(r.execution.status) for r in analyses.list_runs(session)] == ["cancelled"]


def test_an_unusable_preview_folder_stops_the_start(tmp_path):
    done = subprocess.run(
        [sys.executable, "-m", "pyr_stateplot.interfaces.jsonl", "--preview-dir", "relative"],
        capture_output=True,
        stdin=subprocess.DEVNULL,
        env=dict(os.environ, PYTHONPATH=str(SRC)),
        timeout=60,
        check=False,
    )
    assert done.returncode == 2 and done.stdout == b""


class StubBackend:
    """Blocks in every operation until released."""

    def __init__(self) -> None:
        self.release = threading.Event()
        self.ran: list[str] = []
        self.closed = False

    @staticmethod
    def lane(operation: str) -> str:
        return "main"

    def run(self, request, progress, cancel):
        self.release.wait(10)
        self.ran.append(request.request_id)
        if request.operation == "project.open":
            raise RuntimeError("secret detail")
        return {"value": float("inf")} if request.operation == "project.close" else {}

    def close(self) -> None:
        self.closed = True


def request(request_id: str, operation: str = "dataset.list", **params) -> bytes:
    return (
        json.dumps(
            {
                "protocol_version": "1.0",
                "request_id": request_id,
                "operation": operation,
                "params": params,
            }
        ).encode()
        + b"\n"
    )


def drive(*lines: bytes) -> tuple[StubBackend, list[dict]]:
    """Accept every line before any of them may finish, then let them run."""
    backend, sink = StubBackend(), io.BytesIO()
    server = Server(backend, io.BytesIO(), sink)
    for data in lines:
        server._accept(data)
    backend.release.set()
    server._lanes["main"].submit(lambda: None).result(timeout=20)
    server.close()
    return backend, [json.loads(text) for text in sink.getvalue().splitlines()]


def codes(messages):
    return {m["request_id"]: None if m["ok"] else m["error"]["code"] for m in messages}


def test_a_waiting_request_can_be_cancelled_before_it_starts():
    backend, messages = drive(
        request("a"), request("b"), request("c", "cancel", target_request_id="b")
    )
    assert backend.ran == ["a"] and backend.closed
    assert codes(messages) == {"c": None, "a": None, "b": "cancelled"}


def test_a_repeated_request_id_does_not_disturb_the_first():
    backend, messages = drive(request("a"), request("a"))
    assert backend.ran == ["a"]
    assert codes(messages) == {None: "duplicate_request", "a": None}


def test_too_many_waiting_requests_are_refused():
    _, messages = drive(*(request(f"r{i}") for i in range(MAX_ACTIVE_REQUESTS + 1)))
    refused = [m for m in messages if not m["ok"]]
    assert [m["error"]["code"] for m in refused] == ["busy"]


def test_unexpected_errors_are_reported_without_their_details():
    _, messages = drive(request("a", "project.open", path="/x"), request("b", "project.close"))
    assert codes(messages) == {"a": "internal_error", "b": "internal_error"}
    assert "secret detail" not in json.dumps(messages)


def test_an_answer_that_is_too_large_is_replaced(monkeypatch):
    monkeypatch.setattr(protocol, "MAX_RESPONSE_BYTES", 20)
    _, messages = drive(request("a"))
    assert codes(messages) == {"a": "response_too_large"}
