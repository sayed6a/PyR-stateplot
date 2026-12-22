"""Project create / open / save / close / reopen, migration and clean process restart."""

import json
import os
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from pyr_stateplot.domain.errors import (
    InvalidProjectNameError,
    MigrationRequiredError,
    ProjectAlreadyExistsError,
    ProjectAlreadyOpenError,
    ProjectError,
    ProjectNotFoundError,
)
from pyr_stateplot.infrastructure.database.connection import connect
from pyr_stateplot.infrastructure.storage.project_store import FileSystemProjectStore
from pyr_stateplot.shared.ids import is_valid_id
from tests.fixtures.projects import (
    ALL_VERSIONS,
    DATABASE_FILE,
    LATEST_SCHEMA_VERSION,
    MANIFEST_FILE,
    PROJECT_FILE,
    make_service,
    read_json,
    snapshot,
)

NEXT = LATEST_SCHEMA_VERSION + 1
SHIPPED = [
    (1, "initial"),
    (2, "raw_files_and_import_journal"),
    (3, "design_mappings_and_validations"),
    (4, "analysis_executions"),
    (5, "graphs_and_figures"),
    (6, "data_model_types_and_transformations"),
    (7, "edit_and_transformation_kinds"),
    (8, "conditions_unique_per_factor"),
    (9, "reports"),
    (10, "several_designs_per_dataset"),
    (11, "summarise_repeats"),
    (12, "units_from_columns"),
    (13, "summary_measures"),
]

SRC = Path(__file__).resolve().parents[2] / "src"


def db_rows(root, sql, params=()):
    conn = connect(root / DATABASE_FILE, read_only=True)
    try:
        return [tuple(r) for r in conn.execute(sql, params)]
    finally:
        conn.close()


def test_create_writes_minimal_project(tmp_path):
    root = tmp_path / "ReferenceStudy"
    identity = make_service().create_project(root, "  ReferenceStudy ", "Synthetic study")

    assert sorted(p.name for p in root.iterdir()) == [MANIFEST_FILE, PROJECT_FILE, DATABASE_FILE]
    assert [p.name for p in tmp_path.iterdir()] == ["ReferenceStudy"]  # no staging leftovers
    assert is_valid_id(identity.project_id) and identity.name == "ReferenceStudy"

    project = read_json(root, PROJECT_FILE)
    assert project["project_id"] == identity.project_id
    assert project["project_format_version"] == 1
    assert project["database_schema_version"] == LATEST_SCHEMA_VERSION
    assert project["created_at"] == identity.created_at

    manifest = read_json(root, MANIFEST_FILE)
    assert manifest["project_id"] == identity.project_id
    assert [f["path"] for f in manifest["files"]] == [PROJECT_FILE, DATABASE_FILE]

    assert db_rows(root, "SELECT project_id, name, description FROM projects") == [
        (identity.project_id, "ReferenceStudy", "Synthetic study")
    ]
    assert db_rows(root, "SELECT version, name FROM schema_migrations") == SHIPPED
    events = db_rows(
        root, "SELECT event_type, object_id, event_payload_json FROM provenance_events"
    )
    assert [(e[0], e[1]) for e in events] == [("project.created", identity.project_id)]
    assert json.loads(events[0][2])["database_schema_version"] == LATEST_SCHEMA_VERSION


def test_open_save_close_and_reopen(tmp_path):
    service = make_service()
    root = tmp_path / "Study"
    created = service.create_project(root, "Study")

    session = service.open_project(root)
    assert session.identity == created
    saved = session.save()
    assert saved.updated_at > created.updated_at
    session.close()
    assert session.closed and not service.is_open(root)

    assert read_json(root, PROJECT_FILE)["updated_at"] == saved.updated_at
    assert db_rows(root, "SELECT updated_at FROM projects") == [(saved.updated_at,)]
    assert service.inspect_project(root).ok

    with service.open_project(root) as reopened:
        assert reopened.identity.project_id == created.project_id
        assert reopened.identity.created_at == created.created_at


def test_project_can_only_be_open_once_per_service(tmp_path):
    service = make_service()
    root = tmp_path / "Study"
    service.create_project(root, "Study")
    first = service.open_project(root)
    with pytest.raises(ProjectAlreadyOpenError):
        service.open_project(root)
    first.close()
    service.open_project(root).close()


def test_open_and_close_without_save_change_no_files(tmp_path):
    service = make_service()
    root = tmp_path / "Study"
    service.create_project(root, "Study")
    before = snapshot(root)
    with service.open_project(root):
        pass
    with pytest.raises(RuntimeError):
        with service.open_project(root):
            raise RuntimeError("boom")
    assert not service.is_open(root)
    assert snapshot(root) == before


