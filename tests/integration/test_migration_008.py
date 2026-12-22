"""Migration 008 (schema 7 → 8): conditions unique per factor, rebuilt with foreign keys
off (M4, ADR-019); and the runner's foreign-keys-off procedure."""

from __future__ import annotations

import dataclasses
import sqlite3
from pathlib import Path

import pytest

from pyr_stateplot.bootstrap import services
from pyr_stateplot.domain.errors import MigrationError, MigrationRequiredError
from pyr_stateplot.domain.experiment import DatasetMapping, DesignType, ValidationStatus
from pyr_stateplot.infrastructure.database.migrator import (
    Migration,
    apply_migrations,
    load_migrations,
)
from tests.fixtures.demo import create_reference_project, import_csv
from tests.integration.test_migration_006 import fresh_schema, rows, schema_of, undo_migration_8

SCHEMA_7 = load_migrations()[:7]


def downgrade_to_schema_7(root: Path) -> None:
    conn = sqlite3.connect(root / "project.sqlite", autocommit=True)
    try:
        conn.execute("PRAGMA foreign_keys = OFF")
        undo_migration_8(conn)
        assert schema_of(conn) == fresh_schema(SCHEMA_7)
    finally:
        conn.close()


@pytest.fixture
def schema_7_project(tmp_path, data_files):
    root = tmp_path / "Seven"
    made = create_reference_project(root, data_files["reference_groups.csv"])
    downgrade_to_schema_7(root)
    return {**made, "root": root}


def test_schema_7_project_upgrades_and_keeps_its_design(schema_7_project):
    root = schema_7_project["root"]
    projects = services.create_project_service()
    experiments = services.create_experiment_service()
    tables = ("conditions", "unit_conditions", "experimental_units", "experiments")
    before = {t: rows(root, f"SELECT * FROM {t} ORDER BY 1") for t in tables}
    with pytest.raises(MigrationRequiredError):
        projects.open_project(root)

    assert projects.migrate_project(root) == [8, 9, 10, 11, 12, 13]
    assert len(list((root / "backups").glob("*schema-v7.sqlite"))) == 1
    assert projects.inspect_project(root).ok
    for table in tables[1:]:
        assert rows(root, f"SELECT * FROM {table} ORDER BY 1") == before[table]
    after = rows(
        root,
        "SELECT condition_id, experiment_id, condition_name, condition_type, metadata_json, "
        "factor_name FROM conditions ORDER BY 1",
    )
    assert [r[:5] for r in after] == before["conditions"]
    assert {r[5] for r in after} == {"group"}
    assert rows(root, "PRAGMA foreign_key_check") == []
    assert rows(root, "SELECT * FROM pragma_foreign_key_list('unit_conditions')")[0][2] == (
        "conditions"
    )

    with projects.open_project(root) as session:
        info = experiments.get_experiment(session, schema_7_project["experiment_id"])
        assert info.design.pairing is None
        assert info.design.factors[0].levels == ("Control", "Treatment_A", "Treatment_B")
        assert len(info.design.units) == 18
        assert set(info.condition_ids) == {
            ("group", lv) for lv in ("Control", "Treatment_A", "Treatment_B")
        }
        stored = experiments.validate(
            session, info.experiment_id, schema_7_project["dataset_version_id"]
        )
        assert stored.validation.status is ValidationStatus.VALID


def test_upgraded_project_takes_the_same_level_name_under_two_factors(schema_7_project, tmp_path):
    root = schema_7_project["root"]
    projects = services.create_project_service()
    projects.migrate_project(root)
    source = tmp_path / "crossed.csv"
    lines = ["unit_id,drug,light,response"]
    for i, (drug, light) in enumerate([("none", "none"), ("none", "yes"), ("yes", "none")] * 2):
        lines.append(f"P{i},{drug},{light},{i + 1}")
    lines += ["P6,yes,yes,7", "P7,yes,yes,8"]
    source.write_text("\n".join(lines) + "\n", encoding="utf-8")
    experiments = services.create_experiment_service()
    with projects.open_project(root) as session:
        version = import_csv(session, source, "Crossed")
        ids = {c.name: c.column_id for c in version.columns}
        proposal = experiments.propose_two_factor_design(
            session,
            version.dataset_version_id,
            ids["unit_id"],
            (ids["drug"], ids["light"]),
            name="Crossed",
        )
        assert not proposal.has_errors
        design = dataclasses.replace(proposal.design, independence_confirmed=True)
        mapping = DatasetMapping(
            version.dataset_version_id,
            ids["unit_id"],
            (("drug", ids["drug"]), ("light", ids["light"])),
            (ids["response"],),
        )
        info = experiments.create_experiment(session, design, mapping)
    assert info.design.design_type is DesignType.TWO_FACTOR
    assert rows(
        root,
        "SELECT factor_name, condition_name FROM conditions WHERE experiment_id = "
        f"'{info.experiment_id}' ORDER BY 1, 2",
    ) == [("drug", "none"), ("drug", "yes"), ("light", "none"), ("light", "yes")]


