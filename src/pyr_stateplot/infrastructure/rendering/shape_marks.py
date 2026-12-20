"""Lines, arrows, rectangles and ellipses drawn by hand on a figure page (ADR-026)."""

from __future__ import annotations

import math

from matplotlib.figure import Figure
from matplotlib.lines import Line2D
from matplotlib.patches import Ellipse, Patch, Polygon, Rectangle

from pyr_stateplot.application.ports import RenderItem
from pyr_stateplot.domain.figure import FigureObject, ObjectType, arrow_head_pt
from pyr_stateplot.domain.graphics import MM_PER_INCH, POINTS_PER_INCH

Point = tuple[float, float]


def draw_shape(figure: Figure, item: RenderItem, page_height_mm: float) -> None:
    """Draw ``item.shape`` at the item's place, in inches from the page's bottom left."""
    shape = item.shape
    assert shape is not None

    def inches(x: float, y: float) -> Point:
        return x / MM_PER_INCH, (page_height_mm - y) / MM_PER_INCH

    if shape.is_line:
        _line(figure, shape, item, inches)
        return
    stroke = shape.line_width_pt / POINTS_PER_INCH
    left, bottom = inches(item.x_mm, item.y_mm + item.height_mm)
    width, height = item.width_mm / MM_PER_INCH, item.height_mm / MM_PER_INCH
    inset = min(stroke, width, height) / 2  # the outline stays inside the given size
    inner = (max(width - 2 * inset, 1e-6), max(height - 2 * inset, 1e-6))
    look = {
        "edgecolor": shape.line_colour,
        "facecolor": shape.fill_colour or "none",
        "linewidth": shape.line_width_pt,
    }
    patch: Patch
    if shape.object_type is ObjectType.ELLIPSE:
        patch = Ellipse((left + width / 2, bottom + height / 2), *inner, **look)
    else:
        patch = Rectangle((left + inset, bottom + inset), *inner, joinstyle="miter", **look)
    _add(figure, patch, item)


def _line(figure: Figure, shape: FigureObject, item: RenderItem, inches) -> None:
    placed = shape.moved_to(item.x_mm, item.y_mm)
    start, end = (inches(*point) for point in placed.ends)
    length = math.dist(start, end)
    stop = end
    if shape.object_type is ObjectType.ARROW and length > 0:
        head, across = (v / POINTS_PER_INCH for v in arrow_head_pt(shape.line_width_pt))
        head, across = min(head, length), across * min(1.0, length / head)
        ux, uy = (end[0] - start[0]) / length, (end[1] - start[1]) / length
        stop = (end[0] - head * ux, end[1] - head * uy)
        corners = [
            end,
            (stop[0] - uy * across / 2, stop[1] + ux * across / 2),
            (stop[0] + uy * across / 2, stop[1] - ux * across / 2),
        ]
        _add(figure, Polygon(corners, facecolor=shape.line_colour, edgecolor="none"), item)
    line = Line2D(
        (start[0], stop[0]), (start[1], stop[1]), color=shape.line_colour,
        linewidth=shape.line_width_pt, solid_capstyle="butt",
    )  # fmt: skip
    _add(figure, line, item)


def _add(figure: Figure, artist, item: RenderItem) -> None:
    artist.set(transform=figure.dpi_scale_trans, zorder=item.z_index, gid="shape")
    figure.add_artist(artist)
