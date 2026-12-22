"""R protocol 1.0 request/response schemas for descriptive statistics (ADR-024).

Same envelope as the other schemas (ADR-009): unknown fields are rejected and numbers must be
finite. A statistic that a series is too small for is null, never zero.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import Field, model_validator

from pyr_stateplot.domain.descriptives import DescriptivesResult, SeriesKind, SeriesSummary
from pyr_stateplot.infrastructure.statistics.schemas import (
    Count,
    Finite,
    ResponseEnvironment,
    ResponseError,
    Strict,
)

NonNegative = Annotated[float, Field(ge=0.0, allow_inf_nan=False)]
Level = Annotated[float, Field(gt=0.0, lt=1.0)]
Kind = Literal["group", "condition", "difference", "combination", "variable", "time"]


class DescriptivesSettings(Strict):
    alpha: Level
    labels: Annotated[list[str], Field(min_length=1)]
    kinds: Annotated[list[Kind], Field(min_length=1)]


class DescriptivesRequest(Strict):
    protocol_version: Literal["1.0"]
    request_id: str
    analysis_id: str
    operation: Literal["descriptives"]
    input_data_path: str
    output_path: str
    settings: DescriptivesSettings


class DescriptivesModel(Strict):
    family: Literal["descriptives"]
    quantile_type: Literal[7]
    sd_divisor: Literal["n - 1"]
    mean_interval: Literal["t"]
    conf_level: Level


class SeriesRecord(Strict):
    label: str
    kind: Kind
    n: Count
    missing: Count
    mean: Finite | None
    sd: NonNegative | None
    ci_lower: Finite | None
    ci_upper: Finite | None
    median: Finite | None
    q1: Finite | None
    q3: Finite | None
    minimum: Finite | None
    maximum: Finite | None


class DescriptivesResponse(Strict):
    protocol_version: Literal["1.0"]
    request_id: str
    analysis_id: str
    status: Literal["completed", "failed"]
    method_id: Literal["descriptives"]
    model: DescriptivesModel | None = None
    series: list[SeriesRecord] = []
    warnings: list[str] = []
    environment: ResponseEnvironment
    error: ResponseError | None = None

    @model_validator(mode="after")
    def _complete_or_failed(self) -> DescriptivesResponse:
        if self.status == "completed":
            if self.model is None or not self.series:
                raise ValueError("a completed result is missing parts")
            if self.error is not None:
                raise ValueError("a completed result cannot carry an error")
        elif self.error is None:
            raise ValueError("a failed result must describe the error")
        return self

    def to_result(self, independent_units: int) -> DescriptivesResult:
        assert self.model is not None
        return DescriptivesResult(
            independent_units=independent_units,
            conf_level=self.model.conf_level,
            series=tuple(
                SeriesSummary(**{**s.model_dump(), "kind": SeriesKind(s.kind)}) for s in self.series
            ),
            warnings=tuple(self.warnings),
            environment=self.environment.model_dump(),
            model=self.model.model_dump(),
        )


def descriptives_response_from_json(data: Any) -> DescriptivesResponse:
    return DescriptivesResponse.model_validate(data)
