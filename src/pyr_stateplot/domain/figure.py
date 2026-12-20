"""Figure pages and the objects placed on them (standard library only; ADR-010, ADR-026).

Positions and sizes are millimetres on the page, measured from its top-left corner, so
they do not depend on screen resolution or zoom. A graph object refers to a stored graph;
moving or resizing it never changes that graph.
"""

from __future__ import annotations

import dataclasses
import math
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from enum import StrEnum

from pyr_stateplot.domain.graphics import (
    MAX_SIZE_MM,
    MIN_SIZE_MM,
    MM_PER_INCH,
    POINTS_PER_INCH,
    GraphicIssue,
    graphic_error,
    graphic_warning,
)

FIGURE_SPEC_VERSION = 2
PLAIN_SPEC_VERSION = 1  # graphs, images and text only, as before M7
MIN_SHAPE_MM = 0.5
STRAIGHT_MM = 0.01  # the stored height of a horizontal line, or width of a vertical one
MIN_LINE_PT, MAX_LINE_PT = 0.1, 20.0
INK = "#1a1a1a"
_HEX = re.compile(r"#[0-9a-fA-F]{6}")
_TOLERANCE_MM = 0.01  # not visible in print

# Paper sizes (ISO 216 and US Letter), upright. A journal's column width is typed in.
PAGE_SIZES = {
    "A3": (297.0, 420.0),
    "A4": (210.0, 297.0),
    "A5": (148.0, 210.0),
    "US Letter": (215.9, 279.4),
}


class ObjectType(StrEnum):
    GRAPH = "graph"
    IMAGE = "image"
    TEXT = "text"
    PANEL_LABEL = "panel_label"
    LINE = "line"
    ARROW = "arrow"
    RECTANGLE = "rectangle"
    ELLIPSE = "ellipse"


LINE_TYPES = (ObjectType.LINE, ObjectType.ARROW)
FILLED_TYPES = (ObjectType.RECTANGLE, ObjectType.ELLIPSE)
SHAPE_TYPES = (*LINE_TYPES, *FILLED_TYPES)


@dataclass(frozen=True)
class PageSpec:
    width_mm: float = 180.0
    height_mm: float = 95.0

    def to_dict(self, version: int = PLAIN_SPEC_VERSION) -> dict[str, object]:
        return {
            "spec_version": version,
            "width_mm": self.width_mm,
            "height_mm": self.height_mm,
        }

    @classmethod
    def from_dict(cls, data: dict[str, object]) -> PageSpec:
        if data.get("spec_version") not in (PLAIN_SPEC_VERSION, FIGURE_SPEC_VERSION):
            raise ValueError(f"Unsupported figure version: {data.get('spec_version')!r}")
        return cls(float(data["width_mm"]), float(data["height_mm"]))  # type: ignore[arg-type]


