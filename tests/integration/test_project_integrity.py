"""Integrity inspection of malformed, partially missing and incompatible projects.

Every case checks that the problem is reported with a specific code, that the
service refuses to open the project, and that inspection changed no files.
"""

import os

import pytest

from pyr_stateplot.domain.errors import (
    IncompatibleProjectError,
    ProjectIntegrityError,
)
from pyr_stateplot.domain.project import Severity
from pyr_stateplot.infrastructure.database.backup import journal_path
from pyr_stateplot.infrastructure.storage.project_store import FileSystemProjectStore
from pyr_stateplot.shared.ids import new_id
from tests.fixtures.projects import (
    DATABASE_FILE,
    LATEST_SCHEMA_VERSION,
    MANIFEST_FILE,
    PROJECT_FILE,
    create_valid_project,
    fake_clock,
    make_service,
    raw_connection,
    read_json,
    set_project_field,
    snapshot,
    write_json,
)


def remove(name):
    return lambda root: (root / name).unlink()


def write_text(name, text):
    return lambda root: (root / name).write_text(text, encoding="utf-8")


def project_field(key, value):
    return lambda root: set_project_field(root, key, value)


def run_sql(sql):
    def damage(root):
        conn = raw_connection(root)
        conn.execute(sql)
        conn.close()

    return damage


def add_manifest_entry(entry):
    def damage(root):
        manifest = read_json(root, MANIFEST_FILE)
        manifest["files"].append(entry)
        write_json(root, MANIFEST_FILE, manifest)

    return damage


def symlink_project_file_outside(root):
    outside = root.parent / "elsewhere.json"
    outside.write_text((root / PROJECT_FILE).read_text())
    (root / PROJECT_FILE).unlink()
    os.symlink(outside, root / PROJECT_FILE)


DAMAGE_CASES = {
    "project_file_missing": remove(PROJECT_FILE),
    "project_file_malformed": write_text(PROJECT_FILE, "{not json"),
    "project_file_malformed:array": write_text(PROJECT_FILE, "[]"),
    "project_file_invalid:id": project_field("project_id", "not-a-uuid"),
    "project_file_invalid:type": project_field("project_format_version", "1"),
    "project_file_invalid:bool": project_field("project_format_version", True),
    "project_file_invalid:marker": project_field("format", "something-else"),
    "database_missing": remove(DATABASE_FILE),
    "database_unreadable": write_text(DATABASE_FILE, "this is not a database"),
    "database_needs_recovery": lambda root: journal_path(root / DATABASE_FILE).write_bytes(b"x"),
    "project_record_count:duplicate": run_sql(
        f"INSERT INTO projects VALUES ('{new_id()}', 'Copy', NULL, 't', 't')"
    ),
    "project_record_count:none": run_sql("DELETE FROM projects"),
    "foreign_key_violation": run_sql(
        "INSERT INTO experiments VALUES ('e1', 'missing-project', 'E', 'x', '{}', 't')"
    ),
    "schema_history_invalid": run_sql("UPDATE schema_migrations SET version = 0 WHERE version = 1"),
    "database_uninitialised": run_sql("DELETE FROM schema_migrations"),
    "project_id_mismatch": project_field("project_id", new_id()),
    "manifest_missing": remove(MANIFEST_FILE),
    "manifest_malformed": write_text(MANIFEST_FILE, "{"),
    "manifest_unsupported": lambda root: write_json(
        root, MANIFEST_FILE, {**read_json(root, MANIFEST_FILE), "manifest_version": 9}
    ),
    "path_outside_project:manifest": add_manifest_entry({"path": "../outside.txt"}),
    "path_outside_project:absolute": add_manifest_entry({"path": "/etc/hosts"}),
    "path_outside_project:symlink": symlink_project_file_outside,
    "managed_file_missing": add_manifest_entry({"path": "data/raw/missing.csv", "sha256": None}),
    "checksum_mismatch": project_field("description", "edited outside the application"),
}


