"""Checks of a dataset's rows against a declared design (the data layer of ADR-008).

These checks are the pseudoreplication safeguards of PRD v1.0 section 7.3 (ADR-019):

* every summary states how many rows came from how many *independent* units (units,
  or pairs in a matched-pairs design), and the analysis n is never the row count;
* rows beyond what the design expects for a unit (independent groups, two factors,
  matched pairs) or for a unit under one condition (same-unit pairs) are errors, and
  are never counted as extra units or pairs;
* a row that contradicts the design (another level, another pair) is an error;
* a pair with only one usable measurement is reported, never silently dropped.

Standard library only.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from typing import Any

from pyr_stateplot.domain.experiment import (
    EXAMPLES,
    DesignIssue,
    DesignType,
    DesignValidation,
    ExperimentDesign,
    FactorKind,
    MappedData,
    PairingKind,
    cell_label,
    error,
    example_rows,
    shown,
    status_for,
    text_value,
    validate_design,
    warning,
)
from pyr_stateplot.domain.project import Severity

_EXTRA_ROWS_ACTION = (
    "Correct duplicated rows. Measurements of a unit at several times or conditions "
    "need a repeated-measures design. Technical repeats must first be summarised per "
    "unit by a recorded step (Data › Summarise Technical Repeats, for repeats laid out "
    "in columns)."
)


# ------------------------------------------------------------------- shared rows
def _rows_by_unit(
    design: ExperimentDesign, data: MappedData, issues: list[DesignIssue]
) -> tuple[dict[str, list[int]], list[int], list[str]]:
    """Rows of each unit label; reports rows without an identifier and undeclared units."""
    declared = {u.label for u in design.units}
    rows_by_unit: dict[str, list[int]] = defaultdict(list)
    missing_ids: list[int] = []
    for row, value in enumerate(data.unit_values):
        label = text_value(value)
        if label is None:
            missing_ids.append(row)
        else:
            rows_by_unit[label].append(row)
    if missing_ids:
        issues.append(
            error(
                "missing_unit_id",
                f"{len(missing_ids)} row(s) have no unit identifier "
                f"(rows {shown(example_rows(missing_ids))})",
                "Every measurement must identify the unit it belongs to.",
                rows=example_rows(missing_ids),
            )
        )
    unknown_units = [label for label in rows_by_unit if label not in declared]
    if unknown_units:
        rows = sorted(r for label in unknown_units for r in rows_by_unit[label])
        issues.append(
            error(
                "unknown_unit",
                f"{len(unknown_units)} unit identifier(s) in the data are not declared in the "
                f"design: {shown(unknown_units)}",
                "Declare these units in the design or correct the identifiers.",
                units=tuple(unknown_units[:EXAMPLES]),
                rows=example_rows(rows),
            )
        )
    return rows_by_unit, missing_ids, unknown_units


def _one_row_per_unit(rows_by_unit: dict[str, list[int]], issues: list[DesignIssue]) -> None:
    repeated = {label: rows for label, rows in rows_by_unit.items() if len(rows) > 1}
    if not repeated:
        return
    labels = list(repeated)
    rows = sorted(r for label in labels for r in repeated[label])
    issues.append(
        error(
            "duplicate_unit_rows",
            f"{len(labels)} unit(s) have more than one row ({shown(labels)}); the design "
            "expects one observation per unit. Rows of the same unit are measurements of "
            "that unit and are never counted as extra independent units",
            _EXTRA_ROWS_ACTION,
            units=tuple(labels[:EXAMPLES]),
            rows=example_rows(rows),
        )
    )


def _factor_rows(
    design: ExperimentDesign,
    data: MappedData,
    issues: list[DesignIssue],
    *,
    check_assignments: bool,
) -> None:
    """Missing and undeclared levels; for between-unit factors, rows that contradict the
    unit's assigned level."""
    declared = {u.label: dict(u.assignments) for u in design.units}
    for factor in design.factors:
        values = data.factor_values.get(factor.name, ())
        levels = set(factor.levels)
        missing_level: list[int] = []
        unknown_level: dict[str, list[int]] = defaultdict(list)
        conflicts: list[tuple[int, str, str, str]] = []
        for row, raw in enumerate(values):
            level = text_value(raw)
            if level is None:
                missing_level.append(row)
                continue
            if level not in levels:
                unknown_level[level].append(row)
            if not check_assignments or factor.kind is FactorKind.WITHIN_UNITS:
                continue  # a unit has every level of a within-unit factor
            label = text_value(data.unit_values[row])
            expected = declared.get(label, {}).get(factor.name) if label else None
            if expected is not None and level != expected:
                conflicts.append((row, label or "", level, expected))
        if missing_level:
            issues.append(
                error(
                    "missing_factor_value",
                    f"{len(missing_level)} row(s) have no {factor.name} value "
                    f"(rows {shown(example_rows(missing_level))})",
                    rows=example_rows(missing_level),
                    column=factor.name,
                )
            )
        for level, rows in unknown_level.items():
            issues.append(
                error(
                    "unknown_level",
                    f"{factor.name} value {level!r} is not a declared level "
                    f"({len(rows)} row(s): {shown(example_rows(rows))})",
                    "Declare the level in the design or correct the data.",
                    rows=example_rows(rows),
                    level=level,
                    column=factor.name,
                )
            )
        if conflicts:
            text = "; ".join(
                f"row {r + 1}: {u} recorded as {got!r}, assigned {exp!r}"
                for r, u, got, exp in conflicts[:EXAMPLES]
            )
            issues.append(
                error(
                    "assignment_conflict",
                    f"{len(conflicts)} row(s) contradict the design's assignments ({text})",
                    "Correct the data or the design; a unit receives one level only.",
                    units=tuple(dict.fromkeys(c[1] for c in conflicts[:EXAMPLES])),
                    rows=tuple(c[0] + 1 for c in conflicts[:EXAMPLES]),
                    column=factor.name,
                )
            )


