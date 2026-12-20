"""Bars, two factors, paired values and rank tests as graphs (M6 slice 2, ADR-025)."""

from __future__ import annotations

import dataclasses
import json

import pytest
from matplotlib.colors import to_hex

from pyr_stateplot.application.ports import RenderItem
from pyr_stateplot.domain.analysis import AnalysisMethod
from pyr_stateplot.domain.graph import (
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
    build_drawing,
    legend_text,
    linked_types,
    validate_spec,
)
from pyr_stateplot.infrastructure.rendering.group_marks import HATCHES
from pyr_stateplot.infrastructure.rendering.matplotlib_renderer import (
    MatplotlibRenderer,
    matplotlib_settings,
)
from pyr_stateplot.infrastructure.rendering.palettes import GREYS, OKABE_ITO
from pyr_stateplot.infrastructure.statistics.comparison_schemas import (
    comparison_response_from_json,
)
from pyr_stateplot.infrastructure.statistics.two_way_schemas import two_way_response_from_json
from tests.unit import test_comparisons_domain as pairs_of
from tests.unit import test_kruskal_domain as ranks
from tests.unit import test_two_way_domain as two
from tests.unit.test_graph_domain import MEANS, PAIR, REFERENCE, X, Y, linked_run
from tests.unit.test_renderer import lines

OVERALL = AnnotationSpec(AnnotationKind.OVERALL_TEST, REFERENCE)
BARS = dataclasses.replace(MEANS, graph_type=GraphType.BAR)
TWO = GraphSpec(
    GraphType.MEAN_CI, "d", "v", "ca", "co", two.A, analysis=REFERENCE, centre=Centre.MEAN,
    error_bar=ErrorBar.CI, series_column_id="cb", series_levels=two.B, annotations=(OVERALL,),
)  # fmt: skip
PAIRS = GraphSpec(
    GraphType.PAIRED, "d", "v", "cg", "co", pairs_of.LEVELS, analysis=REFERENCE,
    series_column_id="cu", annotations=(OVERALL,),
)  # fmt: skip
KW = GraphSpec(
    GraphType.BOX, "d", "v", "g", "o", ranks.LEVELS, analysis=REFERENCE,
    annotations=(OVERALL, dataclasses.replace(PAIR, group_a="ctrl", group_b="high")),
)  # fmt: skip
BEFORE, AFTER = (4.0, 6.0, 5.0), (7.0, 5.5, 9.0)


def change(spec, **changes):
    return dataclasses.replace(spec, **changes)


def codes(issues):
    return [i.code for i in issues]


def two_way_run():
    _units, a, b, y = two.rows()
    raw = two.response()
    for i, cell in enumerate(raw["cell_summaries"], start=1):  # every cell differs
        cell.update(mean=10.0 * i, ci_lower=9.0 * i, ci_upper=12.0 * i)
    result = two_way_response_from_json(raw).to_result()
    return change(two.run_for(result, two.config()), result_id="r1"), (a, y, b)


def two_way(spec=TWO, **changes):
    run, (a, y, b) = two_way_run()
    spec = change(spec, **changes)
    x, series = (a, b) if spec.x_column_id == "ca" else (b, a)
    return build_drawing(spec, x, y, run, 1, series), run


def paired_run(method="paired_t"):
    cfg = pairs_of.config(AnalysisMethod(method))
    raw = pairs_of.response(method, paired=True)
    if method == "wilcoxon_signed_rank":  # as two_group.R names it
        raw["estimate"]["name"] = "pseudomedian"
    result = comparison_response_from_json(raw).to_result()
    return change(pairs_of.run_for(result, cfg), result_id="r1")


# conditions and pairs deliberately out of order in the table
P_X = ("after", "before", "before", "after", "after", "before")
P_U = ("m1", "m1", "m2", "m3", "m2", "m3")
P_Y = (7.0, 4.0, 6.0, 9.0, 5.5, 5.0)


def paired(spec=PAIRS, x=P_X, y=P_Y, u=P_U, run=None, **changes):
    return build_drawing(change(spec, **changes), x, y, run or paired_run(), 1, u)


def axes_of(drawing, w=85.0, h=75.0):
    renderer = MatplotlibRenderer()
    with matplotlib_settings():
        figure = renderer._page([RenderItem(0, 0, w, h, drawing=drawing)], w, h, 150)
    return figure.axes[0]


