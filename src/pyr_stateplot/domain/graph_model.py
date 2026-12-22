"""What a graph is: its stored specification, the drawing data a renderer receives and the
issues found on the way (standard library only; ADR-010, ADR-025).

A :class:`GraphSpec` is the stored, renderer-independent description of a graph. It names
the dataset version, columns and (optionally) the exact analysis result it belongs to; it
never contains data values or test results. ``graph.build_drawing`` combines it with the
stored data and the stored result into a :class:`GraphDrawing`, which is all a renderer
receives: renderers calculate no statistics.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from pyr_stateplot.domain.graph_options import (
    BinSpec,
    ColourAxis,
    ColourScale,
    bin_problems,
    colour_axis_problems,
    finite,
    palette_problems,
)
from pyr_stateplot.domain.graphics import (
    MAX_SIZE_MM,
    GraphicIssue,
    graphic_error,
)
from pyr_stateplot.domain.project import Severity

GRAPH_SPEC_VERSION = 1  # graphs of groups
OPTIONS_SPEC_VERSION = 3
SERIES_SPEC_VERSION = 2  # adds series, pairs, a numeric horizontal axis and a fit (ADR-025)
MIN_GRAPH_MM = 20.0


class GraphType(StrEnum):
    STRIP = "strip"
    BOX = "box"
    MEAN_CI = "mean_ci"
    BAR = "bar"
    PAIRED = "paired"
    SCATTER = "scatter"
    LINE = "line"
    HISTOGRAM = "histogram"
    HEATMAP = "heatmap"
    TIME_COURSE = "time_course"  # repeated measures: curves and stored means (ADR-030)


class AxisScale(StrEnum):
    LINEAR = "linear"
    LOG10 = "log10"


class Centre(StrEnum):
    NONE = "none"
    MEAN = "mean"
    MEDIAN = "median"


class ErrorBar(StrEnum):
    NONE = "none"
    CI = "ci"
    SD = "sd"
    SEM = "sem"


class Palette(StrEnum):
    SINGLE = "single"
    OKABE_ITO = "okabe_ito"
    GREYS = "greys"
    OWN = "own"


class FitDisplay(StrEnum):
    """A stored straight-line fit drawn over a scatter plot."""

    NONE = "none"
    LINE = "line"
    LINE_CI = "line_ci"


class AnnotationKind(StrEnum):
    PAIRWISE_P = "pairwise_p"
    OVERALL_TEST = "overall_test"


GRAPH_TYPE_LABELS = {
    GraphType.STRIP: "Individual values",
    GraphType.BOX: "Box plot",
    GraphType.MEAN_CI: "Means with error bars",
    GraphType.BAR: "Bar graph of means",
    GraphType.PAIRED: "Paired values",
    GraphType.SCATTER: "Scatter plot",
    GraphType.LINE: "Line graph",
    GraphType.HISTOGRAM: "Histogram",
    GraphType.HEATMAP: "Heatmap",
    GraphType.TIME_COURSE: "Values over time",
}
XY_TYPES = (GraphType.SCATTER, GraphType.LINE)  # both axes hold numbers
MEAN_TYPES = (GraphType.MEAN_CI, GraphType.BAR)  # stored means, so always linked
UNLINKED_TYPES = (GraphType.LINE, GraphType.HISTOGRAM, GraphType.HEATMAP)
LINKED_TYPES = tuple(t for t in GraphType if t not in UNLINKED_TYPES)
_FIRST_TYPES = (GraphType.STRIP, GraphType.BOX, GraphType.MEAN_CI)  # specification version 1
MAX_DISTINCT_SERIES = 4  # more cannot be told apart by colour and symbol
_X_AXIS_FIELDS = ("x_scale", "x_min", "x_max")
_AXIS_OPTIONS = (
    "grid", "x_step", "y_step", "x_line", "x_line_label", "y_line", "y_line_label",
)  # fmt: skip
MAX_HEATMAP_LEVELS = 100  # along each side


# ---------------------------------------------------------------- specification
@dataclass(frozen=True)
class AnalysisReference:
    """One stored result: the analysis, its exact revision and the result record."""

    analysis_id: str
    revision: int
    result_id: str


@dataclass(frozen=True)
class AnnotationSpec:
    kind: AnnotationKind
    reference: AnalysisReference
    group_a: str | None = None
    group_b: str | None = None


@dataclass(frozen=True)
class AxisSpec:
    x_label: str = ""
    y_label: str = ""
    y_scale: AxisScale = AxisScale.LINEAR
    y_min: float | None = None
    y_max: float | None = None
    x_scale: AxisScale = AxisScale.LINEAR  # graphs with two numeric axes only
    x_min: float | None = None
    x_max: float | None = None
    grid: bool = False  # thin lines at the ticks of the axes that hold numbers
    x_step: float | None = None  # distance between ticks, linear axes only
    y_step: float | None = None
    # Reference lines are typed in by the user; the legend says that they are not calculated.
    x_line: float | None = None
    x_line_label: str = ""
    y_line: float | None = None
    y_line_label: str = ""


@dataclass(frozen=True)
class GraphStyle:
    width_mm: float = 85.0
    height_mm: float = 75.0
    font_size_pt: float = 8.0
    point_size_pt: float = 4.0
    palette: Palette = Palette.SINGLE
    colours: tuple[str, ...] = ()  # #RRGGBB, for the user's own palette only


@dataclass(frozen=True)
class GraphSpec:
    graph_type: GraphType
    dataset_id: str
    dataset_version_id: str
    x_column_id: str
    y_column_id: str
    levels: tuple[str, ...]  # groups drawn, left to right; or the series drawn
    unit_column_id: str | None = None
    analysis: AnalysisReference | None = None
    show_points: bool = True
    centre: Centre = Centre.NONE
    error_bar: ErrorBar = ErrorBar.NONE
    axes: AxisSpec = AxisSpec()
    style: GraphStyle = GraphStyle()
    annotations: tuple[AnnotationSpec, ...] = ()
    # Scatter and line: which series a row belongs to. Means and bars: the second factor.
    # Paired values: the pair, whose two values are joined.
    series_column_id: str | None = None
    series_levels: tuple[str, ...] = ()  # levels of the second factor drawn, in key order
    fit: FitDisplay = FitDisplay.NONE  # scatter plots only
    # Histogram: the horizontal column is counted in bins and there is no vertical column.
    bins: BinSpec = BinSpec()
    # Heatmap: levels along both axes (``levels``, ``series_levels``) and a column for colour.
    value_column_id: str | None = None
    colour: ColourAxis = ColourAxis()

    @property
    def is_xy(self) -> bool:
        return self.graph_type in XY_TYPES

    @property
    def spec_version(self) -> int:
        if self.graph_type in (GraphType.HISTOGRAM, GraphType.HEATMAP) or self._has_options:
            return OPTIONS_SPEC_VERSION
        return _spec_version(self.graph_type, self.series_column_id)

    @property
    def _has_options(self) -> bool:
        plain = AxisSpec()
        return (
            any(getattr(self.axes, name) != getattr(plain, name) for name in _AXIS_OPTIONS)
            or self.style.palette in (Palette.GREYS, Palette.OWN)
            or bool(self.style.colours)
        )

    def column_ids(self) -> tuple[str, ...]:
        """The dataset columns that the graph shows, each once."""
        used = (self.x_column_id, self.y_column_id, self.series_column_id, self.value_column_id)
        if self.graph_type is GraphType.TIME_COURSE:  # one line for each unit
            used += (self.unit_column_id,)
        return tuple(dict.fromkeys(c for c in used if c))

    @property
    def is_grouped(self) -> bool:
        """Two factors: one along the axis, the other side by side within it."""
        return self.graph_type in MEAN_TYPES and self.series_column_id is not None

    @property
    def aggregation(self) -> str:
        """What is drawn besides, or instead of, the raw values."""
        if self.graph_type is GraphType.HISTOGRAM:
            return "counts of values in bins of equal width"
        if self.graph_type is GraphType.HEATMAP:
            return "one raw value for each cell, shown as a colour"
        parts = ["raw values"] if self.show_points else []
        if self.graph_type is GraphType.BOX:
            parts.append("median, quartiles (type 7) and 1.5 x IQR whiskers")
        if self.centre is not Centre.NONE:
            parts.append(str(self.centre))
        if self.error_bar is not ErrorBar.NONE:
            parts.append(f"error bars: {self.error_bar}")
        if self.graph_type is GraphType.PAIRED:
            parts.append("the two values of each pair joined")
        if self.graph_type is GraphType.LINE:
            parts.append("values of each series joined in order of x, not averaged")
        if self.graph_type is GraphType.TIME_COURSE:
            parts.append("values of each unit joined in order of time, not averaged")
        if self.fit is not FitDisplay.NONE:
            parts.append("stored regression line")
        if self.fit is FitDisplay.LINE_CI:
            parts.append("stored confidence band of the fitted mean")
        return "; ".join(parts)

    def to_dict(self) -> dict[str, Any]:
        reference = None if self.analysis is None else dataclasses.asdict(self.analysis)
        axes = {
            **dataclasses.asdict(self.axes),
            "y_scale": str(self.axes.y_scale),
            "x_scale": str(self.axes.x_scale),
        }
        mapping = {
            "x_column_id": self.x_column_id,
            "y_column_id": self.y_column_id,
            "unit_column_id": self.unit_column_id,
        }
        display = {
            "show_points": self.show_points,
            "centre": str(self.centre),
            "error_bar": str(self.error_bar),
        }
        style = {
            **dataclasses.asdict(self.style),
            "palette": str(self.style.palette),
            "colours": list(self.style.colours),
        }
        extra: dict[str, Any] = {}
        version = self.spec_version
        if version == OPTIONS_SPEC_VERSION:
            mapping["value_column_id"] = self.value_column_id
            extra["bins"] = dataclasses.asdict(self.bins)
            extra["colour"] = {
                **dataclasses.asdict(self.colour), "scale": str(self.colour.scale),
            }  # fmt: skip
        else:  # earlier versions stay exactly as they were
            del style["colours"]
            for name in _AXIS_OPTIONS:
                del axes[name]
        if version >= SERIES_SPEC_VERSION:
            mapping["series_column_id"] = self.series_column_id
            display["fit"] = str(self.fit)
            extra["series_levels"] = list(self.series_levels)
        else:  # version 1 stays exactly as it was
            for name in _X_AXIS_FIELDS:
                del axes[name]
        return {
            "spec_version": version,
            "graph_type": str(self.graph_type),
            "source": {
                "dataset_id": self.dataset_id,
                "dataset_version_id": self.dataset_version_id,
            },
            "mapping": mapping,
            "levels": list(self.levels),
            **extra,
            "analysis": reference,
            "display": display,
            "aggregation": self.aggregation,
            "axes": axes,
            "style": style,
            "annotations": [
                {
                    "kind": str(a.kind),
                    **dataclasses.asdict(a.reference),
                    "group_a": a.group_a,
                    "group_b": a.group_b,
                }
                for a in self.annotations
            ],
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> GraphSpec:
        version = data.get("spec_version")
        graph_type = data.get("graph_type")
        series = data.get("mapping", {}).get("series_column_id")
        unsupported = ValueError(f"Unsupported graph specification version: {version!r}")
        if version not in (GRAPH_SPEC_VERSION, SERIES_SPEC_VERSION, OPTIONS_SPEC_VERSION):
            raise unsupported
        axes = dict(data["axes"])
        axes["y_scale"] = AxisScale(axes["y_scale"])
        if "x_scale" in axes:
            axes["x_scale"] = AxisScale(axes["x_scale"])
        style = dict(data["style"])
        style["colours"] = tuple(style.get("colours", ()))
        colour = dict(data.get("colour", {}))
        if colour:
            colour["scale"] = ColourScale(colour["scale"])
        reference = data["analysis"]
        spec = cls(
            graph_type=GraphType(graph_type),
            dataset_id=data["source"]["dataset_id"],
            dataset_version_id=data["source"]["dataset_version_id"],
            x_column_id=data["mapping"]["x_column_id"],
            y_column_id=data["mapping"]["y_column_id"],
            unit_column_id=data["mapping"]["unit_column_id"],
            series_column_id=series,
            series_levels=tuple(data.get("series_levels", ())),
            fit=FitDisplay(data["display"].get("fit", FitDisplay.NONE)),
            bins=BinSpec(**data.get("bins", {})),
            value_column_id=data["mapping"].get("value_column_id"),
            colour=ColourAxis(**colour),
            levels=tuple(data["levels"]),
            analysis=None if reference is None else AnalysisReference(**reference),
            show_points=data["display"]["show_points"],
            centre=Centre(data["display"]["centre"]),
            error_bar=ErrorBar(data["display"]["error_bar"]),
            axes=AxisSpec(**axes),
            style=GraphStyle(**{**style, "palette": Palette(style["palette"])}),
            annotations=tuple(
                AnnotationSpec(
                    AnnotationKind(a["kind"]),
                    AnalysisReference(a["analysis_id"], a["revision"], a["result_id"]),
                    a["group_a"],
                    a["group_b"],
                )
                for a in data["annotations"]
            ),
        )
        if spec.spec_version != version:  # for example a later setting in an earlier version
            raise unsupported
        return spec


def _axis_problems(
    low: float | None, high: float | None, scale: AxisScale
) -> list[tuple[str, str]]:
    if any(v is not None and not finite(v) for v in (low, high)):
        return [("invalid_limit", "Axis limits must be finite numbers")]
    found = []
    if low is not None and high is not None and low >= high:
        found.append(("invalid_limit", "The lower axis limit must be below the upper one"))
    if scale is AxisScale.LOG10 and any(v is not None and v <= 0 for v in (low, high)):
        found.append(("log_limit", "A logarithmic axis needs limits above zero"))
    return found


def _spec_version(graph_type: object, series_column_id: object) -> int:
    first = graph_type in _FIRST_TYPES and series_column_id is None
    return GRAPH_SPEC_VERSION if first else SERIES_SPEC_VERSION


def _pairwise_refused(spec: GraphSpec) -> list[GraphicIssue]:
    if any(a.kind is AnnotationKind.PAIRWISE_P for a in spec.annotations):
        return [
            graphic_error("annotation_group", "Comparisons of groups cannot be shown on this graph")
        ]
    return []


def _bar_issues(axes: AxisSpec) -> list[GraphicIssue]:
    """The length of a bar is its value, which only holds when the bar starts at zero."""
    if axes.y_scale is AxisScale.LOG10:
        return [
            graphic_error(
                "bar_log",
                "Bars need a linear axis: a logarithmic axis has no zero for them to start from",
                "Use means with error bars or individual values on a logarithmic axis.",
            )
        ]
    if (axes.y_min is not None and axes.y_min > 0) or (axes.y_max is not None and axes.y_max < 0):
        return [
            graphic_error(
                "bar_baseline",
                "The axis of a bar graph must include zero; cutting it exaggerates differences",
                "Include zero, or use means with error bars, which may use any axis.",
            )
        ]
    return []


def _second_factor_issues(spec: GraphSpec) -> list[GraphicIssue]:
    levels = spec.series_levels
    if spec.series_column_id is None:
        if not levels:
            return []
        return [graphic_error("invalid_levels", "Levels of a second factor need its column")]
    issues = _pairwise_refused(spec)
    if spec.series_column_id in (spec.x_column_id, spec.y_column_id):
        issues.append(graphic_error("same_column", "The two factors and the value must differ"))
    if not levels or len(set(levels)) != len(levels) or "" in levels:
        issues.append(
            graphic_error("invalid_levels", "The levels of the second factor must be distinct")
        )
    elif len(levels) > MAX_DISTINCT_SERIES:
        issues.append(
            graphic_error(
                "too_many_series",
                f"At most {MAX_DISTINCT_SERIES} levels can be told apart side by side; the second "
                f"factor has {len(levels)}",
                "Swap the two factors."
                if len(spec.levels) <= MAX_DISTINCT_SERIES
                else "Report the cell means from the analysis view.",
            )
        )
    return issues


def _paired_issues(spec: GraphSpec) -> list[GraphicIssue]:
    """Rules of the graph that joins the two values of each pair."""
    issues = _pairwise_refused(spec)
    if len(spec.levels) != 2 or len(set(spec.levels)) != 2 or "" in spec.levels:
        issues.append(graphic_error("invalid_levels", "Paired values need exactly two conditions"))
    if spec.series_column_id is None:
        issues.append(
            graphic_error("missing_mapping", "Choose the column that says which values are a pair")
        )
    elif spec.series_column_id in (spec.x_column_id, spec.y_column_id):
        issues.append(graphic_error("same_column", "The pair column must differ from the others"))
    if spec.centre is not Centre.NONE or spec.error_bar is not ErrorBar.NONE:
        issues.append(
            graphic_error(
                "summary_not_available",
                "Means and error bars of the two conditions would hide the pairing",
            )
        )
    if not spec.show_points:
        issues.append(graphic_error("no_points", "A graph of paired values must show them"))
    return issues


def _horizontal_issues(spec: GraphSpec) -> list[GraphicIssue]:
    """Settings that only graphs with a numeric horizontal axis have."""
    axes = spec.axes
    plain = (axes.x_scale, axes.x_min, axes.x_max) == (AxisScale.LINEAR, None, None)
    if spec.fit is FitDisplay.NONE and plain:
        return []
    return [
        graphic_error(
            "not_for_groups",
            "A fitted line and a horizontal scale need a scatter or line graph",
        )
    ]


def _group_issues(spec: GraphSpec) -> list[GraphicIssue]:
    """Rules of the graphs that compare groups."""
    issues = []
    if not spec.levels or len(set(spec.levels)) != len(spec.levels) or "" in spec.levels:
        issues.append(
            graphic_error("invalid_levels", "The groups to draw must be named and distinct")
        )
    if spec.error_bar is not ErrorBar.NONE:
        if spec.centre is not Centre.MEAN:
            issues.append(
                graphic_error(
                    "error_bar_without_mean", "SD, SEM and CI error bars belong to a mean"
                )
            )
        if spec.analysis is None:
            issues.append(
                graphic_error(
                    "error_bar_without_analysis",
                    "Error bars come from a stored analysis, so that n counts experimental units",
                    "Run the analysis and make the graph from its result.",
                )
            )
    if spec.graph_type in MEAN_TYPES:
        if spec.analysis is None:
            issues.append(
                graphic_error(
                    "mean_without_analysis", "A graph of means needs a stored analysis result"
                )
            )
        if spec.centre is not Centre.MEAN:
            issues.append(graphic_error("mean_not_shown", "A graph of means must show the mean"))
    elif spec.graph_type is GraphType.BOX:
        if spec.error_bar is not ErrorBar.NONE:
            issues.append(
                graphic_error("box_with_error_bar", "A box plot does not take error bars as well")
            )
    elif not spec.show_points:
        issues.append(graphic_error("no_points", "A graph of individual values must show them"))
    if spec.graph_type in MEAN_TYPES:
        issues += _second_factor_issues(spec)
    elif spec.series_column_id or spec.series_levels:
        issues.append(
            graphic_error("not_for_groups", "This graph shows one factor; it takes no second one")
        )
    if spec.graph_type is GraphType.BAR:
        issues += _bar_issues(spec.axes)
    return issues


def _xy_issues(spec: GraphSpec) -> list[GraphicIssue]:
    """Rules of the graphs with two numeric axes."""
    issues = []
    if bool(spec.levels) != bool(spec.series_column_id) or len(set(spec.levels)) != len(
        spec.levels
    ):
        issues.append(
            graphic_error(
                "invalid_levels", "The series to draw must be distinct values of a column"
            )
        )
    if spec.series_column_id in (spec.x_column_id, spec.y_column_id):
        issues.append(
            graphic_error("same_column", "The series column must differ from the two axis columns")
        )
    if spec.centre is not Centre.NONE or spec.error_bar is not ErrorBar.NONE:
        issues.append(
            graphic_error(
                "summary_not_available",
                "Scatter and line graphs draw values, not means or error bars",
            )
        )
    if spec.graph_type is GraphType.SCATTER:
        if not spec.show_points:
            issues.append(graphic_error("no_points", "A scatter plot must show its points"))
    elif spec.analysis is not None or spec.fit is not FitDisplay.NONE:
        issues.append(
            graphic_error(
                "line_with_analysis",
                "A line graph joins the values themselves and is not linked to an analysis",
                "Use a scatter plot for a correlation or regression result.",
            )
        )
    if spec.fit is not FitDisplay.NONE and spec.analysis is None:
        issues.append(
            graphic_error(
                "fit_without_analysis",
                "A fitted line comes from a stored regression; a graph does not fit one itself",
                "Run a linear regression and make the graph from its result.",
            )
        )
    if spec.series_levels:
        issues.append(graphic_error("invalid_levels", "This graph takes no second factor"))
    return issues + _pairwise_refused(spec)


def _unlinked_issues(spec: GraphSpec, name: str) -> list[GraphicIssue]:
    """Settings that a graph without groups, means or a linked result does not have."""
    plain = spec.centre is Centre.NONE and spec.error_bar is ErrorBar.NONE
    if plain and spec.analysis is None and not spec.annotations and spec.series_column_id is None:
        return []
    return [
        graphic_error(
            "not_for_this_type",
            f"A {name} shows the dataset itself: it has no means, error bars, series or linked "
            "result",
        )
    ]


def _histogram_issues(spec: GraphSpec) -> list[GraphicIssue]:
    issues = _unlinked_issues(spec, "histogram")
    if spec.y_column_id or spec.value_column_id or spec.levels or spec.series_levels:
        issues.append(
            graphic_error("invalid_levels", "A histogram counts the values of one column")
        )
    if spec.show_points:
        issues.append(graphic_error("not_for_this_type", "A histogram does not draw the values"))
    if spec.fit is not FitDisplay.NONE:
        issues.append(graphic_error("not_for_this_type", "A histogram has no fitted line"))
    if spec.axes.x_scale is AxisScale.LOG10:
        issues.append(
            graphic_error(
                "histogram_log",
                "Bins of equal width look unequal on a logarithmic axis",
                "Make a column of logarithms (Data › Transform) and draw that.",
            )
        )
    issues += [graphic_error(code, text) for code, text in bin_problems(spec.bins)]
    return issues + _bar_issues(spec.axes)


def _heatmap_issues(spec: GraphSpec) -> list[GraphicIssue]:
    issues = _unlinked_issues(spec, "heatmap")
    if not spec.value_column_id:
        issues.append(graphic_error("missing_mapping", "Choose the column that gives the colour"))
    elif spec.value_column_id in (spec.x_column_id, spec.y_column_id):
        issues.append(graphic_error("same_column", "The colour needs a column of its own"))
    for levels in (spec.levels, spec.series_levels):
        if not levels or len(set(levels)) != len(levels) or "" in levels:
            issues.append(
                graphic_error("invalid_levels", "Rows and columns must be named and distinct")
            )
        elif len(levels) > MAX_HEATMAP_LEVELS:
            issues.append(
                graphic_error(
                    "too_many_levels",
                    f"A heatmap takes at most {MAX_HEATMAP_LEVELS} rows and "
                    f"{MAX_HEATMAP_LEVELS} columns",
                )
            )
    axes, plain = spec.axes, AxisSpec()
    changed = [
        f for f in (*_X_AXIS_FIELDS, *_AXIS_OPTIONS, "y_scale", "y_min", "y_max")
        if getattr(axes, f) != getattr(plain, f)
    ]  # fmt: skip
    if changed or spec.fit is not FitDisplay.NONE:
        issues.append(
            graphic_error(
                "not_for_this_type",
                "Both sides of a heatmap hold names: scales, limits, ticks, grid and lines do "
                "not apply",
                "Set the limits of the colours instead.",
            )
        )
    return issues + [graphic_error(c, text) for c, text in colour_axis_problems(spec.colour)]


def _option_problems(spec: GraphSpec) -> list[tuple[str, str]]:
    """Tick distances, reference lines and the user's own colours."""
    axes, found = spec.axes, []
    numeric_x = spec.is_xy or spec.graph_type is GraphType.HISTOGRAM
    if not numeric_x and (axes.x_step, axes.x_line, axes.x_line_label) != (None, None, ""):
        found.append(("not_for_groups", "The horizontal axis holds names, not numbers"))
    for step, line, label, scale in (
        (axes.x_step, axes.x_line, axes.x_line_label, axes.x_scale),
        (axes.y_step, axes.y_line, axes.y_line_label, axes.y_scale),
    ):
        if step is not None:
            if not finite(step) or step <= 0:
                found.append(("invalid_step", "The distance between ticks must be above zero"))
            elif scale is AxisScale.LOG10:
                found.append(("step_log", "A tick distance needs a linear axis"))
        if line is None:
            if label:
                found.append(("invalid_line", "A reference line needs its position"))
        elif not finite(line):
            found.append(("invalid_line", "A reference line needs a finite position"))
        elif scale is AxisScale.LOG10 and line <= 0:
            found.append(("log_limit", "A logarithmic axis needs a reference line above zero"))
    return found + palette_problems(spec.style.palette is Palette.OWN, spec.style.colours)


