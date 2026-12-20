"""Two-way ANOVA: configuration, input checks and results (M5, ADR-021).

Standard library only; R does the calculation. Two crossed between-unit factors A and B,
one row per experimental unit, every combination of levels (cell) with at least two units.
The model is ``response ~ A + B + A:B`` fitted by least squares.

Sums of squares, chosen before the run and recorded:

* Type II (preselected): each main effect adjusted for the other main effect, the
  interaction adjusted for both. A main-effect test does not depend on how the other factor
  is coded.
* Type III: each term adjusted for every other term, with sum-to-zero coding.

With equal cell sizes both give the same table. With unequal sizes they test different
hypotheses about the main effects; the interaction test is the same. No reviewed source in
the catalogue covers this choice yet (ADR-021 records the gap and asks for review).
"""

from __future__ import annotations

import dataclasses
import math
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from pyr_stateplot.domain.analysis import (
    AnalysisIssue,
    AnalysisMethod,
    Diagnostic,
    check_grouped_rows,
)
from pyr_stateplot.domain.project import Severity

FAMILY = "two_way_anova"
TWO_WAY_CONFIGURATION_VERSION = 1
TERMS = ("factor_a", "factor_b", "interaction")
TWO_WAY_REFERENCES = ("steiger-2004", "lazic-2010", "wasserstein-lazar-2016-asa")


class SumsOfSquares(StrEnum):
    TYPE_II = "type_ii"
    TYPE_III = "type_iii"


SS_LABELS = {SumsOfSquares.TYPE_II: "Type II", SumsOfSquares.TYPE_III: "Type III"}
SS_DESCRIPTIONS = {
    SumsOfSquares.TYPE_II: (
        "Type II sums of squares: each main effect adjusted for the other main effect, the "
        "interaction adjusted for both main effects; a main-effect test does not depend on "
        "how the other factor is coded"
    ),
    SumsOfSquares.TYPE_III: (
        "Type III sums of squares: each term adjusted for all other terms, including the "
        "interaction, with sum-to-zero coding of both factors"
    ),
}
METHOD_DESCRIPTION = (
    "Two-way ANOVA (linear model response ~ A + B + A:B, fitted by R stats::lm.fit): "
    "F tests for the two main effects and "
    "their interaction against the residual mean square; one row per experimental unit, at "
    "least two units in every combination of levels. Equal variances in all cells are "
    "assumed; there is no Welch version"
)
EFFECT_DESCRIPTION = (
    "Partial eta squared for each term, SS(term) / (SS(term) + SS(residual)), with an "
    "interval from the noncentral F distribution (the method used for one-way eta squared)"
)
INTERACTION_NOTE = (
    "Each main effect averages over the levels of the other factor. When the effect of one "
    "factor differs between levels of the other (an interaction), look at the cell means "
    "before interpreting a main effect."
)


def _error(code: str, message: str, action: str | None = None) -> AnalysisIssue:
    return AnalysisIssue(Severity.ERROR, code, message, action)


def cell_label(level_a: str, level_b: str) -> str:
    return f"{level_a} × {level_b}"


