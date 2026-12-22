"""Graphs and figures on real projects: links, staleness, save and reopen, exports."""

from __future__ import annotations

import dataclasses
import json
import os
import sqlite3
import subprocess
import sys
import textwrap
from pathlib import Path, PurePosixPath

import numpy as np
import pytest
from PIL import Image

from pyr_stateplot.application.figure_service import FigureService
from pyr_stateplot.application.graph_service import GraphService
from pyr_stateplot.domain.errors import (
    DuplicateGraphicNameError,
    ExportFailedError,
    GraphicNotFoundError,
    GraphicsError,
    InvalidGraphicError,
    ProjectError,
    ProjectIntegrityError,
    UnacknowledgedWarningsError,
)
from pyr_stateplot.domain.figure import FigureObject, ObjectType, PageSpec
from pyr_stateplot.domain.graph import AnnotationKind, AxisScale, AxisSpec, ErrorBar, GraphType
from pyr_stateplot.domain.graphics import ExportFormat
from pyr_stateplot.infrastructure.database.connection import connect
from pyr_stateplot.infrastructure.database.migrator import apply_migrations, load_migrations
from pyr_stateplot.infrastructure.rendering.matplotlib_renderer import MatplotlibRenderer
from pyr_stateplot.infrastructure.statistics.r_engine import REngine
from pyr_stateplot.infrastructure.storage.analysis_store import FileSystemAnalysisStore
from pyr_stateplot.infrastructure.storage.checksums import sha256_file
from pyr_stateplot.infrastructure.storage.dataset_store import FileSystemDatasetStore
from pyr_stateplot.infrastructure.storage.experiment_store import FileSystemExperimentStore
from pyr_stateplot.infrastructure.storage.graphics_store import FileSystemGraphicsStore
from tests.fixtures.analysis import REAL_RSCRIPT, StubEngine
from tests.fixtures.projects import DATABASE_FILE, fake_clock
from tests.integration.test_analysis_service import reference_plan, service_for
from tests.integration.test_experiments import DesignProject

SRC = Path(__file__).resolve().parents[2] / "src"
PDF_PNG = [ExportFormat.PDF, ExportFormat.PNG]
needs_r = pytest.mark.skipif(REAL_RSCRIPT is None, reason="Rscript not on PATH: NOT RUN")


class GraphProject(DesignProject):
    """The reference project with one analysis. The stub repeats the stored reference result."""

    def __init__(self, parent: Path, data_files, engine=None) -> None:
        super().__init__(parent)
        self.analyses = service_for(engine or StubEngine())
        _, self.version, plan = reference_plan(self, data_files, self.analyses)
        self.run = self.analyses.run(self.session, plan)
        clock = fake_clock(20000)
        self.renderer = MatplotlibRenderer()
        self.graphs = GraphService(
            lambda root: FileSystemGraphicsStore(root, now=clock),
            lambda root: FileSystemAnalysisStore(root, now=clock),
            lambda root: FileSystemExperimentStore(root, now=clock),
            lambda root: FileSystemDatasetStore(root, now=clock),
            self.renderer,
        )
        self.figures = FigureService(self.graphs)

    def spec(self, kind=GraphType.MEAN_CI, revision=1):
        return self.graphs.spec_from_analysis(self.session, self.run.analysis_id, revision, kind)

    def two_graphs(self):
        return (
            self.graphs.save(self.session, "Raw", self.spec(GraphType.STRIP)),
            self.graphs.save(self.session, "Means", self.spec()),
        )

    def figure(self, name="Figure 1", title="Reference study"):
        a, b = self.two_graphs()
        return self.figures.create_two_panel(
            self.session, name, a.graph_id, b.graph_id, title=title
        )


@pytest.fixture
def project(tmp_path, data_files):
    p = GraphProject(tmp_path, data_files)
    yield p
    if not p.session.closed:
        p.session.close()


