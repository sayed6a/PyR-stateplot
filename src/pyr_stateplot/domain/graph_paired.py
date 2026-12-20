"""Graph of paired values: the two values of each pair, joined (ADR-025).

Means of the two conditions with their own error bars would show the spread between units,
which a paired analysis removes (weissgerber-2015). This graph shows the pairs themselves.
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Sequence

from pyr_stateplot.domain.analysis import AnalysisRun
from pyr_stateplot.domain.comparisons import ComparisonConfiguration
from pyr_stateplot.domain.graph_model import (
    AnnotationKind,
    AxisScale,
    DrawingResult,
    GraphDrawing,
    GraphSpec,
    GroupDrawing,
)
from pyr_stateplot.domain.graph_sources import overall_test_text, result_sentences
from pyr_stateplot.domain.graphics import GraphicIssue, graphic_error, graphic_warning
from pyr_stateplot.domain.project import Severity

_NAMED = 3


def _examples(names: Sequence[str]) -> str:
    more = f" and {len(names) - _NAMED} more" if len(names) > _NAMED else ""
    return ", ".join(names[:_NAMED]) + more


def _pairs(
    spec: GraphSpec,
    conditions: Sequence[object],
    values: Sequence[object],
    pair_ids: Sequence[object],
) -> tuple[list[tuple[float, float]], list[GraphicIssue]]:
    """Complete pairs in order of appearance; everything else is reported."""
    found: dict[str, dict[str, float]] = {}
    count: Counter[str] = Counter()
    repeated: list[str] = []
    for condition, value, pair in zip(conditions, values, pair_ids, strict=True):
        if pair is None or pair == "" or condition is None or condition == "":
            count["unplaced"] += 1
            continue
        level, name = str(condition), str(pair)
        if level not in spec.levels:
            count["other"] += 1
            continue
        cells = found.setdefault(name, {})
        if value is None:
            continue
        if isinstance(value, bool) or not isinstance(value, int | float):
            count["text"] += 1
        elif not math.isfinite(value):
            count["not_finite"] += 1
        elif level in cells:
            repeated.append(f"{name} ({level})")
        else:
            cells[level] = float(value)
    issues = []
    if count["text"]:
        issues.append(graphic_error("not_numeric", "The value column does not hold numbers"))
    if repeated:
        issues.append(
            graphic_error(
                "repeated_position",
                f"A pair needs one value under each condition; several were found for "
                f"{_examples(list(dict.fromkeys(repeated)))}",
                "Values are never averaged to draw a graph.",
            )
        )
    for key, code, why in (
        ("unplaced", "rows_without_group", "have no pair or no condition"),
        ("other", "rows_in_other_groups", "belong to conditions that are not drawn"),
        ("not_finite", "non_finite_values", "hold a value that is not finite"),
    ):
        if count[key]:
            issues.append(graphic_warning(code, f"{count[key]} row(s) are not drawn: they {why}"))
    first, second = spec.levels
    incomplete = [name for name, cells in found.items() if len(cells) < 2]
    if incomplete:
        issues.append(
            graphic_warning(
                "incomplete_pairs",
                f"{len(incomplete)} pair(s) are not drawn because a value is missing: "
                f"{_examples(incomplete)}",
            )
        )
    pairs = [(cells[first], cells[second]) for cells in found.values() if len(cells) == 2]
    if not pairs and not count["text"]:
        issues.append(graphic_error("empty_group", "There are no complete pairs to draw"))
    return pairs, issues


def build_paired_drawing(
    spec: GraphSpec,
    conditions: Sequence[object],
    values: Sequence[object],
    pair_ids: Sequence[object],
    run: AnalysisRun | None,
    issues: list[GraphicIssue],
    notes: list[str],
) -> DrawingResult:
    """Drawing data for a valid specification whose source was checked."""
    pairs, problems = _pairs(spec, conditions, values, pair_ids)
    issues = issues + problems
    result = None if run is None else run.result
    if result is not None and getattr(result, "pairs", None) != len(pairs):
        issues.append(
            graphic_error(
                "units_mismatch",
                f"The dataset has {len(pairs)} complete pairs; the linked result used "
                f"{getattr(result, 'pairs', None)}",
            )
        )
    every = [v for pair in pairs for v in pair]
    unusable = sum(v <= 0 for v in every)
    if spec.axes.y_scale is AxisScale.LOG10 and unusable:
        issues.append(
            graphic_error(
                "log_non_positive",
                f"{unusable} value(s) are zero or negative and have no place on a logarithmic axis",
                "Use a linear axis. Values are never shifted or left out to fit.",
            )
        )
    low, high = spec.axes.y_min, spec.axes.y_max
    hidden = sum((low is not None and v < low) or (high is not None and v > high) for v in every)
    if hidden:
        issues.append(
            graphic_warning(
                "outside_limits",
                f"{hidden} value(s) lie outside the axis limits",
                "Widen the limits or leave them empty.",
            )
        )
    if any(i.severity is Severity.ERROR for i in issues):
        return DrawingResult(None, tuple(issues), tuple(notes))
    same = sum(n for n in Counter(pairs).values() if n > 1)
    if same:
        notes = [*notes, f"{same} pairs share both values with another pair and look like one line"]
    annotated = any(a.kind is AnnotationKind.OVERALL_TEST for a in spec.annotations)
    groups = tuple(
        GroupDrawing(
            level=level,
            values=tuple(pair[i] for pair in pairs),
            offsets=(0.0,) * len(pairs),  # the lines must meet their points
            position=float(i),
        )
        for i, level in enumerate(spec.levels)
    )
    drawing = GraphDrawing(
        graph_type=spec.graph_type,
        groups=groups,
        show_points=True,
        axes=spec.axes,
        style=spec.style,
        heading=overall_test_text(run) if annotated and run is not None else None,
        ticks=spec.levels,
        pairs=tuple(pairs),
    )
    return DrawingResult(drawing, tuple(issues), tuple(notes))


def paired_legend_text(
    spec: GraphSpec, drawing: GraphDrawing, run: AnalysisRun | None, unit_type: str | None
) -> str:
    """A draft figure legend: what a line is, n pairs, and the paired result."""
    first, second = spec.levels
    n = len(drawing.pairs)
    config = None if run is None else run.configuration
    if isinstance(config, ComparisonConfiguration) and config.pair_column_id is None and unit_type:
        what = f"one {unit_type} each, measured under both conditions"
    elif isinstance(config, ComparisonConfiguration) and unit_type:
        what = f"one matched pair each (one {unit_type} under each condition)"
    else:
        what = "one pair each"
    sentences = [f"Lines: {what}, {first} and {second} (n = {n} pairs)"]
    sentences += result_sentences(spec, run)
    if spec.axes.y_scale is AxisScale.LOG10:
        sentences.append("The vertical axis is logarithmic; the data are not transformed")
    return ". ".join(sentences) + "."