@dataclass(frozen=True)
class TwoWayConfiguration:
    """What a two-way ANOVA analyses and how; stored with every revision."""

    experiment_id: str
    dataset_version_id: str
    mapping_id: str
    unit_column_id: str
    factor_a: str
    factor_a_column_id: str
    levels_a: tuple[str, ...]
    factor_b: str
    factor_b_column_id: str
    levels_b: tuple[str, ...]
    outcome_column_id: str
    reference_a: str | None = None
    reference_b: str | None = None
    alpha: float = 0.05
    sums_of_squares: SumsOfSquares = SumsOfSquares.TYPE_II
    method: AnalysisMethod = AnalysisMethod.TWO_WAY_ANOVA

    @property
    def welch(self) -> bool:  # read by views shared with one-way ANOVA; never true here
        return False

    @property
    def factor_name(self) -> str:
        return f"{self.factor_a} and {self.factor_b}"

    @property
    def levels(self) -> tuple[str, ...]:
        """Every cell, A varying slowest (the order of the result's cell summaries)."""
        return tuple(cell_label(a, b) for a in self.levels_a for b in self.levels_b)

    def term_label(self, term: str) -> str:
        return {
            "factor_a": self.factor_a,
            "factor_b": self.factor_b,
            "interaction": f"{self.factor_a} × {self.factor_b}",
        }.get(term, term)

    def to_dict(self) -> dict[str, Any]:
        return {
            "family": FAMILY,
            "configuration_version": TWO_WAY_CONFIGURATION_VERSION,
            "method": str(self.method),
            "experiment_id": self.experiment_id,
            "dataset_version_id": self.dataset_version_id,
            "mapping_id": self.mapping_id,
            "columns": {
                "experimental_unit": self.unit_column_id,
                "factor_a": self.factor_a_column_id,
                "factor_b": self.factor_b_column_id,
                "outcome": self.outcome_column_id,
            },
            "factors": [
                {
                    "name": self.factor_a,
                    "levels": list(self.levels_a),
                    "reference_level": self.reference_a,
                },
                {
                    "name": self.factor_b,
                    "levels": list(self.levels_b),
                    "reference_level": self.reference_b,
                },
            ],  # fmt: skip
            "alpha": self.alpha,
            "sums_of_squares": str(self.sums_of_squares),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> TwoWayConfiguration:
        columns = data["columns"]
        a, b = data["factors"]
        return cls(
            experiment_id=data["experiment_id"],
            dataset_version_id=data["dataset_version_id"],
            mapping_id=data["mapping_id"],
            unit_column_id=columns["experimental_unit"],
            factor_a=a["name"],
            factor_a_column_id=columns["factor_a"],
            levels_a=tuple(a["levels"]),
            factor_b=b["name"],
            factor_b_column_id=columns["factor_b"],
            levels_b=tuple(b["levels"]),
            outcome_column_id=columns["outcome"],
            reference_a=a.get("reference_level"),
            reference_b=b.get("reference_level"),
            alpha=data["alpha"],
            sums_of_squares=SumsOfSquares(data["sums_of_squares"]),
        )


def validate_two_way_configuration(config: TwoWayConfiguration) -> list[AnalysisIssue]:
    issues = []
    if not (isinstance(config.alpha, float | int) and 0 < float(config.alpha) <= 0.5):
        issues.append(_error("invalid_alpha", "alpha must be between 0 and 0.5"))
    for name, levels, reference in (
        (config.factor_a, config.levels_a, config.reference_a),
        (config.factor_b, config.levels_b, config.reference_b),
    ):
        if len(levels) < 2 or len(set(levels)) != len(levels):
            issues.append(_error("invalid_levels", f"{name} needs at least two distinct levels"))
        if reference is not None and reference not in levels:
            issues.append(_error("invalid_reference", f"The reference level of {name} is unknown"))
    if config.factor_a == config.factor_b:
        issues.append(_error("invalid_factors", "The two factors must be different"))
    if len(set(config.levels)) != len(config.levels_a) * len(config.levels_b):
        issues.append(_error("ambiguous_cells", "Level names combine into ambiguous cell names"))
    return issues


@dataclass(frozen=True)
class TwoWayInput:
    """One row per experimental unit, as sent to R."""

    unit_ids: tuple[str, ...]
    levels_a: tuple[str, ...]
    levels_b: tuple[str, ...]
    values: tuple[float, ...]


def check_two_way_input(
    config: TwoWayConfiguration,
    unit_values: Sequence[object],
    a_values: Sequence[object],
    b_values: Sequence[object],
    outcome_values: Sequence[object],
) -> tuple[list[AnalysisIssue], TwoWayInput | None]:
    """The one-way rules applied to the cells: one row per unit, declared levels, a finite
    outcome for every unit, at least two units in every cell. Refuses, never drops."""
    issues = validate_two_way_configuration(config)
    if any(i.severity is Severity.ERROR for i in issues):
        return issues, None
    cells = {cell_label(a, b): (a, b) for a in config.levels_a for b in config.levels_b}

    def text(value: object) -> str | None:
        shown = None if value is None else str(value)
        return shown if shown and shown.strip() else None

    declared = set(cells.values())
    labels: list[str | None] = []
    for raw_a, raw_b in zip(a_values, b_values, strict=True):
        a, b = text(raw_a), text(raw_b)
        if a is None or b is None:
            labels.append(None)
            continue
        label = cell_label(a, b)
        # An undeclared pair must never take the label of a declared combination
        # (levels "x × y" and "z" against "x" and "y × z"): it is reported as unknown.
        while (a, b) not in declared and label in cells:
            label += " (not in the design)"
        labels.append(label)
    issues, data = check_grouped_rows(tuple(cells), unit_values, labels, outcome_values, issues)
    issues = [_as_cells(i, config) for i in issues]
    if data is None or any(i.severity is Severity.ERROR for i in issues):
        return issues, None
    return issues, TwoWayInput(
        data.unit_ids,
        tuple(cells[g][0] for g in data.groups),
        tuple(cells[g][1] for g in data.groups),
        data.values,
    )


_CELL_WORDING = {
    "missing_group": ("Units without a group value", "Units without a value for {a} or {b}"),
    "unknown_group": ("Group values not in the design", "Combinations not in the design"),
    "empty_group": (
        "Group(s) with no experimental units",
        "Combination(s) of levels with no units",
    ),
    "insufficient_observations": (
        "Group(s) with a single experimental unit",
        "Combination(s) of levels with a single unit",
    ),
}


def _as_cells(issue: AnalysisIssue, config: TwoWayConfiguration) -> AnalysisIssue:
    """The shared one-way checks speak of groups; here a group is a combination of levels."""
    if issue.code not in _CELL_WORDING:
        return issue
    old, new = _CELL_WORDING[issue.code]
    message = issue.message.replace(old, new.format(a=config.factor_a, b=config.factor_b))
    message = message.replace("per group", "per combination of levels").replace(
        "within-group", "within-combination"
    )
    return dataclasses.replace(issue, message=message)


# ----------------------------------------------------------------------- results
@dataclass(frozen=True)
class TermTest:
    term: str  # factor_a, factor_b or interaction
    df: int
    sum_sq: float
    mean_sq: float
    f: float
    p_value: float


@dataclass(frozen=True)
class Residual:
    df: int
    sum_sq: float
    mean_sq: float


@dataclass(frozen=True)
class CellSummary:
    level_a: str
    level_b: str
    n: int
    mean: float
    sd: float
    ci_lower: float
    ci_upper: float
    conf_level: float

    @property
    def group(self) -> str:
        return cell_label(self.level_a, self.level_b)


@dataclass(frozen=True)
class TermEffect:
    term: str
    name: str  # partial_eta_squared
    value: float
    ci_lower: float | None
    ci_upper: float | None
    conf_level: float
    basis: str


@dataclass(frozen=True)
class TwoWayResult:
    method: AnalysisMethod
    n_total: int
    experimental_units: int
    sums_of_squares: SumsOfSquares
    balanced: bool
    terms: tuple[TermTest, ...]
    residual: Residual
    cell_summaries: tuple[CellSummary, ...]
    effect_sizes: tuple[TermEffect, ...]
    diagnostics: tuple[Diagnostic, ...]
    warnings: tuple[str, ...]
    environment: dict[str, Any] = field(default_factory=dict)
    model: dict[str, Any] = field(default_factory=dict)

    @property
    def comparisons(self) -> tuple[()]:  # read by views shared with one-way ANOVA
        return ()

    @property
    def group_summaries(self) -> tuple[CellSummary, ...]:
        return self.cell_summaries

    def term(self, name: str) -> TermTest | None:
        return next((t for t in self.terms if t.term == name), None)

    def effect(self, term: str) -> TermEffect | None:
        return next((e for e in self.effect_sizes if e.term == term), None)

    def to_dict(self) -> dict[str, Any]:
        return {
            "family": FAMILY,
            "method": str(self.method),
            "sample_information": {
                "n_total": self.n_total,
                "experimental_units": self.experimental_units,
                "balanced": self.balanced,
            },
            "sums_of_squares": str(self.sums_of_squares),
            "terms": [t.__dict__ for t in self.terms],
            "residual": self.residual.__dict__,
            "cell_summaries": [c.__dict__ for c in self.cell_summaries],
            "effect_sizes": [e.__dict__ for e in self.effect_sizes],
            "diagnostics": [{**d.__dict__, "df": list(d.df)} for d in self.diagnostics],
            "warnings": list(self.warnings),
            "environment": self.environment,
            "model": self.model,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> TwoWayResult:
        sample = data["sample_information"]
        return cls(
            method=AnalysisMethod(data["method"]),
            n_total=sample["n_total"],
            experimental_units=sample["experimental_units"],
            sums_of_squares=SumsOfSquares(data["sums_of_squares"]),
            balanced=sample["balanced"],
            terms=tuple(TermTest(**t) for t in data["terms"]),
            residual=Residual(**data["residual"]),
            cell_summaries=tuple(CellSummary(**c) for c in data["cell_summaries"]),
            effect_sizes=tuple(TermEffect(**e) for e in data["effect_sizes"]),
            diagnostics=tuple(
                Diagnostic(**{**d, "df": tuple(d["df"])}) for d in data["diagnostics"]
            ),
            warnings=tuple(data["warnings"]),
            environment=dict(data.get("environment", {})),
            model=dict(data.get("model", {})),
        )


def check_two_way_consistency(
    config: TwoWayConfiguration, data: TwoWayInput, result: TwoWayResult
) -> list[str]:
    """Problems in an engine result that would make it untrustworthy (never repaired)."""
    problems: list[str] = []
    n = len(data.values)
    a, b = len(config.levels_a), len(config.levels_b)
    counts = Counter(zip(data.levels_a, data.levels_b, strict=True))
    if result.method is not AnalysisMethod.TWO_WAY_ANOVA:
        problems.append(f"the result is for {result.method}")
    if (result.n_total, result.experimental_units) != (n, n):
        problems.append(f"sample information does not match the {n} units sent")
    if result.sums_of_squares is not config.sums_of_squares:
        problems.append("the sums of squares are not the type chosen")
    if result.balanced != (len(set(counts.values())) == 1):
        problems.append("the balance of the design is misreported")
    expected_df = {"factor_a": a - 1, "factor_b": b - 1, "interaction": (a - 1) * (b - 1)}
    if {t.term: t.df for t in result.terms} != expected_df or len(result.terms) != 3:
        problems.append(f"term degrees of freedom should be {expected_df}")
    if result.residual.df != n - a * b:
        problems.append(f"residual degrees of freedom should be {n - a * b}")
    cells = [(c.level_a, c.level_b) for c in result.cell_summaries]
    if cells != [(la, lb) for la in config.levels_a for lb in config.levels_b]:
        problems.append("cell summaries do not follow the configured levels")
    elif any(c.n != counts[(c.level_a, c.level_b)] for c in result.cell_summaries):
        problems.append("cell sizes in the result do not match the input")
    numbers = [result.residual.sum_sq, result.residual.mean_sq]
    numbers += [x for t in result.terms for x in (t.sum_sq, t.mean_sq, t.f, t.p_value)]
    if not all(math.isfinite(x) for x in numbers):
        problems.append("non-finite values in the result")
    for t in result.terms:
        if not 0 <= t.p_value <= 1:
            problems.append(f"p-value of {t.term} outside [0, 1]")
        if t.sum_sq < -1e-9 * max(1.0, abs(result.residual.sum_sq)):
            problems.append(f"negative sum of squares for {t.term}")
        if result.residual.mean_sq > 0 and not math.isclose(
            t.f, t.mean_sq / result.residual.mean_sq, rel_tol=1e-9, abs_tol=1e-12
        ):
            problems.append(f"F of {t.term} is not its mean square over the residual one")
    if sorted(e.term for e in result.effect_sizes) != sorted(TERMS):
        problems.append("one partial eta squared per term is expected")
    for e in result.effect_sizes:
        if not -1e-12 <= e.value <= 1 + 1e-12:
            problems.append(f"partial eta squared of {e.term} outside [0, 1]")
        if abs(e.conf_level - (1 - config.alpha)) > 1e-12:
            problems.append("confidence level does not match alpha")
    return problems
