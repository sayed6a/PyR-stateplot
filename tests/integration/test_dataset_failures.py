"""Interrupted, failed and cancelled imports, and recovery from a killed process."""

from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import sys
import textwrap
from pathlib import Path

import pyarrow.parquet as pq
import pytest

from pyr_stateplot.domain.errors import ImportCancelledError
from pyr_stateplot.infrastructure.database import dataset_repository
from pyr_stateplot.infrastructure.database.connection import connect, transaction
from pyr_stateplot.infrastructure.storage import dataset_store
from tests.fixtures.projects import DATABASE_FILE
from tests.integration.test_dataset_import import Project, data_files_listing

SRC = Path(__file__).resolve().parents[2] / "src"


@pytest.fixture
def project(tmp_path):
    p = Project(tmp_path)
    yield p
    if not p.session.closed:
        p.session.close()


def fail(*_args, **_kwargs):
    raise OSError("simulated disk failure")


def copy_then_fail(source, destination):
    destination.write_bytes(b"partial")
    raise OSError("simulated disk full during copy")


def parquet_then_fail(table, staged, version_id):
    staged.write_bytes(b"partial parquet")
    raise OSError("simulated disk full during Parquet write")


def second_rename_fails(monkeypatch):
    real = os.rename
    calls = []

    def rename(src, dst, *args, **kwargs):
        calls.append(src)
        if len(calls) == 2:
            raise OSError("simulated failure moving the Parquet file")
        return real(src, dst, *args, **kwargs)

    monkeypatch.setattr(os, "rename", rename)


STAGES = {
    "copy": lambda mp: mp.setattr(dataset_store, "copy_with_checksum", copy_then_fail),
    "read": lambda mp: mp.setattr(dataset_store, "read_source", fail),
    "convert": lambda mp: mp.setattr(dataset_store, "convert_table", fail),
    "parquet": lambda mp: mp.setattr(dataset_store, "write_parquet_staged", parquet_then_fail),
    "rename": second_rename_fails,
    "commit": lambda mp: mp.setattr(
        dataset_repository,
        "insert_dataset_version",
        lambda *a, **k: (_ for _ in ()).throw(sqlite3.OperationalError("simulated")),
    ),
}


@pytest.mark.parametrize("stage", sorted(STAGES))
def test_failure_at_any_stage_leaves_nothing_behind(project, data_files, monkeypatch, stage):
    request = project.request(data_files["reference_groups.csv"])
    STAGES[stage](monkeypatch)
    with pytest.raises((OSError, sqlite3.Error)):
        project.datasets.import_dataset(project.session, request)
    monkeypatch.undo()
    assert data_files_listing(project.root) == []
    assert project.rows("SELECT COUNT(*) FROM datasets") == [(0,)]
    assert project.rows("SELECT COUNT(*) FROM raw_files") == [(0,)]
    assert project.rows("SELECT state FROM import_operations") == [("failed",)]
    assert project.projects.inspect_project(project.root).issues == []
    # The project still works normally afterwards.
    version = project.datasets.import_dataset(project.session, request)
    assert version.row_count == 18


def test_running_out_of_memory_leaves_nothing_behind(project, data_files, monkeypatch):
    request = project.request(data_files["reference_groups.csv"])

    def no_memory(*_args, **_kwargs):
        raise MemoryError

    monkeypatch.setattr(pq, "write_table", no_memory)
    with pytest.raises(MemoryError):
        project.datasets.import_dataset(project.session, request)
    monkeypatch.undo()
    assert data_files_listing(project.root) == []
    assert project.rows("SELECT state FROM import_operations") == [("failed",)]
    assert project.projects.inspect_project(project.root).issues == []
    assert project.datasets.import_dataset(project.session, request).row_count == 18


def test_cancelled_import_leaves_nothing_behind(project, data_files):
    request = project.request(data_files["reference_groups.csv"])
    checks = []

    def cancel():
        checks.append(1)
        return len(checks) > 2  # after the original has been copied

    progress = []
    with pytest.raises(ImportCancelledError):
        project.datasets.import_dataset(
            project.session,
            request,
            cancel=cancel,
            progress=lambda label, fraction: progress.append(label),
        )
    assert progress[0] == "Copying the original file"
    assert data_files_listing(project.root) == []
    assert project.rows("SELECT state FROM import_operations") == [("cancelled",)]


