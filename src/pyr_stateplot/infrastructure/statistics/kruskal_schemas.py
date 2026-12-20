"""R protocol 1.0 request/response schemas for the Kruskal-Wallis test (ADR-022).

Same envelope as the other schemas (ADR-009): unknown fields are rejected, numbers must be
finite, and a completed response must carry every part.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import Field, model_validator

from pyr_stateplot.domain.analysis import AnalysisMethod, Diagnostic
from pyr_stateplot.domain.kruskal_wallis import (
    EXACT_MAX_ASSIGNMENTS,
    DunnComparison,
    KruskalWallisResult,
    KruskalWallisTest,
    RankEffect,
    RankGroupSummary,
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


class KruskalWallisSettings(Strict):
    levels: Annotated[list[str], Field(min_length=3)]
    alpha: Annotated[float, Field(gt=0.0, lt=1.0)]
    posthoc: Literal["dunn"]
    p_adjustment: Literal["holm"]


class KruskalWallisRequest(Strict):
    protocol_version: Literal["1.0"]
    request_id: str
    analysis_id: str
    operation: Literal["kruskal_wallis"]
    input_data_path: str
    output_path: str
    settings: KruskalWallisSettings


class KruskalWallisModel(Strict):
    family: Literal["kruskal_wallis"]
    test: Literal["stats::kruskal.test"]
    posthoc: Literal["Dunn"]
    p_adjustment: Literal["holm"]
    levels: list[str]
    quantile_type: Literal[7]
    exact_max_assignments: Finite

    @model_validator(mode="after")
    def _same_rule(self) -> KruskalWallisModel:
        if self.exact_max_assignments != EXACT_MAX_ASSIGNMENTS:
            raise ValueError("R applied a different limit for exact p-values")
        return self


class KruskalWallisSample(Strict):
    n_total: Count
    experimental_units: Count
    group_count: Count


class KruskalWallisTestRecord(Strict):
    statistic_name: Literal["H"]
    statistic: NonNegative
    df: Annotated[int, Field(ge=1)]
    p_value: Probability
    p_method: Literal["chi_squared_approximation", "exact_permutation"]
    tie_correction: Annotated[float, Field(gt=0.0, le=1.0, allow_inf_nan=False)]
    tied_values: Count
    p_chi_squared: Probability
    p_exact: Probability | None
    exact_assignments: Annotated[int, Field(ge=1)] | None

    @model_validator(mode="after")
    def _one_method(self) -> KruskalWallisTestRecord:
        exact = self.p_method == "exact_permutation"
        if exact != (self.p_exact is not None) or exact != (self.exact_assignments is not None):
            raise ValueError("the exact p-value and its count go with, and only with, its method")
        if self.p_value != (self.p_exact if exact else self.p_chi_squared):
            raise ValueError("p_value is not the p-value its method names")
        return self


class RankGroupRecord(Strict):
    group: str
    n: Annotated[int, Field(ge=2)]
    median: Finite
    q1: Finite
    q3: Finite
    minimum: Finite
    maximum: Finite
    mean_rank: Annotated[float, Field(ge=1.0, allow_inf_nan=False)]


class DunnRecord(Strict):
    group_a: str
    group_b: str
    mean_rank_difference: Finite
    z: Finite
    p_unadjusted: Probability
    p_adjusted: Probability


class RankEffectRecord(Strict):
    name: Literal["epsilon_squared"]
    value: Annotated[float, Field(ge=0.0, le=1.0, allow_inf_nan=False)]
    basis: str


class KruskalWallisDiagnostic(Strict):
    diagnostic_id: Literal["tie_correction", "smallest_group", "group_iqr_ratio"]
    label: str
    computed: bool
    statistic_name: str | None
    statistic: Finite | None
    df: list[Finite]
    p_value: Probability | None
    note: str

    @model_validator(mode="after")
    def _values_when_computed(self) -> KruskalWallisDiagnostic:
        if self.computed and self.statistic is None:
            raise ValueError("a computed diagnostic needs a statistic")
        return self


class KruskalWallisResponse(Strict):
    protocol_version: Literal["1.0"]
    request_id: str
    analysis_id: str
    status: Literal["completed", "failed"]
    method_id: Literal["kruskal_wallis"]
    model: KruskalWallisModel | None = None
    sample_information: KruskalWallisSample | None = None
    test: KruskalWallisTestRecord | None = None
    group_summaries: list[RankGroupRecord] = []
    comparisons: list[DunnRecord] = []
    effect_sizes: list[RankEffectRecord] = []
    diagnostics: list[KruskalWallisDiagnostic] = []
    warnings: list[str] = []
    environment: ResponseEnvironment
    error: ResponseError | None = None

    @model_validator(mode="after")
    def _complete_or_failed(self) -> KruskalWallisResponse:
        if self.status == "completed":
            missing = [
                name
                for name in ("model", "sample_information", "test")
                if getattr(self, name) is None
            ]
            if missing or len(self.group_summaries) < 3 or len(self.comparisons) < 3:
                raise ValueError(f"a completed result is missing parts: {missing or 'records'}")
            if len(self.effect_sizes) != 1:
                raise ValueError("a completed result needs epsilon squared")
            if self.error is not None:
                raise ValueError("a completed result cannot carry an error")
        elif self.error is None:
            raise ValueError("a failed result must describe the error")
        return self

    def to_result(self) -> KruskalWallisResult:
        assert self.sample_information and self.test and self.model
        return KruskalWallisResult(
            method=AnalysisMethod.KRUSKAL_WALLIS,
            n_total=self.sample_information.n_total,
            experimental_units=self.sample_information.experimental_units,
            group_count=self.sample_information.group_count,
            test=KruskalWallisTest(**self.test.model_dump()),
            group_summaries=tuple(RankGroupSummary(**g.model_dump()) for g in self.group_summaries),
            comparisons=tuple(DunnComparison(**c.model_dump()) for c in self.comparisons),
            effect_sizes=tuple(RankEffect(**e.model_dump()) for e in self.effect_sizes),
            diagnostics=tuple(
                Diagnostic(**{**d.model_dump(), "df": tuple(d.df)}) for d in self.diagnostics
            ),
            warnings=tuple(self.warnings),
            environment=self.environment.model_dump(),
            model=self.model.model_dump(),
        )


def kruskal_wallis_response_from_json(data: Any) -> KruskalWallisResponse:
    return KruskalWallisResponse.model_validate(data)