def _units_without_rows(
    design: ExperimentDesign, rows_by_unit: dict[str, list[int]], issues: list[DesignIssue]
) -> None:
    without_rows = [u.label for u in design.units if u.label not in rows_by_unit]
    if without_rows:
        issues.append(
            warning(
                "unit_without_data",
                f"{len(without_rows)} declared unit(s) have no rows in the dataset: "
                f"{shown(without_rows)}",
                "Check whether these units were lost or excluded, and record why.",
                units=tuple(without_rows[:EXAMPLES]),
            )
        )


def _missing_outcome(name: str, units: list[str], issues: list[DesignIssue]) -> None:
    if units:
        issues.append(
            warning(
                "missing_outcome",
                f"{name}: {len(units)} unit(s) have no value ({shown(units)}); "
                "an analysis must report how they are handled, never drop them silently",
                units=tuple(units[:EXAMPLES]),
                column=name,
            )
        )


def _base_summary(
    design: ExperimentDesign,
    data: MappedData,
    rows_by_unit: dict[str, list[int]],
    missing_ids: list[int],
    unknown_units: list[str],
) -> dict[str, Any]:
    declared = {u.label for u in design.units}
    return {
        "design_type": str(design.design_type),
        "declared_units": len(design.units),
        "independent_units": design.independent_units,
        "independent_unit_kind": design.independent_unit_kind,
        "data_rows": len(data.unit_values),
        "units_with_rows": sum(1 for label in rows_by_unit if label in declared),
        "rows_without_unit_id": len(missing_ids),
        "undeclared_unit_ids": len(unknown_units),
    }


# ---------------------------------------------------------- independent groups
def _independent_groups(design: ExperimentDesign, data: MappedData) -> tuple[list, dict]:
    issues: list[DesignIssue] = []
    rows_by_unit, missing_ids, unknown_units = _rows_by_unit(design, data, issues)
    _one_row_per_unit(rows_by_unit, issues)
    _factor_rows(design, data, issues, check_assignments=True)
    _units_without_rows(design, rows_by_unit, issues)
    declared = {u.label: dict(u.assignments) for u in design.units}
    factor = design.factors[0] if design.factors else None
    outcomes: dict[str, Any] = {}
    for name, values in data.outcome_values.items():
        missing_units = [
            label
            for label, rows in rows_by_unit.items()
            if label in declared and all(values[r] is None for r in rows)
        ]
        n_by_level: dict[str, int] = {}
        if factor is not None:
            n_by_level = {lv: 0 for lv in factor.levels}
            for label, rows in rows_by_unit.items():
                level = declared.get(label, {}).get(factor.name)
                if level in n_by_level and any(values[r] is not None for r in rows):
                    n_by_level[level] += 1
        _missing_outcome(name, missing_units, issues)
        if len(set(n_by_level.values())) > 1:
            issues.append(
                warning(
                    "unequal_group_sizes",
                    f"{name}: units with a value per level: "
                    + ", ".join(f"{lv} {n}" for lv, n in n_by_level.items()),
                    column=name,
                )
            )
        outcomes[name] = {"units_with_value": n_by_level, "units_missing_value": len(missing_units)}
    summary = _base_summary(design, data, rows_by_unit, missing_ids, unknown_units)
    summary["declared_units_per_level"] = design.level_counts()
    summary["outcomes"] = outcomes
    return issues, summary


