"""Designs proposed from a dataset's identifier and factor columns, for the user to review.

Units always come from the distinct values of the column chosen as the unit identifier,
never from the row count. Levels come from the factor columns (or from levels the user
expects). Independence is left unconfirmed for the user to decide (ADR-008, ADR-019).

Standard library only.
"""

from __future__ import annotations

from collections.abc import Sequence

from pyr_stateplot.domain.experiment import (
    EXAMPLES,
    PAIR_LEVELS,
    DesignIssue,
    DesignProposal,
    DesignType,
    ExperimentDesign,
    Factor,
    FactorKind,
    PairingKind,
    UnitDeclaration,
    error,
    example_rows,
    shown,
    text_value,
    validate_design,
    warning,
)

# Design checks the user settles in the dialog, or that the proposal already reported.
_SETTLED = {"independence_not_confirmed", "unknown_level", "conflicting_assignment"}


def _units(unit_values: Sequence[object]) -> tuple[dict[str, list[int]], list[int]]:
    rows_by_unit: dict[str, list[int]] = {}
    missing_ids: list[int] = []
    for row, value in enumerate(unit_values):
        label = text_value(value)
        if label is None:
            missing_ids.append(row)
        else:
            rows_by_unit.setdefault(label, []).append(row)
    return rows_by_unit, missing_ids


def _levels(values: Sequence[object], expected: Sequence[str] | None) -> tuple[tuple, list]:
    observed: list[str] = []
    for value in values:
        level = text_value(value)
        if level is not None and level not in observed:
            observed.append(level)
    return (tuple(expected) if expected else tuple(observed)), observed


def _missing_ids(missing_ids: list[int]) -> list[DesignIssue]:
    if not missing_ids:
        return []
    return [
        error(
            "missing_unit_id",
            f"{len(missing_ids)} row(s) have no unit identifier "
            f"(rows {shown(example_rows(missing_ids))})",
            rows=example_rows(missing_ids),
        )
    ]


def _undeclared(factor: str, observed: list[str], levels: tuple) -> list[DesignIssue]:
    undeclared = [lv for lv in observed if lv not in levels]
    if not undeclared:
        return []
    return [
        error(
            "unknown_level",
            f"{factor} values not in the expected levels: {shown(undeclared)}",
            "Add the level to the expected levels or correct the data.",
            level=undeclared[0],
        )
    ]


def _between(
    rows_by_unit: dict[str, list[int]], factor: str, values: Sequence[object]
) -> tuple[dict[str, list[str]], list[str], list[str]]:
    """Each unit's distinct levels of a between-unit factor, with conflicts and gaps."""
    seen: dict[str, list[str]] = {}
    conflicting: list[str] = []
    no_level: list[str] = []
    for label, rows in rows_by_unit.items():
        levels = list(dict.fromkeys(lv for r in rows if (lv := text_value(values[r]))))
        if len(levels) > 1:
            conflicting.append(label)
        elif not levels:
            no_level.append(label)
        seen[label] = levels
    return seen, conflicting, no_level


def _looks_paired(rows_by_unit: dict[str, list[int]], seen: dict[str, list[str]]) -> bool:
    """Every unit with more than one row has exactly two, under two different levels (a unit
    with one row may have lost its other measurement)."""
    repeated = [label for label, rows in rows_by_unit.items() if len(rows) > 1]
    return bool(repeated) and all(
        len(rows_by_unit[label]) == PAIR_LEVELS and len(seen[label]) == PAIR_LEVELS
        for label in repeated
    )


def _conflicts(
    factor: str, conflicting: list[str], no_level: list[str], paired_hint: bool
) -> list[DesignIssue]:
    issues = []
    if conflicting:
        action = "Correct the data: a unit receives exactly one level."
        if paired_hint:
            action = (
                "Each unit with several rows appears once under each of two levels: if the "
                "units were measured under both conditions, choose a paired design instead."
            )
        issues.append(
            error(
                "conflicting_assignment",
                f"{len(conflicting)} unit(s) appear with different {factor} values in "
                f"different rows: {shown(conflicting)}",
                action,
                units=tuple(conflicting[:EXAMPLES]),
            )
        )
    if no_level:
        issues.append(
            error(
                "unassigned_unit",
                f"{len(no_level)} unit(s) have no {factor} value: {shown(no_level)}",
                units=tuple(no_level[:EXAMPLES]),
            )
        )
    return issues


