"""M1: one writer per project, across windows, services and copies of the app (ADR-016)."""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from pyr_stateplot.domain.errors import ProjectAlreadyOpenError, ProjectError, ProjectLockedError
from pyr_stateplot.infrastructure.storage.project_lock import (
    LOCK_FILE,
    acquire_project_lock,
    holder_description,
    read_lock_holder,
)
from tests.fixtures.processes import kill_hard
from tests.fixtures.projects import make_service, snapshot

SRC = Path(__file__).resolve().parents[2] / "src"

HOLD = textwrap.dedent("""
    import os, sys, time
    from pathlib import Path
    from pyr_stateplot.bootstrap.services import create_project_service
    session = create_project_service().open_project(Path(sys.argv[1]))
    print("OPEN", os.getpid(), flush=True)
    time.sleep(120)
""")


@pytest.fixture
def root(tmp_path):
    folder = tmp_path / "Study"
    make_service().create_project(folder, "Study")
    return folder


@pytest.fixture
def other_copy(root):
    """Another process of the application holding the project open."""
    child = subprocess.Popen(
        [sys.executable, "-c", HOLD, str(root)],
        env={**os.environ, "PYTHONPATH": str(SRC)},
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        word, pid = child.stdout.readline().split()
        assert word == "OPEN"
        child.app_pid = int(pid)  # on Windows not ``child.pid`` (see kill_hard)
        yield child
    finally:
        if child.poll() is None:
            kill_hard(child)
        child.stdout.close()


def test_open_holds_the_lock_and_close_removes_it(root):
    service = make_service()
    before = snapshot(root)
    with service.open_project(root):
        holder = read_lock_holder(root)
        assert holder["pid"] == os.getpid()
        assert holder["host"] == socket.gethostname()
        assert holder["app"] == "PyR stateplot" and holder["schema_version"] == 1
    assert not (root / LOCK_FILE).exists()
    assert snapshot(root) == before


def test_a_second_service_in_the_same_process_is_refused(root):
    first = make_service().open_project(root)
    try:
        with pytest.raises(ProjectLockedError) as caught:
            make_service().open_project(root)
        assert "another window of this copy" in str(caught.value)
        assert caught.value.user_action.startswith("Close the project there")
    finally:
        first.close()
    make_service().open_project(root).close()


def test_another_copy_of_the_app_is_refused_and_named(root, other_copy):
    with pytest.raises(ProjectLockedError) as caught:
        make_service().open_project(root)
    message = str(caught.value)
    assert f"process {other_copy.app_pid}" in message and "since " in message
    assert caught.value.details["holder"]["pid"] == other_copy.app_pid


def test_writing_operations_are_refused_while_another_copy_has_it(root, other_copy, tmp_path):
    service = make_service()
    before = snapshot(root)
    for operation in (
        lambda: service.migrate_project(root),
        lambda: service.rebuild_manifest(root),
        lambda: service.recover_database(root),
        lambda: service.restore_files(root, tmp_path),
    ):
        with pytest.raises(ProjectLockedError):
            operation()
    assert service.inspect_project(root).ok  # reading is still allowed
    assert snapshot(root) == before


def test_a_crashed_copy_leaves_no_lock_behind(root, other_copy):
    kill_hard(other_copy)
    assert (root / LOCK_FILE).exists()  # the file stays; the lock went with the process
    with make_service().open_project(root):
        assert read_lock_holder(root)["pid"] == os.getpid()
    assert not (root / LOCK_FILE).exists()


def test_a_leftover_lock_file_does_not_block(root):
    stale = {"pid": 999999, "host": "elsewhere", "opened_at": "2026-01-01T00:00:00Z"}
    (root / LOCK_FILE).write_text(json.dumps(stale), encoding="utf-8")
    with make_service().open_project(root):
        assert read_lock_holder(root)["pid"] == os.getpid()
    assert not (root / LOCK_FILE).exists()


@pytest.mark.skipif(not hasattr(os, "symlink") or os.name == "nt", reason="POSIX links")
def test_a_linked_lock_file_is_refused(root, tmp_path):
    target = tmp_path / "elsewhere.txt"
    target.write_text("keep", encoding="utf-8")
    (root / LOCK_FILE).symlink_to(target)
    with pytest.raises(ProjectError, match="could not be locked"):
        make_service().open_project(root)
    assert target.read_text(encoding="utf-8") == "keep"


@pytest.mark.skipif(os.name == "nt" or os.geteuid() == 0, reason="POSIX permissions, not root")
def test_a_read_only_folder_is_explained(root):
    root.chmod(0o555)
    try:
        with pytest.raises(ProjectError) as caught:
            make_service().open_project(root)
        assert "could not be locked" in str(caught.value)
        assert "writable" in caught.value.user_action
    finally:
        root.chmod(0o755)


def test_a_failed_open_releases_the_lock(root):
    (root / "project.json").write_text("{broken", encoding="utf-8")
    with pytest.raises(ProjectError):
        make_service().open_project(root)
    assert not (root / LOCK_FILE).exists()
    with acquire_project_lock(root) as lock:  # nobody holds it
        assert lock.held
    assert not lock.held


def test_release_is_idempotent(root):
    lock = acquire_project_lock(root)
    lock.release()
    lock.release()
    assert not (root / LOCK_FILE).exists()


# ------------------------------------------------- one project, many spellings
def _case_insensitive(folder: Path) -> bool:
    return (folder.parent / folder.name.swapcase()).exists()


def test_differently_cased_path_is_the_same_project(root):
    if not _case_insensitive(root):
        pytest.skip("this filesystem is case-sensitive")
    service = make_service()
    with service.open_project(root) as session:
        other = root.parent / root.name.swapcase()
        assert service.is_open(other)
        with pytest.raises(ProjectAlreadyOpenError):
            service.open_project(other)
        assert session.root == root.resolve()


@pytest.mark.skipif(os.name == "nt", reason="symbolic links need privileges on Windows")
def test_linked_and_dotted_paths_are_the_same_project(root, tmp_path):
    link = tmp_path / "link-to-study"
    link.symlink_to(root, target_is_directory=True)
    dotted = root / ".." / root.name
    service = make_service()
    with service.open_project(root):
        for spelling in (link, dotted):
            assert service.is_open(spelling)
            with pytest.raises(ProjectAlreadyOpenError):
                service.open_project(spelling)
    assert not service.is_open(link)


# ------------------------------------------------------------------ messages
@pytest.mark.parametrize(
    ("holder", "expected"),
    [
        (None, "in another copy of PyR stateplot or another program"),
        (
            {"pid": os.getpid(), "host": socket.gethostname(), "opened_at": "x"},
            "in another window of this copy, since x",
        ),
        (
            {"pid": 12, "host": socket.gethostname(), "opened_at": "2026-12-12T08:31:44.529Z"},
            "in another copy of PyR stateplot (process 12), since 2026-12-12 08:31 UTC",
        ),
        ({"pid": 12, "host": "lab-pc"}, "in a copy of PyR stateplot on the computer lab-pc"),
    ],
)
def test_holder_descriptions(holder, expected):
    assert holder_description(holder) == expected


def test_unreadable_holder_text(root):
    (root / LOCK_FILE).write_bytes(b"\xff\xfe not json")
    assert read_lock_holder(root) is None
    (root / LOCK_FILE).write_text("[1, 2]", encoding="utf-8")
    assert read_lock_holder(root) is None


def test_an_opener_whose_file_was_removed_tries_again(root, monkeypatch):
    """The race the identity check closes, forced: the holder releases (and removes the
    file) after a second opener has opened it but before that opener locks it."""
    from pyr_stateplot.infrastructure.storage import project_lock as module

    first = acquire_project_lock(root)
    real = module._try_lock
    raced: list[bool] = []

    def racing(fd: int) -> bool:
        if not raced:
            raced.append(True)
            first.release()  # the file this opener holds open is now gone
        return real(fd)

    monkeypatch.setattr(module, "_try_lock", racing)
    second = acquire_project_lock(root)
    monkeypatch.undo()
    try:
        assert raced and (root / LOCK_FILE).exists()
        with pytest.raises(ProjectLockedError):  # a third opener sees the real holder
            acquire_project_lock(root)
    finally:
        second.release()
