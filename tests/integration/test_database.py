"""SQLite layer: connection settings, foreign keys, transactions, migrations, backup."""

import sqlite3

import pytest

from pyr_stateplot.domain.errors import IncompatibleProjectError, MigrationError
from pyr_stateplot.infrastructure.database.backup import (
    BackupError,
    backup_database,
    journal_path,
    restore_database,
)
from pyr_stateplot.infrastructure.database.connection import (
    connect,
    integrity_problems,
    transaction,
)
from pyr_stateplot.infrastructure.database.migrator import (
    Migration,
    applied_versions,
    apply_migrations,
    load_migrations,
    validate_migrations,
)
from tests.fixtures.projects import (
    ALL_VERSIONS,
    LATEST_SCHEMA_VERSION,
    TEST_MIGRATION,
    fake_clock,
)

EXPECTED_TABLES = {
    "schema_migrations", "projects", "experiments", "datasets", "dataset_versions",
    "dataset_columns", "experimental_units", "conditions", "unit_conditions", "analyses",
    "analysis_revisions", "analysis_results", "graphs", "figures", "figure_objects",
    "provenance_events", "raw_files", "import_operations", "design_mappings",
    "design_mapping_columns", "design_validations", "analysis_executions",
    "analysis_artifacts", "image_assets", "graphic_exports", "dataset_column_levels",
    "transformations", "transformation_inputs", "reports", "report_blocks", "report_exports",
}  # fmt: skip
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
NEXT = LATEST_SCHEMA_VERSION + 1


@pytest.fixture
def db(tmp_path):
    conn = connect(tmp_path / "project.sqlite")
    apply_migrations(conn, now=fake_clock())
    yield conn
    conn.close()


def insert_project(conn, project_id="p1"):
    conn.execute("INSERT INTO projects VALUES (?, 'P', NULL, 't0', 't0')", (project_id,))


def test_connection_settings(tmp_path):
    conn = connect(tmp_path / "a.sqlite")
    assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "delete"
    assert conn.execute("PRAGMA busy_timeout").fetchone()[0] == 5000
    conn.close()
    ro = connect(tmp_path / "a.sqlite", read_only=True)
    assert ro.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    with pytest.raises(sqlite3.OperationalError):
        ro.execute("CREATE TABLE t (x)")
    ro.close()


def test_read_only_open_of_missing_file_does_not_create_it(tmp_path):
    with pytest.raises(sqlite3.OperationalError):
        connect(tmp_path / "missing.sqlite", read_only=True)
    assert not (tmp_path / "missing.sqlite").exists()


def test_paths_with_spaces_and_non_ascii_characters(tmp_path):
    folder = tmp_path / "Studie Ä 1"
    folder.mkdir()
    conn = connect(folder / "project.sqlite")
    apply_migrations(conn)
    conn.close()
    ro = connect(folder / "project.sqlite", read_only=True)
    assert applied_versions(ro) == ALL_VERSIONS
    ro.close()


def test_shipped_migrations_create_expected_schema(db):
    tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert tables == EXPECTED_TABLES
    rows = db.execute("SELECT version, name FROM schema_migrations").fetchall()
    assert [tuple(r) for r in rows] == SHIPPED
    assert integrity_problems(db) == []


def test_foreign_keys_are_enforced(db):
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        db.execute(
            "INSERT INTO experiments VALUES ('e1', 'no-such-project', 'E', 'one_way', '{}', 't')"
        )


def test_failed_transaction_rolls_back_every_statement(db):
    with pytest.raises(sqlite3.IntegrityError):
        with transaction(db):
            insert_project(db, "p1")
            db.execute("INSERT INTO experiments VALUES ('e1', 'missing', 'E', 'x', '{}', 't')")
    assert db.execute("SELECT COUNT(*) FROM projects").fetchone()[0] == 0
    assert not db.in_transaction


def test_duplicate_project_identifier_is_rejected(db):
    insert_project(db, "p1")
    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):
        insert_project(db, "p1")


def test_migrations_are_idempotent(db):
    assert apply_migrations(db) == []
    assert applied_versions(db) == ALL_VERSIONS