def _repeated_rows(
    rows_by_unit: dict[str, list[int]], row_count: int, what: str, action: str
) -> list[DesignIssue]:
    repeated = [label for label, rows in rows_by_unit.items() if len(rows) > 1]
    if not repeated:
        return []
    return [
        error(
            "duplicate_unit_rows",
            f"{len(rows_by_unit)} unit(s) in {row_count} rows: {len(repeated)} unit(s) "
            f"have more than one row ({shown(repeated)}). They are proposed as "
            f"{len(rows_by_unit)} units, not {row_count}; {what}",
            action,
            units=tuple(repeated[:EXAMPLES]),
        )
    ]


def _finish(design: ExperimentDesign, issues: list[DesignIssue], rows: int) -> DesignProposal:
    structural = [
        i
        for i in validate_design(design)
        if i.code not in _SETTLED and i.code not in {x.code for x in issues}
    ]
    return DesignProposal(design, tuple(issues + structural), rows)


# --------------------------------------------------------------- independent groups
def propose_design(
    name: str,
    unit_values: Sequence[object],
    factor_name: str,
    factor_values: Sequence[object],
    *,
    expected_levels: Sequence[str] | None = None,
    reference_level: str | None = None,
    unit_type: str = "experimental unit",
    replicate_role: str = "independent experimental unit",
) -> DesignProposal:
    """Independent groups: units from the distinct identifiers in the unit column, levels
    and assignments from the factor column."""
    rows_by_unit, missing_ids = _units(unit_values)
    levels, observed = _levels(factor_values, expected_levels)
    seen, conflicting, no_level = _between(rows_by_unit, factor_name, factor_values)
    units = [
        UnitDeclaration(label, tuple((factor_name, lv) for lv in seen[label]))
        for label in rows_by_unit
    ]
    issues = _missing_ids(missing_ids)
    issues += _conflicts(factor_name, conflicting, no_level, _looks_paired(rows_by_unit, seen))
    issues += _undeclared(factor_name, observed, levels)
    issues += _repeated_rows(
        rows_by_unit,
        len(unit_values),
        "an independent-groups design expects one row per unit",
        "If these are measurements of each unit at several times or conditions, choose a "
        "repeated-measures design; if the rows are duplicates, correct the data.",
    )
    design = ExperimentDesign(
        name=name,
        design_type=DesignType.INDEPENDENT_GROUPS,
        factors=(Factor(factor_name, levels, reference_level),),
        units=tuple(units),
        unit_type=unit_type,
        replicate_role=replicate_role,
    )
    return _finish(design, issues, len(unit_values))


