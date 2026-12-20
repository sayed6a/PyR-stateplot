"""Marks of the graphs that compare groups (ADR-010, ADR-025). Draws stored numbers only.

Levels of a second factor are told apart by symbol or hatching as well as by colour, so the
graph still works in greyscale and for readers who do not see the colours.
"""

from __future__ import annotations

from matplotlib.axes import Axes
from matplotlib.colors import to_rgb
from matplotlib.lines import Line2D
from matplotlib.patches import Patch

from pyr_stateplot.domain.graph import (
    MEAN_TYPES,
    GraphDrawing,
    GraphType,
    GroupDrawing,
)
from pyr_stateplot.infrastructure.rendering.palettes import (
    INK,
    MUTED,
    categorical,
    needs_pattern,
)
from pyr_stateplot.infrastructure.rendering.xy_marks import DASHES, MARKERS

HATCHES = ("", "////", "....", "xxxx")  # bars side by side in one colour
_TINT = 0.3  # share of the colour in a bar's face; its edge has the full colour


def draw_groups(axes: Axes, drawing: GraphDrawing) -> list[Line2D | Patch]:
    """Draw every group; return the key's entries (none when the axis names every group)."""
    colours = _colours(drawing)
    for first, second in drawing.pairs:
        left, right = drawing.groups
        axes.plot(
            [left.position, right.position], [first, second], color=MUTED, linewidth=0.8,
            zorder=2, gid="pair",
        )  # fmt: skip
    if drawing.series_names and drawing.graph_type is GraphType.MEAN_CI:
        _join_means(axes, drawing, colours)
    for group, colour in zip(drawing.groups, colours, strict=True):
        if group.box is not None:
            _box(axes, group, colour, drawing)
        if drawing.graph_type is GraphType.BAR:
            _bar(axes, group, colour, drawing)
        _group(axes, group, colour, drawing)
    return _key(drawing, colours)


def draw_histogram(axes: Axes, drawing: GraphDrawing) -> None:
    """Counts as bars that touch, because the bins do."""
    colour = categorical(drawing.style, 1)[0]
    axes.bar(
        [b.low for b in drawing.bins], [b.count for b in drawing.bins],
        width=[b.high - b.low for b in drawing.bins], align="edge", bottom=0, zorder=1,
        facecolor=_tint(colour), edgecolor=colour, linewidth=0.8, gid="bin",
    )  # fmt: skip


def _colours(drawing: GraphDrawing) -> list[str]:
    count = len(drawing.series_names) or len(drawing.groups)
    colours = categorical(drawing.style, count)
    return [
        colours[i if group.series is None else group.series]
        for i, group in enumerate(drawing.groups)
    ]


def _aside(group: GroupDrawing, drawing: GraphDrawing) -> float:
    """Means stand beside the observations, so neither hides the other."""
    beside = drawing.graph_type is GraphType.MEAN_CI and drawing.show_points
    return 0.16 * group.width if beside else 0.0


def _tint(colour: str) -> tuple[float, float, float]:
    r, g, b = (1 - _TINT * (1 - part) for part in to_rgb(colour))
    return r, g, b


def _bar_style(colour: str, series: int | None, drawing: GraphDrawing) -> dict[str, object]:
    plain = series is None or not needs_pattern(drawing.style)
    hatch = "" if plain else HATCHES[series or 0]
    return {"facecolor": _tint(colour), "edgecolor": colour, "linewidth": 0.8, "hatch": hatch}


def _bar(axes: Axes, group: GroupDrawing, colour: str, drawing: GraphDrawing) -> None:
    width = 0.62 if group.series is None else 0.92 * group.width
    axes.bar(
        [group.position], [group.centre], width=width, bottom=0, zorder=1, gid="bar",
        **_bar_style(colour, group.series, drawing),
    )  # fmt: skip


