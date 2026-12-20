"""Histogram, heatmap, axis options and palettes (M6 slice 3, ADR-025)."""

from __future__ import annotations

import dataclasses
import json
from decimal import Decimal

import numpy as np
import pytest
from matplotlib.colors import to_hex

from pyr_stateplot.application.ports import RenderItem
from pyr_stateplot.domain.errors import RenderError
from pyr_stateplot.domain.graph import (
    AxisScale,
    AxisSpec,
    BinSpec,
    Centre,
    ColourAxis,
    ColourScale,
    ErrorBar,
    GraphSpec,
    GraphStyle,
    GraphType,
    Palette,
    build_drawing,
    legend_text,
    validate_spec,
)
from pyr_stateplot.domain.graph_heatmap import colour_limits
from pyr_stateplot.domain.graph_histogram import automatic_width, bin_rule, count_bins
from pyr_stateplot.domain.graph_options import contrast_on_white
from pyr_stateplot.infrastructure.rendering.matplotlib_renderer import (
    MatplotlibRenderer,
    matplotlib_settings,
)
from pyr_stateplot.infrastructure.rendering.palettes import (
    GREYS,
    OKABE_ITO,
    categorical,
    colour_map,
    text_colour,
)
from tests.unit.test_graph_domain import BOX, MEANS, STRIP, X, Y, linked_run
from tests.unit.test_renderer import lines

HIST = GraphSpec(
    GraphType.HISTOGRAM, "d", "v", "c", "", (), show_points=False,
    axes=AxisSpec("length (mm)", "Number of values"),
)  # fmt: skip
HEAT = GraphSpec(
    GraphType.HEATMAP, "d", "v", "s", "g", ("s1", "s2", "s3"), series_levels=("A", "B"),
    show_points=False, value_column_id="e", colour=ColourAxis(label="expression"),
)  # fmt: skip
SCATTER = GraphSpec(GraphType.SCATTER, "d", "v", "x", "y", ())
HEAT_X = ["s1", "s2", "s3", "s1", "s2"]
HEAT_Y = ["A", "A", "A", "B", "B"]
HEAT_V = [1.0, 4.0, -2.0, 3.0, 0.5]


def change(spec, **changes):
    return dataclasses.replace(spec, **changes)


def axis(spec, **changes):
    return change(spec, axes=dataclasses.replace(spec.axes, **changes))


def codes(issues):
    return [i.code for i in issues]


def histogram(values, spec=HIST, **bins):
    return build_drawing(change(spec, bins=BinSpec(**bins)), values, ())


def heatmap(spec=HEAT, x=HEAT_X, y=HEAT_Y, v=HEAT_V):
    return build_drawing(spec, x, y, colour_values=v)


def axes_of(drawing, w=85.0, h=75.0):
    with matplotlib_settings():
        figure = MatplotlibRenderer()._page([RenderItem(0, 0, w, h, drawing=drawing)], w, h, 150)
    return figure.axes[0]


# ------------------------------------------------------------- stored specification
OPTIONS = axis(STRIP, grid=True, y_step=2.5, y_line=12.0, y_line_label="limit")
OWN = change(
    STRIP, style=GraphStyle(palette=Palette.OWN, colours=("#112233", "#aa0000", "#005500"))
)


@pytest.mark.parametrize(
    "spec",
    [
        change(HIST, bins=BinSpec(0.5, -1.0)),
        change(HEAT, colour=ColourAxis(ColourScale.PURPLE_ORANGE, -2.0, 3.0, 0.5, "log ratio")),
        axis(SCATTER, x_step=1.0, x_line=2.0, x_line_label="cut-off"),
        OPTIONS, OWN, change(STRIP, style=GraphStyle(palette=Palette.GREYS)),
    ],
)  # fmt: skip
def test_new_settings_are_stored_as_version_3_and_read_back(spec):
    assert validate_spec(spec) == []
    stored = json.loads(json.dumps(spec.to_dict()))
    assert stored["spec_version"] == 3 and GraphSpec.from_dict(stored) == spec
    for older in (1, 2):
        with pytest.raises(ValueError, match="version"):
            GraphSpec.from_dict({**stored, "spec_version": older})


