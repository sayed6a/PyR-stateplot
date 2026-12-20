"""The end-to-end acceptance scenario of PRD v1.0 section 20, kept as a regression test.

Every step runs through the services the application itself uses, with the real R. The data
are synthetic (prototype_data/): three independent groups of six experimental units. The
numbers in the report are read back out of the exported PDF.
"""

from __future__ import annotations

import dataclasses
import json
import sqlite3
from pathlib import Path

import pytest

from pyr_stateplot.bootstrap import services
from pyr_stateplot.domain.analysis import ExecutionStatus, ReviewStatus
from pyr_stateplot.domain.dataset import (
    ColumnRole,
    ImportOptions,
    ImportRequest,
    MeasurementLevel,
    SourceFormat,
)
from pyr_stateplot.domain.errors import InvalidAnalysisError
from pyr_stateplot.domain.experiment import DatasetMapping, ValidationStatus
from pyr_stateplot.domain.graph import AnnotationKind, GraphType
from pyr_stateplot.domain.graphics import ExportFormat
from pyr_stateplot.domain.operations import ConditionOp, FilterRows, RowCondition
from pyr_stateplot.domain.project import Severity
from pyr_stateplot.domain.report import BlockKind
from pyr_stateplot.infrastructure.storage.checksums import sha256_file
from tests.fixtures.analysis import REAL_RSCRIPT
from tests.unit.test_report_pages import pdf_text

PROTOTYPE = Path(__file__).resolve().parents[2] / "prototype_data"
EXPECTED = json.loads((PROTOTYPE / "reference_groups_expected.json").read_text(encoding="utf-8"))

pytestmark = pytest.mark.skipif(REAL_RSCRIPT is None, reason="Rscript not on PATH: NOT RUN")


class Application:
    """The services as the desktop application makes them."""

    def __init__(self) -> None:
        self.projects = services.create_project_service()
        self.datasets = services.create_dataset_service()
        self.experiments = services.create_experiment_service()
        self.analyses = services.create_analysis_service()
        self.graphs = services.create_graph_service()
        self.figures = services.create_figure_service(self.graphs)
        self.reports = services.create_report_service(
            self.graphs, self.figures, self.analyses, self.datasets
        )
        self.archives = services.create_archive_service()


def import_groups(app, session, source, name, missing=()):
    """Steps 2 and 3: the file is read and the variables are described by the user."""
    options = ImportOptions(SourceFormat.DELIMITED, missing_tokens=missing)
    preview = app.datasets.preview_import(session, source, options)
    described = {
        "unit_id": {"role": ColumnRole.EXPERIMENTAL_UNIT_ID, "description": "One plant"},
        "group": {"role": ColumnRole.GROUP, "measurement_level": MeasurementLevel.NOMINAL},
        "response": {"role": ColumnRole.OUTCOME, "unit": "mm", "description": "Growth"},
    }
    columns = tuple(dataclasses.replace(c, **described[c.name]) for c in preview.suggested_specs())
    return app.datasets.import_dataset(
        session, ImportRequest(source, preview.options, columns, name, None, preview.sha256)
    )


def mapping_of(version):
    ids = {c.name: c.column_id for c in version.columns}
    return DatasetMapping(
        version.dataset_version_id, ids["unit_id"], (("group", ids["group"]),), (ids["response"],)
    )


def design_experiment(app, session, version):
    """Step 4: the units and the groups are declared, and their independence confirmed."""
    ids = {c.name: c.column_id for c in version.columns}
    proposal = app.experiments.propose_design(
        session, version.dataset_version_id, ids["unit_id"], ids["group"],
        name="Growth experiment", reference_level="Control",
    )  # fmt: skip
    design = dataclasses.replace(proposal.design, independence_confirmed=True)
    return app.experiments.create_experiment(session, design, mapping_of(version))


def squeezed(text):
    """Without spaces: long text and checksums are divided over lines on paper."""
    return "".join(text.split())


def stored_rows(root):
    conn = sqlite3.connect(root / "project.sqlite")
    try:
        names = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")]
        return {n: conn.execute(f"SELECT * FROM {n} ORDER BY 1").fetchall() for n in names}
    finally:
        conn.close()


def files_of(root):
    return {
        p.relative_to(root).as_posix(): sha256_file(p)
        for p in root.rglob("*")
        if p.is_file() and p.name != ".project.lock"
    }


