"""The repeated-measures design: units measured at several times (M11 slice 1, ADR-030)."""

from __future__ import annotations

import dataclasses

import pytest

from pyr_stateplot.bootstrap import services
from pyr_stateplot.domain.analysis import AnalysisMethod
from pyr_stateplot.domain.design_data import validate_data
from pyr_stateplot.domain.experiment import (
    DatasetMapping,
    DesignType,
    ExperimentDesign,
    Factor,
    FactorKind,
    MappedData,
    UnitDeclaration,
    ValidationStatus,
    validate_design,
)
from tests.fixtures.demo import import_csv
from tests.integration.test_measured_variables_design import write
from tests.integration.test_migration_006 import analysis_service as stub_service

DAYS = (0, 2, 4, 10)  # written out of order below; ordered by value in the design


def growth_rows(*, drop=(), extra=(), diet_of=None):
    """Three chicks per diet weighed on four days, as one row per chick and day."""
    rows = []
    for chick in range(1, 7):
        diet = (diet_of or {}).get(chick, "A" if chick <= 3 else "B")
        for day in (10, 0, 4, 2):
            if (chick, day) in drop:
                continue
            rows.append(f"C{chick},{day},{diet},{40 + chick + day * (3 if diet == 'A' else 4)}")
    rows += list(extra)
    return rows


@pytest.fixture
def opened(tmp_path):
    projects = services.create_project_service()
    projects.create_project(tmp_path / "Growth", "Growth")
    with projects.open_project(tmp_path / "Growth") as session:
        yield session, tmp_path, projects


def growth(session, tmp_path, rows, name="growth"):
    source = write(tmp_path / f"{name}.csv", "chick,day,diet,weight", rows)
    version = import_csv(session, source, name)
    return version, {c.name: c.column_id for c in version.columns}


def propose(session, version, ids, *, treatment=True):
    experiments = services.create_experiment_service()
    return experiments.propose_repeated_measures_design(
        session, version.dataset_version_id, ids["chick"], ids["day"],
        name="Chicks", treatment_column_id=ids["diet"] if treatment else None,
        reference_level="A", unit_type="chick",
    )  # fmt: skip


def create(session, version, ids, proposal, *, treatment=True):
    experiments = services.create_experiment_service()
    design = dataclasses.replace(proposal.design, independence_confirmed=True)
    factors = (("day", ids["day"]),) + ((("diet", ids["diet"]),) if treatment else ())
    mapping = DatasetMapping(version.dataset_version_id, ids["chick"], factors, (ids["weight"],))
    info = experiments.create_experiment(session, design, mapping)
    stored = experiments.latest_validation(session, info.experiment_id, version.dataset_version_id)
    return info, stored.validation


def test_units_times_and_treatments_come_from_their_columns(opened):
    session, tmp_path, projects = opened
    version, ids = growth(session, tmp_path, growth_rows(drop={(5, 4)}))
    proposal = propose(session, version, ids)
    design = proposal.design
    assert design.design_type is DesignType.REPEATED_MEASURES
    day, diet = design.factors
    assert (day.name, day.levels, day.kind) == (
        "day",
        ("0", "2", "4", "10"),
        FactorKind.WITHIN_UNITS,
    )
    assert (diet.levels, diet.kind, diet.reference_level) == (
        ("A", "B"),
        FactorKind.BETWEEN_UNITS,
        "A",
    )
    assert len(design.units) == 6 and proposal.row_count == 23  # six chicks, not 23 rows
    assert not proposal.has_errors
    info, validation = create(session, version, ids, proposal)
    assert validation.status is ValidationStatus.VALID_WITH_WARNINGS
    assert validation.codes() == ["missing_time_points"]
    (gap,) = validation.issues
    assert gap.units == ("C5",) and "(C5: 4)" in gap.message
    assert "nothing is filled in" in gap.message
    summary = validation.summary
    assert summary["independent_units"] == 6 and summary["data_rows"] == 23
    assert summary["levels"] == ["0", "2", "4", "10"]
    assert summary["rows_per_level"] == {"0": 6, "2": 6, "4": 5, "10": 6}
    assert summary["units_with_missing_time_points"] == 1
    assert summary["declared_units_per_level"] == {"diet": {"A": 3, "B": 3}}
    assert summary["outcomes"]["weight"] == {
        "units_with_every_time": 5,
        "units_with_some_times": 1,
        "units_missing_value": 0,
        "rows_with_missing_value": 0,
    }
    root = session.root
    session.close()
    with projects.open_project(root) as again:
        stored = services.create_experiment_service().get_experiment(again, info.experiment_id)
        assert stored.design == info.design  # factor kinds and time order kept