def validate_spec(spec: GraphSpec) -> list[GraphicIssue]:
    """Structural problems that make a specification unusable (independent of the data)."""
    issues: list[GraphicIssue] = []

    def error(code: str, message: str, action: str | None = None) -> None:
        issues.append(graphic_error(code, message, action))

    histogram = spec.graph_type is GraphType.HISTOGRAM
    if not spec.dataset_version_id or not spec.x_column_id or not (spec.y_column_id or histogram):
        error("missing_mapping", "The graph needs a dataset version and a column for each axis")
    elif spec.x_column_id == spec.y_column_id:
        error("same_column", "The two axes must use different columns")
    if histogram:
        issues += _histogram_issues(spec)
    elif spec.graph_type is GraphType.HEATMAP:
        issues += _heatmap_issues(spec)
    elif spec.is_xy:
        issues += _xy_issues(spec)
    elif spec.graph_type is GraphType.TIME_COURSE:
        from pyr_stateplot.domain.graph_time import time_course_issues  # imports this module

        issues += time_course_issues(spec)
    else:
        paired = spec.graph_type is GraphType.PAIRED
        issues += _paired_issues(spec) if paired else _group_issues(spec)
        issues += _horizontal_issues(spec)
    axes = spec.axes
    problems = _axis_problems(axes.y_min, axes.y_max, axes.y_scale)
    if spec.is_xy or histogram:
        problems += _axis_problems(axes.x_min, axes.x_max, axes.x_scale)
    if spec.graph_type is not GraphType.HEATMAP:
        if spec.value_column_id is not None:
            problems.append(("not_for_this_type", "Only a heatmap has a column for colour"))
    problems += _option_problems(spec)
    for code, message in problems:
        error(code, message)
    style = spec.style
    if not finite(style.width_mm, style.height_mm, style.font_size_pt, style.point_size_pt):
        error("invalid_style", "Sizes must be finite numbers")
    else:
        if not all(MIN_GRAPH_MM <= v <= MAX_SIZE_MM for v in (style.width_mm, style.height_mm)):
            error(
                "invalid_size", f"Width and height must be {MIN_GRAPH_MM:g} to {MAX_SIZE_MM:g} mm"
            )
        if not 4 <= style.font_size_pt <= 36 or not 0.5 <= style.point_size_pt <= 20:
            error("invalid_style", "Text must be 4 to 36 pt and points 0.5 to 20 pt")
    if spec.analysis is not None and (spec.analysis.revision < 1 or not spec.analysis.result_id):
        error("invalid_reference", "The analysis reference is incomplete")
    seen = set()
    for a in spec.annotations:
        if a.reference != spec.analysis:
            error(
                "annotation_reference",
                "Every annotation must refer to the same stored result as the graph",
            )
        if a.kind is AnnotationKind.PAIRWISE_P and spec.series_column_id is None and not spec.is_xy:
            if (
                a.group_a not in spec.levels
                or a.group_b not in spec.levels
                or (a.group_a == a.group_b)
            ):
                error("annotation_group", f"{a.group_b} − {a.group_a}: both groups must be drawn")
        key = (a.kind, a.group_a, a.group_b)
        if key in seen:
            error("duplicate_annotation", "An annotation is listed twice")
        seen.add(key)
    return issues


