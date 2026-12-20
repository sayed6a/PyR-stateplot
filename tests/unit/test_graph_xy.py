"""Scatter and line graphs (M6 slice 1, ADR-025): every complete row is one point, nothing is
averaged, and lines, bands and annotations are the stored result's own numbers."""

from __future__ import annotations

import dataclasses
import json
import math

import pytest

from pyr_stateplot.application.ports import RenderItem
from pyr_stateplot.domain.graph import (
    AnalysisReference,
    AnnotationKind,
    AnnotationSpec,
    AxisScale,
    AxisSpec,
    Centre,
    ErrorBar,
    FitDisplay,
    GraphSpec,
    GraphStyle,
    GraphType,
    Palette,
    build_drawing,
    legend_text,
    validate_spec,
)
from pyr_stateplot.domain.linear_regression import FittedLine
from pyr_stateplot.infrastructure.rendering.matplotlib_renderer import (
    MatplotlibRenderer,
    matplotlib_settings,
)
from pyr_stateplot.infrastructure.rendering.palettes import OKABE_ITO
from tests.unit.test_variables_domain import SPEARMAN, corr, correlation_run, regr, regression_run

REF = AnalysisReference("a", 1, "r1")
RESULT = AnnotationSpec(AnnotationKind.OVERALL_TEST, REF)
N = 12  # units in the canned results
X = [float(i + 1) for i in range(N)]
Y = [3.0, 5.0, 4.0, 8.0, 9.0, 7.0, 12.0, 11.0, 15.0, 14.0, 18.0, 17.0]
SCATTER = GraphSpec(GraphType.SCATTER, "d0", "d", "c1", "cy", ())
LINE = dataclasses.replace(SCATTER, graph_type=GraphType.LINE)
FITTED = dataclasses.replace(SCATTER, analysis=REF, fit=FitDisplay.LINE_CI, annotations=(RESULT,))
CORRELATED = dataclasses.replace(SCATTER, x_column_id="cx", analysis=REF, annotations=(RESULT,))
STYLE = GraphStyle(palette=Palette.OKABE_ITO)


def change(spec, **changes):
    return dataclasses.replace(spec, **changes)


def codes(issues):
    return [i.code for i in issues]


def linked(run):
    run = run() if callable(run) else run
    return dataclasses.replace(run, analysis_id="a", revision=1, result_id="r1")


def regression(**changes):
    run = linked(regression_run(regr(predictors=(("c1", "dose"),))))
    return dataclasses.replace(run, result=dataclasses.replace(run.result, **changes))


def correlation(**changes):
    return linked(correlation_run(corr(**changes), n=N))


# ---------------------------------------------------------------- specification
def test_specification_round_trips_and_group_graphs_keep_their_format():
    spec = change(
        FITTED, series_column_id="s", levels=("a", "b"), style=STYLE,
        axes=AxisSpec("dose", "yield", AxisScale.LOG10, 1.0, 9.0, AxisScale.LOG10, 0.5, None),
    )  # fmt: skip
    stored = json.loads(json.dumps(spec.to_dict()))
    assert GraphSpec.from_dict(stored) == spec and stored["spec_version"] == 2
    assert "joined" not in stored["aggregation"] and "confidence band" in stored["aggregation"]
    with pytest.raises(ValueError, match="version"):
        GraphSpec.from_dict({**stored, "spec_version": 1})
    group = GraphSpec(GraphType.STRIP, "d0", "d", "g", "cy", ("A",)).to_dict()
    assert group["spec_version"] == 1
    assert set(group["axes"]) == {"x_label", "y_label", "y_scale", "y_min", "y_max"}
    assert set(group["display"]) == {"show_points", "centre", "error_bar"}
    assert "series_column_id" not in group["mapping"]


