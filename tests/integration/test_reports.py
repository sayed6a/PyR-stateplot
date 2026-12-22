"""Reports on real projects: links, drafts, staleness, export, storage rules (M8, ADR-027)."""

from __future__ import annotations

import dataclasses
import json
import sqlite3

import pytest

from pyr_stateplot.application.dataset_service import DatasetService
from pyr_stateplot.application.ports import PicturePart, TablePart, TextPart, TextStyle
from pyr_stateplot.application.report_service import ReportService
from pyr_stateplot.bootstrap import services
from pyr_stateplot.domain.analysis import AnalysisMethod
from pyr_stateplot.domain.errors import (
    DuplicateReportNameError,
    ExportCancelledError,
    ExportFailedError,
    InvalidGraphicError,
    ProjectError,
    ReportError,
    ReportNotFoundError,
    UnacknowledgedWarningsError,
)
from pyr_stateplot.domain.figure import FigureObject, ObjectType, PageSpec
from pyr_stateplot.domain.graph import GraphType
from pyr_stateplot.domain.graph_model import AnalysisReference
from pyr_stateplot.domain.operations import (
    CellEdit,
    DeriveColumn,
    DeriveOperation,
    EditCells,
    MissingRepeats,
    RepeatSet,
    RepeatStatistic,
    SummariseRepeats,
    SummaryMeasure,
    UnitsFromColumns,
)
from pyr_stateplot.domain.report import BlockKind, ReportBlock, ReportSpec, replace_block
from pyr_stateplot.domain.result_tables import result_tables
from pyr_stateplot.infrastructure.rendering.report_renderer import MatplotlibReportRenderer
from pyr_stateplot.infrastructure.storage.checksums import sha256_file
from pyr_stateplot.infrastructure.storage.dataset_store import FileSystemDatasetStore
from pyr_stateplot.infrastructure.storage.report_store import FileSystemReportStore
from pyr_stateplot.shared.ids import new_id
from tests.fixtures.projects import fake_clock
from tests.integration.test_graphics import GraphProject
from tests.integration.test_m6_exit_gate import every_analysis
from tests.integration.test_migration_006 import analysis_service as stub_service
from tests.unit.test_report_pages import pdf_text


class ReportProject(GraphProject):
    def __init__(self, parent, data_files) -> None:
        super().__init__(parent, data_files)
        clock = fake_clock(40000)
        self.renderer = MatplotlibReportRenderer()
        self.reports = ReportService(
            lambda root: FileSystemReportStore(root, now=clock),
            self.graphs,
            self.figures,
            self.analyses,
            DatasetService(lambda root: FileSystemDatasetStore(root, now=clock)),
            self.renderer,
        )

    def execute(self, statement: str) -> None:
        """A change made past the application, as another program could make it."""
        conn = sqlite3.connect(self.session.root / "project.sqlite", autocommit=True)
        try:
            conn.execute("PRAGMA foreign_keys = ON")
            conn.execute(statement)
        finally:
            conn.close()

    def report_spec(self):
        return self.reports.spec_from_analysis(self.session, self.run.analysis_id, 1)

    def second_revision(self):
        """The same analysis run again with other settings, so its text is another one."""
        plan = self.analyses.plan_one_way_anova(
            self.session,
            self.run.configuration.experiment_id,
            self.version.dataset_version_id,
            alpha=0.01,
            variance_model="equal",
        )
        run = self.analyses.run(self.session, plan, name=self.run.name)
        assert (run.analysis_id, run.revision) == (self.run.analysis_id, 2)
        return run


@pytest.fixture
def project(tmp_path, data_files):
    p = ReportProject(tmp_path, data_files)
    yield p
    if not p.session.closed:
        p.session.close()


def codes(issues):
    return [i.code for i in issues]


def kinds(spec):
    return [str(b.kind) for b in spec.blocks]


def block_of(spec, kind):
    return next(b for b in spec.blocks if b.kind is kind)


def texts(resolved, style=TextStyle.BODY):
    return [p.text for p in resolved.parts if isinstance(p, TextPart) and p.style is style]