# ------------------------------------------------------------------------ graphs
def test_graph_reads_the_stored_dataset_and_the_exact_result(project):
    spec = project.spec()
    assert spec.dataset_version_id == project.version.dataset_version_id
    assert spec.analysis.result_id == project.rows("SELECT result_id FROM analysis_results")[0][0]
    resolved = project.graphs.resolve(project.session, spec)
    assert resolved.result.issues == ()
    stored = {}
    for _, group, value in project.read_all(project.version):
        stored.setdefault(group, []).append(float(value))
    assert {g.level: list(g.values) for g in resolved.result.drawing.groups} == stored
    result = project.run.result
    assert [g.centre for g in resolved.result.drawing.groups] == [
        g.mean for g in result.group_summaries
    ]
    assert len(resolved.result.drawing.brackets) == len(result.comparisons)
    assert "Control n = 6" in resolved.legend and "Tukey HSD" in resolved.legend


def test_saved_graph_row_and_provenance(project):
    info = project.graphs.save(project.session, "  Means ", project.spec())
    assert (info.name, info.revision) == ("Means", 1)
    [row] = project.rows(
        "SELECT name, dataset_version_id, analysis_id, analysis_revision, result_id, "
        "configuration_json, renderer_json FROM graphs"
    )
    reference = info.spec.analysis
    assert row[:5] == (
        "Means", project.version.dataset_version_id, reference.analysis_id, 1, reference.result_id,
    )  # fmt: skip
    config = json.loads(row[5])
    assert config["analysis"]["result_id"] == reference.result_id
    assert all(a["result_id"] == reference.result_id for a in config["annotations"])
    assert not {"values", "p_value", "mean"} & set(config)  # no data or results are copied
    assert json.loads(row[6])["name"] == "matplotlib"
    again = project.graphs.save(
        project.session, "Means", dataclasses.replace(info.spec, show_points=False), info.graph_id
    )
    assert (again.graph_id, again.revision) == (info.graph_id, 2)
    events = [
        r[0]
        for r in project.rows(
            "SELECT event_type FROM provenance_events WHERE object_type = 'graph' ORDER BY rowid"
        )
    ]
    assert events == ["graph.created", "graph.updated"]
    assert project.projects.inspect_project(project.root).issues == []


def test_names_are_unique_and_not_empty(project):
    project.graphs.save(project.session, "Means", project.spec())
    with pytest.raises(DuplicateGraphicNameError):
        project.graphs.save(project.session, " Means", project.spec())
    with pytest.raises(GraphicsError, match="empty"):
        project.graphs.save(project.session, "  ", project.spec())


def test_graph_that_cannot_be_drawn_is_not_saved(project):
    bad = dataclasses.replace(project.spec(), levels=("Control", "Nowhere"))
    with pytest.raises(InvalidGraphicError):
        project.graphs.save(project.session, "Bad", bad)
    assert project.graphs.list(project.session) == []


def test_database_refuses_a_result_from_another_revision_or_dataset(project):
    info = project.graphs.save(project.session, "Means", project.spec())
    project.analyses.rerun(project.session, project.run)
    [(second,)] = project.rows("SELECT result_id FROM analysis_results WHERE analysis_revision = 2")
    conn = connect(project.root / DATABASE_FILE)
    try:
        for sql, value in (
            ("UPDATE graphs SET result_id = ?", second),
            ("UPDATE graphs SET analysis_revision = ?", 2),
        ):
            with pytest.raises(sqlite3.IntegrityError, match="does not belong"):
                conn.execute(sql + " WHERE graph_id = ?", (value, info.graph_id))
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("UPDATE graphs SET dataset_version_id = 'nope'")
    finally:
        conn.close()


def test_newer_result_makes_a_graph_stale_until_the_user_decides(project):
    info = project.graphs.save(project.session, "Means", project.spec())
    assert not project.graphs.resolve(project.session, info.spec).stale
    project.analyses.rerun(project.session, project.run)
    resolved = project.graphs.resolve(project.session, info.spec)
    assert resolved.stale and resolved.run.revision == 1 and resolved.latest_result_revision == 2

    with pytest.raises(UnacknowledgedWarningsError) as caught:
        project.graphs.export(project.session, info.graph_id, PDF_PNG)
    assert [i.code for i in caught.value.issues] == ["stale_analysis"]
    assert project.rows("SELECT COUNT(*) FROM graphic_exports") == [(0,)]
    assert not (project.root / "graphs/exports").exists()

    [record] = project.graphs.export(
        project.session, info.graph_id, [ExportFormat.PNG], acknowledge_warnings=True
    )
    assert record.metadata["accepted_warnings"][0]["code"] == "stale_analysis"
    assert record.metadata["analysis"]["revision"] == 1

    fresh = project.graphs.use_revision(project.session, info.spec)
    assert fresh.analysis.revision == 2 and fresh.analysis != info.spec.analysis
    assert {a.reference for a in fresh.annotations} == {fresh.analysis}
    saved = project.graphs.save(project.session, "Means", fresh, info.graph_id)
    assert not project.graphs.resolve(project.session, saved.spec).stale
    assert project.graphs.export(project.session, info.graph_id, [ExportFormat.PNG])


