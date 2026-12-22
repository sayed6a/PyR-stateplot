"""Experimental design on real projects: storage, mapping, validation, reopen."""

from __future__ import annotations

import dataclasses
import json
import os
import sqlite3
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from pyr_stateplot.application.experiment_service import ExperimentService
from pyr_stateplot.domain.dataset import ColumnRole
from pyr_stateplot.domain.errors import (
    DatasetLinkError,
    DuplicateExperimentNameError,
    InvalidDesignError,
)
from pyr_stateplot.domain.experiment import DatasetMapping, ValidationStatus
from pyr_stateplot.domain.project import Severity
from pyr_stateplot.infrastructure.database.connection import connect
from pyr_stateplot.infrastructure.storage.dataset_store import FileSystemDatasetStore
from pyr_stateplot.infrastructure.storage.experiment_store import FileSystemExperimentStore
from tests.fixtures.projects import DATABASE_FILE, fake_clock
from tests.integration.test_dataset_import import Project

SRC = Path(__file__).resolve().parents[2] / "src"
ROLES = {
    0: {"role": ColumnRole.EXPERIMENTAL_UNIT_ID},
    1: {"role": ColumnRole.GROUP},
    2: {"role": ColumnRole.OUTCOME},
}


class DesignProject(Project):
    def __init__(self, parent: Path) -> None:
        super().__init__(parent)
        clock = fake_clock(5000)
        self.experiments = ExperimentService(
            lambda root: FileSystemExperimentStore(root, now=clock),
            lambda root: FileSystemDatasetStore(root, now=clock),
        )

    def import_with_roles(self, path: Path, name: str | None = None):
        return self.import_file(path, name=name, changes=ROLES)

    @staticmethod
    def mapping(version, unit="unit_id", group="group", outcome="response"):
        ids = {c.name: c.column_id for c in version.columns}
        return DatasetMapping(
            version.dataset_version_id, ids[unit], (("group", ids[group]),), (ids[outcome],)
        )

    def propose(self, version, name="Reference experiment", **kwargs):
        ids = {c.name: c.column_id for c in version.columns}
        return self.experiments.propose_design(
            self.session,
            version.dataset_version_id,
            ids["unit_id"],
            ids["group"],
            name=name,
            **kwargs,
        )

    def create_reference(self, data_files):
        version = self.import_with_roles(data_files["reference_groups.csv"], "Reference")
        proposal = self.propose(version)
        design = dataclasses.replace(proposal.design, independence_confirmed=True)
        design = dataclasses.replace(
            design, factors=(dataclasses.replace(design.factors[0], reference_level="Control"),)
        )
        info = self.experiments.create_experiment(self.session, design, self.mapping(version))
        return info, version

    def validation(self, experiment_id, version):
        stored = self.experiments.latest_validation(
            self.session, experiment_id, version.dataset_version_id
        )
        assert stored is not None
        return stored.validation


@pytest.fixture
def project(tmp_path):
    p = DesignProject(tmp_path)
    yield p
    if not p.session.closed:
        p.session.close()


def test_reference_design_is_stored_separately_from_measurements(project, data_files):
    info, version = project.create_reference(data_files)
    validation = project.validation(info.experiment_id, version)
    assert validation.status is ValidationStatus.VALID and validation.issues == ()
    assert validation.summary["declared_units"] == 18
    assert validation.summary["declared_units_per_level"]["group"] == {
        "Control": 6,
        "Treatment_A": 6,
        "Treatment_B": 6,
    }

    rows = project.rows
    assert rows("SELECT name, design_type FROM experiments") == [
        ("Reference experiment", "independent_groups")
    ]
    assert rows("SELECT COUNT(*) FROM experimental_units") == [(18,)]
    assert rows(
        "SELECT c.condition_name, COUNT(*) FROM unit_conditions uc "
        "JOIN conditions c ON c.condition_id = uc.condition_id GROUP BY 1 ORDER BY 1"
    ) == [("Control", 6), ("Treatment_A", 6), ("Treatment_B", 6)]
    assert rows(
        "SELECT u.external_unit_label, c.condition_name FROM unit_conditions uc "
        "JOIN experimental_units u ON u.unit_id = uc.unit_id "
        "JOIN conditions c ON c.condition_id = uc.condition_id "
        "WHERE u.external_unit_label IN ('U01', 'U07', 'U18') ORDER BY 1"
    ) == [("U01", "Control"), ("U07", "Treatment_A"), ("U18", "Treatment_B")]
    assert rows("SELECT experiment_id FROM datasets") == [(info.experiment_id,)]
    assert rows(
        "SELECT dc.column_name, mc.design_role, mc.factor_name FROM design_mapping_columns mc "
        "JOIN dataset_columns dc ON dc.column_id = mc.column_id ORDER BY mc.rowid"
    ) == [
        ("unit_id", "experimental_unit", None),
        ("group", "factor", "group"),
        ("response", "outcome", None),
    ]
    assert rows("SELECT status, error_count, warning_count FROM design_validations") == [
        ("valid", 0, 0)
    ]
    events = [r[0] for r in rows("SELECT event_type FROM provenance_events ORDER BY rowid")]
    assert events[-3:] == ["experiment.created", "design.mapped", "design.validated"]
    config = json.loads(rows("SELECT configuration_json FROM experiments")[0][0])
    assert config["independence_confirmed"] is True and config["design_schema_version"] == 2
    assert project.projects.inspect_project(project.root).issues == []


