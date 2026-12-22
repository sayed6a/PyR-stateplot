"""Experimental design: declared units, factors, assignments, dataset mapping and the
rules a design must meet on its own.

Standard library only. Rules (CLAUDE.md section 4.2, PRD v1.0 section 7, ADR-008, ADR-019):

* Experimental units are declared explicitly with their own identifiers and
  assignment records; they are never inferred from a row count.
* Rows that carry the same unit identifier are measurements of one unit. They
  are never counted as additional independent units.
* Units (or, for matched pairs, pairs) count as independent only when the user
  confirms it in the design.
* An unbalanced design is a warning, not an error.

Three design types are supported:

* independent groups: one between-unit factor, one observation per unit;
* paired: one factor with exactly two levels, either measured on the same unit
  (``PairingKind.SAME_UNIT``) or given to the two units of a matched pair
  (``PairingKind.MATCHED_UNITS``); the pairs are the independent units;
* two crossed factors: two between-unit factors, every combination present.

Checks of the data rows against a design are in :mod:`design_data`; proposals
from a dataset's columns are in :mod:`design_proposals`.
"""

from __future__ import annotations

import unicodedata
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from pyr_stateplot.domain.dataset import (
    IDENTIFIER_ROLES,
    NUMERIC_TYPES,
    ColumnInfo,
    ColumnRole,
    DataType,
)
from pyr_stateplot.domain.project import Severity

DESIGN_SCHEMA_VERSION = 2  # 2 adds the pairing and pair labels (ADR-019); 1 still loads
VALIDATOR_VERSION = 3  # 2: paired and two-factor checks, independent-unit count; 3: measured
# variables (ADR-023)
MAX_NAME_LENGTH = 200
EXAMPLES = 5
PAIR_LEVELS = 2
# One variable can be described; correlation and regression check that they have two
# (since M10, ADR-029; it was two in ADR-023).
MIN_MEASURED_VARIABLES = 1


class DesignType(StrEnum):
    INDEPENDENT_GROUPS = "independent_groups"
    PAIRED = "paired"
    TWO_FACTOR = "two_factor"
    # each unit measured once on several numeric variables, no factors (ADR-023)
    MEASURED_VARIABLES = "measured_variables"
    # each unit measured at several times or conditions, with or without a treatment (ADR-030)
    REPEATED_MEASURES = "repeated_measures"


SUPPORTED_DESIGN_TYPES = frozenset(DesignType)
DESIGN_TYPE_LABELS = {
    DesignType.INDEPENDENT_GROUPS: "independent groups",
    DesignType.PAIRED: "paired",
    DesignType.TWO_FACTOR: "two crossed factors",
    DesignType.MEASURED_VARIABLES: "measured variables",
    DesignType.REPEATED_MEASURES: "repeated measures",
}


class FactorKind(StrEnum):
    BETWEEN_UNITS = "between_units"  # each unit receives exactly one level
    WITHIN_UNITS = "within_units"  # each unit is measured under every level


class PairingKind(StrEnum):
    SAME_UNIT = "same_unit"  # each unit measured under both conditions (before/after)
    MATCHED_UNITS = "matched_units"  # two units matched into a pair, one per condition


PAIRING_LABELS = {
    PairingKind.SAME_UNIT: "each unit measured under both conditions",
    PairingKind.MATCHED_UNITS: "matched pairs of units, one unit per condition",
}


class DesignRole(StrEnum):
    EXPERIMENTAL_UNIT = "experimental_unit"
    PAIR = "pair"
    FACTOR = "factor"
    OUTCOME = "outcome"


class ValidationStatus(StrEnum):
    VALID = "valid"
    VALID_WITH_WARNINGS = "valid_with_warnings"
    INVALID = "invalid"