def test_failed_later_run_does_not_make_a_graph_stale(project, data_files):
    info = project.graphs.save(project.session, "Means", project.spec())
    failing = service_for(StubEngine("fail"))
    failing.rerun(project.session, project.run)
    assert not project.graphs.resolve(project.session, info.spec).stale
    with pytest.raises(InvalidGraphicError, match="no result"):
        project.spec(revision=2)


def test_graph_from_a_dataset_without_an_analysis(project):
    ids = {c.name: c.column_id for c in project.version.columns}
    spec = project.graphs.spec_from_dataset(
        project.session, project.version.dataset_version_id, ids["group"], ids["response"],
        GraphType.BOX,
    )  # fmt: skip
    assert spec.analysis is None and spec.levels == ("Control", "Treatment_A", "Treatment_B")
    info = project.graphs.save(project.session, "Box", spec)
    preview = project.graphs.preview(project.session, info.spec)
    assert preview.png.startswith(b"\x89PNG")
    assert "not necessarily independent" in preview.resolved.legend
    with pytest.raises(InvalidGraphicError, match="numbers"):
        project.graphs.spec_from_dataset(
            project.session, project.version.dataset_version_id, ids["response"], ids["group"]
        )


def test_damaged_dataset_is_never_drawn(project):
    info = project.graphs.save(project.session, "Means", project.spec())
    path = project.root / project.version.relative_path
    path.write_bytes(path.read_bytes()[:-1] + b"x")
    with pytest.raises(ProjectError, match="checksum"):
        project.graphs.preview(project.session, info.spec)


def test_preview_of_an_impossible_graph_explains_itself(project):
    spec = dataclasses.replace(project.spec(), axes=AxisSpec(y_scale=AxisScale.LOG10, y_min=-1.0))
    preview = project.graphs.preview(project.session, spec)
    assert preview.png is None and preview.resolved.result.errors[0].code == "log_limit"


# ----------------------------------------------------------------------- figures
def test_two_panel_figure_survives_moving_resizing_and_reopening(project):
    figure = project.figure()
    panels = [o for o in figure.objects if o.object_type is ObjectType.GRAPH]
    moved = panels[0].moved_to(7.123456789, 21.987654321).resized(81.25, 55.5)
    objects = [moved if o.object_id == moved.object_id else o for o in figure.objects]
    objects = [
        dataclasses.replace(o, text="New title") if o.object_type is ObjectType.TEXT else o
        for o in objects
    ]
    before = project.rows("SELECT configuration_json, revision FROM graphs ORDER BY graph_id")
    page = PageSpec(174.0, 100.0)
    saved = project.figures.save(project.session, "Figure 1", page, objects, figure.figure_id)
    assert saved.revision == 2
    project.session.close()

    project.session = project.projects.open_project(project.root)
    again = project.figures.get(project.session, figure.figure_id)
    assert again == saved
    assert again.page == page
    assert {o.object_id: o for o in again.objects} == {o.object_id: o for o in objects}
    assert [p.graph_id for p in panels] == [
        o.graph_id for o in again.objects if o.object_type is ObjectType.GRAPH
    ]
    # The graphs themselves are untouched by anything done to the figure.
    assert project.rows("SELECT configuration_json, revision FROM graphs ORDER BY graph_id") == (
        before
    )


