"""M6 exit gate: every graph type exports correctly, and every annotation belongs to one stored
revision, which is followed up when the analysis is run again (ADR-025)."""

from __future__ import annotations

import pytest

from pyr_stateplot.bootstrap import services
from pyr_stateplot.domain.analysis import AnalysisMethod
from pyr_stateplot.domain.errors import InvalidGraphicError, UnacknowledgedWarningsError
from pyr_stateplot.domain.figure import FigureObject, ObjectType, PageSpec
from pyr_stateplot.domain.graph import GraphType, linked_types, overall_test_text
from pyr_stateplot.domain.graph_model import LINKED_TYPES
from pyr_stateplot.domain.graph_xy import result_heading
from pyr_stateplot.domain.graphics import ExportFormat
from pyr_stateplot.shared.ids import new_id
from tests.fixtures.demo import import_csv
from tests.integration.test_comparison_service import independent, paired
from tests.integration.test_kruskal_service import validated
from tests.integration.test_migration_006 import analysis_service as stub_service
from tests.integration.test_two_way_service import crossed
from tests.integration.test_variables_service import plots


@pytest.fixture
def opened(tmp_path):
    projects = services.create_project_service()
    projects.create_project(tmp_path / "Gate", "Gate")
    with projects.open_project(tmp_path / "Gate") as session:
        yield session, stub_service(), services.create_graph_service()


def every_analysis(session, tmp_path, analyses):
    from tests.integration.test_descriptives_service import repeated

    """One stored result of each family that can be drawn. (One-way ANOVA: test_graphics.py.)"""
    two = independent(session, tmp_path)
    pairs = paired(session, tmp_path, drop_last=False)[:2]
    ranks = validated(session, tmp_path)
    factors = crossed(session, tmp_path)[:2]
    experiment, version, ids = plots(session, tmp_path)
    plans = (
        analyses.plan_comparison(session, *two, method=AnalysisMethod.WELCH_T),
        analyses.plan_comparison(session, *pairs, method=AnalysisMethod.PAIRED_T),
        analyses.plan_kruskal_wallis(session, *ranks),
        analyses.plan_two_way_anova(session, *factors),
        analyses.plan_correlation(session, experiment, version, ids["x"], ids["y"]),
        analyses.plan_linear_regression(session, experiment, version, ids["y"], [ids["x"]]),
        analyses.plan_descriptives(session, *repeated(session, tmp_path)),  # values over time
    )
    return [analyses.run(session, plan) for plan in plans]


def heading_of(run):
    xy = linked_types(run.configuration) == (GraphType.SCATTER,)
    return result_heading(run) if xy else overall_test_text(run)


def exports_all(session, graphs, graph_id, warnings=False):
    records = graphs.export(
        session, graph_id, list(ExportFormat), dpi=150, acknowledge_warnings=warnings
    )
    for record in records:  # export reads every file back; here: that the files are there
        path = session.root / record.relative_path
        assert path.stat().st_size == record.size_bytes > 0
    return {record.format for record in records} == set(ExportFormat)


def test_every_linked_graph_exports_and_follows_its_revision(opened, tmp_path):
    session, analyses, graphs = opened
    seen = set()
    for run in every_analysis(session, tmp_path, analyses):
        saved = []
        for kind in linked_types(run.configuration):
            spec = graphs.spec_from_analysis(session, run.analysis_id, 1, kind)
            info = graphs.save(session, f"{run.name} {kind}", spec)
            saved.append(info)
            seen.add(kind)
            resolved = graphs.resolve(session, info.spec)
            assert resolved.result.errors == [] and not resolved.stale
            assert {a.reference for a in spec.annotations} <= {spec.analysis}
            assert (spec.analysis.revision, spec.analysis.result_id) == (1, run.result_id)
            if spec.annotations:
                assert resolved.result.drawing.heading == heading_of(run)
            assert exports_all(session, graphs, info.graph_id)

        again = analyses.rerun(session, run)
        assert again.revision == 2
        for info in saved:
            stale = graphs.resolve(session, info.spec)
            assert stale.stale and stale.run.revision == 1  # old numbers, and it says so
            with pytest.raises(UnacknowledgedWarningsError) as caught:
                graphs.export(session, info.graph_id, [ExportFormat.PDF])
            assert "stale_analysis" in [i.code for i in caught.value.issues]
            fresh = graphs.use_revision(session, info.spec)
            assert fresh.analysis.result_id == again.result_id != run.result_id
            assert {a.reference for a in fresh.annotations} <= {fresh.analysis}
            graphs.save(session, info.name, fresh, info.graph_id)
            assert not graphs.resolve(session, fresh).stale
            assert graphs.export(session, info.graph_id, [ExportFormat.PDF])
    assert seen == set(LINKED_TYPES)


