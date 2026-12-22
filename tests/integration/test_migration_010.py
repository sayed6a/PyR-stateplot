"""Migration 010 (schema 9 → 10): a dataset may serve several designs (M10, ADR-029)."""

from __future__ import annotations

import dataclasses
import sqlite3

import pytest

from pyr_stateplot.bootstrap import services
from pyr_stateplot.domain.errors import MigrationRequiredError
from pyr_stateplot.infrastructure.database.migrator import load_migrations
from tests.fixtures.demo import create_reference_project
from tests.integration.test_migration_006 import fresh_schema, rows, schema_of, undo_migration_10

TABLES = (
    "datasets",
    "dataset_versions",
    "experiments",
    "experimental_units",
    "conditions",
    "unit_conditions",
    "design_mappings",
    "design_mapping_columns",
    "design_validations",
)
RULE = "design_mappings_one_experiment_per_dataset"


@pytest.fixture
def schema_9_project(tmp_path, data_files):
    root = tmp_path / "Nine"
    made = create_reference_project(root, data_files["reference_groups.csv"])
    conn = sqlite3.connect(root / "project.sqlite", autocommit=True)
    try:
        undo_migration_10(conn)
        assert schema_of(conn) == fresh_schema(load_migrations()[:9])
    finally:
        conn.close()
    return root, made


def trigger_names(root) -> set[str]:
    return {r[0] for r in rows(root, "SELECT name FROM sqlite_master WHERE type = 'trigger'")}


def test_schema_9_project_upgrades_keeps_everything_and_drops_only_the_rule(schema_9_project):
    root, _made = schema_9_project
    projects = services.create_project_service()
    before = {t: rows(root, f"SELECT * FROM {t} ORDER BY 1") for t in TABLES}
    triggers = trigger_names(root)
    with pytest.raises(MigrationRequiredError):
        projects.open_project(root)
    assert projects.migrate_project(root) == [10, 11, 12, 13]
    assert len(list((root / "backups").glob("*schema-v9.sqlite"))) == 1
    assert projects.inspect_project(root).ok
    assert {t: rows(root, f"SELECT * FROM {t} ORDER BY 1") for t in TABLES} == before
    assert trigger_names(root) == triggers - {RULE}
    assert rows(root, "PRAGMA foreign_key_check") == []


def test_after_the_upgrade_a_second_design_can_use_the_same_dataset(schema_9_project):
    root, made = schema_9_project
    projects, experiments = services.create_project_service(), services.create_experiment_service()
    projects.migrate_project(root)
    with projects.open_project(root) as session:
        [first] = experiments.list_experiments(session)
        [mapping] = experiments.mappings(session, first.experiment_id)
        second = experiments.create_experiment(
            session, dataclasses.replace(first.design, name="Second view"), mapping.mapping
        )
        validation = experiments.latest_validation(
            session, second.experiment_id, made["dataset_version_id"]
        )
        assert validation is not None and validation.validation.status.value == "valid"
        assert {e.experiment_id for e in experiments.list_experiments(session)} == {
            first.experiment_id,
            second.experiment_id,
        }