CHILD_REOPEN = """
import json, sys
from pathlib import Path
from pyr_stateplot.bootstrap.services import (
    create_dataset_service, create_experiment_service, create_project_service)
projects, datasets, experiments = (
    create_project_service(), create_dataset_service(), create_experiment_service())
with projects.open_project(Path(sys.argv[1])) as session:
    [info] = experiments.list_experiments(session)
    [mapping] = experiments.mappings(session, info.experiment_id)
    stored = experiments.latest_validation(
        session, info.experiment_id, mapping.mapping.dataset_version_id)
    print(json.dumps({
        "units": [[u.label, [list(a) for a in u.assignments]] for u in info.design.units],
        "levels": list(info.design.factors[0].levels),
        "reference": info.design.factors[0].reference_level,
        "mapping": [mapping.mapping.unit_column_id, list(mapping.mapping.outcome_column_ids)],
        "status": str(stored.validation.status),
    }))
"""


def test_design_and_mapping_survive_reopen_in_a_new_process(tmp_path, data_files):
    project = DesignProject(tmp_path)
    info, version = project.create_reference(data_files)
    mapping = project.mapping(version)
    project.session.close()
    result = subprocess.run(
        [sys.executable, "-c", textwrap.dedent(CHILD_REOPEN), str(project.root)],
        capture_output=True,
        text=True,
        timeout=120,
        env=dict(os.environ, PYTHONPATH=str(SRC)),
        check=False,
    )
    assert result.returncode == 0, result.stderr
    state = json.loads(result.stdout)
    assert state["units"] == [
        [u.label, [list(a) for a in u.assignments]] for u in info.design.units
    ]
    assert len(state["units"]) == 18
    assert state["levels"] == ["Control", "Treatment_A", "Treatment_B"]
    assert state["reference"] == "Control"
    assert state["mapping"] == [mapping.unit_column_id, list(mapping.outcome_column_ids)]
    assert state["status"] == "valid"


VARIANTS = {
    "duplicate_unit_id.csv": (ValidationStatus.INVALID, ["duplicate_unit_rows"], []),
    "unknown_group.csv": (ValidationStatus.INVALID, ["unknown_level", "unknown_unit"], []),
    "missing_unit_id.csv": (
        ValidationStatus.INVALID,
        ["missing_unit_id"],
        ["unequal_group_sizes", "unit_without_data"],
    ),
    "conflicting_group.csv": (ValidationStatus.INVALID, ["assignment_conflict"], []),
    "missing_group.csv": (ValidationStatus.INVALID, ["missing_factor_value"], []),
    "missing_response_blank.csv": (
        ValidationStatus.VALID_WITH_WARNINGS,
        [],
        ["missing_outcome", "unequal_group_sizes"],
    ),
    "unequal_groups.csv": (
        ValidationStatus.VALID_WITH_WARNINGS,
        [],
        ["unequal_group_sizes", "unit_without_data"],
    ),
}


@pytest.mark.parametrize("name", sorted(VARIANTS))
def test_variants_against_the_declared_reference_design(project, data_files, name):
    info, _ = project.create_reference(data_files)
    version = project.import_with_roles(data_files[name], name=name)
    project.experiments.map_dataset(project.session, info.experiment_id, project.mapping(version))
    stored = project.experiments.validate(
        project.session, info.experiment_id, version.dataset_version_id
    )
    status, errors, warnings = VARIANTS[name]
    result = stored.validation
    assert result.status is status
    assert sorted({i.code for i in result.errors}) == errors
    assert sorted({i.code for i in result.warnings}) == warnings
    for issue in result.issues:
        assert issue.message and issue.severity in (Severity.ERROR, Severity.WARNING)
    # The design itself is untouched by a bad dataset.
    assert project.rows("SELECT COUNT(*) FROM experimental_units") == [(18,)]
    reloaded = project.validation(info.experiment_id, version)
    assert reloaded == result


