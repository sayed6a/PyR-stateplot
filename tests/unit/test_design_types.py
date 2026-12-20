"""Paired and two-factor designs (M4, ADR-019): structure, mapping, data, proposals.

The pseudoreplication rule under test everywhere: rows are never counted as independent
units. A paired design's independent units are its units (same unit) or its pairs
(matched units); extra rows of a unit are measurements of that unit.
"""

from __future__ import annotations

import dataclasses

from pyr_stateplot.domain.dataset import ColumnInfo, ColumnRole, DataType
from pyr_stateplot.domain.design_data import validate, validate_data
from pyr_stateplot.domain.design_proposals import (
    propose_design,
    propose_paired_design,
    propose_two_factor_design,
)
from pyr_stateplot.domain.experiment import (
    DatasetMapping,
    DesignType,
    ExperimentDesign,
    Factor,
    FactorKind,
    MappedData,
    PairingKind,
    UnitDeclaration,
    ValidationStatus,
    validate_design,
    validate_mapping,
)
from pyr_stateplot.domain.project import Severity

TIMES = ("before", "after")


def codes(issues, severity=None):
    return sorted(i.code for i in issues if severity is None or i.severity is severity)


def same_unit(n=4, **changes) -> ExperimentDesign:
    design = ExperimentDesign(
        name="Paired",
        design_type=DesignType.PAIRED,
        factors=(Factor("time", TIMES, "before", FactorKind.WITHIN_UNITS),),
        units=tuple(
            UnitDeclaration(f"S{i}", (("time", "before"), ("time", "after")))
            for i in range(1, n + 1)
        ),
        independence_confirmed=True,
        pairing=PairingKind.SAME_UNIT,
    )
    return dataclasses.replace(design, **changes)


def matched(pairs=3, **changes) -> ExperimentDesign:
    units = []
    for p in range(1, pairs + 1):
        units.append(UnitDeclaration(f"A{p}", (("drug", "placebo"),), f"P{p}"))
        units.append(UnitDeclaration(f"B{p}", (("drug", "active"),), f"P{p}"))
    design = ExperimentDesign(
        name="Matched",
        design_type=DesignType.PAIRED,
        factors=(Factor("drug", ("placebo", "active"), "placebo"),),
        units=tuple(units),
        independence_confirmed=True,
        pairing=PairingKind.MATCHED_UNITS,
    )
    return dataclasses.replace(design, **changes)


CELLS = [("none", "none"), ("none", "yes"), ("yes", "none"), ("yes", "yes")]


def crossed(per_cell=2, **changes) -> ExperimentDesign:
    units = [
        UnitDeclaration(f"U{c}{k}", (("drug", d), ("light", li)))
        for c, (d, li) in enumerate(CELLS)
        for k in range(per_cell)
    ]
    design = ExperimentDesign(
        name="Crossed",
        design_type=DesignType.TWO_FACTOR,
        # the same level names under both factors are allowed (schema 8)
        factors=(Factor("drug", ("none", "yes")), Factor("light", ("none", "yes"))),
        units=tuple(units),
        independence_confirmed=True,
    )
    return dataclasses.replace(design, **changes)


# ------------------------------------------------------------- design structure
def test_valid_designs_of_each_type():
    assert validate_design(same_unit()) == []
    assert validate_design(matched()) == []
    assert validate_design(crossed()) == []


def test_independent_units_count_units_or_pairs_never_rows():
    assert (same_unit(5).independent_units, same_unit().independent_unit_kind) == (5, "unit")
    assert (matched(4).independent_units, matched().independent_unit_kind) == (4, "pair")
    assert crossed(3).independent_units == 12


