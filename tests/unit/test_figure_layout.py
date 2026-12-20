"""Shapes on a figure page, and arranging objects (M7, ADR-026)."""

from __future__ import annotations

import dataclasses
import io
import json

import numpy as np
import pytest
from PIL import Image

from pyr_stateplot.application.ports import RenderItem
from pyr_stateplot.domain.figure import (
    PAGE_SIZES,
    STRAIGHT_MM,
    FigureObject,
    ObjectType,
    PageSpec,
    arrow_head_pt,
    drawing_notes,
    figure_version,
    validate_figure,
)
from pyr_stateplot.domain.figure_layout import (
    Direction,
    Edge,
    Order,
    align,
    can_distribute,
    can_group,
    distribute,
    group,
    remove,
    reorder,
    set_locked,
    ungroup,
)
from pyr_stateplot.infrastructure.rendering.matplotlib_renderer import MatplotlibRenderer

PAGE = PageSpec(100, 60)


def box(name, x, y, w=10.0, h=10.0, z=0, kind=ObjectType.RECTANGLE, **more):
    return FigureObject(name, kind, x, y, w, h, z, **more)


A, B, C = box("a", 10, 5, z=0), box("b", 30, 20, 20, 5, z=1), box("c", 70, 40, 6, 12, z=2)
ALL = (A, B, C)


def places(objects):
    return {o.object_id: (round(o.x_mm, 9), round(o.y_mm, 9)) for o in objects}


def codes(*objects):
    return [i.code for i in validate_figure(PAGE, objects)]


# ----------------------------------------------------------------------- objects
def test_lines_know_their_ends_and_stay_straight():
    line = box("l", 0, 0, kind=ObjectType.ARROW)
    for start, end in (((1, 2), (9, 7)), ((9, 2), (1, 7)), ((1, 7), (9, 2)), ((9, 7), (1, 2))):
        moved = line.with_ends(start, end)
        assert moved.ends == (start, end)
        assert (moved.x_mm, moved.y_mm, moved.width_mm, moved.height_mm) == (1, 2, 8, 5)
        assert moved.with_ends(*reversed(moved.ends)).ends == (end, start)
    flat = line.with_ends((20, 30), (5, 30))
    assert flat.height_mm == STRAIGHT_MM and flat.ends == ((20, 30), (5, 30))
    for _ in range(10):  # editing again and again never tilts it
        flat = flat.with_ends(*flat.ends)
    assert flat.ends == ((20, 30), (5, 30)) and validate_figure(PAGE, (flat,)) == []
    assert arrow_head_pt(0.5) == (6.0, 4.5) and arrow_head_pt(3)[0] == 12


def test_smallest_sizes_depend_on_the_kind():
    assert box("g", 0, 0, kind=ObjectType.GRAPH).resized(1, 1).width_mm == 5
    assert A.resized(0, 0).height_mm == 0.5
    assert box("l", 0, 0, kind=ObjectType.LINE).resized(0, 3).width_mm == STRAIGHT_MM


@pytest.mark.parametrize(
    ("change", "code"),
    [
        ({"line_width_pt": 0.0}, "invalid_line_width"),
        ({"line_width_pt": float("nan")}, "invalid_line_width"),
        ({"line_width_pt": 21.0}, "invalid_line_width"),
        ({"line_colour": "red"}, "invalid_colour"),
        ({"line_colour": ""}, "invalid_colour"),
        ({"fill_colour": "#12345"}, "invalid_colour"),
        ({"object_type": ObjectType.LINE, "fill_colour": "#123456"}, "invalid_colour"),
        ({"graph_id": "g"}, "broken_link"),
        ({"x_mm": 95}, "outside_page"),
    ],
)
def test_invalid_shapes(change, code):
    assert codes(dataclasses.replace(A, **change)) == [code]


def test_a_filled_shape_over_data_is_never_silent():
    graph = box("g", 0, 0, 50, 50, z=1, kind=ObjectType.GRAPH, graph_id="g1")
    above = box("r", 40, 40, 20, 10, z=2, fill_colour="#ffffff")
    assert codes(graph, above) == ["covers_content"]
    assert codes(graph, dataclasses.replace(above, fill_colour="")) == []
    assert codes(graph, dataclasses.replace(above, z_index=0)) == []
    assert codes(graph, dataclasses.replace(above, x_mm=50.0)) == []  # only touches it


def test_a_line_on_an_image_is_not_a_scale_bar():
    image = box("i", 0, 0, 50, 50, kind=ObjectType.IMAGE, asset_id="i1")
    bar = box("l", 10, 40, 20, STRAIGHT_MM, 1, ObjectType.LINE)
    assert "not a calibrated scale bar" in drawing_notes((image, bar))[0]
    assert drawing_notes((image, bar.moved_to(60, 40))) == () == drawing_notes((bar,))