def check_numbers(result):
    """Step 7: against the documented reference, within its documented tolerances."""
    p_tolerance = EXPECTED["tolerances"]["p_value_absolute"]
    tolerance = EXPECTED["tolerances"]["estimate_absolute"]
    anova = EXPECTED["anova"]
    assert result.test.statistic == pytest.approx(anova["f_statistic"], abs=tolerance)
    assert result.test.df_numerator == anova["df_between"]
    assert result.test.df_denominator == anova["df_within"]
    assert result.test.p_value == pytest.approx(anova["p_value"], abs=p_tolerance)
    assert (result.n_total, result.experimental_units, result.group_count) == (18, 18, 3)
    for group, expected in zip(result.group_summaries, EXPECTED["group_summaries"], strict=True):
        assert (group.group, group.n) == (expected["group"], expected["n"])
        assert group.mean == pytest.approx(expected["mean"], abs=tolerance)
        assert group.sd == pytest.approx(expected["sample_sd"], abs=tolerance)
    found = {frozenset((c.group_a, c.group_b)): c for c in result.comparisons}
    assert len(found) == len(EXPECTED["tukey_hsd"])
    for pair in EXPECTED["tukey_hsd"]:
        comparison = found[frozenset((pair["group_a"], pair["group_b"]))]
        assert abs(comparison.estimate) == pytest.approx(pair["mean_difference"], abs=tolerance)
        assert comparison.p_adjusted == pytest.approx(pair["adjusted_p_value"], abs=p_tolerance)


def test_the_complete_workflow_from_import_to_a_moved_project(tmp_path):
    app = Application()
    source = tmp_path / "lab" / "reference_groups.csv"
    source.parent.mkdir()
    source.write_bytes((PROTOTYPE / "reference_groups.csv").read_bytes())
    original = sha256_file(source)
    root = tmp_path / "Growth"

    # 1. Project folder and manifest.
    app.projects.create_project(root, "Growth")
    assert (root / "project.sqlite").is_file() and app.projects.inspect_project(root).ok

    with app.projects.open_project(root) as session:
        # 2-4. Import, variables, units and groups.
        version = import_groups(app, session, source, "Growth data")
        assert (version.row_count, version.raw_file.sha256) == (18, original)
        assert {c.name: c.unit for c in version.columns}["response"] == "mm"
        experiment = design_experiment(app, session, version)

        # 5. The data agree with the design.
        validation = app.experiments.validate(
            session, experiment.experiment_id, version.dataset_version_id
        )
        assert validation.validation.status is ValidationStatus.VALID

        # 6. Configure and run.
        plan = app.analyses.plan_one_way_anova(
            session, experiment.experiment_id, version.dataset_version_id, variance_model="equal"
        )
        assert plan.ready and plan.issues == ()
        run = app.analyses.run(session, plan, name="Growth by group")
        assert run.execution.status is ExecutionStatus.COMPLETED
        assert run.review_status is ReviewStatus.NOT_REVIEWED  # running is not approving

        # 7-8. Numbers, diagnostics and warnings.
        check_numbers(run.result)
        computed = [d for d in run.result.diagnostics if d.computed]
        assert computed and all(d.statistic is not None for d in computed)

        # 9-10. Two graphs; the annotations belong to the stored result.
        saved = {}
        for kind in (GraphType.STRIP, GraphType.MEAN_CI):
            spec = app.graphs.spec_from_analysis(session, run.analysis_id, run.revision, kind)
            saved[kind] = app.graphs.save(session, str(kind), spec)
        means = saved[GraphType.MEAN_CI].spec
        assert AnnotationKind.PAIRWISE_P in {a.kind for a in means.annotations}
        for graph in saved.values():
            assert graph.spec.analysis.result_id == run.result_id
            assert {a.reference for a in graph.spec.annotations} <= {graph.spec.analysis}

        # 11. Multi-panel figure.
        figure = app.figures.create_two_panel(
            session, "Figure 1", *(g.graph_id for g in saved.values()), title="Growth"
        )
        figure_files = app.figures.export(
            session, figure.figure_id, [ExportFormat.PDF, ExportFormat.TIFF],
            acknowledge_warnings=True,
        )  # fmt: skip
        assert len(figure_files) == 2

        # 12. Report with methods, results and figures.
        spec = app.reports.spec_from_analysis(session, run.analysis_id, run.revision)
        shown = [b.kind for b in spec.blocks]
        assert {
            BlockKind.METHODS, BlockKind.RESULTS, BlockKind.TABLES, BlockKind.FIGURE,
            BlockKind.REPRODUCIBILITY,
        } <= set(shown)  # fmt: skip
        assert app.reports.resolve(session, spec).issues == ()
        report = app.reports.save(session, "Growth report", spec)
        record = app.reports.export(session, report.report_id)
    printed = squeezed(pdf_text((root / record.relative_path).read_bytes()))
    for expected in (
        "F(2, 15) = 61, p < 0.001", "Tukey", "DRAFT, generated from", "not scientifically reviewed",
        "Figure 1.", run.result_id, original,
    ):  # fmt: skip
        assert squeezed(expected) in printed, expected

    # 13. Close and reopen. 14. Relationships, checksums and links.
    before_rows, before_files = stored_rows(root), files_of(root)
    assert before_rows["report_exports"] and before_rows["figure_objects"]

    def check_reopened(folder):
        assert app.projects.inspect_project(folder).issues == []
        with app.projects.open_project(folder) as session:
            again = app.analyses.get_run(session, run.analysis_id, run.revision)
            assert again.result == run.result and again.configuration == run.configuration
            assert app.datasets.get_version(session, version.dataset_version_id) == version
            assert {g.graph_id: g.spec for g in app.graphs.list(session)} == {
                g.graph_id: g.spec for g in saved.values()
            }
            assert app.figures.get(session, figure.figure_id).objects == figure.objects
            assert app.reports.get(session, report.report_id).spec == spec
            resolved = app.reports.resolve(session, spec)
            assert resolved.issues == ()
            [linked] = resolved.lineage["analyses"].values()
            assert linked["dataset_version_id"] == version.dataset_version_id
            assert app.reports.list_exports(session) == [record]
        for relative, sha in (
            (version.raw_file.relative_path, original),
            (version.relative_path, version.sha256),
            (record.relative_path, record.sha256),
            *((f.relative_path, f.sha256) for f in figure_files),
        ):
            assert sha256_file(folder / relative) == sha

    check_reopened(root)

    # 15. Portable archive, unpacked elsewhere and opened there.
    with app.projects.open_project(root) as session:
        app.archives.export(session, tmp_path / "Growth.zip")
    moved = tmp_path / "other computer" / "Growth"
    moved.parent.mkdir()
    app.archives.import_archive(tmp_path / "Growth.zip", moved)
    check_reopened(moved)

    # The analysis gives the same numbers when it is run again from the moved project.
    with app.projects.open_project(moved) as session:
        repeated = app.analyses.rerun(
            session, app.analyses.get_run(session, run.analysis_id, run.revision)
        )
        check_numbers(repeated.result)
        stale = app.reports.resolve(session, spec).issues
        assert {i.code for i in stale} == {"stale_analysis"}  # and the report says so

    # 16. Nothing was lost or altered: not the source, the project, nor the older revision.
    assert sha256_file(source) == original
    after_rows, after_files = stored_rows(root), files_of(root)
    for table, rows in before_rows.items():
        if table != "projects":  # holds the time it was last opened
            assert set(rows) <= set(after_rows[table]), table
    changed = {p for p, sha in before_files.items() if after_files.get(p) != sha}
    assert changed <= {"project.sqlite", "project.json", "manifest.json"}, changed