def test_earlier_graphs_keep_their_exact_stored_form():
    """Keys of versions 1 and 2 as slices 1 and 2 wrote them; nothing new may appear."""
    y_axis = {"x_label", "y_label", "y_scale", "y_min", "y_max"}
    style = {"width_mm", "height_mm", "font_size_pt", "point_size_pt", "palette"}
    mapping = {"x_column_id", "y_column_id", "unit_column_id"}
    top = {"spec_version", "graph_type", "source", "mapping", "levels", "analysis", "display",
           "aggregation", "axes", "style", "annotations"}  # fmt: skip
    for spec, version, axes, columns, keys in (
        (STRIP, 1, y_axis, mapping, top),
        (SCATTER, 2, y_axis | {"x_scale", "x_min", "x_max"}, mapping | {"series_column_id"},
         top | {"series_levels"}),
    ):  # fmt: skip
        stored = spec.to_dict()
        assert stored["spec_version"] == version and set(stored) == keys
        assert set(stored["axes"]) == axes and set(stored["style"]) == style
        assert set(stored["mapping"]) == columns
        assert GraphSpec.from_dict(stored) == spec


@pytest.mark.parametrize(
    ("spec", "code"),
    [
        (change(HIST, y_column_id="y"), "invalid_levels"),
        (change(HIST, show_points=True), "not_for_this_type"),
        (change(HIST, centre=Centre.MEAN), "not_for_this_type"),
        (axis(HIST, x_scale=AxisScale.LOG10), "histogram_log"),
        (axis(HIST, y_scale=AxisScale.LOG10), "bar_log"),
        (axis(HIST, y_min=1.0), "bar_baseline"),
        (change(HIST, bins=BinSpec(width=0.0)), "invalid_bins"),
        (change(HIST, bins=BinSpec(start=float("nan"))), "invalid_bins"),
        (change(HEAT, value_column_id=None), "missing_mapping"),
        (change(HEAT, value_column_id="g"), "same_column"),
        (change(HEAT, levels=("a", "a")), "invalid_levels"),
        (change(HEAT, series_levels=()), "invalid_levels"),
        (change(HEAT, levels=tuple(str(i) for i in range(101))), "too_many_levels"),
        (change(HEAT, error_bar=ErrorBar.SD), "not_for_this_type"),
        (axis(HEAT, y_max=3.0), "not_for_this_type"),
        (axis(HEAT, grid=True), "not_for_this_type"),
        (change(HEAT, colour=ColourAxis(low=3.0, high=1.0)), "invalid_colour_limit"),
        (change(HEAT, colour=ColourAxis(ColourScale.PURPLE_ORANGE, low=1.0)),
         "invalid_colour_limit"),
        (change(STRIP, value_column_id="e"), "not_for_this_type"),
        (axis(STRIP, x_step=1.0), "not_for_groups"),
        (axis(STRIP, x_line=1.0), "not_for_groups"),
        (axis(STRIP, y_step=0.0), "invalid_step"),
        (axis(STRIP, y_step=1.0, y_scale=AxisScale.LOG10), "step_log"),
        (axis(STRIP, y_line=float("inf")), "invalid_line"),
        (axis(STRIP, y_line_label="limit"), "invalid_line"),
        (axis(STRIP, y_line=0.0, y_scale=AxisScale.LOG10), "log_limit"),
        (change(STRIP, style=GraphStyle(palette=Palette.OWN)), "invalid_palette"),
        (change(STRIP, style=GraphStyle(colours=("#000000",))), "invalid_palette"),
        (change(STRIP, style=GraphStyle(palette=Palette.OWN, colours=("red",))),
         "invalid_palette"),
        (change(STRIP, style=GraphStyle(palette=Palette.OWN, colours=("#AA0000", "#aa0000"))),
         "invalid_palette"),
    ],
)  # fmt: skip
def test_invalid_settings(spec, code):
    assert code in codes(validate_spec(spec))


# --------------------------------------------------------------------- histogram
def test_bins_agree_with_numpy_away_from_edges():
    rng = np.random.default_rng(7)
    for scale in (0.01, 1.0, 250.0):
        values = [float(v) for v in rng.gamma(2.0, scale, 400)]
        width = automatic_width(values)
        bins = count_bins(values, width, None)
        edges = [b.low for b in bins] + [bins[-1].high]
        assert [b.count for b in bins] == list(np.histogram(values, edges)[0])
        q1, q3 = np.percentile(values, [25, 75])
        wanted = 2 * (q3 - q1) / 400 ** (1 / 3)
        assert 0.70 < float(width) / wanted < 1.42  # the nearest convenient number: within √2


