"""The display tables of a stored result, whichever method family it belongs to."""

from __future__ import annotations

from pyr_stateplot.domain.analysis import AnalysisRun
from pyr_stateplot.domain.comparison_reporting import ResultTable, comparison_tables
from pyr_stateplot.domain.comparisons import ComparisonResult
from pyr_stateplot.domain.correlation import CorrelationResult
from pyr_stateplot.domain.descriptives import DescriptivesResult
from pyr_stateplot.domain.descriptives_reporting import descriptives_tables
from pyr_stateplot.domain.kruskal_reporting import kruskal_tables
from pyr_stateplot.domain.kruskal_wallis import KruskalWallisResult
from pyr_stateplot.domain.linear_regression import RegressionResult
from pyr_stateplot.domain.one_way_reporting import one_way_tables
from pyr_stateplot.domain.two_way import TwoWayResult
from pyr_stateplot.domain.two_way_reporting import two_way_tables
from pyr_stateplot.domain.variables_reporting import correlation_tables, regression_tables


def family_tables(run: AnalysisRun) -> list[ResultTable] | None:
    """Tables for the method families; ``None`` for one-way ANOVA (``one_way_tables``) and for
    a run without a result."""
    result = run.result
    if isinstance(result, ComparisonResult):
        return comparison_tables(run)
    if isinstance(result, TwoWayResult):
        return two_way_tables(run)
    if isinstance(result, KruskalWallisResult):
        return kruskal_tables(run)
    if isinstance(result, CorrelationResult):
        return correlation_tables(run)
    if isinstance(result, RegressionResult):
        return regression_tables(run)
    if isinstance(result, DescriptivesResult):
        return descriptives_tables(run)
    return None


def result_tables(run: AnalysisRun) -> list[ResultTable]:
    """The tables of any stored result, one-way ANOVA included; empty without a result."""
    tables = family_tables(run)
    return one_way_tables(run) if tables is None else tables