# ------------------------------------------------------------------------- values
@dataclass(frozen=True)
class DesignIssue:
    severity: Severity
    code: str
    message: str
    user_action: str | None = None
    units: tuple[str, ...] = ()
    rows: tuple[int, ...] = ()  # 1-based data rows
    level: str | None = None
    column: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "severity": self.severity.value,
            "code": self.code,
            "message": self.message,
            "user_action": self.user_action,
            "units": list(self.units),
            "rows": list(self.rows),
            "level": self.level,
            "column": self.column,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> DesignIssue:
        return cls(
            Severity(data["severity"]),
            data["code"],
            data["message"],
            data.get("user_action"),
            tuple(data.get("units", ())),
            tuple(data.get("rows", ())),
            data.get("level"),
            data.get("column"),
        )


@dataclass(frozen=True)
class Factor:
    name: str
    levels: tuple[str, ...]
    reference_level: str | None = None
    kind: FactorKind = FactorKind.BETWEEN_UNITS


@dataclass(frozen=True)
class UnitDeclaration:
    """One experimental unit, its assignment records as (factor, level) pairs and, in a
    matched-pairs design, the label of the pair it belongs to."""

    label: str
    assignments: tuple[tuple[str, str], ...]
    pair: str | None = None


@dataclass(frozen=True)
class ExperimentDesign:
    name: str
    design_type: DesignType
    factors: tuple[Factor, ...]
    units: tuple[UnitDeclaration, ...]
    unit_type: str = "experimental unit"  # the user's term: culture, animal, plot ...
    replicate_role: str = "independent experimental unit"
    independence_confirmed: bool = False
    observations_per_unit: int = 1
    description: str | None = None
    pairing: PairingKind | None = None

    def configuration(self) -> dict[str, Any]:
        """Design-level settings stored with the experiment (units live in their own table)."""
        return {
            "design_schema_version": DESIGN_SCHEMA_VERSION,
            "design_type": str(self.design_type),
            "pairing": None if self.pairing is None else str(self.pairing),
            "unit_type": self.unit_type,
            "replicate_role": self.replicate_role,
            "independence_confirmed": self.independence_confirmed,
            "observations_per_unit": self.observations_per_unit,
            "factors": [
                {
                    "name": f.name,
                    "kind": str(f.kind),
                    "levels": list(f.levels),
                    "reference_level": f.reference_level,
                }
                for f in self.factors
            ],
        }

    def level_counts(self) -> dict[str, dict[str, int]]:
        counts: dict[str, dict[str, int]] = {
            f.name: {lv: 0 for lv in f.levels} for f in self.factors
        }
        for unit in self.units:
            for factor, level in unit.assignments:
                if factor in counts and level in counts[factor]:
                    counts[factor][level] += 1
        return counts

    def cell_counts(self) -> dict[str, dict[str, int]]:
        """Units in each combination of two factors: {level of A: {level of B: n}}."""
        if len(self.factors) != 2:
            return {}
        a, b = self.factors
        counts = {la: {lb: 0 for lb in b.levels} for la in a.levels}
        for unit in self.units:
            levels = dict(unit.assignments)
            la, lb = levels.get(a.name), levels.get(b.name)
            if la in counts and lb in counts[la]:
                counts[la][lb] += 1
        return counts

    def pairs(self) -> dict[str, list[UnitDeclaration]]:
        """Units by pair label (matched pairs), in declaration order."""
        grouped: dict[str, list[UnitDeclaration]] = {}
        for unit in self.units:
            if unit.pair is not None:
                grouped.setdefault(unit.pair, []).append(unit)
        return grouped

    @property
    def independent_unit_kind(self) -> str:
        return "pair" if self.pairing is PairingKind.MATCHED_UNITS else "unit"

    @property
    def independent_units(self) -> int:
        """How many independent units the design declares: pairs for matched pairs,
        units otherwise. Rows are never counted."""
        if self.pairing is PairingKind.MATCHED_UNITS:
            return len(self.pairs())
        return len(self.units)


