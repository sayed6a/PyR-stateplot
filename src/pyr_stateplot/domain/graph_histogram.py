"""Histogram: how often values fall in bins of equal width (ADR-025, slice 3).

Standard library only. Counting in bins is an aggregation, so it is never silent: width,
start, the rule for a value on an edge and the number of values are stated in the legend.
Bins are found in decimal arithmetic on the numbers as they are written, because 0.3 / 0.1 is
2.9999999999999996 in binary and would put the value in the wrong bin.
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Iterator, Sequence
from decimal import ROUND_FLOOR, Decimal

from pyr_stateplot.domain.descriptives import quantile_type7
from pyr_stateplot.domain.graph_model import (
    BinDrawing,
    DrawingResult,
    GraphDrawing,
    GraphSpec,
)
from pyr_stateplot.domain.graphics import GraphicIssue, graphic_error, graphic_warning
from pyr_stateplot.domain.project import Severity

MAX_AUTOMATIC_BINS = 100
MAX_BINS = 500
FEW_VALUES = 20  # with fewer, the shape depends mostly on the choice of bins
_UNEVEN = 10  # bins narrower than this many recording steps look uneven when they do not fit
_NICE = (Decimal(1), Decimal(2), Decimal("2.5"), Decimal(5))


def _decimal(value: float) -> Decimal:
    return Decimal(repr(value)) if isinstance(value, float) else Decimal(value)


def recording_step(values: Sequence[Decimal]) -> Decimal:
    """The last decimal place that the values use, for example 0.1 or 1."""
    exponent = min(v.normalize().as_tuple().exponent for v in values)  # type: ignore[type-var]
    return Decimal(1).scaleb(min(int(exponent), 0))


def _fits(width: Decimal, step: Decimal) -> bool:
    """Does a bin hold a whole number of recording steps? Very fine steps never matter."""
    return width / step > 10**12 or width % step == 0


def _nice_widths(at_least: Decimal, step: Decimal) -> Iterator[Decimal]:
    """1, 2, 2.5 and 5 times a power of ten, if a bin then holds whole recording steps."""
    exponent = at_least.adjusted() - 1
    while True:
        for factor in _NICE:
            width = factor.scaleb(exponent)
            if width >= at_least and _fits(width, step):
                yield width
        exponent += 1


def _quartile_distance(values: Sequence[float]) -> float:
    ordered = sorted(values)
    return quantile_type7(ordered, 0.75) - quantile_type7(ordered, 0.25)


def bin_rule(values: Sequence[float]) -> str:
    """Freedman-Diaconis: 2 IQR / n^(1/3). Without a distance between the quartiles it gives
    nothing, and Sturges' number of bins is used."""
    if min(values) == max(values):
        return "one width for a single repeated value"
    return "the Freedman–Diaconis rule" if _quartile_distance(values) > 0 else "Sturges' rule"


def automatic_width(values: Sequence[float]) -> Decimal:
    """The width of ``bin_rule`` at the nearest convenient number.

    Nearest means the smallest ratio between the two, so half and double are equally far; the
    wider one is used when they tie.
    """
    numbers = [_decimal(v) for v in values]
    low, high = min(numbers), max(numbers)
    step = recording_step(numbers)
    if low == high:
        return Decimal(1)
    wanted = 2 * _quartile_distance(values) / len(values) ** (1 / 3)
    if wanted <= 0:
        wanted = float(high - low) / (math.ceil(math.log2(len(values))) + 1)
    target = max(_decimal(wanted), step)
    below: Decimal | None = None
    # A tenth of the target always leaves a convenient number below it, unless the step forbids it.
    for width in _nice_widths(max(target / 10, step), step):
        if (high - low) / width > MAX_AUTOMATIC_BINS - 1:
            continue
        if width >= target:
            return width if below is None or width / target <= target / below else below
        below = width
    raise AssertionError("unreachable")


