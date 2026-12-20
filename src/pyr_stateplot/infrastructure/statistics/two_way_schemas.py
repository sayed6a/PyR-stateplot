"""R protocol 1.0 request/response schemas for two-way ANOVA (ADR-021).

Same envelope as the other schemas (ADR-009): unknown fields are rejected, numbers must be
finite, and a completed response must carry every part.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import Field, model_validator

from pyr_stateplot.domain.analysis import AnalysisMethod, Diagnostic
from pyr_stateplot.domain.two_way import (
    CellSummary,
    Residual,
    SumsOfSquares,
    TermEffect,
    TermTest,
    TwoWayResult,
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
SSType = Literal["type_ii", "type_iii"]
Levels = Annotated[list[str], Field(min_length=2)]


class TwoWaySettings(Strict):
    levels_a: Levels
    levels_b: Levels
    alpha: Annotated[float, Field(gt=0.0, lt=1.0)]
    sums_of_squares: SSType


class TwoWayRequest(Strict):
    protocol_version: Literal["1.0"]
    request_id: str
    analysis_id: str
    operation: Literal["two_way_anova"]
    input_data_path: str
    output_path: str
    settings: TwoWaySettings


class TwoWayModel(Strict):
    family: Literal["two_way_anova"]
    formula: Literal["response ~ A + B + A:B"]
    fit: Literal["stats::lm.fit"]
    sums_of_squares: SSType
    contrasts: Literal["contr.treatment", "contr.sum"]
    levels_a: Levels
    levels_b: Levels
    conf_level: Probability
    centring: Finite


class TwoWaySample(Strict):
    n_total: Count
    experimental_units: Count
    balanced: bool


class TermRecord(Strict):
    term: Literal["factor_a", "factor_b", "interaction"]
    df: Annotated[int, Field(ge=1)]
    sum_sq: Finite
    mean_sq: Finite
    f: Finite
    p_value: Probability


class ResidualRecord(Strict):
    df: Annotated[int, Field(ge=1)]
    sum_sq: NonNegative
    mean_sq: NonNegative


class CellRecord(Strict):
    level_a: str
    level_b: str
    n: Annotated[int, Field(ge=2)]
    mean: Finite
    sd: NonNegative
    ci_lower: Finite
    ci_upper: Finite
    conf_level: Probability


class TermEffectRecord(Strict):
    term: Literal["factor_a", "factor_b", "interaction"]
    name: Literal["partial_eta_squared"]
    value: Finite
    ci_lower: Finite | None = None
    ci_upper: Finite | None = None
    conf_level: Probability
    basis: str


class TwoWayDiagnostic(Strict):
    diagnostic_id: Literal["shapiro_wilk_residuals", "brown_forsythe", "cell_sd_ratio"]
    label: str
    computed: bool
    statistic_name: str | None
    statistic: Finite | None
    df: list[Finite]
    p_value: Probability | None
    note: str

    @model_validator(mode="after")
    def _values_when_computed(self) -> TwoWayDiagnostic:
        if self.computed and self.statistic is None:
            raise ValueError("a computed diagnostic needs a statistic")
        return self


class TwoWayResponse(Strict):
    protocol_version: Literal["1.0"]
    request_id: str
    analysis_id: str
    status: Literal["completed", "failed"]
    method_id: Literal["two_way_anova"]
    model: TwoWayModel | None = None
    sample_information: TwoWaySample | None = None
    sums_of_squares: SSType | None = None
    terms: list[TermRecord] = []
    residual: ResidualRecord | None = None
    cell_summaries: list[CellRecord] = []
    effect_sizes: list[TermEffectRecord] = []
    diagnostics: list[TwoWayDiagnostic] = []
    warnings: list[str] = []
    environment: ResponseEnvironment
    error: ResponseError | None = None

    @model_validator(mode="after")
    def _complete_or_failed(self) -> TwoWayResponse:
        if self.status == "completed":
            missing = [
                name
                for name in ("model", "sample_information", "sums_of_squares", "residual")
                if getattr(self, name) is None
            ]
            if missing or len(self.terms) != 3 or len(self.cell_summaries) < 4:
                raise ValueError(f"a completed result is missing parts: {missing or 'records'}")
            if len(self.effect_sizes) != 3:
                raise ValueError("a completed result needs one effect size per term")
            if self.error is not None:
                raise ValueError("a completed result cannot carry an error")
        elif self.error is None:
            raise ValueError("a failed result must describe the error")
        return self

    def to_result(self) -> TwoWayResult:
        assert self.sample_information and self.residual and self.model and self.sums_of_squares
        return TwoWayResult(
            method=AnalysisMethod.TWO_WAY_ANOVA,
            n_total=self.sample_information.n_total,
            experimental_units=self.sample_information.experimental_units,
            sums_of_squares=SumsOfSquares(self.sums_of_squares),
            balanced=self.sample_information.balanced,
            terms=tuple(TermTest(**t.model_dump()) for t in self.terms),
            residual=Residual(**self.residual.model_dump()),
            cell_summaries=tuple(CellSummary(**c.model_dump()) for c in self.cell_summaries),
            effect_sizes=tuple(TermEffect(**e.model_dump()) for e in self.effect_sizes),
            diagnostics=tuple(
                Diagnostic(**{**d.model_dump(), "df": tuple(d.df)}) for d in self.diagnostics
            ),
            warnings=tuple(self.warnings),
            environment=self.environment.model_dump(),
            model=self.model.model_dump(),
        )


def two_way_response_from_json(data: Any) -> TwoWayResponse:
    return TwoWayResponse.model_validate(data)
