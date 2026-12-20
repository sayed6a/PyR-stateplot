"""Repairing projects: interrupted database writes, missing and changed files."""

from __future__ import annotations

import json
import shutil
import signal
import sqlite3
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from pyr_stateplot.domain.errors import (
    ProjectAlreadyOpenError,
    ProjectIntegrityError,
    RecoveryError,
)
from pyr_stateplot.infrastructure.storage.checksums import sha256_file
from tests.fixtures.projects import (
    DATABASE_FILE,
    create_valid_project,
    make_service,
    raw_connection,
)
from tests.integration.test_graphics import GraphProject

INTERRUPT = textwrap.dedent("""
    import sqlite3, sys, time
    path, mode = sys.argv[1:]
    conn = sqlite3.connect(path, autocommit=True)
    if mode == "wal":
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA wal_autocheckpoint = 0")
    conn.execute("PRAGMA cache_size = 5")      # pages reach the file before the commit
    conn.execute("UPDATE projects SET description = 'committed'")
    conn.execute("BEGIN IMMEDIATE")
    conn.execute("UPDATE projects SET description = 'unfinished'")
    for i in range(3000):
        conn.execute("INSERT INTO provenance_events VALUES (?, (SELECT project_id FROM projects),"
                     " 'unfinished', NULL, NULL, ?, 'now')", (f"e{i}", "x" * 500))
    print("READY", flush=True)
    time.sleep(60)
""")


@pytest.fixture
def root(tmp_path):
    return create_valid_project(tmp_path)


def interrupt(root: Path, mode: str) -> None:
    """Kill a process in the middle of a write."""
    child = subprocess.Popen(
        [sys.executable, "-c", INTERRUPT, str(root / DATABASE_FILE), mode],
        stdout=subprocess.PIPE, text=True,
    )  # fmt: skip
    try:
        assert child.stdout.readline().strip() == "READY"
    finally:
        child.send_signal(signal.SIGKILL)
        child.wait()
        child.stdout.close()


def query(root: Path, sql: str):
    conn = raw_connection(root)
    try:
        return conn.execute(sql).fetchall()
    finally:
        conn.close()


@pytest.mark.parametrize("mode", ["journal", "wal"])
def test_an_interrupted_write_is_undone_and_committed_data_kept(root, mode):
    interrupt(root, mode)
    service = make_service()
    report = service.inspect_project(root)
    assert report.has_code("database_needs_recovery")
    found = {p.name: sha256_file(p) for p in root.iterdir() if p.is_file()}
    with pytest.raises(ProjectIntegrityError):
        service.open_project(root)
    assert {p.name: sha256_file(p) for p in root.iterdir() if p.is_file()} == found

    copies = service.recover_database(root)
    assert copies.parent == root / "backups"
    kept = {p.name: sha256_file(p) for p in copies.iterdir()}
    assert kept == {n: found[n] for n in kept} and DATABASE_FILE in kept and len(kept) == 2
    assert service.inspect_project(root).ok
    assert query(root, "SELECT description FROM projects") == [("committed",)]
    assert query(root, "SELECT count(*) FROM provenance_events WHERE event_type='unfinished'") == [
        (0,)
    ]
    [(payload,)] = query(
        root,
        "SELECT event_payload_json FROM provenance_events WHERE event_type='project.recovered'",
    )
    assert json.loads(payload)["copies"] == copies.relative_to(root).as_posix()
    service.open_project(root).close()


def test_a_meaningless_leftover_journal_is_cleared(root):
    (root / f"{DATABASE_FILE}-journal").write_bytes(b"\0" * 512)
    service = make_service()
    service.recover_database(root)
    assert service.inspect_project(root).ok


def test_nothing_to_recover(root):
    with pytest.raises(RecoveryError, match="no interrupted write"):
        make_service().recover_database(root)
    assert not (root / "backups").exists()


def test_a_database_in_use_is_left_alone(root, monkeypatch):
    from pyr_stateplot.infrastructure.database import connection

    real = sqlite3.connect
    monkeypatch.setattr(
        connection.sqlite3, "connect", lambda *a, **k: real(*a, **{**k, "timeout": 0.1})
    )
    other = raw_connection(root)
    other.execute("PRAGMA busy_timeout = 0")
    other.execute("BEGIN IMMEDIATE")
    other.execute("UPDATE projects SET description = 'other program'")
    try:
        assert (root / f"{DATABASE_FILE}-journal").exists()
        with pytest.raises(RecoveryError, match="Another program"):
            make_service().recover_database(root)
    finally:
        other.execute("COMMIT")
        other.close()
    assert query(root, "SELECT description FROM projects") == [("other program",)]
    assert not list((root / "backups").iterdir())


def test_a_damaged_database_is_not_called_recovered(root):
    database = root / DATABASE_FILE
    data = bytearray(database.read_bytes())
    data[4096 * 2 : 4096 * 6] = b"\xff" * 4096 * 4
    database.write_bytes(data)
    journal = root / f"{DATABASE_FILE}-journal"
    journal.write_bytes(b"x")
    with pytest.raises(RecoveryError) as caught:
        make_service().recover_database(root)
    assert "backups/recovery-" in caught.value.user_action
    [copies] = (root / "backups").iterdir()
    assert (copies / DATABASE_FILE).read_bytes() == bytes(data)


