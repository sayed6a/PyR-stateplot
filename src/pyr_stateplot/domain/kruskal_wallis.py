"""Kruskal-Wallis test with Dunn's comparisons: configuration, input checks, results
(M5 slice 3, ADR-022). Standard library only; R does the calculation.

* Test (kruskal-wallis-1952): all values are ranked together, tied values get their mean
  rank, and H is divided by the tie correction 1 - sum(t^3 - t) / (N^3 - N). The p-value
  is exact when there are at most ``EXACT_MAX_ASSIGNMENTS`` ways to assign the N units to
  groups of the observed sizes: the proportion of those assignments of the observed ranks
  whose H is at least the observed H (kruskal-wallis-1952, section 6, computes its exact
  probabilities by this enumeration; with ties the mean ranks are permuted, which makes
  the p-value exact given the ties). Otherwise it comes from the chi-squared approximation
  with k - 1 df (R ``stats::kruskal.test``). The rule depends only on the group sizes, is
  fixed before the run, and both p-values are stored when both exist. H tests whether the
  groups come from the same distribution; it reads as a difference in location only if
  the distributions have the same shape.
* Comparisons: Dunn's z for every pair of groups, from the mean ranks of the joint ranking
  with the tie-corrected variance (N(N + 1) / 12 - sum(t^3 - t) / (12 (N - 1))) (1/n_a +
  1/n_b), two-sided normal p-values adjusted with Holm's procedure (holm-1979) over all
  k(k - 1)/2 pairs. Holm gives no confidence intervals, so none are reported. Dunn (1964)
  is not yet in the reviewed catalogue (ADR-022 records the gap).
* Effect size: epsilon squared, H / (N - 1), descriptive and without an interval (its
  source is a recorded gap too).
* One row per experimental unit, every unit independent, at least three groups (two groups
  belong to the Mann-Whitney test, which has exact p-values and a shift estimate).
"""

from __future__ import annotations

import dataclasses
import math
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from pyr_stateplot.domain.analysis import (
    AnalysisIssue,
    AnalysisMethod,
    AnovaInput,
    Diagnostic,
    check_grouped_rows,
)
from pyr_stateplot.domain.project import Severity

FAMILY = "kruskal_wallis"
KW_CONFIGURATION_VERSION = 1
KW_REFERENCES = (
    "kruskal-wallis-1952",
    "holm-1979",
    "lazic-2010",
    "wasserstein-lazar-2016-asa",
)
POSTHOC_DUNN = "dunn"
ADJUSTMENT_HOLM = "holm"
SMALL_GROUP = 5  # Kruskal and Wallis (1952) tabulate exact values for groups of up to five
# Exact p-values are computed when N! / prod(n_i!) is at most this. Measured on the
# development Mac (battery, Low Power Mode): at most about 17 s (six groups of two), and
# under 3 s for every other tested size at the limit (ADR-022).
EXACT_MAX_ASSIGNMENTS = 10_000_000
P_EXACT = "exact_permutation"
P_CHI_SQUARED = "chi_squared_approximation"

METHOD_DESCRIPTION = (
    "Kruskal–Wallis test (kruskal-wallis-1952; R stats::kruskal.test): all values ranked "
    "together, tied values given their mean rank and H divided by the tie correction; "
    "p-value exact when there are at most 10,000,000 ways to assign the units to groups of "
    "these sizes (the share of all assignments of the observed ranks with H at least as "
    "large; exact given the ties), otherwise from the chi-squared approximation with k − 1 "
    "df, which is always reported as well; one row per experimental unit. It tests "
    "whether the groups come from the same distribution, and reads as a difference in "
    "location only if the distributions have the same shape"
)
POSTHOC_DESCRIPTION = (
    "Dunn's comparisons of all pairs of groups: the difference in mean ranks from the joint "
    "ranking, z with the tie-corrected variance, two-sided p-values adjusted with Holm's "
    "procedure (holm-1979) for all k(k − 1)/2 pairs; Holm's procedure gives no confidence "
    "intervals, so none are reported"
)
EFFECT_DESCRIPTION = "epsilon squared, H / (N − 1), descriptive and without an interval"
SMALL_GROUP_NOTE = (
    "The chi-squared approximation can be inaccurate when groups are small, and these "
    "group sizes allow too many assignments for the exact p-value"
)


def assignments(sizes: Sequence[int]) -> int:
    """N! / prod(n_i!): the distinct ways to assign N units to groups of these sizes."""
    total, count = 0, 1
    for n in sizes:
        total += n
        count *= math.comb(total, n)
    return count


def exact_p_available(sizes: Sequence[int]) -> bool:
    return assignments(sizes) <= EXACT_MAX_ASSIGNMENTS


