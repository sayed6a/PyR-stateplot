"""Two-group comparisons: configuration, input checks and results (M5, ADR-020).

Standard library only. The calculation is done by R; nothing here computes a test.

Two independent groups (an independent-groups design with two levels), one row per
experimental unit:

* Welch's t-test (``stats::t.test(var.equal = FALSE)``), preselected: it does not assume
  equal variances (welch-1947, delacre-2017-welch-default). Student's t-test
  (``var.equal = TRUE``) stays available. Never switched on a diagnostic (zimmerman-2004).
* Mann-Whitney / Wilcoxon rank-sum test (``stats::wilcox.test``, mann-whitney-1947) with the
  Hodges-Lehmann shift estimate and its interval (``conf.int = TRUE``).

Paired designs (ADR-019), one pair per same-unit pair or matched pair:

* Paired t-test (``stats::t.test(paired = TRUE)``) on the differences.
* Wilcoxon signed-rank test (``stats::wilcox.test(paired = TRUE)``) with the pseudomedian of
  the differences and its interval. Zero differences are left out of the ranks, as R does;
  their number is reported.

Every estimate is (second level) - (first level); the first level is the reference.
Citation keys refer to ``docs/research/open_access_sources.json``.
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from pyr_stateplot.domain.analysis import (
    AnalysisIssue,
    AnalysisMethod,
    AnovaInput,
    Diagnostic,
    EffectSize,
    GroupSummary,
    check_grouped_rows,
    outcome_number,
)
from pyr_stateplot.domain.project import Severity

FAMILY = "two_group_comparison"
COMPARISON_CONFIGURATION_VERSION = 1
TWO_SAMPLE_METHODS = frozenset(
    {AnalysisMethod.WELCH_T, AnalysisMethod.STUDENT_T, AnalysisMethod.MANN_WHITNEY}
)
PAIRED_METHODS = frozenset({AnalysisMethod.PAIRED_T, AnalysisMethod.WILCOXON_SIGNED_RANK})
COMPARISON_METHODS = TWO_SAMPLE_METHODS | PAIRED_METHODS
EXAMPLES = 5
COMPARISON_REFERENCES = (
    "welch-1947",
    "delacre-2017-welch-default",
    "mann-whitney-1947",
    "zimmerman-2004",
    "lazic-2010",
    "wasserstein-lazar-2016-asa",
)
METHOD_LABELS = {
    AnalysisMethod.WELCH_T: "Welch's t-test",
    AnalysisMethod.STUDENT_T: "Student's t-test",
    AnalysisMethod.MANN_WHITNEY: "Mann-Whitney test",
    AnalysisMethod.PAIRED_T: "Paired t-test",
    AnalysisMethod.WILCOXON_SIGNED_RANK: "Wilcoxon signed-rank test",
}
METHOD_DESCRIPTIONS = {
    AnalysisMethod.WELCH_T: (
        "Welch's t-test with R stats::t.test(var.equal = FALSE): difference of the two means "
        "without assuming equal variances (welch-1947), recommended as the default "
        "(delacre-2017-welch-default); Welch-Satterthwaite degrees of freedom; one row per "
        "experimental unit"
    ),
    AnalysisMethod.STUDENT_T: (
        "Student's t-test with R stats::t.test(var.equal = TRUE): difference of the two means "
        "assuming equal variances (pooled standard deviation); n1 + n2 - 2 degrees of freedom; "
        "one row per experimental unit"
    ),
    AnalysisMethod.MANN_WHITNEY: (
        "Mann-Whitney test (Wilcoxon rank-sum, mann-whitney-1947) with R stats::wilcox.test: "
        "exact p-value without ties and with fewer than 50 units per group, otherwise the normal "
        "approximation with continuity correction (R's defaults); Hodges-Lehmann estimate of the "
        "shift with its interval (conf.int = TRUE); one row per experimental unit"
    ),
    AnalysisMethod.PAIRED_T: (
        "Paired t-test with R stats::t.test(paired = TRUE): mean of the within-pair differences "
        "(second minus first condition), n - 1 degrees of freedom for n pairs"
    ),
    AnalysisMethod.WILCOXON_SIGNED_RANK: (
        "Wilcoxon signed-rank test with R stats::wilcox.test(paired = TRUE): ranks of the "
        "within-pair differences; zero differences are left out of the ranks, as R does, and "
        "counted; exact p-value without ties or zeros and with fewer than 50 pairs, otherwise "
        "the normal approximation with continuity correction; pseudomedian of the differences "
        "with its interval (conf.int = TRUE)"
    ),
}
EFFECT_SIZE_DESCRIPTIONS = {
    AnalysisMethod.STUDENT_T: (
        "Cohen's d_s (mean difference / pooled SD) with an interval from the noncentral t "
        "distribution, and Hedges' g_s (d_s with the exact small-sample correction), without "
        "an interval"
    ),
    AnalysisMethod.WELCH_T: (
        "Cohen's d_s with the pooled SD, descriptive only: its interval would assume equal "
        "variances; the mean difference and its interval are the main estimate"
    ),
    AnalysisMethod.MANN_WHITNEY: (
        "Rank-biserial correlation r = 2U / (n1 n2) - 1, where U counts pairs with the second "
        "group higher (ties as one half); descriptive, no interval"
    ),
    AnalysisMethod.PAIRED_T: (
        "Cohen's d_z (mean difference / SD of the differences) with an interval from the "
        "noncentral t distribution"
    ),
    AnalysisMethod.WILCOXON_SIGNED_RANK: (
        "Matched-pairs rank-biserial correlation (T+ - T-) / (T+ + T-) over the non-zero "
        "differences; descriptive, no interval"
    ),
}


class MissingOutcomePolicy(StrEnum):
    """How units without a usable outcome are handled; chosen before the run and recorded."""

    REFUSE = "refuse"
    # paired methods only: pairs without a value under both conditions are left out and
    # listed in the plan and the result
    EXCLUDE_INCOMPLETE_PAIRS = "exclude_incomplete_pairs"


def _error(code: str, message: str, action: str | None = None) -> AnalysisIssue:
    return AnalysisIssue(Severity.ERROR, code, message, action)


def _shown(items: Sequence[object]) -> str:
    text = ", ".join(str(i) for i in items[:EXAMPLES])
    return text + (f" and {len(items) - EXAMPLES} more" if len(items) > EXAMPLES else "")


# ----------------------------------------------------------------- configuration
@dataclass(frozen=True)
class ComparisonConfiguration:
    """Everything that defines a two-group comparison. Stored with each revision."""

    experiment_id: str
    dataset_version_id: str
    mapping_id: str
    unit_column_id: str
    factor_name: str
    group_column_id: str  # the factor (condition) column
    outcome_column_id: str
    levels: tuple[str, ...]  # (first, second); the first is the reference
    method: AnalysisMethod
    reference_level: str | None = None
    alpha: float = 0.05
    pairing: str | None = None  # "same_unit" or "matched_units" for paired methods
    pair_column_id: str | None = None  # matched pairs only
    missing_outcome_policy: MissingOutcomePolicy = MissingOutcomePolicy.REFUSE

    @property
    def paired(self) -> bool:
        return self.method in PAIRED_METHODS

    @property
    def welch(self) -> bool:  # the ANOVA attribute some views read; never true here
        return False

    def to_dict(self) -> dict[str, Any]:
        return {
            "family": FAMILY,
            "configuration_version": COMPARISON_CONFIGURATION_VERSION,
            "method": str(self.method),
            "model": METHOD_DESCRIPTIONS[self.method],
            "effect_sizes": EFFECT_SIZE_DESCRIPTIONS[self.method],
            "estimate": f"{self.levels[-1]} minus {self.levels[0]}" if self.levels else "",
            "alternative": "two_sided",
            "alpha": self.alpha,
            "confidence_level": 1 - self.alpha,
            "experiment_id": self.experiment_id,
            "dataset_version_id": self.dataset_version_id,
            "mapping_id": self.mapping_id,
            "columns": {
                "experimental_unit": self.unit_column_id,
                "group": self.group_column_id,
                "outcome": self.outcome_column_id,
                "pair": self.pair_column_id,
            },
            "factor_name": self.factor_name,
            "levels": list(self.levels),
            "reference_level": self.reference_level,
            "pairing": self.pairing,
            "missing_outcome_policy": str(self.missing_outcome_policy),
            "references": list(COMPARISON_REFERENCES),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> ComparisonConfiguration:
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
            method=AnalysisMethod(data["method"]),
            reference_level=data.get("reference_level"),
            alpha=data["alpha"],
            pairing=data.get("pairing"),
            pair_column_id=columns.get("pair"),
            missing_outcome_policy=MissingOutcomePolicy(data["missing_outcome_policy"]),
        )


def validate_comparison_configuration(config: ComparisonConfiguration) -> list[AnalysisIssue]:
    issues = []
    if not (isinstance(config.alpha, float | int) and 0 < float(config.alpha) <= 0.5):
        issues.append(_error("invalid_alpha", "alpha must be between 0 and 0.5"))
    if config.method not in COMPARISON_METHODS:
        issues.append(_error("invalid_method", f"{config.method} is not a two-group comparison"))
        return issues
    if len(config.levels) != 2 or len(set(config.levels)) != 2:
        issues.append(
            _error(
                "invalid_levels",
                f"A two-group comparison needs exactly two levels; found {len(config.levels)}",
                "Use one-way ANOVA for more than two groups.",
            )
        )
    if config.reference_level is not None and config.reference_level not in config.levels:
        issues.append(_error("invalid_reference", "The reference level is unknown"))
    if config.paired:
        if config.pairing not in ("same_unit", "matched_units"):
            issues.append(_error("invalid_pairing", "A paired method needs a paired design"))
        if (config.pairing == "matched_units") != (config.pair_column_id is not None):
            issues.append(
                _error("invalid_pairing", "Only matched pairs have a pair column, and they need it")
            )
    else:
        if config.pairing is not None or config.pair_column_id is not None:
            issues.append(_error("invalid_pairing", "Independent groups have no pairing"))
        if config.missing_outcome_policy is not MissingOutcomePolicy.REFUSE:
            issues.append(
                _error(
                    "unsupported_missing_policy",
                    "Leaving out incomplete pairs applies to paired methods only; with "
                    "independent groups, units without a value are refused",
                )
            )
    return issues


# ------------------------------------------------------------------------ inputs
def check_two_sample_input(
    config: ComparisonConfiguration,
    unit_values: Sequence[object],
    group_values: Sequence[object],
    outcome_values: Sequence[object],
) -> tuple[list[AnalysisIssue], AnovaInput | None]:
    """One row per unit in the two groups, each with a finite outcome (as for ANOVA)."""
    issues = validate_comparison_configuration(config)
    return check_grouped_rows(config.levels, unit_values, group_values, outcome_values, issues)


@dataclass(frozen=True)
class PairedInput:
    """One record per pair, in first-appearance order: the units and the values under the
    first and the second level. ``excluded_pairs`` were left out under the recorded policy."""

    pair_ids: tuple[str, ...]
    first_units: tuple[str, ...]
    second_units: tuple[str, ...]
    first: tuple[float, ...]
    second: tuple[float, ...]
    excluded_pairs: tuple[str, ...] = ()


def _text(value: object) -> str | None:
    if value is None:
        return None
    text = value if isinstance(value, str) else str(value)
    return text if text.strip() else None


def check_paired_input(
    config: ComparisonConfiguration,
    unit_values: Sequence[object],
    condition_values: Sequence[object],
    outcome_values: Sequence[object],
    pair_values: Sequence[object] | None = None,
) -> tuple[list[AnalysisIssue], PairedInput | None]:
    """Rows are measurements: unit, condition, outcome (and pair for matched pairs). Each pair
    needs exactly one row under each condition. Nothing is dropped unless the recorded policy
    says so, and then the pairs left out are listed."""
    issues = validate_comparison_configuration(config)
    if any(i.severity is Severity.ERROR for i in issues):
        return issues, None
    matched = config.pairing == "matched_units"
    if matched and pair_values is None:
        issues.append(_error("missing_pair_column", "The pair identifiers were not read"))
        return issues, None
    first_level, second_level = config.levels
    missing_ids: list[int] = []
    missing_condition: list[int] = []
    unknown: set[str] = set()
    missing_pair: list[int] = []
    unit_rows: Counter[str] = Counter()
    cells: dict[str, dict[str, list[tuple[str, object]]]] = {}
    for row, (raw_unit, raw_condition) in enumerate(
        zip(unit_values, condition_values, strict=True)
    ):
        unit, condition = _text(raw_unit), _text(raw_condition)
        if unit is None:
            missing_ids.append(row + 1)
            continue
        unit_rows[unit] += 1
        if condition is None:
            missing_condition.append(row + 1)
            continue
        if condition not in config.levels:
            unknown.add(condition)
            continue
        key = unit
        if matched:
            assert pair_values is not None
            pair = _text(pair_values[row])
            if pair is None:
                missing_pair.append(row + 1)
                continue
            key = pair
        cells.setdefault(key, {}).setdefault(condition, []).append((unit, outcome_values[row]))
    if missing_ids:
        issues.append(
            _error("missing_unit_id", f"Rows without a unit identifier: {_shown(missing_ids)}")
        )
    if missing_condition:
        issues.append(
            _error(
                "missing_group",
                f"Rows without a {config.factor_name} value: {_shown(missing_condition)}",
            )
        )
    if unknown:
        issues.append(
            _error(
                "unknown_group",
                f"{config.factor_name} values not in the design: {_shown(sorted(unknown))}",
            )
        )
    if missing_pair:
        issues.append(
            _error("missing_pair", f"Rows without a pair identifier: {_shown(missing_pair)}")
        )
    if matched:
        repeated_units = sorted(u for u, n in unit_rows.items() if n > 1)
        if repeated_units:
            issues.append(
                _error(
                    "duplicate_unit_rows",
                    f"Units with more than one row: {_shown(repeated_units)}; in matched pairs "
                    "each unit is measured once",
                    "Correct the data; repeated measurements need a design that represents them.",
                )
            )
    repeated = [
        f"{key} under {level!r}"
        for key, per_level in cells.items()
        for level, rows in per_level.items()
        if len(rows) > 1
    ]
    if repeated:
        issues.append(
            _error(
                "duplicate_measurement",
                f"More than one row for {_shown(repeated)}; a paired comparison needs exactly "
                "one value per pair and condition. Extra rows are never counted as extra pairs",
                "Correct the data. Technical replicates are not averaged automatically.",
            )
        )
    pair_ids: list[str] = []
    first_units: list[str] = []
    second_units: list[str] = []
    first: list[float] = []
    second: list[float] = []
    incomplete: list[str] = []
    invalid: list[str] = []
    for key, per_level in cells.items():
        a, b = per_level.get(first_level, []), per_level.get(second_level, [])
        if len(a) > 1 or len(b) > 1:
            continue
        raw_a = a[0][1] if a else None
        raw_b = b[0][1] if b else None
        if (raw_a is not None and outcome_number(raw_a) is None) or (
            raw_b is not None and outcome_number(raw_b) is None
        ):
            invalid.append(key)
            continue
        if raw_a is None or raw_b is None:
            incomplete.append(key)
            continue
        pair_ids.append(key)
        first_units.append(a[0][0])
        second_units.append(b[0][0])
        first.append(outcome_number(raw_a))  # type: ignore[arg-type]
        second.append(outcome_number(raw_b))  # type: ignore[arg-type]
    what = "pair(s)" if matched else "unit(s)"
    if invalid:
        issues.append(
            _error(
                "invalid_outcome",
                f"Outcome values that are not finite numbers for {_shown(invalid)}",
                "Import the outcome as a numeric column.",
            )
        )
    excluded: tuple[str, ...] = ()
    if incomplete:
        text = (
            f"{len(incomplete)} {what} lack a value under one or both conditions: "
            f"{_shown(incomplete)}"
        )
        if config.missing_outcome_policy is MissingOutcomePolicy.EXCLUDE_INCOMPLETE_PAIRS:
            excluded = tuple(incomplete)
            issues.append(
                AnalysisIssue(
                    Severity.WARNING,
                    "incomplete_pairs_excluded",
                    f"{text}. As chosen, they are left out of this analysis and listed with the "
                    "result",
                    "Report how many pairs were left out and why their values are missing.",
                )
            )
        else:
            issues.append(
                _error(
                    "incomplete_pairs",
                    f"{text}. Pairs are never dropped silently",
                    "Record why the values are missing, then choose to leave incomplete pairs "
                    "out (recorded with the analysis) or correct the data.",
                )
            )
    if len(pair_ids) < 2 and not any(i.severity is Severity.ERROR for i in issues):
        issues.append(
            _error(
                "insufficient_observations",
                f"{len(pair_ids)} complete pair(s); at least two are needed",
            )
        )
    if any(i.severity is Severity.ERROR for i in issues):
        return issues, None
    return issues, PairedInput(
        tuple(pair_ids),
        tuple(first_units),
        tuple(second_units),
        tuple(first),
        tuple(second),
        excluded,
    )


# ----------------------------------------------------------------------- results
@dataclass(frozen=True)
class ComparisonTest:
    test_name: str  # student_t, welch_t, mann_whitney, paired_t, wilcoxon_signed_rank
    statistic_name: str  # t, W or V
    statistic: float
    df: float | None  # t tests only
    p_value: float
    p_value_method: str  # how R computed the p-value (t distribution, exact, normal ...)
    alternative: str = "two_sided"


@dataclass(frozen=True)
class Estimate:
    name: str  # mean_difference, location_shift, mean_of_differences, pseudomedian
    value: float
    ci_lower: float
    ci_upper: float
    conf_level: float
    description: str


@dataclass(frozen=True)
class DifferenceSummary:
    """Within-pair differences (second minus first)."""

    n: int
    mean: float
    sd: float
    median: float
    zero_differences: int


@dataclass(frozen=True)
class ComparisonResult:
    method: AnalysisMethod
    n_total: int  # values analysed
    experimental_units: int
    pairs: int | None  # paired methods: the independent units
    test: ComparisonTest
    estimate: Estimate
    group_summaries: tuple[GroupSummary, ...]
    effect_sizes: tuple[EffectSize, ...]
    diagnostics: tuple[Diagnostic, ...]
    warnings: tuple[str, ...]
    difference_summary: DifferenceSummary | None = None
    excluded_pairs: tuple[str, ...] = ()
    environment: dict[str, Any] = field(default_factory=dict)
    model: dict[str, Any] = field(default_factory=dict)

    @property
    def comparisons(self) -> tuple[()]:  # ANOVA views read this; a comparison has none
        return ()

    def effect(self, name: str) -> EffectSize | None:
        return next((e for e in self.effect_sizes if e.name == name), None)

    def to_dict(self) -> dict[str, Any]:
        return {
            "family": FAMILY,
            "method": str(self.method),
            "sample_information": {
                "n_total": self.n_total,
                "experimental_units": self.experimental_units,
                "pairs": self.pairs,
            },
            "test": self.test.__dict__,
            "estimate": self.estimate.__dict__,
            "group_summaries": [g.__dict__ for g in self.group_summaries],
            "difference_summary": (
                None if self.difference_summary is None else self.difference_summary.__dict__
            ),
            "effect_sizes": [e.__dict__ for e in self.effect_sizes],
            "diagnostics": [{**d.__dict__, "df": list(d.df)} for d in self.diagnostics],
            "warnings": list(self.warnings),
            "excluded_pairs": list(self.excluded_pairs),
            "environment": self.environment,
            "model": self.model,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> ComparisonResult:
        sample = data["sample_information"]
        diff = data.get("difference_summary")
        return cls(
            method=AnalysisMethod(data["method"]),
            n_total=sample["n_total"],
            experimental_units=sample["experimental_units"],
            pairs=sample.get("pairs"),
            test=ComparisonTest(**data["test"]),
            estimate=Estimate(**data["estimate"]),
            group_summaries=tuple(GroupSummary(**g) for g in data["group_summaries"]),
            effect_sizes=tuple(EffectSize(**e) for e in data["effect_sizes"]),
            diagnostics=tuple(
                Diagnostic(**{**d, "df": tuple(d["df"])}) for d in data["diagnostics"]
            ),
            warnings=tuple(data["warnings"]),
            difference_summary=None if diff is None else DifferenceSummary(**diff),
            excluded_pairs=tuple(data.get("excluded_pairs", ())),
            environment=dict(data.get("environment", {})),
            model=dict(data.get("model", {})),
        )


EXPECTED_TESTS = {
    AnalysisMethod.STUDENT_T: ("student_t", "t"),
    AnalysisMethod.WELCH_T: ("welch_t", "t"),
    AnalysisMethod.MANN_WHITNEY: ("mann_whitney", "W"),
    AnalysisMethod.PAIRED_T: ("paired_t", "t"),
    AnalysisMethod.WILCOXON_SIGNED_RANK: ("wilcoxon_signed_rank", "V"),
}
EXPECTED_EFFECTS = {
    AnalysisMethod.STUDENT_T: ["cohens_d", "hedges_g"],
    AnalysisMethod.WELCH_T: ["cohens_d"],
    AnalysisMethod.MANN_WHITNEY: ["rank_biserial"],
    AnalysisMethod.PAIRED_T: ["cohens_dz"],
    AnalysisMethod.WILCOXON_SIGNED_RANK: ["rank_biserial"],
}


def check_comparison_consistency(
    config: ComparisonConfiguration,
    data: AnovaInput | PairedInput,
    result: ComparisonResult,
) -> list[str]:
    """Problems in an engine result that would make it untrustworthy (never repaired)."""
    problems: list[str] = []
    conf_level = 1 - config.alpha
    if result.method is not config.method:
        problems.append(f"the result is for {result.method}, expected {config.method}")
    expected_test = EXPECTED_TESTS.get(config.method)
    if expected_test and (result.test.test_name, result.test.statistic_name) != expected_test:
        problems.append(f"the test is {result.test.test_name}, expected {expected_test[0]}")
    if isinstance(data, PairedInput):
        n = len(data.pair_ids)
        units = len(set(data.first_units) | set(data.second_units))
        if (result.n_total, result.experimental_units, result.pairs) != (2 * n, units, n):
            problems.append(f"sample information does not match the {n} pairs sent")
        if result.difference_summary is None or result.difference_summary.n != n:
            problems.append("the difference summary does not match the pairs sent")
        if list(result.excluded_pairs) != list(data.excluded_pairs):
            problems.append("the pairs left out do not match the plan")
        sizes = {lv: n for lv in config.levels}
        if config.method is AnalysisMethod.PAIRED_T and result.test.df != n - 1:
            problems.append(f"degrees of freedom should be {n - 1}")
    else:
        counts = Counter(data.groups)
        sizes = {lv: counts[lv] for lv in config.levels}
        n = len(data.values)
        if (result.n_total, result.experimental_units, result.pairs) != (n, n, None):
            problems.append(f"sample information does not match the {n} units sent")
        if config.method is AnalysisMethod.STUDENT_T and result.test.df != n - 2:
            problems.append(f"degrees of freedom should be {n - 2}")
        if config.method is AnalysisMethod.WELCH_T and not (
            result.test.df is not None
            and min(sizes.values()) - 1 - 1e-9 <= result.test.df <= n - 2 + 1e-9
        ):
            problems.append("Welch degrees of freedom out of their possible range")
    if [g.group for g in result.group_summaries] != list(config.levels):
        problems.append("group summaries do not follow the configured levels")
    elif {g.group: g.n for g in result.group_summaries} != sizes:
        problems.append("group sizes in the result do not match the input")
    names = sorted(e.name for e in result.effect_sizes)
    if names != sorted(EXPECTED_EFFECTS.get(config.method, [])):
        problems.append(f"effect sizes {names} are not the expected ones")
    est = result.estimate
    numbers = [result.test.statistic, result.test.p_value, est.value, est.ci_lower, est.ci_upper]
    if not all(math.isfinite(x) for x in numbers):
        problems.append("non-finite values in the result")
    elif not est.ci_lower <= est.value <= est.ci_upper:
        problems.append("the estimate lies outside its interval")
    if abs(est.conf_level - conf_level) > 1e-12:
        problems.append("confidence level does not match alpha")
    if not 0 <= result.test.p_value <= 1:
        problems.append("p-value outside [0, 1]")
    for effect in result.effect_sizes:
        if effect.name == "rank_biserial" and not -1 - 1e-12 <= effect.value <= 1 + 1e-12:
            problems.append("rank-biserial correlation outside [-1, 1]")
        limits = (effect.ci_lower, effect.ci_upper)
        if None not in limits and not limits[0] <= effect.value <= limits[1]:  # type: ignore[operator]
            problems.append(f"effect size {effect.name} outside its interval")
    return problems
