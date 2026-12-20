"""Two-way ANOVA through the application service (M5 slice 2, ADR-021)."""

from __future__ import annotations

import dataclasses
import json
import random
import sqlite3
from pathlib import Path

import pytest

from pyr_stateplot.bootstrap import services
from pyr_stateplot.domain.analysis import AnalysisMethod, ExecutionStatus
from pyr_stateplot.domain.errors import InvalidAnalysisError, InvalidGraphicError
from pyr_stateplot.domain.experiment import DatasetMapping
from pyr_stateplot.domain.graph import GraphType
from pyr_stateplot.domain.two_way import SumsOfSquares, TwoWayConfiguration, TwoWayResult
from pyr_stateplot.interfaces.jsonl.views import run_view
from tests.fixtures.analysis import REAL_RSCRIPT
from tests.fixtures.demo import import_csv
from tests.fixtures.two_way_reference import Cells, reference
from tests.integration.test_comparison_service import codes, independent, paired
from tests.integration.test_migration_006 import analysis_service as stub_service

needs_r = pytest.mark.skipif(REAL_RSCRIPT is None, reason="Rscript not on PATH: NOT RUN")
SIZES = {("none", "dark"): 4, ("none", "light"): 3, ("drug", "dark"): 5, ("drug", "light"): 2}


def crossed_values(seed: int = 11) -> dict[tuple[str, str], list[float]]:
    rng = random.Random(seed)
    return {
        key: [round(rng.gauss(5 + i, 1), 3) for _ in range(n)]
        for i, (key, n) in enumerate(SIZES.items())
    }


@pytest.fixture
def project(tmp_path):
    projects = services.create_project_service()
    root = tmp_path / "Crossed"
    projects.create_project(root, "Crossed")
    return projects, root


def crossed(session, tmp_path, values=None, *, extra_rows=()):
    """Plants in a drug × light design, one row each (unbalanced: 4, 3, 5, 2)."""
    values = values or crossed_values()
    rows = []
    for (drug, light), vs in values.items():
        rows += [f"{drug}-{light}-{i},{drug},{light},{v}" for i, v in enumerate(vs)]
    rows += list(extra_rows)
    path = tmp_path / f"crossed{len(rows)}.csv"
    path.write_text("unit_id,drug,light,response\n" + "\n".join(rows) + "\n", encoding="utf-8")
    version = import_csv(session, path, f"Crossed {len(rows)}")
    ids = {c.name: c.column_id for c in version.columns}
    experiments = services.create_experiment_service()
    proposal = experiments.propose_two_factor_design(
        session, version.dataset_version_id, ids["unit_id"], (ids["drug"], ids["light"]),
        name=f"Drug and light {len(rows)}", unit_type="plant",
    )  # fmt: skip
    factors = tuple(
        dataclasses.replace(f, reference_level=ref)
        for f, ref in zip(proposal.design.factors, ("none", "dark"), strict=True)
    )
    design = dataclasses.replace(proposal.design, factors=factors, independence_confirmed=True)
    mapping = DatasetMapping(
        version.dataset_version_id, ids["unit_id"],
        (("drug", ids["drug"]), ("light", ids["light"])), (ids["response"],),
    )  # fmt: skip
    info = experiments.create_experiment(session, design, mapping)
    validation = experiments.validate(session, info.experiment_id, version.dataset_version_id)
    return info.experiment_id, version.dataset_version_id, validation


# -------------------------------------------------------------------- planning
def test_designs_that_are_not_two_factor_are_refused(project, tmp_path):
    projects, root = project
    analyses = stub_service()
    with projects.open_project(root) as session:
        two = independent(session, tmp_path)
        pairs = paired(session, tmp_path)[:2]
        for ids in (two, pairs):
            plan = analyses.plan_two_way_anova(session, *ids)
            assert "design_not_two_factor" in codes(plan)
            assert plan.data is None and plan.configuration is None and not plan.ready
            with pytest.raises(InvalidAnalysisError):
                analyses.run(session, plan)


def test_the_plan_orders_levels_by_reference_and_records_the_choice(project, tmp_path):
    projects, root = project
    analyses = stub_service()
    with projects.open_project(root) as session:
        experiment_id, version_id, validation = crossed(session, tmp_path)
        plan = analyses.plan_two_way_anova(
            session, experiment_id, version_id, sums_of_squares="type_iii", alpha=0.1
        )
    assert plan.ready, plan.issues
    config = plan.configuration
    assert isinstance(config, TwoWayConfiguration)
    assert (config.levels_a, config.levels_b) == (("none", "drug"), ("dark", "light"))
    assert config.sums_of_squares is SumsOfSquares.TYPE_III and config.alpha == 0.1
    assert len(plan.data.values) == sum(SIZES.values())