def _error(code: str, message: str, action: str | None = None) -> AnalysisIssue:
    return AnalysisIssue(Severity.ERROR, code, message, action)


@dataclass(frozen=True)
class KruskalWallisConfiguration:
    """What a Kruskal-Wallis analysis compares and how; stored with every revision."""

    experiment_id: str
    dataset_version_id: str
    mapping_id: str
    unit_column_id: str
    factor_name: str
    group_column_id: str
    outcome_column_id: str
    levels: tuple[str, ...]  # analysis order, reference level first
    reference_level: str | None = None
    alpha: float = 0.05  # recorded for the report; no interval or decision uses it
    posthoc: str = POSTHOC_DUNN
    p_adjustment: str = ADJUSTMENT_HOLM
    method: AnalysisMethod = AnalysisMethod.KRUSKAL_WALLIS

    @property
    def welch(self) -> bool:  # read by views shared with one-way ANOVA; never true here
        return False

    def to_dict(self) -> dict[str, Any]:
        return {
            "family": FAMILY,
            "configuration_version": KW_CONFIGURATION_VERSION,
            "method": str(self.method),
            "method_description": METHOD_DESCRIPTION,
            "posthoc": self.posthoc,
            "posthoc_description": POSTHOC_DESCRIPTION,
            "p_adjustment": self.p_adjustment,
            "effect_sizes": EFFECT_DESCRIPTION,
            "alpha": self.alpha,
            "experiment_id": self.experiment_id,
            "dataset_version_id": self.dataset_version_id,
            "mapping_id": self.mapping_id,
            "columns": {
                "experimental_unit": self.unit_column_id,
                "group": self.group_column_id,
                "outcome": self.outcome_column_id,
            },
            "factor_name": self.factor_name,
            "levels": list(self.levels),
            "reference_level": self.reference_level,
            "references": list(KW_REFERENCES),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> KruskalWallisConfiguration:
        columns = data["columns"]
        return cls(
            experiment_id=data["experiment_id"],
            dataset_version_id=data["dataset_version_id"],
            mapping_id=data["mapping_id"],
            unit_column_id=columns["experimental_unit"],
            factor_name=data["factor_name"],
            group_column_id=columns["group"],
            outcome_column_id=columns["outcome"],
            levels=tuple(data["levels"]),
            reference_level=data.get("reference_level"),
            alpha=data["alpha"],
            posthoc=data["posthoc"],
            p_adjustment=data["p_adjustment"],
            method=AnalysisMethod(data["method"]),
        )


def validate_kw_configuration(config: KruskalWallisConfiguration) -> list[AnalysisIssue]:
    issues = []
    if not (isinstance(config.alpha, float | int) and 0 < float(config.alpha) <= 0.5):
        issues.append(_error("invalid_alpha", "alpha must be between 0 and 0.5"))
    if len(set(config.levels)) != len(config.levels) or len(config.levels) < 2:
        issues.append(_error("invalid_levels", "At least two distinct group levels are needed"))
    elif len(config.levels) == 2:
        issues.append(
            _error(
                "two_levels",
                "This factor has two levels. With two groups the Kruskal–Wallis test only "
                "approximates the Mann–Whitney test",
                "Use Compare Two Groups with the Mann–Whitney test, which gives exact "
                "p-values and a shift estimate with its interval.",
            )
        )
    if config.reference_level is not None and config.reference_level not in config.levels:
        issues.append(_error("invalid_reference", "The reference level is unknown"))
    if (config.posthoc, config.p_adjustment) != (POSTHOC_DUNN, ADJUSTMENT_HOLM):
        issues.append(
            _error("invalid_posthoc", "Only Dunn's comparisons with Holm's adjustment exist")
        )
    if config.method is not AnalysisMethod.KRUSKAL_WALLIS:
        issues.append(_error("invalid_method", f"{config.method} is not a Kruskal–Wallis test"))
    return issues


def check_kw_input(
    config: KruskalWallisConfiguration,
    unit_values: Sequence[object],
    group_values: Sequence[object],
    outcome_values: Sequence[object],
) -> tuple[list[AnalysisIssue], AnovaInput | None]:
    """The one-way rules: one row per unit in declared groups, a finite outcome for every
    unit, at least two units per group. Refuses, never drops or alters a value. Small
    groups are a warning when the exact p-value cannot be computed for their sizes."""
    issues = validate_kw_configuration(config)
    if any(i.severity is Severity.ERROR for i in issues):
        return issues, None
    issues, data = check_grouped_rows(
        config.levels, unit_values, group_values, outcome_values, issues
    )
    issues = [_reworded(i) for i in issues]
    if data is None:
        return issues, None
    counts = Counter(data.groups)
    small = [lv for lv in config.levels if counts[lv] < SMALL_GROUP]
    sizes = [counts[lv] for lv in config.levels]
    if small and not exact_p_available(sizes):
        issues.append(
            AnalysisIssue(
                Severity.WARNING,
                "small_groups",
                f"Group(s) with fewer than {SMALL_GROUP} units: {small}. {SMALL_GROUP_NOTE} "
                f"({assignments(sizes):.3g}; the limit is {EXACT_MAX_ASSIGNMENTS:,}).",
            )
        )
    return issues, data


def _reworded(issue: AnalysisIssue) -> AnalysisIssue:
    """The shared check speaks of estimating variation, which ranks do not need."""
    if issue.code != "insufficient_observations":
        return issue
    return dataclasses.replace(
        issue,
        message=issue.message.replace(
            "to estimate within-group variation", "(a single unit gives no comparison within "
            "its group, and the chi-squared approximation needs more)"
        ),
    )  # fmt: skip


# ----------------------------------------------------------------------- results
@dataclass(frozen=True)
class KruskalWallisTest:
    statistic: float  # H, tie-corrected
    df: int
    p_value: float
    p_method: str  # P_EXACT or P_CHI_SQUARED: which of the two p_value is
    tie_correction: float  # 1 - sum(t^3 - t) / (N^3 - N); 1 without ties
    tied_values: int  # observations that share their value with another

    statistic_name: str = "H"
    # Since 2026-12-13; None in results stored before (chi-squared p only).
    p_chi_squared: float | None = None
    p_exact: float | None = None  # None when the group sizes allow too many assignments
    exact_assignments: int | None = None  # assignments enumerated for p_exact


@dataclass(frozen=True)
class RankGroupSummary:
    group: str
    n: int
    median: float
    q1: float  # R quantile type 7
    q3: float
    minimum: float
    maximum: float
    mean_rank: float


@dataclass(frozen=True)
class DunnComparison:
    group_a: str
    group_b: str
    mean_rank_difference: float  # mean rank of group_b - mean rank of group_a
    z: float
    p_unadjusted: float
    p_adjusted: float  # Holm over all pairs


@dataclass(frozen=True)
class RankEffect:
    name: str  # epsilon_squared
    value: float
    basis: str


@dataclass(frozen=True)
class KruskalWallisResult:
    method: AnalysisMethod
    n_total: int
    experimental_units: int
    group_count: int
    test: KruskalWallisTest
    group_summaries: tuple[RankGroupSummary, ...]
    comparisons: tuple[DunnComparison, ...]
    effect_sizes: tuple[RankEffect, ...]
    diagnostics: tuple[Diagnostic, ...]
    warnings: tuple[str, ...]
    environment: dict[str, Any] = field(default_factory=dict)
    model: dict[str, Any] = field(default_factory=dict)

    def effect(self, name: str) -> RankEffect | None:
        return next((e for e in self.effect_sizes if e.name == name), None)

    def to_dict(self) -> dict[str, Any]:
        return {
            "family": FAMILY,
            "method": str(self.method),
            "sample_information": {
                "n_total": self.n_total,
                "experimental_units": self.experimental_units,
                "group_count": self.group_count,
            },
            "test": self.test.__dict__,
            "group_summaries": [g.__dict__ for g in self.group_summaries],
            "comparisons": [c.__dict__ for c in self.comparisons],
            "effect_sizes": [e.__dict__ for e in self.effect_sizes],
            "diagnostics": [{**d.__dict__, "df": list(d.df)} for d in self.diagnostics],
            "warnings": list(self.warnings),
            "environment": self.environment,
            "model": self.model,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> KruskalWallisResult:
        sample = data["sample_information"]
        return cls(
            method=AnalysisMethod(data["method"]),
            n_total=sample["n_total"],
            experimental_units=sample["experimental_units"],
            group_count=sample["group_count"],
            test=KruskalWallisTest(**data["test"]),
            group_summaries=tuple(RankGroupSummary(**g) for g in data["group_summaries"]),
            comparisons=tuple(DunnComparison(**c) for c in data["comparisons"]),
            effect_sizes=tuple(RankEffect(**e) for e in data["effect_sizes"]),
            diagnostics=tuple(
                Diagnostic(**{**d, "df": tuple(d["df"])}) for d in data["diagnostics"]
            ),
            warnings=tuple(data["warnings"]),
            environment=dict(data.get("environment", {})),
            model=dict(data.get("model", {})),
        )


def holm(p_values: Sequence[float]) -> list[float]:
    """Holm's step-down adjustment (holm-1979), as R's p.adjust(method = "holm")."""
    m = len(p_values)
    order = sorted(range(m), key=lambda i: p_values[i])
    adjusted = [0.0] * m
    running = 0.0
    for rank, i in enumerate(order):
        running = max(running, min(1.0, (m - rank) * p_values[i]))
        adjusted[i] = running
    return adjusted


def check_kw_consistency(
    config: KruskalWallisConfiguration, data: AnovaInput, result: KruskalWallisResult
) -> list[str]:
    """Problems in an engine result that would make it untrustworthy (never repaired)."""
    problems: list[str] = []
    k, n = len(config.levels), len(data.values)
    if result.method is not AnalysisMethod.KRUSKAL_WALLIS:
        problems.append(f"the result is for {result.method}")
    if (result.n_total, result.experimental_units, result.group_count) != (n, n, k):
        problems.append(f"sample information does not match the {n} units in {k} groups sent")
    test = result.test
    if test.df != k - 1:
        problems.append(f"degrees of freedom should be {k - 1}")
    problems += _p_value_problems(test, [Counter(data.groups)[lv] for lv in config.levels])
    numbers = [test.statistic, test.p_value, test.tie_correction]
    numbers += [x for c in result.comparisons for x in (c.mean_rank_difference, c.z)]
    numbers += [g.mean_rank for g in result.group_summaries]
    if not all(math.isfinite(x) for x in numbers):
        problems.append("non-finite values in the result")
        return problems
    if test.statistic < 0 or not 0 <= test.p_value <= 1:
        problems.append("H or its p-value is out of range")
    if not 0 < test.tie_correction <= 1:
        problems.append("the tie correction is out of range")
    counts = Counter(data.groups)
    if [g.group for g in result.group_summaries] != list(config.levels):
        problems.append("group summaries do not follow the configured levels")
    elif any(g.n != counts[g.group] for g in result.group_summaries):
        problems.append("group sizes in the result do not match the input")
    rank_sum = sum(g.n * g.mean_rank for g in result.group_summaries)
    if not math.isclose(rank_sum, n * (n + 1) / 2, rel_tol=1e-9):
        problems.append("the ranks do not add up to N(N + 1)/2")
    for g in result.group_summaries:
        if not g.minimum <= g.q1 <= g.median <= g.q3 <= g.maximum:
            problems.append(f"{g.group}: quartiles out of order")
    expected = [(config.levels[j], config.levels[i]) for j in range(k) for i in range(j + 1, k)]
    if [(c.group_a, c.group_b) for c in result.comparisons] != expected:
        problems.append("comparisons do not cover every pair in the configured order")
        return problems
    unadjusted = [c.p_unadjusted for c in result.comparisons]
    if any(not 0 <= p <= 1 for p in unadjusted):
        problems.append("p-values outside [0, 1]")
        return problems
    for c, expected_p in zip(result.comparisons, holm(unadjusted), strict=True):
        if not math.isclose(c.p_adjusted, expected_p, rel_tol=1e-12, abs_tol=1e-15):
            problems.append(f"{c.group_b} - {c.group_a}: not Holm's adjustment of the p-values")
    epsilon = result.effect("epsilon_squared")
    if epsilon is None or len(result.effect_sizes) != 1:
        problems.append("epsilon squared is missing")
    elif not math.isclose(epsilon.value, test.statistic / (n - 1), rel_tol=1e-12):
        problems.append("epsilon squared is not H / (N - 1)")
    return problems


def _p_value_problems(test: KruskalWallisTest, sizes: list[int]) -> list[str]:
    """The exact p-value is computed if and only if the sizes allow it, and p_value is it."""
    count = assignments(sizes)
    if test.p_chi_squared is None or not 0 <= test.p_chi_squared <= 1:
        return ["the chi-squared p-value is missing or out of range"]
    if count > EXACT_MAX_ASSIGNMENTS:
        if test.p_method != P_CHI_SQUARED or test.p_exact is not None:
            return [f"{count:.3g} assignments are too many for an exact p-value"]
        if test.p_value != test.p_chi_squared:
            return ["the p-value is not the chi-squared p-value"]
        return []
    if test.p_method != P_EXACT or test.p_exact is None:
        return [f"the exact p-value is missing ({count} assignments)"]
    if test.exact_assignments != count:
        return [f"the exact p-value enumerated {test.exact_assignments} of {count} assignments"]
    if test.p_value != test.p_exact:
        return ["the p-value is not the exact p-value"]
    # a count of assignments (at least the observed one) divided by their number
    at_least = test.p_exact * count
    whole = abs(at_least - round(at_least)) <= 1e-6
    if not (whole and 1 <= round(at_least) <= count):
        return ["the exact p-value is not a whole number of assignments"]
    return []