@dataclass(frozen=True)
class FigureObject:
    """One object on the page.

    A line or arrow runs between two opposite corners of its rectangle: from the top left to
    the bottom right, unless ``flip_x`` (it starts at the right) or ``flip_y`` (it starts at
    the bottom). The outline of a rectangle or ellipse lies inside its size.
    """

    object_id: str
    object_type: ObjectType
    x_mm: float
    y_mm: float
    width_mm: float
    height_mm: float
    z_index: int = 0
    graph_id: str | None = None
    asset_id: str | None = None
    text: str = ""
    font_size_pt: float = 8.0
    bold: bool = False
    locked: bool = False
    group_id: str | None = None
    line_width_pt: float = 1.0
    line_colour: str = INK
    fill_colour: str = ""  # empty: nothing is filled, so nothing is hidden
    flip_x: bool = False
    flip_y: bool = False

    def moved_to(self, x_mm: float, y_mm: float) -> FigureObject:
        return dataclasses.replace(self, x_mm=float(x_mm), y_mm=float(y_mm))

    def resized(self, width_mm: float, height_mm: float) -> FigureObject:
        return dataclasses.replace(
            self,
            width_mm=max(self.min_size_mm, float(width_mm)),
            height_mm=max(self.min_size_mm, float(height_mm)),
        )

    @property
    def is_text(self) -> bool:
        return self.object_type in (ObjectType.TEXT, ObjectType.PANEL_LABEL)

    @property
    def is_shape(self) -> bool:
        return self.object_type in SHAPE_TYPES

    @property
    def is_line(self) -> bool:
        return self.object_type in LINE_TYPES

    @property
    def min_size_mm(self) -> float:
        if self.is_line:
            return STRAIGHT_MM
        return MIN_SHAPE_MM if self.is_shape else MIN_SIZE_MM

    @property
    def right_mm(self) -> float:
        return self.x_mm + self.width_mm

    @property
    def bottom_mm(self) -> float:
        return self.y_mm + self.height_mm

    @property
    def ends(self) -> tuple[tuple[float, float], tuple[float, float]]:
        """Where a line starts and where it ends; an arrow has its head at the end."""

        def extent(low: float, size: float, flip: bool) -> tuple[float, float]:
            high = low if size <= STRAIGHT_MM else low + size  # straight, not almost
            return (high, low) if flip else (low, high)

        x = extent(self.x_mm, self.width_mm, self.flip_x)
        y = extent(self.y_mm, self.height_mm, self.flip_y)
        return (x[0], y[0]), (x[1], y[1])

    def with_ends(self, start: tuple[float, float], end: tuple[float, float]) -> FigureObject:
        """The same line between two other points."""
        flip_x, flip_y = end[0] < start[0], end[1] < start[1]
        return dataclasses.replace(
            self,
            x_mm=min(start[0], end[0]),
            y_mm=min(start[1], end[1]),
            width_mm=max(STRAIGHT_MM, abs(end[0] - start[0])),
            height_mm=max(STRAIGHT_MM, abs(end[1] - start[1])),
            flip_x=flip_x,
            flip_y=flip_y,
        )

    @property
    def bleed_mm(self) -> float:
        """How far the drawing can reach beyond the rectangle (line width, arrow head)."""
        if not self.is_line:
            return 0.0
        widest = arrow_head_pt(self.line_width_pt)[1]
        reach = widest if self.object_type is ObjectType.ARROW else self.line_width_pt
        return reach / POINTS_PER_INCH * MM_PER_INCH / 2 + 0.5

    def properties(self) -> dict[str, object]:
        """The stored settings; those added in M7 only where they differ from the default."""
        found: dict[str, object] = {
            "text": self.text,
            "font_size_pt": self.font_size_pt,
            "bold": self.bold,
        }
        for name in _ADDED:
            value = getattr(self, name)
            if value != _DEFAULTS[name]:
                found[name] = value
        return found

    @staticmethod
    def added_properties(stored: dict[str, object]) -> dict[str, object]:
        """The M7 settings in a stored object; anything unknown is an error, not ignored."""
        unknown = set(stored) - set(_ADDED) - {"text", "font_size_pt", "bold"}
        if unknown:
            raise ValueError(f"Unknown figure object settings: {sorted(unknown)}")
        return {name: stored[name] for name in _ADDED if name in stored}


_ADDED = (
    "locked", "group_id", "line_width_pt", "line_colour", "fill_colour", "flip_x", "flip_y",
)  # fmt: skip
_DEFAULTS = {f.name: f.default for f in dataclasses.fields(FigureObject) if f.name in _ADDED}


def arrow_head_pt(line_width_pt: float) -> tuple[float, float]:
    """Length and width of an arrow head, in points."""
    length = max(6.0, 4.0 * line_width_pt)
    return length, 0.75 * length


def figure_version(objects: Sequence[FigureObject]) -> int:
    """Figures without any M7 feature stay readable by earlier builds."""
    added = any(o.is_shape or len(o.properties()) > 3 for o in objects)
    return FIGURE_SPEC_VERSION if added else PLAIN_SPEC_VERSION


@dataclass(frozen=True)
class FigureInfo:
    figure_id: str
    name: str
    page: PageSpec
    objects: tuple[FigureObject, ...]
    revision: int
    created_at: str
    updated_at: str

    def graph_ids(self) -> list[str]:
        return list(dict.fromkeys(o.graph_id for o in self.objects if o.graph_id))


def _label(o: FigureObject) -> str:
    if o.is_text:
        return f"Text {o.text!r}"
    article = "An" if o.object_type[0] in "aei" else "A"
    return f"{article} {o.object_type}"


def overlap(a: FigureObject, b: FigureObject) -> bool:
    """Do the rectangles of two objects share an area?"""
    return (
        min(a.right_mm, b.right_mm) - max(a.x_mm, b.x_mm) > _TOLERANCE_MM
        and min(a.bottom_mm, b.bottom_mm) - max(a.y_mm, b.y_mm) > _TOLERANCE_MM
    )


def _shape_issues(o: FigureObject, label: str) -> list[GraphicIssue]:
    if not MIN_LINE_PT <= o.line_width_pt <= MAX_LINE_PT:  # also refuses a value that is not finite
        return [
            graphic_error(
                "invalid_line_width", f"Lines must be {MIN_LINE_PT:g} to {MAX_LINE_PT:g} pt wide"
            )
        ]
    if not _HEX.fullmatch(o.line_colour) or (o.fill_colour and not _HEX.fullmatch(o.fill_colour)):
        return [graphic_error("invalid_colour", f"{label}: colours must be written as #RRGGBB")]
    if o.fill_colour and o.object_type not in FILLED_TYPES:
        return [graphic_error("invalid_colour", f"{label} cannot be filled")]
    return []