def test_a_copy_that_cannot_be_removed_yet_is_removed_later(project, data_files, monkeypatch):
    """Another program may have the file open (Windows): the reason for stopping is still said."""

    def in_use(self, missing_ok=False):
        raise PermissionError(13, "used by another process", str(self))

    request = project.request(data_files["reference_groups.csv"])
    checks = []

    def cancel():
        checks.append(1)
        return len(checks) > 2

    with monkeypatch.context() as patched:
        patched.setattr(Path, "unlink", in_use)
        with pytest.raises(ImportCancelledError):
            project.datasets.import_dataset(project.session, request, cancel=cancel)
    left = [name for name in data_files_listing(project.root) if name.endswith(".csv")]
    assert len(left) == 1 and ".partial-" in left[0]
    assert project.rows("SELECT state FROM import_operations") == [("started",)]
    assert len(project.datasets.discard_interrupted_imports(project.session)) == 1
    assert data_files_listing(project.root) == []


def test_files_are_flushed_through_a_file_open_for_writing(project, data_files, monkeypatch):
    """Windows refuses to flush a file that is open for reading only; other systems allow it."""
    fcntl = pytest.importorskip("fcntl")
    fsync, flushed = os.fsync, []

    def strict(fd):
        if fcntl.fcntl(fd, fcntl.F_GETFL) & os.O_ACCMODE == os.O_RDONLY:
            raise OSError(9, "Bad file descriptor")
        flushed.append(fd)
        fsync(fd)

    monkeypatch.setattr(os, "fsync", strict)
    project.datasets.import_dataset(
        project.session, project.request(data_files["reference_groups.csv"])
    )
    assert len(flushed) >= 3  # the original, the Parquet file and the file list


CHILD_CRASH = """
import os, sys
from pathlib import Path
from pyr_stateplot.bootstrap.services import create_dataset_service, create_project_service
from pyr_stateplot.domain.dataset import ImportOptions, ImportRequest, SourceFormat
from pyr_stateplot.infrastructure.storage.dataset_store import FileSystemDatasetStore

def crash(*args, **kwargs):
    os._exit(3)  # killed after both files are in place, before the database commit

FileSystemDatasetStore._version_record = crash
projects, datasets = create_project_service(), create_dataset_service()
session = projects.open_project(Path(sys.argv[1]))
source = Path(sys.argv[2])
preview = datasets.preview_import(session, source, ImportOptions(SourceFormat.DELIMITED))
datasets.import_dataset(session, ImportRequest(
    source, preview.options, preview.suggested_specs(), "Crash", None, preview.sha256))
"""


def test_killed_import_is_reported_and_cleaned_up(tmp_path, data_files):
    project = Project(tmp_path)
    project.session.close()
    env = dict(os.environ, PYTHONPATH=str(SRC))
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            textwrap.dedent(CHILD_CRASH),
            str(project.root),
            str(data_files["reference_groups.csv"]),
        ],
        capture_output=True,
        text=True,
        timeout=120,
        env=env,
        check=False,
    )
    assert result.returncode == 3, result.stderr
    leftovers = [p for p in data_files_listing(project.root) if p.endswith((".csv", ".parquet"))]
    assert len(leftovers) == 2  # raw copy and Parquet file, not registered

    report = project.projects.inspect_project(project.root)
    assert report.ok and [i.code for i in report.warnings()] == ["import_interrupted"]

    session = project.projects.open_project(project.root)
    try:
        [interrupted] = project.datasets.interrupted_imports(session)
        assert interrupted.source_name == "reference_groups.csv"
        discarded = project.datasets.discard_interrupted_imports(session)
        assert [d.operation_id for d in discarded] == [interrupted.operation_id]
        assert project.datasets.interrupted_imports(session) == []
    finally:
        session.close()
    assert data_files_listing(project.root) == []
    [(state, error)] = project.rows("SELECT state, error_json FROM import_operations")
    assert state == "abandoned" and sorted(json.loads(error)["removed"]) == sorted(leftovers)
    events = project.rows(
        "SELECT event_payload_json FROM provenance_events "
        "WHERE event_type = 'dataset.import_abandoned'"
    )
    assert sorted(json.loads(events[0][0])["removed_files"]) == sorted(leftovers)
    assert project.projects.inspect_project(project.root).issues == []


def test_cleanup_never_removes_registered_or_unrelated_files(project, data_files):
    version = project.import_file(data_files["reference_groups.csv"])
    conn = connect(project.root / DATABASE_FILE)
    try:
        with transaction(conn):
            dataset_repository.insert_operation(
                conn,
                "op-forged",
                dataset_repository.project_id(conn),
                "forged.csv",
                {
                    "files": [
                        version.raw_file.relative_path,
                        version.relative_path,
                        "project.json",
                        "../outside.csv",
                    ],
                    "directories": ["data/raw", "../"],
                },
                "2026-11-15T00:00:00.000Z",
            )
    finally:
        conn.close()
    before = data_files_listing(project.root)
    project.datasets.discard_interrupted_imports(project.session)
    assert data_files_listing(project.root) == before
    assert (project.root / "project.json").is_file()
    assert project.projects.inspect_project(project.root).ok
