"""R engine process handling and failure states, using a fake Rscript (PRD v1.1 §13.4).

Numerical correctness is tested only against the real R in test_r_reference.py.
"""

from __future__ import annotations

import os
import time
from pathlib import Path

import pytest

from pyr_stateplot.domain.analysis import (
    AnalysisConfiguration,
    AnovaInput,
    ExecutionStatus,
    FailureKind,
)
from pyr_stateplot.infrastructure.statistics.r_engine import REngine
from pyr_stateplot.infrastructure.statistics.r_process import run_process
from tests.fixtures.analysis import (
    FAKE_SUPPORTED,
    REAL_RSCRIPT,
    make_fake_rscript,
    seen,
    set_mode,
)
from tests.fixtures.data_files import reference_rows
from tests.fixtures.processes import alive

pytestmark = pytest.mark.skipif(not FAKE_SUPPORTED, reason="fake Rscript needs POSIX shebangs")

CONFIG = AnalysisConfiguration(
    experiment_id="e",
    dataset_version_id="v",
    mapping_id="m",
    unit_column_id="cu",
    factor_name="group",
    group_column_id="cg",
    outcome_column_id="co",
    levels=("Control", "Treatment_A", "Treatment_B"),
    reference_level="Control",
)


def reference_input() -> AnovaInput:
    rows = reference_rows()[1:]
    return AnovaInput(
        tuple(r[0] for r in rows), tuple(r[1] for r in rows), tuple(float(r[2]) for r in rows)
    )


def run(engine: REngine, workdir, **kwargs):
    workdir.mkdir(exist_ok=True)
    return engine.run_one_way_anova(
        CONFIG, reference_input(), workdir, request_id="req-1", analysis_id="an-1/1", **kwargs
    )


@pytest.fixture
def fake(tmp_path):
    return make_fake_rscript(tmp_path / "fake-r")


def test_successful_run_through_the_protocol(fake, tmp_path, monkeypatch):
    monkeypatch.setenv("PYR_TEST_SECRET", "must-not-reach-R")
    engine = REngine(fake)
    assert engine.runtime_check().ok
    outcome = run(engine, tmp_path / "work")
    assert outcome.status is ExecutionStatus.COMPLETED and outcome.failure_kind is None
    assert outcome.result is not None and outcome.result.test.df_denominator == 15
    assert outcome.exit_code == 0 and outcome.runtime.version == "4.5.2"
    assert sorted(outcome.artifacts) == ["input", "request", "response", "stderr", "stdout"]
    call = seen(fake)
    assert call["args"][0] == "--vanilla" and call["args"][2].endswith("request.json")
    assert os.path.realpath(call["cwd"]) == os.path.realpath(tmp_path / "work")
    assert "PYR_TEST_SECRET" not in call["env"]  # bounded environment
    assert {"TMPDIR", "HOME", "PATH"} <= set(call["env"])


def test_warnings_from_r_give_a_distinct_status(fake, tmp_path):
    set_mode(fake, "warning")
    outcome = run(REngine(fake), tmp_path / "work")
    assert outcome.status is ExecutionStatus.COMPLETED_WITH_WARNINGS
    assert outcome.result.warnings == ("a warning raised in R",)


@pytest.mark.parametrize(
    ("mode", "kind", "status"),
    [
        ("exit1", FailureKind.PROCESS_FAILED, ExecutionStatus.FAILED),
        ("exit2", FailureKind.INVALID_CONFIGURATION, ExecutionStatus.FAILED),
        ("no-output", FailureKind.OUTPUT_MISSING, ExecutionStatus.FAILED),
        ("malformed", FailureKind.OUTPUT_MALFORMED, ExecutionStatus.FAILED),
        ("schema", FailureKind.SCHEMA_INVALID, ExecutionStatus.FAILED),
        ("wrong-id", FailureKind.SCHEMA_INVALID, ExecutionStatus.FAILED),
        ("inconsistent", FailureKind.SCHEMA_INVALID, ExecutionStatus.FAILED),
        ("failed", FailureKind.ANALYSIS_FAILED, ExecutionStatus.FAILED),
        ("exit-after-success", FailureKind.PROCESS_FAILED, ExecutionStatus.FAILED),
    ],
)
def test_failures_are_never_reported_as_results(fake, tmp_path, mode, kind, status):
    set_mode(fake, mode)
    outcome = run(REngine(fake), tmp_path / "work")
    assert (outcome.status, outcome.failure_kind) == (status, kind)
    assert outcome.result is None and outcome.message
    assert "stderr" in outcome.artifacts  # logs are kept for every attempt
    if mode == "exit1":
        assert "boom" in outcome.message
    if mode == "failed":
        assert "Empty group" in outcome.message


