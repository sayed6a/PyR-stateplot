"""Values over time: each unit's curve and the stored means at each time (ADR-030, slice 3).

Standard library only. The graph belongs to a stored descriptive result of a
repeated-measures design. Each unit's values are joined in order of time and never
averaged, smoothed or filled in: a missing value leaves a gap. The means, SDs and
intervals are the numbers stored with the result; only the half-width of an SEM bar is
derived from the stored SD and n, as for the other graphs of means.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

from pyr_stateplot.domain.analysis import AnalysisRun
from pyr_stateplot.domain.descriptives import (
    DescriptivesConfiguration,
    DescriptivesResult,
    SeriesSummary,
    repeated_labels,
)
from pyr_stateplot.domain.graph_model import (
    MAX_DISTINCT_SERIES,
    AxisScale,
    Centre,
    DrawingResult,
    ErrorBar,
    FitDisplay,
    GraphDrawing,
    GraphSpec,
    GroupDrawing,
    SeriesDrawing,
)
from pyr_stateplot.domain.graphics import GraphicIssue, graphic_error, graphic_warning
from pyr_stateplot.domain.project import Severity
from pyr_stateplot.domain.reporting import format_number

REPEATED = "repeated_measures"
DODGE = 0.012  # of the span of the times: means of treatments at one time stand apart
_NAMED = 3


def _text(value: object) -> str | None:
    if value is None:
        return None
    text = str(value)
    return text if text.strip() else None


def time_positions(levels: Sequence[str]) -> tuple[tuple[float, ...], bool]:
    """Times placed by value when every time is a number, else one step apart."""
    try:
        values = tuple(float(level) for level in levels)
    except ValueError:
        return tuple(float(i) for i in range(len(levels))), False
    if all(math.isfinite(v) for v in values) and len(set(values)) == len(values):
        return values, True
    return tuple(float(i) for i in range(len(levels))), False


def time_course_issues(spec: GraphSpec) -> list[GraphicIssue]:
    """Rules of the graph of values over time (independent of the data)."""
    issues = []
    if spec.analysis is None:
        issues.append(
            graphic_error(
                "time_without_analysis",
                "Values over time are drawn from a stored description of a repeated-measures "
                "design, so that the units and their times are the ones it counted",
                "Run Describe the Data on the design and make the graph from its result.",
            )
        )
    if not spec.unit_column_id:
        issues.append(graphic_error("missing_mapping", "Choose the column that names each unit"))
    levels = spec.levels
    if len(levels) < 2 or len(set(levels)) != len(levels) or "" in levels:
        issues.append(
            graphic_error("invalid_levels", "Two or more distinct times are needed to draw")
        )
    treatments = spec.series_levels
    if spec.series_column_id is None:
        if treatments:
            issues.append(graphic_error("invalid_levels", "Treatments need their column"))
    elif not treatments or len(set(treatments)) != len(treatments) or "" in treatments:
        issues.append(graphic_error("invalid_levels", "The treatments must be distinct"))
    elif len(treatments) > MAX_DISTINCT_SERIES:
        issues.append(
            graphic_error(
                "too_many_series",
                f"At most {MAX_DISTINCT_SERIES} treatments can be told apart; there are "
                f"{len(treatments)}",
                "Report the summaries from the analysis view.",
            )
        )
    if spec.unit_column_id in (spec.x_column_id, spec.y_column_id, spec.series_column_id):
        issues.append(graphic_error("same_column", "The unit column must differ from the others"))
    if spec.centre not in (Centre.NONE, Centre.MEAN):
        issues.append(
            graphic_error("summary_not_available", "Values over time show means, not medians")
        )
    if spec.error_bar is not ErrorBar.NONE and spec.centre is not Centre.MEAN:
        issues.append(
            graphic_error("error_bar_without_mean", "SD, SEM and CI error bars belong to a mean")
        )
    if not spec.show_points and spec.centre is Centre.NONE:
        issues.append(graphic_error("nothing_drawn", "Show each unit's values, the means, or both"))
    axes = spec.axes
    if spec.fit is not FitDisplay.NONE or spec.annotations:
        issues.append(
            graphic_error("not_for_this_type", "Values over time have no fitted line or test")
        )
    if (axes.x_scale, axes.x_min, axes.x_max) != (AxisScale.LINEAR, None, None):
        issues.append(
            graphic_error("not_for_this_type", "The times are placed as measured; no other scale")
        )
    return issues


def check_time_source(spec: GraphSpec, config: DescriptivesConfiguration) -> list[GraphicIssue]:
    """The graph must use the design's unit, time, treatment and outcome, with every time."""
    if config.design_type != REPEATED or not config.factors or not config.variables:
        return [
            graphic_error(
                "type_mismatch",
                "Values over time need a description of a repeated-measures design",
            )
        ]
    time = config.factors[0]
    treatment = config.factors[1] if len(config.factors) > 1 else None
    used = (spec.x_column_id, spec.series_column_id, spec.y_column_id, spec.unit_column_id)
    expected = (
        time[1], treatment[1] if treatment else None, config.variables[0][0],
        config.unit_column_id,
    )  # fmt: skip
    if used != expected:
        return [graphic_error("column_mismatch", "The linked analysis used different columns")]
    if spec.levels != time[2] or spec.series_levels != (treatment[2] if treatment else ()):
        return [
            graphic_error(
                "level_mismatch",
                "The graph must show every time and treatment that the analysis described, in "
                "its order",
            )
        ]
    return []


