"""Scatter and line graphs: two numeric axes, optional series, a stored fit (ADR-025).

Standard library only. Every complete row is one point and no value is averaged, smoothed
or fitted here. A line graph that would have to choose between several values at one
position is refused, because joining or averaging them would be a hidden aggregation.
A regression line and its band are the numbers stored with the linked result.
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field

from pyr_stateplot.domain.analysis import AnalysisRun
from pyr_stateplot.domain.correlation import (
    METHOD_LABELS,
    CorrelationConfiguration,
    CorrelationResult,
)
from pyr_stateplot.domain.graph_model import (
    MAX_DISTINCT_SERIES,
    AnnotationKind,
    AxisScale,
    DrawingResult,
    FitDisplay,
    FitDrawing,
    GraphDrawing,
    GraphSpec,
    GraphType,
    SeriesDrawing,
)
from pyr_stateplot.domain.graphics import GraphicIssue, graphic_error, graphic_warning
from pyr_stateplot.domain.linear_regression import RegressionConfiguration, RegressionResult
from pyr_stateplot.domain.project import Severity
from pyr_stateplot.domain.reporting import format_number, format_p
from pyr_stateplot.domain.variables_reporting import correlation_p_text

_NAMED = 3  # how many examples an issue lists


@dataclass
class _Rows:
    """The points of one series, and the positions at which a value is missing."""

    points: list[tuple[float, float]] = field(default_factory=list)
    gaps: list[float] = field(default_factory=list)


def _state(value: object) -> str:
    if value is None:
        return "missing"
    if isinstance(value, bool) or not isinstance(value, int | float):
        return "text"
    return "ok" if math.isfinite(value) else "not_finite"


def _collect(
    spec: GraphSpec,
    x_values: Sequence[object],
    y_values: Sequence[object],
    series_values: Sequence[object] | None,
) -> tuple[dict[str | None, _Rows], int, list[GraphicIssue]]:
    """Points by series, the number of complete rows, and an issue for every row left out."""
    names: tuple[str | None, ...] = spec.levels or (None,)
    found: dict[str | None, _Rows] = {name: _Rows() for name in names}
    count: Counter[str] = Counter()
    labels = series_values if series_values is not None else [None] * len(x_values)
    for x, y, label in zip(x_values, y_values, labels, strict=True):
        states = (_state(x), _state(y))
        complete = states == ("ok", "ok")
        count["complete"] += complete
        if "text" in states:
            count["text"] += 1
            continue
        level = None
        if spec.series_column_id is not None:
            if label is None or label == "":
                count["no_series"] += 1
                continue
            level = str(label)
            if level not in found:
                count["other"] += 1
                continue
        if complete:
            found[level].points.append((float(x), float(y)))  # type: ignore[arg-type]
            continue
        count["missing" if "missing" in states else "not_finite"] += 1
        if states[0] == "ok":
            found[level].gaps.append(float(x))  # type: ignore[arg-type]
    issues = []
    if count["text"]:
        issues.append(graphic_error("not_numeric", "Both axes need columns that hold numbers"))
    for key, code, why in (
        ("no_series", "rows_without_group", "have no series"),
        ("other", "rows_in_other_groups", "belong to series that are not drawn"),
        ("missing", "missing_values", "lack a value on one of the axes"),
        ("not_finite", "non_finite_values", "hold a value that is not finite"),
    ):
        if count[key]:
            issues.append(graphic_warning(code, f"{count[key]} row(s) are not drawn: they {why}"))
    if not count["text"]:
        empty = [str(name) for name, rows in found.items() if name and not rows.points]
        if not any(rows.points for rows in found.values()):
            issues.append(graphic_error("empty_group", "There are no complete rows to draw"))
        elif empty:
            issues.append(graphic_error("empty_group", f"No values to draw in: {', '.join(empty)}"))
    return found, count["complete"], issues


def _repeated_positions(found: dict[str | None, _Rows]) -> GraphicIssue | None:
    """A line needs one value at each position of a series."""
    examples, total = [], 0
    for name, rows in found.items():
        counts = Counter(x for x, _ in rows.points)
        for x in sorted(x for x, n in counts.items() if n > 1):
            total += 1
            where = f"x = {format_number(x)}" + (f" in {name}" if name else "")
            examples.append(f"{where} ({counts[x]} values)")
    if not total:
        return None
    more = f" and {total - _NAMED} more" if total > _NAMED else ""
    return graphic_error(
        "repeated_position",
        f"A line cannot join several values at one position: {', '.join(examples[:_NAMED])}{more}",
        "Choose a series column that separates them (for example the subject), or use a scatter "
        "plot. Values are never averaged to draw a line.",
    )


def _joined(rows: _Rows) -> tuple[list[tuple[float, float]], tuple[tuple[int, int], ...]]:
    """Points in order of x, and the runs to join: a missing value leaves a gap."""
    points = sorted(rows.points)
    cuts = [0]
    for i in range(1, len(points)):
        before, after = points[i - 1][0], points[i][0]
        if any(before < gap < after for gap in rows.gaps):
            cuts.append(i)
    cuts.append(len(points))
    return points, tuple(zip(cuts[:-1], cuts[1:], strict=True))


def stored_fit(
    spec: GraphSpec, run: AnalysisRun | None
) -> tuple[FitDrawing | None, GraphicIssue | None]:
    """The regression line and band stored with the linked result."""
    if spec.fit is FitDisplay.NONE:
        return None, None
    result = None if run is None else run.result
    if not isinstance(result, RegressionResult):
        return None, graphic_error(
            "fit_without_regression",
            "The linked analysis has no fitted line",
            "Only a linear regression has one; a correlation does not.",
        )
    line = result.fitted_line
    if line is None:
        return None, graphic_error(
            "fit_not_stored",
            "This analysis revision was stored before fitted lines were",
            "Run the analysis again (Analysis › Run Again) and use the new revision.",
        )
    if spec.fit is FitDisplay.LINE:
        return FitDrawing(line.x, line.estimate), None
    return FitDrawing(line.x, line.estimate, line.ci_lower, line.ci_upper), None


def _axis_issues(
    spec: GraphSpec, found: dict[str | None, _Rows], fit: FitDrawing | None
) -> list[GraphicIssue]:
    """Values that a logarithmic axis cannot hold, or that the limits hide."""
    issues = []
    axes = spec.axes
    points = [p for rows in found.values() for p in rows.points]
    fitted = [] if fit is None else [*fit.estimate, *fit.lower, *fit.upper]
    for index, name, scale in ((0, "horizontal", axes.x_scale), (1, "vertical", axes.y_scale)):
        unusable = sum(p[index] <= 0 for p in points)
        if scale is AxisScale.LOG10 and unusable:
            issues.append(
                graphic_error(
                    "log_non_positive",
                    f"{unusable} value(s) are zero or negative and have no place on a logarithmic "
                    f"{name} axis",
                    "Use a linear axis. Values are never shifted or left out to fit.",
                )
            )
    if axes.y_scale is AxisScale.LOG10 and any(v <= 0 for v in fitted):
        issues.append(
            graphic_error(
                "log_non_positive",
                "The fitted line or its band reaches zero or below and cannot be drawn on a "
                "logarithmic axis",
                "Use a linear vertical axis, or do not show the band.",
            )
        )

    def outside(value: float, low: float | None, high: float | None) -> bool:
        return (low is not None and value < low) or (high is not None and value > high)

    hidden = sum(
        outside(x, axes.x_min, axes.x_max) or outside(y, axes.y_min, axes.y_max) for x, y in points
    )
    action = "Widen the limits or leave them empty."
    if hidden:
        issues.append(
            graphic_warning(
                "outside_limits", f"{hidden} point(s) lie outside the axis limits", action
            )
        )
    if any(outside(v, axes.y_min, axes.y_max) for v in fitted):
        issues.append(
            graphic_warning(
                "fit_outside_limits",
                "Part of the fitted line or its band lies outside the axis limits",
                action,
            )
        )
    return issues


def result_heading(run: AnalysisRun) -> str:
    """The stored correlation or slope, rounded for reading, on two lines."""
    result = run.result
    if isinstance(result, CorrelationResult):
        estimate = result.estimate
        symbol = "r" if estimate.name == "r" else "ρ"
        first = f"{symbol} = {format_number(estimate.value)}"
        if estimate.ci_lower is not None and estimate.ci_upper is not None:
            first += (
                f", {100 * (estimate.conf_level or 0):g}% CI {format_number(estimate.ci_lower)} "
                f"to {format_number(estimate.ci_upper)}"
            )
        return f"{first}\n{correlation_p_text(result.test)}, n = {result.n_units}"
    assert isinstance(result, RegressionResult)
    slope = result.coefficients[1]
    return (
        f"Slope {format_number(slope.estimate)}, {100 * slope.conf_level:g}% CI "
        f"{format_number(slope.ci_lower)} to {format_number(slope.ci_upper)}\n"
        f"{format_p(slope.p_value)}, R² = {format_number(result.fit.r_squared)}, "
        f"n = {result.n_units}"
    )


def build_xy_drawing(
    spec: GraphSpec,
    x_values: Sequence[object],
    y_values: Sequence[object],
    series_values: Sequence[object] | None,
    run: AnalysisRun | None,
    issues: list[GraphicIssue],
    notes: list[str],
) -> DrawingResult:
    """Drawing data for a valid scatter or line specification whose source was checked."""
    found, complete, problems = _collect(spec, x_values, y_values, series_values)
    issues = issues + problems
    if run is not None and run.result is not None and complete != run.result.experimental_units:
        issues.append(
            graphic_error(
                "units_mismatch",
                f"The dataset has {complete} complete rows; the linked result used "
                f"{run.result.experimental_units} units",
            )
        )
    line_graph = spec.graph_type is GraphType.LINE
    if line_graph and (repeated := _repeated_positions(found)) is not None:
        issues.append(repeated)
    fit, problem = stored_fit(spec, run)
    if problem is not None:
        issues.append(problem)
    issues += _axis_issues(spec, found, fit)
    if any(i.severity is Severity.ERROR for i in issues):
        return DrawingResult(None, tuple(issues), tuple(notes))

    series = []
    for name, rows in found.items():
        points, runs = _joined(rows) if line_graph else (rows.points, ())
        series.append(SeriesDrawing(name, tuple(x for x, _ in points), tuple(y for _, y in points),
                                    runs))  # fmt: skip
    notes = list(notes)
    if len(series) > MAX_DISTINCT_SERIES:
        told = f"The {len(series)} series are not told apart by colour or symbol"
        if line_graph:
            notes.append(f"{told}; each line is one series")
        else:
            issues.append(
                graphic_warning(
                    "series_not_distinguished",
                    f"{told} (at most {MAX_DISTINCT_SERIES} can be)",
                    "Choose no series column, or one with fewer values.",
                )
            )
    if spec.show_points:
        places = Counter(p for rows in found.values() for p in rows.points)
        stacked = sum(n for n in places.values() if n > 1)
        if stacked:
            notes.append(f"{stacked} points share their exact position with another point")
    if fit is not None and spec.levels:
        notes.append("The fitted line uses all units together; it is not fitted to each series")
    annotated = any(a.kind is AnnotationKind.OVERALL_TEST for a in spec.annotations)
    drawing = GraphDrawing(
        graph_type=spec.graph_type,
        groups=(),
        show_points=spec.show_points,
        axes=spec.axes,
        style=spec.style,
        heading=result_heading(run) if annotated and run is not None else None,
        series=tuple(series),
        fit=fit,
    )
    return DrawingResult(drawing, tuple(issues), tuple(notes))


# ----------------------------------------------------------------- figure legend
def xy_legend_text(
    spec: GraphSpec, drawing: GraphDrawing, run: AnalysisRun | None, unit_type: str | None
) -> str:
    """A draft figure legend: what a point, a line and a band are, n, and the result."""
    total = sum(len(s.x) for s in drawing.series)
    sizes = f"n = {total}"
    if 1 <= len(spec.levels) <= MAX_DISTINCT_SERIES:
        sizes = ", ".join(f"{s.level} n = {len(s.x)}" for s in drawing.series)
    elif spec.levels:
        sizes += f" in {len(spec.levels)} series"
    sentences = []
    what = "Points" if spec.show_points else "Values (points not shown)"
    if unit_type:
        sentences.append(f"{what}: one {unit_type} each ({sizes})")
    else:
        sentences.append(
            f"{what}: one dataset row each ({sizes}); rows are not necessarily independent"
        )
    if spec.graph_type is GraphType.LINE:
        each = " of each series" if spec.levels else ""
        text = (
            f"Lines join the values{each} in order of the horizontal axis; they are not "
            "averaged, smoothed or fitted"
        )
        if any(len(s.runs) > 1 for s in drawing.series):
            text += "; a gap marks a missing value"
        sentences.append(text)
    result = None if run is None else run.result
    if drawing.fit is not None and run is not None and isinstance(result, RegressionResult):
        config = run.configuration
        assert isinstance(config, RegressionConfiguration) and result.fitted_line is not None
        sentences.append(
            f"Line: least-squares regression of {config.response_name} on "
            f"{config.predictor_names[0]} (all {result.n_units} units), drawn over the observed "
            "range only"
        )
        if drawing.fit.lower:
            sentences.append(
                f"Band: {100 * result.fitted_line.conf_level:g}% confidence interval of the fitted "
                "mean at each position; it is not a range for new observations"
            )
    if drawing.heading is not None:
        said = drawing.heading.replace("\n", ", ")
        if isinstance(result, CorrelationResult) and run is not None:
            assert isinstance(run.configuration, CorrelationConfiguration)
            said = f"{METHOD_LABELS[run.configuration.method]}: {said}"
        elif isinstance(result, RegressionResult):
            said = f"Linear regression: {said[0].lower()}{said[1:]}"
        sentences.append(said)
    logs = [
        name
        for name, scale in (("horizontal", spec.axes.x_scale), ("vertical", spec.axes.y_scale))
        if scale is AxisScale.LOG10
    ]
    if len(logs) == 2:
        sentences.append("Both axes are logarithmic; the data are not transformed")
    elif logs:
        sentences.append(f"The {logs[0]} axis is logarithmic; the data are not transformed")
    return ". ".join(sentences) + "."
