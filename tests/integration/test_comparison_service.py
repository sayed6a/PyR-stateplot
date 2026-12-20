"""Two-group comparisons through the services on real projects (M5, ADR-020): planning by
design, refusals, the incomplete-pair policy, running in R, persistence, reopening, rerun
and draft text."""

from __future__ import annotations

import dataclasses
import json
import sqlite3
from pathlib import Path

import pytest
from scipy import stats

from pyr_stateplot.bootstrap import services
from pyr_stateplot.domain.analysis import AnalysisMethod, ExecutionStatus
from pyr_stateplot.domain.comparisons import (
    ComparisonConfiguration,
    ComparisonResult,
    MissingOutcomePolicy,
)
from pyr_stateplot.domain.errors import InvalidAnalysisError
from pyr_stateplot.domain.experiment import DatasetMapping
from tests.fixtures.analysis import REAL_RSCRIPT
from tests.fixtures.demo import import_csv
from tests.integration.test_migration_006 import analysis_service as stub_service

needs_r = pytest.mark.skipif(REAL_RSCRIPT is None, reason="Rscript not on PATH: NOT RUN")
CTRL = [4.17, 5.58, 5.18, 6.11, 4.50, 4.61, 5.17, 4.53, 5.33, 5.14]
TRT = [4.81, 4.17, 4.41, 3.59, 5.87, 3.83, 6.03, 4.89, 4.32, 4.69]


def write(path: Path, header: str, rows: list[str]) -> Path:
    path.write_text("\n".join([header, *rows]) + "\n", encoding="utf-8")
    return path


@pytest.fixture
def project(tmp_path):
    projects = services.create_project_service()
    root = tmp_path / "Comparisons"
    projects.create_project(root, "Comparisons")
    return projects, root


def independent(session, tmp_path, levels=("ctrl", "trt")):
    """Ten units per level (three levels when asked), one row each."""
    values = {"ctrl": CTRL, "trt": TRT, "extra": [v + 1 for v in TRT]}
    rows = [f"{lv}{i},{lv},{v}" for lv in levels for i, v in enumerate(values[lv])]
    source = write(tmp_path / f"groups{len(levels)}.csv", "unit_id,group,response", rows)
    version = import_csv(session, source, f"Groups {len(levels)}")
    ids = {c.name: c.column_id for c in version.columns}
    experiments = services.create_experiment_service()
    proposal = experiments.propose_design(
        session, version.dataset_version_id, ids["unit_id"], ids["group"],
        name=f"Plants {len(levels)}", reference_level="ctrl", unit_type="plant",
    )  # fmt: skip
    design = dataclasses.replace(proposal.design, independence_confirmed=True)
    mapping = DatasetMapping(
        version.dataset_version_id, ids["unit_id"], (("group", ids["group"]),), (ids["response"],)
    )
    info = experiments.create_experiment(session, design, mapping)
    return info.experiment_id, version.dataset_version_id


def paired(session, tmp_path, *, drop_last=True):
    """Six mice measured before and after; M6 lost its 'after' value when asked."""
    before = [10.1, 11.4, 9.8, 12.0, 10.7, 11.1]
    after = [11.0, 12.9, 10.2, 13.4, 10.6, 12.5]
    rows = []
    for i, (b, a) in enumerate(zip(before, after, strict=True), start=1):
        rows.append(f"M{i},before,{b}")
        if not (drop_last and i == 6):
            rows.append(f"M{i},after,{a}")
    source = write(tmp_path / "paired.csv", "unit_id,time,response", rows)
    version = import_csv(session, source, "Paired")
    ids = {c.name: c.column_id for c in version.columns}
    experiments = services.create_experiment_service()
    proposal = experiments.propose_paired_design(
        session, version.dataset_version_id, ids["unit_id"], ids["time"], name="Before/after",
        expected_levels=["before", "after"], reference_level="before",
    )  # fmt: skip
    design = dataclasses.replace(proposal.design, independence_confirmed=True)
    mapping = DatasetMapping(
        version.dataset_version_id, ids["unit_id"], (("time", ids["time"]),), (ids["response"],)
    )
    info = experiments.create_experiment(session, design, mapping)
    return info.experiment_id, version.dataset_version_id, before, after


def codes(plan) -> list[str]:
    return [i.code for i in plan.issues]


# -------------------------------------------------------------------- refusals
def test_methods_that_do_not_suit_the_design_are_refused(project, tmp_path):
    projects, root = project
    analyses = stub_service()
    with projects.open_project(root) as session:
        two = independent(session, tmp_path)
        three = independent(session, tmp_path, ("ctrl", "trt", "extra"))
        pairs = paired(session, tmp_path)[:2]
        plan = analyses.plan_comparison(session, *two, method=AnalysisMethod.PAIRED_T)
        assert "design_not_paired" in codes(plan) and plan.data is None
        plan = analyses.plan_comparison(session, *three, method=AnalysisMethod.WELCH_T)
        assert "not_two_levels" in codes(plan) and "one-way ANOVA" in plan.issues[-1].user_action
        plan = analyses.plan_comparison(session, *pairs, method=AnalysisMethod.MANN_WHITNEY)
        assert "design_not_independent" in codes(plan)
        plan = analyses.plan_one_way_anova(session, *pairs)
        refusal = next(i for i in plan.issues if i.code == "design_not_one_way")
        assert "paired t-test" in refusal.user_action and "M5" not in refusal.user_action
        plan = analyses.plan_comparison(
            session, *two, method=AnalysisMethod.WELCH_T,
            missing_outcome_policy=MissingOutcomePolicy.EXCLUDE_INCOMPLETE_PAIRS,
        )  # fmt: skip
        assert "unsupported_missing_policy" in codes(plan) and not plan.ready
        with pytest.raises(InvalidAnalysisError):
            analyses.run(session, plan)