def test_a_value_on_an_edge_is_counted_in_the_higher_bin_as_it_is_written():
    values = [0.1, 0.2, 0.3, 0.3, 0.6, 0.7]  # 0.3 / 0.1 is 2.9999999999999996 in binary
    bins = count_bins(values, Decimal("0.1"), None)
    assert [(b.low, b.count) for b in bins] == [
        (0.1, 1), (0.2, 1), (0.3, 2), (0.4, 0), (0.5, 0), (0.6, 1), (0.7, 1),
    ]  # fmt: skip
    negative = count_bins([-0.3, -0.25, 0.0], Decimal("0.1"), None)
    assert [(b.low, b.count) for b in negative] == [(-0.3, 2), (-0.2, 0), (-0.1, 0), (0.0, 1)]


def test_automatic_width_is_the_nearest_convenient_number():
    def spread(width):  # 1000 values whose rule width is exactly ``width``
        quarter = width * 10 / 4  # IQR = width * n^(1/3) / 2
        return [quarter * 4 * i / 999 for i in range(1000)]

    for wanted, nearest in ((1.4, 1), (1.42, 2), (2.2, 2), (2.3, 2.5), (3.5, 2.5), (3.6, 5),
                            (7.0, 5), (7.1, 10)):  # fmt: skip
        assert float(automatic_width(spread(wanted))) == nearest, wanted
    assert bin_rule(spread(2.0)) == "the Freedman–Diaconis rule"


def test_legend_names_the_rule_that_chose_the_width():
    many = [float(i % 10) for i in range(50)]
    assert "chosen with the Freedman–Diaconis rule, rounded" in legend_of(many)
    assert "chosen with Sturges' rule, rounded" in legend_of([1.0] * 30 + [9.0])
    assert "one width for a single repeated value" in legend_of([5.0] * 30)
    assert "Freedman" not in legend_of(many, width=2.0)


def legend_of(values, **bins):
    spec = change(HIST, bins=BinSpec(**bins))
    return legend_text(spec, histogram(values, **bins).drawing, None, None)


def test_automatic_bins_hold_whole_recording_steps():
    whole = [float(v) for v in np.random.default_rng(3).poisson(9, 200)]
    assert automatic_width(whole) in (1, 2)  # never 2.5, which holds two or three whole numbers
    assert automatic_width([5.0] * 30) == 1
    tied = [1.0] * 30 + [9.0]  # no spread between the quartiles: Sturges' number of bins
    assert automatic_width(tied) == 1  # 8 / 6 bins = 1.33, nearer to 1 than to 2
    extreme = [float(i % 7) for i in range(300)] + [1e6]
    assert (1e6 - 0) / float(automatic_width(extreme)) <= 100
    assert automatic_width([1e-300, 1.0, 1e300]) > 0  # no failure for an extreme range


def test_histogram_drawing_legend_and_notes():
    values = [*range(1, 31), None, float("nan")]
    result = histogram(values, width=5.0, start=0.0)
    drawing = result.drawing
    assert [b.count for b in drawing.bins] == [4, 5, 5, 5, 5, 5, 1]
    assert codes(result.warnings) == ["missing_values", "non_finite_values"]
    text = legend_text(HIST, drawing, None, None)
    assert "Histogram of 30 values" in text and "bins of width 5 (set) from 0" in text
    chosen = change(HIST, bins=BinSpec(5.0, 0.0))
    text = legend_text(chosen, drawing, None, None)
    assert "width 5 (set) from 0; a value on the edge of two bins is counted in the higher" in text
    uneven = histogram(values[:30], width=2.5)
    assert any("different numbers of possible values" in n for n in uneven.notes)
    assert not any("possible values" in n for n in histogram(values[:30], width=2.0).notes)
    assert any("depends mostly on the bins" in n for n in histogram([1.0, 2.0, 4.0]).notes)

    axes = axes_of(drawing)
    assert [(p.get_x(), p.get_width(), p.get_height(), p.get_y()) for p in axes.patches] == [
        (b.low, 5.0, b.count, 0) for b in drawing.bins
    ]
    assert axes.get_ylim()[0] == 0 and not axes.texts
    many = axes_of(histogram([float(i % 4) for i in range(480)], width=1.0).drawing)
    assert list(np.diff(many.get_yticks())[:3]) == [20, 20, 20]  # counts in steps of 1, 2 or 5


def test_histogram_never_leaves_values_out_quietly():
    assert codes(histogram([1.0, 2.0, 9.0], width=1.0, start=2.0).errors) == [
        "values_before_first_bin"
    ]
    assert codes(histogram([0.0, 1e6], width=1.0).errors) == ["too_many_bins"]
    assert codes(histogram([None]).errors) == ["empty_group"]
    assert codes(histogram(["a", 1.0]).errors) == ["not_numeric"]
    cut = histogram([1.0, 2.0, 3.0, 9.0], axis(HIST, x_max=5.0), width=1.0)
    assert codes(cut.warnings) == ["outside_limits"] and "with 1 value(s)" in (
        cut.warnings[0].message
    )
    assert "tallest bar (3)" in (
        histogram([1.0] * 3, axis(HIST, y_max=2.0), width=1.0).warnings[0].message
    )


