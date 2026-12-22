"""What a graph may show of a stored result: suitable types, checks of the link and the text
of the result (standard library only; ADR-010, ADR-025)."""

from __future__ import annotations

from pyr_stateplot.domain.analysis import (
    ALTERNATIVE_LABELS,
    Alternative,
    AnalysisMethod,
    AnalysisRun,
    ReviewStatus,
)
from pyr_stateplot.domain.comparisons import (
    METHOD_LABELS,
    ComparisonConfiguration,
    ComparisonResult,
)
from pyr_stateplot.domain.correlation import CorrelationConfiguration
from pyr_stateplot.domain.descriptives import DescriptivesConfiguration
from pyr_stateplot.domain.graph_model import (
    MEAN_TYPES,
    AnalysisReference,
    AnnotationKind,
    GraphSpec,
    GraphType,
)
from pyr_stateplot.domain.graph_time import REPEATED, check_time_source
from pyr_stateplot.domain.graphics import GraphicIssue, graphic_error, graphic_warning
from pyr_stateplot.domain.kruskal_wallis import (
    P_EXACT,
    KruskalWallisConfiguration,
    KruskalWallisResult,
)
from pyr_stateplot.domain.linear_regression import RegressionConfiguration
from pyr_stateplot.domain.reporting import format_df, format_number, format_p
from pyr_stateplot.domain.two_way import (
    SS_LABELS,
    TwoWayConfiguration,
    TwoWayResult,
    cell_label,
)

PAIRED_ESTIMATES = {
    "mean_of_differences": "Mean difference",
    "pseudomedian": "Pseudomedian of the differences",
}


def linked_types(config: object) -> tuple[GraphType, ...]:
    """The graphs that show what an analysis compared, and nothing that it did not."""
    if isinstance(config, DescriptivesConfiguration):  # only time courses are drawn from one
        return (GraphType.TIME_COURSE,) if config.design_type == REPEATED else ()
    if isinstance(config, CorrelationConfiguration):
        return (GraphType.SCATTER,)
    if isinstance(config, RegressionConfiguration):
        return (GraphType.SCATTER,) if len(config.predictors) == 1 else ()
    if isinstance(config, ComparisonConfiguration) and config.paired:
        return (GraphType.PAIRED,)
    if isinstance(config, TwoWayConfiguration):
        return MEAN_TYPES
    if isinstance(config, KruskalWallisConfiguration):
        return (GraphType.STRIP, GraphType.BOX)
    return (GraphType.STRIP, GraphType.BOX, *MEAN_TYPES)


def pair_column(config: ComparisonConfiguration) -> str:
    """Matched pairs have their own column; otherwise the unit measured twice is the pair."""
    return config.pair_column_id or config.unit_column_id


def _columns_match(spec: GraphSpec, config: object) -> bool:
    """Does the graph use exactly the columns that the analysis used?"""
    used = (spec.x_column_id, spec.series_column_id, spec.y_column_id)
    if isinstance(config, CorrelationConfiguration):
        return (spec.x_column_id, spec.y_column_id) == (config.x_column_id, config.y_column_id)
    if isinstance(config, RegressionConfiguration):
        return len(config.predictors) == 1 and (spec.x_column_id, spec.y_column_id) == (
            config.predictors[0][0],
            config.response_column_id,
        )
    if isinstance(config, TwoWayConfiguration):
        a, b, y = config.factor_a_column_id, config.factor_b_column_id, config.outcome_column_id
        return used in ((a, b, y), (b, a, y))
    assert not isinstance(config, DescriptivesConfiguration)
    paired = isinstance(config, ComparisonConfiguration) and config.paired
    series = pair_column(config) if paired else None  # type: ignore[arg-type]
    return used == (config.group_column_id, series, config.outcome_column_id)  # type: ignore[attr-defined]


def _levels_match(spec: GraphSpec, config: object) -> bool:
    if spec.is_xy:
        return True
    if isinstance(config, TwoWayConfiguration):
        first, second = config.levels_a, config.levels_b
        if spec.x_column_id == config.factor_b_column_id:
            first, second = second, first
        return set(spec.levels) <= set(first) and set(spec.series_levels) <= set(second)
    if spec.graph_type is GraphType.PAIRED:  # the order gives the direction of the difference
        return spec.levels == tuple(config.levels)  # type: ignore[attr-defined]
    return set(spec.levels) <= set(config.levels)  # type: ignore[attr-defined]


def check_source(
    spec: GraphSpec, run: AnalysisRun | None, latest_result_revision: int | None
) -> tuple[list[GraphicIssue], list[str]]:
    """Is the linked result the one the graph claims, and is it still current?"""
    if spec.analysis is None:
        return [], []
    if run is None or run.result is None:
        return [
            graphic_error("analysis_missing", "The linked analysis result is not in the project")
        ], []
    issues: list[GraphicIssue] = []
    reference = AnalysisReference(run.analysis_id, run.revision, run.result_id or "")
    if reference != spec.analysis:
        issues.append(
            graphic_error("analysis_mismatch", "The linked result is not the one recorded here")
        )
    config = run.configuration
    if config.dataset_version_id != spec.dataset_version_id:
        issues.append(
            graphic_error(
                "dataset_mismatch", "The linked analysis used a different dataset version"
            )
        )
    if spec.graph_type not in linked_types(config):
        if isinstance(config, KruskalWallisConfiguration):
            message = "A rank test does not compare means, and none are stored with its result"
        else:
            message = "This type of graph does not show what the linked analysis compared"
        issues.append(
            graphic_error("type_mismatch", message, "Choose one of the other graph types.")
        )
    if isinstance(config, DescriptivesConfiguration):
        if spec.graph_type is not GraphType.TIME_COURSE:
            return issues, []
        issues += check_time_source(spec, config)
    elif not _columns_match(spec, config):
        issues.append(
            graphic_error("column_mismatch", "The linked analysis used different columns")
        )
    elif not _levels_match(spec, config):
        issues.append(
            graphic_error("level_mismatch", "The linked analysis did not include every group drawn")
        )
    if latest_result_revision is not None and latest_result_revision > run.revision:
        issues.append(
            graphic_warning(
                "stale_analysis",
                f"This graph shows revision {run.revision} of the analysis; revision "
                f"{latest_result_revision} is newer, so its numbers may be out of date",
                f"Choose Use Revision {latest_result_revision}, or keep the older one knowingly.",
            )
        )
    notes = []
    if run.review_status is not ReviewStatus.ACCEPTED:
        notes.append("The linked result has not been scientifically reviewed")
    if spec.graph_type in MEAN_TYPES and (
        getattr(config, "method", None) is AnalysisMethod.MANN_WHITNEY
    ):
        notes.append("The linked test compares ranks, not the means that are drawn")
    return issues, notes