def test_reopening_in_a_separate_process_gives_the_same_picture(project):
    figure = project.figure()
    expected = project.figures.preview(project.session, figure, dpi=80)
    project.session.close()
    code = textwrap.dedent(
        """
        import hashlib, sys
        from pathlib import Path
        from pyr_stateplot.bootstrap import services
        session = services.create_project_service().open_project(Path(sys.argv[1]))
        figures = services.create_figure_service(services.create_graph_service())
        [figure] = figures.list(session)
        png = figures.preview(session, figure, dpi=80)
        print(hashlib.sha256(png).hexdigest())
        session.close()
        """
    )
    done = subprocess.run(
        [sys.executable, "-c", code, str(project.root)],
        capture_output=True, text=True, timeout=120, env={**os.environ, "PYTHONPATH": str(SRC)},
    )  # fmt: skip
    assert done.returncode == 0, done.stderr
    import hashlib

    assert done.stdout.strip() == hashlib.sha256(expected).hexdigest()


def test_removed_objects_go_and_others_keep_their_identity(project):
    figure = project.figure()
    kept = [o for o in figure.objects if o.object_type is not ObjectType.TEXT]
    saved = project.figures.save(project.session, "Figure 1", figure.page, kept, figure.figure_id)
    assert {o.object_id for o in saved.objects} == {o.object_id for o in kept}


def test_an_object_cannot_be_taken_from_another_figure(project):
    first = project.figure()
    second = project.figures.save(project.session, "Figure 2", first.page, [], None)
    stolen = first.objects[0].moved_to(50, 50)
    project.figures.save(project.session, "Figure 2", first.page, [stolen], second.figure_id)
    again = project.figures.get(project.session, first.figure_id)
    assert again.objects == first.objects


def test_panels_must_point_at_existing_graphs(project):
    ghost = FigureObject("o", ObjectType.GRAPH, 5, 5, 60, 50, graph_id="missing")
    with pytest.raises(GraphicNotFoundError):
        project.figures.save(project.session, "F", PageSpec(), [ghost])
    assert project.figures.list(project.session) == []
    figure = project.figure()
    conn = connect(project.root / DATABASE_FILE)
    try:
        graph = figure.graph_ids()[0]
        with pytest.raises(sqlite3.IntegrityError):  # a graph in use cannot disappear
            conn.execute("DELETE FROM graphs WHERE graph_id = ?", (graph,))
        with pytest.raises(sqlite3.IntegrityError, match="linked"):
            conn.execute("UPDATE figure_objects SET graph_id = NULL WHERE object_type = 'graph'")
    finally:
        conn.close()


def test_editing_a_graph_updates_every_figure_that_shows_it(project):
    figure = project.figure()
    before = project.figures.preview(project.session, figure, dpi=80)
    info = project.graphs.get(project.session, figure.graph_ids()[1])
    project.graphs.save(
        project.session, info.name, dataclasses.replace(info.spec, error_bar=ErrorBar.SD),
        info.graph_id,
    )  # fmt: skip
    assert project.figures.preview(project.session, figure, dpi=80) != before
    legend = project.figures.resolve(project.session, figure.page, figure.objects).legend
    assert legend.startswith("(A) Points") and "(B) " in legend
    assert "standard deviation" in legend


def test_figure_export_writes_checked_recorded_files(project):
    figure = project.figure(name="My/figure: 1")
    records = project.figures.export(project.session, figure.figure_id, list(ExportFormat), dpi=300)
    assert [r.format for r in records] == list(ExportFormat)
    for r in records:
        path = project.root / r.relative_path
        assert path.parent == project.root / "figures/exports"
        assert sha256_file(path) == r.sha256 and path.stat().st_size == r.size_bytes
        assert project.renderer.check_export(path, r.format, 180, 95, 300) == []
        assert r.dpi == (300 if r.format.is_raster else None)
    with Image.open(project.root / records[1].relative_path) as image:
        assert image.size == pytest.approx((180 / 25.4 * 300, 95 / 25.4 * 300), abs=1)
    sidecar = (project.root / records[0].relative_path).with_suffix(".json")
    data = json.loads(sidecar.read_text(encoding="utf-8"))
    assert str(project.root) not in sidecar.read_text(encoding="utf-8")
    assert data["renderer"]["name"] == "matplotlib" and data["renderer"]["version"]
    assert set(data["graphs"]) == set(figure.graph_ids())
    for graph in data["graphs"].values():
        assert graph["dataset"]["sha256"] == project.version.sha256
        assert graph["analysis"]["revision"] == 1
        assert graph["analysis"]["review_status"] == "not_reviewed"
        assert any("not been scientifically reviewed" in n for n in graph["notes"])
    assert data["files"] == {Path(r.relative_path).name: r.sha256 for r in records}
    assert project.rows("SELECT COUNT(*) FROM graphic_exports") == [(4,)]
    more = project.figures.export(project.session, figure.figure_id, [ExportFormat.PDF])
    assert more[0].relative_path != records[0].relative_path  # nothing is overwritten
    # Exports can be made again, so losing one does not block the project.
    (project.root / records[0].relative_path).unlink()
    assert project.projects.inspect_project(project.root).issues == []