# ------------------------------------------------------------------- two factors
def _two_factor(design: ExperimentDesign, data: MappedData) -> tuple[list, dict]:
    issues: list[DesignIssue] = []
    rows_by_unit, missing_ids, unknown_units = _rows_by_unit(design, data, issues)
    _one_row_per_unit(rows_by_unit, issues)
    _factor_rows(design, data, issues, check_assignments=True)
    _units_without_rows(design, rows_by_unit, issues)
    a, b = design.factors
    declared = {u.label: dict(u.assignments) for u in design.units}
    outcomes: dict[str, Any] = {}
    for name, values in data.outcome_values.items():
        missing_units = [
            label
            for label, rows in rows_by_unit.items()
            if label in declared and all(values[r] is None for r in rows)
        ]
        n_by_cell = {la: {lb: 0 for lb in b.levels} for la in a.levels}
        for label, rows in rows_by_unit.items():
            levels = declared.get(label, {})
            la, lb = levels.get(a.name), levels.get(b.name)
            if la in n_by_cell and lb in n_by_cell[la]:
                if any(values[r] is not None for r in rows):
                    n_by_cell[la][lb] += 1
        _missing_outcome(name, missing_units, issues)
        cells = [(la, lb, n) for la, row in n_by_cell.items() for lb, n in row.items()]
        empty = [cell_label(a.name, la, b.name, lb) for la, lb, n in cells if n == 0]
        if empty:
            issues.append(
                warning(
                    "cell_without_data",
                    f"{name}: no unit with a value in {shown(empty)}; effects that need that "
                    "combination (such as the interaction) cannot be estimated",
                    column=name,
                )
            )
        if len({n for _, _, n in cells}) > 1:
            issues.append(
                warning(
                    "unequal_cell_sizes",
                    f"{name}: units with a value per combination: "
                    + ", ".join(f"{cell_label(a.name, la, b.name, lb)} {n}" for la, lb, n in cells),
                    column=name,
                )
            )
        outcomes[name] = {"units_with_value": n_by_cell, "units_missing_value": len(missing_units)}
    summary = _base_summary(design, data, rows_by_unit, missing_ids, unknown_units)
    summary["declared_units_per_cell"] = design.cell_counts()
    summary["outcomes"] = outcomes
    return issues, summary


# ------------------------------------------------------------------------ paired
def _incomplete(name: str, labels: list[str], what: str, issues: list[DesignIssue]) -> None:
    if labels:
        issues.append(
            warning(
                "incomplete_pair",
                f"{name}: {len(labels)} {what} have a value under only one condition "
                f"({shown(labels)}); a paired comparison cannot use them, and an analysis must "
                "report them, never drop them silently",
                units=tuple(labels[:EXAMPLES]),
                column=name,
            )
        )