@dataclass(frozen=True)
class DatasetMapping:
    """Which dataset columns (by stable column ID) carry the design's variables."""

    dataset_version_id: str
    unit_column_id: str
    factor_columns: tuple[tuple[str, str], ...]  # (factor name, column ID)
    outcome_column_ids: tuple[str, ...]
    pair_column_id: str | None = None  # matched pairs only

    def column_roles(self) -> list[tuple[str, DesignRole, str | None]]:
        roles: list[tuple[str, DesignRole, str | None]] = [
            (self.unit_column_id, DesignRole.EXPERIMENTAL_UNIT, None)
        ]
        if self.pair_column_id is not None:
            roles.append((self.pair_column_id, DesignRole.PAIR, None))
        roles += [(column, DesignRole.FACTOR, factor) for factor, column in self.factor_columns]
        roles += [(column, DesignRole.OUTCOME, None) for column in self.outcome_column_ids]
        return roles


@dataclass(frozen=True)
class MappedData:
    """Values of the mapped columns, row by row (None = missing)."""

    unit_values: Sequence[object]
    factor_values: Mapping[str, Sequence[object]]
    outcome_values: Mapping[str, Sequence[object]]  # outcome column name -> values
    pair_values: Sequence[object] | None = None


@dataclass(frozen=True)
class DesignValidation:
    status: ValidationStatus
    issues: tuple[DesignIssue, ...]
    summary: dict[str, Any]
    validator_version: int = VALIDATOR_VERSION

    @property
    def errors(self) -> tuple[DesignIssue, ...]:
        return tuple(i for i in self.issues if i.severity is Severity.ERROR)

    @property
    def warnings(self) -> tuple[DesignIssue, ...]:
        return tuple(i for i in self.issues if i.severity is Severity.WARNING)

    def codes(self, severity: Severity | None = None) -> list[str]:
        return [i.code for i in self.issues if severity is None or i.severity is severity]


@dataclass(frozen=True)
class DesignProposal:
    """A design derived from explicit identifier columns, for the user to review."""

    design: ExperimentDesign
    issues: tuple[DesignIssue, ...]
    row_count: int

    @property
    def has_errors(self) -> bool:
        return any(i.severity is Severity.ERROR for i in self.issues)


# ----------------------------------------------------------------------- helpers
def error(code: str, message: str, action: str | None = None, **kw: Any) -> DesignIssue:
    return DesignIssue(Severity.ERROR, code, message, action, **kw)


def warning(code: str, message: str, action: str | None = None, **kw: Any) -> DesignIssue:
    return DesignIssue(Severity.WARNING, code, message, action, **kw)


def text_value(value: object) -> str | None:
    """Identifiers and level labels as text; blank and missing values are None."""
    if value is None:
        return None
    text = value if isinstance(value, str) else str(value)
    return text if text.strip() else None


def shown(items: Sequence[object]) -> str:
    head = ", ".join(str(i) for i in items[:EXAMPLES])
    return head + (f" and {len(items) - EXAMPLES} more" if len(items) > EXAMPLES else "")


def example_rows(indexes: Sequence[int]) -> tuple[int, ...]:
    return tuple(i + 1 for i in indexes[:EXAMPLES])


def _bad_name(name: object) -> bool:
    return (
        not isinstance(name, str)
        or not name.strip()
        or len(name) > MAX_NAME_LENGTH
        or any(unicodedata.category(ch) == "Cc" for ch in name)
    )


def status_for(issues: Sequence[DesignIssue]) -> ValidationStatus:
    if any(i.severity is Severity.ERROR for i in issues):
        return ValidationStatus.INVALID
    if issues:
        return ValidationStatus.VALID_WITH_WARNINGS
    return ValidationStatus.VALID


def cell_label(factor_a: str, level_a: str, factor_b: str, level_b: str) -> str:
    return f"{factor_a} {level_a} × {factor_b} {level_b}"


