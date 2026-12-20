"""Graphs of two-way, paired and rank-test results through the services (M6 slice 2)."""

from __future__ import annotations

import dataclasses

import pytest

from pyr_stateplot.bootstrap import services
from pyr_stateplot.domain.analysis import AnalysisMethod
from pyr_stateplot.domain.comparisons import MissingOutcomePolicy
from pyr_stateplot.domain.errors import InvalidGraphicError
from pyr_stateplot.domain.experiment import DatasetMapping
from pyr_stateplot.domain.graph import AnnotationKind, ErrorBar, GraphType, Palette
from pyr_stateplot.domain.graphics import ExportFormat
from tests.fixtures.demo import import_csv
from tests.integration.test_comparison_service import CTRL, independent, paired
from tests.integration.test_kruskal_service import validated
from tests.integration.test_migration_006 import analysis_service as stub_service
from tests.integration.test_two_way_service import crossed, crossed_values


@pytest.fixture
def opened(tmp_path):
    projects = services.create_project_service()
    projects.create_project(tmp_path / "P", "Group graphs")
    with projects.open_project(tmp_path / "P") as session:
        yield session, stub_service(), services.create_graph_service()


def column(session, version_id, name):
    version = services.create_dataset_service().get_version(session, version_id)
    return next(c.column_id for c in version.columns if c.name == name)


def test_two_way_graph_is_made_saved_swapped_and_exported(opened, tmp_path):
    session, analyses, graphs = opened
    experiment, version, _ = crossed(session, tmp_path)
    run = analyses.run(session, analyses.plan_two_way_anova(session, experiment, version))
    spec = graphs.spec_from_analysis(session, run.analysis_id, 1, GraphType.MEAN_CI)
    drug, light = (column(session, version, n) for n in ("drug", "light"))
    assert (spec.x_column_id, spec.series_column_id) == (drug, light)
    assert (spec.levels, spec.series_levels) == (("none", "drug"), ("dark", "light"))
    assert spec.axes.x_label == "drug" and spec.style.palette is Palette.OKABE_ITO
    assert spec.error_bar is ErrorBar.CI
    assert [a.kind for a in spec.annotations] == [AnnotationKind.OVERALL_TEST]
    drawing = graphs.resolve(session, spec).result.drawing
    values = crossed_values()
    assert {g.level: g.values for g in drawing.groups} == {
        f"{a} × {b}": tuple(v) for (a, b), v in values.items()
    }

    swapped = graphs.swap_factors(session, spec)
    assert (swapped.x_column_id, swapped.series_column_id) == (light, drug)
    assert (swapped.levels, swapped.series_levels) == (spec.series_levels, spec.levels)
    assert swapped.axes.x_label == "light"
    assert graphs.swap_factors(session, swapped) == spec
    named = dataclasses.replace(spec, axes=dataclasses.replace(spec.axes, x_label="Treatment"))
    assert graphs.swap_factors(session, named).axes.x_label == "Treatment"  # typed text is kept
    again = graphs.resolve(session, swapped).result.drawing
    assert {g.level: (g.values, g.centre) for g in again.groups} == {
        g.level: (g.values, g.centre) for g in drawing.groups
    }

    bars = dataclasses.replace(swapped, graph_type=GraphType.BAR)
    info = graphs.save(session, "Bars", bars)
    assert graphs.get(session, info.graph_id).spec == bars
    assert len(graphs.export(session, info.graph_id, list(ExportFormat), dpi=150)) == 4


def test_the_factor_with_many_levels_goes_along_the_axis(opened, tmp_path):
    session, analyses, graphs = opened
    doses = [f"d{i}" for i in range(5)]
    for other, fits in ((("none", "drug"), True), (tuple("abcde") + ("none",), False)):
        values = {
            (a, b): [1.0 + i + j, 2.5 + i, 3.0]
            for i, a in enumerate(other)
            for j, b in enumerate(("dark", *doses))
        }
        experiment, version, _ = crossed(session, tmp_path, values)
        run = analyses.run(session, analyses.plan_two_way_anova(session, experiment, version))
        if fits:
            spec = graphs.spec_from_analysis(session, run.analysis_id, 1, GraphType.BAR)
            assert len(spec.levels) == 6 and spec.series_levels == ("none", "drug")
            assert spec.axes.x_label == "light"
            assert graphs.resolve(session, spec).result.drawing is not None
        else:
            with pytest.raises(InvalidGraphicError, match="Both factors have more than 4"):
                graphs.spec_from_analysis(session, run.analysis_id, 1, GraphType.BAR)


def test_paired_result_shows_its_pairs_and_names_the_one_left_out(opened, tmp_path):
    session, analyses, graphs = opened
    experiment, version, before, after = paired(session, tmp_path)
    plan = analyses.plan_comparison(
        session, experiment, version, method=AnalysisMethod.PAIRED_T,
        missing_outcome_policy=MissingOutcomePolicy.EXCLUDE_INCOMPLETE_PAIRS,
    )  # fmt: skip
    run = analyses.run(session, plan)
    spec = graphs.spec_from_analysis(session, run.analysis_id, 1, GraphType.PAIRED)
    assert spec.series_column_id == column(session, version, "unit_id")
    assert spec.levels == ("before", "after")
    result = graphs.resolve(session, spec).result
    assert result.drawing.pairs == tuple(zip(before, after, strict=True))[:5]
    assert [i.code for i in result.issues] == ["incomplete_pairs"] and "M6" in (
        result.issues[0].message
    )
    info = graphs.save(session, "Pairs", spec)
    assert graphs.get(session, info.graph_id).spec == spec
    with pytest.raises(InvalidGraphicError, match="Check before exporting.*M6"):
        graphs.export(session, info.graph_id, [ExportFormat.PNG], dpi=150)
    with pytest.raises(InvalidGraphicError, match="two factors"):
        graphs.swap_factors(session, spec)