def _same_unit_pairs(design: ExperimentDesign, data: MappedData) -> tuple[list, dict]:
    issues: list[DesignIssue] = []
    rows_by_unit, missing_ids, unknown_units = _rows_by_unit(design, data, issues)
    _factor_rows(design, data, issues, check_assignments=False)
    factor = design.factors[0]
    values = data.factor_values.get(factor.name, ())
    declared = {u.label for u in design.units}
    # rows of each unit under each condition
    cells: dict[str, dict[str, list[int]]] = {}
    for label, rows in rows_by_unit.items():
        per_level: dict[str, list[int]] = defaultdict(list)
        for r in rows:
            level = text_value(values[r]) if r < len(values) else None
            if level in factor.levels:
                per_level[level].append(r)
        cells[label] = per_level
    repeated = [
        (label, level, rows)
        for label, per_level in cells.items()
        for level, rows in per_level.items()
        if len(rows) > 1 and label in declared
    ]
    if repeated:
        text = "; ".join(f"{u} under {lv!r} ({len(rs)} rows)" for u, lv, rs in repeated[:EXAMPLES])
        rows = sorted(r for _, _, rs in repeated for r in rs)
        issues.append(
            error(
                "duplicate_measurement",
                f"{len(repeated)} unit-and-condition combination(s) have more than one row "
                f"({text}); a paired design expects one measurement of each unit under each "
                "condition. Extra rows are measurements of the same unit and are never counted "
                "as extra pairs",
                _EXTRA_ROWS_ACTION,
                units=tuple(dict.fromkeys(u for u, _, _ in repeated[:EXAMPLES])),
                rows=example_rows(rows),
            )
        )
    one_condition = [
        label
        for label, per_level in cells.items()
        if label in declared and 0 < len(per_level) < len(factor.levels)
    ]
    if one_condition:
        issues.append(
            warning(
                "incomplete_pair",
                f"{len(one_condition)} unit(s) have rows under only one condition "
                f"({shown(one_condition)}); they cannot contribute to a paired comparison",
                "Check whether a measurement was lost, and record why; an analysis must report "
                "these units, never drop them silently.",
                units=tuple(one_condition[:EXAMPLES]),
            )
        )
    _units_without_rows(design, rows_by_unit, issues)
    outcomes: dict[str, Any] = {}
    for name, outcome in data.outcome_values.items():
        complete, partial, missing_units = 0, [], []
        value_missing: list[str] = []  # rows under both conditions, a value missing
        for label, per_level in cells.items():
            if label not in declared:
                continue
            # .get, not [], so that reading never adds a level to the unit's rows
            present = [
                lv
                for lv in factor.levels
                if any(outcome[r] is not None for r in per_level.get(lv, ()))
            ]
            if len(present) == len(factor.levels):
                complete += 1
            elif present:
                partial.append(label)
                if len(per_level) == len(factor.levels):
                    value_missing.append(label)
            else:
                missing_units.append(label)
        _incomplete(name, value_missing, "unit(s)", issues)
        _missing_outcome(name, missing_units, issues)
        outcomes[name] = {
            "complete_pairs": complete,
            "incomplete_pairs": len(partial),
            "units_missing_value": len(missing_units),
        }
    summary = _base_summary(design, data, rows_by_unit, missing_ids, unknown_units)
    summary["units_with_one_condition"] = len(one_condition)
    summary["rows_per_level"] = {
        lv: sum(len(per_level.get(lv, [])) for per_level in cells.values()) for lv in factor.levels
    }
    summary["outcomes"] = outcomes
    return issues, summary


