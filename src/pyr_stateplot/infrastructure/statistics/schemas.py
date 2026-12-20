"""Versioned request/response schemas for R protocol 1.0 (PRD v1.1 section 13, ADR-009).

The response schema follows the section 13.3 shape (audit A-11) with group
summaries as an array of records (A-12) and comparisons that name both groups
explicitly (A-15). Unknown fields are rejected; numbers must be finite.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from pyr_stateplot.domain.analysis import (
    AnalysisMethod,
    AnalysisResult,
    Comparison,
    Diagnostic,
    EffectSize,
    GroupSummary,
    TestStatistic,
)

Finite = Annotated[float, Field(allow_inf_nan=False)]
Probability = Annotated[float, Field(ge=0.0, le=1.0, allow_inf_nan=False)]
Count = Annotated[int, Field(ge=0)]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class RequestColumns(Strict):
    unit_id: str
    group: str
    response: str


class RequestSettings(Strict):
    alpha: Annotated[float, Field(gt=0.0, lt=1.0)]
    variance_model: Literal["equal", "welch"]
    posthoc: Literal["tukey_hsd", "games_howell", "dunnett"]
    reference_level: str | None
    levels: Annotated[list[str], Field(min_length=2)]
    alternative: Literal["two_sided", "greater", "less"] = "two_sided"


class AnalysisRequest(Strict):
    protocol_version: Literal["1.0"]
    request_id: str
    analysis_id: str
    operation: Literal["one_way_anova"]
    input_data_path: str
    output_path: str
    columns: RequestColumns
    settings: RequestSettings


class ResponseSample(Strict):
    n_total: Count
    experimental_units: Count
    group_count: Count


class ResponseTest(Strict):
    statistic_name: Literal["F"]
    test_name: Literal["classical_f", "welch_f"]
    statistic: Annotated[float, Field(ge=0.0, allow_inf_nan=False)]
    df_numerator: Count
    df_denominator: Annotated[float, Field(gt=0.0, allow_inf_nan=False)]
    p_value: Probability
    sum_sq_between: Finite
    sum_sq_within: Finite
    mean_sq_between: Finite
    mean_sq_within: Finite


class ResponseGroup(Strict):
    group: str
    n: Annotated[int, Field(ge=1)]
    mean: Finite
    sd: Annotated[float, Field(ge=0.0, allow_inf_nan=False)]
    ci_lower: Finite
    ci_upper: Finite
    conf_level: Probability


class ResponseComparison(Strict):
    group_a: str
    group_b: str
    estimate: Finite
    ci_lower: Finite | None  # null: no lower limit (one-sided Dunnett only; checked below)
    ci_upper: Finite | None
    p_adjusted: Probability
    conf_level: Probability
    df: Finite | None = None


class ResponseEffectSize(Strict):
    name: Literal["eta_squared", "omega_squared"]
    value: Finite
    ci_lower: Finite | None
    ci_upper: Finite | None
    conf_level: Probability
    basis: str


class ResponseDiagnostic(Strict):
    diagnostic_id: Literal["shapiro_wilk_residuals", "brown_forsythe", "group_sd_ratio"]
    label: str
    computed: bool
    statistic_name: str | None
    statistic: Finite | None
    df: list[Finite]
    p_value: Probability | None
    note: str

    @model_validator(mode="after")
    def _values_when_computed(self) -> ResponseDiagnostic:
        if self.computed and self.statistic is None:
            raise ValueError("a computed diagnostic needs a statistic")
        return self


class ResponseEnvironment(Strict):
    engine: Literal["R"]
    r_version: str
    r_version_string: str
    platform: str
    packages: dict[str, str]


class ResponseError(Strict):
    type: str
    message: str


class DunnettCrossCheck(Strict):
    engine: Literal["mvtnorm::pmvt"]
    mvtnorm_version: str
    algorithm: str
    seed: int
    max_abs_difference: Annotated[float, Field(ge=0.0, allow_inf_nan=False)]
    max_error_estimate: Annotated[float, Field(ge=0.0, allow_inf_nan=False)]


class DunnettDetails(Strict):
    """How the Dunnett probabilities were obtained (ADR-022)."""

    control: str
    alternative: Literal["two_sided", "greater", "less"]
    critical_value: Annotated[float, Field(gt=0.0, allow_inf_nan=False)]
    statistics: list[Finite]
    probability_method: str
    cross_check: DunnettCrossCheck


class ResponseModel(Strict):
    formula: Literal["response ~ group"]
    fit: Literal["stats::aov", "stats::oneway.test"]
    posthoc: Literal["stats::TukeyHSD", "Games-Howell", "Dunnett"]
    variance_model: Literal["equal", "welch"]
    levels: list[str]
    conf_level: Probability
    centring: Finite  # constant subtracted before fitting (numerical accuracy only)
    dunnett: DunnettDetails | None = None

    @model_validator(mode="after")
    def _dunnett_details(self) -> ResponseModel:
        if (self.posthoc == "Dunnett") != (self.dunnett is not None):
            raise ValueError("Dunnett details belong to, and only to, Dunnett comparisons")
        return self


class AnalysisResponse(Strict):
    protocol_version: Literal["1.0"]
    request_id: str
    analysis_id: str
    status: Literal["completed", "failed"]
    method_id: Literal["one_way_anova"]
    model: ResponseModel | None = None
    sample_information: ResponseSample | None = None
    test: ResponseTest | None = None
    group_summaries: list[ResponseGroup] = []
    comparisons: list[ResponseComparison] = []
    effect_sizes: list[ResponseEffectSize] = []
    diagnostics: list[ResponseDiagnostic] = []
    warnings: list[str] = []
    environment: ResponseEnvironment
    error: ResponseError | None = None

    @model_validator(mode="after")
    def _complete_or_failed(self) -> AnalysisResponse:
        if self.status == "completed":
            missing = [
                name
                for name in ("model", "sample_information", "test")
                if getattr(self, name) is None
            ]
            if missing or not self.group_summaries or not self.comparisons or not self.effect_sizes:
                raise ValueError(f"a completed result is missing parts: {missing or 'records'}")
            if self.error is not None:
                raise ValueError("a completed result cannot carry an error")
            assert self.model is not None
            side = self.model.dunnett.alternative if self.model.dunnett else "two_sided"
            open_sides = {
                "two_sided": (False, False),
                "greater": (False, True),
                "less": (True, False),
            }[side]
            if any(
                (c.ci_lower is None, c.ci_upper is None) != open_sides for c in self.comparisons
            ):
                raise ValueError(f"interval limits do not match {side} comparisons")
        elif self.error is None:
            raise ValueError("a failed result must describe the error")
        return self

    def to_result(self) -> AnalysisResult:
        assert self.sample_information and self.test and self.model
        return AnalysisResult(
            method=AnalysisMethod.ONE_WAY_ANOVA,
            n_total=self.sample_information.n_total,
            experimental_units=self.sample_information.experimental_units,
            group_count=self.sample_information.group_count,
            test=TestStatistic(**self.test.model_dump()),
            group_summaries=tuple(GroupSummary(**g.model_dump()) for g in self.group_summaries),
            comparisons=tuple(Comparison(**c.model_dump()) for c in self.comparisons),
            diagnostics=tuple(
                Diagnostic(**{**d.model_dump(), "df": tuple(d.df)}) for d in self.diagnostics
            ),
            warnings=tuple(self.warnings),
            environment=self.environment.model_dump(),
            model=self.model.model_dump(exclude_none=True),
            effect_sizes=tuple(EffectSize(**e.model_dump()) for e in self.effect_sizes),
        )


def response_from_json(data: Any) -> AnalysisResponse:
    return AnalysisResponse.model_validate(data)
