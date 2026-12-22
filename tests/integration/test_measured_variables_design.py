"""Measured-variables designs through the services: propose, create, map, validate, reopen
(M5 slice 4, ADR-023)."""

from __future__ import annotations

import dataclasses
from pathlib import Path

import pytest

from pyr_stateplot.bootstrap import services
from pyr_stateplot.domain.errors import InvalidDesignError
from pyr_stateplot.domain.experiment import DatasetMapping, DesignType, ValidationStatus
from tests.fixtures.demo import import_csv


def write(path: Path, header: str, rows: list[str]) -> Path:
    path.write_text("\n".join([header, *rows]) + "\n", encoding="utf-8")
    return path


@pytest.fixture
def project(tmp_path):
    projects = services.create_project_service()
    root = tmp_path / "Measured"
    projects.create_project(root, "Measured")
    return projects, root


def measured(session, source: Path, variables=("x", "y", "z"), *, confirm=True):
    """A measured-variables experiment over ``source``; returns (experiment, version, ids)."""
    experiments = services.create_experiment_service()
    version = import_csv(session, source, source.stem)
    ids = {c.name: c.column_id for c in version.columns}
    proposal = experiments.propose_measured_variables_design(
        session, version.dataset_version_id, ids["unit_id"], name="Plots", unit_type="plot"
    )
    design = dataclasses.replace(proposal.design, independence_confirmed=confirm)
    mapping = DatasetMapping(
        version.dataset_version_id, ids["unit_id"], (), tuple(ids[v] for v in variables)
    )
    info = experiments.create_experiment(session, design, mapping)
    return info, version, ids, proposal


def test_round_trip_and_validation(project, tmp_path):
    projects, root = project
    rows = [f"P{i},{i},{2 * i + (i % 3)},{10 - i}" for i in range(1, 9)]
    rows[2] = "P3,3,,7"  # y missing for one plot
    source = write(tmp_path / "plots.csv", "unit_id,x,y,z", rows)
    experiments = services.create_experiment_service()
    with projects.open_project(root) as session:
        info, version, _, proposal = measured(session, source)
        assert proposal.design.design_type is DesignType.MEASURED_VARIABLES
        assert proposal.design.factors == () and len(proposal.design.units) == 8
        assert not proposal.has_errors
        stored = experiments.latest_validation(
            session, info.experiment_id, version.dataset_version_id
        )
        validation = stored.validation
        assert validation.status is ValidationStatus.VALID_WITH_WARNINGS
        assert validation.codes() == ["missing_outcome"]
        summary = validation.summary
        assert summary["independent_units"] == 8 and summary["data_rows"] == 8
        assert summary["variables"]["y"] == {"units_with_value": 7, "units_missing_value": 1}
        assert summary["variables"]["x"]["units_missing_value"] == 0
        assert summary["units_with_every_value"] == 7
    with projects.open_project(root) as session:
        again = experiments.get_experiment(session, info.experiment_id)
        assert again.design.design_type is DesignType.MEASURED_VARIABLES
        assert again.design == info.design


def test_repeated_rows_are_never_extra_units(project, tmp_path):
    projects, root = project
    rows = [f"P{i},{i},{i + 1}" for i in range(1, 6)] + ["P2,2.5,3.5"]
    source = write(tmp_path / "repeated.csv", "unit_id,x,y", rows)
    experiments = services.create_experiment_service()
    with projects.open_project(root) as session:
        version = import_csv(session, source, "Repeated")
        ids = {c.name: c.column_id for c in version.columns}
        proposal = experiments.propose_measured_variables_design(
            session, version.dataset_version_id, ids["unit_id"], name="Repeated"
        )
        assert len(proposal.design.units) == 5
        assert "duplicate_unit_rows" in [i.code for i in proposal.issues]
        assert "5 unit(s) in 6 rows" in proposal.issues[0].message
        design = dataclasses.replace(proposal.design, independence_confirmed=True)
        mapping = DatasetMapping(
            version.dataset_version_id, ids["unit_id"], (), (ids["x"], ids["y"])
        )
        info = experiments.create_experiment(session, design, mapping)
        validation = experiments.latest_validation(
            session, info.experiment_id, version.dataset_version_id
        ).validation
        assert validation.status is ValidationStatus.INVALID
        assert "duplicate_unit_rows" in validation.codes()
        assert validation.summary["independent_units"] == 5


def test_mapping_needs_numeric_variables_and_independence(project, tmp_path):
    projects, root = project
    rows = [f"P{i},{i},{i * i},site{i % 2}" for i in range(1, 6)]
    source = write(tmp_path / "mixed.csv", "unit_id,x,y,site", rows)
    experiments = services.create_experiment_service()
    with projects.open_project(root) as session:
        version = import_csv(session, source, "Mixed")
        ids = {c.name: c.column_id for c in version.columns}
        proposal = experiments.propose_measured_variables_design(
            session, version.dataset_version_id, ids["unit_id"], name="Mixed"
        )
        unconfirmed = proposal.design
        with pytest.raises(InvalidDesignError, match="independen"):
            experiments.create_experiment(session, unconfirmed)
        design = dataclasses.replace(unconfirmed, independence_confirmed=True)
        none = DatasetMapping(version.dataset_version_id, ids["unit_id"], (), ())
        with pytest.raises(InvalidDesignError, match="No outcome column"):
            experiments.create_experiment(session, design, none)
        text = DatasetMapping(
            version.dataset_version_id, ids["unit_id"], (), (ids["x"], ids["site"])
        )
        with pytest.raises(InvalidDesignError, match="'site' is stored as"):
            experiments.create_experiment(session, design, text)
        with_factor = DatasetMapping(
            version.dataset_version_id,
            ids["unit_id"],
            (("site", ids["site"]),),
            (ids["x"], ids["y"]),
        )
        with pytest.raises(InvalidDesignError, match="not in the design"):
            experiments.create_experiment(session, design, with_factor)
        # one variable is enough for a description (ADR-029)
        one = DatasetMapping(version.dataset_version_id, ids["unit_id"], (), (ids["x"],))
        experiments.create_experiment(session, design, one)