# ----------------------------------------------------------------- specification
@pytest.mark.parametrize("spec", [BARS, TWO, change(TWO, graph_type=GraphType.BAR), PAIRS, KW])
def test_specifications_are_valid_and_round_trip(spec):
    assert validate_spec(spec) == []
    stored = json.loads(json.dumps(spec.to_dict()))
    assert GraphSpec.from_dict(stored) == spec
    assert stored["spec_version"] == (1 if spec is KW else 2)
    if spec is KW:  # the format of the first three types has not changed
        assert "series_levels" not in stored and "series_column_id" not in stored["mapping"]
    assert ("pair joined" in stored["aggregation"]) == (spec is PAIRS)


@pytest.mark.parametrize(
    ("spec", "code"),
    [
        (change(BARS, axes=AxisSpec(y_scale=AxisScale.LOG10)), "bar_log"),
        (change(BARS, axes=AxisSpec(y_min=1.0)), "bar_baseline"),
        (change(BARS, axes=AxisSpec(y_max=-1.0)), "bar_baseline"),
        (change(BARS, analysis=None), "mean_without_analysis"),
        (change(BARS, centre=Centre.NONE, error_bar=ErrorBar.NONE), "mean_not_shown"),
        (change(TWO, series_column_id=None), "invalid_levels"),
        (change(TWO, series_levels=()), "invalid_levels"),
        (change(TWO, series_levels=("dark", "dark")), "invalid_levels"),
        (change(TWO, series_levels=tuple("abcde")), "too_many_series"),
        (change(TWO, series_column_id="ca"), "same_column"),
        (change(TWO, graph_type=GraphType.BOX, centre=Centre.NONE, error_bar=ErrorBar.NONE),
         "not_for_groups"),
        (change(TWO, annotations=(change(PAIR, group_a="ctrl", group_b="drug"),)),
         "annotation_group"),
        (change(PAIRS, levels=("before",)), "invalid_levels"),
        (change(PAIRS, levels=("a", "b", "c")), "invalid_levels"),
        (change(PAIRS, series_column_id=None), "missing_mapping"),
        (change(PAIRS, series_column_id="co"), "same_column"),
        (change(PAIRS, centre=Centre.MEAN), "summary_not_available"),
        (change(PAIRS, show_points=False), "no_points"),
        (change(PAIRS, annotations=(change(PAIR, group_a="before", group_b="after"),)),
         "annotation_group"),
    ],
)  # fmt: skip
def test_invalid_specifications(spec, code):
    assert code in codes(validate_spec(spec))


@pytest.mark.parametrize("limits", [(0.0, None), (None, 0.0), (-1.0, 30.0)])
def test_bar_limits_that_include_zero_are_allowed(limits):
    assert validate_spec(change(BARS, axes=AxisSpec(y_min=limits[0], y_max=limits[1]))) == []


def test_too_many_levels_advise_a_swap_only_when_it_would_help():
    many = change(TWO, series_levels=tuple("abcde"))
    assert "Swap" in validate_spec(many)[0].user_action
    both = change(many, levels=tuple("vwxyz"))
    assert "cell means" in validate_spec(both)[0].user_action


def test_each_analysis_offers_only_graphs_of_what_it_compared():
    strip, box, means, bar = GraphType.STRIP, GraphType.BOX, GraphType.MEAN_CI, GraphType.BAR
    assert linked_types(linked_run().configuration) == (strip, box, means, bar)
    assert linked_types(pairs_of.config()) == (strip, box, means, bar)
    assert linked_types(paired_run().configuration) == (GraphType.PAIRED,)
    assert linked_types(two.config()) == (means, bar)
    assert linked_types(ranks.CONFIG) == (strip, box)


# -------------------------------------------------------------------------- bars
def test_bars_show_stored_means_from_zero_with_every_value():
    run = linked_run()
    result = build_drawing(change(BARS, annotations=(OVERALL, PAIR)), X, Y, run, 1)
    drawing = result.drawing
    stored = run.result.group_summaries
    assert [(g.centre, g.lower, g.upper) for g in drawing.groups] == [
        (s.mean, s.ci_lower, s.ci_upper) for s in stored
    ]
    axes = axes_of(drawing)
    assert [(p.get_y(), p.get_height(), p.get_x() + p.get_width() / 2) for p in axes.patches] == [
        (0, s.mean, pytest.approx(i)) for i, s in enumerate(stored)
    ]
    assert axes.get_ylim()[0] == 0
    assert [len(line.get_ydata()) for line in lines(axes, "observations")] == [6, 6, 6]
    assert not lines(axes, "centre") and not lines(axes, "zero")
    assert "Bars from zero: mean" in legend_text(BARS, drawing, run, "animal")