# ----------------------------------------------------------------------- content
def test_a_new_report_shows_the_stored_result_and_its_pictures(project):
    figure = project.figure()
    alone = project.graphs.save(project.session, "Bars", project.spec(GraphType.BAR))
    spec = project.report_spec()
    assert kinds(spec)[4:7] == ["figure", "graph", "tables"]
    # Two graphs are panels of the figure, so only the third is shown by itself.
    assert block_of(spec, BlockKind.FIGURE).figure_id == figure.figure_id
    assert [b.graph_id for b in spec.blocks if b.graph_id] == [alone.graph_id]
    resolved = project.reports.resolve(project.session, spec)
    assert resolved.issues == ()

    draft = project.analyses.manuscript_text(project.session, project.run)
    assert texts(resolved) == [draft.methods, draft.results]
    notes = texts(resolved, TextStyle.NOTE)
    assert sum(n.startswith("DRAFT, generated from") for n in notes) == 2
    assert sum("revision 1 · not scientifically reviewed" in n for n in notes) == 3
    assert texts(resolved, TextStyle.LIST) == ["\n".join(draft.author_items)]
    tables = [p for p in resolved.parts if isinstance(p, TablePart) and p.headers]
    stored = result_tables(project.run)
    assert [t.title for t in tables] == [f"Table {i}. {t.title}" for i, t in enumerate(stored, 1)]
    assert [t.rows for t in tables] == [
        tuple(tuple(text for text, _ in row) for row in t.rows) for t in stored
    ]
    pictures = [p for p in resolved.parts if isinstance(p, PicturePart)]
    assert [p.caption.split(".")[0] for p in pictures] == ["Figure 1", "Figure 2"]
    assert all(p.caption.endswith("[draft legend]") for p in pictures)
    assert (pictures[0].width_mm, pictures[0].height_mm) == (180.0, 95.0)


def test_the_reproducibility_block_names_every_source(project):
    project.figure()
    resolved = project.reports.resolve(project.session, project.report_spec())
    printed = {
        label: value
        for p in resolved.parts if isinstance(p, TablePart) and not p.headers
        for label, value in p.rows
    }  # fmt: skip
    version = project.version
    assert version.sha256 in printed["Reference, version 1"]
    assert version.raw_file.sha256 in printed["Original file (preserved)"]
    assert project.run.result_id in printed[f"{project.run.name}, revision 1"]
    assert {"Raw", "Means", "Figure 1", "Program", "Drawn with"} <= set(printed)
    [run] = resolved.lineage["analyses"].values()
    assert run["dataset_version_id"] == version.dataset_version_id and run["revision"] == 1
    assert set(resolved.lineage["datasets"]) == {version.dataset_version_id}
    assert {g["name"] for g in resolved.lineage["graphs"].values()} == {"Raw", "Means"}


def test_the_sources_of_an_edited_dataset_go_back_to_the_original_file(project):
    session, datasets = project.session, project.reports._datasets
    column = project.version.columns[2].column_id
    edited = datasets.transform(
        session,
        EditCells(project.version.dataset_version_id, (CellEdit(0, column, 12),), "typing error"),
    )
    ids = {c.name: c.column_id for c in edited.columns}
    graph = project.graphs.save(
        session, "Edited",
        project.graphs.spec_from_dataset(
            session, edited.dataset_version_id, ids["group"], ids["response"]
        ),
    )  # fmt: skip
    spec = ReportSpec("T", blocks=(
        ReportBlock("r", BlockKind.REPRODUCIBILITY),  # it lists what comes after it as well
        ReportBlock("g", BlockKind.GRAPH, graph_id=graph.graph_id),
    ))  # fmt: skip
    resolved = project.reports.resolve(session, spec)
    data = next(p for p in resolved.parts if isinstance(p, TablePart) and p.title == "Data")
    assert [r[0] for r in data.rows] == [
        "Reference, version 1", "Original file (preserved)", "Reference, version 2",
    ]  # fmt: skip
    assert "Cells edited from Reference version 1; reason: typing error" in data.rows[2][1]
    assert resolved.parts[0] == TextPart("T", TextStyle.TITLE)  # the block has its own place
    assert resolved.parts.index(data) < next(
        i for i, p in enumerate(resolved.parts) if isinstance(p, PicturePart)
    )


