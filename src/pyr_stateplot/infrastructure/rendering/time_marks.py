"""Marks of values over time (ADR-030). Draws stored numbers; calculates none.

Each unit's curve is a thin line in its treatment's colour, broken where a value is
missing. The stored means are larger symbols joined by a thicker line, with their error
bars. Up to four treatments are told apart by symbol and line pattern as well as colour.
"""

from __future__ import annotations

from matplotlib.axes import Axes
from matplotlib.lines import Line2D

from pyr_stateplot.domain.graph import AxisScale, GraphDrawing
from pyr_stateplot.infrastructure.rendering.palettes import INK, categorical, needs_pattern
from pyr_stateplot.infrastructure.rendering.xy_marks import DASHES, MARKERS


def draw_time_course(axes: Axes, drawing: GraphDrawing) -> list[Line2D]:
    """Draw the curves and the means; return the key's entries (none without treatments)."""
    names = drawing.series_names
    count = max(len(names), 1)
    colours = categorical(drawing.style, count)
    dashed = len(names) > 1 and needs_pattern(drawing.style)
    size = drawing.style.point_size_pt
    if drawing.axes.y_scale is AxisScale.LOG10:
        axes.set_yscale("log")
    index = {name: i for i, name in enumerate(names)}
    for curve in drawing.series:
        i = index.get(curve.level, 0) if curve.level is not None else 0
        for first, last in curve.runs:
            axes.plot(
                curve.x[first:last], curve.y[first:last], color=colours[i], linewidth=0.6,
                alpha=0.55, marker="o", markersize=size * 0.5, linestyle="-", zorder=2,
                gid="unit-curve",
            )  # fmt: skip
    key = []
    for i in range(count):
        mine = [g for g in drawing.groups if (g.series or 0) == i and g.centre is not None]
        colour, marker = colours[i], MARKERS[i] if names else "o"
        dashes = DASHES[i] if dashed else "-"
        if mine:
            axes.plot(
                [g.position for g in mine], [g.centre for g in mine], color=colour,
                linewidth=1.6, linestyle=dashes, marker=marker, markersize=size * 1.4,
                markerfacecolor=colour, markeredgecolor="white", markeredgewidth=0.5,
                zorder=4, gid="means",
            )  # fmt: skip
        for g in mine:
            if g.lower is not None and g.upper is not None:
                assert g.centre is not None
                axes.errorbar(
                    [g.position], [g.centre],
                    yerr=[[g.centre - g.lower], [g.upper - g.centre]], fmt="none",
                    ecolor=colour if names else INK, elinewidth=1.0, capsize=2, capthick=1.0,
                    zorder=5,
                )  # fmt: skip
        if names:
            key.append(
                Line2D(
                    [], [], label=names[i], color=colour, linewidth=1.2, linestyle=dashes,
                    marker=marker, markersize=size, markerfacecolor=colour,
                    markeredgecolor="white",
                )
            )  # fmt: skip
    return key