def test_a_readable_but_inconsistent_database_is_not_called_recovered(root):
    conn = raw_connection(root)  # foreign keys off: a record pointing at nothing
    conn.execute("INSERT INTO analyses VALUES ('a', 'no such project', 'x', 'now')")
    conn.close()
    (root / f"{DATABASE_FILE}-journal").write_bytes(b"\0" * 512)
    with pytest.raises(RecoveryError, match="damaged"):
        make_service().recover_database(root)
    assert query(
        root, "SELECT count(*) FROM provenance_events WHERE event_type='project.recovered'"
    ) == [(0,)]


def test_open_projects_are_not_repaired(root, tmp_path):
    service = make_service()
    with service.open_project(root):
        with pytest.raises(ProjectAlreadyOpenError):
            service.recover_database(root)
        with pytest.raises(ProjectAlreadyOpenError):
            service.restore_files(root, tmp_path)


# ------------------------------------------------------------------------- files
@pytest.fixture
def project(tmp_path, data_files):
    home = tmp_path / "live"
    home.mkdir()
    p = GraphProject(home, data_files)
    p.session.close()
    p.root = p.session.root
    p.raw = next((p.root / "data" / "raw").rglob("*.csv"))
    p.parquet = next((p.root / "data").rglob("*.parquet"))
    p.original = p.raw.read_bytes()
    return p


def relative(project, path):
    return path.relative_to(project.root).as_posix()


def test_missing_and_changed_files_are_reported_and_put_back(project, tmp_path):
    store = tmp_path / "old disk" / "deep"
    store.mkdir(parents=True)
    shutil.copy(project.raw, store / "renamed.bin")  # found by content, whatever its name
    shutil.copy(project.parquet, store / "other.bin")
    (store / "decoy.csv").write_bytes(project.original[::-1])  # same size, other content
    project.raw.unlink()
    changed = project.parquet.read_bytes() + b"x"
    project.parquet.write_bytes(changed)
    service = make_service()
    report = service.inspect_project(project.root)
    assert {(i.code, i.path) for i in report.errors()} == {
        ("data_file_missing", relative(project, project.raw)),
        ("data_file_checksum_mismatch", relative(project, project.parquet)),
    }

    result = service.restore_files(project.root, tmp_path / "old disk")
    assert set(result.restored) == {
        relative(project, project.raw), relative(project, project.parquet),
    }  # fmt: skip
    assert result.unresolved == ()
    assert project.raw.read_bytes() == project.original
    [aside] = (project.root / "backups").rglob("*.parquet")
    assert aside.read_bytes() == changed  # moved aside, not deleted
    assert service.inspect_project(project.root).ok
    [(payload,)] = query(
        project.root,
        "SELECT event_payload_json FROM provenance_events "
        "WHERE event_type='project.files_restored'",
    )
    assert len(json.loads(payload)["files"]) == 2 and "old disk" not in payload


def test_unresolved_references_stay(project, tmp_path):
    (tmp_path / "empty").mkdir()
    (tmp_path / "empty" / project.raw.name).write_bytes(project.original + b"edited")
    project.raw.unlink()
    service = make_service()
    before = query(project.root, "SELECT * FROM raw_files")
    result = service.restore_files(project.root, tmp_path / "empty")
    assert result.restored == () and result.unresolved == (relative(project, project.raw),)
    assert query(project.root, "SELECT * FROM raw_files") == before
    assert service.inspect_project(project.root).has_code("data_file_missing")
    assert not project.raw.exists()


def test_one_file_can_be_given(project, tmp_path):
    copy = tmp_path / "copy"
    shutil.copy(project.raw, copy)
    project.raw.unlink()
    assert make_service().restore_files(project.root, copy).unresolved == ()
    assert project.raw.read_bytes() == project.original


def test_links_are_not_followed(project, tmp_path):
    outside, folder = tmp_path / "private", tmp_path / "folder"
    outside.mkdir()
    folder.mkdir()
    shutil.copy(project.raw, outside / "data.csv")
    (folder / "linked folder").symlink_to(outside)
    (folder / "linked file").symlink_to(outside / "data.csv")
    project.raw.unlink()
    assert make_service().restore_files(project.root, folder).restored == ()

    # a link inside the project never becomes a way to write outside it
    victim = outside / "victim.csv"
    victim.write_text("untouched")
    project.raw.symlink_to(victim)
    service = make_service()
    service.restore_files(project.root, outside)
    assert victim.read_text() == "untouched"
    assert not service.inspect_project(project.root).ok


def test_restoring_can_be_stopped(project, tmp_path):
    shutil.copy(project.raw, tmp_path / "copy")
    project.raw.unlink()
    result = make_service().restore_files(project.root, tmp_path, cancel=lambda: True)
    assert result.restored == () and not project.raw.exists()


def test_nothing_missing(project, tmp_path):
    result = make_service().restore_files(project.root, tmp_path)
    assert (result.restored, result.unresolved) == ((), ())


def test_files_come_back_from_an_imported_archive(project, tmp_path):
    from tests.integration.test_archive import ARCHIVES

    service = make_service()
    with service.open_project(project.root) as session:
        ARCHIVES.export(session, tmp_path / "a.zip")
    project.raw.unlink()
    ARCHIVES.import_archive(tmp_path / "a.zip", tmp_path / "Copy")
    assert service.restore_files(project.root, tmp_path / "Copy").unresolved == ()
    service.open_project(project.root).close()
