"""Starting and stopping R and the R checks on every platform, Windows included.

``test_r_engine.py`` uses a fake Rscript that needs POSIX shebangs, so it is skipped on Windows;
these tests use the real R or the running Python instead.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time

import pytest

from pyr_stateplot.infrastructure.statistics.r_process import run_captured, run_process
from tests.fixtures.analysis import REAL_RSCRIPT
from tests.fixtures.processes import alive


def wait_until_gone(pid: int, seconds: float = 10) -> bool:
    deadline = time.monotonic() + seconds
    while alive(pid) and time.monotonic() < deadline:
        time.sleep(0.1)
    return not alive(pid)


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
    assert wait_until_gone(int(marker.read_text(encoding="utf-8")))


def test_a_check_returns_its_output_as_text(tmp_path):
    done = run_captured(
        [sys.executable, "-c", "import sys; print('R_VERSION\\t4.5.2'); sys.exit(3)"],
        timeout=30,
        cwd=tmp_path,
        env=dict(os.environ),
    )
    assert (done.returncode, done.stdout.splitlines(), done.stderr) == (3, ["R_VERSION\t4.5.2"], "")


def test_a_check_gets_no_input(tmp_path):
    """The JSON Lines backend reads its requests from its input; R must not inherit it."""
    done = run_captured(
        [sys.executable, "-c", "import sys; print(len(sys.stdin.read()))"],
        timeout=30,
        cwd=tmp_path,
        env=dict(os.environ),
    )
    assert done.stdout.strip() == "0"


def test_the_time_limit_ends_a_check_whose_child_keeps_running(tmp_path):
    """As ``Rscript.exe`` and R on Windows: the started program starts another one that holds
    the output. ``subprocess.run`` with pipes waited for it after the time limit."""
    marker = tmp_path / "child.pid"
    child = (
        f"import os, pathlib, time; pathlib.Path({str(marker)!r}).write_text(str(os.getpid())); "
        "time.sleep(120)"
    )
    parent = (
        "import subprocess, sys, time\n"
        f"subprocess.Popen([sys.executable, '-c', {child!r}])\n"
        "time.sleep(120)\n"
    )
    began = time.monotonic()
    with pytest.raises(subprocess.TimeoutExpired):
        run_captured([sys.executable, "-c", parent], timeout=5, cwd=tmp_path, env=dict(os.environ))
    assert time.monotonic() - began < 30
    assert marker.exists() and wait_until_gone(int(marker.read_text(encoding="utf-8")))


def test_a_check_is_never_run_through_a_shell(tmp_path):
    with pytest.raises(ValueError, match="shell"):
        run_captured(["echo"], timeout=5, cwd=tmp_path, env={}, shell=True)
