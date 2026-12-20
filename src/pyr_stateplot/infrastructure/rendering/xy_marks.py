"""Marks of scatter and line graphs (ADR-025). Draws stored numbers; calculates none.

Up to four series are told apart by symbol as well as colour, so the graph still works in
greyscale and for readers who do not see the colours. The key stands above the data area.
"""

from __future__ import annotations

from matplotlib.axes import Axes
from matplotlib.lines import Line2D

from pyr_stateplot.domain.graph import (
    MAX_DISTINCT_SERIES,
    AxisScale,
    GraphDrawing,
    GraphType,
)
from pyr_stateplot.infrastructure.rendering.palettes import INK, categorical, needs_pattern

MARKERS = ("o", "s", "^", "D")
DASHES = ("-", "--", "-.", ":")


def draw_xy(axes: Axes, drawing: GraphDrawing) -> list[Line2D]:
    """Draw the series and the fit; return the key's entries (none when nothing is told apart)."""
    count = len(drawing.series)
    distinct = 1 < count <= MAX_DISTINCT_SERIES
    colours = categorical(drawing.style, count if distinct else 1)
    dashed = distinct and needs_pattern(drawing.style)
    joined = drawing.graph_type is GraphType.LINE
    size = drawing.style.point_size_pt
    key = []
    if drawing.axes.x_scale is AxisScale.LOG10:
        axes.set_xscale("log")
    if drawing.axes.y_scale is AxisScale.LOG10:
        axes.set_yscale("log")
    for i, series in enumerate(drawing.series):
        colour = colours[i if distinct else 0]
        marker = MARKERS[i] if distinct else "o"
        dashes = DASHES[i] if dashed else "-"
        points = {
            "marker": marker, "markersize": size, "markerfacecolor": colour,
            "markeredgecolor": "white", "markeredgewidth": 0.4,
        }  # fmt: skip
        if joined:
            for first, last in series.runs:
                axes.plot(
                    series.x[first:last], series.y[first:last], linestyle=dashes, color=colour,
                    linewidth=1.0, marker=None, zorder=2, gid="joined",
                )  # fmt: skip
        # A value with a gap on both sides has no line, so its point is always drawn.
        alone = [a for a, b in series.runs if b - a == 1]
        shown = range(len(series.x)) if drawing.show_points else alone
        if shown:
            axes.plot(
                [series.x[j] for j in shown], [series.y[j] for j in shown], linestyle="none",
                zorder=3, gid="observations", **points,
            )  # fmt: skip
        if distinct:
            key.append(
                Line2D(
                    [], [], label=series.level, color=colour, linewidth=1.0,
                    linestyle=dashes if joined else "none",
                    **(points if drawing.show_points else {}),
                )
            )  # fmt: skip
    if drawing.fit is not None:
        fit = drawing.fit
        if fit.lower:
            axes.fill_between(
                fit.x, fit.lower, fit.upper, color=INK, alpha=0.15, linewidth=0, zorder=1,
                gid="fit-band",
            )  # fmt: skip
        # below the points: a line never hides an observation
        axes.plot(fit.x, fit.estimate, color=INK, linewidth=1.2, zorder=2, gid="fit")
    return key