def test_two_rows_at_one_time_are_an_error_never_extra_units(opened):
    session, tmp_path, _ = opened
    rows = growth_rows(extra=["C2,4,A,60"])
    version, ids = growth(session, tmp_path, rows)
    proposal = propose(session, version, ids)
    assert [i.code for i in proposal.issues if i.severity.value == "error"] == [
        "duplicate_measurement"
    ]
    assert len(proposal.design.units) == 6
    design = dataclasses.replace(proposal.design, independence_confirmed=True)
    unit_values = [r.split(",")[0] for r in rows]
    data = MappedData(
        unit_values,
        {"day": [r.split(",")[1] for r in rows], "diet": [r.split(",")[2] for r in rows]},
        {"weight": [float(r.split(",")[3]) for r in rows]},
    )
    issues, summary = validate_data(design, data)
    (duplicate,) = [i for i in issues if i.code == "duplicate_measurement"]
    assert duplicate.units == ("C2",) and "never counted as extra units" in duplicate.message
    assert summary["independent_units"] == 6


def test_a_unit_with_two_treatments_is_refused(opened):
    session, tmp_path, _ = opened
    rows = growth_rows()
    rows[1] = rows[1].replace(",A,", ",B,")  # chick C1 on day 0 recorded with diet B
    version, ids = growth(session, tmp_path, rows)
    proposal = propose(session, version, ids)
    assert "conflicting_assignment" in [i.code for i in proposal.issues]
    assert proposal.has_errors


def test_a_time_course_without_a_treatment(opened):
    session, tmp_path, _ = opened
    version, ids = growth(session, tmp_path, growth_rows())
    proposal = propose(session, version, ids, treatment=False)
    assert len(proposal.design.factors) == 1 and not proposal.has_errors
    _, validation = create(session, version, ids, proposal, treatment=False)
    assert validation.status is ValidationStatus.VALID, validation.codes()


def test_the_structure_of_the_design_is_checked():
    units = (UnitDeclaration("u1", (("t", "1"), ("t", "2"))),)
    base = ExperimentDesign(
        "RM", DesignType.REPEATED_MEASURES,
        (Factor("t", ("1", "2"), kind=FactorKind.WITHIN_UNITS),), units,
        independence_confirmed=True,
    )  # fmt: skip
    assert [i.code for i in validate_design(base)] == ["single_unit"]
    swapped = dataclasses.replace(base, factors=(Factor("t", ("1", "2")),))
    assert "invalid_factor_kind" in [i.code for i in validate_design(swapped)]
    three = dataclasses.replace(
        base, factors=(*base.factors, Factor("a", ("x", "y")), Factor("b", ("x", "y")))
    )
    assert "unsupported_factor_count" in [i.code for i in validate_design(three)]
    unconfirmed = dataclasses.replace(base, independence_confirmed=False)
    assert "independence_not_confirmed" in [i.code for i in validate_design(unconfirmed)]


def test_the_release_1_analyses_refuse_the_design_and_say_why(opened):
    session, tmp_path, _ = opened
    version, ids = growth(session, tmp_path, growth_rows())
    info, _ = create(session, version, ids, propose(session, version, ids))
    analyses = stub_service()
    experiment, vid = info.experiment_id, version.dataset_version_id
    plans = {
        "one-way": analyses.plan_one_way_anova(session, experiment, vid),
        "welch": analyses.plan_comparison(session, experiment, vid, method=AnalysisMethod.WELCH_T),
        "paired": analyses.plan_comparison(
            session, experiment, vid, method=AnalysisMethod.PAIRED_T
        ),
        "two-way": analyses.plan_two_way_anova(session, experiment, vid),
        "kruskal": analyses.plan_kruskal_wallis(session, experiment, vid),
        "regression": analyses.plan_linear_regression(
            session, experiment, vid, ids["weight"], [ids["day"]]
        ),
    }
    for name, plan in plans.items():
        assert not plan.ready, name
        codes = [i.code for i in plan.issues]
        assert codes, name
        if name not in ("regression",):
            text = " ".join(i.message + (i.user_action or "") for i in plan.issues)
            assert "summary measure" in text, (name, codes)
    assert "design_repeated_measures" in [i.code for i in plans["welch"].issues]
    assert "pseudoreplication" in plans["one-way"].issues[-1].message


def test_the_guided_rules_count_units_once_at_each_time(opened):
    session, tmp_path, _ = opened
    version, ids = growth(session, tmp_path, growth_rows(drop={(2, 4)}))
    info, _ = create(session, version, ids, propose(session, version, ids))
    facts = stub_service().design_facts(session, info.experiment_id, version.dataset_version_id)
    assert facts.design_type is DesignType.REPEATED_MEASURES
    assert facts.independent_units == 6 and facts.variables == 1 and facts.problems == ()
    assert [(c.label, c.with_value, c.missing) for c in facts.counts] == [
        ("A × 0", 3, 0), ("A × 2", 3, 0), ("A × 4", 2, 1), ("A × 10", 3, 0),
        ("B × 0", 3, 0), ("B × 2", 3, 0), ("B × 4", 3, 0), ("B × 10", 3, 0),
    ]  # fmt: skip