def test_hidden_values_are_noted_and_a_visible_zero_line_is_drawn():
    result = build_drawing(
        change(BARS, show_points=False, axes=AxisSpec(y_min=-5)), X, Y, linked_run(), 1
    )
    assert any("Individual values are not shown" in n for n in result.notes)
    axes = axes_of(result.drawing)
    assert len(lines(axes, "zero")) == 1 and not lines(axes, "observations")


def test_values_that_are_not_the_analysed_ones_are_refused():
    for spec in (BARS, MEANS, change(MEANS, graph_type=GraphType.BOX, centre=Centre.NONE,
                                     error_bar=ErrorBar.NONE)):  # fmt: skip
        result = build_drawing(spec, X[:-1], Y[:-1], linked_run(), 1)
        assert "units_mismatch" in codes(result.errors)
        assert "Treatment_B: 5 drawn, 6 analysed" in result.errors[0].message


def test_means_of_a_rank_test_are_marked_as_not_tested():
    cfg = pairs_of.config(AnalysisMethod.MANN_WHITNEY)
    raw = pairs_of.response("mann_whitney")
    x, y = ("before",) * 3 + ("after",) * 3, (*BEFORE, *AFTER)
    run = change(
        pairs_of.run_for(comparison_response_from_json(raw).to_result(), cfg), result_id="r1"
    )
    spec = change(BARS, x_column_id="cg", y_column_id="co", levels=pairs_of.LEVELS)
    noted = "compares ranks, not the means"
    result = build_drawing(spec, x, y, run, 1)
    assert result.drawing and any(noted in n for n in result.notes)
    strip = change(spec, graph_type=GraphType.STRIP, centre=Centre.NONE, error_bar=ErrorBar.NONE)
    result = build_drawing(strip, x, y, run, 1)
    assert result.drawing and not any(noted in n for n in result.notes)


# ------------------------------------------------------------------- two factors
def test_two_factors_stand_side_by_side_with_the_stored_cell_means():
    result, run = two_way()
    drawing = result.drawing
    assert drawing is not None, result.issues
    assert drawing.ticks == two.A and drawing.series_names == two.B
    assert [g.level for g in drawing.groups] == list(two.config().levels)
    assert [g.position for g in drawing.groups] == pytest.approx([-0.2, 0.2, 0.8, 1.2])
    assert [g.values for g in drawing.groups] == [(0.0, 1.0), (2.0, 3.0, 4.0), (5.0, 6.0),
                                                  (7.0, 8.0)]  # fmt: skip
    stored = {c.group: c for c in run.result.cell_summaries}
    for g in drawing.groups:
        assert (g.centre, g.lower, g.upper) == (
            stored[g.level].mean, stored[g.level].ci_lower, stored[g.level].ci_upper,
        )  # fmt: skip
    assert [line.split(":")[0] for line in drawing.heading.split("\n")] == [
        "drug", "light", "drug × light",
    ]  # fmt: skip
    text = legend_text(TWO, drawing, run, "plant")
    assert "names the levels of light (dark, light)" in text
    assert "show the interaction, not a trend" in text and "Two-way ANOVA (Type II" in text


def test_swapped_factors_keep_every_cell_with_its_own_numbers():
    straight, run = two_way()
    swapped, _ = two_way(x_column_id="cb", levels=two.B, series_column_id="ca",
                         series_levels=two.A)  # fmt: skip
    assert swapped.drawing.ticks == two.B and swapped.drawing.series_label == "drug"
    cells = {g.level: (g.values, g.centre, g.lower) for g in straight.drawing.groups}
    assert {g.level: (g.values, g.centre, g.lower) for g in swapped.drawing.groups} == cells
    assert [g.level for g in swapped.drawing.groups] == [
        "ctrl × dark", "drug × dark", "ctrl × light", "drug × light",
    ]  # fmt: skip
    spec = change(TWO, x_column_id="cb", levels=two.B, series_column_id="ca", series_levels=two.A)
    assert "names the levels of drug (ctrl, drug)" in legend_text(
        spec, swapped.drawing, run, "plant"
    )


def test_one_factor_of_a_two_way_result_is_refused():
    run, (a, y, _b) = two_way_run()
    one = change(TWO, series_column_id=None, series_levels=())
    assert "column_mismatch" in codes(build_drawing(one, a, y, run, 1).errors)
    result, _ = two_way(series_levels=("dark", "night"))
    assert "level_mismatch" in codes(result.errors)