def test_a_condition_without_a_recorded_factor_stops_the_upgrade(schema_7_project):
    root = schema_7_project["root"]
    conn = sqlite3.connect(root / "project.sqlite", autocommit=True)
    conn.execute("UPDATE conditions SET metadata_json = '{\"position\": 0}' WHERE rowid = 1")
    conn.close()
    projects = services.create_project_service()
    with pytest.raises(MigrationError, match="008_conditions_unique_per_factor"):
        projects.migrate_project(root)
    assert rows(root, "SELECT max(version) FROM schema_migrations") == [(7,)]
    assert schema_of_file(root) == fresh_schema(SCHEMA_7)


def schema_of_file(root: Path):
    conn = sqlite3.connect(root / "project.sqlite")
    try:
        return schema_of(conn)
    finally:
        conn.close()


# ------------------------------------------------------------------ the runner
@pytest.fixture
def memory_db():
    conn = sqlite3.connect(":memory:", autocommit=True)
    conn.execute("PRAGMA foreign_keys = ON")
    yield conn
    conn.close()


BASE = Migration(
    1,
    "base",
    "CREATE TABLE schema_migrations (version INTEGER PRIMARY KEY, name TEXT NOT NULL, "
    "applied_at TEXT NOT NULL);\n"
    "CREATE TABLE parent (id TEXT PRIMARY KEY);\n"
    "CREATE TABLE child (id TEXT PRIMARY KEY, parent_id TEXT REFERENCES parent(id));\n"
    "INSERT INTO parent VALUES ('p');\nINSERT INTO child VALUES ('c', 'p');\n",
)


def test_only_a_first_line_marker_turns_foreign_keys_off():
    assert Migration(2, "x", "-- runner: foreign-keys-off\nSELECT 1;").foreign_keys_off
    assert not Migration(2, "x", "SELECT 1;\n-- runner: foreign-keys-off").foreign_keys_off
    assert not Migration(2, "x", "").foreign_keys_off
    assert [m.version for m in load_migrations() if m.foreign_keys_off] == [8]


def test_a_rebuild_with_foreign_keys_off_commits_and_restores_enforcement(memory_db):
    rebuild = Migration(
        2,
        "rebuild",
        "-- runner: foreign-keys-off\n"
        "CREATE TABLE parent_new (id TEXT PRIMARY KEY, label TEXT);\n"
        "INSERT INTO parent_new SELECT id, NULL FROM parent;\n"
        "DROP TABLE parent;\nALTER TABLE parent_new RENAME TO parent;\n",
    )
    conn = memory_db
    assert apply_migrations(conn, [BASE, rebuild]) == [1, 2]
    assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    assert conn.execute("SELECT * FROM child").fetchall() == [("c", "p")]
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO child VALUES ('d', 'missing')")


def test_a_rebuild_that_breaks_a_reference_rolls_back_and_restores_enforcement(memory_db):
    breaking = Migration(
        2,
        "breaking",
        "-- runner: foreign-keys-off\n"
        "CREATE TABLE parent_new (id TEXT PRIMARY KEY);\n"
        "DROP TABLE parent;\nALTER TABLE parent_new RENAME TO parent;\n",
    )
    conn = memory_db
    apply_migrations(conn, [BASE])
    with pytest.raises(MigrationError, match="foreign key violation") as caught:
        apply_migrations(conn, [BASE, breaking])
    assert caught.value.details["tables"] == ["child"]
    assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    assert [r[0] for r in conn.execute("SELECT version FROM schema_migrations")] == [1]
    assert conn.execute("SELECT * FROM parent").fetchall() == [("p",)]
    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
