"""M2 exit gate: a schema-5 project with real records migrates forward to schema 6.

The schema-5 project is made with the application services (import, design, analysis,
graph) and then has migration 006's objects removed. The test first proves the result is
exactly a schema-5 database, so the migration is tested on a real schema-5 project, not on
an approximation of one.
"""

from __future__ import annotations

import sqlite3
from dataclasses import replace
from pathlib import Path

import pytest

from pyr_stateplot.application.analysis_service import AnalysisService
from pyr_stateplot.application.graph_service import GraphService
from pyr_stateplot.bootstrap import services
from pyr_stateplot.domain.errors import MigrationRequiredError
from pyr_stateplot.domain.graph import GraphType
from pyr_stateplot.domain.transformation import (
    ColumnMetadata,
    MetadataRevision,
    TransformationKind,
)
from pyr_stateplot.infrastructure.database.migrator import apply_migrations, load_migrations
from pyr_stateplot.infrastructure.rendering.matplotlib_renderer import MatplotlibRenderer
from pyr_stateplot.infrastructure.storage.analysis_store import FileSystemAnalysisStore
from pyr_stateplot.infrastructure.storage.dataset_store import FileSystemDatasetStore
from pyr_stateplot.infrastructure.storage.experiment_store import FileSystemExperimentStore
from pyr_stateplot.infrastructure.storage.graphics_store import FileSystemGraphicsStore
from pyr_stateplot.shared.ids import is_valid_id
from tests.fixtures.analysis import StubEngine
from tests.fixtures.demo import create_reference_project, import_csv

SCHEMA_5 = load_migrations()[:5]


def schema_of(conn: sqlite3.Connection) -> set[tuple[str, str, str]]:
    rows = conn.execute(
        "SELECT type, name, sql FROM sqlite_master "
        "WHERE name NOT LIKE 'sqlite_%' AND sql IS NOT NULL"
    ).fetchall()
    return {(r[0], r[1], " ".join(r[2].split())) for r in rows}


def fresh_schema(migrations) -> set[tuple[str, str, str]]:
    conn = sqlite3.connect(":memory:", autocommit=True)
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        apply_migrations(conn, migrations)
        return schema_of(conn)
    finally:
        conn.close()


_SCHEMA_7_CONDITIONS = """
CREATE TABLE conditions (
    condition_id TEXT PRIMARY KEY,
    experiment_id TEXT NOT NULL,
    condition_name TEXT NOT NULL,
    condition_type TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}',
    FOREIGN KEY (experiment_id) REFERENCES experiments(experiment_id),
    UNIQUE (experiment_id, condition_name)
)"""


def _known_kinds_of(migration: int) -> str:
    sql = load_migrations()[migration - 1].sql
    start = sql.index("CREATE TRIGGER transformations_known_kind")
    return sql[start : sql.index("END;", start) + len("END;")]


def undo_migration_13(conn: sqlite3.Connection) -> None:
    """Put back the list of transformation kinds exactly as migration 012 wrote it."""
    conn.execute("DROP TRIGGER transformations_known_kind")
    conn.execute(_known_kinds_of(12))
    conn.execute("DELETE FROM schema_migrations WHERE version = 13")


def undo_migration_12(conn: sqlite3.Connection) -> None:
    """Put back the list of transformation kinds exactly as migration 011 wrote it.
    Undoes migration 13 first."""
    undo_migration_13(conn)
    conn.execute("DROP TRIGGER transformations_known_kind")
    conn.execute(_known_kinds_of(11))
    conn.execute("DELETE FROM schema_migrations WHERE version = 12")


def undo_migration_11(conn: sqlite3.Connection) -> None:
    """Put back the list of transformation kinds exactly as migration 007 wrote it.
    Undoes migration 12 first."""
    undo_migration_12(conn)
    conn.execute("DROP TRIGGER transformations_known_kind")
    conn.execute(_known_kinds_of(7))
    conn.execute("DELETE FROM schema_migrations WHERE version = 11")


def undo_migration_10(conn: sqlite3.Connection) -> None:
    """Put back the rule of one experiment per dataset, exactly as migration 003 wrote it.
    Undoes migration 11 first."""
    undo_migration_11(conn)
    sql = load_migrations()[2].sql
    start = sql.index("CREATE TRIGGER design_mappings_one_experiment_per_dataset")
    conn.execute(sql[start : sql.index("END;", start) + len("END;")])
    conn.execute("DELETE FROM schema_migrations WHERE version = 10")


def undo_migration_9(conn: sqlite3.Connection) -> None:
    """Remove the report tables (with their indexes and triggers), which must be empty.
    Undoes migration 10 first."""
    undo_migration_10(conn)
    for table in ("report_exports", "report_blocks", "reports"):
        assert conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 0
        conn.execute(f"DROP TABLE {table}")
    conn.execute("DELETE FROM schema_migrations WHERE version = 9")