def validate_figure(page: PageSpec, objects: tuple[FigureObject, ...]) -> list[GraphicIssue]:
    issues: list[GraphicIssue] = []
    size = (page.width_mm, page.height_mm)
    if not all(math.isfinite(v) and MIN_SIZE_MM <= v <= MAX_SIZE_MM for v in size):
        return [
            graphic_error(
                "invalid_page", f"The page must be {MIN_SIZE_MM:g} to {MAX_SIZE_MM:g} mm each way"
            )
        ]
    if len({o.object_id for o in objects}) != len(objects):
        issues.append(graphic_error("duplicate_object", "Two objects have the same identifier"))
    for o in objects:
        label = _label(o)
        numbers = (o.x_mm, o.y_mm, o.width_mm, o.height_mm, o.font_size_pt)
        if not all(math.isfinite(v) for v in numbers) or o.width_mm <= 0 or o.height_mm <= 0:
            issues.append(graphic_error("invalid_geometry", f"{label} has an impossible size"))
            continue
        if (o.object_type is ObjectType.GRAPH) != (o.graph_id is not None) or (
            o.object_type is ObjectType.IMAGE
        ) != (o.asset_id is not None):
            issues.append(graphic_error("broken_link", f"{label} is not linked to its source"))
        if o.is_text and not 4 <= o.font_size_pt <= 72:
            issues.append(graphic_error("invalid_font", "Text must be 4 to 72 pt"))
        if o.is_shape:
            issues += _shape_issues(o, label)
        if (
            min(o.x_mm, o.y_mm) < -_TOLERANCE_MM
            or o.right_mm > page.width_mm + _TOLERANCE_MM
            or o.bottom_mm > page.height_mm + _TOLERANCE_MM
        ):
            issues.append(
                graphic_warning(
                    "outside_page",
                    f"{label} extends beyond the page and will be cut off",
                    "Move it, make it smaller or enlarge the page.",
                )
            )
    return issues + _covered(objects)


def _covered(objects: Sequence[FigureObject]) -> list[GraphicIssue]:
    """A filled shape over a graph or image can hide data, so it is never silent."""
    shapes = [o for o in objects if o.object_type in FILLED_TYPES and o.fill_colour]
    shown = [o for o in objects if o.graph_id or o.asset_id]
    found = [(s, o) for s in shapes for o in shown if s.z_index > o.z_index and overlap(s, o)]
    return [
        graphic_warning(
            "covers_content",
            f"{_label(shape)} with a filled area covers part of {_label(under).lower()}",
            "Send the shape back, or remove its fill.",
        )
        for shape, under in found
    ]


def drawing_notes(objects: Sequence[FigureObject]) -> tuple[str, ...]:
    """What the reader of the figure could mistake for a measurement (PRD §11.4)."""
    drawn = [o for o in objects if o.is_shape and o.object_type is not ObjectType.ELLIPSE]
    images = [o for o in objects if o.asset_id]
    if any(_touches(s, i) for s in drawn for i in images):
        return (
            "A line or rectangle drawn on an image is not a calibrated scale bar; do not label "
            "it as one",
        )
    return ()


def _touches(a: FigureObject, b: FigureObject) -> bool:
    """Like ``overlap``, but a straight line has no area."""
    return (
        a.x_mm < b.right_mm and a.right_mm > b.x_mm
        and a.y_mm < b.bottom_mm and a.bottom_mm > b.y_mm
    )  # fmt: skip


def two_panel_layout(
    page: PageSpec, graph_a: str, graph_b: str, title: str, new_id: Callable[[], str]
) -> tuple[FigureObject, ...]:
    """Two equal panels side by side, labelled A and B, under an editable title."""
    margin, gap, label = 3.0, 4.0, 5.0
    top = margin + (8.0 if title else 0.0)
    width = (page.width_mm - 2 * margin - gap) / 2
    height = page.height_mm - top - label - margin
    objects = []
    if title:
        objects.append(
            FigureObject(
                new_id(), ObjectType.TEXT, margin, margin, page.width_mm - 2 * margin, 7.0,
                z_index=0, text=title, font_size_pt=10.0,
            )
        )  # fmt: skip
    for index, (graph_id, letter) in enumerate(((graph_a, "A"), (graph_b, "B"))):
        x = margin + index * (width + gap)
        objects.append(
            FigureObject(
                new_id(), ObjectType.GRAPH, x, top + label, width, height,
                z_index=len(objects), graph_id=graph_id,
            )
        )  # fmt: skip
        objects.append(
            FigureObject(
                new_id(), ObjectType.PANEL_LABEL, x, top, 8.0, label + 1.0,
                z_index=len(objects), text=letter, font_size_pt=11.0, bold=True,
            )
        )  # fmt: skip
    return tuple(objects)