def cell_name(spec: GraphSpec, run: AnalysisRun | None, level: str, other: str) -> str:
    """The name of a combination of levels, in the order of the analysis."""
    config = None if run is None else run.configuration
    if isinstance(config, TwoWayConfiguration) and spec.x_column_id == config.factor_b_column_id:
        return cell_label(other, level)
    return cell_label(level, other)


# ------------------------------------------------------------- text of the result
def overall_test_text(run: AnalysisRun) -> str:
    """The stored overall test, rounded for reading; one line for each test."""
    result = run.result
    assert result is not None
    if isinstance(result, ComparisonResult):
        test = result.test
        df = "" if test.df is None else f"({format_df(test.df)})"
        text = (
            f"{test.statistic_name}{df} = {format_number(test.statistic)}, {format_p(test.p_value)}"
        )
        if result.pairs is None:
            return text
        estimate = result.estimate
        return (
            f"{PAIRED_ESTIMATES.get(estimate.name, 'Difference')} {format_number(estimate.value)}, "
            f"{100 * estimate.conf_level:g}% CI {format_number(estimate.ci_lower)} to "
            f"{format_number(estimate.ci_upper)}\n{text}, {result.pairs} pairs"
        )
    if isinstance(result, KruskalWallisResult):
        test = result.test
        exact = " (exact)" if test.p_method == P_EXACT else ""
        return (
            f"{test.statistic_name}({test.df}) = {format_number(test.statistic)}, "
            f"{format_p(test.p_value)}{exact}"
        )
    if isinstance(result, TwoWayResult):
        config = run.configuration
        assert isinstance(config, TwoWayConfiguration)
        return "\n".join(
            f"{config.term_label(t.term)}: F({t.df}, {result.residual.df}) = "
            f"{format_number(t.f)}, {format_p(t.p_value)}"
            for t in result.terms
        )
    test = result.test
    name = "Welch's F" if run.configuration.welch else "F"
    return (
        f"{name}({test.df_numerator}, {format_df(test.df_denominator)}) = "
        f"{format_number(test.statistic)}, {format_p(test.p_value)}"
    )


def _overall_sentence(run: AnalysisRun) -> str:
    text = overall_test_text(run).replace("\n", "; ")
    result = run.result
    if isinstance(result, ComparisonResult):
        test = METHOD_LABELS[result.method]
        if result.pairs is not None:
            first, second = run.configuration.levels
            return f"Test: {test}; {text}; differences are {second} − {first}"
        first, second = run.configuration.levels
        estimate = result.estimate
        return (
            f"Test: {test}, {text}; {second} − {first} "
            f"{format_number(estimate.value)} ({100 * estimate.conf_level:g}% CI "
            f"{format_number(estimate.ci_lower)} to {format_number(estimate.ci_upper)})"
        )
    if isinstance(result, KruskalWallisResult):
        return f"Overall test: Kruskal–Wallis test, {text}"
    if isinstance(result, TwoWayResult):
        return f"Two-way ANOVA ({SS_LABELS[result.sums_of_squares]}): {text}"
    test = "Welch's one-way ANOVA" if run.configuration.welch else "one-way ANOVA"
    return f"Overall test: {test}, {text}"


def _pairwise_sentence(run: AnalysisRun) -> str:
    assert run.result is not None
    config = run.configuration
    count = len(run.result.comparisons)
    if isinstance(config, KruskalWallisConfiguration):
        return (
            "p-values above brackets: Dunn's test, Holm-adjusted for all "
            f"{count} pairwise comparisons"
        )
    if getattr(config, "dunnett", False):
        control = config.levels[0]
        alternative = Alternative(getattr(config, "alternative", Alternative.TWO_SIDED))
        two_sided = alternative == Alternative.TWO_SIDED
        side = "" if two_sided else f" ({ALTERNATIVE_LABELS[alternative]})"
        return (
            f"p-values above brackets: Dunnett{side}, adjusted for the {count} "
            f"comparisons with the control ({control})"
        )
    method = "Games–Howell" if config.welch else "Tukey HSD"
    return f"p-values above brackets: {method}, adjusted for all {count} pairwise comparisons"


def result_sentences(spec: GraphSpec, run: AnalysisRun | None) -> list[str]:
    """Legend sentences for the stored results that the graph shows."""
    if run is None or run.result is None:
        return []
    kinds = {a.kind for a in spec.annotations}
    found = []
    if AnnotationKind.OVERALL_TEST in kinds:
        found.append(_overall_sentence(run))
    if AnnotationKind.PAIRWISE_P in kinds:
        found.append(_pairwise_sentence(run))
    return found