def test_the_sources_name_how_technical_repeats_were_summarised(project):
    session, datasets = project.session, project.reports._datasets
    version = project.version
    response = next(c for c in version.columns if c.name == "response")
    copy = datasets.transform(
        session,
        DeriveColumn(
            version.dataset_version_id, "response b", DeriveOperation.ADD, response.column_id,
            constant=0.0,
        ),
    )  # fmt: skip
    ids = {c.name: c.column_id for c in copy.columns}
    summarised = datasets.transform(
        session,
        SummariseRepeats(
            copy.dataset_version_id,
            (RepeatSet("response", (ids["response"], ids["response b"])),),
            RepeatStatistic.MEDIAN,
            MissingRepeats.REQUIRE_ALL,
        ),
    )
    ids = {c.name: c.column_id for c in summarised.columns}
    graph = project.graphs.save(
        session, "Summarised",
        project.graphs.spec_from_dataset(
            session, summarised.dataset_version_id, ids["group"], ids["response"]
        ),
    )  # fmt: skip
    spec = ReportSpec("T", blocks=(
        ReportBlock("g", BlockKind.GRAPH, graph_id=graph.graph_id),
        ReportBlock("r", BlockKind.REPRODUCIBILITY),
    ))  # fmt: skip
    resolved = project.reports.resolve(session, spec)
    data = next(p for p in resolved.parts if isinstance(p, TablePart) and p.title == "Data")
    made = dict(data.rows)["Reference, version 3"]
    assert "; Technical repeats summarised from Reference version 2; the median of" in made
    assert "(1 set(s) of 2 repeats)" in made
    assert "a unit with any repeat missing has no summary" in made


def test_the_sources_say_how_units_were_made_from_cells(project):
    session, datasets = project.session, project.reports._datasets
    version = project.version
    ids = {c.name: c.column_id for c in version.columns}
    made_version = datasets.transform(
        session,
        UnitsFromColumns(
            version.dataset_version_id, (ids["response"],), ("All",), (ids["group"],),
            "Unit", None, "Value", "Units",
        ),
    )  # fmt: skip
    ids = {c.name: c.column_id for c in made_version.columns}
    graph = project.graphs.save(
        session, "Units",
        project.graphs.spec_from_dataset(
            session, made_version.dataset_version_id, ids["group"], ids["Value"]
        ),
    )  # fmt: skip
    spec = ReportSpec("T", blocks=(
        ReportBlock("g", BlockKind.GRAPH, graph_id=graph.graph_id),
        ReportBlock("r", BlockKind.REPRODUCIBILITY),
    ))  # fmt: skip
    resolved = project.reports.resolve(session, spec)
    data = next(p for p in resolved.parts if isinstance(p, TablePart) and p.title == "Data")
    made = dict(data.rows)["Units, version 1"]
    assert "One row per unit from Reference version 1" in made
    assert "each filled cell made one unit; 0 blank cell(s) were not units" in made


def test_the_sources_say_each_column_was_one_unit_over_time(project, tmp_path):
    from tests.fixtures.demo import import_csv
    from tests.integration.test_measured_variables_design import write

    session, datasets = project.session, project.reports._datasets
    rows = ["0,0.05,0.06", "5,0.09,", "10,0.20,0.18"]
    plate = import_csv(session, write(tmp_path / "p.csv", "time_min,C1,T1", rows), "Plate")
    ids = {c.name: c.column_id for c in plate.columns}
    made_version = datasets.transform(
        session,
        UnitsFromColumns(
            plate.dataset_version_id, (ids["C1"], ids["T1"]), ("Control", "Treated"),
            (ids["time_min"],), "Culture", "Group", "OD", "Cultures", unit_per_column=True,
        ),
    )  # fmt: skip
    ids = {c.name: c.column_id for c in made_version.columns}
    graph = project.graphs.save(
        session, "Cultures",
        project.graphs.spec_from_dataset(
            session, made_version.dataset_version_id, ids["Group"], ids["OD"]
        ),
    )  # fmt: skip
    spec = ReportSpec("T", blocks=(
        ReportBlock("g", BlockKind.GRAPH, graph_id=graph.graph_id),
        ReportBlock("r", BlockKind.REPRODUCIBILITY),
    ))  # fmt: skip
    resolved = project.reports.resolve(session, spec)
    data = next(p for p in resolved.parts if isinstance(p, TablePart) and p.title == "Data")
    made = dict(data.rows)["Cultures, version 1"]
    assert "each value column made one unit, measured on every row" in made
    assert "1 missing reading(s) were left out, not filled in" in made
    assert "filled cell" not in made


