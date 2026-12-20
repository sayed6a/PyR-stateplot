"""Cells, crosses, numbers and the colour bar of a heatmap (ADR-025). Calculates nothing."""

from __future__ import annotations

import numpy as np
from matplotlib.axes import Axes
from matplotlib.colors import Normalize
from matplotlib.figure import Figure
from matplotlib.text import Text

from pyr_stateplot.domain.graph import GraphDrawing
from pyr_stateplot.domain.reporting import format_number
from pyr_stateplot.infrastructure.rendering.palettes import (
    INK,
    MUTED,
    colour_map,
    text_colour,
)

_OUTLINED = 900  # white lines between the cells, as long as the cells are large enough


def draw_heatmap(figure: Figure, axes: Axes, drawing: GraphDrawing) -> list[Text]:
    """Draw the cells from top to bottom; return the printed numbers."""
    heat = drawing.heat
    assert heat is not None
    font = drawing.style.font_size_pt
    rows, columns = len(heat.rows), len(drawing.ticks)
    values = np.ma.masked_invalid([[np.nan if v is None else v for v in row] for row in heat.cells])
    norm, colours = Normalize(heat.low, heat.high), colour_map(heat.colour.scale)
    lines = rows * columns <= _OUTLINED
    mesh = axes.pcolormesh(
        np.arange(columns + 1) - 0.5, np.arange(rows + 1) - 0.5, values, cmap=colours, norm=norm,
        edgecolors="white" if lines else "face", linewidth=0.5 if lines else 0.1, gid="cells",
    )  # fmt: skip
    printed = []
    for r, row in enumerate(heat.cells):
        for c, value in enumerate(row):
            if value is None:
                axes.plot(
                    [c - 0.3, c + 0.3, np.nan, c - 0.3, c + 0.3],
                    [r - 0.3, r + 0.3, np.nan, r + 0.3, r - 0.3],
                    color=MUTED, linewidth=0.6, gid="no-value",
                )  # fmt: skip
            elif drawing.show_points:
                printed.append(
                    axes.text(
                        c, r, format_number(value), ha="center", va="center", fontsize=font,
                        color=text_colour(colours(norm(value))), parse_math=False, gid="value",
                    )
                )  # fmt: skip
    axes.set_xlim(-0.5, columns - 0.5)
    axes.set_ylim(rows - 0.5, -0.5)
    for side in axes.spines.values():
        side.set_visible(False)
    axes.tick_params(length=0)
    axes.set_xticks(range(columns), drawing.ticks, fontsize=font, parse_math=False)
    axes.set_yticks(range(rows), heat.rows, fontsize=font, parse_math=False)

    bar_axes = axes.inset_axes((1.04, 0, 0.05, 1))
    extend = {(True, True): "both", (True, False): "min", (False, True): "max"}.get(
        (heat.below, heat.above), "neither"
    )
    bar = figure.colorbar(mesh, cax=bar_axes, extend=extend)
    bar.outline.set_visible(False)
    bar_axes.tick_params(labelsize=font, width=0.6)
    bar_axes.yaxis.get_offset_text().set_fontsize(font)
    if heat.colour.label:
        bar.set_label(heat.colour.label, fontsize=font, color=INK, parse_math=False)
    return printed