@pytest.mark.parametrize(
    ("name", "missing"),
    [("missing_response_blank.csv", ()), ("missing_response_token.csv", ("NA",))],
)
def test_a_missing_outcome_is_never_dropped_silently(tmp_path, data_files, name, missing):
    """The controlled missing-value cases of section 20: U04 has no response."""
    app = Application()
    root = tmp_path / "Missing"
    app.projects.create_project(root, "Missing")
    with app.projects.open_project(root) as session:
        version = import_groups(app, session, data_files[name], "Growth data", missing)
        assert version.row_count == 18  # the row is kept, and its value is missing
        experiment = design_experiment(app, session, version)
        link = (experiment.experiment_id, version.dataset_version_id)
        plan = app.analyses.plan_one_way_anova(session, *link, variance_model="equal")
        refused = [i.code for i in plan.issues if i.severity is Severity.ERROR]
        assert refused == ["missing_outcome"] and not plan.ready
        with pytest.raises(InvalidAnalysisError):
            app.analyses.run(session, plan)
        assert app.analyses.list_runs(session) == []

        # The researcher leaves the unit out, with a reason: a new version, the old one stays.
        outcome = next(c.column_id for c in version.columns if c.name == "response")
        complete = app.datasets.transform(
            session,
            FilterRows(
                version.dataset_version_id,
                (RowCondition(outcome, ConditionOp.IS_MISSING),),
                keep=False,
                note="Sample U04 was lost",
            ),
        )
        assert (complete.row_count, complete.version_number) == (17, 2)
        app.experiments.map_dataset(session, experiment.experiment_id, mapping_of(complete))
        app.experiments.validate(session, experiment.experiment_id, complete.dataset_version_id)
        plan = app.analyses.plan_one_way_anova(
            session, experiment.experiment_id, complete.dataset_version_id, variance_model="equal"
        )
        assert plan.ready
        run = app.analyses.run(session, plan)
        assert (run.result.n_total, run.result.group_summaries[0].n) == (17, 5)
        spec = app.reports.spec_from_analysis(session, run.analysis_id, 1)
        info = app.reports.save(session, "Report", spec)
        record = app.reports.export(session, info.report_id, acknowledge_warnings=True)
        assert app.datasets.get_version(session, version.dataset_version_id) == version
    printed = squeezed(pdf_text((root / record.relative_path).read_bytes()))
    assert squeezed("reason: Sample U04 was lost") in printed
    assert version.raw_file.sha256 in printed