def test_the_sources_say_which_summary_measure_was_used(project, tmp_path):
    from tests.fixtures.demo import import_csv
    from tests.integration.test_measured_variables_design import write
    from tests.integration.test_summary_measures import ROWS, operation

    session, datasets = project.session, project.reports._datasets
    curves = import_csv(session, write(tmp_path / "c.csv", "chick,day,diet,weight", ROWS), "C")
    made_version = datasets.transform(
        session, operation(curves, SummaryMeasure.AREA, note="planned before the study")
    )
    ids = {c.name: c.column_id for c in made_version.columns}
    graph = project.graphs.save(
        session, "AUC",
        project.graphs.spec_from_dataset(
            session, made_version.dataset_version_id, ids["diet"], ids["Weight summary"]
        ),
    )  # fmt: skip
    spec = ReportSpec("T", blocks=(
        ReportBlock("g", BlockKind.GRAPH, graph_id=graph.graph_id),
        ReportBlock("r", BlockKind.REPRODUCIBILITY),
    ))  # fmt: skip
    resolved = project.reports.resolve(session, spec)
    data = next(p for p in resolved.parts if isinstance(p, TablePart) and p.title == "Data")
    made = dict(data.rows)[f"{made_version.dataset_name}, version 1"]
    assert "4 rows × 4 columns; Summary measure per unit from C version 1; the area under" in made
    assert "; 1 unit(s) without a summary; reason: planned before the study" in made


def test_only_the_chosen_tables_are_shown_and_numbered(project):
    spec = project.report_spec()
    block = block_of(spec, BlockKind.TABLES)
    few = dataclasses.replace(block, tables=("groups", "comparisons"))
    resolved = project.reports.resolve(project.session, replace_block(spec, few))
    tables = [p.title for p in resolved.parts if isinstance(p, TablePart) and p.headers]
    assert tables == ["Table 1. Groups (experimental units)", "Table 2. Tukey HSD comparisons"]
    assert len(resolved.blocks[block.block_id].tables) == 5  # the others can still be chosen
    gone = dataclasses.replace(block, tables=("groups", "cells"))
    assert codes(project.reports.resolve(project.session, replace_block(spec, gone)).issues) == [
        "table_missing"
    ]


def test_every_analysis_family_can_be_reported(tmp_path):
    projects = services.create_project_service()
    projects.create_project(tmp_path / "All", "All")
    analyses, graphs = stub_service(), services.create_graph_service()
    reports = services.create_report_service(
        graphs, services.create_figure_service(graphs), analyses, services.create_dataset_service()
    )
    with projects.open_project(tmp_path / "All") as session:
        runs = every_analysis(session, tmp_path, analyses)
        assert {r.configuration.method for r in runs} >= {
            AnalysisMethod.WELCH_T, AnalysisMethod.PAIRED_T,
        }  # fmt: skip
        for run in runs:
            spec = reports.spec_from_analysis(session, run.analysis_id, 1)
            preview = reports.preview(session, spec, dpi=40)
            assert codes(preview.issues) == [] and preview.pages
            shown = [p.title for p in preview.resolved.parts if isinstance(p, TablePart)]
            assert len([t for t in shown if t.startswith("Table")]) == len(
                [t for t in result_tables(run) if t.rows]
            )