def test_paired_structure_rules():
    assert codes(validate_design(same_unit(pairing=None))) == [
        "invalid_factor_kind",
        "pairing_not_declared",
    ]
    three = (Factor("time", (*TIMES, "later"), None, FactorKind.WITHIN_UNITS),)
    assert "paired_levels" in codes(validate_design(same_unit(factors=three)))
    between = (Factor("time", TIMES),)
    assert codes(validate_design(same_unit(factors=between))) == [
        "conflicting_assignment",
        "invalid_factor_kind",
    ]
    once = same_unit(units=(UnitDeclaration("S1", (("time", "before"),)),) + same_unit().units[1:])
    assert codes(validate_design(once)) == ["incomplete_within_assignment"]
    with_pair = same_unit(units=(dataclasses.replace(same_unit().units[0], pair="P1"),))
    assert "unexpected_pair" in codes(validate_design(with_pair))
    unconfirmed = validate_design(same_unit(independence_confirmed=False))
    assert codes(unconfirmed) == ["independence_not_confirmed"]
    assert "pairs are never assumed" in unconfirmed[0].message


def test_matched_pair_rules():
    units = list(matched().units)
    assert codes(validate_design(matched(units=tuple(units[:-1])))) == ["pair_size"]
    units[1] = dataclasses.replace(units[1], assignments=(("drug", "placebo"),))
    assert codes(validate_design(matched(units=tuple(units)))) == ["pair_level_repeated"]
    no_pair = [dataclasses.replace(matched().units[0], pair=None), *matched().units[1:]]
    assert codes(validate_design(matched(units=tuple(no_pair)))) == ["missing_pair", "pair_size"]
    assert codes(validate_design(matched(1)), Severity.WARNING) == ["single_pair"]


def test_two_factor_rules():
    assert codes(validate_design(crossed(pairing=PairingKind.SAME_UNIT))) == [
        "invalid_factor_kind",
        "invalid_factor_kind",
        "unexpected_pairing",
    ]
    missing_cell = crossed(units=tuple(u for u in crossed().units if not u.label.startswith("U3")))
    assert codes(validate_design(missing_cell)) == ["not_crossed"]
    one = crossed(units=crossed().units[1:])
    assert codes(validate_design(one), Severity.WARNING) == ["single_unit_cell", "unbalanced_cells"]
    assert codes(validate_design(crossed(factors=crossed().factors[:1]))) == [
        "unknown_level",
        "unsupported_factor_count",
    ]
    assert crossed().cell_counts() == {"none": {"none": 2, "yes": 2}, "yes": {"none": 2, "yes": 2}}


# ------------------------------------------------------------------- mapping
def column(cid, name, dtype=DataType.STRING, role=None):
    return ColumnInfo(cid, 0, name, dtype, role, None, None, None, {})


def test_pair_column_is_required_for_matched_pairs_only():
    columns = [
        column("c-unit", "unit", role=ColumnRole.EXPERIMENTAL_UNIT_ID),
        column("c-pair", "pair"),
        column("c-drug", "drug"),
        column("c-y", "y", DataType.FLOAT64),
    ]
    owners = {c.column_id: "v1" for c in columns}
    good = DatasetMapping("v1", "c-unit", (("drug", "c-drug"),), ("c-y",), "c-pair")
    assert validate_mapping(matched(), good, columns, owners) == []
    no_pair = dataclasses.replace(good, pair_column_id=None)
    assert codes(validate_mapping(matched(), no_pair, columns, owners)) == ["missing_pair_mapping"]
    paired = DatasetMapping("v1", "c-unit", (("time", "c-drug"),), ("c-y",), "c-pair")
    assert codes(validate_mapping(same_unit(), paired, columns, owners)) == [
        "unexpected_pair_column"
    ]


# ---------------------------------------------------------------------- data
def long_rows(units, values):
    """Long format: one row per unit and time."""
    rows = [(u, t) for u in units for t in TIMES]
    return MappedData(
        unit_values=[u for u, _ in rows],
        factor_values={"time": [t for _, t in rows]},
        outcome_values={"y": list(values)},
    )


def test_same_unit_pairs_count_units_not_rows():
    data = long_rows(["S1", "S2", "S3", "S4"], [1.0, 2.0, 1.5, 2.5, 1.2, 2.2, 1.1, 2.4])
    result = validate(same_unit(), [], data)
    assert result.status is ValidationStatus.VALID
    assert result.summary["data_rows"] == 8
    assert result.summary["independent_units"] == 4
    assert result.summary["rows_per_level"] == {"before": 4, "after": 4}
    assert result.summary["outcomes"]["y"] == {
        "complete_pairs": 4,
        "incomplete_pairs": 0,
        "units_missing_value": 0,
    }