def _bar(spec: GraphSpec, summary: SeriesSummary) -> tuple[float | None, float | None]:
    if spec.error_bar is ErrorBar.NONE or summary.mean is None:
        return None, None
    if spec.error_bar is ErrorBar.CI:
        return summary.ci_lower, summary.ci_upper
    if summary.sd is None:
        return None, None
    half = summary.sd if spec.error_bar is ErrorBar.SD else summary.sd / math.sqrt(summary.n)
    return summary.mean - half, summary.mean + half


def build_time_course(
    spec: GraphSpec,
    x_values: Sequence[object],
    y_values: Sequence[object],
    unit_values: Sequence[object],
    series_values: Sequence[object] | None,
    run: AnalysisRun | None,
    issues: list[GraphicIssue],
    notes: list[str],
) -> DrawingResult:
    """Each unit's curve from the data and the stored summary at each time."""
    issues = list(issues)
    if any(i.severity is Severity.ERROR for i in issues):
        return DrawingResult(None, tuple(issues), tuple(notes))
    assert run is not None and isinstance(run.result, DescriptivesResult)
    times, treatments = spec.levels, spec.series_levels
    position, numeric = time_positions(times)
    at = dict(zip(times, position, strict=True))
    by_treatment = series_values if series_values is not None else [None] * len(x_values)
    curves: dict[str, dict[str, float | None]] = {}
    treatment_of: dict[str, str | None] = {}
    unplaced = other = not_finite = 0
    repeated: set[str] = set()
    conflicting: set[str] = set()
    for unit, time, value, group in zip(unit_values, x_values, y_values, by_treatment, strict=True):
        u, t = _text(unit), _text(time)
        g = _text(group) if series_values is not None else None
        if u is None or t is None or (series_values is not None and g is None):
            unplaced += 1
            continue
        if t not in at or (series_values is not None and g not in treatments):
            other += 1
            continue
        if isinstance(value, bool) or not (value is None or isinstance(value, int | float)):
            return DrawingResult(
                None,
                (*issues, graphic_error("not_numeric", "The value column does not hold numbers")),
                tuple(notes),
            )
        if value is not None and not math.isfinite(value):
            not_finite += 1
            value = None
        cells = curves.setdefault(u, {})
        if t in cells:
            repeated.add(f"{u} at {t}")
        cells[t] = None if value is None else float(value)
        if treatment_of.setdefault(u, g) != g:
            conflicting.add(u)
    if repeated:
        issues.append(
            graphic_error(
                "duplicate_unit_rows",
                f"More than one value for {', '.join(sorted(repeated)[:_NAMED])}; values are "
                "never averaged for a graph",
            )
        )
    if conflicting:
        issues.append(
            graphic_error(
                "treatment_conflict",
                f"Units with two treatments: {', '.join(sorted(conflicting)[:_NAMED])}",
            )
        )
    for count, code, why in (
        (unplaced, "rows_without_group", "have no unit, time or treatment"),
        (other, "rows_in_other_groups", "are at times or in treatments that are not drawn"),
        (not_finite, "non_finite_values", "hold a value that is not finite"),
    ):
        if count:
            issues.append(graphic_warning(code, f"{count} row(s) are not drawn: they {why}"))

    labels = repeated_labels(times, treatments)
    stored = {s.label: s for s in run.result.series}
    groups = []
    span = (position[-1] - position[0]) if numeric else float(len(times) - 1)
    count = max(len(treatments), 1)
    wrong = []
    for j, treatment in enumerate(treatments or (None,)):
        members = [u for u in curves if treatment_of[u] == treatment]
        shift = (j - (count - 1) / 2) * DODGE * span
        for t in times:
            label = labels[(treatment, t)]
            values = tuple(v for u in members if (v := curves[u].get(t)) is not None)
            summary = stored.get(label)
            if summary is None or summary.n != len(values):
                stored_n = "none" if summary is None else summary.n
                wrong.append(f"{label}: {len(values)} drawn, {stored_n} described")
                continue
            lower, upper = _bar(spec, summary) if spec.centre is Centre.MEAN else (None, None)
            groups.append(
                GroupDrawing(
                    level=label, values=values, offsets=(0.0,) * len(values),
                    centre=summary.mean if spec.centre is Centre.MEAN else None,
                    lower=lower, upper=upper, position=at[t] + shift,
                    series=j if treatments else None,
                )
            )  # fmt: skip
    if wrong:
        issues.append(
            graphic_error(
                "units_mismatch",
                f"The values drawn are not the ones the linked result described "
                f"({'; '.join(wrong[:_NAMED])})",
            )
        )
    if any(i.severity is Severity.ERROR for i in issues):
        return DrawingResult(None, tuple(issues), tuple(notes))
    lines = []
    if spec.show_points:
        for u, cells in curves.items():
            xs, ys, runs, first = [], [], [], None
            for t in times:
                value = cells.get(t)
                if value is None:  # a gap: the line is broken, never bridged
                    if first is not None:
                        runs.append((first, len(xs)))
                        first = None
                    continue
                if first is None:
                    first = len(xs)
                xs.append(at[t])
                ys.append(value)
            if first is not None:
                runs.append((first, len(xs)))
            if xs:
                lines.append(SeriesDrawing(treatment_of[u], tuple(xs), tuple(ys), tuple(runs)))
    if spec.error_bar is not ErrorBar.NONE and any(
        g.lower is None for g in groups if g.centre is not None
    ):
        notes.append("Some means have no error bar: their time had fewer than two values")
    if not spec.show_points:
        notes.append("Each unit's values are not shown; consider showing them when there are few")
    drawn = [v for line in lines for v in line.y]
    drawn += [v for g in groups for v in (g.centre, g.lower, g.upper) if v is not None]
    if spec.axes.y_scale is AxisScale.LOG10 and any(v <= 0 for v in drawn):
        issues.append(
            graphic_error(
                "log_non_positive",
                "A value or an error-bar end is zero or below and has no place on a "
                "logarithmic axis",
                "Use a linear axis. Values are never shifted or left out to fit.",
            )
        )
        return DrawingResult(None, tuple(issues), tuple(notes))
    low, high = spec.axes.y_min, spec.axes.y_max
    hidden = sum((low is not None and v < low) or (high is not None and v > high) for v in drawn)
    if hidden:
        issues.append(
            graphic_warning(
                "outside_limits",
                f"{hidden} value(s) or error-bar ends lie outside the axis limits",
                "Widen the limits or leave them empty.",
            )
        )
    config = run.configuration
    assert isinstance(config, DescriptivesConfiguration)
    drawing = GraphDrawing(
        graph_type=spec.graph_type,
        groups=tuple(groups),
        show_points=spec.show_points,
        axes=spec.axes,
        style=spec.style,
        series=tuple(lines),
        ticks=times,
        tick_positions=position,
        series_names=treatments,
        series_label=config.factors[1][0] if treatments else "",
    )
    return DrawingResult(drawing, tuple(issues), tuple(notes))