# ------------------------------------------------------------- drafts and revisions
def test_an_edited_draft_is_the_authors_and_outlives_a_new_revision(project):
    reports, session = project.reports, project.session
    spec = project.report_spec()
    block = block_of(spec, BlockKind.METHODS)
    draft = reports.resolve(session, spec).blocks[block.block_id].draft
    assert reports.edit_draft(block, draft, draft) == block  # unchanged text stays a draft
    mine = reports.edit_draft(block, draft, "We compared three groups.")
    assert reports.edit_draft(mine, draft, " ") == block  # no text: the draft again
    spec = replace_block(spec, mine)
    resolved = reports.resolve(session, spec)
    assert "We compared three groups." in texts(resolved) and draft not in texts(resolved)
    assert texts(resolved, TextStyle.LIST) == []  # the author has taken over the methods
    assert texts(resolved, TextStyle.NOTE)[1].startswith("Edited by the author")
    assert resolved.issues == ()

    project.second_revision()
    stale = reports.resolve(session, spec)
    assert codes(stale.issues) == ["stale_analysis"] * 3  # still the stored revision 1
    assert stale.blocks[block.block_id].newest_revision == 2
    assert stale.blocks[block.block_id].draft == draft

    one = reports.use_newest(session, spec, block_of(spec, BlockKind.RESULTS).block_id)
    assert [b.analysis.revision for b in one.blocks if b.analysis] == [1, 2, 1]
    newest = reports.use_newest(session, spec)
    assert [b.analysis.revision for b in newest.blocks if b.analysis] == [2, 2, 2]
    updated = reports.resolve(session, newest)
    assert codes(updated.issues) == ["edited_text_outdated"]  # its numbers may be old ones
    assert "We compared three groups." in texts(updated)
    now = updated.blocks[block.block_id].draft
    assert now != draft and "99% family-wise" in now
    # Editing on does not hide that the text came from the earlier draft; keeping it does.
    more = reports.edit_draft(block_of(newest, BlockKind.METHODS), now, "We compared 3 groups.")
    assert codes(reports.resolve(session, replace_block(newest, more)).issues) == [
        "edited_text_outdated"
    ]
    kept = replace_block(newest, reports.keep_text(more, now))
    assert reports.resolve(session, kept).issues == ()


def test_a_failed_run_is_no_newer_result(project):
    spec = project.report_spec()
    project.analyses._engine.behaviour = "fail"
    failed = project.second_revision()
    assert failed.result is None
    assert project.reports.resolve(project.session, spec).issues == ()
    assert project.reports.use_newest(project.session, spec) == spec
    assert [a[1] for a in project.reports.choices(project.session).analyses] == [1]
    with pytest.raises(InvalidGraphicError, match="no result to report"):
        project.reports.spec_from_analysis(project.session, failed.analysis_id, 2)


def test_stale_pictures_and_rejected_results_are_reported(project):
    project.figure()
    spec = project.report_spec()
    project.second_revision()
    issues = project.reports.resolve(project.session, reports_newest(project, spec)).issues
    assert codes(issues) == ["stale_analysis"] * 2  # the two graphs of the figure
    assert all(i.message.startswith("The figure Figure 1: ") for i in issues)
    project.execute("UPDATE analysis_revisions SET review_status = 'rejected'")
    assert "rejected_result" in codes(project.reports.resolve(project.session, spec).issues)


def reports_newest(project, spec):
    return project.reports.use_newest(project.session, spec)


def test_a_figure_with_objects_outside_its_page_would_cover_the_text(project):
    a, _ = project.two_graphs()
    outside = FigureObject(new_id(), ObjectType.GRAPH, 60, 5, 85, 75, graph_id=a.graph_id)
    figure = project.figures.save(project.session, "Wide", PageSpec(100, 90), [outside])
    spec = ReportSpec("T", blocks=(ReportBlock("f", BlockKind.FIGURE, figure_id=figure.figure_id),))
    resolved = project.reports.resolve(project.session, spec)
    assert codes(resolved.issues) == ["outside_page"]
    assert "would cover the text of the report" in resolved.issues[0].message
    assert not [p for p in resolved.parts if isinstance(p, PicturePart)]
    info = project.reports.save(project.session, "R", spec)
    with pytest.raises(InvalidGraphicError):
        project.reports.export(project.session, info.report_id, acknowledge_warnings=True)


