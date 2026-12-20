"""Experimental-design rules without a project: design, mapping, data, proposal."""

from __future__ import annotations

import dataclasses

import pytest

from pyr_stateplot.domain.dataset import ColumnInfo, ColumnRole, DataType
from pyr_stateplot.domain.design_data import validate, validate_data
from pyr_stateplot.domain.design_proposals import propose_design
from pyr_stateplot.domain.experiment import (
    DESIGN_SCHEMA_VERSION,
    DatasetMapping,
    DesignType,
    ExperimentDesign,
    Factor,
    MappedData,
    UnitDeclaration,
    ValidationStatus,
    validate_design,
    validate_mapping,
)
from pyr_stateplot.domain.project import Severity
from tests.fixtures.data_files import reference_rows

LEVELS = ("Control", "Treatment_A", "Treatment_B")


def reference_data() -> tuple[list[str], list[str], list[float]]:
    rows = reference_rows()[1:]
    return [r[0] for r in rows], [r[1] for r in rows], [float(r[2]) for r in rows]


def reference_design(**changes) -> ExperimentDesign:
    units, groups, _ = reference_data()
    design = ExperimentDesign(
        name="Reference experiment",
        design_type=DesignType.INDEPENDENT_GROUPS,
        factors=(Factor("group", LEVELS, "Control"),),
        units=tuple(
            UnitDeclaration(u, (("group", g),)) for u, g in zip(units, groups, strict=True)
        ),
        independence_confirmed=True,
    )
    return dataclasses.replace(design, **changes)


def data(units=None, groups=None, outcome=None) -> MappedData:
    ref_units, ref_groups, ref_outcome = reference_data()
    return MappedData(
        units if units is not None else ref_units,
        {"group": groups if groups is not None else ref_groups},
        {"response": outcome if outcome is not None else ref_outcome},
    )


def codes(issues, severity=None):
    return sorted({i.code for i in issues if severity is None or i.severity is severity})


# ------------------------------------------------------------------ the reference
def test_reference_design_and_data_validate_cleanly():
    design = reference_design()
    assert validate_design(design) == []
    issues, summary = validate_data(design, data())
    assert issues == []
    assert summary["declared_units"] == 18 and summary["data_rows"] == 18
    assert summary["declared_units_per_level"] == {
        "group": {"Control": 6, "Treatment_A": 6, "Treatment_B": 6}
    }
    assert summary["outcomes"]["response"]["units_with_value"] == {
        "Control": 6,
        "Treatment_A": 6,
        "Treatment_B": 6,
    }
    result = validate(design, [], data())
    assert result.status is ValidationStatus.VALID and result.issues == ()


def test_configuration_is_versioned_and_excludes_units():
    config = reference_design().configuration()
    assert config["design_schema_version"] == DESIGN_SCHEMA_VERSION
    assert config["design_type"] == "independent_groups"
    assert config["factors"] == [
        {
            "name": "group",
            "kind": "between_units",
            "levels": list(LEVELS),
            "reference_level": "Control",
        }
    ]
    assert "units" not in config


# --------------------------------------------------------------------- design rules
def replace_unit(design, index, unit):
    units = list(design.units)
    units[index] = unit
    return dataclasses.replace(design, units=tuple(units))


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        (
            lambda d: dataclasses.replace(d, independence_confirmed=False),
            "independence_not_confirmed",
        ),
        (
            lambda d: replace_unit(d, 1, UnitDeclaration("U01", (("group", "Control"),))),
            "duplicate_unit_id",
        ),
        (lambda d: replace_unit(d, 0, UnitDeclaration("U01", ())), "unassigned_unit"),
        (
            lambda d: replace_unit(
                d, 0, UnitDeclaration("U01", (("group", "Control"), ("group", "Treatment_A")))
            ),
            "conflicting_assignment",
        ),
        (
            lambda d: replace_unit(
                d, 0, UnitDeclaration("U01", (("group", "Control"), ("group", "Control")))
            ),
            "duplicate_assignment",
        ),
        (
            lambda d: replace_unit(d, 0, UnitDeclaration("U01", (("group", "Other"),))),
            "unknown_level",
        ),
        (
            lambda d: dataclasses.replace(d, factors=(Factor("group", ("Control",)),)),
            "too_few_levels",
        ),
        (
            lambda d: dataclasses.replace(d, observations_per_unit=3),
            "unsupported_observations_per_unit",
        ),
        (lambda d: dataclasses.replace(d, units=()), "no_units"),
        (
            lambda d: dataclasses.replace(d, factors=(Factor("group", LEVELS, "Missing"),)),
            "unknown_reference_level",
        ),
    ],
)
def test_design_errors(change, expected):
    issues = validate_design(change(reference_design()))
    assert expected in codes(issues, Severity.ERROR)
    assert all(i.message for i in issues)


