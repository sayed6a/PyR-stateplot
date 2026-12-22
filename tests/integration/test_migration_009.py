"""Migration 009 (schema 8 → 9): reports, their blocks and exports (M8, ADR-027)."""

from __future__ import annotations

import sqlite3

import pytest

from pyr_stateplot.bootstrap import services
from pyr_stateplot.domain.errors import MigrationRequiredError
from pyr_stateplot.infrastructure.database.migrator import load_migrations
from tests.fixtures.demo import create_reference_project
from tests.integration.test_migration_006 import fresh_schema, rows, schema_of, undo_migration_9

TABLES = ("datasets", "dataset_versions", "experiments", "conditions", "unit_conditions")


@pytest.fixture
def schema_8_project(tmp_path, data_files):
    root = tmp_path / "Eight"
    create_reference_project(root, data_files["reference_groups.csv"])
    conn = sqlite3.connect(root / "project.sqlite", autocommit=True)
    try:
        undo_migration_9(conn)
        assert schema_of(conn) == fresh_schema(load_migrations()[:8])
    finally:
        conn.close()
    return root


def test_schema_8_project_upgrades_and_keeps_everything(schema_8_project):
    root = schema_8_project
    projects = services.create_project_service()
    before = {t: rows(root, f"SELECT * FROM {t} ORDER BY 1") for t in TABLES}
    with pytest.raises(MigrationRequiredError):
        projects.open_project(root)
    assert projects.migrate_project(root) == [9, 10, 11, 12, 13]
    assert len(list((root / "backups").glob("*schema-v8.sqlite"))) == 1
    assert projects.inspect_project(root).ok
    assert {t: rows(root, f"SELECT * FROM {t} ORDER BY 1") for t in TABLES} == before
    for table in ("reports", "report_blocks", "report_exports"):
        assert rows(root, f"SELECT * FROM {table}") == []
    assert rows(root, "PRAGMA foreign_key_check") == []


def test_an_older_project_is_archived_without_report_tables(schema_8_project, tmp_path):
    from pyr_stateplot.infrastructure.storage.archive_store import _export_files

    conn = sqlite3.connect(schema_8_project / "project.sqlite")
    try:
        assert _export_files(conn) == {}
    finally:
        conn.close()