def undo_migration_8(conn: sqlite3.Connection) -> None:
    """Rebuild ``conditions`` as schema 7 had it (no factor_name, unique per experiment),
    keeping every row; the caller has turned foreign keys off. Undoes migration 9 first."""
    undo_migration_9(conn)
    triggers = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'trigger' AND tbl_name = 'unit_conditions'"
    ).fetchall()
    for name in ("unit_conditions_same_experiment", "unit_conditions_same_experiment_update"):
        conn.execute(f"DROP TRIGGER {name}")
    conn.execute(
        "CREATE TEMP TABLE conditions_v8 AS SELECT condition_id, experiment_id, "
        "condition_name, condition_type, metadata_json FROM conditions"
    )
    conn.execute("DROP TABLE conditions")
    conn.execute(_SCHEMA_7_CONDITIONS)
    conn.execute("INSERT INTO conditions SELECT * FROM temp.conditions_v8")
    conn.execute("DROP TABLE temp.conditions_v8")
    conn.execute("CREATE INDEX idx_conditions_experiment ON conditions(experiment_id)")
    for (sql,) in triggers:
        conn.execute(sql)
    conn.execute("DELETE FROM schema_migrations WHERE version = 8")


def downgrade_to_schema_5(root: Path) -> None:
    """Remove what migrations 006 and later added, in dependency order."""
    conn = sqlite3.connect(root / "project.sqlite", autocommit=True)
    try:
        conn.execute("PRAGMA foreign_keys = OFF")
        undo_migration_8(conn)
    finally:
        conn.close()
    added = fresh_schema(load_migrations()[:7]) - fresh_schema(SCHEMA_5)
    conn = sqlite3.connect(root / "project.sqlite", autocommit=True)
    try:
        conn.execute("PRAGMA foreign_keys = OFF")
        for kind in ("trigger", "index", "table"):
            names = sorted(name for t, name, _ in added if t == kind)
            if kind == "table":  # children first
                names.sort(key=lambda n: ("inputs" not in n, "levels" not in n, n))
            for name in names:
                conn.execute(f'DROP {kind.upper()} "{name}"')
        conn.execute("DELETE FROM schema_migrations WHERE version >= 6")
        assert schema_of(conn) == fresh_schema(SCHEMA_5)
    finally:
        conn.close()


def analysis_service() -> AnalysisService:
    return AnalysisService(
        FileSystemAnalysisStore, FileSystemExperimentStore, FileSystemDatasetStore, StubEngine()
    )


@pytest.fixture
def schema_5_project(tmp_path, data_files):
    root = tmp_path / "Old study"
    made = create_reference_project(root, data_files["reference_groups.csv"])
    analyses = analysis_service()
    graphs = GraphService(
        FileSystemGraphicsStore,
        FileSystemAnalysisStore,
        FileSystemExperimentStore,
        FileSystemDatasetStore,
        MatplotlibRenderer(),
    )
    projects = services.create_project_service()
    with projects.open_project(root) as session:
        services.create_experiment_service().validate(
            session, made["experiment_id"], made["dataset_version_id"]
        )
        plan = analyses.plan_one_way_anova(
            session, made["experiment_id"], made["dataset_version_id"]
        )
        run = analyses.run(session, plan)
        graph = graphs.save(
            session,
            "Means",
            graphs.spec_from_analysis(session, run.analysis_id, run.revision, GraphType.MEAN_CI),
        )
        second = import_csv(session, data_files["reference_groups.csv"], "Second copy")
    downgrade_to_schema_5(root)
    return {
        **made,
        "root": root,
        "analysis": (run.analysis_id, run.revision),
        "graph_id": graph.graph_id,
        "second_version_id": second.dataset_version_id,
    }


def rows(root: Path, sql: str) -> list[tuple]:
    conn = sqlite3.connect(root / "project.sqlite")
    try:
        return [tuple(r) for r in conn.execute(sql)]
    finally:
        conn.close()


def test_schema_5_project_must_be_upgraded_and_keeps_everything(schema_5_project):
    root = schema_5_project["root"]
    projects = services.create_project_service()
    before = {
        table: rows(root, f"SELECT * FROM {table} ORDER BY 1")
        for table in (
            "datasets",
            "dataset_versions",
            "dataset_columns",
            "raw_files",
            "analysis_revisions",
            "analysis_results",
            "graphs",
            "provenance_events",
        )
    }
    with pytest.raises(MigrationRequiredError):
        projects.open_project(root)
    assert projects.migrate_project(root) == [6, 7, 8, 9, 10, 11, 12, 13]
    for table, old in before.items():
        after = rows(root, f"SELECT * FROM {table} ORDER BY 1")
        if table == "provenance_events":  # the upgrade itself is recorded
            added = [r for r in after if r not in old]
            assert set(old) <= set(after) and [r[2] for r in added] == ["project.migrated"]
        else:
            assert after == old, table
    assert len(list((root / "backups").glob("*schema-v5.sqlite"))) == 1
    assert projects.inspect_project(root).ok