def test_a_row_without_its_second_factor_is_reported():
    run, (a, y, b) = two_way_run()
    result = build_drawing(TWO, [*a, "ctrl"], [*y, 99.0], run, 1, [*b, None])
    assert codes(result.warnings) == ["rows_without_group"]
    assert all(99.0 not in g.values for g in result.drawing.groups)


@pytest.mark.parametrize("palette", [Palette.SINGLE, Palette.OKABE_ITO])
def test_second_factor_is_told_apart_without_colour(palette):
    style = GraphStyle(palette=palette)
    means = axes_of(two_way(style=style)[0].drawing)
    joined = lines(means, "means-joined")
    assert len(joined) == 2
    centres = lines(means, "centre")
    assert [c.get_marker() for c in centres] == ["o", "s", "o", "s"]
    drawing = two_way(style=style)[0].drawing
    by_series = [[g.centre for g in drawing.groups if g.series == s] for s in (0, 1)]
    assert [list(line.get_ydata()) for line in joined] == by_series
    assert [list(line.get_xdata()) for line in joined] == [
        [centres[0].get_xdata()[0], centres[2].get_xdata()[0]],
        [centres[1].get_xdata()[0], centres[3].get_xdata()[0]],
    ]
    key = [t.get_text() for t in means.get_legend().get_texts()]
    assert key == list(two.B) and means.get_legend().get_title().get_text() == "light"

    bars = axes_of(two_way(graph_type=GraphType.BAR, style=style)[0].drawing)
    single = palette is Palette.SINGLE
    assert [p.get_hatch() or "" for p in bars.patches] == (
        [HATCHES[0], HATCHES[1]] * 2 if single else [""] * 4
    )
    edges = [to_hex(p.get_edgecolor()).upper() for p in bars.patches]
    assert edges == [OKABE_ITO[0], OKABE_ITO[0 if single else 1]] * 2
    for left, right in zip(bars.patches[:-1], bars.patches[1:], strict=True):
        assert left.get_x() + left.get_width() < right.get_x()
    handles = bars.get_legend().get_patches()
    assert [h.get_hatch() for h in handles] == [p.get_hatch() for p in bars.patches[:2]]


@pytest.mark.parametrize(
    ("style", "colours", "patterned"),
    [
        (GraphStyle(palette=Palette.GREYS), GREYS[:2], True),
        (GraphStyle(palette=Palette.OWN, colours=("#112233", "#AA0000")),
         ("#112233", "#AA0000"), False),
    ],
)  # fmt: skip
def test_second_factor_in_greys_and_own_colours(style, colours, patterned):
    means = axes_of(two_way(style=style)[0].drawing)
    joined = lines(means, "means-joined")
    assert [to_hex(line.get_color()) for line in joined] == [c.lower() for c in colours]
    assert [line.get_linestyle() for line in joined] == (["-", "--"] if patterned else ["-", "-"])
    assert [c.get_marker() for c in lines(means, "centre")] == ["o", "s", "o", "s"]
    bars = axes_of(two_way(graph_type=GraphType.BAR, style=style)[0].drawing)
    assert [to_hex(p.get_edgecolor()) for p in bars.patches] == [c.lower() for c in colours] * 2
    assert [p.get_hatch() or "" for p in bars.patches] == (
        [HATCHES[0], HATCHES[1]] * 2 if patterned else [""] * 4
    )


def test_long_headings_are_wrapped_not_cut():
    result, _ = two_way()
    long = " ".join(["a rather long factor name"] * 5) + ": F(1, 5) = 2, p = 0.2"
    axes = axes_of(change(result.drawing, heading=long))
    [heading] = [t for t in axes.texts if t.get_gid() == "heading"]
    assert "\n" in heading.get_text() and heading.get_text().replace("\n", " ") == long


