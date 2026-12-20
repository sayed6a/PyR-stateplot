"""Graph specifications and drawing data: validation, defaults, honesty about the data."""

from __future__ import annotations

import dataclasses
import json
import random

import numpy as np
import pytest

from pyr_stateplot.domain.graph import (
    AnalysisReference,
    AnnotationKind,
    AnnotationSpec,
    AxisScale,
    AxisSpec,
    Centre,
    ErrorBar,
    GraphSpec,
    GraphStyle,
    GraphType,
    Palette,
    box_stats,
    build_drawing,
    legend_text,
    quantile,
    spread_offsets,
    validate_spec,
)
from tests.unit.test_reporting import CONFIG, WELCH, make_run

LEVELS = ("Control", "Treatment_A", "Treatment_B")
REFERENCE = AnalysisReference("a", 1, "r1")
X = [g for g in LEVELS for _ in range(6)]
Y = [8, 9, 10, 10, 11, 12, 13, 14, 15, 15, 16, 17, 17, 18, 19, 19, 20, 21]
PAIR = AnnotationSpec(AnnotationKind.PAIRWISE_P, REFERENCE, "Control", "Treatment_A")
OVERALL = AnnotationSpec(AnnotationKind.OVERALL_TEST, REFERENCE)

STRIP = GraphSpec(GraphType.STRIP, "d", "v", "g", "o", LEVELS)
MEANS = dataclasses.replace(
    STRIP, graph_type=GraphType.MEAN_CI, analysis=REFERENCE, centre=Centre.MEAN,
    error_bar=ErrorBar.CI,
)  # fmt: skip
BOX = dataclasses.replace(STRIP, graph_type=GraphType.BOX)


def linked_run(config=CONFIG, **kwargs):
    return dataclasses.replace(make_run(config, **kwargs), result_id="r1")


def change(spec, **changes):
    return dataclasses.replace(spec, **changes)


def codes(issues):
    return [i.code for i in issues]


def test_specification_round_trips_through_json():
    spec = change(
        MEANS,
        axes=AxisSpec("diet", "weight (g)", AxisScale.LOG10, 0.1, 30.0),
        style=GraphStyle(90.5, 70.25, 7.5, 3.0, Palette.OKABE_ITO),
        annotations=(OVERALL, PAIR),
        unit_column_id="u",
    )
    stored = json.loads(json.dumps(spec.to_dict()))
    assert GraphSpec.from_dict(stored) == spec
    assert stored["spec_version"] == 1
    assert stored["annotations"][1] == {
        "kind": "pairwise_p", "analysis_id": "a", "revision": 1, "result_id": "r1",
        "group_a": "Control", "group_b": "Treatment_A",
    }  # fmt: skip
    assert "error bars: ci" in stored["aggregation"] and "raw values" in stored["aggregation"]


def test_unknown_specification_version_is_refused():
    with pytest.raises(ValueError, match="version"):
        GraphSpec.from_dict({**STRIP.to_dict(), "spec_version": 2})


@pytest.mark.parametrize(
    ("spec", "code"),
    [
        (change(STRIP, y_column_id="g"), "same_column"),
        (change(STRIP, levels=()), "invalid_levels"),
        (change(STRIP, levels=("A", "A")), "invalid_levels"),
        (change(STRIP, show_points=False), "no_points"),
        (change(STRIP, error_bar=ErrorBar.SD, centre=Centre.MEAN), "error_bar_without_analysis"),
        (change(MEANS, centre=Centre.MEDIAN), "error_bar_without_mean"),
        (change(MEANS, analysis=None), "mean_without_analysis"),
        (change(MEANS, graph_type=GraphType.BOX), "box_with_error_bar"),
        (change(STRIP, axes=AxisSpec(y_min=2, y_max=1)), "invalid_limit"),
        (change(STRIP, axes=AxisSpec(y_min=float("nan"))), "invalid_limit"),
        (change(STRIP, axes=AxisSpec(y_scale=AxisScale.LOG10, y_min=0)), "log_limit"),
        (change(STRIP, style=GraphStyle(width_mm=5)), "invalid_size"),
        (change(STRIP, style=GraphStyle(font_size_pt=90)), "invalid_style"),
        (change(STRIP, annotations=(PAIR,)), "annotation_reference"),
        (
            change(MEANS, annotations=(dataclasses.replace(PAIR, group_b="Other"),)),
            "annotation_group",
        ),
        (change(MEANS, annotations=(PAIR, PAIR)), "duplicate_annotation"),
    ],
)
def test_invalid_specifications(spec, code):
    assert code in codes(validate_spec(spec))


@pytest.mark.parametrize("spec", [STRIP, MEANS, BOX, change(MEANS, annotations=(OVERALL, PAIR))])
def test_valid_specifications(spec):
    assert validate_spec(spec) == []