# ------------------------------------------------------------------------ paired
def propose_paired_design(
    name: str,
    unit_values: Sequence[object],
    factor_name: str,
    factor_values: Sequence[object],
    *,
    pair_values: Sequence[object] | None = None,
    expected_levels: Sequence[str] | None = None,
    reference_level: str | None = None,
    unit_type: str = "experimental unit",
    replicate_role: str = "independent experimental unit",
) -> DesignProposal:
    """Paired: without ``pair_values`` each unit is measured under both conditions (one row
    per unit and condition); with them, units are matched into pairs by the pair column
    (one row per unit, one unit of each pair under each condition)."""
    rows_by_unit, missing_ids = _units(unit_values)
    levels, observed = _levels(factor_values, expected_levels)
    issues = _missing_ids(missing_ids)
    issues += _undeclared(factor_name, observed, levels)
    if pair_values is None:
        pairing = PairingKind.SAME_UNIT
        kind = FactorKind.WITHIN_UNITS
        units = [
            UnitDeclaration(label, tuple((factor_name, lv) for lv in levels))
            for label in rows_by_unit
        ]
        repeated: list[str] = []
        single: list[str] = []
        for label, rows in rows_by_unit.items():
            measured = [text_value(factor_values[r]) for r in rows]
            present = [lv for lv in measured if lv is not None]
            if len(present) != len(set(present)):
                repeated.append(label)
            if len(set(present) & set(levels)) == 1:
                single.append(label)
        if repeated:
            issues.append(
                error(
                    "duplicate_measurement",
                    f"{len(repeated)} unit(s) have more than one row under the same "
                    f"{factor_name} value ({shown(repeated)}); a paired design expects one "
                    f"measurement of each unit under each condition. They are proposed as "
                    f"{len(rows_by_unit)} units, not {len(unit_values)} measurements",
                    "Measurements at several times need a repeated-measures design. Technical "
                    "repeats must first be summarised per unit by a recorded step (Data › "
                    "Summarise Technical Repeats, for repeats laid out in columns); if the rows "
                    "are duplicates, correct the data.",
                    units=tuple(repeated[:EXAMPLES]),
                )
            )
        if single:
            issues.append(
                warning(
                    "incomplete_pair",
                    f"{len(single)} unit(s) have rows under only one condition "
                    f"({shown(single)}); they are declared, but cannot contribute to a paired "
                    "comparison",
                    units=tuple(single[:EXAMPLES]),
                )
            )
    else:
        pairing = PairingKind.MATCHED_UNITS
        kind = FactorKind.BETWEEN_UNITS
        seen, conflicting, no_level = _between(rows_by_unit, factor_name, factor_values)
        pairs, pair_conflicts, no_pair = _between(rows_by_unit, "pair", pair_values)
        units = [
            UnitDeclaration(
                label,
                tuple((factor_name, lv) for lv in seen[label]),
                pairs[label][0] if len(pairs[label]) == 1 else None,
            )
            for label in rows_by_unit
        ]
        issues += _conflicts(factor_name, conflicting, no_level, False)
        if pair_conflicts:
            issues.append(
                error(
                    "pair_conflict",
                    f"{len(pair_conflicts)} unit(s) appear in different pairs in different "
                    f"rows: {shown(pair_conflicts)}",
                    "Correct the data: a unit belongs to one pair only.",
                    units=tuple(pair_conflicts[:EXAMPLES]),
                )
            )
        if no_pair:
            issues.append(
                error(
                    "missing_pair",
                    f"{len(no_pair)} unit(s) have no pair identifier: {shown(no_pair)}",
                    units=tuple(no_pair[:EXAMPLES]),
                )
            )
        issues += _repeated_rows(
            rows_by_unit,
            len(unit_values),
            "a matched-pairs design expects one row per unit",
            "If each unit was measured under both conditions, choose 'each unit measured "
            "under both conditions' instead; if the rows are duplicates, correct the data.",
        )
    design = ExperimentDesign(
        name=name,
        design_type=DesignType.PAIRED,
        factors=(Factor(factor_name, levels, reference_level, kind),),
        units=tuple(units),
        unit_type=unit_type,
        replicate_role=replicate_role,
        pairing=pairing,
    )
    return _finish(design, issues, len(unit_values))


# ------------------------------------------------------------------- two factors
def propose_two_factor_design(
    name: str,
    unit_values: Sequence[object],
    factors: Sequence[tuple[str, Sequence[object]]],
    *,
    expected_levels: Sequence[Sequence[str] | None] = (None, None),
    reference_levels: Sequence[str | None] = (None, None),
    unit_type: str = "experimental unit",
    replicate_role: str = "independent experimental unit",
) -> DesignProposal:
    """Two crossed between-unit factors: each unit's level of each factor from its rows."""
    rows_by_unit, missing_ids = _units(unit_values)
    issues = _missing_ids(missing_ids)
    declared: list[Factor] = []
    assignments: dict[str, list[tuple[str, str]]] = {label: [] for label in rows_by_unit}
    for (factor_name, values), expected, reference in zip(
        factors, expected_levels, reference_levels, strict=True
    ):
        levels, observed = _levels(values, expected)
        seen, conflicting, no_level = _between(rows_by_unit, factor_name, values)
        for label in rows_by_unit:
            assignments[label] += [(factor_name, lv) for lv in seen[label]]
        issues += _conflicts(factor_name, conflicting, no_level, False)
        issues += _undeclared(factor_name, observed, levels)
        declared.append(Factor(factor_name, levels, reference))
    issues += _repeated_rows(
        rows_by_unit,
        len(unit_values),
        "a two-factor design expects one row per unit",
        "If these are repeated measurements, they need a design that represents them (not in "
        "Release 1); if the rows are duplicates, correct the data.",
    )
    design = ExperimentDesign(
        name=name,
        design_type=DesignType.TWO_FACTOR,
        factors=tuple(declared),
        units=tuple(UnitDeclaration(label, tuple(a)) for label, a in assignments.items()),
        unit_type=unit_type,
        replicate_role=replicate_role,
    )
    return _finish(design, issues, len(unit_values))