def test_stale_graph_stops_a_figure_export(project):
    figure = project.figure()
    project.analyses.rerun(project.session, project.run)
    with pytest.raises(UnacknowledgedWarningsError) as caught:
        project.figures.export(project.session, figure.figure_id, PDF_PNG)
    assert {i.code for i in caught.value.issues} == {"stale_analysis"}
    assert len(caught.value.issues) == 2 and "Means:" in str(caught.value)


def test_object_outside_the_page_needs_to_be_accepted(project):
    figure = project.figure()
    objects = [
        o.moved_to(120, o.y_mm) if o.object_type is ObjectType.GRAPH else o for o in figure.objects
    ]
    project.figures.save(project.session, figure.name, figure.page, objects, figure.figure_id)
    with pytest.raises(UnacknowledgedWarningsError, match="cut off"):
        project.figures.export(project.session, figure.figure_id, PDF_PNG)


def test_wrong_export_is_removed_and_not_recorded(project, monkeypatch):
    figure = project.figure()
    monkeypatch.setattr(project.renderer, "check_export", lambda *_a: ["wrong size"])
    with pytest.raises(ExportFailedError, match="wrong size"):
        project.figures.export(project.session, figure.figure_id, PDF_PNG)
    assert list((project.root / "figures/exports").iterdir()) == []
    assert project.rows("SELECT COUNT(*) FROM graphic_exports") == [(0,)]


def test_disk_error_during_export_is_reported_and_tidied(project, monkeypatch):
    figure = project.figure()

    def full(items, w, h, path, *args, **kwargs):
        path.write_bytes(b"partial")
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(project.renderer, "export", full)
    with pytest.raises(ExportFailedError, match="No space"):
        project.figures.export(project.session, figure.figure_id, PDF_PNG)
    assert list((project.root / "figures/exports").iterdir()) == []


def test_export_options_are_checked(project):
    figure = project.figure()
    for formats, dpi in (([], 300), (PDF_PNG, 10), (PDF_PNG, 100_000)):
        with pytest.raises(InvalidGraphicError):
            project.figures.export(project.session, figure.figure_id, formats, dpi=dpi)


# ------------------------------------------------------------------------ images
def make_image(path: Path, size=(40, 20)) -> Path:
    pixels = np.arange(size[0] * size[1], dtype=np.uint32) % 251
    Image.fromarray(pixels.astype(np.uint8).reshape(size[1], size[0])).save(path)
    return path


def with_image(project, figure, asset):
    image = FigureObject("img-1", ObjectType.IMAGE, 10, 10, 60, 30, 9, asset_id=asset.asset_id)
    return project.figures.save(
        project.session, figure.name, figure.page, [*figure.objects, image], figure.figure_id
    )


def test_image_is_copied_unchanged_registered_and_exported(project, tmp_path):
    source = make_image(tmp_path / "blot.png", (800, 400))
    asset = project.figures.import_image(project.session, source)
    stored = project.root / asset.relative_path
    assert stored.read_bytes() == source.read_bytes()
    assert (asset.width_px, asset.height_px, asset.name) == (800, 400, "blot.png")
    manifest = json.loads((project.root / "manifest.json").read_text())
    paths = [f["path"] for f in manifest["files"]]
    assert not [p for p in paths if "\\" in p]  # stored with forward slashes on every system
    assert {"figures/assets"} <= {str(PurePosixPath(p).parent) for p in paths}
    figure = with_image(project, project.figure(), asset)
    [record] = project.figures.export(project.session, figure.figure_id, [ExportFormat.PDF])
    assert record.metadata["raster_content_in_vector_files"] == ["blot.png"]
    assert b"/Subtype /Image" in (project.root / record.relative_path).read_bytes()