# ------------------------------------------------------------------ drawing data
@dataclass(frozen=True)
class BoxStats:
    median: float
    q1: float
    q3: float
    whisker_low: float
    whisker_high: float
    outliers: tuple[float, ...]


@dataclass(frozen=True)
class GroupDrawing:
    level: str
    values: tuple[float, ...]  # the observations, in dataset order
    offsets: tuple[float, ...]  # horizontal displacement only, so equal values stay visible
    centre: float | None = None
    lower: float | None = None
    upper: float | None = None
    box: BoxStats | None = None
    position: float = 0.0  # on the horizontal axis, where the first level is 0, the next 1 ...
    width: float = 1.0  # room on that axis; less than 1 when groups stand side by side
    series: int | None = None  # index of the second factor's level


@dataclass(frozen=True)
class Bracket:
    index_a: int
    index_b: int
    text: str


@dataclass(frozen=True)
class SeriesDrawing:
    """Points of a scatter or line graph."""

    level: str | None  # None: the graph has no series column
    x: tuple[float, ...]
    y: tuple[float, ...]
    runs: tuple[tuple[int, int], ...] = ()  # joined points [first, last); a gap separates runs


@dataclass(frozen=True)
class FitDrawing:
    """The stored line of a regression and, if shown, its stored band."""

    x: tuple[float, ...]
    estimate: tuple[float, ...]
    lower: tuple[float, ...] = ()
    upper: tuple[float, ...] = ()