# ------------------------------------------------------------------ design rules
_INDEPENDENCE = {
    DesignType.INDEPENDENT_GROUPS: (
        "The design does not confirm that each unit was assigned independently and "
        "measured once; units are never assumed to be independent",
        "Confirm independence in the design, or wait for designs with repeated or "
        "nested measurements.",
    ),
    DesignType.TWO_FACTOR: (
        "The design does not confirm that each unit received its combination of levels "
        "independently and was measured once; units are never assumed to be independent",
        "Confirm independence in the design.",
    ),
    DesignType.PAIRED: (
        "The design does not confirm that the pairs are independent of one another; the two "
        "measurements within a pair are not independent, and pairs are never assumed to be",
        "Confirm that the pairs are independent of each other.",
    ),
    DesignType.MEASURED_VARIABLES: (
        "The design does not confirm that each unit was sampled or assigned independently "
        "and measured once on every variable; units are never assumed to be independent",
        "Confirm independence in the design, or wait for designs with repeated or nested "
        "measurements.",
    ),
    DesignType.REPEATED_MEASURES: (
        "The design does not confirm that the units are independent of one another; the "
        "measurements of one unit are not independent, and units are never assumed to be",
        "Confirm that each unit was assigned independently and that units do not influence "
        "one another.",
    ),
}
_FACTOR_COUNT = {
    DesignType.INDEPENDENT_GROUPS: 1,
    DesignType.PAIRED: 1,
    DesignType.TWO_FACTOR: 2,
    DesignType.MEASURED_VARIABLES: 0,
    DesignType.REPEATED_MEASURES: (1, 2),  # the times or conditions, then a treatment
}
_FACTOR_COUNT_TEXT = {
    DesignType.INDEPENDENT_GROUPS: "Independent-groups designs have exactly one factor",
    DesignType.PAIRED: "Paired designs have exactly one factor (the two conditions compared)",
    DesignType.TWO_FACTOR: "Two-factor designs have exactly two factors",
    DesignType.MEASURED_VARIABLES: "A measured-variables design has no factors: its "
    "variables are measured on each unit, not levels assigned to it",
    DesignType.REPEATED_MEASURES: "A repeated-measures design has the times or conditions "
    "at which each unit is measured, and at most one treatment that each unit receives",
}


def _expected_kinds(design: ExperimentDesign) -> list[FactorKind]:
    """The kind each factor must have, in order."""
    if design.design_type is DesignType.REPEATED_MEASURES:
        return [FactorKind.WITHIN_UNITS, FactorKind.BETWEEN_UNITS][: len(design.factors)]
    if design.pairing is PairingKind.SAME_UNIT:
        return [FactorKind.WITHIN_UNITS] * len(design.factors)
    return [FactorKind.BETWEEN_UNITS] * len(design.factors)


def _type_issues(design: ExperimentDesign) -> list[DesignIssue]:
    """Design type, factor count and kind, pairing; empty for an unknown type."""
    issues: list[DesignIssue] = []
    if design.design_type not in SUPPORTED_DESIGN_TYPES:
        return [
            error("unsupported_design_type", f"Design type {design.design_type!r} is not supported")
        ]
    statement, action = _INDEPENDENCE[design.design_type]
    if not design.independence_confirmed:
        issues.append(error("independence_not_confirmed", statement, action))
    if design.observations_per_unit != 1:
        issues.append(
            error(
                "unsupported_observations_per_unit",
                "Only one observation per unit per outcome is supported in this prototype",
            )
        )
    expected = _FACTOR_COUNT[design.design_type]
    allowed = expected if isinstance(expected, tuple) else (expected,)
    if len(design.factors) not in allowed:
        issues.append(
            error(
                "unsupported_factor_count",
                f"{_FACTOR_COUNT_TEXT[design.design_type]}; found {len(design.factors)}",
            )
        )
    if design.design_type is DesignType.PAIRED:
        if design.pairing is None:
            issues.append(
                error(
                    "pairing_not_declared",
                    "A paired design must say how the pairs are formed: the same unit measured "
                    "under both conditions, or two matched units",
                )
            )
        for factor in design.factors:
            if len(set(factor.levels)) > PAIR_LEVELS:
                issues.append(
                    error(
                        "paired_levels",
                        f"{factor.name}: a paired design compares exactly two conditions; found "
                        f"{len(set(factor.levels))} ({shown(list(factor.levels))})",
                        "Choose two conditions. More conditions on the same units need a "
                        "repeated-measures design.",
                    )
                )
    elif design.pairing is not None:
        issues.append(
            error(
                "unexpected_pairing",
                f"Only paired designs have a pairing; this is a "
                f"{DESIGN_TYPE_LABELS[design.design_type]} design",
            )
        )
    for factor, kind in zip(design.factors, _expected_kinds(design), strict=False):
        if factor.kind is not kind:
            issues.append(
                error(
                    "invalid_factor_kind",
                    f"{factor.name}: in this design every unit "
                    + (
                        "is measured under each level"
                        if kind is FactorKind.WITHIN_UNITS
                        else "receives exactly one level"
                    ),
                )
            )
    if design.pairing is not PairingKind.MATCHED_UNITS:
        with_pair = [u.label for u in design.units if u.pair is not None]
        if with_pair:
            issues.append(
                error(
                    "unexpected_pair",
                    f"{len(with_pair)} unit(s) name a pair, but only matched-pairs designs have "
                    f"pairs: {shown(with_pair)}",
                    units=tuple(with_pair[:EXAMPLES]),
                )
            )
    return issues