def test_own_text_is_printed_as_written_and_odd_characters_are_named(project):
    text = "First $x_1$ line.\n\nSecond <b>line</b> & more."
    spec = ReportSpec("T", "A. Author", blocks=(
        ReportBlock("h", BlockKind.HEADING, text="Aims\nand scope"),
        ReportBlock("t", BlockKind.TEXT, text=text),
        ReportBlock("e", BlockKind.TEXT, text=" "),
    ))  # fmt: skip
    resolved = project.reports.resolve(project.session, spec)
    assert texts(resolved) == [text] and texts(resolved, TextStyle.HEADING) == ["Aims and scope"]
    assert texts(resolved, TextStyle.AUTHORS) == ["A. Author"]
    assert codes(resolved.issues) == ["empty_block"]
    strange = replace_block(spec, ReportBlock("e", BlockKind.TEXT, text="中文"))
    [issue] = project.reports.resolve(project.session, strange).issues
    assert issue.code == "unprintable_text" and "中 文" in issue.message


def test_characters_are_checked_in_the_names_of_files_too(tmp_path, data_files):
    renamed = tmp_path / "データ.csv"
    renamed.write_bytes(data_files["reference_groups.csv"].read_bytes())
    project = ReportProject(tmp_path, {**data_files, "reference_groups.csv": renamed})
    with project.session:
        spec = project.report_spec()
        resolved = project.reports.resolve(project.session, spec)
        assert codes(resolved.issues) == ["unprintable_text"]
        assert any(
            isinstance(p, TextPart) and p.text == "Points to check in this report"
            for p in resolved.parts
        )
        block = block_of(spec, BlockKind.REPRODUCIBILITY)
        without = dataclasses.replace(
            spec, blocks=tuple(b for b in spec.blocks if b.block_id != block.block_id)
        )
        assert project.reports.resolve(project.session, without).issues == ()


# -------------------------------------------------------------------------- store
def test_saving_keeps_names_links_and_the_full_history(project):
    project.figure()
    spec = project.report_spec()
    info = project.reports.save(project.session, " Growth ", spec)
    assert (info.name, info.revision) == ("Growth", 1)
    assert project.reports.get(project.session, info.report_id).spec == spec
    changed = dataclasses.replace(spec, title="Other", blocks=spec.blocks[::-1])
    again = project.reports.save(project.session, "Growth", changed, info.report_id)
    assert (again.revision, again.spec) == (2, changed)
    assert [r.report_id for r in project.reports.list(project.session)] == [info.report_id]
    with pytest.raises(DuplicateReportNameError):
        project.reports.save(project.session, "Growth", project.report_spec())
    with pytest.raises(ReportError, match="empty"):
        project.reports.save(project.session, " ", project.report_spec())
    with pytest.raises(ReportNotFoundError):
        project.reports.get(project.session, "nothing")
    with pytest.raises(ReportNotFoundError):
        project.reports.save(project.session, "Lost", project.report_spec(), "nothing")
    stored = project.rows(
        "SELECT event_type, event_payload_json FROM provenance_events "
        "WHERE object_type = 'report' ORDER BY rowid"
    )
    assert [r[0] for r in stored] == ["report.created", "report.updated"]
    assert json.loads(stored[0][1])["specification"] == spec.to_dict()  # revision 1 is kept


def test_a_report_stores_links_and_never_the_numbers(project):
    info = project.reports.save(project.session, "Growth", project.report_spec())
    rows = project.rows("SELECT properties_json, result_id FROM report_blocks ORDER BY position")
    assert len(rows) == len(info.spec.blocks)
    assert {r[1] for r in rows} == {None, project.run.result_id}
    for properties, result_id in rows:
        if result_id:
            assert json.loads(properties) == {"draft_sha256": None, "tables": [], "text": ""}


def test_blocks_with_wrong_links_are_refused(project):
    good = project.report_spec()
    other = AnalysisReference(project.run.analysis_id, 1, "other")
    wrong = dataclasses.replace(block_of(good, BlockKind.METHODS), analysis=other)
    with pytest.raises(InvalidGraphicError, match="another revision"):
        project.reports.save(project.session, "R", replace_block(good, wrong))
    for kind, link in (("graph", "graph_id"), ("figure", "figure_id")):
        missing = ReportBlock("b", BlockKind(kind), **{link: "nothing"})
        with pytest.raises(ProjectError, match="No " + kind):
            project.reports.save(project.session, "R", ReportSpec("T", blocks=(missing,)))
        shown = project.reports.resolve(project.session, ReportSpec("T", blocks=(missing,)))
        assert codes(shown.issues) == ["graphic_not_found"]  # shown, and it stops the export
    assert project.reports.list(project.session) == []