def count_bins(
    values: Sequence[float], width: Decimal, start: Decimal | None
) -> list[BinDrawing] | None:
    """Counts in bins [start + k width, start + (k + 1) width); ``None`` when there are too many."""
    numbers = [_decimal(v) for v in values]
    if start is None:
        start = (min(numbers) / width).to_integral_value(ROUND_FLOOR) * width
    if (max(numbers) - start) / width >= MAX_BINS:
        return None
    places = Counter(int((v - start) // width) for v in numbers)
    return [
        BinDrawing(float(start + k * width), float(start + (k + 1) * width), places[k])
        for k in range(max(places) + 1)
    ]


def _clean(values: Sequence[object]) -> tuple[list[float], list[GraphicIssue]]:
    found: list[float] = []
    count: Counter[str] = Counter()
    for value in values:
        if value is None:
            count["missing"] += 1
        elif isinstance(value, bool) or not isinstance(value, int | float):
            count["text"] += 1
        elif not math.isfinite(value):
            count["not_finite"] += 1
        else:
            found.append(value)
    if count["text"]:
        return [], [graphic_error("not_numeric", "The value column does not hold numbers")]
    issues = [
        graphic_warning(code, f"{count[key]} row(s) are not counted: they {why}")
        for key, code, why in (
            ("missing", "missing_values", "have no value"),
            ("not_finite", "non_finite_values", "hold a value that is not finite"),
        )
        if count[key]
    ]
    if not found:
        issues.append(graphic_error("empty_group", "There are no values to count"))
    return found, issues


def build_histogram(
    spec: GraphSpec, values: Sequence[object], issues: list[GraphicIssue], notes: list[str]
) -> DrawingResult:
    """Drawing data for a valid histogram specification."""
    found, problems = _clean(values)
    issues, notes = issues + problems, list(notes)

    def result(drawing: GraphDrawing | None = None) -> DrawingResult:
        return DrawingResult(drawing, tuple(issues), tuple(notes))

    if any(i.severity is Severity.ERROR for i in issues):
        return result()
    start = None if spec.bins.start is None else _decimal(spec.bins.start)
    width = automatic_width(found) if spec.bins.width is None else _decimal(spec.bins.width)
    below = 0 if start is None else sum(_decimal(v) < start for v in found)
    if below:
        issues.append(
            graphic_error(
                "values_before_first_bin",
                f"{below} value(s) lie below the start of the first bin and would not be counted",
                "Start the first bin at or below the smallest value, or leave it empty.",
            )
        )
        return result()
    bins = count_bins(found, width, start)
    if bins is None:
        issues.append(
            graphic_error(
                "too_many_bins", f"This width gives more than {MAX_BINS} bins", "Use wider bins."
            )
        )
        return result()
    low, high = spec.axes.x_min, spec.axes.x_max
    cut = [b for b in bins if (low is not None and b.low < low)
           or (high is not None and b.high > high)]  # fmt: skip
    hidden = sum(b.count for b in cut)
    if hidden:
        issues.append(
            graphic_warning(
                "outside_limits",
                f"Bins with {hidden} value(s) lie partly or wholly outside the axis limits",
                "Widen the limits or leave them empty.",
            )
        )
    top = max(b.count for b in bins)
    if spec.axes.y_max is not None and top > spec.axes.y_max:
        issues.append(
            graphic_warning(
                "outside_limits",
                f"The tallest bar ({top}) is higher than the axis",
                "Raise the limit or leave it empty.",
            )
        )
    step = recording_step([_decimal(v) for v in found])
    if width / step < _UNEVEN and not _fits(width, step):
        notes.append(
            f"The values are recorded in steps of {step.normalize():f}, so bins of width "
            f"{width.normalize():f} hold different numbers of possible values"
        )
    if len(found) < FEW_VALUES:
        notes.append(
            f"With {len(found)} values the shape depends mostly on the bins; a graph of "
            "individual values shows more"
        )
    return result(
        GraphDrawing(
            graph_type=spec.graph_type,
            groups=(),
            show_points=False,
            axes=spec.axes,
            style=spec.style,
            bins=tuple(bins),
            bin_rule=bin_rule(found) if spec.bins.width is None else "",
        )
    )


def histogram_legend_text(spec: GraphSpec, drawing: GraphDrawing) -> str:
    """A draft figure legend: what is counted, and exactly how."""
    total = sum(b.count for b in drawing.bins)
    first = drawing.bins[0]
    width = _decimal(first.high) - _decimal(first.low)
    how = f"chosen with {drawing.bin_rule}, rounded" if drawing.bin_rule else "set"
    return (
        f"Histogram of {total} values, one dataset row each; rows are not necessarily "
        f"independent. Bars count the values in bins of width {width.normalize():f} "
        f"({how}) from {_decimal(first.low).normalize():f}; a value on the edge of two bins is "
        "counted in the higher one."
    )
