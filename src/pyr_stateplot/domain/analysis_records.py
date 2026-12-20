"""Stored analysis configurations and results of every method family (standard library only).

One-way ANOVA records (ADR-009, ADR-012) carry no ``family`` key and load as before; the
two-group comparisons (ADR-020) record ``family = "two_group_comparison"`` and two-way ANOVA
(ADR-021) ``family = "two_way_anova"`` and the Kruskal-Wallis test (ADR-022)
``family = "kruskal_wallis"``; correlation and linear regression (ADR-023) record
``family = "correlation"`` and ``family = "linear_regression"``, descriptive statistics
(ADR-024) ``family = "descriptives"``. An
unknown family is refused, never read as ANOVA.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from pyr_stateplot.domain.analysis import AnalysisConfiguration, AnalysisResult
from pyr_stateplot.domain.comparisons import FAMILY, ComparisonConfiguration, ComparisonResult
from pyr_stateplot.domain.correlation import FAMILY as CORRELATION
from pyr_stateplot.domain.correlation import CorrelationConfiguration, CorrelationResult
from pyr_stateplot.domain.descriptives import FAMILY as DESCRIPTIVES
from pyr_stateplot.domain.descriptives import DescriptivesConfiguration, DescriptivesResult
from pyr_stateplot.domain.kruskal_wallis import FAMILY as KRUSKAL_WALLIS
from pyr_stateplot.domain.kruskal_wallis import KruskalWallisConfiguration, KruskalWallisResult
from pyr_stateplot.domain.linear_regression import FAMILY as LINEAR_REGRESSION
from pyr_stateplot.domain.linear_regression import RegressionConfiguration, RegressionResult
from pyr_stateplot.domain.two_way import FAMILY as TWO_WAY
from pyr_stateplot.domain.two_way import TwoWayConfiguration, TwoWayResult

AnyConfiguration = (
    AnalysisConfiguration
    | ComparisonConfiguration
    | TwoWayConfiguration
    | KruskalWallisConfiguration
    | CorrelationConfiguration
    | RegressionConfiguration
    | DescriptivesConfiguration
)
AnyResult = (
    AnalysisResult
    | ComparisonResult
    | TwoWayResult
    | KruskalWallisResult
    | CorrelationResult
    | RegressionResult
    | DescriptivesResult
)


def configuration_from_dict(data: Mapping[str, Any]) -> AnyConfiguration:
    family = data.get("family")
    if family == FAMILY:
        return ComparisonConfiguration.from_dict(data)
    if family == TWO_WAY:
        return TwoWayConfiguration.from_dict(data)
    if family == KRUSKAL_WALLIS:
        return KruskalWallisConfiguration.from_dict(data)
    if family == CORRELATION:
        return CorrelationConfiguration.from_dict(data)
    if family == LINEAR_REGRESSION:
        return RegressionConfiguration.from_dict(data)
    if family == DESCRIPTIVES:
        return DescriptivesConfiguration.from_dict(data)
    if family is not None:
        raise ValueError(f"Unknown analysis family {family!r}")
    return AnalysisConfiguration.from_dict(data)


def result_from_dict(data: Mapping[str, Any]) -> AnyResult:
    family = data.get("family")
    if family == FAMILY:
        return ComparisonResult.from_dict(data)
    if family == TWO_WAY:
        return TwoWayResult.from_dict(data)
    if family == KRUSKAL_WALLIS:
        return KruskalWallisResult.from_dict(data)
    if family == CORRELATION:
        return CorrelationResult.from_dict(data)
    if family == LINEAR_REGRESSION:
        return RegressionResult.from_dict(data)
    if family == DESCRIPTIVES:
        return DescriptivesResult.from_dict(data)
    if family is not None:
        raise ValueError(f"Unknown analysis family {family!r}")
    return AnalysisResult.from_dict(data)
