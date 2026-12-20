"""The Kruskal-Wallis test through the services (M5 slice 3, ADR-022): refusals by design,
running in R, persistence, rerun, draft text, the graph refusal and the JSON view."""

from __future__ import annotations

import pytest
from scipy import stats

from pyr_stateplot.bootstrap import services
from pyr_stateplot.domain.analysis import AnalysisMethod, ExecutionStatus
from pyr_stateplot.domain.errors import InvalidGraphicError
from pyr_stateplot.domain.graph import GraphType
from pyr_stateplot.domain.kruskal_wallis import KruskalWallisConfiguration, KruskalWallisResult
from pyr_stateplot.interfaces.jsonl.views import run_view
from tests.fixtures.analysis import REAL_RSCRIPT
from tests.integration.test_comparison_service import CTRL, TRT, independent, paired
from tests.integration.test_migration_006 import analysis_service as stub_service
from tests.integration.test_two_way_service import crossed

needs_r = pytest.mark.skipif(REAL_RSCRIPT is None, reason="Rscript not on PATH: NOT RUN")
THREE = ("ctrl", "trt", "extra")


@pytest.fixture
def project(tmp_path):
    projects = services.create_project_service()
    root = tmp_path / "Ranks"
    projects.create_project(root, "Ranks")
    return projects, root


def validated(session, tmp_path, levels=THREE):
    experiment, version = independent(session, tmp_path, levels=levels)
    services.create_experiment_service().validate(session, experiment, version)
    return experiment, version


def test_designs_other_than_three_independent_groups_are_refused(project, tmp_path):
    projects, root = project
    analyses = stub_service()
    experiments = services.create_experiment_service()
    with projects.open_project(root) as session:
        experiment, version = validated(session, tmp_path, levels=("ctrl", "trt"))
        plan = analyses.plan_kruskal_wallis(session, experiment, version)
        assert [i.code for i in plan.issues] == ["two_levels"] and not plan.ready
        assert "Mann–Whitney" in plan.issues[0].user_action

        experiment, version, _, _ = paired(session, tmp_path, drop_last=False)
        experiments.validate(session, experiment, version)
        plan = analyses.plan_kruskal_wallis(session, experiment, version)
        assert "design_not_one_way" in [i.code for i in plan.issues]
        assert plan.configuration is None and "Wilcoxon" in plan.issues[-1].user_action

        experiment, version, _ = crossed(session, tmp_path)
        plan = analyses.plan_kruskal_wallis(session, experiment, version)
        assert "design_not_one_way" in [i.code for i in plan.issues]
        assert "Two-way ANOVA" in plan.issues[-1].user_action


def test_mann_whitney_on_three_levels_points_to_kruskal_wallis(project, tmp_path):
    projects, root = project
    analyses = stub_service()
    with projects.open_project(root) as session:
        experiment, version = validated(session, tmp_path)
        plan = analyses.plan_comparison(
            session, experiment, version, method=AnalysisMethod.MANN_WHITNEY
        )
        issue = next(i for i in plan.issues if i.code == "not_two_levels")
        assert "Kruskal–Wallis" in issue.user_action
        welch = analyses.plan_comparison(
            session, experiment, version, method=AnalysisMethod.WELCH_T
        )
        issue = next(i for i in welch.issues if i.code == "not_two_levels")
        assert "one-way ANOVA" in issue.user_action


def test_a_stub_run_is_recorded_under_its_family(project, tmp_path):
    projects, root = project
    analyses = stub_service()
    with projects.open_project(root) as session:
        experiment, version = validated(session, tmp_path)
        plan = analyses.plan_kruskal_wallis(session, experiment, version)
        assert plan.ready, plan.issues
        run = analyses.run(session, plan)
        assert run.name.startswith("Kruskal–Wallis: ")
        assert isinstance(run.configuration, KruskalWallisConfiguration)
        assert isinstance(run.result, KruskalWallisResult)
    with projects.open_project(root) as session:
        stored = analyses.get_run(session, run.analysis_id, 1)
        assert stored.configuration == run.configuration and stored.result == run.result


@needs_r
def test_kruskal_wallis_runs_persists_reruns_and_reports(project, tmp_path):
    projects, root = project
    analyses = services.create_analysis_service()
    graphs = services.create_graph_service()
    with projects.open_project(root) as session:
        experiment, version = validated(session, tmp_path)
        run = analyses.run(session, analyses.plan_kruskal_wallis(session, experiment, version))
        assert run.execution.status is ExecutionStatus.COMPLETED, run.execution.message
        extra = [v + 1 for v in TRT]
        expected = stats.kruskal(CTRL, TRT, extra)
        assert run.result.test.statistic == pytest.approx(expected.statistic, rel=1e-12)
        assert run.result.test.p_value == pytest.approx(expected.pvalue, rel=1e-12)
        assert [(c.group_a, c.group_b) for c in run.result.comparisons] == [
            ("ctrl", "trt"), ("ctrl", "extra"), ("trt", "extra"),
        ]  # fmt: skip

        again = analyses.rerun(session, run)
        assert again.revision == 2 and again.result.test == run.result.test

        draft = analyses.manuscript_text(session, run)
        assert "Kruskal–Wallis test" in draft.methods and "plant" in draft.methods
        assert "Dunn's comparisons" in draft.results

        with pytest.raises(InvalidGraphicError, match="rank test"):
            graphs.spec_from_analysis(session, run.analysis_id, 1, GraphType.MEAN_CI)

        view = run_view(run)
        titles = [t["title"] for t in view["tables"]]
        assert titles[0].startswith("Kruskal–Wallis test") and len(titles) == 5
        assert view["result"]["family"] == "kruskal_wallis"