def test_only_new_features_need_the_new_version():
    old = box("t", 1, 1, kind=ObjectType.TEXT, text="x", bold=True)
    assert figure_version((old,)) == 1
    assert old.properties() == {"text": "x", "font_size_pt": 8.0, "bold": True}
    for new in (A, dataclasses.replace(old, locked=True), dataclasses.replace(old, group_id="g")):
        assert figure_version((old, new)) == 2
    styled = box("s", 0, 0, kind=ObjectType.ARROW, line_width_pt=2.5, line_colour="#aa0000",
                 flip_x=True, locked=True, group_id="g")  # fmt: skip
    stored = json.loads(json.dumps(styled.properties()))
    assert FigureObject.added_properties(stored) == {
        "line_width_pt": 2.5, "line_colour": "#aa0000", "flip_x": True, "locked": True,
        "group_id": "g",
    }  # fmt: skip
    with pytest.raises(ValueError, match="rotation"):
        FigureObject.added_properties({**stored, "rotation": 30})
    assert PageSpec.from_dict(PAGE.to_dict(2)) == PAGE and PAGE.to_dict()["spec_version"] == 1
    assert all(w < h for w, h in PAGE_SIZES.values())


# --------------------------------------------------------------------- arranging
@pytest.mark.parametrize(
    ("edge", "expected"),
    [
        (Edge.LEFT, {"a": (10, 5), "b": (10, 20), "c": (10, 40)}),
        (Edge.RIGHT, {"a": (66, 5), "b": (56, 20), "c": (70, 40)}),
        (Edge.CENTRE, {"a": (38, 5), "b": (33, 20), "c": (40, 40)}),
        (Edge.TOP, {"a": (10, 5), "b": (30, 5), "c": (70, 5)}),
        (Edge.BOTTOM, {"a": (10, 42), "b": (30, 47), "c": (70, 40)}),
        (Edge.MIDDLE, {"a": (10, 23.5), "b": (30, 26), "c": (70, 22.5)}),
    ],
)
def test_align_to_the_outer_edges_of_the_selection(edge, expected):
    moved = align(ALL, {"a", "b", "c"}, edge, PAGE)
    assert places(moved) == expected
    assert [(o.width_mm, o.height_mm, o.z_index) for o in moved] == [
        (o.width_mm, o.height_mm, o.z_index) for o in ALL
    ]


def test_align_one_to_the_page_and_others_to_a_locked_one():
    assert places(align(ALL, {"b"}, Edge.CENTRE, PAGE))["b"] == (40, 20)
    assert places(align(ALL, {"b"}, Edge.BOTTOM, PAGE))["b"] == (30, 55)
    locked = set_locked(ALL, {"b"}, True)
    assert places(align(locked, {"a", "b", "c"}, Edge.LEFT, PAGE)) == {
        "a": (30, 5), "b": (30, 20), "c": (30, 40),
    }  # fmt: skip
    assert align(locked, {"b"}, Edge.LEFT, PAGE) == locked  # locked objects never move
    assert align(ALL, set(), Edge.LEFT, PAGE) == ALL


def test_distribute_makes_equal_gaps_and_keeps_the_ends():
    moved = distribute(ALL, {"a", "b", "c"}, Direction.HORIZONTAL)
    assert places(moved) == {"a": (10, 5), "b": (35, 20), "c": (70, 40)}  # gaps of 15
    moved = distribute((C, A, B), {"a", "b", "c"}, Direction.VERTICAL)
    assert places(moved) == {"a": (10, 5), "b": (30, 25), "c": (70, 40)}  # gaps of 10
    assert not can_distribute(ALL, {"a", "b"}) and distribute(ALL, {"a", "b"}, "vertical") == ALL
    assert not can_distribute(set_locked(ALL, {"b"}, True), {"a", "b", "c"})


def stack(objects):
    return "".join(o.object_id for o in sorted(objects, key=lambda o: o.z_index))


@pytest.mark.parametrize(
    ("ids", "order", "expected"),
    [
        ("a", Order.FRONT, "bcda"), ("d", Order.BACK, "dabc"), ("ab", Order.FRONT, "cdab"),
        ("cd", Order.BACK, "cdab"), ("a", Order.FORWARD, "bacd"), ("ab", Order.FORWARD, "cabd"),
        ("d", Order.FORWARD, "abcd"), ("cd", Order.FORWARD, "abcd"), ("bd", Order.FORWARD, "acbd"),
        ("d", Order.BACKWARD, "abdc"), ("cd", Order.BACKWARD, "acdb"),
        ("a", Order.BACKWARD, "abcd"),
    ],
)  # fmt: skip
def test_order(ids, order, expected):
    start = tuple(box(n, 0, 0, z=z) for n, z in zip("abcd", (-5, 3, 3, 90), strict=True))
    moved = reorder(start, set(ids), order)
    assert stack(moved) == expected and sorted(o.z_index for o in moved) == [0, 1, 2, 3]
    assert [o.object_id for o in moved] == list("abcd")