@pytest.mark.parametrize(
    ("spec", "code"),
    [
        (change(SCATTER, y_column_id="c1"), "same_column"),
        (change(SCATTER, series_column_id="cy", levels=("a",)), "same_column"),
        (change(SCATTER, levels=("a",)), "invalid_levels"),
        (change(SCATTER, series_column_id="s"), "invalid_levels"),
        (change(SCATTER, show_points=False), "no_points"),
        (change(SCATTER, centre=Centre.MEAN), "summary_not_available"),
        (change(SCATTER, error_bar=ErrorBar.SD), "summary_not_available"),
        (change(SCATTER, fit=FitDisplay.LINE), "fit_without_analysis"),
        (change(LINE, analysis=REF), "line_with_analysis"),
        (change(SCATTER, axes=AxisSpec(x_min=3, x_max=3)), "invalid_limit"),
        (change(SCATTER, axes=AxisSpec(x_max=float("inf"))), "invalid_limit"),
        (change(SCATTER, axes=AxisSpec(x_scale=AxisScale.LOG10, x_min=0)), "log_limit"),
        (change(SCATTER, annotations=(RESULT,)), "annotation_reference"),
        (
            change(FITTED, annotations=(AnnotationSpec(AnnotationKind.PAIRWISE_P, REF, "A", "B"),)),
            "annotation_group",
        ),
        (GraphSpec(GraphType.STRIP, "d0", "d", "g", "cy", ("A",), series_column_id="s"),
         "not_for_groups"),
        (GraphSpec(GraphType.BOX, "d0", "d", "g", "cy", ("A",), axes=AxisSpec(x_min=1)),
         "not_for_groups"),
    ],
)  # fmt: skip
def test_invalid_specifications(spec, code):
    assert code in codes(validate_spec(spec))


@pytest.mark.parametrize(
    "spec", [SCATTER, LINE, FITTED, CORRELATED, change(LINE, show_points=False)]
)
def test_valid_specifications(spec):
    assert validate_spec(spec) == []


# --------------------------------------------------------------------- the data
def test_every_complete_row_is_one_unchanged_point_in_dataset_order():
    x = [5, 1.0, 5, 2, 5]
    result = build_drawing(SCATTER, x, [1, 2, 3, 2, 1])
    [series] = result.drawing.series
    assert (series.level, series.x, series.y) == (None, (5, 1, 5, 2, 5), (1, 2, 3, 2, 1))
    assert result.issues == () and result.drawing.groups == () and result.drawing.fit is None
    assert result.notes == ("2 points share their exact position with another point",)


def test_rows_that_are_not_drawn_are_counted_by_reason():
    x = [1, None, 3, 4, math.inf, 6, 7]
    y = [1, 2, None, 4, 5, 6, 7]
    series = ["a", "a", "a", "", "a", "other", "a"]
    spec = change(SCATTER, series_column_id="s", levels=("a",))
    result = build_drawing(spec, x, y, series_values=series)
    assert {i.code: i.message.split()[0] for i in result.issues} == {
        "rows_without_group": "1", "rows_in_other_groups": "1", "missing_values": "2",
        "non_finite_values": "1",
    }  # fmt: skip
    assert result.drawing.series[0].x == (1, 7)


@pytest.mark.parametrize(
    ("spec", "x", "y", "series", "code"),
    [
        (SCATTER, ["a", 2], [1, 2], None, "not_numeric"),
        (SCATTER, [1, 2], [True, False], None, "not_numeric"),
        (SCATTER, [None], [1], None, "empty_group"),
        (change(SCATTER, series_column_id="s", levels=("a", "b")), [1, 2], [1, None], ["a", "b"],
         "empty_group"),
    ],
)  # fmt: skip
def test_data_that_cannot_be_drawn(spec, x, y, series, code):
    result = build_drawing(spec, x, y, series_values=series)
    assert result.drawing is None and code in codes(result.errors)


def test_a_line_is_joined_in_order_of_x_within_its_own_series():
    spec = change(LINE, series_column_id="s", levels=("a", "b"))
    result = build_drawing(
        spec, [3, 1, 2, 1, 2], [30, 10, 20, 5, 6], series_values=["a", "a", "a", "b", "b"]
    )
    a, b = result.drawing.series
    assert (a.x, a.y, a.runs) == ((1, 2, 3), (10, 20, 30), ((0, 3),))
    assert (b.x, b.y, b.runs) == ((1, 2), (5, 6), ((0, 2),))


