"""Running Rscript as an isolated child process (PRD v1.1 section 13.1, CLAUDE.md section 8).

* Argument list only, never ``shell=True``; the executable path is given, never guessed.
* Working directory is the analysis's own folder; ``TMPDIR`` points there too.
* Environment: an allow-list (HOME, PATH, locale and R library variables) instead
  of the parent's full environment.
* stdout and stderr go to log files, so a chatty process cannot block on a full pipe.
* Timeout and cooperative cancellation: the process group is terminated, then killed. On
  Windows ``Rscript.exe`` starts R as a second process, so the whole tree is ended.
"""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

PASSED_THROUGH = (
    "HOME",
    "PATH",
    "LANG",
    "LC_ALL",
    "LC_CTYPE",
    "R_LIBS",
    "R_LIBS_USER",
    "R_LIBS_SITE",
    "SYSTEMROOT",  # needed by processes on Windows
    "USERPROFILE",
)
POLL_SECONDS = 0.05
GRACE_SECONDS = 5.0
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)  # no console window on Windows


@dataclass(frozen=True)
class ProcessOutcome:
    exit_code: int | None
    timed_out: bool
    cancelled: bool
    duration_seconds: float
    stdout_path: Path
    stderr_path: Path

    def stderr_tail(self, limit: int = 2000) -> str:
        try:
            text = self.stderr_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return ""
        return text[-limit:].strip()


def bounded_environment(workdir: Path, parent: Mapping[str, str] | None = None) -> dict[str, str]:
    source = os.environ if parent is None else parent
    env = {name: source[name] for name in PASSED_THROUGH if name in source}
    env.setdefault("LANG", "en_US.UTF-8")
    env["TMPDIR"] = str(workdir)
    env["TMP"] = env["TEMP"] = str(workdir)
    return env


def _end_tree(pid: int) -> None:  # pragma: no cover - exercised on Windows only
    """End a process and everything it started, with the tool Windows has for this."""
    system = Path(os.environ.get("SYSTEMROOT", r"C:\Windows")) / "System32"
    try:
        subprocess.run(  # noqa: S603 (argument list, no shell)
            [str(system / "taskkill.exe"), "/PID", str(pid), "/T", "/F"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=GRACE_SECONDS,
            check=False,
            shell=False,
            creationflags=NO_WINDOW,
        )
    except (OSError, subprocess.TimeoutExpired):
        pass  # the caller still ends the process itself


def _stop(process: subprocess.Popen[bytes]) -> None:
    """Terminate the child (and its process group on POSIX), then kill if needed."""
    if process.poll() is not None:
        return
    try:
        if sys.platform != "win32":
            os.killpg(process.pid, signal.SIGTERM)
        else:
            _end_tree(process.pid)
        process.wait(timeout=GRACE_SECONDS)
    except (ProcessLookupError, subprocess.TimeoutExpired):
        pass
    if process.poll() is None:
        try:
            if sys.platform != "win32":
                os.killpg(process.pid, signal.SIGKILL)
            else:
                process.kill()
        except ProcessLookupError:
            pass
        process.wait()


def run_process(
    args: Sequence[str],
    *,
    workdir: Path,
    timeout_seconds: float,
    cancel: Callable[[], bool] | None = None,
    env: Mapping[str, str] | None = None,
) -> ProcessOutcome:
    stdout_path = workdir / "stdout.log"
    stderr_path = workdir / "stderr.log"
    started = time.monotonic()
    timed_out = cancelled = False
    with stdout_path.open("wb") as out, stderr_path.open("wb") as err:
        process = subprocess.Popen(  # noqa: S603 (argument list, no shell)
            list(args),
            cwd=workdir,
            env=dict(env) if env is not None else bounded_environment(workdir),
            stdin=subprocess.DEVNULL,
            stdout=out,
            stderr=err,
            shell=False,
            start_new_session=sys.platform != "win32",
            creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) | NO_WINDOW,
        )
        try:
            while process.poll() is None:
                if cancel is not None and cancel():
                    cancelled = True
                    _stop(process)
                    break
                if time.monotonic() - started > timeout_seconds:
                    timed_out = True
                    _stop(process)
                    break
                time.sleep(POLL_SECONDS)
        except BaseException:
            _stop(process)
            raise
    return ProcessOutcome(
        exit_code=process.returncode,
        timed_out=timed_out,
        cancelled=cancelled,
        duration_seconds=time.monotonic() - started,
        stdout_path=stdout_path,
        stderr_path=stderr_path,
    )