def test_every_observation_is_drawn_unchanged_and_no_x_value_is_aggregated():
    values = [10, 10, 10, 9, 11, 12] + Y[6:]
    result = build_drawing(STRIP, X, values)
    assert result.issues == ()
    assert [v for g in result.drawing.groups for v in g.values] == values
    control = result.drawing.groups[0]
    assert len(set(zip(control.values, control.offsets, strict=True))) == 6  # ties separated
    assert all(g.centre is None and g.box is None for g in result.drawing.groups)


def test_rows_that_are_not_drawn_are_reported():
    x = [*X, "Control", None, "Other", "Control"]
    y = [*Y, None, 5, 5, float("inf")]
    result = build_drawing(STRIP, x, y)
    assert codes(result.issues) == [
        "rows_without_group", "rows_in_other_groups", "missing_values", "non_finite_values",
    ]  # fmt: skip
    assert all("1 row(s) are not drawn" in i.message for i in result.issues)
    assert result.drawing is not None and result.errors == []


def test_empty_group_and_text_values_stop_drawing():
    assert codes(build_drawing(STRIP, X[:12], Y[:12]).errors) == ["empty_group"]
    result = build_drawing(STRIP, X, ["a"] * 18)
    assert result.drawing is None and "not_numeric" in codes(result.errors)


def test_logarithmic_axis_never_shifts_or_drops_values():
    log = change(STRIP, axes=AxisSpec(y_scale=AxisScale.LOG10))
    assert build_drawing(log, X, Y).drawing is not None
    result = build_drawing(log, X, [0, -1, *Y[2:]])
    assert result.drawing is None
    assert "2 value(s)" in result.errors[0].message


def test_error_bar_below_zero_is_refused_on_a_logarithmic_axis():
    run = linked_run()
    groups = (dataclasses.replace(run.result.group_summaries[0], ci_lower=-1.0),)
    groups += run.result.group_summaries[1:]
    run = dataclasses.replace(run, result=dataclasses.replace(run.result, group_summaries=groups))
    result = build_drawing(change(MEANS, axes=AxisSpec(y_scale=AxisScale.LOG10)), X, Y, run, 1)
    assert result.drawing is None and codes(result.errors) == ["log_non_positive"]


def test_values_outside_the_axis_limits_are_reported():
    result = build_drawing(change(STRIP, axes=AxisSpec(y_min=9, y_max=20)), X, Y)
    assert codes(result.warnings) == ["outside_limits"]
    assert "2 value(s)" in result.warnings[0].message


def test_means_and_intervals_come_from_the_stored_result_not_from_the_data():
    run = linked_run()
    different = [v + 100 for v in Y]  # if the graph recalculated, it would follow these
    drawing = build_drawing(MEANS, X, different, run, 1).drawing
    stored = run.result.group_summaries
    assert [(g.centre, g.lower, g.upper) for g in drawing.groups] == [
        (s.mean, s.ci_lower, s.ci_upper) for s in stored
    ]


def test_error_bar_kinds_are_not_interchangeable():
    run = linked_run()
    ends = {}
    for kind in (ErrorBar.CI, ErrorBar.SD, ErrorBar.SEM):
        g = build_drawing(change(MEANS, error_bar=kind), X, Y, run, 1).drawing.groups[0]
        ends[kind] = g.upper - g.centre
        assert g.centre - g.lower == pytest.approx(ends[kind])
    sd = run.result.group_summaries[0].sd
    assert ends[ErrorBar.SD] == pytest.approx(sd)
    assert ends[ErrorBar.SEM] == pytest.approx(sd / 6**0.5)
    assert ends[ErrorBar.CI] == pytest.approx(1.4841288)


def test_result_without_stored_intervals_asks_for_a_new_run():
    run = linked_run()
    groups = tuple(
        dataclasses.replace(g, ci_lower=None, ci_upper=None, conf_level=None)
        for g in run.result.group_summaries
    )
    run = dataclasses.replace(run, result=dataclasses.replace(run.result, group_summaries=groups))
    result = build_drawing(MEANS, X, Y, run, 1)
    assert result.drawing is None and codes(result.errors) == ["interval_not_stored"]
    assert "Run the analysis again" in result.errors[0].user_action


def test_each_bracket_shows_the_adjusted_p_value_of_its_own_pair():
    run = linked_run()
    p_values = {
        frozenset(("Control", "Treatment_A")): 0.0312,
        frozenset(("Control", "Treatment_B")): 0.47,
        frozenset(("Treatment_A", "Treatment_B")): 0.118,
    }
    comparisons = tuple(
        dataclasses.replace(c, p_adjusted=p_values[frozenset((c.group_a, c.group_b))])
        for c in run.result.comparisons
    )
    run = dataclasses.replace(run, result=dataclasses.replace(run.result, comparisons=comparisons))
    pairs = [  # one pair named the other way round; groups drawn in another order
        ("Treatment_B", "Treatment_A"), ("Control", "Treatment_A"), ("Control", "Treatment_B"),
    ]  # fmt: skip
    spec = change(
        MEANS,
        levels=("Treatment_B", "Control", "Treatment_A"),
        annotations=tuple(
            AnnotationSpec(AnnotationKind.PAIRWISE_P, REFERENCE, a, b) for a, b in pairs
        ),
    )
    drawing = build_drawing(spec, X, Y, run, 1).drawing
    assert [(b.index_a, b.index_b, b.text) for b in drawing.brackets] == [
        (0, 2, "p = 0.12"), (1, 2, "p = 0.031"), (0, 1, "p = 0.47"),
    ]  # fmt: skip