def test_low_resolution_image_is_a_warning(project, tmp_path):
    asset = project.figures.import_image(project.session, make_image(tmp_path / "small.png"))
    figure = with_image(project, project.figure(), asset)
    with pytest.raises(UnacknowledgedWarningsError, match="17 dpi"):
        project.figures.export(project.session, figure.figure_id, PDF_PNG)


def test_missing_or_changed_image_is_reported(project, tmp_path):
    asset = project.figures.import_image(
        project.session, make_image(tmp_path / "blot.png", (800, 400))
    )
    figure = with_image(project, project.figure(), asset)
    stored = project.root / asset.relative_path
    original = stored.read_bytes()
    stored.write_bytes(original + b"x")
    resolved = project.figures.resolve(project.session, figure.page, figure.objects)
    assert "checksum" in resolved.issues[0].message
    stored.unlink()
    with pytest.raises(InvalidGraphicError, match="missing"):
        project.figures.export(project.session, figure.figure_id, PDF_PNG)
    project.session.close()
    with pytest.raises(ProjectIntegrityError, match="missing"):
        project.projects.open_project(project.root)


def test_unsuitable_images_are_refused(project, tmp_path):
    fake = tmp_path / "fake.png"
    fake.write_bytes(b"not an image")
    with pytest.raises(GraphicsError, match="cannot be read"):
        project.figures.import_image(project.session, fake)
    with pytest.raises(GraphicsError, match="PNG or JPEG"):
        project.figures.import_image(project.session, make_image(tmp_path / "x.gif"))
    assert not (project.root / "figures/assets").exists() or not list(
        (project.root / "figures/assets").iterdir()
    )


# --------------------------------------------------------------------- upgrading
def test_migration_005_keeps_existing_rows(tmp_path):
    conn = connect(tmp_path / "project.sqlite")
    try:
        apply_migrations(conn, load_migrations()[:4], now=fake_clock())
        conn.execute("INSERT INTO projects VALUES ('p1', 'P', NULL, 't0', 't0')")
        conn.execute("INSERT INTO figures VALUES ('f1', 'p1', 'Old', '{}', 't0')")
        conn.execute(
            "INSERT INTO figure_objects (object_id, figure_id, object_type, x, y, width, height) "
            "VALUES ('o1', 'f1', 'text', 1, 2, 3, 4)"
        )
        assert apply_migrations(conn, now=fake_clock()) == [5, 6, 7, 8, 9, 10, 11, 12, 13]
        assert tuple(
            conn.execute(
                "SELECT x, y, width, height, graph_id, asset_id FROM figure_objects"
            ).fetchone()
        ) == (1, 2, 3, 4, None, None)
        assert tuple(conn.execute("SELECT name, revision FROM figures").fetchone()) == ("Old", 1)
        with pytest.raises(sqlite3.IntegrityError, match="linked"):
            conn.execute(
                "INSERT INTO figure_objects (object_id, figure_id, object_type, x, y, width, "
                "height) VALUES ('o2', 'f1', 'graph', 1, 2, 3, 4)"
            )
    finally:
        conn.close()


# ------------------------------------------------------------------------ real R
@needs_r
def test_graph_of_a_real_r_result(tmp_path, data_files):
    from scipy import stats

    project = GraphProject(tmp_path, data_files, REngine(Path(REAL_RSCRIPT)))
    try:
        resolved = project.graphs.resolve(project.session, project.spec())
        assert resolved.result.issues == ()
        for g in resolved.result.drawing.groups:
            values = np.array(g.values)
            expected = stats.t.interval(0.95, 5, values.mean(), stats.sem(values))
            assert (g.lower, g.upper) == pytest.approx(expected, rel=1e-12)
            assert g.centre == pytest.approx(values.mean(), rel=1e-12)
        heading = resolved.result.drawing.heading
        assert heading == "F(2, 15) = 61, p < 0.001"
        assert [a.kind for a in resolved.spec.annotations][0] is AnnotationKind.OVERALL_TEST
    finally:
        project.session.close()