def test_a_group_acts_as_one_block():
    d = box("d", 80, 0, z=3)
    grouped = group((*ALL, d), {"a", "b"}, "g1")
    assert [o.group_id for o in grouped] == ["g1", "g1", None, None]
    assert not can_group(grouped, {"a", "b"}) and not can_group(grouped, {"c"})
    assert places(align(grouped, {"a"}, Edge.LEFT, PAGE))["b"] == (20, 20)  # both move by −10
    assert places(align(grouped, {"b", "c"}, Edge.RIGHT, PAGE)) == {
        "a": (36, 5), "b": (56, 20), "c": (70, 40), "d": (80, 0),
    }  # fmt: skip
    assert stack(reorder(grouped, {"a"}, Order.FRONT)) == "cdab"
    moved = distribute(grouped, {"a", "c", "d"}, Direction.HORIZONTAL)
    assert places(moved)["b"] == (30, 20) and places(moved)["c"] == (62, 40)
    assert [o.object_id for o in remove(grouped, {"b"})] == ["c", "d"]
    merged = group(grouped, {"a", "c"}, "g2")
    assert [o.group_id for o in merged] == ["g2", "g2", "g2", None]
    assert ungroup(merged, {"c"}) == (*ALL, d)


def test_locked_objects_are_left_alone():
    locked = set_locked(group(ALL, {"a", "b"}, "g1"), {"a"}, True)
    assert [o.locked for o in locked] == [True, True, False]  # the whole group
    assert remove(locked, {"a", "b", "c"}) == locked[:2]
    assert ungroup(locked, {"a"}) == locked
    assert not can_group(locked, {"a", "c"}) and group(locked, {"a", "c"}, "g2") == locked
    assert reorder(locked, {"a"}, Order.FRONT) == locked
    assert set_locked(locked, {"b"}, False)[0].locked is False


# --------------------------------------------------------------------- rendering
def pixels(shape, w=40.0, h=30.0, dpi=254):
    """The page at 10 pixels for each millimetre, as dark = True."""
    item = RenderItem(shape.x_mm, shape.y_mm, shape.width_mm, shape.height_mm, shape=shape)
    png = MatplotlibRenderer().png([item], w, h, dpi=dpi)
    return np.asarray(Image.open(io.BytesIO(png)).convert("L")) < 128


def extent(dark):
    rows, columns = np.where(dark.any(axis=1))[0], np.where(dark.any(axis=0))[0]
    return columns[0] / 10, (columns[-1] + 1) / 10, rows[0] / 10, (rows[-1] + 1) / 10


@pytest.mark.parametrize("kind", [ObjectType.RECTANGLE, ObjectType.ELLIPSE])
def test_outlines_stay_inside_their_size(kind):
    shape = box("s", 5, 8, 20, 10, kind=kind, line_width_pt=4.0)
    dark = pixels(shape)
    assert extent(dark) == pytest.approx((5, 25, 8, 18), abs=0.15)
    assert not dark[130, 150]  # not filled: what lies beneath stays visible
    assert pixels(dataclasses.replace(shape, fill_colour="#000000"))[130, 150]
    corner = dark[82, 52]
    assert corner == (kind is ObjectType.RECTANGLE)


def test_an_arrow_ends_exactly_at_its_point():
    arrow = box("s", 0, 0, kind=ObjectType.ARROW, line_width_pt=1.0)
    for start, end in (((5, 15), (30, 15)), ((30, 15), (5, 15))):
        dark = pixels(arrow.with_ends(start, end))
        assert extent(dark)[:2] == pytest.approx((5, 30), abs=0.15)
        high = dark.sum(axis=0)
        head = slice(285, 290) if end[0] == 30 else slice(60, 65)
        tail = slice(60, 65) if end[0] == 30 else slice(285, 290)
        assert high[head].mean() > 2 * high[tail].mean() > 0
    plain = pixels(
        dataclasses.replace(arrow, object_type=ObjectType.LINE).with_ends((5, 5), (5, 25))
    )
    assert plain.sum(axis=1).max() <= 5 and extent(plain)[2:] == pytest.approx((5, 25), abs=0.15)


def test_diagonals_run_the_way_they_are_stored():
    line = box("s", 0, 0, kind=ObjectType.LINE, line_width_pt=2.0)
    falling, rising = (pixels(line.with_ends(*e)) for e in (((5, 5), (35, 25)), ((5, 25), (35, 5))))
    assert falling[60:80, 60:90].any() and not falling[60:80, 310:340].any()
    assert rising[60:80, 310:340].any() and not rising[60:80, 60:90].any()


def test_bleed_holds_the_whole_drawing():
    """The editor draws each object alone; nothing of an arrow may be cut off there."""
    for width in (0.5, 3.0, 12.0):
        arrow = box("s", 0, 0, kind=ObjectType.ARROW, line_width_pt=width).with_ends(
            (0, 0), (20, 0)
        )
        bleed = arrow.bleed_mm
        dark = pixels(arrow.moved_to(bleed, bleed), 20 + 2 * bleed, 2 * bleed)
        assert dark.any()
        assert not dark[0].any() and not dark[-1].any() and not dark[:, 0].any()
        assert not dark[:, -1].any()
    assert A.bleed_mm == 0