def test_same_unit_pair_problems():
    data = long_rows(["S1", "S2", "S3", "S4"], [1.0, 2.0, 1.5, None, None, None, 1.1, 2.4])
    # S4's 'after' row is lost; S1 has a second 'before' row
    data = MappedData(
        unit_values=[*data.unit_values[:7], "S1"],
        factor_values={"time": [*data.factor_values["time"][:7], "before"]},
        outcome_values={"y": [*data.outcome_values["y"][:7], 0.9]},
    )
    issues, summary = validate_data(same_unit(), data)
    assert codes(issues, Severity.ERROR) == ["duplicate_measurement"]
    assert codes(issues, Severity.WARNING) == [
        "incomplete_pair",
        "incomplete_pair",
        "missing_outcome",
    ]
    rows_warning, value_warning = [i for i in issues if i.code == "incomplete_pair"]
    assert (rows_warning.units, rows_warning.column) == (("S4",), None)  # lost a row
    assert (value_warning.units, value_warning.column) == (("S2",), "y")  # lost a value
    duplicate = next(i for i in issues if i.code == "duplicate_measurement")
    assert duplicate.units == ("S1",) and "never counted as extra pairs" in duplicate.message
    assert summary["units_with_one_condition"] == 1
    # S1 complete (its extra row is the error above); S2 lost a value and S4 a row; S3 has
    # no value at all
    assert summary["outcomes"]["y"] == {
        "complete_pairs": 1,
        "incomplete_pairs": 2,
        "units_missing_value": 1,
    }


def test_matched_pairs_count_pairs():
    design = matched(3)
    labels = [u.label for u in design.units]
    data = MappedData(
        unit_values=labels,
        factor_values={"drug": ["placebo", "active"] * 3},
        outcome_values={"y": [1.0, 2.0, 1.1, None, 1.3, 2.3]},
        pair_values=["P1", "P1", "P2", "P2", "P3", "P3"],
    )
    result = validate(design, [], data)
    assert result.summary["independent_units"] == 3
    assert result.summary["independent_unit_kind"] == "pair"
    assert result.summary["outcomes"]["y"] == {
        "complete_pairs": 2,
        "incomplete_pairs": 1,
        "pairs_missing_value": 0,
    }
    assert codes(result.issues) == ["incomplete_pair"]

    unread = dataclasses.replace(data, pair_values=None)
    assert codes(validate_data(design, unread)[0], Severity.ERROR) == ["pair_values_not_read"]
    wrong = dataclasses.replace(data, pair_values=["P1", "P1", "P3", None, "P3", "P3"])
    assert codes(validate_data(design, wrong)[0], Severity.ERROR) == [
        "missing_pair_value",
        "pair_conflict",
    ]
    twice = dataclasses.replace(
        data,
        unit_values=[*labels, "A1"],
        factor_values={"drug": ["placebo", "active"] * 3 + ["placebo"]},
        outcome_values={"y": [1.0, 2.0, 1.1, 2.1, 1.3, 2.3, 0.8]},
        pair_values=[*data.pair_values, "P1"],
    )
    assert codes(validate_data(design, twice)[0], Severity.ERROR) == ["duplicate_unit_rows"]


