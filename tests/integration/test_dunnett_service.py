"""Dunnett's comparisons with a control through the services (M5 slice 3, ADR-022)."""

from __future__ import annotations

import dataclasses

import pytest

from pyr_stateplot.bootstrap import services
from pyr_stateplot.domain.analysis import (
    Alternative,
    AnalysisConfiguration,
    ExecutionStatus,
    PostHocMethod,
    VarianceModel,
)
from pyr_stateplot.domain.errors import InvalidAnalysisError
from pyr_stateplot.domain.experiment import DatasetMapping
from pyr_stateplot.domain.graph import AnnotationKind, GraphType
from pyr_stateplot.interfaces.jsonl.views import run_view
from tests.fixtures.analysis import REAL_RSCRIPT
from tests.fixtures.demo import import_csv
from tests.integration.test_comparison_service import CTRL, TRT, independent, write
from tests.integration.test_migration_006 import analysis_service as stub_service

needs_r = pytest.mark.skipif(REAL_RSCRIPT is None, reason="Rscript not on PATH: NOT RUN")
LEVELS = ("ctrl", "trt", "extra")


@pytest.fixture
def project(tmp_path):
    projects = services.create_project_service()
    root = tmp_path / "Dunnett"
    projects.create_project(root, "Dunnett")
    return projects, root


def without_control(session, tmp_path):
    """Three groups whose design names no reference level."""
    rows = [f"{lv}{i},{lv},{v + k}" for k, lv in enumerate(LEVELS) for i, v in enumerate(CTRL)]
    source = write(tmp_path / "nocontrol.csv", "unit_id,group,response", rows)
    version = import_csv(session, source, "No control")
    ids = {c.name: c.column_id for c in version.columns}
    experiments = services.create_experiment_service()
    proposal = experiments.propose_design(
        session, version.dataset_version_id, ids["unit_id"], ids["group"],
        name="No control", reference_level=None, unit_type="plant",
    )  # fmt: skip
    design = dataclasses.replace(proposal.design, independence_confirmed=True)
    mapping = DatasetMapping(
        version.dataset_version_id, ids["unit_id"], (("group", ids["group"]),), (ids["response"],)
    )
    info = experiments.create_experiment(session, design, mapping)
    experiments.validate(session, info.experiment_id, version.dataset_version_id)
    return info.experiment_id, version.dataset_version_id


def validated(session, tmp_path):
    experiment, version = independent(session, tmp_path, levels=LEVELS)
    services.create_experiment_service().validate(session, experiment, version)
    return experiment, version


def test_dunnett_plans_against_the_declared_control(project, tmp_path):
    projects, root = project
    analyses = stub_service()
    with projects.open_project(root) as session:
        experiment, version = validated(session, tmp_path)
        plan = analyses.plan_one_way_anova(
            session, experiment, version, variance_model=VarianceModel.EQUAL,
            posthoc=PostHocMethod.DUNNETT,
        )  # fmt: skip
        assert plan.ready, plan.issues
        config = plan.configuration
        assert isinstance(config, AnalysisConfiguration) and config.dunnett
        assert config.levels[0] == config.reference_level == "ctrl"
        # the default for each test is unchanged
        default = analyses.plan_one_way_anova(session, experiment, version)
        assert default.configuration.posthoc is PostHocMethod.GAMES_HOWELL


def test_dunnett_is_refused_without_a_control(project, tmp_path):
    projects, root = project
    analyses = stub_service()
    with projects.open_project(root) as session:
        experiment, version = without_control(session, tmp_path)
        plan = analyses.plan_one_way_anova(
            session, experiment, version, variance_model=VarianceModel.EQUAL,
            posthoc=PostHocMethod.DUNNETT,
        )  # fmt: skip
        assert not plan.ready
        assert [i.code for i in plan.issues] == ["no_control"]
        with pytest.raises(InvalidAnalysisError, match="names no control"):
            analyses.run(session, plan)
        welch = analyses.plan_one_way_anova(
            session, experiment, version, variance_model=VarianceModel.WELCH,
            posthoc=PostHocMethod.DUNNETT,
        )  # fmt: skip
        assert "invalid_posthoc" in [i.code for i in welch.issues]