def test_a_missing_value_leaves_a_gap_instead_of_a_bridge():
    spec = change(LINE, series_column_id="s", levels=("a", "b"))
    x = [1, 2, 3, 4, 5, 1, 2, 4]  # b passes the position that a lacks
    y = [1, 2, None, 4, math.nan, 1, 2, 3]
    result = build_drawing(spec, x, y, series_values=["a"] * 5 + ["b"] * 3)
    a, b = result.drawing.series
    assert a.x == (1, 2, 4) and a.runs == ((0, 2), (2, 3))  # a gap at 5 cuts nothing
    assert b.runs == ((0, 3),)  # another series' gap has no effect
    assert "a gap marks a missing value" in legend_text(spec, result.drawing, None, None)


def test_several_values_at_one_position_are_never_averaged():
    result = build_drawing(LINE, [1, 1, 2, 2, 3], [1, 2, 3, 4, 5])
    assert result.drawing is None
    [issue] = result.errors
    assert issue.code == "repeated_position"
    assert "x = 1 (2 values), x = 2 (2 values)" in issue.message
    assert "never averaged" in issue.user_action
    assert build_drawing(SCATTER, [1, 1, 2, 2, 3], [1, 2, 3, 4, 5]).errors == []


def test_logarithmic_axes_refuse_zero_on_the_axis_concerned():
    for axes, word in (
        (AxisSpec(x_scale=AxisScale.LOG10), "horizontal"),
        (AxisSpec(y_scale=AxisScale.LOG10), "vertical"),
    ):
        x, y = ([0, 1], [1, 2]) if word == "horizontal" else ([1, 2], [-1, 2])
        [issue] = build_drawing(change(SCATTER, axes=axes), x, y).errors
        assert issue.code == "log_non_positive" and word in issue.message
        assert build_drawing(change(SCATTER, axes=axes), y, x).errors == []


def test_points_outside_the_limits_are_reported_once_each():
    axes = AxisSpec(y_max=10, x_min=2)
    result = build_drawing(change(SCATTER, axes=axes), [1, 2, 3], [5, 5, 12])
    [issue] = result.issues
    assert issue.code == "outside_limits" and issue.message.startswith("2 point(s)")


def test_many_series_are_said_not_to_be_told_apart():
    names = tuple("abcde")
    spec = change(SCATTER, series_column_id="s", levels=names)
    result = build_drawing(spec, range(5), range(5), series_values=names)
    assert codes(result.warnings) == ["series_not_distinguished"]
    line = build_drawing(
        change(spec, graph_type=GraphType.LINE), range(5), range(5), series_values=names
    )
    assert line.issues == () and "each line is one series" in line.notes[0]


# ------------------------------------------------------------- the stored result
def test_the_fit_is_the_stored_one_and_not_calculated_from_the_points():
    run = regression()
    result = build_drawing(FITTED, X, Y, run, 1)
    fit, line = result.drawing.fit, run.result.fitted_line
    assert (fit.x, fit.estimate, fit.lower, fit.upper) == (
        line.x, line.estimate, line.ci_lower, line.ci_upper,
    )  # fmt: skip
    assert result.drawing.heading == ("Slope 2, 95% CI 1 to 3\np = 0.01, R² = 0.5, n = 12")
    only = build_drawing(change(FITTED, fit=FitDisplay.LINE), X, Y, run, 1).drawing.fit
    assert only.estimate == line.estimate and only.lower == () and only.upper == ()


def test_the_heading_gives_the_slope_and_not_the_intercept():
    run = regression()
    intercept, slope = run.result.coefficients
    slope = dataclasses.replace(slope, estimate=0.25, ci_lower=0.1, ci_upper=0.4, p_value=0.03)
    heading = build_drawing(FITTED, X, Y, regression(coefficients=(intercept, slope)), 1)
    assert heading.drawing.heading.startswith("Slope 0.25, 95% CI 0.1 to 0.4\np = 0.03, ")