def test_incomplete_pairs_are_refused_by_default_and_excluded_only_when_chosen(project, tmp_path):
    projects, root = project
    analyses = stub_service()
    with projects.open_project(root) as session:
        experiment_id, version_id, _, _ = paired(session, tmp_path)
        plan = analyses.plan_comparison(
            session, experiment_id, version_id, method=AnalysisMethod.PAIRED_T
        )
        assert "incomplete_pairs" in codes(plan) and not plan.ready
        plan = analyses.plan_comparison(
            session, experiment_id, version_id, method=AnalysisMethod.PAIRED_T,
            missing_outcome_policy="exclude_incomplete_pairs",
        )  # fmt: skip
        assert plan.ready and plan.data.excluded_pairs == ("M6",)
        assert len(plan.data.pair_ids) == 5
        run = analyses.run(session, plan)
        assert run.configuration.missing_outcome_policy is (
            MissingOutcomePolicy.EXCLUDE_INCOMPLETE_PAIRS
        )


# ------------------------------------------------------------------ real R runs
@needs_r
def test_two_sample_comparisons_run_persist_and_reopen(project, tmp_path):
    projects, root = project
    analyses = services.create_analysis_service()
    with projects.open_project(root) as session:
        ids = independent(session, tmp_path)
        runs = {}
        for method in (
            AnalysisMethod.WELCH_T, AnalysisMethod.STUDENT_T, AnalysisMethod.MANN_WHITNEY
        ):  # fmt: skip
            plan = analyses.plan_comparison(session, *ids, method=method)
            assert plan.ready, plan.issues
            runs[method] = analyses.run(session, plan)
        text = analyses.manuscript_text(session, runs[AnalysisMethod.WELCH_T])
    welch = runs[AnalysisMethod.WELCH_T]
    assert welch.name == "Welch's t-test: Plants 2 · response"
    assert welch.execution.status is ExecutionStatus.COMPLETED
    ref = stats.ttest_ind(TRT, CTRL, equal_var=False)
    assert welch.result.test.statistic == pytest.approx(ref.statistic, rel=1e-10)
    assert welch.result.test.p_value == pytest.approx(ref.pvalue, rel=1e-9)
    assert runs[AnalysisMethod.MANN_WHITNEY].execution.status is (
        ExecutionStatus.COMPLETED_WITH_WARNINGS  # 4.17 appears in both groups: ties
    )
    assert "plant" in text.methods and "trt − ctrl" in text.methods

    with projects.open_project(root) as session:
        reopened = {r.configuration.method: r for r in analyses.list_runs(session)}
    for method, run in runs.items():
        again = reopened[method]
        assert isinstance(again.configuration, ComparisonConfiguration)
        assert isinstance(again.result, ComparisonResult)
        assert again.configuration == run.configuration and again.result == run.result
    conn = sqlite3.connect(root / "project.sqlite")
    try:
        methods = {m for (m,) in conn.execute("SELECT method_id FROM analysis_revisions")}
        rows = conn.execute("SELECT configuration_json FROM analysis_revisions").fetchall()
        stored = [json.loads(c) for (c,) in rows]
    finally:
        conn.close()
    assert methods == {"welch_t", "student_t", "mann_whitney"}
    assert {c["family"] for c in stored} == {"two_group_comparison"}


@needs_r
def test_paired_comparisons_run_and_rerun_as_new_revisions(project, tmp_path):
    projects, root = project
    analyses = services.create_analysis_service()
    with projects.open_project(root) as session:
        experiment_id, version_id, before, after = paired(session, tmp_path, drop_last=False)
        plan = analyses.plan_comparison(
            session, experiment_id, version_id, method=AnalysisMethod.PAIRED_T
        )
        first = analyses.run(session, plan)
        second = analyses.rerun(session, first)
        wilcoxon = analyses.run(
            session,
            analyses.plan_comparison(
                session, experiment_id, version_id, method="wilcoxon_signed_rank"
            ),
        )
        text = analyses.manuscript_text(session, wilcoxon)
    ref = stats.ttest_rel(after, before)
    assert first.result.test.statistic == pytest.approx(ref.statistic, rel=1e-10)
    assert first.result.pairs == 6 and first.result.experimental_units == 6
    assert (second.analysis_id, second.revision) == (first.analysis_id, 2)
    assert second.result == first.result
    # 1.4 appears twice among the differences: R uses the normal approximation
    assert wilcoxon.result.test.p_value_method.startswith("normal approximation")
    ref_w = stats.wilcoxon(after, before, correction=True, method="asymptotic")
    assert wilcoxon.result.test.p_value == pytest.approx(ref_w.pvalue, rel=1e-9)
    assert "Each mouse" not in text.methods  # the unit type is the design's own term
    assert "independent unit was the" in text.methods