@pytest.mark.parametrize(
    ("mode", "kind", "detail"),
    [
        ("no-memory", FailureKind.PROCESS_FAILED, "cannot allocate vector of size 74.5 Gb"),
        ("failed-memory", FailureKind.ANALYSIS_FAILED, "vector memory limit of 16.0 Gb reached"),
    ],
)
def test_r_running_out_of_memory_is_said_in_plain_words(fake, tmp_path, mode, kind, detail):
    set_mode(fake, mode)
    outcome = run(REngine(fake), tmp_path / "work")
    assert (outcome.status, outcome.failure_kind) == (ExecutionStatus.FAILED, kind)
    assert outcome.result is None and outcome.message.startswith("R ran out of memory.")
    assert detail in outcome.message  # R's own words are kept


@pytest.mark.skipif(os.name == "nt", reason="signals are a POSIX matter")
def test_r_stopped_by_the_system_gives_no_result(fake, tmp_path):
    set_mode(fake, "killed")
    outcome = run(REngine(fake), tmp_path / "work")
    assert (outcome.status, outcome.exit_code) == (ExecutionStatus.FAILED, -9)
    assert outcome.result is None and "memory runs out" in outcome.message


@pytest.mark.parametrize(
    ("mode", "kind"),
    [
        ("old-version", FailureKind.UNSUPPORTED_R_VERSION),
        ("no-jsonlite", FailureKind.PACKAGE_MISSING),
        ("probe-crash", FailureKind.PROCESS_FAILED),
    ],
)
def test_runtime_problems_stop_before_any_analysis(fake, tmp_path, mode, kind):
    set_mode(fake, mode)
    engine = REngine(fake)
    check = engine.runtime_check()
    assert not check.ok and check.failure_kind is kind
    outcome = run(engine, tmp_path / "work")
    assert outcome.failure_kind is kind and not (tmp_path / "work" / "request.json").exists()


def test_missing_r_is_reported(tmp_path):
    assert REngine(None).runtime_check().failure_kind is FailureKind.R_NOT_FOUND
    missing = REngine(tmp_path / "no" / "Rscript").runtime_check()
    assert missing.failure_kind is FailureKind.R_NOT_FOUND and "not found" in missing.message


def test_timeout_stops_the_process(fake, tmp_path):
    set_mode(fake, "timeout")
    started = time.monotonic()
    outcome = run(REngine(fake, timeout_seconds=1.0), tmp_path / "work")
    assert outcome.status is ExecutionStatus.TIMED_OUT
    assert outcome.failure_kind is FailureKind.TIMEOUT and outcome.result is None
    assert time.monotonic() - started < 10


def test_cancellation_stops_the_process(fake, tmp_path):
    set_mode(fake, "timeout")
    started = time.monotonic()
    outcome = run(REngine(fake), tmp_path / "work", cancel=lambda: time.monotonic() - started > 0.5)
    assert outcome.status is ExecutionStatus.CANCELLED
    assert outcome.failure_kind is FailureKind.CANCELLED
    assert time.monotonic() - started < 10


def test_inconsistent_or_missing_input_is_refused_before_r_runs(fake, tmp_path, monkeypatch):
    from pyr_stateplot.infrastructure.statistics import r_engine

    engine = REngine(fake)
    bad = AnovaInput(("U1", "U2"), ("Control",), (1.0, 2.0))
    work = tmp_path / "bad"
    work.mkdir()
    outcome = engine.run_one_way_anova(CONFIG, bad, work, request_id="r", analysis_id="a")
    assert outcome.failure_kind is FailureKind.INVALID_DATASET
    assert not (work / "request.json").exists()

    monkeypatch.setattr(r_engine, "write_staged_input", lambda data, path: None)
    outcome = run(engine, tmp_path / "work")
    assert outcome.failure_kind is FailureKind.INPUT_MISSING and outcome.result is None
    assert not (tmp_path / "work" / "request.json").exists()