def test_the_correlation_shown_is_the_stored_one():
    run = correlation()
    heading = build_drawing(CORRELATED, X, Y, run, 1).drawing.heading
    estimate = run.result.estimate
    assert heading.startswith(f"r = {estimate.value:.4g}, 95% CI ") and heading.endswith("n = 12")
    rho = correlation(method=SPEARMAN)
    small = dataclasses.replace(rho.result.test, p_value=0.004, p_less_than=0.01)
    rho = dataclasses.replace(rho, result=dataclasses.replace(rho.result, test=small))
    heading = build_drawing(CORRELATED, X, Y, rho, 1).drawing.heading
    assert heading.startswith("ρ = ") and "CI" not in heading and "p < 0.01, n" in heading


@pytest.mark.parametrize(
    ("spec", "run", "code"),
    [
        (change(FITTED, x_column_id="c9"), regression, "column_mismatch"),
        (change(FITTED, x_column_id="cy", y_column_id="c1"), regression, "column_mismatch"),
        (change(FITTED, dataset_version_id="other"), regression, "dataset_mismatch"),
        (FITTED, lambda: regression(fitted_line=None), "fit_not_stored"),
        (FITTED, lambda: regression(n_units=11), "units_mismatch"),
        (change(CORRELATED, fit=FitDisplay.LINE), correlation, "fit_without_regression"),
        (FITTED, lambda: linked(regression_run(regr())), "column_mismatch"),  # two predictors
        (change(FITTED, analysis=AnalysisReference("a", 2, "r2"), annotations=()), regression,
         "analysis_mismatch"),
    ],
)  # fmt: skip
def test_a_graph_never_shows_a_result_that_is_not_its_own(spec, run, code):
    result = build_drawing(spec, X, Y, run(), 1)
    assert result.drawing is None and code in codes(result.errors)


def test_a_newer_revision_makes_the_graph_stale():
    assert codes(build_drawing(FITTED, X, Y, regression(), 2).warnings) == ["stale_analysis"]


def test_a_band_below_zero_stops_a_logarithmic_axis_but_the_line_alone_does_not():
    line = FittedLine("dose", 0.95, (1.0, 12.0), (2.0, 20.0), (-1.0, 15.0), (5.0, 25.0))
    run = regression(fitted_line=line)
    log = change(FITTED, axes=AxisSpec(y_scale=AxisScale.LOG10))
    [issue] = build_drawing(log, X, Y, run, 1).errors
    assert "fitted line or its band" in issue.message
    assert build_drawing(change(log, fit=FitDisplay.LINE), X, Y, run, 1).errors == []
    cut = change(FITTED, axes=AxisSpec(y_max=22.0))
    assert codes(build_drawing(cut, X, Y, run, 1).issues) == ["fit_outside_limits"]


def test_series_colours_do_not_suggest_separate_fits():
    spec = change(FITTED, series_column_id="s", levels=("a", "b"))
    result = build_drawing(spec, X, Y, regression(), 1, ["a", "b"] * 6)
    assert any("not fitted to each series" in n for n in result.notes)


# ----------------------------------------------------------------------- legend
def test_legend_states_what_a_point_a_line_and_a_band_are():
    run = regression()
    drawing = build_drawing(FITTED, X, Y, run, 1).drawing
    text = legend_text(FITTED, drawing, run, "plot")
    assert text.startswith("Points: one plot each (n = 12). Line: least-squares regression of ")
    assert "yield on dose (all 12 units), drawn over the observed range only" in text
    assert "Band: 95% confidence interval of the fitted mean" in text
    assert "not a range for new observations" in text
    assert "Linear regression: slope 2, 95% CI 1 to 3, p = 0.01" in text
    bare = change(FITTED, fit=FitDisplay.LINE, annotations=())
    text = legend_text(bare, build_drawing(bare, X, Y, run, 1).drawing, run, "plot")
    assert "Band" not in text and "slope" not in text


def test_legend_without_an_analysis_does_not_claim_independence():
    spec = change(SCATTER, axes=AxisSpec(x_scale=AxisScale.LOG10, y_scale=AxisScale.LOG10))
    text = legend_text(spec, build_drawing(spec, X, Y).drawing, None, None)
    assert "not necessarily independent" in text
    assert text.endswith("Both axes are logarithmic; the data are not transformed.")
    run = correlation()
    text = legend_text(CORRELATED, build_drawing(CORRELATED, X, Y, run, 1).drawing, run, "plot")
    assert "Pearson correlation: r = " in text and "Line" not in text