# ----------------------------------------------------------------------- heatmap
def test_each_cell_shows_its_own_value_and_a_missing_one_is_marked():
    result = heatmap()
    heat = result.drawing.heat
    assert heat.cells == ((1.0, 4.0, -2.0), (3.0, 0.5, None))
    assert (heat.low, heat.high) == (-2.0, 4.0) and result.issues == ()
    assert result.notes == ("1 cell(s) have no value and are marked with a cross",)
    axes = axes_of(result.drawing)
    [mesh] = axes.collections
    assert mesh.get_array().filled(np.nan).tolist()[0] == [1.0, 4.0, -2.0]
    assert np.isnan(mesh.get_array().filled(np.nan)[1][2])
    [cross] = lines(axes, "no-value")
    assert (np.nanmean(cross.get_xdata()), np.nanmean(cross.get_ydata())) == (2.0, 1.0)
    assert axes.get_ylim() == (1.5, -0.5)  # the first row is at the top
    assert [t.get_text() for t in axes.get_yticklabels()] == ["A", "B"]
    assert mesh.get_clim() == (-2.0, 4.0)
    [bar] = axes.child_axes
    assert bar.get_ylabel() == "expression"
    text = legend_text(HEAT, result.drawing, None, None)
    assert "2 rows × 3 columns" in text and "n = 5" in text
    assert "linearly from −2 to 4" in text and "Crosses mark 1 cell(s)" in text


def test_several_values_in_a_cell_are_refused_and_other_rows_reported():
    repeated = heatmap(x=[*HEAT_X, "s1"], y=[*HEAT_Y, "A"], v=[*HEAT_V, 9.0])
    assert codes(repeated.errors) == ["repeated_position"]
    assert "A and s1 (2 values)" in repeated.errors[0].message
    assert "never averaged" in repeated.errors[0].user_action
    other = heatmap(x=[*HEAT_X, None, "s9", "s3"], y=[*HEAT_Y, "A", "A", "B"],
                    v=[*HEAT_V, 1.0, 2.0, float("inf")])  # fmt: skip
    assert codes(other.warnings) == [
        "rows_without_group", "rows_in_other_groups", "non_finite_values",
    ]  # fmt: skip
    assert codes(heatmap(v=["a"] * 5).errors) == ["not_numeric"]
    assert codes(heatmap(v=[None] * 5).errors) == ["empty_group"]


def test_colour_limits_are_honest():
    plain = ColourAxis()
    assert colour_limits(plain, [2.0, 5.0]) == (2.0, 5.0)
    low, high = colour_limits(plain, [2.0, 2.0])
    assert low < high
    centred = ColourAxis(ColourScale.PURPLE_ORANGE, centre=1.0)
    assert colour_limits(centred, [0.0, 4.0]) == (-2.0, 4.0)  # equally far on both sides
    assert colour_limits(dataclasses.replace(centred, high=3.0), [0.0, 9.0]) == (-1.0, 3.0)
    cut = heatmap(change(HEAT, colour=ColourAxis(low=0.0, high=3.5)))
    assert codes(cut.warnings) == ["outside_limits"] and "2 value(s)" in cut.warnings[0].message
    assert (cut.drawing.heat.below, cut.drawing.heat.above) == (True, True)
    assert "nearest end" in legend_text(HEAT, cut.drawing, None, None)
    diverging = change(HEAT, colour=centred)
    text = legend_text(diverging, heatmap(diverging).drawing, None, None)
    assert "the lightest colour is 1" in text


def test_printed_values_can_be_read_on_every_colour():
    for scale in ColourScale:
        spec = change(HEAT, show_points=True, colour=ColourAxis(scale))
        axes = axes_of(heatmap(spec).drawing)
        values = [t for t in axes.texts if t.get_gid() == "value"]
        assert [t.get_text() for t in values] == ["1", "4", "−2", "3", "0.5"]
        assert "Printed numbers are rounded" in legend_text(spec, heatmap(spec).drawing, None, None)
        for share in np.linspace(0, 1, 21):
            background = colour_map(scale)(share)
            pale = contrast_on_white(to_hex(background))
            contrast = 21 / pale if text_colour(background) == "black" else pale
            assert contrast >= 4.5