def _factor_issues(design: ExperimentDesign) -> tuple[list[DesignIssue], dict[str, set[str]]]:
    issues: list[DesignIssue] = []
    factor_levels: dict[str, set[str]] = {}
    for factor in design.factors:
        if _bad_name(factor.name) or factor.name in factor_levels:
            issues.append(
                error("invalid_factor", f"Factor name {factor.name!r} is invalid or repeated")
            )
            continue
        duplicates = sorted(lv for lv, n in Counter(factor.levels).items() if n > 1)
        if duplicates or any(_bad_name(lv) for lv in factor.levels):
            issues.append(
                error("invalid_levels", f"{factor.name}: levels must be named and distinct")
            )
        if len(set(factor.levels)) < 2:
            issues.append(
                error("too_few_levels", f"{factor.name}: a comparison needs at least two levels")
            )
        if factor.reference_level is not None and factor.reference_level not in factor.levels:
            issues.append(
                error(
                    "unknown_reference_level",
                    f"{factor.name}: reference level {factor.reference_level!r} is not a level",
                )
            )
        factor_levels[factor.name] = set(factor.levels)
    return issues, factor_levels


def _unit_issues(design: ExperimentDesign) -> list[DesignIssue]:
    issues: list[DesignIssue] = []
    if not design.units:
        issues.append(error("no_units", "The design declares no experimental units"))
    labels = Counter(u.label for u in design.units)
    repeated = sorted(label for label, n in labels.items() if n > 1)
    if repeated:
        issues.append(
            error(
                "duplicate_unit_id",
                f"Unit identifiers must be unique; repeated: {shown(repeated)}",
                "Give every experimental unit its own identifier.",
                units=tuple(repeated[:EXAMPLES]),
            )
        )
    if any(text_value(u.label) is None for u in design.units):
        issues.append(error("missing_unit_id", "A declared unit has no identifier"))
    return issues