# --------------------------------------------------------------------- renderer
def axes_of(spec, x=X, y=Y, run=None, series=None, size=(85.0, 75.0)):
    result = build_drawing(spec, x, y, run, 1 if run else None, series)
    assert result.drawing is not None, result.issues
    with matplotlib_settings():
        figure = MatplotlibRenderer()._page(
            [RenderItem(0, 0, *size, drawing=result.drawing)], *size, 150
        )
    return figure, figure.axes[0]


def named(axes, gid):
    return [line for line in axes.lines if line.get_gid() == gid]


def test_the_picture_holds_the_points_the_line_and_the_band():
    run = regression()
    _, axes = axes_of(FITTED, run=run)
    [points] = named(axes, "observations")
    assert (list(points.get_xdata()), list(points.get_ydata())) == (X, Y)
    [fit] = named(axes, "fit")
    line = run.result.fitted_line
    assert (tuple(fit.get_xdata()), tuple(fit.get_ydata())) == (line.x, line.estimate)
    assert fit.get_zorder() < points.get_zorder()  # a line never hides an observation
    [band] = [c for c in axes.collections if c.get_gid() == "fit-band"]
    corners = {tuple(v) for v in band.get_paths()[0].vertices.tolist()}
    assert corners >= set(zip(line.x, line.ci_lower, strict=True))
    assert corners >= set(zip(line.x, line.ci_upper, strict=True))
    assert [t.get_text() for t in axes.texts] == [
        "Slope 2, 95% CI 1 to 3\np = 0.01, R² = 0.5, n = 12"
    ]


def test_gaps_and_isolated_values_are_drawn():
    spec = change(LINE, show_points=False)
    _, axes = axes_of(spec, [1, 2, 3, 4, 5, 6], [1, 2, None, 4, None, 6])
    assert [list(line.get_xdata()) for line in named(axes, "joined")] == [[1, 2], [4], [6]]
    [alone] = named(axes, "observations")
    assert list(alone.get_xdata()) == [4, 6]


def test_series_differ_by_symbol_and_colour_and_are_named_in_a_key():
    names = ("a", "b", "c", "d")
    spec = change(SCATTER, series_column_id="s", levels=names, style=STYLE)
    _, axes = axes_of(spec, series=names * 3)
    drawn = named(axes, "observations")
    assert [p.get_markerfacecolor() for p in drawn] == list(OKABE_ITO)
    assert len({p.get_marker() for p in drawn}) == 4
    assert [t.get_text() for t in axes.get_legend().get_texts()] == list(names)
    grey = change(LINE, series_column_id="s", levels=names)
    _, axes = axes_of(grey, series=names * 3)
    joined = named(axes, "joined")
    assert len({p.get_linestyle() for p in joined}) == 4  # one colour: the dashes differ
    assert len({p.get_color() for p in joined}) == 1
    _, axes = axes_of(SCATTER)
    assert axes.get_legend() is None


@pytest.mark.parametrize("size", [(85.0, 75.0), (60.0, 55.0)])
def test_key_result_and_labels_stay_inside_the_graph_without_overlap(size):
    names = ("Treatment one", "Treatment two", "Treatment three", "Control group")
    spec = change(
        FITTED, series_column_id="s", levels=names, style=GraphStyle(font_size_pt=6),
        axes=AxisSpec("Dose ($mg$)", "Yield"),
    )  # fmt: skip
    figure, axes = axes_of(spec, run=regression(), series=names * 3, size=size)
    renderer = figure.canvas.get_renderer()
    box = axes.get_tightbbox(renderer)
    width, height = (v * figure.dpi for v in figure.get_size_inches())
    assert box.x0 >= -1 and box.y0 >= -1 and box.x1 <= width + 1 and box.y1 <= height + 1
    key = axes.get_legend().get_window_extent(renderer)
    heading = axes.texts[0].get_window_extent(renderer)
    area = axes.get_window_extent(renderer)
    assert area.y1 <= key.y0 + 0.5 and key.y1 <= heading.y0 + 0.5