# ----------------------------------------------------------------- paired values
def test_each_pair_is_one_line_in_the_order_of_the_analysis():
    run = paired_run()
    result = paired(run=run)
    drawing = result.drawing
    assert drawing is not None, result.issues
    assert drawing.pairs == ((4.0, 7.0), (6.0, 5.5), (5.0, 9.0)) and result.issues == ()
    axes = axes_of(drawing)
    assert [tuple(line.get_ydata()) for line in lines(axes, "pair")] == list(drawing.pairs)
    points = lines(axes, "observations")
    assert [list(p.get_xdata()) for p in points] == [[0, 0, 0], [1, 1, 1]]  # lines meet points
    estimate = run.result.estimate
    low, high = estimate.ci_lower, estimate.ci_upper
    assert low < high and f"% CI {low:g} to {high:g}\n" in drawing.heading
    assert drawing.heading.startswith(f"Mean difference {estimate.value:g}, ")
    assert f"{100 * estimate.conf_level:g}% CI" in drawing.heading and "3 pairs" in drawing.heading
    text = legend_text(PAIRS, drawing, run, "mouse")
    assert "one mouse each, measured under both conditions" in text and "n = 3 pairs" in text
    assert "differences are after − before" in text
    matched = change(run, configuration=change(run.configuration, pair_column_id="p"))
    assert "one matched pair each" in legend_text(PAIRS, drawing, matched, "mouse")
    assert "pseudomedian" in paired(run=paired_run("wilcoxon_signed_rank")).drawing.heading.lower()


def test_paired_values_are_never_averaged_or_dropped_silently():
    repeated = paired(x=(*P_X, "after"), y=(*P_Y, 3.0), u=(*P_U, "m1"))
    assert codes(repeated.errors) == ["repeated_position"]
    assert "never averaged" in repeated.errors[0].user_action
    incomplete = paired(x=(*P_X, "after"), y=(*P_Y, 3.0), u=(*P_U, "m4"))
    assert codes(incomplete.issues) == ["incomplete_pairs"] and incomplete.drawing is not None
    assert "m4" in incomplete.issues[0].message
    missing = paired(y=(None, *P_Y[1:]))
    assert codes(missing.errors) == ["units_mismatch"]  # the result used three pairs
    assert "2 complete pairs; the linked result used 3" in missing.errors[0].message
    unplaced = paired(x=(*P_X, "after", "later"), y=(*P_Y, 3.0, 4.0), u=(*P_U, None, "m1"))
    assert codes(unplaced.warnings) == ["rows_without_group", "rows_in_other_groups"]


def test_paired_direction_and_axis_rules():
    reverse = paired(levels=("after", "before"))
    assert "level_mismatch" in codes(reverse.errors)
    zero = paired(y=(0.0, *P_Y[1:]), axes=AxisSpec(y_scale=AxisScale.LOG10))
    assert codes(zero.errors) == ["log_non_positive"]
    assert codes(paired(axes=AxisSpec(y_max=8.0)).warnings) == ["outside_limits"]
    text = paired(y=("x", *P_Y[1:]))
    assert "not_numeric" in codes(text.errors)
    same = build_drawing(
        change(PAIRS, analysis=None, annotations=()),
        ("before", "after") * 2, (1.0, 2.0) * 2, None, None, ("a", "a", "b", "b"),
    )  # fmt: skip
    assert same.drawing.heading is None and "2 pairs share both values" in same.notes[0]
    none = build_drawing(
        change(PAIRS, analysis=None, annotations=()), ("before",), (1.0,), None, None, ("a",)
    )
    assert "empty_group" in codes(none.errors)


def test_a_paired_result_is_refused_as_separate_groups():
    spec = change(MEANS, x_column_id="cg", y_column_id="co", levels=pairs_of.LEVELS)
    result = build_drawing(spec, P_X, P_Y, paired_run(), 1)
    assert "type_mismatch" in codes(result.errors)


# -------------------------------------------------------------------- rank tests
def test_a_rank_test_is_shown_with_boxes_and_its_adjusted_p_values():
    run = change(ranks.make_run(), result_id="r1")
    x = [lv for lv in ranks.LEVELS for _ in range(ranks.SIZES[lv])]
    y = [float(i) for i in range(len(x))]
    result = build_drawing(KW, x, y, run, 1)
    assert result.drawing is not None, result.issues
    assert result.drawing.heading.startswith("H(2) = ")
    [bracket] = result.drawing.brackets
    assert (bracket.index_a, bracket.index_b) == (0, 2)
    text = legend_text(KW, result.drawing, run, "plant")
    assert "Kruskal–Wallis test" in text and "Dunn's test, Holm-adjusted for all 3" in text
    means = change(KW, graph_type=GraphType.BAR, centre=Centre.MEAN, error_bar=ErrorBar.CI)
    refused = build_drawing(means, x, y, run, 1)
    assert codes(refused.errors) == ["type_mismatch"]
    assert "does not compare means" in refused.errors[0].message