def test_two_factor_data_checks():
    design = crossed()
    labels = [u.label for u in design.units]
    levels = [dict(u.assignments) for u in design.units]
    data = MappedData(
        unit_values=labels,
        factor_values={
            "drug": [lv["drug"] for lv in levels],
            "light": [lv["light"] for lv in levels],
        },
        outcome_values={"y": [float(i) for i in range(8)]},
    )
    result = validate(design, [], data)
    assert result.status is ValidationStatus.VALID
    assert result.summary["independent_units"] == 8
    assert result.summary["declared_units_per_cell"]["yes"]["yes"] == 2

    lost = dataclasses.replace(data, outcome_values={"y": [*range(6), None, None]})
    assert codes(validate_data(design, lost)[0]) == [
        "cell_without_data",
        "missing_outcome",
        "unequal_cell_sizes",
    ]
    swapped = dataclasses.replace(
        data,
        factor_values={**data.factor_values, "light": ["yes", *data.factor_values["light"][1:]]},
    )
    assert codes(validate_data(design, swapped)[0]) == ["assignment_conflict"]
    repeated = dataclasses.replace(
        data,
        unit_values=[*labels, labels[0]],
        factor_values={k: [*v, v[0]] for k, v in data.factor_values.items()},
        outcome_values={"y": [*data.outcome_values["y"], 9.0]},
    )
    issues, summary = validate_data(design, repeated)
    assert codes(issues) == ["duplicate_unit_rows"]
    assert (summary["data_rows"], summary["independent_units"]) == (9, 8)


# ------------------------------------------------------------------ proposals
def test_paired_proposal_from_long_data():
    units = ["S1", "S1", "S2", "S2", "S3", "S3", "S4"]
    times = ["before", "after"] * 3 + ["before"]
    proposal = propose_paired_design("P", units, "time", times, expected_levels=["before", "after"])
    assert proposal.design.pairing is PairingKind.SAME_UNIT
    assert proposal.design.factors[0].kind is FactorKind.WITHIN_UNITS
    assert len(proposal.design.units) == 4 and proposal.row_count == 7
    assert codes(proposal.issues) == ["incomplete_pair"]
    again = propose_paired_design("P", [*units, "S1"], "time", [*times, "after"])
    assert codes(again.issues, Severity.ERROR) == ["duplicate_measurement"]
    assert len(again.design.units) == 4


def test_matched_proposal_and_pair_conflicts():
    proposal = propose_paired_design(
        "M",
        ["A1", "B1", "A2", "B2"],
        "drug",
        ["placebo", "active"] * 2,
        pair_values=["P1", "P1", "P2", "P2"],
        reference_level="placebo",
    )
    assert proposal.design.pairing is PairingKind.MATCHED_UNITS
    assert proposal.design.independent_units == 2
    assert [u.pair for u in proposal.design.units] == ["P1", "P1", "P2", "P2"]
    assert proposal.issues == ()  # independence is left for the user to confirm
    assert not proposal.design.independence_confirmed
    conflict = propose_paired_design(
        "M",
        ["A1", "B1", "A1"],
        "drug",
        ["placebo", "active", "placebo"],
        pair_values=["P1", "P1", "P2"],
    )
    assert "pair_conflict" in codes(conflict.issues)
    assert "duplicate_unit_rows" in codes(conflict.issues)


def test_two_factor_proposal():
    proposal = propose_two_factor_design(
        "C",
        [f"U{i}" for i in range(8)],
        [("drug", [d for d, _ in CELLS] * 2), ("light", [li for _, li in CELLS] * 2)],
    )
    assert proposal.design.design_type is DesignType.TWO_FACTOR
    assert [f.levels for f in proposal.design.factors] == [("none", "yes"), ("none", "yes")]
    assert proposal.issues == ()
    gap = propose_two_factor_design("C", ["U1", "U2", "U3"], [("a", "xxy"), ("b", "pqp")])
    assert "not_crossed" in codes(gap.issues)


def test_independent_proposal_hints_at_a_paired_design():
    proposal = propose_design("I", ["S1", "S1", "S2", "S2"], "time", ["before", "after"] * 2)
    conflict = next(i for i in proposal.issues if i.code == "conflicting_assignment")
    assert "choose a paired design" in conflict.user_action
    # a unit that lost its second measurement does not hide the pattern
    lost = propose_design("I", ["S1", "S1", "S2", "S2", "S3"], "time", ["b", "a", "b", "a", "b"])
    conflict = next(i for i in lost.issues if i.code == "conflicting_assignment")
    assert "choose a paired design" in conflict.user_action
    three = propose_design("I", ["S1", "S1", "S1", "S2"], "g", ["a", "b", "c", "a"])
    conflict = next(i for i in three.issues if i.code == "conflicting_assignment")
    assert conflict.user_action == "Correct the data: a unit receives exactly one level."