@dataclass(frozen=True)
class BinDrawing:
    """Values from ``low`` up to, but not including, ``high``."""

    low: float
    high: float
    count: int


@dataclass(frozen=True)
class HeatDrawing:
    rows: tuple[str, ...]  # top to bottom
    cells: tuple[tuple[float | None, ...], ...]  # for each row; None has no value
    low: float  # the numbers at the two ends of the colour scale
    high: float
    colour: ColourAxis
    below: bool = False  # some values lie beyond that end
    above: bool = False


@dataclass(frozen=True)
class GraphDrawing:
    """Everything a renderer needs. It draws these numbers and calculates nothing."""

    graph_type: GraphType
    groups: tuple[GroupDrawing, ...]
    show_points: bool
    axes: AxisSpec
    style: GraphStyle
    brackets: tuple[Bracket, ...] = ()
    heading: str | None = None
    series: tuple[SeriesDrawing, ...] = ()  # scatter and line graphs, instead of ``groups``
    fit: FitDrawing | None = None
    ticks: tuple[str, ...] = ()  # names along the horizontal axis of a graph of groups
    series_names: tuple[str, ...] = ()  # levels of the second factor, for the key
    series_label: str = ""  # the second factor itself
    pairs: tuple[tuple[float, float], ...] = ()  # joined values of the two conditions
    bins: tuple[BinDrawing, ...] = ()  # histogram
    bin_rule: str = ""  # what chose the width; empty when the user set it
    heat: HeatDrawing | None = None  # heatmap; its columns are ``ticks``
    tick_positions: tuple[float, ...] = ()  # values over time: where each of ``ticks`` stands


@dataclass(frozen=True)
class DrawingResult:
    drawing: GraphDrawing | None
    issues: tuple[GraphicIssue, ...]
    notes: tuple[str, ...] = ()

    @property
    def errors(self) -> list[GraphicIssue]:
        return [i for i in self.issues if i.severity is Severity.ERROR]

    @property
    def warnings(self) -> list[GraphicIssue]:
        return [i for i in self.issues if i.severity is Severity.WARNING]


# -------------------------------------------------------------------- stored graph
@dataclass(frozen=True)
class GraphInfo:
    graph_id: str
    name: str
    spec: GraphSpec
    revision: int  # counts saves of this graph
    renderer: dict[str, Any]
    created_at: str
    updated_at: str