def _assignment_issues(
    design: ExperimentDesign, factor_levels: dict[str, set[str]]
) -> list[DesignIssue]:
    issues: list[DesignIssue] = []
    kinds = {f.name: f.kind for f in design.factors}
    unassigned: dict[str, list[str]] = defaultdict(list)
    conflicting: list[str] = []
    duplicated: list[str] = []
    incomplete: dict[str, list[str]] = defaultdict(list)
    unknown: dict[str, list[str]] = defaultdict(list)
    for unit in design.units:
        per_factor: dict[str, list[str]] = defaultdict(list)
        for factor, level in unit.assignments:
            if factor not in factor_levels:
                unknown[f"factor {factor!r}"].append(unit.label)
            elif level not in factor_levels[factor]:
                unknown[f"{factor} level {level!r}"].append(unit.label)
            per_factor[factor].append(level)
        for factor in factor_levels:
            levels = per_factor.get(factor, [])
            if kinds[factor] is FactorKind.WITHIN_UNITS:
                if len(levels) != len(set(levels)):
                    duplicated.append(unit.label)
                elif set(levels) != factor_levels[factor]:
                    incomplete[factor].append(unit.label)
            elif not levels:
                unassigned[factor].append(unit.label)
            elif len(set(levels)) > 1:
                conflicting.append(unit.label)
            elif len(levels) > 1:
                duplicated.append(unit.label)
    for factor, units in unassigned.items():
        issues.append(
            error(
                "unassigned_unit",
                f"{len(units)} unit(s) have no {factor} assignment: {shown(units)}",
                "Assign every unit to one level.",
                units=tuple(units[:EXAMPLES]),
            )
        )
    for factor, units in incomplete.items():
        issues.append(
            error(
                "incomplete_within_assignment",
                f"{len(units)} unit(s) are not declared under every level of {factor}: "
                f"{shown(units)}",
                "In a same-unit paired design every unit is measured under both conditions; "
                "a unit measured once is reported when the data are validated.",
                units=tuple(units[:EXAMPLES]),
            )
        )
    if conflicting:
        issues.append(
            error(
                "conflicting_assignment",
                f"{len(conflicting)} unit(s) are assigned to more than one level of the same "
                f"factor: {shown(conflicting)}",
                "Each unit receives exactly one level of a between-unit factor.",
                units=tuple(conflicting[:EXAMPLES]),
            )
        )
    if duplicated:
        issues.append(
            error(
                "duplicate_assignment",
                f"{len(duplicated)} unit(s) have the same assignment recorded twice: "
                f"{shown(duplicated)}",
                units=tuple(duplicated[:EXAMPLES]),
            )
        )
    for what, units in unknown.items():
        issues.append(
            error(
                "unknown_level",
                f"{len(units)} unit(s) are assigned to an undeclared {what}: {shown(units)}",
                "Declare the level or correct the assignment.",
                units=tuple(units[:EXAMPLES]),
            )
        )
    return issues


def _group_balance(design: ExperimentDesign, only: str | None = None) -> list[DesignIssue]:
    """Empty, single-unit and unequal groups of each factor (or of factor ``only``)."""
    issues: list[DesignIssue] = []
    for factor, counts in design.level_counts().items():
        if only is not None and factor != only:
            continue
        empty = [lv for lv, n in counts.items() if n == 0]
        if empty:
            issues.append(
                warning(
                    "empty_level",
                    f"{factor}: no units are assigned to {shown(empty)}",
                    level=empty[0],
                )
            )
        single = [lv for lv, n in counts.items() if n == 1]
        if single:
            issues.append(
                warning(
                    "single_unit_level",
                    f"{factor}: only one unit in {shown(single)}; within-group variation "
                    "cannot be estimated from one unit",
                    level=single[0],
                )
            )
        if len({n for n in counts.values() if n > 0}) > 1:
            issues.append(
                warning(
                    "unbalanced_design",
                    f"{factor}: groups have different numbers of units ("
                    + ", ".join(f"{lv} {n}" for lv, n in counts.items())
                    + "); this is allowed, but the analysis must account for it",
                )
            )
    return issues


def _cell_balance(design: ExperimentDesign) -> list[DesignIssue]:
    if len(design.factors) != 2:
        return []
    a, b = design.factors
    issues: list[DesignIssue] = []
    counts = design.cell_counts()
    cells = [(la, lb, n) for la, row in counts.items() for lb, n in row.items()]
    empty = [cell_label(a.name, la, b.name, lb) for la, lb, n in cells if n == 0]
    if empty:
        issues.append(
            error(
                "not_crossed",
                f"{len(empty)} combination(s) of levels have no units: {shown(empty)}; the two "
                "factors are not fully crossed",
                "Every level of one factor must occur with every level of the other. Correct the "
                "assignments, or remove a level that has no units.",
            )
        )
    single = [cell_label(a.name, la, b.name, lb) for la, lb, n in cells if n == 1]
    if single:
        issues.append(
            warning(
                "single_unit_cell",
                f"Only one unit in {shown(single)}; variation within that combination cannot "
                "be estimated from one unit",
            )
        )
    if len({n for _, _, n in cells if n > 0}) > 1:
        issues.append(
            warning(
                "unbalanced_cells",
                "Combinations have different numbers of units ("
                + ", ".join(f"{cell_label(a.name, la, b.name, lb)} {n}" for la, lb, n in cells)
                + "); this is allowed, but the analysis must account for it",
            )
        )
    return issues