def _matched_pairs(design: ExperimentDesign, data: MappedData) -> tuple[list, dict]:
    issues: list[DesignIssue] = []
    rows_by_unit, missing_ids, unknown_units = _rows_by_unit(design, data, issues)
    _one_row_per_unit(rows_by_unit, issues)
    _factor_rows(design, data, issues, check_assignments=True)
    pair_of = {u.label: u.pair for u in design.units}
    if data.pair_values is None:
        issues.append(
            error(
                "pair_values_not_read",
                "The pair identifiers were not read from the dataset, so the pairs cannot be "
                "checked against the design",
                "Map the pair ID column and validate again.",
            )
        )
    pair_values: Sequence[object] = data.pair_values or ()
    missing_pair: list[int] = []
    conflicts: list[tuple[int, str, str, str]] = []
    for row, raw in enumerate(pair_values):
        label = text_value(data.unit_values[row])
        pair = text_value(raw)
        if pair is None:
            missing_pair.append(row)
        elif label in pair_of and pair != pair_of[label]:
            conflicts.append((row, label or "", pair, pair_of[label] or ""))
    if missing_pair:
        issues.append(
            error(
                "missing_pair_value",
                f"{len(missing_pair)} row(s) have no pair identifier "
                f"(rows {shown(example_rows(missing_pair))})",
                "Every unit of a matched-pairs design belongs to a pair.",
                rows=example_rows(missing_pair),
            )
        )
    if conflicts:
        text = "; ".join(
            f"row {r + 1}: {u} recorded in pair {got!r}, declared in {exp!r}"
            for r, u, got, exp in conflicts[:EXAMPLES]
        )
        issues.append(
            error(
                "pair_conflict",
                f"{len(conflicts)} row(s) contradict the design's pairs ({text})",
                "Correct the data or the design; a unit belongs to one pair only.",
                units=tuple(dict.fromkeys(c[1] for c in conflicts[:EXAMPLES])),
                rows=tuple(c[0] + 1 for c in conflicts[:EXAMPLES]),
            )
        )
    _units_without_rows(design, rows_by_unit, issues)
    pairs = design.pairs()
    outcomes: dict[str, Any] = {}
    for name, outcome in data.outcome_values.items():
        has_value = {
            label: any(outcome[r] is not None for r in rows) for label, rows in rows_by_unit.items()
        }
        complete, partial, empty = 0, [], []
        for pair, units in pairs.items():
            present = sum(1 for u in units if has_value.get(u.label, False))
            if present == len(units) == 2:
                complete += 1
            elif present:
                partial.append(pair)
            else:
                empty.append(pair)
        _incomplete(name, partial, "pair(s)", issues)
        if empty:
            issues.append(
                warning(
                    "missing_outcome",
                    f"{name}: {len(empty)} pair(s) have no value at all ({shown(empty)}); "
                    "an analysis must report how they are handled, never drop them silently",
                    column=name,
                )
            )
        outcomes[name] = {
            "complete_pairs": complete,
            "incomplete_pairs": len(partial),
            "pairs_missing_value": len(empty),
        }
    summary = _base_summary(design, data, rows_by_unit, missing_ids, unknown_units)
    summary["declared_pairs"] = len(pairs)
    summary["outcomes"] = outcomes
    return issues, summary


# ------------------------------------------------------------- measured variables
def _measured_variables(design: ExperimentDesign, data: MappedData) -> tuple[list, dict]:
    """One row per unit, no factors; missing values counted per variable and over all of
    them (an analysis refuses them or leaves the units out as a recorded choice)."""
    issues: list[DesignIssue] = []
    rows_by_unit, missing_ids, unknown_units = _rows_by_unit(design, data, issues)
    _one_row_per_unit(rows_by_unit, issues)
    _units_without_rows(design, rows_by_unit, issues)
    declared = {u.label for u in design.units}
    rows = {label: rows for label, rows in rows_by_unit.items() if label in declared}
    variables: dict[str, Any] = {}
    incomplete: set[str] = set()
    for name, values in data.outcome_values.items():
        missing_units = [label for label, r in rows.items() if all(values[i] is None for i in r)]
        incomplete.update(missing_units)
        _missing_outcome(name, missing_units, issues)
        variables[name] = {
            "units_with_value": len(rows) - len(missing_units),
            "units_missing_value": len(missing_units),
        }
    summary = _base_summary(design, data, rows_by_unit, missing_ids, unknown_units)
    summary["variables"] = variables
    summary["units_with_every_value"] = len(rows) - len(incomplete)
    return issues, summary


