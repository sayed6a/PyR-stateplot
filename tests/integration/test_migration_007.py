"""Migration 007 (schema 6 → 7): known transformation kinds (M3, ADR-018)."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from pyr_stateplot.bootstrap import services
from pyr_stateplot.domain.errors import MigrationRequiredError
from pyr_stateplot.domain.operations import CellEdit, EditCells
from pyr_stateplot.domain.transformation import ReproductionStatus, TransformationKind
from pyr_stateplot.infrastructure.database.migrator import load_migrations
from tests.fixtures.demo import create_reference_project
from tests.integration.test_migration_006 import fresh_schema, rows, schema_of, undo_migration_8

SCHEMA_6 = load_migrations()[:6]


def downgrade_to_schema_6(root: Path) -> None:
    conn = sqlite3.connect(root / "project.sqlite", autocommit=True)
    try:
        conn.execute("PRAGMA foreign_keys = OFF")
        undo_migration_8(conn)
        conn.execute("DROP TRIGGER transformations_known_kind")
        conn.execute("DELETE FROM schema_migrations WHERE version = 7")
        assert schema_of(conn) == fresh_schema(SCHEMA_6)
    finally:
        conn.close()


@pytest.fixture
def schema_6_project(tmp_path, data_files):
    root = tmp_path / "Six"
    made = create_reference_project(root, data_files["reference_groups.csv"])
    downgrade_to_schema_6(root)
    return {**made, "root": root}


def test_schema_6_project_upgrades_to_7_and_keeps_its_records(schema_6_project):
    root = schema_6_project["root"]
    projects = services.create_project_service()
    before = {
        table: rows(root, f"SELECT * FROM {table} ORDER BY 1")
        for table in ("transformations", "transformation_inputs", "dataset_versions")
    }
    with pytest.raises(MigrationRequiredError):
        projects.open_project(root)
    assert projects.migrate_project(root) == [7, 8, 9, 10, 11, 12, 13]
    for table, old in before.items():
        assert rows(root, f"SELECT * FROM {table} ORDER BY 1") == old
    assert len(list((root / "backups").glob("*schema-v6.sqlite"))) == 1
    assert projects.inspect_project(root).ok

    datasets = services.create_dataset_service()
    with projects.open_project(root) as session:
        version_id = schema_6_project["dataset_version_id"]
        version = datasets.get_version(session, version_id)
        column = {c.name: c.column_id for c in version.columns}["response"]
        edited = datasets.transform(
            session, EditCells(version_id, (CellEdit(0, column, 7),), "checked")
        )
        record = datasets.transformation_for(session, edited.dataset_version_id)
        assert record.kind is TransformationKind.CELL_EDIT
        for vid in (version_id, edited.dataset_version_id):
            assert datasets.reproduce(session, vid).status is ReproductionStatus.REPRODUCED


def test_the_database_refuses_an_unknown_kind(schema_6_project):
    root = schema_6_project["root"]
    services.create_project_service().migrate_project(root)
    conn = sqlite3.connect(root / "project.sqlite")
    try:
        project_id = conn.execute("SELECT project_id FROM projects").fetchone()[0]
        version_id = conn.execute("SELECT dataset_version_id FROM dataset_versions").fetchone()[0]
        with pytest.raises(sqlite3.IntegrityError, match="unknown transformation kind"):
            conn.execute(
                "INSERT INTO transformations (transformation_id, project_id, kind, "
                "output_dataset_version_id, parameters_json, app_version, created_at) "
                "VALUES ('t', ?, 'guessed', ?, '{}', 'x', 'now')",
                (project_id, version_id),
            )
    finally:
        conn.close()