def _pair_structure(design: ExperimentDesign) -> list[DesignIssue]:
    issues: list[DesignIssue] = []
    if design.pairing is PairingKind.MATCHED_UNITS:
        without = [u.label for u in design.units if text_value(u.pair) is None]
        if without:
            issues.append(
                error(
                    "missing_pair",
                    f"{len(without)} unit(s) belong to no pair: {shown(without)}",
                    "In a matched-pairs design every unit belongs to exactly one pair.",
                    units=tuple(without[:EXAMPLES]),
                )
            )
        factor = design.factors[0].name if design.factors else None
        sizes: list[str] = []
        repeated: list[str] = []
        for pair, units in design.pairs().items():
            if len(units) != PAIR_LEVELS:
                sizes.append(f"{pair} ({len(units)})")
                continue
            levels = [dict(u.assignments).get(factor or "") for u in units]
            if levels[0] == levels[1]:
                repeated.append(f"{pair} (both {levels[0]})")
        if sizes:
            issues.append(
                error(
                    "pair_size",
                    f"{len(sizes)} pair(s) do not have exactly two units: {shown(sizes)}",
                    "A matched pair is two units, one under each condition. Correct the pair "
                    "identifiers; a unit lost from a pair is reported when the data are "
                    "validated.",
                )
            )
        if repeated:
            issues.append(
                error(
                    "pair_level_repeated",
                    f"{len(repeated)} pair(s) have both units under the same condition: "
                    f"{shown(repeated)}",
                    "Each pair has one unit under each of the two conditions.",
                )
            )
    if design.independent_units == 1:
        issues.append(
            warning(
                "single_pair",
                "The design has only one pair; variation between pairs cannot be estimated",
            )
        )
    return issues


def _repeated_structure(design: ExperimentDesign) -> list[DesignIssue]:
    """The treatment groups, when there is a treatment, and at least two units."""
    issues: list[DesignIssue] = []
    if len(design.factors) == 2:
        issues += _group_balance(design, only=design.factors[1].name)
    if len(design.units) == 1:
        issues.append(
            warning(
                "single_unit",
                "The design has only one unit; variation between units cannot be estimated",
            )
        )
    return issues


def validate_design(design: ExperimentDesign) -> list[DesignIssue]:
    """Checks that need no data: structure, identifiers, assignments, balance."""
    issues: list[DesignIssue] = []
    if _bad_name(design.name):
        issues.append(error("invalid_name", "The experiment needs a name without line breaks"))
    issues += _type_issues(design)
    factor_issues, factor_levels = _factor_issues(design)
    issues += factor_issues
    issues += _unit_issues(design)
    issues += _assignment_issues(design, factor_levels)
    if design.design_type is DesignType.INDEPENDENT_GROUPS:
        issues += _group_balance(design)
    elif design.design_type is DesignType.TWO_FACTOR:
        issues += _cell_balance(design)
    elif design.design_type is DesignType.PAIRED:
        issues += _pair_structure(design)
    elif design.design_type is DesignType.REPEATED_MEASURES:
        issues += _repeated_structure(design)
    return issues


