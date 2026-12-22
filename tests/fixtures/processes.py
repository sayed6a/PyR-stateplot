"""Stopping and finding processes in tests, on macOS, Linux and Windows."""

from __future__ import annotations

import os
import subprocess
import sys


def kill_hard(child: subprocess.Popen) -> None:
    """End ``child`` at once, without any clean-up, and wait until it is gone.

    On Windows the ``python.exe`` of a virtual environment starts the real interpreter as a
    second process, so the whole tree is ended.
    """
    if sys.platform == "win32":
        subprocess.run(["taskkill", "/PID", str(child.pid), "/T", "/F"], capture_output=True)
    else:
        child.kill()
    child.wait(timeout=30)


def alive(pid: int) -> bool:
    if sys.platform == "win32":  # there ``os.kill(pid, 0)`` would end the process
        command = ["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"]
        done = subprocess.run(command, capture_output=True, text=True, check=True)
        return f'"{pid}"' in done.stdout
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True