def test_annotations_show_the_linked_contrast():
    drawing = build_drawing(
        change(
            MEANS,
            annotations=(
                OVERALL,
                dataclasses.replace(PAIR, group_a="Treatment_A", group_b="Treatment_B"),
                PAIR,
            ),
        ),
        X,
        Y,
        linked_run(),
        1,
    ).drawing
    assert drawing.heading == "F(2, 15) = 61, p < 0.001"
    assert [(b.index_a, b.index_b, b.text) for b in drawing.brackets] == [
        (1, 2, "p < 0.001"),
        (0, 1, "p < 0.001"),
    ]


def test_stale_result_is_a_warning_and_a_review_note_is_shown():
    result = build_drawing(MEANS, X, Y, linked_run(), 3)
    assert codes(result.warnings) == ["stale_analysis"]
    assert "revision 1" in result.warnings[0].message and "3" in result.warnings[0].message
    assert "not been scientifically reviewed" in result.notes[0]
    assert build_drawing(MEANS, X, Y, linked_run(), 1).warnings == []


@pytest.mark.parametrize(
    ("spec", "run", "code"),
    [
        (MEANS, None, "analysis_missing"),
        (MEANS, linked_run(with_result=False), "analysis_missing"),
        (MEANS, dataclasses.replace(linked_run(), revision=2), "analysis_mismatch"),
        (MEANS, dataclasses.replace(linked_run(), result_id="other"), "analysis_mismatch"),
        (change(MEANS, dataset_version_id="v2"), linked_run(), "dataset_mismatch"),
        (change(MEANS, y_column_id="o2"), linked_run(), "column_mismatch"),
        (change(MEANS, levels=("Control", "New")), linked_run(), "level_mismatch"),
    ],
)
def test_a_graph_never_shows_a_result_that_is_not_its_own(spec, run, code):
    result = build_drawing(spec, X, Y, run, 1)
    assert result.drawing is None and code in codes(result.errors)


def test_box_statistics_match_numpy_for_many_samples():
    rng = random.Random(5)
    for n in (1, 2, 3, 4, 5, 8, 13, 100):
        values = [rng.gauss(0, 1) ** 3 for _ in range(n)]
        for p in (0.25, 0.5, 0.75):
            assert quantile(sorted(values), p) == pytest.approx(np.quantile(values, p), abs=1e-12)
    box = box_stats([1, 2, 3, 4, 5, 6, 7, 8, 9, 100])
    assert (box.median, box.q1, box.q3) == (5.5, 3.25, 7.75)
    assert (box.whisker_low, box.whisker_high, box.outliers) == (1, 9, (100,))


def test_few_values_warn_against_a_box_plot():
    result = build_drawing(change(BOX, levels=("Control",)), ["Control"] * 3, [1, 2, 3])
    assert codes(result.warnings) == ["few_points"] and result.drawing is not None


def test_offsets_are_deterministic_bounded_and_centred():
    values = [1.0] * 50 + [2.0, 3.0]
    first = spread_offsets(values, 1.0, 3.0)
    assert first == spread_offsets(values, 1.0, 3.0)
    assert max(first) <= 0.2801 and min(first) >= -0.2801
    assert sum(first) == pytest.approx(0) and first[-1] == 0
    assert spread_offsets([5.0], 5.0, 5.0) == (0.0,)


def test_legend_states_points_n_error_bars_and_method():
    spec = change(MEANS, annotations=(OVERALL, PAIR))
    run = linked_run(WELCH)
    drawing = build_drawing(spec, X, Y, run, 1).drawing
    text = legend_text(spec, drawing, run, "plant")
    assert "one plant each (Control n = 6, Treatment_A n = 6, Treatment_B n = 6)" in text
    assert "95% confidence interval of each mean" in text
    assert "Games–Howell, adjusted for all 3 pairwise comparisons" in text
    assert "significant" not in text
    sd = change(spec, error_bar=ErrorBar.SD)
    assert "standard deviation" in legend_text(sd, drawing, run, "plant")


def test_legend_does_not_claim_independence_without_a_design():
    drawing = build_drawing(STRIP, X, Y).drawing
    assert "not necessarily independent" in legend_text(STRIP, drawing, None, None)
