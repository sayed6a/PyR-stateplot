"""Settings of graphs that need more than two columns or a plain axis (ADR-025, slice 3):
bins of a histogram, colours of a heatmap. Standard library only."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from enum import StrEnum

_HEX = re.compile(r"#[0-9a-fA-F]{6}")
MAX_COLOURS = 4
LOW_CONTRAST = 3.0  # against white paper; below this thin marks are hard to see


class ColourScale(StrEnum):
    """How a heatmap turns numbers into colours. No rainbow: its lightness goes up and down."""

    CIVIDIS = "cividis"
    VIRIDIS = "viridis"
    GREYS = "greys"
    PURPLE_ORANGE = "purple_orange"


COLOUR_SCALE_LABELS = {
    ColourScale.CIVIDIS: "Blue to yellow (Cividis)",
    ColourScale.VIRIDIS: "Purple to yellow (Viridis)",
    ColourScale.GREYS: "Light to dark grey",
    ColourScale.PURPLE_ORANGE: "Purple and orange around a centre",
}
DIVERGING = (ColourScale.PURPLE_ORANGE,)


@dataclass(frozen=True)
class BinSpec:
    """Bins of a histogram; ``None`` means chosen by the documented rule."""

    width: float | None = None
    start: float | None = None


@dataclass(frozen=True)
class ColourAxis:
    """The third axis of a heatmap: limits, the centre of a diverging scale, and its label."""

    scale: ColourScale = ColourScale.CIVIDIS
    low: float | None = None
    high: float | None = None
    centre: float = 0.0
    label: str = ""

    @property
    def diverging(self) -> bool:
        return self.scale in DIVERGING


def finite(*values: object) -> bool:
    return all(
        isinstance(v, int | float) and not isinstance(v, bool) and math.isfinite(v) for v in values
    )


def bin_problems(bins: BinSpec) -> list[tuple[str, str]]:
    if any(v is not None and not finite(v) for v in (bins.width, bins.start)):
        return [("invalid_bins", "The bin width and the start of the first bin must be numbers")]
    if bins.width is not None and bins.width <= 0:
        return [("invalid_bins", "The bin width must be above zero")]
    return []


def colour_axis_problems(axis: ColourAxis) -> list[tuple[str, str]]:
    if not finite(axis.centre) or any(
        v is not None and not finite(v) for v in (axis.low, axis.high)
    ):
        return [("invalid_colour_limit", "Colour limits must be finite numbers")]
    low, high = axis.low, axis.high
    if axis.diverging:
        if (low is not None and low >= axis.centre) or (high is not None and high <= axis.centre):
            return [("invalid_colour_limit", "Colour limits must lie on both sides of the centre")]
    elif low is not None and high is not None and low >= high:
        return [("invalid_colour_limit", "The lower colour limit must be below the upper one")]
    return []


def palette_problems(custom: bool, colours: tuple[str, ...]) -> list[tuple[str, str]]:
    if not custom:
        if colours:
            return [("invalid_palette", "Own colours belong to the palette of own colours")]
        return []
    if not 1 <= len(colours) <= MAX_COLOURS:
        return [("invalid_palette", f"Choose 1 to {MAX_COLOURS} colours")]
    if not all(_HEX.fullmatch(c) for c in colours):
        return [("invalid_palette", "Colours must be written as #RRGGBB")]
    if len({c.lower() for c in colours}) != len(colours):
        return [("invalid_palette", "The same colour is chosen twice")]
    return []


def luminance(colour: str) -> float:
    """Relative luminance of an sRGB colour (WCAG 2 definition)."""
    parts = []
    for i in (1, 3, 5):
        c = int(colour[i : i + 2], 16) / 255
        parts.append(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4)
    return 0.2126 * parts[0] + 0.7152 * parts[1] + 0.0722 * parts[2]


def contrast_on_white(colour: str) -> float:
    """WCAG 2 contrast ratio, from 1 (white) to 21 (black)."""
    return 1.05 / (luminance(colour) + 0.05)
