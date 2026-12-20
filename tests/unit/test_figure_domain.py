"""Figure geometry: millimetres, validation and the two-panel layout."""

from __future__ import annotations

import itertools

import pytest

from pyr_stateplot.domain.figure import (
    FigureObject,
    ObjectType,
    PageSpec,
    two_panel_layout,
    validate_figure,
)
from pyr_stateplot.domain.graphics import MIN_SIZE_MM

PAGE = PageSpec(180, 95)
GRAPH = FigureObject("o1", ObjectType.GRAPH, 10, 10, 60, 50, graph_id="g1")


def codes(page, *objects):
    return [i.code for i in validate_figure(page, objects)]


def ids():
    counter = itertools.count()
    return lambda: f"id{next(counter)}"


def test_two_panel_layout_is_inside_the_page_equal_and_linked():
    objects = two_panel_layout(PAGE, "g1", "g2", "Title", ids())
    assert validate_figure(PAGE, objects) == []
    panels = [o for o in objects if o.object_type is ObjectType.GRAPH]
    assert [p.graph_id for p in panels] == ["g1", "g2"]
    assert (panels[0].width_mm, panels[0].height_mm) == (panels[1].width_mm, panels[1].height_mm)
    assert panels[0].x_mm + panels[0].width_mm < panels[1].x_mm
    labels = [o for o in objects if o.object_type is ObjectType.PANEL_LABEL]
    assert [(o.text, o.bold) for o in labels] == [("A", True), ("B", True)]
    assert [o.text for o in objects if o.object_type is ObjectType.TEXT] == ["Title"]
    assert len({o.object_id for o in objects}) == len(objects)
    untitled = two_panel_layout(PAGE, "g1", "g2", "", ids())
    assert len(untitled) == 4 and validate_figure(PAGE, untitled) == []


def test_move_and_resize_keep_identity_and_link():
    moved = GRAPH.moved_to(12.345, -3).resized(80, 1)
    assert (moved.x_mm, moved.y_mm, moved.width_mm) == (12.345, -3, 80)
    assert moved.height_mm == MIN_SIZE_MM
    assert (moved.object_id, moved.graph_id) == ("o1", "g1")


@pytest.mark.parametrize(
    ("change", "code"),
    [
        ({"graph_id": None}, "broken_link"),
        ({"asset_id": "i1"}, "broken_link"),
        ({"width_mm": 0}, "invalid_geometry"),
        ({"x_mm": float("nan")}, "invalid_geometry"),
        ({"x_mm": 150}, "outside_page"),
        ({"y_mm": -1}, "outside_page"),
    ],
)
def test_invalid_objects(change, code):
    assert codes(PAGE, FigureObject(**{**GRAPH.__dict__, **change})) == [code]


def test_page_and_text_checks():
    assert codes(PageSpec(0, 95)) == ["invalid_page"]
    assert codes(PAGE, GRAPH, GRAPH) == ["duplicate_object"]
    text = FigureObject("t", ObjectType.TEXT, 0, 0, 20, 5, text="x", font_size_pt=100)
    assert codes(PAGE, text) == ["invalid_font"]
    assert PageSpec.from_dict(PAGE.to_dict()) == PAGE
    with pytest.raises(ValueError, match="version"):
        PageSpec.from_dict({**PAGE.to_dict(), "spec_version": 9})