def test_every_existing_version_gets_a_backfilled_import_record(schema_5_project):
    root = schema_5_project["root"]
    services.create_project_service().migrate_project(root)
    records = rows(
        root,
        "SELECT t.transformation_id, t.kind, t.output_dataset_version_id, t.app_version, "
        "t.backfilled, t.parameters_json = v.transformation_json, i.raw_file_id, "
        "i.dataset_version_id, v.raw_file_id FROM transformations t "
        "JOIN dataset_versions v ON v.dataset_version_id = t.output_dataset_version_id "
        "JOIN transformation_inputs i ON i.transformation_id = t.transformation_id",
    )
    versions = {r[0] for r in rows(root, "SELECT dataset_version_id FROM dataset_versions")}
    assert {r[2] for r in records} == versions and len(records) == 2
    for tid, kind, _out, app, backfilled, same, raw_in, version_in, raw in records:
        assert is_valid_id(tid)
        assert kind == "import" and backfilled == 1 and same == 1
        assert app == "0.1.0"  # copied from the import record, not invented
        assert raw_in == raw and version_in is None


@pytest.mark.parametrize(
    ("stored", "kind", "app", "parameters"),
    [
        (
            '{"operation": "merge", "engine": "x", "app_version": 3}',
            "unrecorded",
            "not recorded",
            {"operation": "merge", "engine": "x", "app_version": 3},
        ),
        ("{}", "unrecorded", "not recorded", {}),
        ("[1, 2]", "unrecorded", "not recorded", {}),
        ("not json", "unrecorded", "not recorded", {}),
    ],
)
def test_unknown_or_damaged_import_records_still_upgrade(
    schema_5_project, stored, kind, app, parameters
):
    """A record this version did not write is marked unrecorded, never guessed."""
    root = schema_5_project["root"]
    version_id = schema_5_project["second_version_id"]
    conn = sqlite3.connect(root / "project.sqlite", autocommit=True)
    try:
        trigger = conn.execute(
            "SELECT sql FROM sqlite_master WHERE name = 'dataset_versions_no_update'"
        ).fetchone()[0]
        conn.execute("DROP TRIGGER dataset_versions_no_update")
        conn.execute(
            "UPDATE dataset_versions SET transformation_json = ? WHERE dataset_version_id = ?",
            (stored, version_id),
        )
        conn.execute(trigger)
    finally:
        conn.close()
    projects = services.create_project_service()
    assert projects.migrate_project(root) == [6, 7, 8, 9, 10, 11, 12, 13]
    with projects.open_project(root) as session:
        record = services.create_dataset_service().transformation_for(session, version_id)
    assert record.kind is TransformationKind(kind) and record.backfilled
    assert record.parameters == parameters and record.engine == {}
    assert record.app_version == app


def test_migrated_project_works_with_the_new_features(schema_5_project, data_files):
    root = schema_5_project["root"]
    projects = services.create_project_service()
    projects.migrate_project(root)
    datasets = services.create_dataset_service()
    analyses = analysis_service()
    with projects.open_project(root) as session:
        old_id = schema_5_project["dataset_version_id"]
        record = datasets.transformation_for(session, old_id)
        assert record.kind is TransformationKind.IMPORT and record.backfilled
        # The old version still reads, and the old analysis and graph still load.
        reader = datasets.open_table(session, old_id)
        try:
            assert reader.row_count == 18
        finally:
            reader.close()
        analysis_id, revision = schema_5_project["analysis"]
        assert analyses.get_run(session, analysis_id, revision).result is not None
        assert services.create_graph_service().get(session, schema_5_project["graph_id"])
        # A metadata revision of a migrated version, and a fresh import.
        old = datasets.get_version(session, old_id)
        columns = tuple(
            replace(ColumnMetadata.of(c), name="response_mg", unit="mg")
            if c.name == "response"
            else ColumnMetadata.of(c)
            for c in old.columns
        )
        revised = datasets.revise_metadata(session, MetadataRevision(old_id, columns, "units"))
        assert revised.version_number == 2
        assert revised.source_dataset_version_id == old_id
        new = import_csv(session, data_files["reference_groups.csv"], "After upgrade")
        assert not datasets.transformation_for(session, new.dataset_version_id).backfilled
    assert projects.inspect_project(root).ok


def test_archive_of_a_migrated_project_imports_and_checks(schema_5_project, tmp_path):
    root = schema_5_project["root"]
    projects = services.create_project_service()
    projects.migrate_project(root)
    archives = services.create_archive_service()
    with projects.open_project(root) as session:
        exported = archives.export(session, tmp_path / "old.zip")
    copy = tmp_path / "Copy"
    archives.import_archive(exported.path, copy)
    assert projects.inspect_project(copy).ok
    assert rows(copy, "SELECT COUNT(*) FROM transformations WHERE backfilled = 1") == [(2,)]


def test_a_project_without_datasets_migrates(tmp_path):
    from pyr_stateplot.application.project_service import ProjectService
    from pyr_stateplot.infrastructure.storage.project_store import FileSystemProjectStore

    root = tmp_path / "Empty"
    ProjectService(FileSystemProjectStore(migrations=SCHEMA_5)).create_project(root, "Empty")
    projects = services.create_project_service()
    assert projects.migrate_project(root) == [6, 7, 8, 9, 10, 11, 12, 13]
    assert rows(root, "SELECT COUNT(*) FROM transformations") == [(0,)]
    projects.open_project(root).close()