# --------------------------------------------------------------------- dispatch
# ------------------------------------------------------------- repeated measures
def _repeated_measures(design: ExperimentDesign, data: MappedData) -> tuple[list, dict]:
    """One row per unit at each time or condition; missing ones are listed, never filled."""
    issues: list[DesignIssue] = []
    rows_by_unit, missing_ids, unknown_units = _rows_by_unit(design, data, issues)
    _factor_rows(design, data, issues, check_assignments=True)
    within = design.factors[0]
    values = data.factor_values.get(within.name, ())
    declared = {u.label for u in design.units}
    cells: dict[str, dict[str, list[int]]] = {}
    for label, rows in rows_by_unit.items():
        if label not in declared:
            continue
        per_level: dict[str, list[int]] = defaultdict(list)
        for r in rows:
            level = text_value(values[r]) if r < len(values) else None
            if level in within.levels:
                per_level[level].append(r)
        cells[label] = per_level
    repeated = [
        (label, level, rows)
        for label, per_level in cells.items()
        for level, rows in per_level.items()
        if len(rows) > 1
    ]
    if repeated:
        text = "; ".join(f"{u} at {lv!r} ({len(rs)} rows)" for u, lv, rs in repeated[:EXAMPLES])
        rows = sorted(r for _, _, rs in repeated for r in rs)
        issues.append(
            error(
                "duplicate_measurement",
                f"{len(repeated)} unit-and-{within.name} combination(s) have more than one row "
                f"({text}); the design expects one measurement of each unit at each "
                f"{within.name}. Extra rows are never counted as extra units or times",
                _EXTRA_ROWS_ACTION,
                units=tuple(dict.fromkeys(u for u, _, _ in repeated[:EXAMPLES])),
                rows=example_rows(rows),
            )
        )
    gaps = {
        label: [lv for lv in within.levels if lv not in per_level]
        for label, per_level in cells.items()
        if 0 < len(per_level) < len(within.levels)
    }
    if gaps:
        text = "; ".join(f"{u}: {shown(lvs)}" for u, lvs in list(gaps.items())[:EXAMPLES])
        issues.append(
            warning(
                "missing_time_points",
                f"{len(gaps)} unit(s) have no row at some {within.name} values ({text}); "
                "nothing is filled in, and a summary or analysis must state how they are "
                "handled",
                "Check whether a measurement was lost, and record why.",
                units=tuple(list(gaps)[:EXAMPLES]),
            )
        )
    _units_without_rows(design, rows_by_unit, issues)
    outcomes: dict[str, Any] = {}
    for name, outcome in data.outcome_values.items():
        complete, partial, missing_units = 0, 0, []
        missing_values = 0
        for label, per_level in cells.items():
            present = [
                lv
                for lv in within.levels
                if any(outcome[r] is not None for r in per_level.get(lv, ()))
            ]
            missing_values += sum(1 for rs in per_level.values() for r in rs if outcome[r] is None)
            if len(present) == len(within.levels):
                complete += 1
            elif present:
                partial += 1
            else:
                missing_units.append(label)
        _missing_outcome(name, missing_units, issues)
        outcomes[name] = {
            "units_with_every_time": complete,
            "units_with_some_times": partial,
            "units_missing_value": len(missing_units),
            "rows_with_missing_value": missing_values,
        }
    summary = _base_summary(design, data, rows_by_unit, missing_ids, unknown_units)
    summary["levels"] = list(within.levels)
    summary["units_with_missing_time_points"] = len(gaps)
    summary["rows_per_level"] = {
        lv: sum(len(per_level.get(lv, [])) for per_level in cells.values()) for lv in within.levels
    }
    if len(design.factors) == 2:
        summary["declared_units_per_level"] = {
            design.factors[1].name: design.level_counts()[design.factors[1].name]
        }
    summary["outcomes"] = outcomes
    return issues, summary


def validate_data(design: ExperimentDesign, data: MappedData) -> tuple[list[DesignIssue], dict]:
    """Check the dataset rows against the declared units, levels, pairs and assignments."""
    if design.design_type is DesignType.REPEATED_MEASURES and design.factors:
        return _repeated_measures(design, data)
    if design.design_type is DesignType.MEASURED_VARIABLES:
        return _measured_variables(design, data)
    if design.design_type is DesignType.TWO_FACTOR and len(design.factors) == 2:
        return _two_factor(design, data)
    if design.design_type is DesignType.PAIRED and design.factors:
        if design.pairing is PairingKind.SAME_UNIT:
            return _same_unit_pairs(design, data)
        if design.pairing is PairingKind.MATCHED_UNITS:
            return _matched_pairs(design, data)
    return _independent_groups(design, data)


def validate(
    design: ExperimentDesign,
    mapping_issues: Sequence[DesignIssue],
    data: MappedData | None,
) -> DesignValidation:
    issues = [*validate_design(design), *mapping_issues]
    summary: dict[str, Any] = {
        "design_type": str(design.design_type),
        "declared_units": len(design.units),
        "independent_units": design.independent_units,
        "independent_unit_kind": design.independent_unit_kind,
    }
    if data is not None and not any(i.severity is Severity.ERROR for i in mapping_issues):
        data_issues, summary = validate_data(design, data)
        issues += data_issues
    return DesignValidation(status_for(issues), tuple(issues), summary)
