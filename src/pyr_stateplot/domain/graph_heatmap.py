"""Heatmap: one stored value for each combination of a column and a row (ADR-025, slice 3).

Standard library only. Nothing is averaged: several values in one cell are refused. Nothing is
reordered by similarity: rows and columns keep their order. A cell without a value is marked,
because an empty cell could otherwise be read as the lightest colour.
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Sequence

from pyr_stateplot.domain.graph_model import (
    DrawingResult,
    GraphDrawing,
    GraphSpec,
    HeatDrawing,
)
from pyr_stateplot.domain.graph_options import COLOUR_SCALE_LABELS, ColourAxis
from pyr_stateplot.domain.graphics import GraphicIssue, graphic_error, graphic_warning
from pyr_stateplot.domain.project import Severity
from pyr_stateplot.domain.reporting import format_number

_NAMED = 3


def _cells(
    spec: GraphSpec,
    x_values: Sequence[object],
    y_values: Sequence[object],
    values: Sequence[object],
) -> tuple[dict[tuple[str, str], float], list[GraphicIssue]]:
    """Values by (row, column); every other row of the dataset is reported."""
    columns, rows = set(spec.levels), set(spec.series_levels)
    found: dict[tuple[str, str], float] = {}
    repeated: Counter[tuple[str, str]] = Counter()
    count: Counter[str] = Counter()
    for x, y, value in zip(x_values, y_values, values, strict=True):
        if x is None or x == "" or y is None or y == "":
            count["unplaced"] += 1
            continue
        place = (str(y), str(x))
        if place[0] not in rows or place[1] not in columns:
            count["other"] += 1
        elif value is None:
            continue  # the cell is marked as empty
        elif isinstance(value, bool) or not isinstance(value, int | float):
            count["text"] += 1
        elif not math.isfinite(value):
            count["not_finite"] += 1
        elif place in found:
            repeated[place] += 1
        else:
            found[place] = float(value)
    issues = []
    if count["text"]:
        issues.append(graphic_error("not_numeric", "The colour column does not hold numbers"))
    if repeated:
        examples = [f"{r} and {c} ({n + 1} values)" for (r, c), n in repeated.items()]
        more = f" and {len(examples) - _NAMED} more" if len(examples) > _NAMED else ""
        issues.append(
            graphic_error(
                "repeated_position",
                f"A cell can show one value; several were found for "
                f"{', '.join(examples[:_NAMED])}{more}",
                "Values are never averaged to draw a graph. Choose columns that separate them, "
                "or summarise the data first (Data › Transform).",
            )
        )
    for key, code, why in (
        ("unplaced", "rows_without_group", "have no row or column"),
        ("other", "rows_in_other_groups", "belong to rows or columns that are not drawn"),
        ("not_finite", "non_finite_values", "hold a value that is not finite"),
    ):
        if count[key]:
            issues.append(
                graphic_warning(code, f"{count[key]} dataset row(s) are not drawn: they {why}")
            )
    if not found and not count["text"]:
        issues.append(graphic_error("empty_group", "There are no values to draw"))
    return found, issues


def colour_limits(axis: ColourAxis, values: Sequence[float]) -> tuple[float, float]:
    """The numbers at the two ends of the scale.

    A diverging scale reaches equally far on both sides of its centre, so equal distances from
    the centre always have equally strong colours.
    """
    if axis.diverging:
        ends = [v for v in (axis.low, axis.high) if v is not None] or list(values)
        reach = max(abs(v - axis.centre) for v in ends) or 1.0
        return axis.centre - reach, axis.centre + reach
    low = min(values) if axis.low is None else axis.low
    high = max(values) if axis.high is None else axis.high
    if low >= high:  # one value only, or a limit beyond all values
        return (low, low + 1.0) if axis.low is not None else (high - 1.0, high)
    return low, high


def build_heatmap(
    spec: GraphSpec,
    x_values: Sequence[object],
    y_values: Sequence[object],
    values: Sequence[object],
    issues: list[GraphicIssue],
    notes: list[str],
) -> DrawingResult:
    """Drawing data for a valid heatmap specification."""
    found, problems = _cells(spec, x_values, y_values, values)
    issues, notes = issues + problems, list(notes)
    if any(i.severity is Severity.ERROR for i in issues):
        return DrawingResult(None, tuple(issues), tuple(notes))
    low, high = colour_limits(spec.colour, list(found.values()))
    below = sum(v < low for v in found.values())
    above = sum(v > high for v in found.values())
    if below or above:
        issues.append(
            graphic_warning(
                "outside_limits",
                f"{below + above} value(s) lie outside the colour limits and have the colour of "
                "the nearest end",
                "Widen the colour limits or leave them empty.",
            )
        )
    empty = len(spec.levels) * len(spec.series_levels) - len(found)
    if empty:
        notes.append(f"{empty} cell(s) have no value and are marked with a cross")
    heat = HeatDrawing(
        rows=spec.series_levels,
        cells=tuple(tuple(found.get((r, c)) for c in spec.levels) for r in spec.series_levels),
        low=low,
        high=high,
        colour=spec.colour,
        below=below > 0,
        above=above > 0,
    )
    drawing = GraphDrawing(
        graph_type=spec.graph_type,
        groups=(),
        show_points=spec.show_points,
        axes=spec.axes,
        style=spec.style,
        ticks=spec.levels,
        heat=heat,
    )
    return DrawingResult(drawing, tuple(issues), tuple(notes))


def heatmap_legend_text(spec: GraphSpec, drawing: GraphDrawing) -> str:
    """A draft figure legend: what a colour means and what is missing."""
    heat = drawing.heat
    assert heat is not None
    total = sum(v is not None for row in heat.cells for v in row)
    size = f"{len(heat.rows)} rows × {len(drawing.ticks)} columns"
    what = spec.colour.label or "value"
    sentences = [
        f"Heatmap of {what} ({size}); each cell is one dataset row (n = {total}); rows of the "
        "dataset are not necessarily independent",
        f"Colours run linearly from {format_number(heat.low)} to {format_number(heat.high)} "
        f"({COLOUR_SCALE_LABELS[spec.colour.scale]})",
    ]
    if spec.colour.diverging:
        sentences[1] += f"; the lightest colour is {format_number(spec.colour.centre)}"
    if heat.below or heat.above:
        sentences.append("Values beyond the colour limits have the colour of the nearest end")
    empty = len(heat.rows) * len(drawing.ticks) - total
    if empty:
        sentences.append(f"Crosses mark {empty} cell(s) without a value")
    if spec.show_points:
        sentences.append("Printed numbers are rounded")
    return ". ".join(sentences) + "."