def test_the_database_itself_refuses_broken_links_and_changed_records(project):
    graph, _ = project.two_graphs()
    info = project.reports.save(project.session, "Growth", project.report_spec())
    project.reports.export(project.session, info.report_id)
    run = project.run
    insert = (
        "INSERT INTO report_blocks (block_id, report_id, position, kind, analysis_id, "
        "analysis_revision, result_id, graph_id, figure_id, properties_json) "
        f"VALUES ('x', '{info.report_id}', 99, "
    )
    good = f"'{run.analysis_id}', 1, '{run.result_id}'"
    for values, message in (
        ("'methods', NULL, NULL, NULL, NULL, NULL, '{}')", "linked to its source"),
        (f"'text', {good}, NULL, NULL, '{{}}')", "linked to its source"),
        ("'graph', NULL, NULL, NULL, NULL, NULL, '{}')", "linked to its source"),
        (f"'figure', NULL, NULL, NULL, '{graph.graph_id}', NULL, '{{}}')", "linked to its source"),
        (f"'methods', '{run.analysis_id}', 2, '{run.result_id}', NULL, NULL, '{{}}')",
         "does not belong"),
        (f"'methods', '{run.analysis_id}', NULL, '{run.result_id}', NULL, NULL, '{{}}')", "."),
        ("'graph', NULL, NULL, NULL, 'nothing', NULL, '{}')", "FOREIGN KEY"),
    ):  # fmt: skip
        with pytest.raises(sqlite3.IntegrityError, match=message):
            project.execute(insert + values)
    for statement, message in (
        ("UPDATE report_blocks SET position = position + 50", "replaced, not changed"),
        ("UPDATE report_exports SET sha256 = sha256", "immutable"),
        ("DELETE FROM report_exports", "cannot be deleted"),
        ("DELETE FROM reports", "FOREIGN KEY"),
    ):
        with pytest.raises(sqlite3.IntegrityError, match=message):
            project.execute(statement)


# ------------------------------------------------------------------------- export
def test_the_exported_pdf_is_recorded_and_described(project):
    project.figure()
    spec = project.report_spec()
    info = project.reports.save(project.session, "My report", spec)
    record = project.reports.export(project.session, info.report_id)
    path = project.session.root / record.relative_path
    assert record.relative_path.startswith("reports/exports/My_report_")
    assert (record.sha256, record.size_bytes) == (sha256_file(path), path.stat().st_size)
    assert project.reports.list_exports(project.session) == [record]
    text = "".join(pdf_text(path.read_bytes()).split())  # identifiers may be divided over lines
    for expected in ("DRAFT,generatedfrom", "Table1.", "Figure1.", project.run.result_id):
        assert expected in text
    described = json.loads(path.with_suffix(".json").read_text(encoding="utf-8"))
    assert described == record.metadata
    assert described["files"] == {path.name: record.sha256}
    assert described["specification"] == spec.to_dict()
    assert list(described["analyses"]) == [project.run.result_id]
    assert described["accepted_warnings"] == [] and described["pages"] == record.page_count
    [event] = project.rows(
        "SELECT event_payload_json FROM provenance_events WHERE event_type = 'report.exported'"
    )
    assert json.loads(event[0])["sha256"] == record.sha256
    second = project.reports.export(project.session, info.report_id)
    assert second.relative_path != record.relative_path and path.is_file()


def test_warnings_must_be_accepted_and_are_printed(project):
    info = project.reports.save(project.session, "Old", project.report_spec())
    project.second_revision()
    with pytest.raises(UnacknowledgedWarningsError) as caught:
        project.reports.export(project.session, info.report_id)
    assert codes(caught.value.issues) == ["stale_analysis"] * 3
    exports = project.session.root / "reports"
    assert not exports.exists()
    record = project.reports.export(project.session, info.report_id, acknowledge_warnings=True)
    assert [w["code"] for w in record.metadata["accepted_warnings"]] == ["stale_analysis"] * 3
    text = pdf_text((project.session.root / record.relative_path).read_bytes())
    assert "Points to check in this report" in text and "revision 2 is newer" in text


