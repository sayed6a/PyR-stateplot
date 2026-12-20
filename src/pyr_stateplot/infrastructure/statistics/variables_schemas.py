"""R protocol 1.0 request/response schemas for correlation and linear regression (ADR-023).

Same envelope as the other schemas (ADR-009): unknown fields are rejected, numbers must be
finite, and a completed response must carry every part.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import Field, model_validator

from pyr_stateplot.domain.analysis import AnalysisMethod, Diagnostic
from pyr_stateplot.domain.correlation import (
    SPEARMAN_EXACT_MAX_N,
    CorrelationEstimate,
    CorrelationResult,
    CorrelationTest,
    VariableSummary,
)
from pyr_stateplot.domain.linear_regression import (
    FittedLine,
    InfluenceRecord,
    RegressionCoefficient,
    RegressionFit,
    RegressionResult,
)
from pyr_stateplot.infrastructure.statistics.schemas import (
    Count,
    Finite,
    Probability,
    ResponseEnvironment,
    ResponseError,
    Strict,
)

NonNegative = Annotated[float, Field(ge=0.0, allow_inf_nan=False)]
Coefficient = Annotated[float, Field(ge=-1.0, le=1.0, allow_inf_nan=False)]
Level = Annotated[float, Field(gt=0.0, lt=1.0)]
Positive = Annotated[int, Field(ge=1)]


# ---------------------------------------------------------------- shared records
class VariableSummaryRecord(Strict):
    variable: str
    n: Positive
    mean: Finite
    sd: NonNegative
    median: Finite
    minimum: Finite
    maximum: Finite
    tied_values: Count


class VariablesDiagnostic(Strict):
    diagnostic_id: Literal["shapiro_x", "shapiro_y", "tied_values", "shapiro_residuals"]
    label: str
    computed: bool
    statistic_name: str | None
    statistic: Finite | None
    df: list[Finite]
    p_value: Probability | None
    note: str

    @model_validator(mode="after")
    def _values_when_computed(self) -> VariablesDiagnostic:
        if self.computed and self.statistic is None:
            raise ValueError("a computed diagnostic needs a statistic")
        return self


def _diagnostics(records: list[VariablesDiagnostic]) -> tuple[Diagnostic, ...]:
    return tuple(Diagnostic(**{**d.model_dump(), "df": tuple(d.df)}) for d in records)


# ------------------------------------------------------------------ correlation
class CorrelationSettings(Strict):
    method: Literal["pearson", "spearman"]
    alpha: Level
    x_name: str
    y_name: str


class CorrelationRequest(Strict):
    protocol_version: Literal["1.0"]
    request_id: str
    analysis_id: str
    operation: Literal["correlation"]
    input_data_path: str
    output_path: str
    settings: CorrelationSettings


class CrossCheck(Strict):
    engine: str
    max_abs_difference: NonNegative


class CorrelationModel(Strict):
    family: Literal["correlation"]
    method: Literal["pearson", "spearman"]
    test: Literal["stats::cor.test"]
    spearman_exact_max_n: int
    cross_check: CrossCheck | None

    @model_validator(mode="after")
    def _same_rule(self) -> CorrelationModel:
        if self.spearman_exact_max_n != SPEARMAN_EXACT_MAX_N:
            raise ValueError("R applied a different limit for exact p-values")
        return self


class CorrelationEstimateRecord(Strict):
    name: Literal["r", "rho"]
    value: Coefficient
    conf_level: Level | None
    ci_lower: Coefficient | None
    ci_upper: Coefficient | None
    ci_method: Literal["fisher_z"] | None


class CorrelationTestRecord(Strict):
    statistic_name: Literal["t", "S"]
    statistic: Finite
    df: Positive | None
    p_value: Probability
    p_method: Literal["t_distribution", "exact_permutation", "edgeworth_as89", "t_approximation"]
    exact_orderings: Positive | None
    p_less_than: Probability | None


class CorrelationResponse(Strict):
    protocol_version: Literal["1.0"]
    request_id: str
    analysis_id: str
    status: Literal["completed", "failed"]
    method_id: Literal["correlation"]
    model: CorrelationModel | None = None
    n_units: Positive | None = None
    estimate: CorrelationEstimateRecord | None = None
    test: CorrelationTestRecord | None = None
    r_squared: Probability | None = None
    variable_summaries: list[VariableSummaryRecord] = []
    diagnostics: list[VariablesDiagnostic] = []
    warnings: list[str] = []
    environment: ResponseEnvironment
    error: ResponseError | None = None

    @model_validator(mode="after")
    def _complete_or_failed(self) -> CorrelationResponse:
        if self.status == "completed":
            parts = ("model", "n_units", "estimate", "test")
            missing = [name for name in parts if getattr(self, name) is None]
            if missing or len(self.variable_summaries) != 2 or not self.diagnostics:
                raise ValueError(f"a completed result is missing parts: {missing or 'records'}")
            if self.error is not None:
                raise ValueError("a completed result cannot carry an error")
        elif self.error is None:
            raise ValueError("a failed result must describe the error")
        return self

    def to_result(self) -> CorrelationResult:
        assert self.model and self.n_units and self.estimate and self.test
        return CorrelationResult(
            method=AnalysisMethod(self.model.method),
            n_units=self.n_units,
            estimate=CorrelationEstimate(**self.estimate.model_dump()),
            test=CorrelationTest(**self.test.model_dump()),
            r_squared=self.r_squared,
            variable_summaries=tuple(
                VariableSummary(**v.model_dump()) for v in self.variable_summaries
            ),
            diagnostics=_diagnostics(self.diagnostics),
            warnings=tuple(self.warnings),
            environment=self.environment.model_dump(),
            model=self.model.model_dump(),
        )


# ------------------------------------------------------------ linear regression
class RegressionSettings(Strict):
    response: str
    predictors: Annotated[list[str], Field(min_length=1)]
    alpha: Level


class RegressionRequest(Strict):
    protocol_version: Literal["1.0"]
    request_id: str
    analysis_id: str
    operation: Literal["linear_regression"]
    input_data_path: str
    output_path: str
    settings: RegressionSettings


class RegressionModel(Strict):
    family: Literal["linear_regression"]
    fit: Literal["stats::lm"]
    intercept: Literal[True]
    response: str
    predictors: Annotated[list[str], Field(min_length=1)]
    multiplicity_adjustment: Literal["none"]


class RegressionCoefficientRecord(Strict):
    term: str
    estimate: Finite
    standard_error: NonNegative
    t: Finite
    df: Positive
    p_value: Probability
    conf_level: Level
    ci_lower: Finite
    ci_upper: Finite
    vif: NonNegative | None


class RegressionFitRecord(Strict):
    r_squared: Probability
    adjusted_r_squared: Annotated[float, Field(le=1.0, allow_inf_nan=False)]
    residual_standard_error: NonNegative
    f_statistic: NonNegative
    df_model: Positive
    df_residual: Positive
    p_value: Probability


class InfluenceRecordSchema(Strict):
    name: Literal["max_abs_studentized_residual", "max_leverage", "max_cooks_distance"]
    value: NonNegative | None
    unit_id: str | None
    note: str


class FittedLineRecord(Strict):
    predictor: str
    conf_level: Level
    x: Annotated[list[Finite], Field(min_length=2)]
    estimate: list[Finite]
    ci_lower: list[Finite]
    ci_upper: list[Finite]

    def to_line(self) -> FittedLine:
        return FittedLine(
            self.predictor, self.conf_level, tuple(self.x), tuple(self.estimate),
            tuple(self.ci_lower), tuple(self.ci_upper),
        )  # fmt: skip


class RegressionResponse(Strict):
    protocol_version: Literal["1.0"]
    request_id: str
    analysis_id: str
    status: Literal["completed", "failed"]
    method_id: Literal["linear_regression"]
    model: RegressionModel | None = None
    n_units: Positive | None = None
    coefficients: list[RegressionCoefficientRecord] = []
    fit: RegressionFitRecord | None = None
    fitted_line: FittedLineRecord | None = None  # one predictor only
    influence: list[InfluenceRecordSchema] = []
    variable_summaries: list[VariableSummaryRecord] = []
    diagnostics: list[VariablesDiagnostic] = []
    warnings: list[str] = []
    environment: ResponseEnvironment
    error: ResponseError | None = None

    @model_validator(mode="after")
    def _complete_or_failed(self) -> RegressionResponse:
        if self.status == "completed":
            missing = [name for name in ("model", "n_units", "fit") if getattr(self, name) is None]
            if missing or len(self.coefficients) < 2 or not self.diagnostics:
                raise ValueError(f"a completed result is missing parts: {missing or 'records'}")
            if len(self.influence) != 3:
                raise ValueError("a completed result needs the three influence measures")
            if self.error is not None:
                raise ValueError("a completed result cannot carry an error")
        elif self.error is None:
            raise ValueError("a failed result must describe the error")
        return self

    def to_result(self) -> RegressionResult:
        assert self.model and self.n_units and self.fit
        return RegressionResult(
            method=AnalysisMethod.LINEAR_REGRESSION,
            n_units=self.n_units,
            coefficients=tuple(RegressionCoefficient(**c.model_dump()) for c in self.coefficients),
            fit=RegressionFit(**self.fit.model_dump()),
            fitted_line=None if self.fitted_line is None else self.fitted_line.to_line(),
            influence=tuple(InfluenceRecord(**i.model_dump()) for i in self.influence),
            variable_summaries=tuple(
                VariableSummary(**v.model_dump()) for v in self.variable_summaries
            ),
            diagnostics=_diagnostics(self.diagnostics),
            warnings=tuple(self.warnings),
            environment=self.environment.model_dump(),
            model=self.model.model_dump(),
        )


def correlation_response_from_json(data: Any) -> CorrelationResponse:
    return CorrelationResponse.model_validate(data)


def regression_response_from_json(data: Any) -> RegressionResponse:
    return RegressionResponse.model_validate(data)