# ------------------------------------------------------------------ mapping rules
def validate_mapping(
    design: ExperimentDesign,
    mapping: DatasetMapping,
    columns: Sequence[ColumnInfo],
    column_versions: Mapping[str, str],
) -> list[DesignIssue]:
    """Check that every design variable maps to a column of the mapped dataset version.

    ``column_versions`` gives the dataset version that owns each referenced column ID.
    """
    issues: list[DesignIssue] = []
    by_id = {c.column_id: c for c in columns}
    used = Counter(column for column, _, _ in mapping.column_roles())
    for column, count in used.items():
        if count > 1:
            name = by_id[column].name if column in by_id else column
            issues.append(
                error("column_mapped_twice", f"Column {name!r} is mapped to more than one role")
            )
    for column, _role, _factor in mapping.column_roles():
        owner = column_versions.get(column)
        if owner is None:
            issues.append(error("unknown_column", f"Mapped column {column!r} does not exist"))
        elif owner != mapping.dataset_version_id or column not in by_id:
            issues.append(
                error(
                    "inconsistent_link",
                    f"Mapped column {column!r} belongs to a different dataset version",
                    "Map columns of the dataset version being validated.",
                )
            )
    factors = dict(mapping.factor_columns)
    for factor in design.factors:
        if factor.name not in factors:
            issues.append(
                error("missing_factor_mapping", f"No column is mapped to factor {factor.name!r}")
            )
    for factor in factors:
        if factor not in {f.name for f in design.factors}:
            issues.append(error("unknown_factor", f"Mapped factor {factor!r} is not in the design"))
    matched = design.pairing is PairingKind.MATCHED_UNITS
    if matched and mapping.pair_column_id is None:
        issues.append(
            error(
                "missing_pair_mapping",
                "No column is mapped to the pair identifier of this matched-pairs design",
            )
        )
    if not matched and mapping.pair_column_id is not None:
        issues.append(
            error(
                "unexpected_pair_column",
                "A pair column is mapped, but only matched-pairs designs have pairs",
            )
        )
    measured = design.design_type is DesignType.MEASURED_VARIABLES
    if not mapping.outcome_column_ids:
        issues.append(error("no_outcome", "No outcome column is mapped"))
    if issues:
        return issues

    unit_column = by_id[mapping.unit_column_id]
    if unit_column.data_type is not DataType.STRING:
        issues.append(
            warning(
                "unit_ids_not_text",
                f"Unit identifiers in {unit_column.name!r} are stored as numbers; leading zeros "
                "may have been lost at import",
                "Re-import the column as text with the experimental-unit ID role.",
                column=unit_column.name,
            )
        )
    if unit_column.role is not None and unit_column.role not in IDENTIFIER_ROLES:
        issues.append(
            warning(
                "column_role_mismatch",
                f"{unit_column.name!r} is mapped as the unit identifier but was imported with the "
                f"role {unit_column.role}",
                column=unit_column.name,
            )
        )
    if mapping.pair_column_id is not None:
        pair_column = by_id[mapping.pair_column_id]
        if pair_column.role in {ColumnRole.OUTCOME, ColumnRole.GROUP}:
            issues.append(
                warning(
                    "column_role_mismatch",
                    f"{pair_column.name!r} is mapped as the pair identifier but was imported "
                    f"with the role {pair_column.role}",
                    column=pair_column.name,
                )
            )
    for column_id in mapping.outcome_column_ids:
        column = by_id[column_id]
        if measured and column.data_type not in NUMERIC_TYPES:
            issues.append(
                error(
                    "variable_not_numeric",
                    f"Variable {column.name!r} is stored as {column.data_type}; correlation "
                    "and regression need numeric variables",
                    "Map numeric columns only, or re-import the column as a number.",
                    column=column.name,
                )
            )
        elif column.data_type not in NUMERIC_TYPES:
            issues.append(
                warning(
                    "outcome_not_numeric",
                    f"Outcome {column.name!r} is stored as {column.data_type}; comparisons of "
                    "group means need a numeric outcome",
                    column=column.name,
                )
            )
        if column.role in IDENTIFIER_ROLES or column.role is ColumnRole.GROUP:
            issues.append(
                warning(
                    "column_role_mismatch",
                    f"{column.name!r} is mapped as an outcome but was imported with the role "
                    f"{column.role}",
                    column=column.name,
                )
            )
    return issues


@dataclass(frozen=True)
class ExperimentInfo:
    experiment_id: str
    design: ExperimentDesign
    created_at: str
    unit_ids: dict[str, str] = field(default_factory=dict)  # label -> unit_id
    # (factor, level) -> condition_id; levels are unique per factor, not per experiment
    condition_ids: dict[tuple[str, str], str] = field(default_factory=dict)


@dataclass(frozen=True)
class MappingInfo:
    mapping_id: str
    experiment_id: str
    mapping: DatasetMapping
    created_at: str


@dataclass(frozen=True)
class StoredValidation:
    validation_id: str
    experiment_id: str
    mapping_id: str
    dataset_version_id: str
    validation: DesignValidation
    created_at: str