def test_an_empty_report_is_not_exported(project):
    info = project.reports.save(project.session, "Empty", ReportSpec("T"))
    with pytest.raises(InvalidGraphicError, match="no blocks"):
        project.reports.export(project.session, info.report_id, acknowledge_warnings=True)


@pytest.mark.parametrize("failure", ["incomplete", "disk", "cancel", "record"])
def test_a_failed_export_leaves_nothing_behind(project, monkeypatch, failure):
    info = project.reports.save(project.session, "R", project.report_spec())
    folder = project.session.root / "reports/exports"
    folder.mkdir(parents=True)
    (folder / "kept.pdf").write_bytes(b"mine")
    write, cancel, expected = project.renderer.write_pdf, None, ExportFailedError

    def incomplete(pages, width, height, path, **kwargs):
        write(pages, width, height, path, **kwargs)
        path.write_bytes(path.read_bytes()[:-100])

    def disk(pages, width, height, path, **kwargs):
        path.write_bytes(b"%PDF")
        raise OSError(28, "No space left on device")

    if failure == "incomplete":
        monkeypatch.setattr(project.renderer, "write_pdf", incomplete)
    elif failure == "disk":
        monkeypatch.setattr(project.renderer, "write_pdf", disk)
    elif failure == "cancel":
        cancel, expected = (lambda: True), ExportCancelledError
    else:

        def refuse(_self, _record):
            raise sqlite3.OperationalError("database is locked")

        monkeypatch.setattr(FileSystemReportStore, "record_export", refuse)
        expected = sqlite3.OperationalError
    with pytest.raises(expected):
        project.reports.export(project.session, info.report_id, cancel=cancel)
    assert [p.name for p in folder.iterdir()] == ["kept.pdf"]
    assert project.reports.list_exports(project.session) == []


def test_a_preview_draws_only_changed_pages_and_reports_what_does_not_fit(project, monkeypatch):
    project.figure()
    spec = project.report_spec()
    first = project.reports.preview(project.session, spec)
    drawn = []
    page_png = project.renderer.page_png
    monkeypatch.setattr(
        project.renderer, "page_png", lambda *a, **k: drawn.append(1) or page_png(*a, **k)
    )
    again = project.reports.preview(project.session, spec, previous=first)
    assert drawn == [] and again.pages == first.pages
    end = dataclasses.replace(spec, blocks=(*spec.blocks, ReportBlock("n", BlockKind.TEXT,
                                                                      text="The end")))  # fmt: skip
    project.reports.preview(project.session, end, previous=first)
    assert len(drawn) == 1 < len(first.pages)

    graph = project.graphs.get(project.session, block_graphs(project)[0])
    tall = dataclasses.replace(
        graph.spec, style=dataclasses.replace(graph.spec.style, height_mm=280)
    )
    saved = project.graphs.save(project.session, "Tall", tall)
    one = ReportSpec("T", blocks=(ReportBlock("g", BlockKind.GRAPH, graph_id=saved.graph_id),))
    shown = project.reports.preview(project.session, one)
    assert shown.pages == () and codes(shown.issues) == ["render_failed"]


def block_graphs(project):
    return [g.graph_id for g in project.graphs.list(project.session)]


def test_reports_survive_an_archive_and_a_closed_project_is_refused(project, tmp_path):
    info = project.reports.save(project.session, "Growth", project.report_spec())
    record = project.reports.export(project.session, info.report_id)
    archives = services.create_archive_service()
    archives.export(project.session, tmp_path / "a.zip")
    archives.import_archive(tmp_path / "a.zip", tmp_path / "Copy")
    copied = tmp_path / "Copy" / record.relative_path
    assert sha256_file(copied) == record.sha256 and copied.with_suffix(".json").is_file()
    projects = services.create_project_service()
    with projects.open_project(tmp_path / "Copy") as session:
        assert project.reports.get(session, info.report_id).spec == info.spec
        assert project.reports.list_exports(session) == [record]
    project.session.close()
    with pytest.raises(ProjectError):
        project.reports.list(project.session)