def expression(session, tmp_path):
    rows = [
        f"g{i},s{j},{i - j / 2},{i}-{j}" for i in range(4) for j in range(5) if (i, j) != (2, 3)
    ]
    source = tmp_path / "expression.csv"
    source.write_text("gene,sample,change,unit_id\n" + "\n".join(rows) + "\n", encoding="utf-8")
    version = import_csv(session, source, "Expression")
    return version.dataset_version_id, {c.name: c.column_id for c in version.columns}


def test_graphs_of_a_dataset_export_alone_and_together_on_a_page(opened, tmp_path):
    session, _, graphs = opened
    vid, ids = expression(session, tmp_path)
    gene, sample, value = ids["gene"], ids["sample"], ids["change"]
    made = []
    for kind, x, y, extra in (
        (GraphType.STRIP, gene, value, {}),
        (GraphType.BOX, sample, value, {}),
        (GraphType.HISTOGRAM, value, "", {}),
        (GraphType.HEATMAP, sample, gene, {"value_column_id": value}),
    ):
        spec = graphs.spec_from_dataset(session, vid, x, y, kind, **extra)
        info = graphs.save(session, str(kind), spec)
        assert graphs.get(session, info.graph_id).spec == spec
        resolved = graphs.resolve(session, spec)
        assert resolved.run is None and spec.annotations == ()
        assert exports_all(session, graphs, info.graph_id, warnings=bool(resolved.result.issues))
        made.append(info)
    heat = graphs.resolve(session, made[3].spec).result.drawing
    assert heat.ticks == ("s0", "s1", "s2", "s3", "s4") and heat.heat.cells[2][3] is None
    assert heat.heat.cells[1] == (1.0, 0.5, 0.0, -0.5, -1.0)
    counted = graphs.resolve(session, made[2].spec).result.drawing
    assert sum(b.count for b in counted.bins) == 19

    figures = services.create_figure_service(graphs)
    objects = [
        FigureObject(new_id(), ObjectType.GRAPH, 2 + 90 * (i % 2), 2 + 80 * (i // 2), 85, 75, i,
                     graph_id=info.graph_id)
        for i, info in enumerate(made)
    ]  # fmt: skip
    figure = figures.save(session, "All", PageSpec(180, 160), objects)
    records = figures.export(
        session, figure.figure_id, list(ExportFormat), dpi=150, acknowledge_warnings=True
    )
    assert len(records) == 4


def test_what_a_dataset_graph_refuses_at_the_start(opened, tmp_path):
    session, _, graphs = opened
    vid, ids = expression(session, tmp_path)
    for kind, x, y, value, message in (
        (GraphType.HISTOGRAM, ids["gene"], "", None, "does not hold numbers"),
        (GraphType.HEATMAP, ids["sample"], ids["gene"], None, "needs a column for its colours"),
        (GraphType.HEATMAP, ids["sample"], ids["gene"], ids["unit_id"], "does not hold numbers"),
        (GraphType.HEATMAP, ids["sample"], "nothing", ids["change"], "not in this dataset"),
    ):
        with pytest.raises(InvalidGraphicError, match=message):
            graphs.spec_from_dataset(session, vid, x, y, kind, value_column_id=value)


def test_heatmap_sides_keep_a_meaningful_order(opened, tmp_path):
    session, _, graphs = opened
    rows = [f"{day},{who},{day * 10}" for day in (10, 2, 1) for who in ("z", "a")]
    source = tmp_path / "days.csv"
    source.write_text("day,who,value\n" + "\n".join(rows) + "\n", encoding="utf-8")
    version = import_csv(session, source, "Days")
    ids = {c.name: c.column_id for c in version.columns}
    spec = graphs.spec_from_dataset(
        session, version.dataset_version_id, ids["day"], ids["who"], GraphType.HEATMAP,
        value_column_id=ids["value"],
    )  # fmt: skip
    assert spec.levels == ("1", "2", "10")  # numbers by size, not as text or as they appear
    assert spec.series_levels == ("z", "a")  # names as they first appear