def test_lockfile_comparison_is_recorded(fake, tmp_path):
    import json as _json

    from pyr_stateplot.infrastructure.statistics.r_engine import lock_status

    lock = tmp_path / "renv.lock"
    lock.write_text(
        _json.dumps({"R": {"Version": "4.5.2"}, "Packages": {"jsonlite": {"Version": "2.0.0"}}})
    )
    assert lock_status(lock, "4.5.2", {"jsonlite": "2.0.0"}) == "matches renv.lock"
    assert lock_status(lock, "4.5.3", {"jsonlite": "1.9.0"}) == (
        "differs from renv.lock: R 4.5.3 (locked 4.5.2); jsonlite 1.9.0 (locked 2.0.0)"
    )
    assert lock_status(None, "4.5.2", {}) == "no lockfile"
    two = tmp_path / "two.lock"
    two.write_text(
        _json.dumps(
            {
                "R": {"Version": "4.5.2"},
                "Packages": {"jsonlite": {"Version": "2.0.0"}, "mvtnorm": {"Version": "1.5-0"}},
            }
        )
    )
    # versions are compared as the packages declare them ("1.5-0", not "1.5.0")
    assert lock_status(two, "4.5.2", {"jsonlite": "2.0.0", "mvtnorm": "1.5-0"}) == (
        "matches renv.lock"
    )
    assert lock_status(two, "4.5.2", {"jsonlite": "2.0.0"}) == (
        "differs from renv.lock: mvtnorm missing (locked 1.5-0)"
    )
    (tmp_path / "bad.lock").write_text("{")
    assert lock_status(tmp_path / "bad.lock", "4.5.2", {}).startswith("lockfile unreadable")
    check = REngine(fake, lockfile=lock).runtime_check()
    assert check.ok and check.runtime.lock_status == "matches renv.lock"
    outcome = run(REngine(fake, lockfile=lock), tmp_path / "work")
    assert outcome.runtime.lock_status == "matches renv.lock"


def test_a_resolver_is_asked_again_when_the_check_is_refreshed(tmp_path):
    first = make_fake_rscript(tmp_path / "first")
    choice: list[Path | None] = [None]
    engine = REngine(lambda: choice[0])
    check = engine.runtime_check()
    assert not check.ok and check.failure_kind is FailureKind.R_NOT_FOUND
    assert "Settings" in check.message
    choice[0] = first  # e.g. the user chose Rscript in Settings
    assert not engine.runtime_check().ok  # cached until refreshed
    refreshed = engine.runtime_check(refresh=True)
    assert refreshed.ok, refreshed.message
    assert engine.rscript == first and refreshed.runtime.executable == str(first)


@pytest.mark.skipif(REAL_RSCRIPT is None, reason="Rscript not on PATH: NOT RUN")
@pytest.mark.parametrize("why", ["cancelled", "timed out"])
def test_stopping_ends_r_itself_not_only_the_program_that_started_it(tmp_path, why):
    """``Rscript`` starts R; on Windows as a second process, which must not go on calculating."""
    marker, script = tmp_path / "pid.txt", tmp_path / "wait.R"
    script.write_text(
        'cat(Sys.getpid(), "\\n", file = "part.txt")\n'
        'invisible(file.rename("part.txt", "pid.txt"))\nSys.sleep(120)\n',
        encoding="utf-8",
    )
    outcome = run_process(
        [REAL_RSCRIPT, "--vanilla", str(script)],
        workdir=tmp_path,
        timeout_seconds=60 if why == "cancelled" else 10,
        cancel=marker.exists if why == "cancelled" else None,
    )
    assert (outcome.cancelled, outcome.timed_out) == (why == "cancelled", why != "cancelled")
    pid = int(marker.read_text(encoding="utf-8"))
    deadline = time.monotonic() + 10
    while alive(pid) and time.monotonic() < deadline:
        time.sleep(0.1)
    assert not alive(pid)