@pytest.mark.parametrize("case", sorted(DAMAGE_CASES))
def test_damaged_project_is_reported_and_not_opened(tmp_path, case):
    root = create_valid_project(tmp_path)
    DAMAGE_CASES[case](root)
    expected_code = case.split(":")[0]
    service = make_service()

    before = snapshot(root)
    report = service.inspect_project(root)
    assert expected_code in {i.code for i in report.errors()}, report.issues
    with pytest.raises(ProjectIntegrityError) as excinfo:
        service.open_project(root)
    assert expected_code in excinfo.value.details["codes"]
    assert excinfo.value.user_action
    assert snapshot(root) == before, "inspection or a refused open modified the project"
    assert not service.is_open(root)


@pytest.mark.parametrize(
    ("damage", "code"),
    [
        (project_field("project_format_version", 2), "project_format_too_new"),
        (
            run_sql(
                f"INSERT INTO schema_migrations VALUES ({LATEST_SCHEMA_VERSION + 1}, 'future', 't')"
            ),
            "schema_too_new",
        ),
    ],
)
def test_newer_projects_are_reported_as_incompatible(tmp_path, damage, code):
    root = create_valid_project(tmp_path)
    damage(root)
    service = make_service()
    before = snapshot(root)
    assert service.inspect_project(root).has_code(code)
    with pytest.raises(IncompatibleProjectError):
        service.open_project(root)
    assert snapshot(root) == before


def test_valid_project_inspection_is_clean_and_read_only(tmp_path):
    root = create_valid_project(tmp_path)
    before = snapshot(root)
    report = make_service().inspect_project(root)
    assert report.ok and report.issues == []
    assert report.database_schema_version == LATEST_SCHEMA_VERSION
    assert report.pending_migrations == []
    assert snapshot(root) == before


@pytest.mark.parametrize("damage", [remove(MANIFEST_FILE), write_text(MANIFEST_FILE, "{")])
def test_manifest_can_be_rebuilt_when_everything_else_is_consistent(tmp_path, damage):
    root = create_valid_project(tmp_path)
    damage(root)
    service = make_service()
    service.rebuild_manifest(root)
    assert service.inspect_project(root).ok
    service.open_project(root).close()


def test_manifest_rebuild_is_refused_when_the_database_is_damaged(tmp_path):
    root = create_valid_project(tmp_path)
    (root / MANIFEST_FILE).unlink()
    (root / DATABASE_FILE).unlink()
    with pytest.raises(ProjectIntegrityError):
        make_service().rebuild_manifest(root)
    assert not (root / MANIFEST_FILE).exists()


def test_schema_version_mismatch_is_a_warning_fixed_on_save(tmp_path):
    root = create_valid_project(tmp_path)
    # Simulate an interrupted save: project.json is stale but the manifest matches it.
    set_project_field(root, "database_schema_version", LATEST_SCHEMA_VERSION + 1)
    FileSystemProjectStore(now=fake_clock()).rebuild_manifest(root)
    service = make_service()
    report = service.inspect_project(root)
    assert report.ok
    assert [i.code for i in report.issues if i.severity is Severity.WARNING] == [
        "schema_version_mismatch"
    ]
    with service.open_project(root) as session:
        session.save()
    assert read_json(root, PROJECT_FILE)["database_schema_version"] == LATEST_SCHEMA_VERSION
    assert service.inspect_project(root).issues == []


def test_service_refuses_to_rebuild_a_manifest_over_an_edited_project_file(tmp_path):
    """An edited project.json is a checksum mismatch, not a manifest problem: rebuilding
    would silently accept the edit, so the service refuses."""
    root = create_valid_project(tmp_path)
    set_project_field(root, "description", "edited outside the application")
    with pytest.raises(ProjectIntegrityError) as excinfo:
        make_service().rebuild_manifest(root)
    assert excinfo.value.details["codes"] == ["checksum_mismatch"]