def test_unbalanced_design_is_a_warning_not_an_error():
    units = tuple(u for u in reference_design().units if u.label not in ("U05", "U06"))
    issues = validate_design(reference_design(units=units))
    assert codes(issues, Severity.ERROR) == []
    assert codes(issues, Severity.WARNING) == ["unbalanced_design"]
    single = tuple(
        u for u in reference_design().units if u.label not in ("U02", "U03", "U04", "U05", "U06")
    )
    assert "single_unit_level" in codes(validate_design(reference_design(units=single)))
    empty = tuple(u for u in reference_design().units if u.assignments[0][1] != "Treatment_B")
    assert "empty_level" in codes(validate_design(reference_design(units=empty)))


# ----------------------------------------------------------------------- data rules
def test_rows_of_one_unit_are_never_counted_as_extra_units():
    units, groups, outcome = reference_data()
    issues, summary = validate_data(
        reference_design(), data(units + [units[0]], groups + [groups[0]], outcome + [12.0])
    )
    assert codes(issues, Severity.ERROR) == ["duplicate_unit_rows"]
    assert summary["units_with_rows"] == 18 and summary["data_rows"] == 19
    issue = issues[0]
    assert issue.units == ("U01",) and issue.rows == (1, 19)
    assert "never counted as extra independent units" in issue.message


def test_unknown_levels_units_ids_and_conflicts():
    units, groups, outcome = reference_data()
    issues, _ = validate_data(
        reference_design(),
        data(units + ["U19"], groups + ["Treatment_Z"], outcome + [14.0]),
    )
    assert codes(issues, Severity.ERROR) == ["unknown_level", "unknown_unit"]
    level = next(i for i in issues if i.code == "unknown_level")
    assert level.level == "Treatment_Z" and level.rows == (19,)

    blank = list(units)
    blank[9] = None
    issues, summary = validate_data(reference_design(), data(blank))
    assert codes(issues, Severity.ERROR) == ["missing_unit_id"]
    # U10 has no row, so Treatment_A has one unit fewer with an outcome value.
    assert codes(issues, Severity.WARNING) == ["unequal_group_sizes", "unit_without_data"]
    assert summary["rows_without_unit_id"] == 1

    conflicting = list(groups)
    conflicting[6] = "Control"  # U07 is assigned Treatment_A
    issues, _ = validate_data(reference_design(), data(groups=conflicting))
    assert codes(issues) == ["assignment_conflict"]
    assert "U07 recorded as 'Control', assigned 'Treatment_A'" in issues[0].message

    missing_group = list(groups)
    missing_group[2] = None
    issues, _ = validate_data(reference_design(), data(groups=missing_group))
    assert codes(issues) == ["missing_factor_value"]


def test_missing_outcomes_and_unequal_groups_are_warnings():
    _, _, outcome = reference_data()
    missing = list(outcome)
    missing[3] = None
    issues, summary = validate_data(reference_design(), data(outcome=missing))
    assert codes(issues, Severity.ERROR) == []
    assert codes(issues, Severity.WARNING) == ["missing_outcome", "unequal_group_sizes"]
    assert summary["outcomes"]["response"]["units_with_value"]["Control"] == 5
    result = validate(reference_design(), [], data(outcome=missing))
    assert result.status is ValidationStatus.VALID_WITH_WARNINGS


