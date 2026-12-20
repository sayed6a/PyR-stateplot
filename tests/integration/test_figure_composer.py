"""Shapes, groups and locks in stored figures (M7, ADR-026)."""

from __future__ import annotations

import dataclasses
import json
import sqlite3

import numpy as np
import pytest
from PIL import Image

from pyr_stateplot.bootstrap import services
from pyr_stateplot.domain.errors import (
    DamagedRecordError,
    InvalidGraphicError,
    UnacknowledgedWarningsError,
)
from pyr_stateplot.domain.figure import FigureObject, ObjectType, PageSpec
from pyr_stateplot.domain.graph import GraphType
from pyr_stateplot.domain.graphics import ExportFormat
from tests.fixtures.demo import import_csv

PAGE = PageSpec(120, 80)


@pytest.fixture
def opened(tmp_path):
    projects = services.create_project_service()
    projects.create_project(tmp_path / "P", "P")
    with projects.open_project(tmp_path / "P") as session:
        yield session, services.create_figure_service(services.create_graph_service())


def shapes():
    place = {"width_mm": 30.0, "height_mm": 20.0}
    return (
        FigureObject("r", ObjectType.RECTANGLE, 5, 5, z_index=1, fill_colour="#ddeeff", **place),
        FigureObject("e", ObjectType.ELLIPSE, 40, 5, z_index=2, line_width_pt=2.0, group_id="g",
                     **place),
        FigureObject("l", ObjectType.LINE, 5, 40, z_index=3, flip_y=True, group_id="g", **place),
        FigureObject("a", ObjectType.ARROW, 40, 40, z_index=4, line_colour="#aa0000",
                     flip_x=True, locked=True, **place),
    )  # fmt: skip


def stored_version(session, figure_id):
    with sqlite3.connect(session.root / "project.sqlite") as conn:
        [row] = conn.execute(
            "SELECT page_configuration_json FROM figures WHERE figure_id = ?", (figure_id,)
        )
    conn.close()
    return json.loads(row[0])["spec_version"]


def test_every_setting_is_stored_and_exported(opened):
    session, figures = opened
    info = figures.save(session, "Shapes", PAGE, shapes())
    again = figures.get(session, info.figure_id)
    assert again.objects == shapes() and again.page == PAGE
    assert stored_version(session, info.figure_id) == 2
    records = figures.export(session, info.figure_id, list(ExportFormat), dpi=150)
    assert {r.format for r in records} == set(ExportFormat)
    svg = next(r for r in records if r.format is ExportFormat.SVG)
    text = (session.root / svg.relative_path).read_text(encoding="utf-8")
    assert "<image" not in text and "#ddeeff" in text and "#aa0000" in text  # vector shapes


def test_a_figure_without_new_features_stays_readable_by_earlier_builds(opened):
    session, figures = opened
    text = FigureObject("t", ObjectType.TEXT, 5, 5, 30, 6, text="Title")
    info = figures.save(session, "Text", PAGE, [text])
    assert stored_version(session, info.figure_id) == 1
    figures.save(session, "Text", PAGE, [dataclasses.replace(text, locked=True)], info.figure_id)
    assert stored_version(session, info.figure_id) == 2
    figures.save(session, "Text", PAGE, [text], info.figure_id)
    assert stored_version(session, info.figure_id) == 1


def test_covering_data_stops_the_export_until_accepted(opened, tmp_path):
    session, figures = opened
    source = tmp_path / "v.csv"
    rows = "\n".join(f"u{i},{g},{i}" for i, g in enumerate("aabb"))
    source.write_text(f"unit,group,value\n{rows}\n", encoding="utf-8")
    version = import_csv(session, source, "V")
    ids = {c.name: c.column_id for c in version.columns}
    graphs = services.create_graph_service()
    spec = graphs.spec_from_dataset(
        session, version.dataset_version_id, ids["group"], ids["value"], GraphType.STRIP
    )
    graph = graphs.save(session, "G", spec)
    cover = dataclasses.replace(shapes()[0], z_index=9)
    objects = [FigureObject("g", ObjectType.GRAPH, 0, 0, 80, 70, graph_id=graph.graph_id), cover]
    info = figures.save(session, "Covered", PAGE, objects)
    with pytest.raises(UnacknowledgedWarningsError) as caught:
        figures.export(session, info.figure_id, [ExportFormat.PDF])
    assert "covers_content" in [i.code for i in caught.value.issues]
    assert figures.export(session, info.figure_id, [ExportFormat.PDF], acknowledge_warnings=True)


def test_a_line_on_an_image_is_noted_in_the_figure_and_its_export(opened, tmp_path):
    session, figures = opened
    picture = tmp_path / "p.png"
    Image.fromarray(np.full((900, 900), 200, dtype=np.uint8)).save(picture)
    asset = figures.import_image(session, picture)
    objects = [
        FigureObject("i", ObjectType.IMAGE, 5, 5, 50, 50, asset_id=asset.asset_id),
        FigureObject("l", ObjectType.LINE, 10, 50, 20, 0.01, 1),
    ]
    info = figures.save(session, "Scale", PAGE, objects)
    resolved = figures.resolve(session, PAGE, objects)
    assert any("not a calibrated scale bar" in n for n in resolved.notes)
    [record] = figures.export(session, info.figure_id, [ExportFormat.PNG])
    with sqlite3.connect(session.root / "project.sqlite") as conn:
        [row] = conn.execute(
            "SELECT metadata_json FROM graphic_exports WHERE export_id = ?", (record.export_id,)
        )
    conn.close()
    assert "not a calibrated scale bar" in row[0]


def test_an_invalid_shape_is_not_saved(opened):
    session, figures = opened
    with pytest.raises(InvalidGraphicError, match="cannot be saved"):
        figures.save(session, "Bad", PAGE, [dataclasses.replace(shapes()[0], line_width_pt=-1)])
    assert figures.list(session) == []


def test_unknown_settings_are_refused_not_dropped(opened):
    """A figure from a later build must not lose settings when it is saved here."""
    session, figures = opened
    info = figures.save(session, "Later", PAGE, shapes())
    with sqlite3.connect(session.root / "project.sqlite") as conn:
        conn.execute(
            "UPDATE figure_objects SET properties_json = json_set(properties_json, '$.rotation', 5)"
        )
    conn.close()
    with pytest.raises(DamagedRecordError, match="rotation.*newer version"):
        figures.get(session, info.figure_id)