def test_a_combination_with_one_unit_is_refused_before_r(project, tmp_path):
    projects, root = project
    analyses = stub_service()
    values = crossed_values()
    values[("drug", "light")] = values[("drug", "light")][:1]
    with projects.open_project(root) as session:
        ids = crossed(session, tmp_path, values)[:2]
        plan = analyses.plan_two_way_anova(session, *ids)
    assert not plan.ready and plan.data is None
    refusal = next(i for i in plan.issues if i.severity.value == "error")
    assert "combination" in refusal.message.lower() and "drug × light" in refusal.message


def test_one_way_and_two_group_refusals_point_to_two_way_anova(project, tmp_path):
    projects, root = project
    analyses = stub_service()
    with projects.open_project(root) as session:
        ids = crossed(session, tmp_path)[:2]
        one_way = analyses.plan_one_way_anova(session, *ids)
        welch = analyses.plan_comparison(session, *ids, method=AnalysisMethod.WELCH_T)
    for plan, code in ((one_way, "design_not_one_way"), (welch, "design_not_two_groups")):
        issue = next(i for i in plan.issues if i.code == code)
        assert "Run Two-way ANOVA" in issue.user_action and "M5" not in issue.user_action


def test_two_way_results_are_not_drawn_as_one_factor_graphs(project, tmp_path):
    projects, root = project
    analyses = stub_service()
    with projects.open_project(root) as session:
        ids = crossed(session, tmp_path)[:2]
        run = analyses.run(session, analyses.plan_two_way_anova(session, *ids))
        assert isinstance(run.result, TwoWayResult)
        with pytest.raises(InvalidGraphicError, match="interaction"):
            services.create_graph_service().spec_from_analysis(
                session, run.analysis_id, 1, GraphType.BOX
            )


# ------------------------------------------------------------------ real R runs
@needs_r
def test_two_way_runs_persist_reopen_and_rerun(project, tmp_path):
    projects, root = project
    analyses = services.create_analysis_service()
    values = crossed_values()
    with projects.open_project(root) as session:
        ids = crossed(session, tmp_path, values)[:2]
        runs = {
            ss: analyses.run(
                session, analyses.plan_two_way_anova(session, *ids, sums_of_squares=ss)
            )
            for ss in SumsOfSquares
        }
        again = analyses.rerun(session, runs[SumsOfSquares.TYPE_II])
        again_iii = analyses.rerun(session, runs[SumsOfSquares.TYPE_III])
        text = analyses.manuscript_text(session, runs[SumsOfSquares.TYPE_II])
    cells = Cells(("none", "drug"), ("dark", "light"), values)
    for ss, run in runs.items():
        assert run.execution.status is ExecutionStatus.COMPLETED, run.execution.message
        ref = reference(cells, str(ss))
        for term in run.result.terms:
            assert term.f == pytest.approx(ref["terms"][term.term]["f"], rel=1e-9)
    type_ii = runs[SumsOfSquares.TYPE_II]
    assert type_ii.name == "Two-way ANOVA (Type II): Drug and light 14 · response"
    assert (again.analysis_id, again.revision) == (runs[SumsOfSquares.TYPE_II].analysis_id, 2)
    assert again.result == runs[SumsOfSquares.TYPE_II].result
    type_iii = runs[SumsOfSquares.TYPE_III]
    assert (again_iii.analysis_id, again_iii.revision) == (type_iii.analysis_id, 2)
    assert again_iii.configuration == type_iii.configuration
    assert again_iii.result == type_iii.result
    assert "Type II sums of squares" in text.methods and "plant" in text.methods
    assert "drug × light: F(1, 10) = " in text.results
    assert "significant" not in (text.methods + text.results).lower()
    assert "No pairwise comparisons were computed" in text.methods

    with projects.open_project(root) as session:
        reopened = analyses.list_runs(session)
    assert {type(r.configuration) for r in reopened} == {TwoWayConfiguration}
    stored = {(r.analysis_id, r.revision): r for r in reopened}
    for run in [*runs.values(), again, again_iii]:
        assert stored[(run.analysis_id, run.revision)].result == run.result
    conn = sqlite3.connect(Path(root) / "project.sqlite")
    try:
        rows = conn.execute("SELECT method_id, configuration_json FROM analysis_revisions")
        methods, configs = zip(*rows.fetchall(), strict=True)
    finally:
        conn.close()
    assert set(methods) == {"two_way_anova"}
    assert {json.loads(c)["family"] for c in configs} == {"two_way_anova"}

    view = run_view(runs[SumsOfSquares.TYPE_III])
    assert view["result"]["family"] == "two_way_anova"
    assert view["tables"][0]["title"].startswith("Two-way ANOVA (Type III sums of squares")
    assert [row[0] for row in view["tables"][0]["rows"]] == [
        "drug",
        "light",
        "drug × light",
        "Residual",
    ]