def time_course_legend_text(
    spec: GraphSpec, drawing: GraphDrawing, run: AnalysisRun | None, unit_type: str | None
) -> str:
    """What is drawn: the curves, the stored means and bars, and that the times are related."""
    unit = unit_type or "unit"
    curves = len(drawing.series)
    sentences = []
    if spec.show_points:
        sentences.append(
            f"Thin lines: each {unit}'s values joined in order of time ({curves} {unit}s); a "
            "missing value leaves a gap and is not filled in"
        )
    if spec.centre is Centre.MEAN:
        sizes = ", ".join(f"{g.level} n = {len(g.values)}" for g in drawing.groups)
        sentences.append(
            "Larger symbols joined by thick lines: the mean at each time, from the stored "
            f"descriptive statistics ({sizes})"
        )
        if spec.error_bar is ErrorBar.CI and run is not None and run.result is not None:
            level = getattr(run.result, "conf_level", None) or 1 - run.configuration.alpha
            sentences.append(
                f"Error bars: {format_number(100 * level)}% confidence interval of each mean "
                "(Student's t with that time's SD)"
            )
        elif spec.error_bar is ErrorBar.SD:
            sentences.append("Error bars: ± 1 standard deviation")
        elif spec.error_bar is ErrorBar.SEM:
            sentences.append("Error bars: ± 1 standard error of the mean")
        sentences.append(
            "The same units were measured at every time, so the means at different times are "
            "not independent; no test is shown"
        )
    if drawing.series_names:
        sentences.append(f"The key names the levels of {drawing.series_label}")
    if not time_positions(spec.levels)[1]:
        sentences.append("The times are placed one step apart, in their order")
    if spec.axes.y_scale is AxisScale.LOG10:
        sentences.append("The vertical axis is logarithmic; the data are not transformed")
    return ". ".join(sentences) + "."