# ------------------------------------------------------------------ measured variables
def propose_measured_variables_design(
    name: str,
    unit_values: Sequence[object],
    *,
    unit_type: str = "experimental unit",
    replicate_role: str = "independent experimental unit",
) -> DesignProposal:
    """Measured variables (ADR-023): units from the unit column, no factors. The variables
    are chosen in the mapping; which is the response is chosen per analysis."""
    rows_by_unit, missing_ids = _units(unit_values)
    issues = _missing_ids(missing_ids)
    issues += _repeated_rows(
        rows_by_unit,
        len(unit_values),
        "a measured-variables design expects one row per unit, with every variable measured once",
        "If these are repeated measurements, they need a design that represents them (not in "
        "Release 1); if the rows are duplicates, correct the data.",
    )
    design = ExperimentDesign(
        name=name,
        design_type=DesignType.MEASURED_VARIABLES,
        factors=(),
        units=tuple(UnitDeclaration(label, ()) for label in rows_by_unit),
        unit_type=unit_type,
        replicate_role=replicate_role,
    )
    return _finish(design, issues, len(unit_values))


# -------------------------------------------------------------- repeated measures
def _ordered_times(values: Sequence[object]) -> tuple[str, ...]:
    """Levels of the time or condition column: by value when every value is a number,
    otherwise in the order they first appear."""
    present = [v for v in values if text_value(v) is not None]
    numeric = bool(present) and all(
        isinstance(v, int | float) and not isinstance(v, bool) for v in present
    )
    if numeric:
        ordered = sorted(dict.fromkeys(present), key=float)
        return tuple(dict.fromkeys(text_value(v) or "" for v in ordered))
    return tuple(dict.fromkeys(text_value(v) or "" for v in present))


def propose_repeated_measures_design(
    name: str,
    unit_values: Sequence[object],
    time_name: str,
    time_values: Sequence[object],
    *,
    treatment: tuple[str, Sequence[object]] | None = None,
    expected_levels: Sequence[str] | None = None,
    reference_level: str | None = None,
    unit_type: str = "experimental unit",
    replicate_role: str = "independent experimental unit",
) -> DesignProposal:
    """Repeated measures: each unit measured at every value of the time or condition column
    (one row per unit and time), with or without a treatment each unit receives once.

    Units come from the unit column, never from the rows; a unit with two rows at one time
    is reported, never made into two units or two times.
    """
    rows_by_unit, missing_ids = _units(unit_values)
    levels = _ordered_times(time_values)
    issues = _missing_ids(missing_ids)
    repeated: list[str] = []
    for label, rows in rows_by_unit.items():
        times = [text_value(time_values[r]) for r in rows]
        present = [t for t in times if t is not None]
        if len(present) != len(set(present)):
            repeated.append(label)
    if repeated:
        issues.append(
            error(
                "duplicate_measurement",
                f"{len(repeated)} unit(s) have more than one row at the same {time_name} "
                f"({shown(repeated)}); the design expects one measurement of each unit at each "
                f"{time_name}. They are proposed as {len(rows_by_unit)} units",
                "Technical repeats must first be summarised per unit by a recorded step; if the "
                "rows are duplicates, correct the data.",
                units=tuple(repeated[:EXAMPLES]),
            )
        )
    factors = [Factor(time_name, levels, None, FactorKind.WITHIN_UNITS)]
    seen: dict[str, list[str]] = {}
    if treatment is not None:
        treatment_name, treatment_values = treatment
        treatment_levels, observed = _levels(treatment_values, expected_levels)
        seen, conflicting, no_level = _between(rows_by_unit, treatment_name, treatment_values)
        issues += _conflicts(treatment_name, conflicting, no_level, False)
        issues += _undeclared(treatment_name, observed, treatment_levels)
        factors.append(Factor(treatment_name, treatment_levels, reference_level))
    units = [
        UnitDeclaration(
            label,
            tuple((time_name, lv) for lv in levels)
            + tuple((factors[1].name, lv) for lv in seen.get(label, []) if treatment),
        )
        for label in rows_by_unit
    ]
    design = ExperimentDesign(
        name=name,
        design_type=DesignType.REPEATED_MEASURES,
        factors=tuple(factors),
        units=tuple(units),
        unit_type=unit_type,
        replicate_role=replicate_role,
    )
    return _finish(design, issues, len(unit_values))