def _join_means(axes: Axes, drawing: GraphDrawing, colours: list[str]) -> None:
    """The lines of an interaction graph: the stored means of one level of the second factor."""
    for series in range(len(drawing.series_names)):
        members = [i for i, g in enumerate(drawing.groups) if g.series == series]
        groups = [drawing.groups[i] for i in members]
        single = needs_pattern(drawing.style)
        axes.plot(
            [g.position + _aside(g, drawing) for g in groups], [g.centre for g in groups],
            color=colours[members[0]], linewidth=1.0, linestyle=DASHES[series] if single else "-",
            zorder=2, gid="means-joined",
        )  # fmt: skip


def _box(axes: Axes, group: GroupDrawing, colour: str, drawing: GraphDrawing) -> None:
    box = group.box
    assert box is not None
    line = {"color": INK, "linewidth": 0.8}
    axes.bxp(
        [
            {
                "med": box.median, "q1": box.q1, "q3": box.q3, "whislo": box.whisker_low,
                "whishi": box.whisker_high, "fliers": list(box.outliers),
            }
        ],
        positions=[group.position],
        widths=0.62,
        manage_ticks=False,
        # With the points drawn, outliers are among them and are not drawn twice.
        showfliers=not drawing.show_points,
        boxprops=line,
        whiskerprops=line,
        capprops=line,
        medianprops={"color": INK, "linewidth": 1.6},
        flierprops={
            "marker": "o", "markersize": drawing.style.point_size_pt, "markerfacecolor": "none",
            "markeredgecolor": colour,
        },
    )  # fmt: skip


def _group(axes: Axes, group: GroupDrawing, colour: str, drawing: GraphDrawing) -> None:
    """The observations, the error bar and the centre of one group."""
    size = drawing.style.point_size_pt
    means = drawing.graph_type in MEAN_TYPES
    aside = _aside(group, drawing)
    x = group.position
    if drawing.show_points:
        spread = group.width * (0.5 if aside else 1.0)
        axes.plot(
            [x - aside + dx * spread for dx in group.offsets], group.values, linestyle="none",
            marker="o", markersize=size, markerfacecolor=MUTED if means else colour,
            markeredgecolor="white", markeredgewidth=0.4, zorder=3, gid="observations",
        )  # fmt: skip
    if group.lower is not None and group.upper is not None:
        assert group.centre is not None
        axes.errorbar(
            [x + aside], [group.centre],
            yerr=[[group.centre - group.lower], [group.upper - group.centre]],
            fmt="none", ecolor=INK, elinewidth=1.0, capsize=3 if group.series is None else 2,
            capthick=1.0, zorder=4,
        )  # fmt: skip
    if group.centre is None or drawing.graph_type is GraphType.BAR:
        return
    if means:
        axes.plot(
            [x + aside], [group.centre], linestyle="none", marker=MARKERS[group.series or 0],
            markersize=size * 1.6, markerfacecolor=colour, markeredgecolor="white",
            markeredgewidth=0.6, zorder=5, gid="centre",
        )  # fmt: skip
    else:
        axes.plot(
            [x - 0.26, x + 0.26], [group.centre] * 2, linestyle="-", color=INK, linewidth=1.6,
            zorder=5, gid="centre",
        )  # fmt: skip


def _key(drawing: GraphDrawing, colours: list[str]) -> list[Line2D | Patch]:
    entries: list[Line2D | Patch] = []
    for series, name in enumerate(drawing.series_names):
        colour = next(c for g, c in zip(drawing.groups, colours, strict=True) if g.series == series)
        if drawing.graph_type is GraphType.BAR:
            entries.append(Patch(label=name, **_bar_style(colour, series, drawing)))
            continue
        single = needs_pattern(drawing.style)
        entries.append(
            Line2D(
                [], [], label=name, color=colour, linewidth=1.0,
                linestyle=DASHES[series] if single else "-", marker=MARKERS[series],
                markersize=drawing.style.point_size_pt * 1.6, markeredgecolor="white",
                markeredgewidth=0.6,
            )
        )  # fmt: skip
    return entries