def test_upgrade_applies_only_pending_and_keeps_data(db):
    insert_project(db)
    applied = apply_migrations(db, load_migrations() + [TEST_MIGRATION])
    assert applied == [NEXT]
    assert applied_versions(db) == [*ALL_VERSIONS, NEXT]
    assert db.execute("SELECT project_id FROM projects").fetchone()[0] == "p1"


def test_failing_migration_leaves_previous_version(db):
    broken = Migration(NEXT, "broken", "CREATE TABLE ok_table (x);\nTHIS IS NOT SQL;\n")
    with pytest.raises(MigrationError):
        apply_migrations(db, load_migrations() + [broken])
    assert applied_versions(db) == ALL_VERSIONS
    tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert "ok_table" not in tables


def test_schema_newer_than_application_is_incompatible(db):
    db.execute("INSERT INTO schema_migrations VALUES (?, 'future', 't')", (NEXT,))
    with pytest.raises(IncompatibleProjectError):
        apply_migrations(db)


def test_gap_in_history_is_rejected(db):
    db.execute("DELETE FROM schema_migrations")
    db.execute("INSERT INTO schema_migrations VALUES (?, 'x', 't')", (NEXT,))
    with pytest.raises(MigrationError):
        apply_migrations(db, load_migrations() + [TEST_MIGRATION])


def test_migration_files_must_not_control_transactions_or_foreign_keys():
    for sql in ["BEGIN;\nCREATE TABLE t (x);", "PRAGMA foreign_keys = ON;", "COMMIT;"]:
        with pytest.raises(RuntimeError):
            validate_migrations([Migration(1, "x", sql)])
    with pytest.raises(RuntimeError):
        validate_migrations([Migration(2, "gap", "CREATE TABLE t (x);")])
    shipped = load_migrations()
    assert [(m.version, m.name) for m in shipped] == SHIPPED
    for migration in shipped:
        code = "\n".join(line.split("--")[0] for line in migration.sql.splitlines())
        assert "PRAGMA foreign_keys" not in code


def test_backup_and_restore_round_trip(tmp_path, db):
    insert_project(db, "before-backup")
    backup = backup_database(db, tmp_path / "backups" / "b1.sqlite")
    insert_project(db, "after-backup")
    db.close()
    database = tmp_path / "project.sqlite"
    restore_database(backup, database)
    conn = connect(database)
    assert [r[0] for r in conn.execute("SELECT project_id FROM projects")] == ["before-backup"]
    assert integrity_problems(conn) == []
    with pytest.raises(BackupError):
        backup_database(conn, backup)  # never overwrite an existing backup
    conn.close()


def test_restore_refuses_when_a_journal_exists(tmp_path, db):
    backup = backup_database(db, tmp_path / "b.sqlite")
    db.close()
    database = tmp_path / "project.sqlite"
    journal_path(database).write_bytes(b"pretend hot journal")
    with pytest.raises(BackupError):
        restore_database(backup, database)


def test_migration_002_upgrades_existing_data_without_loss(tmp_path):
    """The shipped upgrade from schema 1 to 2 keeps existing dataset rows."""
    conn = connect(tmp_path / "project.sqlite")
    try:
        apply_migrations(conn, load_migrations()[:1], now=fake_clock())
        insert_project(conn)
        conn.execute("INSERT INTO datasets VALUES ('d1', 'p1', NULL, 'Old', NULL, 't0')")
        conn.execute(
            "INSERT INTO dataset_versions (dataset_version_id, dataset_id, version_number, "
            "storage_format, relative_path, row_count, column_count, sha256, created_at) "
            "VALUES ('v1', 'd1', 1, 'parquet', 'data/imported/v1.parquet', 18, 3, ?, 't0')",
            ("a" * 64,),
        )
        assert apply_migrations(conn, now=fake_clock()) == [2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13]
        row = conn.execute(
            "SELECT dataset_version_id, row_count, raw_file_id, size_bytes FROM dataset_versions"
        ).fetchone()
        assert tuple(row) == ("v1", 18, None, None)
        assert integrity_problems(conn) == []
        with pytest.raises(sqlite3.IntegrityError, match="immutable"):
            conn.execute("UPDATE dataset_versions SET row_count = 2")
    finally:
        conn.close()