def test_repeated_measures_are_six_units_not_eighteen(project, data_files):
    version = project.import_with_roles(data_files["repeated_measures.csv"], "Repeated")
    proposal = project.propose(version, name="Repeated")
    assert len(proposal.design.units) == 6 and proposal.row_count == 18
    assert "duplicate_unit_rows" in {i.code for i in proposal.issues}
    design = dataclasses.replace(proposal.design, independence_confirmed=True)
    mapping = project.mapping(version, outcome="response")
    info = project.experiments.create_experiment(project.session, design, mapping)
    result = project.validation(info.experiment_id, version)
    assert result.status is ValidationStatus.INVALID
    assert "duplicate_unit_rows" in {i.code for i in result.errors}
    assert result.summary["declared_units"] == 6 and result.summary["data_rows"] == 18
    assert project.rows("SELECT COUNT(*) FROM experimental_units") == [(6,)]


def test_unbalanced_design_is_valid_with_a_warning(project, data_files):
    version = project.import_with_roles(data_files["unequal_groups.csv"], "Unequal")
    design = dataclasses.replace(
        project.propose(version, name="Unequal").design, independence_confirmed=True
    )
    info = project.experiments.create_experiment(project.session, design, project.mapping(version))
    result = project.validation(info.experiment_id, version)
    assert result.status is ValidationStatus.VALID_WITH_WARNINGS
    assert {i.code for i in result.warnings} == {"unbalanced_design", "unequal_group_sizes"}


def test_invalid_designs_and_links_are_refused(project, data_files):
    info, version = project.create_reference(data_files)
    unconfirmed = dataclasses.replace(info.design, name="Unconfirmed", independence_confirmed=False)
    with pytest.raises(InvalidDesignError) as excinfo:
        project.experiments.create_experiment(project.session, unconfirmed)
    assert [i.code for i in excinfo.value.issues] == ["independence_not_confirmed"]
    with pytest.raises(DuplicateExperimentNameError):
        project.experiments.create_experiment(project.session, info.design)
    assert project.rows("SELECT COUNT(*) FROM experiments") == [(1,)]

    # A column of another dataset version cannot be mapped.
    other = project.import_with_roles(data_files["unequal_groups.csv"], "Other")
    wrong = dataclasses.replace(
        project.mapping(version), outcome_column_ids=(project.mapping(other).outcome_column_ids[0],)
    )
    second = dataclasses.replace(info.design, name="Second")
    with pytest.raises(InvalidDesignError) as excinfo:
        project.experiments.create_experiment(project.session, second, wrong)
    assert "inconsistent_link" in {i.code for i in excinfo.value.issues}
    assert project.rows("SELECT COUNT(*) FROM experiments") == [(1,)]
    # Since migration 010 a dataset may serve several designs, but one version is mapped
    # to the same design only once.
    made = project.experiments.create_experiment(project.session, second, project.mapping(version))
    assert project.rows("SELECT COUNT(*) FROM experiments") == [(2,)]
    with pytest.raises(DatasetLinkError, match="already mapped"):
        project.experiments.map_dataset(
            project.session, made.experiment_id, project.mapping(version)
        )


def test_database_enforces_links_and_immutable_validations(project, data_files):
    info, version = project.create_reference(data_files)
    other = project.import_with_roles(data_files["unequal_groups.csv"], "Other")
    project.experiments.create_experiment(
        project.session,
        dataclasses.replace(info.design, name="Second"),
        project.mapping(other),
    )
    conn = connect(project.root / DATABASE_FILE)
    try:
        mapping_id = conn.execute(
            "SELECT mapping_id FROM design_mappings WHERE dataset_version_id = ?",
            (version.dataset_version_id,),
        ).fetchone()[0]
        foreign_column = project.mapping(other).unit_column_id
        with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
            conn.execute(
                "INSERT INTO design_mapping_columns VALUES (?, ?, ?, 'outcome', NULL)",
                (mapping_id, version.dataset_version_id, foreign_column),
            )
        unit = conn.execute(
            "SELECT unit_id FROM experimental_units WHERE experiment_id = ? LIMIT 1",
            (info.experiment_id,),
        ).fetchone()[0]
        other_condition = conn.execute(
            "SELECT condition_id FROM conditions WHERE experiment_id != ? LIMIT 1",
            (info.experiment_id,),
        ).fetchone()[0]
        with pytest.raises(sqlite3.IntegrityError, match="different experiments"):
            conn.execute(
                "INSERT INTO unit_conditions VALUES (?, ?, 'assigned')", (unit, other_condition)
            )
        for sql in (
            "UPDATE design_validations SET status = 'valid'",
            "DELETE FROM design_validations",
        ):
            with pytest.raises(sqlite3.IntegrityError, match="design validation"):
                conn.execute(sql)
    finally:
        conn.close()
