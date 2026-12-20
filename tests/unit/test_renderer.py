"""Matplotlib renderer: it draws the numbers it is given, at the exact size asked for."""

from __future__ import annotations

import dataclasses
import threading

import matplotlib
import numpy as np
import pytest
from matplotlib.image import imread, imsave
from PIL import Image

from pyr_stateplot.application.ports import RenderItem
from pyr_stateplot.domain.errors import RenderError
from pyr_stateplot.domain.graph import AxisScale, AxisSpec, GraphStyle, Palette, build_drawing
from pyr_stateplot.domain.graphics import ExportFormat
from pyr_stateplot.infrastructure.rendering import export_check
from pyr_stateplot.infrastructure.rendering.matplotlib_renderer import (
    Bracket,
    MatplotlibRenderer,
    matplotlib_settings,
)
from tests.unit.test_graph_domain import BOX, MEANS, OVERALL, PAIR, STRIP, X, Y, linked_run

RENDERER = MatplotlibRenderer()
ANNOTATED = dataclasses.replace(MEANS, annotations=(OVERALL, PAIR))


def drawing(spec=ANNOTATED, **changes):
    result = build_drawing(dataclasses.replace(spec, **changes), X, Y, linked_run(), 1)
    assert result.drawing is not None, result.issues
    return result.drawing


def item(d, w=85.0, h=75.0, **kwargs):
    return RenderItem(0, 0, w, h, drawing=d, **kwargs)


def figure_of(items, w=85.0, h=75.0, dpi=150):
    with matplotlib_settings():
        return RENDERER._page(items, w, h, dpi)


def lines(axes, gid):
    return [line for line in axes.lines if line.get_gid() == gid]


def test_points_means_and_error_bars_are_drawn_where_the_data_say():
    d = drawing()
    [axes] = figure_of([item(d)]).axes
    observed = lines(axes, "observations")
    assert [list(line.get_ydata()) for line in observed] == [list(g.values) for g in d.groups]
    assert [line.get_ydata()[0] for line in lines(axes, "centre")] == [10.0, 15.0, 19.0]
    ends = [
        sorted(c.get_segments()[0][:, 1].tolist())
        for c in axes.collections
        if len(c.get_segments()) == 1
    ]
    assert ends == [pytest.approx([g.lower, g.upper]) for g in d.groups]
    assert [t.get_text() for t in axes.get_xticklabels()] == [g.level for g in d.groups]


def test_box_is_drawn_from_the_given_statistics():
    d = drawing(BOX)
    [axes] = figure_of([item(d)]).axes
    boxes = [p for p in axes.lines if len(p.get_ydata()) == 5]
    assert [(min(b.get_ydata()), max(b.get_ydata())) for b in boxes] == [
        (g.box.q1, g.box.q3) for g in d.groups
    ]


def test_annotation_text_is_the_stored_result():
    [axes] = figure_of([item(drawing())]).axes
    texts = {t.get_gid(): t.get_text() for t in axes.texts}
    assert texts == {"bracket-text": "p < 0.001", "heading": "F(2, 15) = 61, p < 0.001"}


def test_annotations_do_not_change_the_data_axis():
    def limits(spec):
        [axes] = figure_of([item(drawing(spec))]).axes
        return axes.get_ylim()

    assert limits(ANNOTATED) == limits(MEANS)


@pytest.mark.parametrize("spec", [STRIP, BOX, ANNOTATED])
@pytest.mark.parametrize("scale", list(AxisScale))
def test_everything_stays_inside_the_graph_rectangle(spec, scale):
    d = drawing(spec, axes=AxisSpec("a long group label", "response (µmol/L)", scale))
    place = RenderItem(20, 10, 70, 60, drawing=d)
    figure = figure_of([place], 120, 90)
    [axes] = figure.axes
    with matplotlib_settings():
        box = axes.get_tightbbox(figure.canvas.get_renderer())
    mm = 25.4 / 150
    assert box.x0 * mm >= 20 - 0.1 and box.x1 * mm <= 90 + 0.1
    top, bottom = 90 - box.y1 * mm, 90 - box.y0 * mm
    assert top >= 10 - 0.1 and bottom <= 70 + 0.1


