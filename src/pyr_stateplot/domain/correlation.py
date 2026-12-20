"""Pearson and Spearman correlation of two measured variables (M5 slice 4, ADR-023).

Standard library only; R does the calculation (``correlation.R``).

* Pearson: r with the t statistic on n - 2 df and its two-sided p-value (exact under
  bivariate normality), a 1 - alpha confidence interval from Fisher's z transformation
  (approximate), and r squared.
* Spearman: rho, Pearson's r of the mid-ranks. For n <= ``SPEARMAN_EXACT_MAX_N`` the
  two-sided p-value is exact: the share of all n! orderings of the y ranks whose |rho| is
  at least the observed |rho| (exact given ties). Without ties R's own exact value (AS 89)
  must agree, or the run stops. For larger n, R's AS 89 Edgeworth approximation is used
  without ties (n < 1290), otherwise the t approximation. No confidence interval.
* One pair of variables, two-sided, chosen before the run. Units with a missing value are
  refused, or left out under a recorded choice (``measured_variables.py``).
* A correlation describes association, not cause, and Pearson's r only linear association.
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from pyr_stateplot.domain.analysis import AnalysisIssue, AnalysisMethod, Diagnostic
from pyr_stateplot.domain.measured_variables import (
    MissingValuePolicy,
    VariablesInput,
    check_variable_rows,
)
from pyr_stateplot.domain.project import Severity

FAMILY = "correlation"
CORRELATION_CONFIGURATION_VERSION = 1
CORRELATION_METHODS = (AnalysisMethod.PEARSON, AnalysisMethod.SPEARMAN)
MIN_UNITS = 4  # Fisher's z interval needs n > 3; Spearman's smallest p below 4 units is 1/3
SPEARMAN_EXACT_MAX_N = 9  # 9! = 362,880 orderings; R's AS 89 is exact up to here as well
AS89_MAX_N = 1290  # R uses AS 89 below this size (without ties)
P_T_DISTRIBUTION = "t_distribution"  # Pearson
P_EXACT = "exact_permutation"
P_EDGEWORTH = "edgeworth_as89"
P_T_APPROXIMATION = "t_approximation"
# Neither approximation is accurate far in the tail: AS 89's series even returns exactly 0
# where the true p-value is up to 2e-4 (checked against the exact distribution for n = 10 to
# 14, ADR-023). Below this limit an approximate p-value is shown only as "p < 0.001".
APPROXIMATE_P_LIMIT = 0.001
CORRELATION_REFERENCES = (
    "lang-altman-2015-sampl",
    "wasserstein-lazar-2016-asa",
    "shapiro-wilk-1965",
)
METHOD_LABELS = {
    AnalysisMethod.PEARSON: "Pearson correlation",
    AnalysisMethod.SPEARMAN: "Spearman rank correlation",
}
METHOD_DESCRIPTIONS = {
    AnalysisMethod.PEARSON: (
        "Pearson's correlation coefficient r (R stats::cor.test): linear association of two "
        "variables measured on the same units; two-sided t test on n − 2 df, exact if the "
        "variables are bivariate normal; confidence interval from Fisher's z transformation "
        "(approximate); one row per experimental unit"
    ),
    AnalysisMethod.SPEARMAN: (
        "Spearman's rank correlation ρ (Pearson's r of the mid-ranks): monotonic association "
        "of two variables measured on the same units; two-sided p-value exact for up to 9 "
        "units (every ordering of the ranks counted; exact given ties), otherwise R's AS 89 "
        "Edgeworth approximation without ties or the t approximation with ties (shown only as "
        "p < 0.001 below that value, where they are not accurate); no confidence interval; one "
        "row per experimental unit"
    ),
}
P_METHOD_LABELS = {
    P_T_DISTRIBUTION: "t distribution",
    P_EXACT: "exact (all orderings counted)",
    P_EDGEWORTH: "Edgeworth series approximation (AS 89)",
    P_T_APPROXIMATION: "t approximation",
}
ASSOCIATION_NOTE = (
    "A correlation describes association between the two variables, not that one causes the "
    "other; Pearson's r measures only linear association"
)


def _error(code: str, message: str, action: str | None = None) -> AnalysisIssue:
    return AnalysisIssue(Severity.ERROR, code, message, action)


@dataclass(frozen=True)
class CorrelationConfiguration:
    """Which two variables are correlated and how; stored with every revision."""

    experiment_id: str
    dataset_version_id: str
    mapping_id: str
    unit_column_id: str
    x_column_id: str
    y_column_id: str
    x_name: str
    y_name: str
    method: AnalysisMethod = AnalysisMethod.PEARSON
    alpha: float = 0.05  # Pearson's interval is at 1 - alpha
    missing_value_policy: MissingValuePolicy = MissingValuePolicy.REFUSE

    @property
    def welch(self) -> bool:  # read by views shared with one-way ANOVA; never true here
        return False

    @property
    def levels(self) -> tuple[str, ...]:  # no groups; read by shared summary views
        return ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "family": FAMILY,
            "configuration_version": CORRELATION_CONFIGURATION_VERSION,
            "method": str(self.method),
            "method_description": METHOD_DESCRIPTIONS.get(AnalysisMethod(self.method), ""),
            "alpha": self.alpha,
            "confidence_level": 1 - self.alpha,
            "experiment_id": self.experiment_id,
            "dataset_version_id": self.dataset_version_id,
            "mapping_id": self.mapping_id,
            "columns": {
                "experimental_unit": self.unit_column_id,
                "x": self.x_column_id,
                "y": self.y_column_id,
            },
            "variables": {"x": self.x_name, "y": self.y_name},
            "missing_value_policy": str(self.missing_value_policy),
            "references": list(CORRELATION_REFERENCES),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> CorrelationConfiguration:
        columns, variables = data["columns"], data["variables"]
        return cls(
            experiment_id=data["experiment_id"],
            dataset_version_id=data["dataset_version_id"],
            mapping_id=data["mapping_id"],
            unit_column_id=columns["experimental_unit"],
            x_column_id=columns["x"],
            y_column_id=columns["y"],
            x_name=variables["x"],
            y_name=variables["y"],
            method=AnalysisMethod(data["method"]),
            alpha=data["alpha"],
            missing_value_policy=MissingValuePolicy(data["missing_value_policy"]),
        )


def validate_correlation_configuration(config: CorrelationConfiguration) -> list[AnalysisIssue]:
    issues = []
    if config.method not in CORRELATION_METHODS:
        issues.append(_error("invalid_method", f"{config.method} is not a correlation"))
    if not (isinstance(config.alpha, float | int) and 0 < float(config.alpha) <= 0.5):
        issues.append(_error("invalid_alpha", "alpha must be between 0 and 0.5"))
    if config.x_column_id == config.y_column_id or config.x_name == config.y_name:
        issues.append(
            _error("same_variable", "Choose two different variables; a variable with itself is 1")
        )
    if config.missing_value_policy not in tuple(MissingValuePolicy):
        issues.append(_error("invalid_missing_policy", "Unknown handling of missing values"))
    return issues


def check_correlation_input(
    config: CorrelationConfiguration,
    unit_values: Sequence[object],
    x_values: Sequence[object],
    y_values: Sequence[object],
) -> tuple[list[AnalysisIssue], VariablesInput | None]:
    issues = validate_correlation_configuration(config)
    if issues:
        return issues, None
    return check_variable_rows(
        unit_values,
        [(config.x_name, x_values), (config.y_name, y_values)],
        config.missing_value_policy,
        minimum_units=MIN_UNITS,
        issues=issues,
    )


def spearman_p_method(n: int, tied: bool) -> str:
    """How the Spearman p-value is computed for n units (ADR-023); depends only on n and
    on whether either variable has ties."""
    if n <= SPEARMAN_EXACT_MAX_N:
        return P_EXACT
    if not tied and n < AS89_MAX_N:
        return P_EDGEWORTH
    return P_T_APPROXIMATION


# ----------------------------------------------------------------------- results
@dataclass(frozen=True)
class CorrelationEstimate:
    name: str  # "r" or "rho"
    value: float
    conf_level: float | None = None  # Pearson only
    ci_lower: float | None = None
    ci_upper: float | None = None
    ci_method: str | None = None  # "fisher_z" (approximate)


@dataclass(frozen=True)
class CorrelationTest:
    statistic_name: str  # "t" (Pearson) or "S" (Spearman: sum of squared rank differences)
    statistic: float
    df: int | None  # Pearson only: n - 2
    p_value: float
    p_method: str
    exact_orderings: int | None = None  # n! when the Spearman p-value is exact
    p_less_than: float | None = None  # set when only "p below this" can be reported


@dataclass(frozen=True)
class VariableSummary:
    variable: str
    n: int
    mean: float
    sd: float
    median: float
    minimum: float
    maximum: float
    tied_values: int  # values that share their value with another


@dataclass(frozen=True)
class CorrelationResult:
    method: AnalysisMethod
    n_units: int
    estimate: CorrelationEstimate
    test: CorrelationTest
    variable_summaries: tuple[VariableSummary, ...]  # x then y
    diagnostics: tuple[Diagnostic, ...]
    warnings: tuple[str, ...]
    excluded_units: tuple[str, ...] = ()
    r_squared: float | None = None  # Pearson only
    environment: dict[str, Any] = field(default_factory=dict)
    model: dict[str, Any] = field(default_factory=dict)

    @property
    def experimental_units(self) -> int:
        return self.n_units

    def to_dict(self) -> dict[str, Any]:
        return {
            "family": FAMILY,
            "method": str(self.method),
            "n_units": self.n_units,
            "excluded_units": list(self.excluded_units),
            "estimate": self.estimate.__dict__,
            "test": self.test.__dict__,
            "r_squared": self.r_squared,
            "variable_summaries": [v.__dict__ for v in self.variable_summaries],
            "diagnostics": [{**d.__dict__, "df": list(d.df)} for d in self.diagnostics],
            "warnings": list(self.warnings),
            "environment": self.environment,
            "model": self.model,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> CorrelationResult:
        return cls(
            method=AnalysisMethod(data["method"]),
            n_units=data["n_units"],
            excluded_units=tuple(data.get("excluded_units", ())),
            estimate=CorrelationEstimate(**data["estimate"]),
            test=CorrelationTest(**data["test"]),
            r_squared=data.get("r_squared"),
            variable_summaries=tuple(VariableSummary(**v) for v in data["variable_summaries"]),
            diagnostics=tuple(
                Diagnostic(**{**d, "df": tuple(d["df"])}) for d in data["diagnostics"]
            ),
            warnings=tuple(data["warnings"]),
            environment=dict(data.get("environment", {})),
            model=dict(data.get("model", {})),
        )


# ------------------------------------------------------------------- consistency
def mid_ranks(values: Sequence[float]) -> list[float]:
    """Ranks 1..n, tied values sharing their mean rank (as R's rank())."""
    order = sorted(range(len(values)), key=lambda i: values[i])
    ranks = [0.0] * len(values)
    start = 0
    while start < len(order):
        end = start
        while end + 1 < len(order) and values[order[end + 1]] == values[order[start]]:
            end += 1
        for i in order[start : end + 1]:
            ranks[i] = (start + end) / 2 + 1
        start = end + 1
    return ranks


def pearson_r(x: Sequence[float], y: Sequence[float]) -> float:
    """Pearson's r by centred sums (an independent check of the engine's value)."""
    mx, my = math.fsum(x) / len(x), math.fsum(y) / len(y)
    dx, dy = [v - mx for v in x], [v - my for v in y]
    sxy = math.fsum(a * b for a, b in zip(dx, dy, strict=True))
    return sxy / math.sqrt(math.fsum(a * a for a in dx) * math.fsum(b * b for b in dy))


def _tied(values: Sequence[float]) -> int:
    return sum(n for n in Counter(values).values() if n > 1)


def check_correlation_consistency(
    config: CorrelationConfiguration, data: VariablesInput, result: CorrelationResult
) -> list[str]:
    """Problems that make an engine result untrustworthy (never repaired)."""
    problems: list[str] = []
    x, y = data.values(config.x_name), data.values(config.y_name)
    n = len(x)
    method = AnalysisMethod(config.method)
    if result.method is not method:
        problems.append(f"the result is for {result.method}, not {method}")
    if result.n_units != n:
        problems.append(f"the result counts {result.n_units} units; {n} were sent")
    if list(result.excluded_units) != list(data.excluded_units):
        problems.append("the units left out do not match the plan")
    names = [v.variable for v in result.variable_summaries]
    if names != [config.x_name, config.y_name]:
        problems.append("variable summaries do not follow x and y")
    elif [v.n for v in result.variable_summaries] != [n, n]:
        problems.append("variable summaries do not count every unit")
    elif [v.tied_values for v in result.variable_summaries] != [_tied(x), _tied(y)]:
        problems.append("tied values are miscounted")
    estimate, test = result.estimate, result.test
    numbers = [estimate.value, test.statistic, test.p_value]
    if not all(math.isfinite(v) for v in numbers):
        return [*problems, "non-finite values in the result"]
    if not -1 <= estimate.value <= 1 or not 0 <= test.p_value <= 1:
        problems.append("the coefficient or its p-value is out of range")
        return problems
    if method is AnalysisMethod.PEARSON:
        problems += _pearson_problems(config, x, y, result)
    else:
        problems += _spearman_problems(x, y, result)
    return problems


def _pearson_problems(
    config: CorrelationConfiguration,
    x: Sequence[float],
    y: Sequence[float],
    result: CorrelationResult,
) -> list[str]:
    problems: list[str] = []
    n, estimate, test = len(x), result.estimate, result.test
    r = estimate.value
    if estimate.name != "r" or not math.isclose(r, pearson_r(x, y), rel_tol=1e-9, abs_tol=1e-12):
        problems.append("r does not match the data")
    if (test.statistic_name, test.df, test.p_method) != ("t", n - 2, P_T_DISTRIBUTION):
        problems.append(f"Pearson's test should be t on {n - 2} df")
    elif abs(r) < 1 and not math.isclose(
        test.statistic, r * math.sqrt((n - 2) / (1 - r * r)), rel_tol=1e-9, abs_tol=1e-12
    ):
        problems.append("t does not follow from r")
    if result.r_squared is None or not math.isclose(result.r_squared, r * r, rel_tol=1e-12):
        problems.append("r squared does not follow from r")
    if test.p_less_than is not None or test.exact_orderings is not None:
        problems.append("Pearson's p-value comes from the t distribution, without a limit")
    lower, upper = estimate.ci_lower, estimate.ci_upper
    if lower is None or upper is None or estimate.conf_level is None:
        problems.append("Pearson's confidence interval is missing")
    else:
        if not -1 <= lower <= r <= upper <= 1:
            problems.append("r lies outside its confidence interval")
        if abs(estimate.conf_level - (1 - config.alpha)) > 1e-12:
            problems.append("the confidence level does not match alpha")
        if estimate.ci_method != "fisher_z":
            problems.append("the interval is not Fisher's z interval")
    return problems


def _spearman_problems(
    x: Sequence[float], y: Sequence[float], result: CorrelationResult
) -> list[str]:
    problems: list[str] = []
    n, estimate, test = len(x), result.estimate, result.test
    rho = estimate.value
    if estimate.name != "rho" or not math.isclose(
        rho, pearson_r(mid_ranks(x), mid_ranks(y)), rel_tol=1e-9, abs_tol=1e-12
    ):
        problems.append("rho does not match the ranks of the data")
    if estimate.ci_lower is not None or estimate.ci_upper is not None:
        problems.append("Spearman's rho has no interval in this version")
    if test.statistic_name != "S" or test.df is not None:
        problems.append("Spearman's statistic should be S")
    elif not math.isclose(test.statistic, (n**3 - n) * (1 - rho) / 6, rel_tol=1e-9, abs_tol=1e-9):
        problems.append("S does not follow from rho")
    expected = spearman_p_method(n, _tied(x) > 0 or _tied(y) > 0)
    if test.p_method != expected:
        problems.append(f"the p-value should be computed by {expected}, not {test.p_method}")
    elif expected == P_EXACT:
        orderings = math.factorial(n)
        at_least = test.p_value * orderings
        if test.exact_orderings != orderings:
            problems.append(f"the exact p-value should count all {orderings} orderings")
        elif abs(at_least - round(at_least)) > 1e-6 or not 1 <= round(at_least) <= orderings:
            problems.append("the exact p-value is not a whole number of orderings")
    elif test.exact_orderings is not None:
        problems.append("an approximate p-value cannot name a count of orderings")
    limited = expected != P_EXACT and test.p_value < APPROXIMATE_P_LIMIT
    if test.p_less_than != (APPROXIMATE_P_LIMIT if limited else None):
        problems.append("the limit of the approximate p-value is not stated correctly")
    if result.r_squared is not None:
        problems.append("r squared is reported for Pearson's r only")
    return problems
