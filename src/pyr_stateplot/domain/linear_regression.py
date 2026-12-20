"""Linear regression of one response on quantitative predictors (M5 slice 4, ADR-023).

Standard library only; R's ``stats::lm`` does the calculation (``linear_regression.R``).

* Ordinary least squares with an intercept, always. Predictors enter as measured: nothing
  is transformed, selected or dropped. Linearly dependent predictors stop the run and are
  named.
* Each coefficient has its standard error, t on the residual df, two-sided p-value and a
  1 - alpha confidence interval, not adjusted for the number of coefficients.
* The overall F test asks whether all slopes are zero.
* Residual normality, influence and variance inflation are reported for review only.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from pyr_stateplot.domain.analysis import AnalysisIssue, AnalysisMethod, Diagnostic
from pyr_stateplot.domain.correlation import VariableSummary
from pyr_stateplot.domain.measured_variables import (
    MissingValuePolicy,
    VariablesInput,
    check_variable_rows,
)
from pyr_stateplot.domain.project import Severity

FAMILY = "linear_regression"
REGRESSION_CONFIGURATION_VERSION = 1
INTERCEPT = "(Intercept)"
REGRESSION_REFERENCES = (
    "lang-altman-2015-sampl",
    "wasserstein-lazar-2016-asa",
    "shapiro-wilk-1965",
)
METHOD_LABEL = "Linear regression"
METHOD_DESCRIPTION = (
    "Ordinary least squares with an intercept (R stats::lm): the response as a straight-line "
    "function of one or more quantitative predictors, entered as measured; t tests and "
    "confidence intervals for the coefficients, not adjusted for their number; overall F test "
    "of all slopes; assumes independent units, a linear relation and errors of equal variance, "
    "normal for exact tests and intervals; one row per experimental unit"
)
REGRESSION_NOTE = (
    "A regression slope describes association in these data; it is not by itself evidence that "
    "changing the predictor changes the response. With several predictors each slope is the "
    "difference per unit of that predictor with the others held fixed"
)
STUDENTIZED = "max_abs_studentized_residual"
LEVERAGE = "max_leverage"
COOK = "max_cooks_distance"
INFLUENCE_LABELS = {
    STUDENTIZED: "Largest |externally studentized residual|",
    LEVERAGE: "Largest leverage",
    COOK: "Largest Cook's distance",
}


def _error(code: str, message: str, action: str | None = None) -> AnalysisIssue:
    return AnalysisIssue(Severity.ERROR, code, message, action)


@dataclass(frozen=True)
class RegressionConfiguration:
    """The response, the predictors in their order, and alpha; stored with every revision."""

    experiment_id: str
    dataset_version_id: str
    mapping_id: str
    unit_column_id: str
    response_column_id: str
    response_name: str
    predictors: tuple[tuple[str, str], ...]  # (column id, name), in model order
    alpha: float = 0.05
    missing_value_policy: MissingValuePolicy = MissingValuePolicy.REFUSE

    @property
    def predictor_names(self) -> tuple[str, ...]:
        return tuple(name for _, name in self.predictors)

    @property
    def method(self) -> AnalysisMethod:
        return AnalysisMethod.LINEAR_REGRESSION

    @property
    def welch(self) -> bool:  # read by views shared with one-way ANOVA; never true here
        return False

    @property
    def levels(self) -> tuple[str, ...]:  # no groups; read by shared summary views
        return ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "family": FAMILY,
            "configuration_version": REGRESSION_CONFIGURATION_VERSION,
            "method": str(self.method),
            "method_description": METHOD_DESCRIPTION,
            "intercept": True,
            "alpha": self.alpha,
            "confidence_level": 1 - self.alpha,
            "multiplicity_adjustment": "none",
            "experiment_id": self.experiment_id,
            "dataset_version_id": self.dataset_version_id,
            "mapping_id": self.mapping_id,
            "columns": {
                "experimental_unit": self.unit_column_id,
                "response": self.response_column_id,
                "predictors": [c for c, _ in self.predictors],
            },
            "variables": {
                "response": self.response_name,
                "predictors": list(self.predictor_names),
            },
            "missing_value_policy": str(self.missing_value_policy),
            "references": list(REGRESSION_REFERENCES),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> RegressionConfiguration:
        columns, variables = data["columns"], data["variables"]
        return cls(
            experiment_id=data["experiment_id"],
            dataset_version_id=data["dataset_version_id"],
            mapping_id=data["mapping_id"],
            unit_column_id=columns["experimental_unit"],
            response_column_id=columns["response"],
            response_name=variables["response"],
            predictors=tuple(zip(columns["predictors"], variables["predictors"], strict=True)),
            alpha=data["alpha"],
            missing_value_policy=MissingValuePolicy(data["missing_value_policy"]),
        )


def validate_regression_configuration(config: RegressionConfiguration) -> list[AnalysisIssue]:
    issues = []
    if not (isinstance(config.alpha, float | int) and 0 < float(config.alpha) <= 0.5):
        issues.append(_error("invalid_alpha", "alpha must be between 0 and 0.5"))
    if not config.predictors:
        issues.append(_error("no_predictors", "Choose at least one predictor"))
    columns = [c for c, _ in config.predictors]
    names = list(config.predictor_names)
    if config.response_column_id in columns or config.response_name in names:
        issues.append(
            _error(
                "response_is_predictor",
                f"{config.response_name} is the response and cannot also be a predictor",
            )
        )
    if len(set(columns)) != len(columns) or len(set(names)) != len(names):
        issues.append(_error("repeated_predictor", "Each predictor can be used only once"))
    if config.missing_value_policy not in tuple(MissingValuePolicy):
        issues.append(_error("invalid_missing_policy", "Unknown handling of missing values"))
    return issues


def check_regression_input(
    config: RegressionConfiguration,
    unit_values: Sequence[object],
    response: Sequence[object],
    predictors: Sequence[Sequence[object]],
) -> tuple[list[AnalysisIssue], VariablesInput | None]:
    issues = validate_regression_configuration(config)
    if issues:
        return issues, None
    return check_variable_rows(
        unit_values,
        [
            (config.response_name, response),
            *zip(config.predictor_names, predictors, strict=True),
        ],
        config.missing_value_policy,
        minimum_units=len(config.predictors) + 2,  # at least one residual df
        issues=issues,
    )


# ----------------------------------------------------------------------- results
@dataclass(frozen=True)
class RegressionCoefficient:
    term: str  # "(Intercept)", then the predictors in order
    estimate: float
    standard_error: float
    t: float
    df: int
    p_value: float
    conf_level: float
    ci_lower: float
    ci_upper: float
    vif: float | None = None  # predictors only, when there are two or more


@dataclass(frozen=True)
class RegressionFit:
    r_squared: float
    adjusted_r_squared: float
    residual_standard_error: float
    f_statistic: float
    df_model: int
    df_residual: int
    p_value: float


@dataclass(frozen=True)
class FittedLine:
    """The fitted mean response and its pointwise interval over the observed predictor range.

    Calculated in R for models with one predictor, so that a graph draws stored numbers.
    """

    predictor: str
    conf_level: float
    x: tuple[float, ...]  # ascending, from the smallest to the largest observed value
    estimate: tuple[float, ...]
    ci_lower: tuple[float, ...]
    ci_upper: tuple[float, ...]


@dataclass(frozen=True)
class InfluenceRecord:
    name: str
    value: float | None  # None when it is not defined for any unit
    unit_id: str | None
    note: str


@dataclass(frozen=True)
class RegressionResult:
    method: AnalysisMethod
    n_units: int
    coefficients: tuple[RegressionCoefficient, ...]
    fit: RegressionFit
    influence: tuple[InfluenceRecord, ...]
    variable_summaries: tuple[VariableSummary, ...]  # response, then predictors
    diagnostics: tuple[Diagnostic, ...]
    warnings: tuple[str, ...]
    excluded_units: tuple[str, ...] = ()
    fitted_line: FittedLine | None = None  # None: several predictors, or an older revision
    environment: dict[str, Any] = field(default_factory=dict)
    model: dict[str, Any] = field(default_factory=dict)

    @property
    def experimental_units(self) -> int:
        return self.n_units

    def to_dict(self) -> dict[str, Any]:
        line = self.fitted_line
        return {
            "family": FAMILY,
            "method": str(self.method),
            "n_units": self.n_units,
            "excluded_units": list(self.excluded_units),
            "coefficients": [c.__dict__ for c in self.coefficients],
            "fit": self.fit.__dict__,
            "fitted_line": None
            if line is None
            else {k: list(v) if isinstance(v, tuple) else v for k, v in vars(line).items()},
            "influence": [i.__dict__ for i in self.influence],
            "variable_summaries": [v.__dict__ for v in self.variable_summaries],
            "diagnostics": [{**d.__dict__, "df": list(d.df)} for d in self.diagnostics],
            "warnings": list(self.warnings),
            "environment": self.environment,
            "model": self.model,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> RegressionResult:
        line = data.get("fitted_line")  # absent in revisions stored before ADR-025
        return cls(
            method=AnalysisMethod(data["method"]),
            n_units=data["n_units"],
            excluded_units=tuple(data.get("excluded_units", ())),
            coefficients=tuple(RegressionCoefficient(**c) for c in data["coefficients"]),
            fit=RegressionFit(**data["fit"]),
            fitted_line=None
            if line is None
            else FittedLine(**{k: tuple(v) if isinstance(v, list) else v for k, v in line.items()}),
            influence=tuple(InfluenceRecord(**i) for i in data["influence"]),
            variable_summaries=tuple(VariableSummary(**v) for v in data["variable_summaries"]),
            diagnostics=tuple(
                Diagnostic(**{**d, "df": tuple(d["df"])}) for d in data["diagnostics"]
            ),
            warnings=tuple(data["warnings"]),
            environment=dict(data.get("environment", {})),
            model=dict(data.get("model", {})),
        )


# ------------------------------------------------------------------- consistency
def _finite(result: RegressionResult) -> bool:
    values: list[float] = [
        v for c in result.coefficients for v in (
            c.estimate, c.standard_error, c.t, c.p_value, c.ci_lower, c.ci_upper, c.vif or 0.0
        )
    ]  # fmt: skip
    fit = result.fit
    values += [fit.r_squared, fit.adjusted_r_squared, fit.residual_standard_error]
    values += [fit.f_statistic, fit.p_value]
    values += [i.value for i in result.influence if i.value is not None]
    return all(math.isfinite(v) for v in values)


def check_regression_consistency(
    config: RegressionConfiguration, data: VariablesInput, result: RegressionResult
) -> list[str]:
    """Problems that make an engine result untrustworthy (never repaired).

    Besides the links between the stored numbers, the residuals are recomputed from the
    coefficients: least squares leaves them summing to zero and uncorrelated with every
    predictor, which no other set of coefficients does.
    """
    problems: list[str] = []
    names = config.predictor_names
    y = data.values(config.response_name)
    n, p = len(y), len(names)
    df = n - p - 1
    fit = result.fit
    if result.n_units != n:
        problems.append(f"the result counts {result.n_units} units; {n} were sent")
    if list(result.excluded_units) != list(data.excluded_units):
        problems.append("the units left out do not match the plan")
    if (fit.df_model, fit.df_residual) != (p, df):
        problems.append(f"the F test should have {p} and {df} df")
    if [c.term for c in result.coefficients] != [INTERCEPT, *names]:
        return [*problems, "the coefficients are not the intercept and the predictors in order"]
    summaries = [(v.variable, v.n) for v in result.variable_summaries]
    if summaries != [(name, n) for name in (config.response_name, *names)]:
        problems.append("variable summaries do not follow the model or count every unit")
    if not _finite(result):
        return [*problems, "non-finite values in the result"]
    problems += _coefficient_problems(config, result, df)
    problems += _fit_problems(fit, n, p)
    problems += _influence_problems(data, result)
    if (result.fitted_line is not None) != (p == 1):
        problems.append("a fitted line belongs to a model with one predictor, and only to that")
    problems = problems or _least_squares_problems(data, names, y, result)
    return problems or _line_problems(config, data, result)


def _line_problems(
    config: RegressionConfiguration, data: VariablesInput, result: RegressionResult
) -> list[str]:
    """The line must be the stored coefficients, and the band their interval, at each point."""
    line = result.fitted_line
    if line is None:
        return []
    observed = data.values(config.predictor_names[0])
    count, n = len(line.x), len(observed)
    if line.predictor != config.predictor_names[0]:
        return ["the fitted line belongs to another predictor"]
    if abs(line.conf_level - (1 - config.alpha)) > 1e-12:
        return ["the fitted line's confidence level does not match alpha"]
    if {len(line.estimate), len(line.ci_lower), len(line.ci_upper)} != {count} or count < 2:
        return ["the fitted line is incomplete"]
    if not all(map(math.isfinite, (*line.x, *line.estimate, *line.ci_lower, *line.ci_upper))):
        return ["non-finite values in the fitted line"]
    if any(b <= a for a, b in zip(line.x[:-1], line.x[1:], strict=True)):
        return ["the points of the fitted line are not in ascending order"]
    if (line.x[0], line.x[-1]) != (min(observed), max(observed)):
        return ["the fitted line does not cover exactly the observed range"]
    intercept, slope = result.coefficients
    quantile = (slope.ci_upper - slope.ci_lower) / 2 / slope.standard_error  # Student's t
    mean = math.fsum(observed) / n
    sxx = math.fsum((v - mean) ** 2 for v in observed)
    scale = max(abs(intercept.estimate), abs(slope.estimate) * max(map(abs, observed)))
    floor = 1e-9 * scale
    for x, estimate, low, high in zip(
        line.x, line.estimate, line.ci_lower, line.ci_upper, strict=True
    ):
        expected = math.fsum((intercept.estimate, slope.estimate * x))
        if not math.isclose(estimate, expected, rel_tol=1e-9, abs_tol=floor):
            return ["the fitted line does not follow from the coefficients"]
        spread = math.sqrt(1 / n + (x - mean) ** 2 / sxx)
        half = quantile * result.fit.residual_standard_error * spread
        if not all(
            math.isclose(side, half, rel_tol=1e-6, abs_tol=floor)
            for side in (estimate - low, high - estimate)
        ):
            return ["the band of the fitted line does not follow from the fit"]
    return []


def _coefficient_problems(
    config: RegressionConfiguration, result: RegressionResult, df: int
) -> list[str]:
    problems = []
    several = len(config.predictors) > 1
    for c in result.coefficients:
        if c.df != df or not 0 <= c.p_value <= 1 or c.standard_error <= 0:
            problems.append(f"{c.term}: the df, p-value or standard error is out of range")
        elif not math.isclose(c.t, c.estimate / c.standard_error, rel_tol=1e-9, abs_tol=1e-12):
            problems.append(f"{c.term}: t is not the estimate over its standard error")
        if not c.ci_lower <= c.estimate <= c.ci_upper:
            problems.append(f"{c.term}: the estimate lies outside its confidence interval")
        if abs(c.conf_level - (1 - config.alpha)) > 1e-12:
            problems.append(f"{c.term}: the confidence level does not match alpha")
        if (c.vif is not None) != (several and c.term != INTERCEPT):
            problems.append(f"{c.term}: a variance inflation factor is missing or misplaced")
        elif c.vif is not None and c.vif < 1 - 1e-9:
            problems.append(f"{c.term}: a variance inflation factor cannot be below 1")
    return problems


def _fit_problems(fit: RegressionFit, n: int, p: int) -> list[str]:
    r2, df = fit.r_squared, n - p - 1
    if not 0 <= r2 < 1 or not 0 <= fit.p_value <= 1 or fit.residual_standard_error <= 0:
        return ["R squared, the overall p-value or the residual standard error is out of range"]
    problems = []
    adjusted = 1 - (1 - r2) * (n - 1) / df
    if not math.isclose(fit.adjusted_r_squared, adjusted, rel_tol=1e-9, abs_tol=1e-9):
        problems.append("adjusted R squared does not follow from R squared")
    # 1 - R squared loses digits when the fit is nearly exact, so its rounding is allowed for
    tolerance = 1e-9 + 1e-14 / (1 - r2)
    f = (r2 / p) / ((1 - r2) / df)
    if not math.isclose(fit.f_statistic, f, rel_tol=tolerance, abs_tol=1e-9):
        problems.append("F does not follow from R squared")
    return problems


def _influence_problems(data: VariablesInput, result: RegressionResult) -> list[str]:
    if [i.name for i in result.influence] != [STUDENTIZED, LEVERAGE, COOK]:
        return ["the influence measures are not the expected three"]
    problems = []
    for record in result.influence:
        if (record.value is None) != (record.unit_id is None):
            problems.append(f"{record.name}: a value and its unit go together")
        elif record.unit_id is not None and record.unit_id not in data.unit_ids:
            problems.append(f"{record.name}: names a unit that was not sent")
        elif record.value is not None and record.value < 0:
            problems.append(f"{record.name}: cannot be negative")
    leverage = result.influence[1].value
    if leverage is not None and leverage > 1 + 1e-9:
        problems.append("a leverage cannot be above 1")
    return problems


def _least_squares_problems(
    data: VariablesInput, names: Sequence[str], y: Sequence[float], result: RegressionResult
) -> list[str]:
    problems = []
    columns = [data.values(name) for name in names]
    b0, *slopes = (c.estimate for c in result.coefficients)
    residuals = [
        math.fsum([value, -b0, *(-b * x[i] for b, x in zip(slopes, columns, strict=True))])
        for i, value in enumerate(y)
    ]
    n, fit = len(y), result.fit
    # rounding of the fitted values is proportional to the largest term in them
    scale = max(
        max(map(abs, y)),
        abs(b0),
        *(abs(b) * max(map(abs, x)) for b, x in zip(slopes, columns, strict=True)),
    )
    floor = 1e-9 * scale * math.sqrt(n)
    rss = math.fsum(r * r for r in residuals)
    if not math.isclose(
        math.sqrt(rss),
        fit.residual_standard_error * math.sqrt(fit.df_residual),
        rel_tol=1e-6,
        abs_tol=floor,
    ):
        problems.append("the residual standard error does not follow from the coefficients")
    if abs(math.fsum(residuals)) > math.sqrt(n) * floor + 1e-7 * math.sqrt(n * rss):
        problems.append("the residuals do not sum to zero: not the least-squares fit")
    for name, x, c in zip(names, columns, result.coefficients[1:], strict=True):
        mean = math.fsum(x) / n
        centred = [v - mean for v in x]
        sxx = math.fsum(v * v for v in centred)
        cross = math.fsum(v * r for v, r in zip(centred, residuals, strict=True))
        if abs(cross) > math.sqrt(sxx) * (floor + 1e-7 * math.sqrt(rss)):
            problems.append(f"the residuals are related to {name}: not the least-squares fit")
        expected = fit.residual_standard_error * math.sqrt((c.vif or 1.0) / sxx)
        if not math.isclose(c.standard_error, expected, rel_tol=1e-6):
            problems.append(f"{name}: the standard error does not follow from the data")
    return problems
