"""A lock that keeps two copies of the application from changing one project at once.

The lock is an operating-system lock on ``.pyr-stateplot.lock`` in the project folder:
``flock`` on macOS and Linux, a one-byte ``LockFile`` region on Windows. The operating
system drops it when the holder exits or crashes, so a stale lock never blocks a
project. The file also says who holds the lock (process, computer, since when) so the
refusal can be explained; that text is informational only and never trusted as the lock.

The lock file is removed while the lock is still held, and an opener checks that the
file it locked is still the one at the path; together these close the race in which
two openers could each lock a different file. ADR-016 records the design.
"""

from __future__ import annotations

import json
import os
import socket
import sys
from collections.abc import Callable
from pathlib import Path
from types import TracebackType
from typing import Any

from pyr_stateplot import APP_DISPLAY_NAME, __version__
from pyr_stateplot.domain.errors import ProjectError, ProjectLockedError
from pyr_stateplot.shared.clock import utc_now_iso

LOCK_FILE = ".pyr-stateplot.lock"
LOCK_SCHEMA_VERSION = 1
_ATTEMPTS = 5
_MAX_INFO_BYTES = 4096
# Windows: lock one byte far past the text, because a locked range cannot be read there.
_WINDOWS_LOCK_OFFSET = 0x7FFF_FFFF

if sys.platform == "win32":  # pragma: no cover - exercised on Windows only
    import msvcrt

    def _try_lock(fd: int) -> bool:
        os.lseek(fd, _WINDOWS_LOCK_OFFSET, os.SEEK_SET)
        try:
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        except OSError:
            return False
        return True

    def _unlock(fd: int) -> None:
        os.lseek(fd, _WINDOWS_LOCK_OFFSET, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)

else:
    import fcntl

    def _try_lock(fd: int) -> bool:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return False
        return True

    def _unlock(fd: int) -> None:
        fcntl.flock(fd, fcntl.LOCK_UN)


def _same_file(fd: int, path: Path) -> bool:
    try:
        on_disk = os.stat(path)
    except FileNotFoundError:
        return False
    held = os.fstat(fd)
    return (on_disk.st_dev, on_disk.st_ino) == (held.st_dev, held.st_ino)


def read_lock_holder(root: Path) -> dict[str, Any] | None:
    """What the lock file says about its holder, or None if absent or unreadable."""
    try:
        with (Path(root) / LOCK_FILE).open("rb") as handle:
            raw = json.loads(handle.read(_MAX_INFO_BYTES).decode("utf-8"))
    except (OSError, ValueError):
        return None
    return raw if isinstance(raw, dict) else None


def holder_description(holder: dict[str, Any] | None) -> str:
    if holder is None:
        return f"in another copy of {APP_DISPLAY_NAME} or another program"
    pid = holder.get("pid")
    host = holder.get("host")
    since = holder.get("opened_at")
    if pid == os.getpid() and host == socket.gethostname():
        where = "in another window of this copy"
    elif host == socket.gethostname():
        where = f"in another copy of {APP_DISPLAY_NAME} (process {pid})"
    else:
        where = f"in a copy of {APP_DISPLAY_NAME} on the computer {host!s}"
    if isinstance(since, str) and since.endswith("Z") and "T" in since:
        since = since[:16].replace("T", " ") + " UTC"
    return f"{where}, since {since}" if since else where


class ProjectLock:
    """A held project lock. Release it (or leave the ``with`` block) to free the project."""

    def __init__(self, root: Path, fd: int) -> None:
        self.root = root
        self.path = root / LOCK_FILE
        self._fd: int | None = fd

    @property
    def held(self) -> bool:
        return self._fd is not None

    def release(self) -> None:
        fd, self._fd = self._fd, None
        if fd is None:
            return
        try:
            if sys.platform != "win32":
                # Remove the file while still holding the lock (see the module notes).
                if _same_file(fd, self.path):
                    self.path.unlink(missing_ok=True)
            _unlock(fd)
        finally:
            os.close(fd)
        if sys.platform == "win32":  # pragma: no cover - Windows refuses while others hold it
            try:
                self.path.unlink(missing_ok=True)
            except OSError:
                pass

    def __enter__(self) -> ProjectLock:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.release()


def acquire_project_lock(root: Path, now: Callable[[], str] = utc_now_iso) -> ProjectLock:
    """Lock ``root`` for this process or raise :class:`ProjectLockedError` at once."""
    root = Path(root)
    path = root / LOCK_FILE
    flags = os.O_RDWR | os.O_CREAT | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    for _attempt in range(_ATTEMPTS):
        try:
            fd = os.open(path, flags, 0o644)
        except OSError as exc:
            raise ProjectError(
                f"The project could not be locked for writing: {exc}",
                user_action="Check that the project folder is on a local disk and writable.",
                details={"path": str(path)},
            ) from exc
        try:
            if not _try_lock(fd):
                holder = read_lock_holder(root)
                raise ProjectLockedError(
                    f"The project is open {holder_description(holder)}.",
                    user_action="Close the project there first, then try again.",
                    details={"holder": holder or {}},
                )
            if not _same_file(fd, path):
                continue  # the previous holder removed this file just now; try again
            info = {
                "schema_version": LOCK_SCHEMA_VERSION,
                "app": APP_DISPLAY_NAME,
                "app_version": __version__,
                "pid": os.getpid(),
                "host": socket.gethostname(),
                "opened_at": now(),
            }
            os.ftruncate(fd, 0)
            os.lseek(fd, 0, os.SEEK_SET)
            os.write(fd, (json.dumps(info, sort_keys=True) + "\n").encode("utf-8"))
            lock, fd = ProjectLock(root, fd), -1
            return lock
        finally:
            if fd != -1:
                os.close(fd)
    raise ProjectLockedError(
        "The project lock kept changing; another program may be opening it repeatedly.",
        user_action="Try again in a moment.",
    )