@pytest.mark.parametrize(
    ("location", "name", "error"),
    [
        ("existing", "Study", ProjectAlreadyExistsError),
        ("relative", "Study", ProjectError),
        ("no-parent", "Study", ProjectNotFoundError),
        ("new", "   ", InvalidProjectNameError),
    ],
)
def test_create_rejects_bad_requests(tmp_path, location, name, error):
    roots = {
        "existing": tmp_path,
        "relative": Path("relative/Study"),
        "no-parent": tmp_path / "missing" / "Study",
        "new": tmp_path / "Study",
    }
    with pytest.raises(error):
        make_service().create_project(roots[location], name)
    assert not (tmp_path / "Study").exists()


def test_failed_create_leaves_nothing_behind(tmp_path, monkeypatch):
    def fail(*args, **kwargs):
        raise OSError("disk full (simulated)")

    monkeypatch.setattr(FileSystemProjectStore, "write_identity_files", fail)
    with pytest.raises(OSError):
        make_service().create_project(tmp_path / "Study", "Study")
    assert list(tmp_path.iterdir()) == []


def test_composition_root_uses_the_shipped_migrations(tmp_path):
    from pyr_stateplot.bootstrap.services import create_project_service

    service = create_project_service()
    root = tmp_path / "Study"
    service.create_project(root, "Study")
    report = service.inspect_project(root)
    assert report.ok and report.database_schema_version == LATEST_SCHEMA_VERSION


def test_open_missing_project(tmp_path):
    with pytest.raises(ProjectNotFoundError):
        make_service().open_project(tmp_path / "nowhere")


def test_older_project_requires_explicit_migration_with_backup(tmp_path):
    root = tmp_path / "Study"
    created = make_service().create_project(root, "Study")
    newer = make_service(with_test_migration=True)

    before = snapshot(root)
    with pytest.raises(MigrationRequiredError) as excinfo:
        newer.open_project(root)
    assert excinfo.value.details["pending_migrations"] == [NEXT]
    assert snapshot(root) == before  # opening never upgrades or rewrites anything

    assert newer.migrate_project(root) == [NEXT]
    backups = list((root / "backups").iterdir())
    assert len(backups) == 1 and backups[0].name.endswith(
        f"-schema-v{LATEST_SCHEMA_VERSION}.sqlite"
    )
    assert [r[0] for r in db_rows(root, "SELECT version FROM schema_migrations")] == [
        *ALL_VERSIONS,
        NEXT,
    ]
    assert db_rows(root, "SELECT project_id FROM projects") == [(created.project_id,)]
    assert read_json(root, PROJECT_FILE)["database_schema_version"] == NEXT
    migrated = db_rows(
        root,
        "SELECT event_payload_json FROM provenance_events WHERE event_type = ?",
        ("project.migrated",),
    )
    payload = json.loads(migrated[0][0])
    assert (payload["from_schema_version"], payload["to_schema_version"]) == (
        LATEST_SCHEMA_VERSION,
        NEXT,
    )
    assert payload["backup"] == f"backups/{backups[0].name}"

    assert newer.migrate_project(root) == []  # idempotent
    with newer.open_project(root) as session:
        assert session.identity.project_id == created.project_id

    backup_conn = connect(backups[0], read_only=True)
    versions = [r[0] for r in backup_conn.execute("SELECT version FROM schema_migrations")]
    assert versions == ALL_VERSIONS
    backup_conn.close()


def test_migration_refused_while_project_is_open(tmp_path):
    root = tmp_path / "Study"
    service = make_service()
    service.create_project(root, "Study")
    with service.open_project(root):
        with pytest.raises(ProjectAlreadyOpenError):
            service.migrate_project(root)


CHILD_CREATE = """
import sys
from pathlib import Path
from pyr_stateplot.bootstrap.services import create_project_service
service = create_project_service()
root = Path(sys.argv[1])
identity = service.create_project(root, "Restart Study", "created in process 1")
with service.open_project(root) as session:
    session.save()
print(identity.project_id)
"""

CHILD_REOPEN = """
import json, sys
from pathlib import Path
from pyr_stateplot.bootstrap.services import create_project_service
service = create_project_service()
with service.open_project(Path(sys.argv[1])) as session:
    conn = session.handle.connection
    print(json.dumps({
        "project_id": session.identity.project_id,
        "description": session.identity.description,
        "foreign_keys": conn.execute("PRAGMA foreign_keys").fetchone()[0],
        "schema_versions": [r[0] for r in conn.execute("SELECT version FROM schema_migrations")],
    }))
"""


def run_child(code, *args):
    env = dict(os.environ, PYTHONPATH=str(SRC))
    result = subprocess.run(
        [sys.executable, "-c", textwrap.dedent(code), *args],
        capture_output=True,
        text=True,
        timeout=120,
        env=env,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    return result.stdout.strip()


def test_project_survives_a_clean_process_restart(tmp_path):
    root = tmp_path / "Restart Study"  # includes a space, as real folders often do
    project_id = run_child(CHILD_CREATE, str(root))
    state = json.loads(run_child(CHILD_REOPEN, str(root)))
    assert state == {
        "project_id": project_id,
        "description": "created in process 1",
        "foreign_keys": 1,
        "schema_versions": ALL_VERSIONS,
    }