def test_matched_units_are_joined_by_their_pair_not_by_their_own_name(opened, tmp_path):
    session, analyses, graphs = opened
    rows = [
        f"{arm}{i},M{i},{drug},{i * i + extra}"
        for i in range(1, 5)
        for arm, drug, extra in (("B", "active", i), ("A", "placebo", 0))
    ]
    source = tmp_path / "matched.csv"
    source.write_text("unit_id,litter,drug,response\n" + "\n".join(rows) + "\n", encoding="utf-8")
    version = import_csv(session, source, "Matched")
    vid, ids = version.dataset_version_id, {c.name: c.column_id for c in version.columns}
    experiments = services.create_experiment_service()
    proposal = experiments.propose_paired_design(
        session, vid, ids["unit_id"], ids["drug"], name="Litters", pair_column_id=ids["litter"],
        reference_level="placebo", unit_type="animal",
    )  # fmt: skip
    design = dataclasses.replace(proposal.design, independence_confirmed=True)
    mapping = DatasetMapping(
        vid, ids["unit_id"], (("drug", ids["drug"]),), (ids["response"],), ids["litter"]
    )
    experiment = experiments.create_experiment(session, design, mapping).experiment_id
    plan = analyses.plan_comparison(session, experiment, vid, method=AnalysisMethod.PAIRED_T)
    run = analyses.run(session, plan)
    spec = graphs.spec_from_analysis(session, run.analysis_id, 1, GraphType.PAIRED)
    assert spec.series_column_id == ids["litter"] and spec.levels == ("placebo", "active")
    resolved = graphs.resolve(session, spec)
    assert resolved.result.drawing.pairs == ((1, 2), (4, 6), (9, 12), (16, 20))
    assert "one matched pair each (one animal under each condition)" in resolved.legend
    by_unit = dataclasses.replace(spec, series_column_id=ids["unit_id"])
    refused = [i.code for i in graphs.resolve(session, by_unit).result.errors]
    assert "column_mismatch" in refused


def test_paired_values_from_a_dataset(opened, tmp_path):
    session, _, graphs = opened
    _, version, before, after = paired(session, tmp_path, drop_last=False)
    unit, time, value = (column(session, version, n) for n in ("unit_id", "time", "response"))
    spec = graphs.spec_from_dataset(session, version, time, value, GraphType.PAIRED, unit)
    assert spec.analysis is None and spec.annotations == ()
    drawing = graphs.resolve(session, spec).result.drawing
    pairs = set(zip(before, after, strict=True))
    if spec.levels[0] == "after":
        pairs = {(b, a) for a, b in pairs}
    assert set(drawing.pairs) == pairs and drawing.heading is None
    with pytest.raises(InvalidGraphicError, match="which values are a pair"):
        graphs.spec_from_dataset(session, version, time, value, GraphType.PAIRED)
    with pytest.raises(InvalidGraphicError, match="need exactly two"):
        graphs.spec_from_dataset(session, version, unit, value, GraphType.PAIRED, time)
    for kind in (GraphType.BAR, GraphType.MEAN_CI):
        with pytest.raises(InvalidGraphicError, match="come from a stored analysis"):
            graphs.spec_from_dataset(session, version, time, value, kind)


def test_rank_test_and_bar_graphs_from_results(opened, tmp_path):
    session, analyses, graphs = opened
    experiment, version = validated(session, tmp_path)
    run = analyses.run(session, analyses.plan_kruskal_wallis(session, experiment, version))
    for kind in (GraphType.STRIP, GraphType.BOX):
        spec = graphs.spec_from_analysis(session, run.analysis_id, 1, kind)
        result = graphs.resolve(session, spec).result
        assert result.drawing.heading.startswith("H(2) = ") and len(result.drawing.brackets) == 3
    with pytest.raises(InvalidGraphicError, match="does not compare means") as refusal:
        graphs.spec_from_analysis(session, run.analysis_id, 1, GraphType.BAR)
    assert refusal.value.user_action == "Choose Individual values or Box plot."
    with pytest.raises(InvalidGraphicError, match="no pairs to join"):
        graphs.spec_from_analysis(session, run.analysis_id, 1, GraphType.PAIRED)

    two_groups = independent(session, tmp_path)
    run = analyses.run(
        session, analyses.plan_comparison(session, *two_groups, method=AnalysisMethod.WELCH_T)
    )
    spec = graphs.spec_from_analysis(session, run.analysis_id, 1, GraphType.BAR)
    drawing = graphs.resolve(session, spec).result.drawing
    assert drawing.groups[0].values == tuple(CTRL) and drawing.groups[0].centre is not None
    with pytest.raises(InvalidGraphicError, match="not two measured variables"):
        graphs.spec_from_analysis(session, run.analysis_id, 1, GraphType.SCATTER)