# ------------------------------------------------------- graphs and the JSONL view
def graph_service():
    return services.create_graph_service()


@needs_r
def test_a_two_sample_result_feeds_a_linked_graph_and_the_jsonl_view(project, tmp_path):
    from pyr_stateplot.domain.graph import GraphType
    from pyr_stateplot.interfaces.jsonl.views import run_view

    projects, root = project
    analyses = services.create_analysis_service()
    with projects.open_project(root) as session:
        ids = independent(session, tmp_path)
        run = analyses.run(
            session, analyses.plan_comparison(session, *ids, method=AnalysisMethod.STUDENT_T)
        )
        graphs = graph_service()
        spec = graphs.spec_from_analysis(session, run.analysis_id, 1, GraphType.MEAN_CI)
        resolved = graphs.resolve(session, spec)
    assert not [i for i in resolved.result.issues if i.severity.value == "error"]
    assert "Test: Student's t-test, t(18) = " in resolved.legend
    assert "trt − ctrl −0.371 (95% CI" in resolved.legend
    view = run_view(run)
    assert [t["title"] for t in view["tables"]] == [
        "Student's t-test",
        "Estimate (trt − ctrl)",
        "Effect size",
        "Groups (experimental units)",
        "Diagnostics (for review only)",
    ]
    assert view["result"]["family"] == "two_group_comparison"
    assert view["tables"][1]["rows"][0][0] == "Difference in means"


def test_a_paired_result_is_not_drawn_as_two_independent_means(project, tmp_path):
    from pyr_stateplot.domain.errors import InvalidGraphicError
    from pyr_stateplot.domain.graph import GraphType

    projects, root = project
    analyses = stub_service()
    with projects.open_project(root) as session:
        experiment_id, version_id, _, _ = paired(session, tmp_path, drop_last=False)
        run = analyses.run(
            session,
            analyses.plan_comparison(
                session, experiment_id, version_id, method=AnalysisMethod.PAIRED_T
            ),
        )
        with pytest.raises(InvalidGraphicError, match="hide the pairing"):
            graph_service().spec_from_analysis(session, run.analysis_id, 1, GraphType.MEAN_CI)


@needs_r
def test_pairs_left_out_are_recorded_with_the_r_result(project, tmp_path):
    projects, root = project
    analyses = services.create_analysis_service()
    with projects.open_project(root) as session:
        experiment_id, version_id, before, after = paired(session, tmp_path)
        plan = analyses.plan_comparison(
            session, experiment_id, version_id, method=AnalysisMethod.PAIRED_T,
            missing_outcome_policy=MissingOutcomePolicy.EXCLUDE_INCOMPLETE_PAIRS,
        )  # fmt: skip
        run = analyses.run(session, plan)
        text = analyses.manuscript_text(session, run)
    with projects.open_project(root) as session:
        again = analyses.get_run(session, run.analysis_id, run.revision)
    assert run.execution.status is ExecutionStatus.COMPLETED, run.result.warnings
    assert run.result.excluded_pairs == ("M6",) == again.result.excluded_pairs
    assert run.result.pairs == 5
    ref = stats.ttest_rel(after[:5], before[:5])
    assert run.result.test.statistic == pytest.approx(ref.statistic, rel=1e-10)
    assert "1 pair(s) without a value under both conditions were left out" in text.methods


def test_a_two_factor_design_is_refused_by_the_two_group_tests(project, tmp_path):
    projects, root = project
    cells = [("none", "none"), ("none", "yes"), ("yes", "none"), ("yes", "yes")]
    rows = [f"U{i},{d},{li},{i}" for i, (d, li) in enumerate(cells * 2)]
    source = write(tmp_path / "crossed.csv", "unit_id,drug,light,response", rows)
    experiments = services.create_experiment_service()
    analyses = stub_service()
    with projects.open_project(root) as session:
        version = import_csv(session, source, "Crossed")
        ids = {c.name: c.column_id for c in version.columns}
        proposal = experiments.propose_two_factor_design(
            session, version.dataset_version_id, ids["unit_id"], (ids["drug"], ids["light"]),
            name="Crossed",
        )  # fmt: skip
        design = dataclasses.replace(proposal.design, independence_confirmed=True)
        mapping = DatasetMapping(
            version.dataset_version_id, ids["unit_id"],
            (("drug", ids["drug"]), ("light", ids["light"])), (ids["response"],),
        )  # fmt: skip
        info = experiments.create_experiment(session, design, mapping)
        for method, code in [
            (AnalysisMethod.WELCH_T, "design_not_two_groups"),
            (AnalysisMethod.WILCOXON_SIGNED_RANK, "design_not_paired"),
        ]:
            plan = analyses.plan_comparison(
                session, info.experiment_id, version.dataset_version_id, method=method
            )
            assert code in codes(plan) and plan.data is None