def test_colliding_group_labels_are_turned_not_dropped():
    spec = dataclasses.replace(STRIP, style=GraphStyle(width_mm=50, height_mm=60))
    levels = ("A rather long group name", "Another long group name", "A third long name")
    x = [levels[i // 6] for i in range(18)]
    d = build_drawing(dataclasses.replace(spec, levels=levels), x, Y).drawing
    [axes] = figure_of([item(d, 60, 70)], 60, 70).axes
    assert all(t.get_rotation() == 40 for t in axes.get_xticklabels())


def test_too_small_a_graph_is_an_error_not_a_mess():
    with pytest.raises(RenderError, match="do not fit"):
        RENDERER.png([item(drawing(), 12, 10)], 12, 10, dpi=100)


def test_dollar_signs_are_text_not_formulas():
    d = drawing(STRIP, axes=AxisSpec("cost $x", "price ($/kg) and $y$"))
    [axes] = figure_of([item(d)]).axes
    assert axes.get_ylabel() == "price ($/kg) and $y$"
    assert RENDERER.png([item(d)], 85, 75, dpi=72)


def test_colours_follow_the_group_and_are_never_reused():
    four = drawing(STRIP, style=GraphStyle(palette=Palette.OKABE_ITO))
    [axes] = figure_of([item(four)]).axes
    used = [line.get_markerfacecolor() for line in lines(axes, "observations")]
    assert len(set(used)) == 3
    many = dataclasses.replace(four, groups=four.groups[:1] * 5)
    [axes] = figure_of([item(many)]).axes
    assert len({line.get_markerfacecolor() for line in lines(axes, "observations")}) == 1


def test_bracket_rows_do_not_overlap():
    rows = RENDERER.bracket_rows([Bracket(0, 2, ""), Bracket(0, 1, ""), Bracket(1, 2, "")])
    assert {(b.index_a, b.index_b): row for b, row in rows} == {(0, 1): 0, (1, 2): 0, (0, 2): 1}


def test_settings_do_not_leak_and_user_settings_have_no_effect():
    d = drawing()
    plain = RENDERER.png([item(d)], 85, 75, dpi=100)
    with matplotlib.rc_context({"font.size": 30, "axes.facecolor": "red", "font.family": "serif"}):
        before = dict(matplotlib.rcParams)
        assert RENDERER.png([item(d)], 85, 75, dpi=100) == plain
        assert dict(matplotlib.rcParams) == before


def test_drawing_from_several_threads_gives_the_same_picture():
    d = drawing()
    expected = RENDERER.png([item(d)], 85, 75, dpi=80)
    found: list[bytes] = []
    threads = [
        threading.Thread(target=lambda: found.append(RENDERER.png([item(d)], 85, 75, dpi=80)))
        for _ in range(6)
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert found == [expected] * 6


@pytest.mark.parametrize("format", list(ExportFormat))
@pytest.mark.parametrize("size", [(85.0, 75.0), (180.0, 95.0), (123.4, 67.8)])
def test_exports_open_and_have_the_exact_size(tmp_path, format, size):
    w, h = size
    path = tmp_path / f"out.{format}"
    RENDERER.export([item(drawing(), w, h)], w, h, path, format, dpi=300, title="T")
    assert RENDERER.check_export(path, format, w, h, 300) == []
    assert RENDERER.check_export(path, format, w + 2, h, 300) != []
    if format.is_raster:
        with Image.open(path) as image:
            image.load()
            assert image.size == pytest.approx((w / 25.4 * 300, h / 25.4 * 300), abs=1)
            assert image.info["dpi"] == pytest.approx((300, 300), abs=0.1)
            assert len(set(image.convert("L").tobytes())) > 10  # not blank


def test_pdf_keeps_text_and_embeds_its_font(tmp_path):
    path = tmp_path / "out.pdf"
    RENDERER.export([item(drawing())], 85, 75, path, ExportFormat.PDF, dpi=300, title="My title")
    data = path.read_bytes()
    assert b"/FontFile2" in data and b"/Type3" not in data
    assert b"My title" in data and b"/CreationDate" not in data
    assert b"/Subtype /Image" not in data  # nothing was turned into pixels


def test_exports_are_reproducible(tmp_path):
    for format in (ExportFormat.PDF, ExportFormat.SVG, ExportFormat.PNG):
        a, b = tmp_path / f"a.{format}", tmp_path / f"b.{format}"
        for path in (a, b):
            RENDERER.export([item(drawing())], 85, 75, path, format, dpi=150, title="T")
        assert a.read_bytes() == b.read_bytes(), format


def test_damaged_exports_are_detected(tmp_path):
    for format in ExportFormat:
        path = tmp_path / f"bad.{format}"
        for content in (b"", b"not a picture"):
            path.write_bytes(content)
            assert RENDERER.check_export(path, format, 85, 75, 300)
    good = tmp_path / "good.pdf"
    RENDERER.export([item(drawing())], 85, 75, good, ExportFormat.PDF, dpi=72, title="T")
    good.write_bytes(good.read_bytes()[:-100])
    assert "incomplete" in RENDERER.check_export(good, ExportFormat.PDF, 85, 75, 72)[0]
    assert export_check.pdf_page_sizes(b"/MediaBox [ 0 0 10 20 ]") == [(10.0, 20.0)]


def test_image_is_placed_with_its_shape_and_without_stretching_its_values(tmp_path):
    path = tmp_path / "gray.png"
    Image.fromarray(np.full((20, 40), 100, dtype=np.uint8)).save(path)
    assert RENDERER.image_size(path) == (40, 20)
    out = tmp_path / "page.png"
    out.write_bytes(RENDERER.png([RenderItem(10, 10, 40, 40, image=path)], 60, 60, dpi=254))
    page = (imread(out)[..., 0] * 255).round().astype(int)
    inside = np.argwhere(page == 100)  # a uniform dark-grey image must stay that grey
    (top, left), (bottom, right) = inside.min(axis=0), inside.max(axis=0)
    assert (left, right) == pytest.approx((100, 499), abs=3)
    assert (top, bottom) == pytest.approx((200, 399), abs=3)


def test_unreadable_image_is_reported(tmp_path):
    path = tmp_path / "x.png"
    path.write_bytes(b"nope")
    with pytest.raises(RenderError, match="cannot be read"):
        RENDERER.image_size(path)
    imsave(path, np.zeros((4, 6)))
    assert RENDERER.image_size(path) == (6, 4)


def test_text_and_stacking_order():
    items = [
        RenderItem(0, 0, 40, 10, 2, text="front", bold=True, font_size_pt=12),
        item(drawing(), z_index=1),
    ]
    figure = figure_of(items)
    [text] = figure.texts
    assert text.get_text() == "front" and text.get_fontweight() == "bold"
    assert text.get_zorder() > figure.axes[0].get_zorder()
    assert text.get_window_extent(figure.canvas.get_renderer()).y1 <= 75 / 25.4 * 150 + 1