def test_one_sided_is_planned_for_dunnett_only(project, tmp_path):
    projects, root = project
    analyses = stub_service()
    with projects.open_project(root) as session:
        experiment, version = validated(session, tmp_path)
        plan = analyses.plan_one_way_anova(
            session, experiment, version, variance_model=VarianceModel.EQUAL,
            posthoc=PostHocMethod.DUNNETT, alternative="less",
        )  # fmt: skip
        assert plan.ready, plan.issues
        assert plan.configuration.alternative is Alternative.LESS
        tukey = analyses.plan_one_way_anova(
            session, experiment, version, variance_model=VarianceModel.EQUAL,
            posthoc=PostHocMethod.TUKEY_HSD, alternative=Alternative.GREATER,
        )  # fmt: skip
        assert not tukey.ready
        assert [i.code for i in tukey.issues] == ["one_sided_needs_dunnett"]
        with pytest.raises(InvalidAnalysisError, match="can be one-sided"):
            analyses.run(session, tukey)
        default = analyses.plan_one_way_anova(
            session, experiment, version, variance_model=VarianceModel.EQUAL,
            posthoc=PostHocMethod.DUNNETT,
        )  # fmt: skip
        assert default.configuration.alternative is Alternative.TWO_SIDED


@needs_r
def test_one_sided_runs_reruns_and_is_a_separate_analysis(project, tmp_path):
    projects, root = project
    analyses = services.create_analysis_service()
    with projects.open_project(root) as session:
        experiment, version = validated(session, tmp_path)

        def plan(alternative):
            return analyses.plan_one_way_anova(
                session, experiment, version, variance_model=VarianceModel.EQUAL,
                posthoc=PostHocMethod.DUNNETT, alternative=alternative,
            )  # fmt: skip

        two = analyses.run(session, plan(Alternative.TWO_SIDED))
        greater = analyses.run(session, plan(Alternative.GREATER))
        assert greater.execution.status is ExecutionStatus.COMPLETED, greater.execution.message
        assert greater.name.startswith("One-way ANOVA with Dunnett (one-sided, greater)")
        assert greater.analysis_id != two.analysis_id and greater.revision == 1
        assert all(
            c.ci_upper is None and c.ci_lower is not None for c in greater.result.comparisons
        )
        assert greater.result.model["dunnett"]["alternative"] == "greater"
        again = analyses.rerun(session, greater)
        assert again.revision == 2 and again.configuration == greater.configuration
        assert again.result.comparisons == greater.result.comparisons
        draft = analyses.manuscript_text(session, greater)
        assert "one-sided lower confidence limit" in draft.results

    with projects.open_project(root) as session:
        stored = analyses.get_run(session, greater.analysis_id, 1)
        assert stored.configuration.alternative is Alternative.GREATER
        assert stored.result == greater.result


@needs_r
def test_dunnett_runs_persists_reruns_and_reports(project, tmp_path):
    projects, root = project
    analyses = services.create_analysis_service()
    graphs = services.create_graph_service()
    with projects.open_project(root) as session:
        experiment, version = validated(session, tmp_path)
        plan = analyses.plan_one_way_anova(
            session, experiment, version, variance_model=VarianceModel.EQUAL,
            posthoc=PostHocMethod.DUNNETT,
        )  # fmt: skip
        run = analyses.run(session, plan)
        assert run.execution.status is ExecutionStatus.COMPLETED, run.execution.message
        assert run.name.startswith("One-way ANOVA with Dunnett")
        pairs = [(c.group_a, c.group_b) for c in run.result.comparisons]
        assert pairs == [("ctrl", "trt"), ("ctrl", "extra")]
        assert run.result.environment["packages"]["mvtnorm"]
        assert run.execution.runtime["packages"]["mvtnorm"]
        # the stored difference trt - ctrl is the difference of the stored means
        trt = next(c for c in run.result.comparisons if c.group_b == "trt")
        assert trt.estimate == pytest.approx(sum(TRT) / 10 - sum(CTRL) / 10, rel=1e-12)

        again = analyses.rerun(session, run)
        assert again.revision == 2 and again.configuration == run.configuration
        assert again.result.comparisons == run.result.comparisons
        assert again.result.model["dunnett"] == run.result.model["dunnett"]

        draft = analyses.manuscript_text(session, run)
        assert "Dunnett's two-sided comparisons" in draft.methods
        assert "Differences from ctrl" in draft.results

        spec = graphs.spec_from_analysis(session, run.analysis_id, 1, GraphType.MEAN_CI)
        drawn = [
            (a.group_a, a.group_b) for a in spec.annotations if a.kind is AnnotationKind.PAIRWISE_P
        ]
        assert drawn == pairs

        view = run_view(run)
        assert "Dunnett comparisons with the control (ctrl)" in [t["title"] for t in view["tables"]]

    with projects.open_project(root) as session:
        stored = analyses.get_run(session, run.analysis_id, 1)
        assert stored.configuration == run.configuration
        assert stored.result == run.result
