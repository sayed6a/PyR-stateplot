"""Migration 011 (schema 10 → 11): technical repeats summarised is a known kind (ADR-029)."""

from __future__ import annotations

import sqlite3

import pytest

from pyr_stateplot.bootstrap import services
from pyr_stateplot.domain.errors import MigrationRequiredError
from pyr_stateplot.infrastructure.database.migrator import load_migrations
from tests.fixtures.demo import create_reference_project
from tests.integration.test_migration_006 import fresh_schema, rows, schema_of, undo_migration_11

TABLES = ("datasets", "dataset_versions", "dataset_columns", "transformations", "raw_files")


@pytest.fixture
def schema_10_project(tmp_path, data_files):
    root = tmp_path / "Ten"
    create_reference_project(root, data_files["reference_groups.csv"])
    conn = sqlite3.connect(root / "project.sqlite", autocommit=True)
    try:
        undo_migration_11(conn)
        assert schema_of(conn) == fresh_schema(load_migrations()[:10])
    finally:
        conn.close()
    return root


def insert_kind(root, kind: str) -> None:
    conn = sqlite3.connect(root / "project.sqlite", autocommit=True)
    try:
        (project,) = conn.execute("SELECT project_id FROM projects").fetchone()
        (version,) = conn.execute("SELECT dataset_version_id FROM dataset_versions").fetchone()
        conn.execute(
            "INSERT INTO transformations (transformation_id, project_id, kind, "
            "output_dataset_version_id, parameters_json, app_version, engine_json, created_at) "
            "VALUES ('t-test', ?, ?, ?, '{}', 'test', '{}', '2026-12-22T00:00:00Z')",
            (project, kind, version),
        )
    finally:
        conn.close()


def test_schema_10_project_upgrades_and_keeps_every_row(schema_10_project):
    root = schema_10_project
    projects = services.create_project_service()
    before = {t: rows(root, f"SELECT * FROM {t} ORDER BY 1") for t in TABLES}
    with pytest.raises(sqlite3.IntegrityError, match="unknown transformation kind"):
        insert_kind(root, "summarise_repeats")  # schema 10 does not know the kind
    with pytest.raises(MigrationRequiredError):
        projects.open_project(root)
    assert projects.migrate_project(root) == [11, 12, 13]
    assert len(list((root / "backups").glob("*schema-v10.sqlite"))) == 1
    assert projects.inspect_project(root).ok
    assert {t: rows(root, f"SELECT * FROM {t} ORDER BY 1") for t in TABLES} == before


def test_the_new_kind_is_accepted_and_others_are_still_refused(tmp_path):
    projects = services.create_project_service()
    root = tmp_path / "Fresh"
    projects.create_project(root, "Fresh")
    conn = sqlite3.connect(root / "project.sqlite", autocommit=True)
    try:
        sql = conn.execute(
            "SELECT sql FROM sqlite_master WHERE name = 'transformations_known_kind'"
        ).fetchone()[0]
    finally:
        conn.close()
    assert "'summarise_repeats'" in sql and "'units_from_columns'" in sql
    assert "'reshape_wider'" in sql  # every earlier kind is still listed