# ------------------------------------------------------------------------- mapping
def column(cid, name, data_type=DataType.STRING, role=None, version="v1"):
    return ColumnInfo(cid, 0, name, data_type, role, None, None, None, {})


def test_mapping_rules():
    columns = [
        column("c-unit", "unit_id", role=ColumnRole.EXPERIMENTAL_UNIT_ID),
        column("c-group", "group", role=ColumnRole.GROUP),
        column("c-resp", "response", DataType.INT64, ColumnRole.OUTCOME),
    ]
    owners = {"c-unit": "v1", "c-group": "v1", "c-resp": "v1", "c-other": "v2"}
    good = DatasetMapping("v1", "c-unit", (("group", "c-group"),), ("c-resp",))
    assert validate_mapping(reference_design(), good, columns, owners) == []

    def check(mapping, columns=columns):
        return codes(validate_mapping(reference_design(), mapping, columns, owners))

    assert check(dataclasses.replace(good, outcome_column_ids=("c-group",))) == [
        "column_mapped_twice"
    ]
    assert check(dataclasses.replace(good, outcome_column_ids=("c-other",))) == [
        "inconsistent_link"
    ]
    assert check(dataclasses.replace(good, outcome_column_ids=("c-missing",))) == ["unknown_column"]
    assert check(dataclasses.replace(good, factor_columns=())) == ["missing_factor_mapping"]
    assert check(dataclasses.replace(good, outcome_column_ids=())) == ["no_outcome"]
    numeric_ids = [
        column("c-unit", "unit_id", DataType.INT64),
        columns[1],
        column("c-resp", "response"),
    ]
    assert check(good, numeric_ids) == ["outcome_not_numeric", "unit_ids_not_text"]
    swapped = [column("c-unit", "unit_id", role=ColumnRole.OUTCOME), *columns[1:]]
    assert check(good, swapped) == ["column_role_mismatch"]
    result = validate(
        reference_design(),
        validate_mapping(
            reference_design(), dataclasses.replace(good, factor_columns=()), columns, owners
        ),
        data(),
    )
    assert result.status is ValidationStatus.INVALID and result.summary == {
        "design_type": "independent_groups",
        "declared_units": 18,
        "independent_units": 18,
        "independent_unit_kind": "unit",
    }


# ------------------------------------------------------------------------ proposal
def test_proposal_from_the_reference_columns():
    units, groups, _ = reference_data()
    proposal = propose_design("Reference", units, "group", groups)
    assert not proposal.issues
    assert len(proposal.design.units) == 18 and proposal.row_count == 18
    assert proposal.design.factors[0].levels == LEVELS
    assert proposal.design.level_counts() == {
        "group": {"Control": 6, "Treatment_A": 6, "Treatment_B": 6}
    }
    assert proposal.design.independence_confirmed is False  # the user must confirm


def test_proposal_never_turns_rows_into_units():
    units = [f"U{u:02d}" for u in range(1, 7) for _ in range(3)]
    groups = ["Control" if u <= 3 else "Treatment_A" for u in range(1, 7) for _ in range(3)]
    proposal = propose_design("Repeated", units, "group", groups)
    assert len(proposal.design.units) == 6 and proposal.row_count == 18
    [issue] = [i for i in proposal.issues if i.code == "duplicate_unit_rows"]
    assert "6 units, not 18" in issue.message


def test_proposal_problems():
    units, groups, _ = reference_data()
    conflict = propose_design("x", units + ["U01"], "group", groups + ["Treatment_B"])
    assert {"conflicting_assignment", "duplicate_unit_rows"} <= set(codes(conflict.issues))
    unknown = propose_design(
        "x", units, "group", groups, expected_levels=["Control", "Treatment_A"]
    )
    assert "unknown_level" in codes(unknown.issues, Severity.ERROR)
    missing = propose_design("x", [None, *units[1:]], "group", groups)
    assert "missing_unit_id" in codes(missing.issues, Severity.ERROR)
    extra = propose_design("x", units, "group", groups, expected_levels=[*LEVELS, "Treatment_C"])
    assert codes(extra.issues) == ["empty_level"]  # imbalance is judged on populated levels
    assert not extra.has_errors
