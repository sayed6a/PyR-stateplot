"""R protocol 1.0 request/response schemas for the two-group comparisons (ADR-020).

Same envelope as the ANOVA schemas (ADR-009): unknown fields are rejected, numbers must
be finite, and a completed response must carry every part. The pairs left out under the
``exclude_incomplete_pairs`` policy are known to the plan, not to R; the engine attaches
them to the result.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import Field, model_validator

from pyr_stateplot.domain.analysis import AnalysisMethod, Diagnostic, EffectSize, GroupSummary
from pyr_stateplot.domain.comparisons import (
    ComparisonResult,
    ComparisonTest,
    DifferenceSummary,
    Estimate,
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
MethodName = Literal["welch_t", "student_t", "mann_whitney", "paired_t", "wilcoxon_signed_rank"]


class ComparisonSettings(Strict):
    method: MethodName
    levels: Annotated[list[str], Field(min_length=2, max_length=2)]
    alpha: Annotated[float, Field(gt=0.0, lt=1.0)]


class ComparisonRequest(Strict):
    protocol_version: Literal["1.0"]
    request_id: str
    analysis_id: str
    operation: Literal["two_sample", "paired"]
    input_data_path: str
    output_path: str
    settings: ComparisonSettings


class ComparisonModel(Strict):
    family: Literal["two_group_comparison"]
    operation: Literal["two_sample", "paired"]
    method: MethodName
    fit: str
    levels: Annotated[list[str], Field(min_length=2, max_length=2)]
    conf_level: Probability
    alternative: Literal["two_sided"]


class ComparisonSample(Strict):
    n_total: Count
    experimental_units: Count
    pairs: Count | None


class ComparisonTestRecord(Strict):
    test_name: MethodName
    statistic_name: Literal["t", "W", "V"]
    statistic: Finite
    df: Annotated[float, Field(gt=0.0, allow_inf_nan=False)] | None
    p_value: Probability
    p_value_method: Literal[
        "t distribution", "exact", "normal approximation with continuity correction"
    ]

    @model_validator(mode="after")
    def _df_for_t_only(self) -> ComparisonTestRecord:
        if (self.statistic_name == "t") != (self.df is not None):
            raise ValueError("degrees of freedom belong to t statistics only")
        return self


class EstimateRecord(Strict):
    name: Literal["mean_difference", "location_shift", "mean_of_differences", "pseudomedian"]
    value: Finite
    ci_lower: Finite
    ci_upper: Finite
    conf_level: Probability
    description: str


class GroupRecord(Strict):
    group: str
    n: Annotated[int, Field(ge=1)]
    mean: Finite
    sd: NonNegative
    median: Finite
    ci_lower: Finite
    ci_upper: Finite
    conf_level: Probability


class DifferenceRecord(Strict):
    n: Annotated[int, Field(ge=1)]
    mean: Finite
    sd: NonNegative
    median: Finite
    zero_differences: Count


class EffectRecord(Strict):
    name: Literal["cohens_d", "hedges_g", "cohens_dz", "rank_biserial"]
    value: Finite
    ci_lower: Finite | None = None
    ci_upper: Finite | None = None
    conf_level: Probability
    basis: str


class DiagnosticRecord(Strict):
    diagnostic_id: Literal[
        "shapiro_wilk_residuals",
        "shapiro_wilk_differences",
        "group_sd_ratio",
        "tied_values",
        "zero_differences",
    ]
    label: str
    computed: bool
    statistic_name: str | None
    statistic: Finite | None
    df: list[Finite]
    p_value: Probability | None
    note: str

    @model_validator(mode="after")
    def _values_when_computed(self) -> DiagnosticRecord:
        if self.computed and self.statistic is None:
            raise ValueError("a computed diagnostic needs a statistic")
        return self


class ComparisonResponse(Strict):
    protocol_version: Literal["1.0"]
    request_id: str
    analysis_id: str
    status: Literal["completed", "failed"]
    method_id: MethodName
    model: ComparisonModel | None = None
    sample_information: ComparisonSample | None = None
    test: ComparisonTestRecord | None = None
    estimate: EstimateRecord | None = None
    group_summaries: list[GroupRecord] = []
    difference_summary: DifferenceRecord | None = None
    effect_sizes: list[EffectRecord] = []
    diagnostics: list[DiagnosticRecord] = []
    warnings: list[str] = []
    environment: ResponseEnvironment
    error: ResponseError | None = None

    @model_validator(mode="after")
    def _complete_or_failed(self) -> ComparisonResponse:
        if self.status == "completed":
            missing = [
                name
                for name in ("model", "sample_information", "test", "estimate")
                if getattr(self, name) is None
            ]
            if missing or len(self.group_summaries) != 2 or not self.effect_sizes:
                raise ValueError(f"a completed result is missing parts: {missing or 'records'}")
            assert self.model is not None
            if (self.model.operation == "paired") != (self.difference_summary is not None):
                raise ValueError("a difference summary belongs to paired methods only")
            if self.error is not None:
                raise ValueError("a completed result cannot carry an error")
        elif self.error is None:
            raise ValueError("a failed result must describe the error")
        return self

    def to_result(self) -> ComparisonResult:
        assert self.sample_information and self.test and self.estimate and self.model
        diff = self.difference_summary
        return ComparisonResult(
            method=AnalysisMethod(self.method_id),
            n_total=self.sample_information.n_total,
            experimental_units=self.sample_information.experimental_units,
            pairs=self.sample_information.pairs,
            test=ComparisonTest(**self.test.model_dump()),
            estimate=Estimate(**self.estimate.model_dump()),
            group_summaries=tuple(GroupSummary(**g.model_dump()) for g in self.group_summaries),
            effect_sizes=tuple(EffectSize(**e.model_dump()) for e in self.effect_sizes),
            diagnostics=tuple(
                Diagnostic(**{**d.model_dump(), "df": tuple(d.df)}) for d in self.diagnostics
            ),
            warnings=tuple(self.warnings),
            difference_summary=None if diff is None else DifferenceSummary(**diff.model_dump()),
            environment=self.environment.model_dump(),
            model=self.model.model_dump(),
        )


def comparison_response_from_json(data: Any) -> ComparisonResponse:
    return ComparisonResponse.model_validate(data)
