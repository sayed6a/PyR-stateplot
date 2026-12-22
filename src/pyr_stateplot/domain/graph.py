"""From a stored specification to the data a renderer draws (standard library only; ADR-010).

:func:`build_drawing` combines a :class:`GraphSpec` with the stored data and the stored
result. Graphs of groups are built here, scatter and line graphs in ``graph_xy``.

Design choices follow the project's source register: every observation is drawn by default
(weissgerber-2015), the meaning of error bars is always stated and n counts experimental
units (cumming-fidler-vaux-2007-error-bars).
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

from pyr_stateplot.domain.analysis import AnalysisRun, Comparison
from pyr_stateplot.domain.graph_heatmap import build_heatmap, heatmap_legend_text
from pyr_stateplot.domain.graph_histogram import build_histogram, histogram_legend_text
from pyr_stateplot.domain.graph_model import (
    GRAPH_SPEC_VERSION,
    GRAPH_TYPE_LABELS,
    LINKED_TYPES,
    MAX_DISTINCT_SERIES,
    MAX_HEATMAP_LEVELS,
    MEAN_TYPES,
    XY_TYPES,
    AnalysisReference,
    AnnotationKind,
    AnnotationSpec,
    AxisScale,
    AxisSpec,
    BinDrawing,
    BoxStats,
    Bracket,
    Centre,
    DrawingResult,
    ErrorBar,
    FitDisplay,
    FitDrawing,
    GraphDrawing,
    GraphInfo,
    GraphSpec,
    GraphStyle,
    GraphType,
    GroupDrawing,
    HeatDrawing,
    Palette,
    SeriesDrawing,
    validate_spec,
)
from pyr_stateplot.domain.graph_options import (
    COLOUR_SCALE_LABELS,
    LOW_CONTRAST,
    BinSpec,
    ColourAxis,
    ColourScale,
    contrast_on_white,
)
from pyr_stateplot.domain.graph_paired import build_paired_drawing, paired_legend_text
from pyr_stateplot.domain.graph_sources import (
    cell_name,
    check_source,
    linked_types,
    overall_test_text,
    result_sentences,
)
from pyr_stateplot.domain.graph_time import build_time_course, time_course_legend_text
from pyr_stateplot.domain.graph_xy import build_xy_drawing, xy_legend_text
from pyr_stateplot.domain.graphics import GraphicIssue, graphic_error, graphic_warning
from pyr_stateplot.domain.project import Severity
from pyr_stateplot.domain.reporting import format_number, format_p
from pyr_stateplot.domain.two_way import TwoWayConfiguration

__all__ = [  # the graph vocabulary is imported from here
    "GRAPH_SPEC_VERSION", "GRAPH_TYPE_LABELS", "LINKED_TYPES", "MAX_DISTINCT_SERIES",
    "MAX_HEATMAP_LEVELS", "MEAN_TYPES", "XY_TYPES",
    "AnalysisReference", "AnnotationKind", "AnnotationSpec", "AxisScale", "AxisSpec", "BinDrawing",
    "BinSpec", "BoxStats", "Bracket", "COLOUR_SCALE_LABELS", "Centre", "ColourAxis",
    "ColourScale", "DrawingResult", "ErrorBar", "FitDisplay", "FitDrawing", "GraphDrawing",
    "GraphInfo", "GraphSpec", "GraphStyle", "GraphType", "GroupDrawing", "HeatDrawing", "Palette",
    "SeriesDrawing", "box_stats", "build_drawing", "check_source", "legend_text", "linked_types",
    "overall_test_text", "quantile", "spread_offsets", "validate_spec",
]  # fmt: skip

FEW_POINTS = 5  # a box summarises five numbers; fewer observations are better shown as points
CLUSTER_WIDTH = 0.8  # of the distance between two clusters of groups
JITTER_HALF_WIDTH = 0.28  # of the distance between two groups
_SWARM_BINS = 40


def quantile(ordered: Sequence[float], p: float) -> float:
    """Type 7 sample quantile (linear interpolation; the default in R and NumPy)."""
    position = (len(ordered) - 1) * p
    below = math.floor(position)
    above = min(below + 1, len(ordered) - 1)
    return ordered[below] + (position - below) * (ordered[above] - ordered[below])


def box_stats(values: Sequence[float]) -> BoxStats:
    """Quartiles, and whiskers to the furthest observation within 1.5 IQR of the box."""
    ordered = sorted(values)
    q1, median, q3 = (quantile(ordered, p) for p in (0.25, 0.5, 0.75))
    reach = 1.5 * (q3 - q1)
    inside = [v for v in ordered if q1 - reach <= v <= q3 + reach]
    return BoxStats(
        median=median,
        q1=q1,
        q3=q3,
        whisker_low=min(inside[0], q1),
        whisker_high=max(inside[-1], q3),
        outliers=tuple(v for v in ordered if v < q1 - reach or v > q3 + reach),
    )


def spread_offsets(values: Sequence[float], low: float, high: float) -> tuple[float, ...]:
    """Deterministic sideways positions for values that would otherwise hide each other.

    Values closer together than one fortieth of the plotted range are spread evenly about the
    group's centre. Position within a group carries no information.
    """
    reach = (high - low) / _SWARM_BINS
    order = sorted(range(len(values)), key=lambda i: (values[i], i))
    offsets = [0.0] * len(values)
    start = 0
    while start < len(order):
        stop = start + 1
        while stop < len(order) and values[order[stop]] - values[order[start]] <= reach:
            stop += 1
        count = stop - start
        step = min(0.09, 2 * JITTER_HALF_WIDTH / max(1, count - 1))
        for place in range(count):
            offsets[order[start + place]] = (place - (count - 1) / 2) * step
        start = stop
    return tuple(offsets)


def _comparison(run: AnalysisRun, a: str | None, b: str | None) -> Comparison | None:
    assert run.result is not None
    return next((c for c in run.result.comparisons if {c.group_a, c.group_b} == {a, b}), None)


@dataclass(frozen=True)
class _Cell:
    """One group to draw: a level, or a combination of levels of two factors."""

    name: str
    key: tuple[str, str | None]
    position: float
    width: float
    series: int | None


def _cells(spec: GraphSpec, run: AnalysisRun | None) -> list[_Cell]:
    """The groups from left to right; levels of a second factor stand side by side."""
    if not spec.is_grouped:
        return [_Cell(v, (v, None), float(i), 1.0, None) for i, v in enumerate(spec.levels)]
    count = len(spec.series_levels)
    width = CLUSTER_WIDTH / count
    return [
        _Cell(
            cell_name(spec, run, level, other),
            (level, other),
            i + (j - (count - 1) / 2) * width,
            width,
            j,
        )
        for i, level in enumerate(spec.levels)
        for j, other in enumerate(spec.series_levels)
    ]


def _clean_values(
    cells: Sequence[_Cell],
    x_values: Sequence[object],
    y_values: Sequence[object],
    series_values: Sequence[object] | None,
) -> tuple[dict[str, list[float]], list[GraphicIssue]]:
    """Group the observations; every row that is not drawn is reported, never dropped quietly."""
    names = {cell.key: cell.name for cell in cells}
    groups: dict[str, list[float]] = {cell.name: [] for cell in cells}
    issues: list[GraphicIssue] = []
    no_group = missing = not_finite = other = not_numbers = 0
    second = series_values if series_values is not None else [None] * len(x_values)
    for x, y, by in zip(x_values, y_values, second, strict=True):
        if x is None or x == "" or (series_values is not None and (by is None or by == "")):
            no_group += 1
            continue
        name = names.get((str(x), None if series_values is None else str(by)))
        if name is None:
            other += 1
        elif y is None:
            missing += 1
        elif isinstance(y, bool) or not isinstance(y, int | float):
            not_numbers += 1
        elif not math.isfinite(y):
            not_finite += 1
        else:
            groups[name].append(float(y))
    if not_numbers:
        issues.append(graphic_error("not_numeric", "The value column does not hold numbers"))
    for count, code, why in (
        (no_group, "rows_without_group", "have no group"),
        (other, "rows_in_other_groups", "belong to groups that are not drawn"),
        (missing, "missing_values", "have no value"),
        (not_finite, "non_finite_values", "hold a value that is not finite"),
    ):
        if count:
            issues.append(graphic_warning(code, f"{count} row(s) are not drawn: they {why}"))
    empty = [name for name, values in groups.items() if not values]
    if empty and not not_numbers:
        issues.append(graphic_error("empty_group", f"No values to draw in: {', '.join(empty)}"))
    return groups, issues


def _size_issue(run: AnalysisRun | None, grouped: dict[str, list[float]]) -> GraphicIssue | None:
    """The values drawn must be the ones the linked result counted."""
    if run is None or run.result is None:
        return None
    stored = {g.group: g.n for g in run.result.group_summaries}
    wrong = [
        f"{name}: {len(values)} drawn, {stored[name]} analysed"
        for name, values in grouped.items()
        if name in stored and stored[name] != len(values)
    ]
    if not wrong:
        return None
    return graphic_error(
        "units_mismatch",
        f"The values drawn are not the ones the linked result used ({'; '.join(wrong[:3])})",
    )


def _interval(
    spec: GraphSpec, run: AnalysisRun | None, level: str
) -> tuple[float | None, float | None, float | None, GraphicIssue | None]:
    """Mean and error-bar ends for one group, from the stored result."""
    assert run is not None and run.result is not None
    summary = next((g for g in run.result.group_summaries if g.group == level), None)
    if summary is None:
        return None, None, None, graphic_error("group_missing", f"No stored mean for {level}")
    if spec.error_bar is ErrorBar.NONE:
        return summary.mean, None, None, None
    if spec.error_bar is ErrorBar.CI:
        if summary.ci_lower is None or summary.ci_upper is None:
            issue = graphic_error(
                "interval_not_stored",
                "This analysis revision was stored before group confidence intervals were",
                "Run the analysis again (Analysis › Run Again) and use the new revision.",
            )
            return summary.mean, None, None, issue
        return summary.mean, summary.ci_lower, summary.ci_upper, None
    half = summary.sd if spec.error_bar is ErrorBar.SD else summary.sd / math.sqrt(summary.n)
    return summary.mean, summary.mean - half, summary.mean + half, None


def _option_issues(spec: GraphSpec) -> list[GraphicIssue]:
    """Own colours that are too few or too pale, and reference lines outside the axis."""
    issues = []
    colours = spec.style.colours
    told_apart = len(spec.series_levels if spec.is_grouped else spec.levels)
    if colours and len(colours) < told_apart <= MAX_DISTINCT_SERIES:
        issues.append(
            graphic_error(
                "too_few_colours",
                f"{told_apart} things are told apart, but only {len(colours)} colour(s) chosen",
                "Choose one colour for each, or another palette.",
            )
        )
    pale = [c for c in colours if contrast_on_white(c) < LOW_CONTRAST]
    if pale:
        issues.append(
            graphic_warning(
                "low_contrast",
                f"Hard to see on white paper: {', '.join(pale)}",
                "Choose darker colours.",
            )
        )
    axes = spec.axes
    for line, low, high in (
        (axes.x_line, axes.x_min, axes.x_max),
        (axes.y_line, axes.y_min, axes.y_max),
    ):
        if line is not None and (
            (low is not None and line < low) or (high is not None and line > high)
        ):
            issues.append(
                graphic_warning(
                    "outside_limits",
                    f"The reference line at {line:g} lies outside the axis limits",
                    "Widen the limits or leave them empty.",
                )
            )
    return issues


def build_drawing(
    spec: GraphSpec,
    x_values: Sequence[object],
    y_values: Sequence[object],
    run: AnalysisRun | None = None,
    latest_result_revision: int | None = None,
    series_values: Sequence[object] | None = None,
    colour_values: Sequence[object] | None = None,
    unit_values: Sequence[object] | None = None,
) -> DrawingResult:
    """Turn a specification, the stored columns and the stored result into drawing data."""
    issues = validate_spec(spec)
    if issues:
        return DrawingResult(None, tuple(issues))
    issues = _option_issues(spec)
    if any(i.severity is Severity.ERROR for i in issues):
        return DrawingResult(None, tuple(issues))
    source_issues, notes = check_source(spec, run, latest_result_revision)
    source_issues = issues + source_issues
    issues = []
    if spec.graph_type is GraphType.HISTOGRAM:
        return build_histogram(spec, x_values, source_issues, notes)
    if spec.graph_type is GraphType.HEATMAP:
        assert colour_values is not None
        return build_heatmap(spec, x_values, y_values, colour_values, source_issues, notes)
    if spec.graph_type is GraphType.PAIRED:
        assert series_values is not None
        return build_paired_drawing(
            spec, x_values, y_values, series_values, run, source_issues, notes
        )
    if spec.is_xy:
        return build_xy_drawing(spec, x_values, y_values, series_values, run, source_issues, notes)
    if spec.graph_type is GraphType.TIME_COURSE:
        assert unit_values is not None
        return build_time_course(
            spec, x_values, y_values, unit_values, series_values, run, source_issues, notes
        )
    cells = _cells(spec, run)
    grouped, value_issues = _clean_values(
        cells, x_values, y_values, series_values if spec.is_grouped else None
    )
    issues += source_issues + value_issues

    def failed() -> bool:
        return any(i.severity is Severity.ERROR for i in issues)

    if not failed() and (size := _size_issue(run, grouped)) is not None:
        issues.append(size)
    if failed():
        return DrawingResult(None, tuple(issues), tuple(notes))

    log = spec.axes.y_scale is AxisScale.LOG10
    observed = [v for values in grouped.values() for v in values]
    if log:
        unusable = sum(v <= 0 for v in observed)
        if unusable:
            issues.append(
                graphic_error(
                    "log_non_positive",
                    f"{unusable} value(s) are zero or negative and have no place on a "
                    "logarithmic axis",
                    "Use a linear axis. Values are never shifted or left out to fit.",
                )
            )
            return DrawingResult(None, tuple(issues), tuple(notes))
    place = math.log10 if log else float
    low, high = place(min(observed)), place(max(observed))

    groups = []
    reported: set[str] = set()
    for cell in cells:
        level = cell.name
        values = grouped[level]
        centre = lower = upper = None
        if spec.centre is Centre.MEDIAN:
            centre = quantile(sorted(values), 0.5)
        elif spec.centre is Centre.MEAN:
            if spec.analysis is None:
                centre = math.fsum(values) / len(values)
            else:
                centre, lower, upper, issue = _interval(spec, run, level)
                if issue is not None and issue.code not in reported:
                    reported.add(issue.code)
                    issues.append(issue)
        box = None
        if spec.graph_type is GraphType.BOX:
            box = box_stats(values)
            if len(values) < FEW_POINTS:
                issues.append(
                    graphic_warning(
                        "few_points",
                        f"{level} has {len(values)} value(s): too few for a box plot",
                        "Use a graph of individual values instead.",
                    )
                )
        groups.append(
            GroupDrawing(
                level=level,
                values=tuple(values),
                offsets=spread_offsets([place(v) for v in values], low, high),
                centre=centre,
                lower=lower,
                upper=upper,
                box=box,
                position=cell.position,
                width=cell.width,
                series=cell.series,
            )
        )
    drawn = list(observed) if spec.show_points or spec.graph_type is GraphType.BOX else []
    drawn += [v for g in groups for v in (g.centre, g.lower, g.upper) if v is not None]
    if log and any(v <= 0 for v in drawn):
        issues.append(
            graphic_error(
                "log_non_positive",
                "An error bar reaches zero or below and cannot be drawn on a logarithmic axis",
                "Use a linear axis.",
            )
        )
    y_min, y_max = spec.axes.y_min, spec.axes.y_max
    hidden = sum(
        (y_min is not None and v < y_min) or (y_max is not None and v > y_max) for v in drawn
    )
    if hidden:
        issues.append(
            graphic_warning(
                "outside_limits",
                f"{hidden} value(s) or error-bar ends lie outside the axis limits",
                "Widen the limits or leave them empty.",
            )
        )

    brackets = []
    heading = None
    for annotation in spec.annotations:
        assert run is not None
        if annotation.kind is AnnotationKind.OVERALL_TEST:
            heading = overall_test_text(run)
            continue
        comparison = _comparison(run, annotation.group_a, annotation.group_b)
        if comparison is None:
            issues.append(
                graphic_error(
                    "comparison_missing",
                    f"The stored result has no comparison of {annotation.group_a} and "
                    f"{annotation.group_b}",
                )
            )
            continue
        index = sorted(
            (spec.levels.index(annotation.group_a), spec.levels.index(annotation.group_b))
        )
        brackets.append(Bracket(index[0], index[1], format_p(comparison.p_adjusted)))
    if failed():
        return DrawingResult(None, tuple(issues), tuple(notes))
    if not spec.show_points and spec.graph_type in MEAN_TYPES:
        notes.append("Individual values are not shown; consider showing them when groups are small")
    drawing = GraphDrawing(
        graph_type=spec.graph_type,
        groups=tuple(groups),
        show_points=spec.show_points,
        axes=spec.axes,
        style=spec.style,
        brackets=tuple(brackets),
        heading=heading,
        ticks=spec.levels,
        series_names=spec.series_levels,
        series_label=_second_factor(spec, run) if spec.is_grouped and run is not None else "",
    )
    return DrawingResult(drawing, tuple(issues), tuple(notes))


# ----------------------------------------------------------------- figure legend
def _second_factor(spec: GraphSpec, run: AnalysisRun) -> str:
    config = run.configuration
    assert isinstance(config, TwoWayConfiguration)
    swapped = spec.x_column_id == config.factor_b_column_id
    return config.factor_a if swapped else config.factor_b


def _second_factor_sentence(spec: GraphSpec, run: AnalysisRun) -> str:
    factor = _second_factor(spec, run)
    text = f"The key names the levels of {factor} ({', '.join(spec.series_levels)})"
    if spec.graph_type is GraphType.MEAN_CI:
        text += "; lines join the means of one level to show the interaction, not a trend"
    return text


def _reference_line_sentences(spec: GraphSpec) -> list[str]:
    """Lines typed in by the user are labelled as such (PRD §10.6)."""
    axes = spec.axes
    return [
        f"Dashed {way} line{f' ({label})' if label else ''}: {format_number(line)}, entered by "
        "hand and not calculated from these data"
        for way, line, label in (
            ("horizontal", axes.y_line, axes.y_line_label),
            ("vertical", axes.x_line, axes.x_line_label),
        )
        if line is not None
    ]


def legend_text(
    spec: GraphSpec, drawing: GraphDrawing, run: AnalysisRun | None, unit_type: str | None
) -> str:
    """A draft figure legend: what is drawn, how, n, the test, and lines entered by hand."""
    text = _drawing_legend(spec, drawing, run, unit_type)
    return " ".join([text, *(f"{s}." for s in _reference_line_sentences(spec))])


def _drawing_legend(
    spec: GraphSpec, drawing: GraphDrawing, run: AnalysisRun | None, unit_type: str | None
) -> str:
    """What is drawn, what error bars mean, n, and the test."""
    if spec.graph_type is GraphType.HISTOGRAM:
        return histogram_legend_text(spec, drawing)
    if spec.graph_type is GraphType.HEATMAP:
        return heatmap_legend_text(spec, drawing)
    if spec.is_xy:
        return xy_legend_text(spec, drawing, run, unit_type)
    if spec.graph_type is GraphType.PAIRED:
        return paired_legend_text(spec, drawing, run, unit_type)
    if spec.graph_type is GraphType.TIME_COURSE:
        return time_course_legend_text(spec, drawing, run, unit_type)
    sizes = ", ".join(f"{g.level} n = {len(g.values)}" for g in drawing.groups)
    sentences = []
    if spec.show_points:
        if unit_type:
            sentences.append(f"Points: one {unit_type} each ({sizes})")
        else:
            sentences.append(
                f"Points: one dataset row each ({sizes}); rows are not necessarily independent"
            )
    else:
        sentences.append(f"Group sizes: {sizes}" + (f" ({unit_type})" if unit_type else ""))
    if spec.graph_type is GraphType.BOX:
        sentences.append(
            "Boxes: median and quartiles; whiskers reach the furthest value within 1.5 "
            "interquartile ranges of the box"
        )
    if spec.centre is not Centre.NONE:
        marks = {GraphType.MEAN_CI: "Larger symbols", GraphType.BAR: "Bars from zero"}
        sentences.append(f"{marks.get(spec.graph_type, 'Horizontal lines')}: {spec.centre}")
    if spec.is_grouped and run is not None:
        sentences.append(_second_factor_sentence(spec, run))
    if spec.error_bar is ErrorBar.CI and run is not None and run.result is not None:
        level = run.result.group_summaries[0].conf_level or (1 - run.configuration.alpha)
        sentences.append(
            f"Error bars: {100 * level:g}% confidence interval of each mean (Student's t with "
            "that group's SD; not adjusted for the number of groups)"
        )
    elif spec.error_bar is ErrorBar.SD:
        sentences.append("Error bars: ± 1 standard deviation")
    elif spec.error_bar is ErrorBar.SEM:
        sentences.append("Error bars: ± 1 standard error of the mean")
    sentences += result_sentences(spec, run)
    if spec.axes.y_scale is AxisScale.LOG10:
        sentences.append("The vertical axis is logarithmic; the data are not transformed")
    return ". ".join(sentences) + "."