def test_a_crowded_heatmap_is_an_error_not_a_mess():
    names = tuple(f"sample {i}" for i in range(60))
    spec = change(HEAT, levels=("a",), series_levels=names)
    drawing = heatmap(spec, x=["a"] * 60, y=names, v=[float(i) for i in range(60)]).drawing
    with pytest.raises(RenderError, match="overlap"):
        axes_of(drawing)
    assert len(axes_of(drawing, 85, 250).get_yticklabels()) == 60
    wide = change(HEAT, levels=tuple("abcdefghijklmnopqrst"), show_points=True)
    full = heatmap(wide, x=list(wide.levels), y=["A"] * 20, v=[-1234.5] * 20).drawing
    with pytest.raises(RenderError, match="do not fit in their cells"):
        axes_of(full)


# ----------------------------------------------------------- axis options, palettes
def test_ticks_grid_and_reference_lines():
    result = build_drawing(OPTIONS, X, Y)
    axes = axes_of(result.drawing)
    low, high = axes.get_ylim()
    ticks = [t for t in axes.get_yticks() if low <= t <= high]
    assert np.allclose(np.diff(ticks), 2.5)
    assert all(line.get_visible() for line in axes.get_ygridlines())
    assert not any(line.get_visible() for line in axes.get_xgridlines())
    [line] = lines(axes, "reference")
    assert list(line.get_ydata()) == [12.0, 12.0]
    assert [t.get_text() for t in axes.texts] == ["limit"]
    text = legend_text(OPTIONS, result.drawing, None, None)
    assert "Dashed horizontal line (limit): 12, entered by hand and not calculated" in text
    assert "Dashed" not in legend_text(STRIP, build_drawing(STRIP, X, Y).drawing, None, None)

    both = axis(SCATTER, grid=True, x_step=2.0, x_line=3.0, x_line_label="cut-off")
    axes = axes_of(build_drawing(both, [1.0, 5.0, 9.0], [1.0, 2.0, 3.0]).drawing)
    assert all(line.get_visible() for line in axes.get_xgridlines())
    assert list(lines(axes, "reference")[0].get_xdata()) == [3.0, 3.0]
    assert np.allclose(np.diff(axes.get_xticks()), 2.0)
    with pytest.raises(RenderError, match="more than 50 ticks"):
        axes_of(build_drawing(axis(STRIP, y_step=0.01), X, Y).drawing)


def test_a_reference_line_beyond_the_data_is_shown_or_reported():
    far = build_drawing(axis(STRIP, y_line=40.0), X, Y)
    assert axes_of(far.drawing).get_ylim()[1] > 40
    hidden = build_drawing(axis(STRIP, y_line=40.0, y_max=30.0), X, Y)
    assert codes(hidden.warnings) == ["outside_limits"]
    assert "reference line at 40" in hidden.warnings[0].message


def test_palettes_keep_contrast_and_never_reuse_a_colour():
    for colours in (OKABE_ITO, GREYS):
        assert min(contrast_on_white(c) for c in colours) >= 3 and len(set(colours)) == 4
    assert contrast_on_white("#ffffff") == 1 and contrast_on_white("#000000") == 21
    own = GraphStyle(palette=Palette.OWN, colours=("#112233", "#aa0000"))
    assert categorical(own, 2) == ["#112233", "#aa0000"]
    for style in (own, GraphStyle(palette=Palette.GREYS), GraphStyle(palette=Palette.OKABE_ITO)):
        assert len(set(categorical(style, 5))) == 1  # too many to tell apart


def test_own_colours_are_used_checked_and_warned_about():
    drawing = build_drawing(OWN, X, Y).drawing
    drawn = [line.get_markerfacecolor() for line in lines(axes_of(drawing), "observations")]
    assert drawn == list(OWN.style.colours)
    two = change(OWN, style=dataclasses.replace(OWN.style, colours=("#112233", "#aa0000")))
    assert codes(build_drawing(two, X, Y).errors) == ["too_few_colours"]
    pale = change(
        OWN, style=dataclasses.replace(OWN.style, colours=("#112233", "#ffff00", "#aa0000"))
    )  # noqa: E501
    warned = build_drawing(pale, X, Y)
    assert codes(warned.warnings) == ["low_contrast"] and "#ffff00" in warned.warnings[0].message
    assert warned.drawing is not None


def test_options_work_with_a_linked_result():
    for spec in (MEANS, BOX):
        result = build_drawing(axis(spec, grid=True, y_line=10.0), X, Y, linked_run(), 1)
        assert result.drawing is not None and len(lines(axes_of(result.drawing), "reference")) == 1
