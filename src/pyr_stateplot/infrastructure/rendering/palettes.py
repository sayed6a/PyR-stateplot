"""Colours for things that are told apart, and colour maps for heatmaps (ADR-025).

Colour is never the only cue. Symbols always differ as well; with one colour or greys, lines
also differ by dashes and bars by hatching.
"""

from __future__ import annotations

import matplotlib
import numpy as np
from matplotlib.colors import Colormap, LinearSegmentedColormap, to_rgb

from pyr_stateplot.domain.graph import (
    MAX_DISTINCT_SERIES,
    ColourScale,
    GraphStyle,
    Palette,
)

INK = "#1a1a1a"
MUTED = "#8c8c8c"
SINGLE_COLOUR = "#0072B2"
# Four Okabe-Ito colours that keep 3:1 contrast on white. Groups are always named on the
# axis, so colour is never the only cue; with more groups every group gets one colour.
OKABE_ITO = ("#0072B2", "#D55E00", "#009E73", "#CC79A7")
GREYS = ("#262626", "#949494", "#5c5c5c", "#787878")  # all above 3:1; neighbours differ most


def categorical(style: GraphStyle, count: int) -> list[str]:
    """One colour for each of ``count`` things; a single colour when they are too many."""
    chosen = {
        Palette.SINGLE: (),
        Palette.OKABE_ITO: OKABE_ITO,
        Palette.GREYS: GREYS,
        Palette.OWN: style.colours,
    }[style.palette]
    if count <= min(len(chosen), MAX_DISTINCT_SERIES):
        return list(chosen[:count])
    return [chosen[0] if chosen and style.palette is not Palette.OKABE_ITO else SINGLE_COLOUR] * (
        count
    )


def needs_pattern(style: GraphStyle) -> bool:
    """With one colour or greys, dashes and hatching help to tell things apart."""
    return style.palette in (Palette.SINGLE, Palette.GREYS)


def colour_map(scale: ColourScale) -> Colormap:
    if scale is ColourScale.GREYS:  # without pure white, which looks like an empty cell
        shades = matplotlib.colormaps["Greys"](np.linspace(0.12, 1, 256))
        return LinearSegmentedColormap.from_list("greys", shades)
    names = {
        ColourScale.CIVIDIS: "cividis",
        ColourScale.VIRIDIS: "viridis",
        ColourScale.PURPLE_ORANGE: "PuOr_r",
    }
    return matplotlib.colormaps[names[scale]]


def text_colour(background: tuple[float, ...]) -> str:
    """Black or white, whichever stands out more from the background."""
    parts = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
             for c in to_rgb(background[:3])]  # fmt: skip
    luminance = 0.2126 * parts[0] + 0.7152 * parts[1] + 0.0722 * parts[2]
    return "black" if (luminance + 0.05) / 0.05 >= 1.05 / (luminance + 0.05) else "white"
