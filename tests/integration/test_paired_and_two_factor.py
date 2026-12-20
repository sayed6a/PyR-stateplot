"""Paired and two-factor designs through the services: create, map, validate, reopen, and
the one-way ANOVA refusal (M4, ADR-019)."""

from __future__ import annotations

import dataclasses
import sqlite3
from pathlib import Path

import pytest

from pyr_stateplot.bootstrap import services
from pyr_stateplot.domain.experiment import (
    DatasetMapping,
    DesignType,
    FactorKind,
    PairingKind,
    ValidationStatus,
)
from tests.fixtures.demo import import_csv
from tests.integration.test_migration_006 import analysis_service


def write(path: Path, header: str, rows: list[str]) -> Path:
    path.write_text("\n".join([header, *rows]) + "\n", encoding="utf-8")
    return path


@pytest.fixture
def project(tmp_path):
    projects = services.create_project_service()
    root = tmp_path / "Designs"
    projects.create_project(root, "Designs")
    return projects, root


def db(root: Path, sql: str) -> list[tuple]:
    conn = sqlite3.connect(root / "project.sqlite")
    try:
        return [tuple(r) for r in conn.execute(sql)]
    finally:
        conn.close()


def test_same_unit_paired_design_round_trip(project, tmp_path):
    projects, root = project
    rows = [f"S{i},{t},{v}" for i in range(1, 6) for t, v in (("before", i), ("after", i + 2))]
    rows.pop()  # S5 lost its 'after' measurement
    source = write(tmp_path / "paired.csv", "unit_id,time,response", rows)
    experiments = services.create_experiment_service()
    with projects.open_project(root) as session:
        version = import_csv(session, source, "Paired")
        ids = {c.name: c.column_id for c in version.columns}
        proposal = experiments.propose_paired_design(
            session,
            version.dataset_version_id,
            ids["unit_id"],
            ids["time"],
            name="Before and after",
            expected_levels=["before", "after"],
            reference_level="before",
        )
        assert [i.code for i in proposal.issues] == ["incomplete_pair"]
        design = dataclasses.replace(proposal.design, independence_confirmed=True)
        mapping = DatasetMapping(
            version.dataset_version_id,
            ids["unit_id"],
            (("time", ids["time"]),),
            (ids["response"],),
        )
        info = experiments.create_experiment(session, design, mapping)
        stored = experiments.latest_validation(
            session, info.experiment_id, version.dataset_version_id
        )
        summary = stored.validation.summary
        assert stored.validation.status is ValidationStatus.VALID_WITH_WARNINGS
        assert (summary["data_rows"], summary["independent_units"]) == (9, 5)
        assert summary["outcomes"]["response"]["complete_pairs"] == 4

        plan = analysis_service().plan_one_way_anova(
            session, info.experiment_id, version.dataset_version_id
        )
        refusal = [i for i in plan.issues if i.code == "design_not_one_way"]
        assert refusal and "paired" in refusal[0].message and plan.data is None

    with projects.open_project(root) as session:
        reopened = experiments.get_experiment(session, info.experiment_id)
    assert reopened.design == design
    assert reopened.design.pairing is PairingKind.SAME_UNIT
    assert reopened.design.factors[0].kind is FactorKind.WITHIN_UNITS
    assert set(db(root, "SELECT assignment_role FROM unit_conditions")) == {("within_unit",)}
    assert len(db(root, "SELECT * FROM unit_conditions")) == 10


HEADER = "unit_id,litter,drug,response"


def test_matched_pairs_keep_their_pair_column_and_labels(project, tmp_path):
    projects, root = project
    rows = []
    for p in range(1, 4):
        rows += [f"A{p},M{p},placebo,{p}", f"B{p},M{p},active,{p + 1}"]
    source = write(tmp_path / "matched.csv", HEADER, rows)
    experiments = services.create_experiment_service()
    with projects.open_project(root) as session:
        version = import_csv(session, source, "Matched")
        ids = {c.name: c.column_id for c in version.columns}
        proposal = experiments.propose_paired_design(
            session,
            version.dataset_version_id,
            ids["unit_id"],
            ids["drug"],
            name="Litter-matched",
            pair_column_id=ids["litter"],
            reference_level="placebo",
        )
        design = dataclasses.replace(proposal.design, independence_confirmed=True)
        mapping = DatasetMapping(
            version.dataset_version_id,
            ids["unit_id"],
            (("drug", ids["drug"]),),
            (ids["response"],),
            ids["litter"],
        )
        info = experiments.create_experiment(session, design, mapping)
        stored = experiments.latest_validation(
            session, info.experiment_id, version.dataset_version_id
        )
        assert stored.validation.status is ValidationStatus.VALID
        assert stored.validation.summary["independent_units"] == 3
        assert stored.validation.summary["independent_unit_kind"] == "pair"

    with projects.open_project(root) as session:
        reopened = experiments.get_experiment(session, info.experiment_id)
        (mapping_info,) = experiments.mappings(session, info.experiment_id)
        # A re-entered copy of the data puts B2 in litter M3: the pairs disagree with the design.
        rows[3] = "B2,M3,active,3"
        copy = import_csv(session, write(tmp_path / "copy.csv", HEADER, rows), "Copy")
        ids = {c.name: c.column_id for c in copy.columns}
        experiments.map_dataset(
            session,
            info.experiment_id,
            DatasetMapping(
                copy.dataset_version_id,
                ids["unit_id"],
                (("drug", ids["drug"]),),
                (ids["response"],),
                ids["litter"],
            ),
        )
        checked = experiments.validate(session, info.experiment_id, copy.dataset_version_id)
    assert reopened.design == design
    assert {u.pair for u in reopened.design.units} == {"M1", "M2", "M3"}
    assert mapping_info.mapping == mapping
    assert ("pair",) in db(root, "SELECT design_role FROM design_mapping_columns")
    assert checked.validation.status is ValidationStatus.INVALID
    conflict = next(i for i in checked.validation.issues if i.code == "pair_conflict")
    assert conflict.units == ("B2",) and "declared in 'M2'" in conflict.message


def test_two_factor_design_is_refused_by_one_way_anova(project, tmp_path):
    projects, root = project
    cells = [("none", "none"), ("none", "yes"), ("yes", "none"), ("yes", "yes")]
    rows = [f"U{i},{d},{li},{i}" for i, (d, li) in enumerate(cells * 2)]
    source = write(tmp_path / "crossed.csv", "unit_id,drug,light,response", rows)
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
        design = dataclasses.replace(proposal.design, independence_confirmed=True)
        mapping = DatasetMapping(
            version.dataset_version_id,
            ids["unit_id"],
            (("drug", ids["drug"]), ("light", ids["light"])),
            (ids["response"],),
        )
        info = experiments.create_experiment(session, design, mapping)
        assert info.design.design_type is DesignType.TWO_FACTOR
        plan = analysis_service().plan_one_way_anova(
            session, info.experiment_id, version.dataset_version_id
        )
        refusal = [i for i in plan.issues if i.code == "design_not_one_way"]
        assert refusal and "two factors" in refusal[0].message and plan.data is None
        reopened = experiments.get_experiment(session, info.experiment_id)
    assert reopened.design == design
    assert reopened.design.cell_counts() == {
        "none": {"none": 2, "yes": 2},
        "yes": {"none": 2, "yes": 2},
    }
