"""Migration 012 (schema 11 → 12): one row per unit is a known kind (ADR-029)."""

from __future__ import annotations

import sqlite3

import pytest

from pyr_stateplot.bootstrap import services
from pyr_stateplot.domain.errors import MigrationRequiredError
from pyr_stateplot.infrastructure.database.migrator import load_migrations
from tests.fixtures.demo import create_reference_project
from tests.integration.test_migration_006 import fresh_schema, rows, schema_of, undo_migration_12
from tests.integration.test_migration_011 import TABLES, insert_kind


@pytest.fixture
def schema_11_project(tmp_path, data_files):
    root = tmp_path / "Eleven"
    create_reference_project(root, data_files["reference_groups.csv"])
    conn = sqlite3.connect(root / "project.sqlite", autocommit=True)
    try:
        undo_migration_12(conn)
        assert schema_of(conn) == fresh_schema(load_migrations()[:11])
    finally:
        conn.close()
    return root


def test_schema_11_project_upgrades_and_keeps_every_row(schema_11_project):
    root = schema_11_project
    projects = services.create_project_service()
    before = {t: rows(root, f"SELECT * FROM {t} ORDER BY 1") for t in TABLES}
    with pytest.raises(sqlite3.IntegrityError, match="unknown transformation kind"):
        insert_kind(root, "units_from_columns")  # schema 11 does not know the new kind
    with pytest.raises(MigrationRequiredError):
        projects.open_project(root)
    assert projects.migrate_project(root) == [12, 13]
    assert len(list((root / "backups").glob("*schema-v11.sqlite"))) == 1
    assert projects.inspect_project(root).ok
    assert {t: rows(root, f"SELECT * FROM {t} ORDER BY 1") for t in TABLES} == before
    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):
        insert_kind(root, "units_from_columns")  # past the kind check once upgraded
    with pytest.raises(sqlite3.IntegrityError, match="unknown transformation kind"):
        insert_kind(root, "units_from_rows")
