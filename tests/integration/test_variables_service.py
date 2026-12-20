"""Correlation and linear regression through the services (M5 slice 4, ADR-023): refusals by
design, running in R, missing values, persistence, rerun, draft text and linked graphs."""

from __future__ import annotations

import numpy as np
import pytest
from scipy import stats

from pyr_stateplot.bootstrap import services
from pyr_stateplot.domain.analysis import ExecutionStatus
from pyr_stateplot.domain.correlation import CorrelationConfiguration, CorrelationResult
from pyr_stateplot.domain.errors import InvalidAnalysisError, InvalidGraphicError, ProjectError
from pyr_stateplot.domain.graph import GraphType
from pyr_stateplot.domain.graphics import ExportFormat
from pyr_stateplot.domain.linear_regression import RegressionConfiguration, RegressionResult
from pyr_stateplot.domain.measured_variables import MissingValuePolicy
from pyr_stateplot.interfaces.jsonl.views import run_view
from tests.fixtures.analysis import REAL_RSCRIPT
from tests.integration.test_comparison_service import independent, paired
from tests.integration.test_measured_variables_design import measured, write
from tests.integration.test_migration_006 import analysis_service as stub_service
from tests.integration.test_two_way_service import crossed

needs_r = pytest.mark.skipif(REAL_RSCRIPT is None, reason="Rscript not on PATH: NOT RUN")
EXCLUDE = MissingValuePolicy.EXCLUDE_INCOMPLETE_UNITS
X = [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0]
Y = [2.1, 3.9, 6.5, 7.6, 10.4, 11.8, 14.3, 15.7]
Z = [5.0, 3.0, 8.0, 1.0, 9.0, 2.0, 7.0, 4.0]


@pytest.fixture
def project(tmp_path):
    projects = services.create_project_service()
    root = tmp_path / "Variables"
    projects.create_project(root, "Variables")
    return projects, root


def plots(session, tmp_path, *, missing=False):
    y = ["" if missing and i == 2 else v for i, v in enumerate(Y)]
    rows = [f"P{i},{a},{b},{c}" for i, (a, b, c) in enumerate(zip(X, y, Z, strict=True))]
    source = write(tmp_path / "plots.csv", "unit_id,x,y,z", rows)
    info, version, ids, _ = measured(session, source)
    return info.experiment_id, version.dataset_version_id, ids


def codes(plan):
    return [i.code for i in plan.issues]


def test_grouped_designs_are_refused(project, tmp_path):
    projects, root = project
    analyses = stub_service()
    experiments = services.create_experiment_service()
    with projects.open_project(root) as session:
        experiment, version = independent(session, tmp_path, levels=("ctrl", "trt", "extra"))
        experiments.validate(session, experiment, version)
        designs = [(experiment, version)]
        experiment, version, _, _ = paired(session, tmp_path, drop_last=False)
        experiments.validate(session, experiment, version)
        designs.append((experiment, version))
        designs.append(crossed(session, tmp_path)[:2])
        for experiment, version in designs:
            ((outcome, _),) = analyses.measured_variables(session, experiment, version)
            for plan in (
                analyses.plan_correlation(session, experiment, version, outcome, outcome),
                analyses.plan_linear_regression(session, experiment, version, outcome, []),
            ):
                assert codes(plan)[-1] == "design_not_measured_variables" and not plan.ready
                assert plan.configuration is None
                assert "create or hide an association" in plan.issues[-1].message


def test_every_group_analysis_refuses_measured_variables(project, tmp_path):
    projects, root = project
    analyses = stub_service()
    with projects.open_project(root) as session:
        experiment, version, _ = plots(session, tmp_path)
        plans = [
            analyses.plan_one_way_anova(session, experiment, version),
            analyses.plan_kruskal_wallis(session, experiment, version),
            analyses.plan_two_way_anova(session, experiment, version),
        ]
        methods = ("student_t", "welch_t", "mann_whitney", "paired_t", "wilcoxon_signed_rank")
        plans += [
            analyses.plan_comparison(session, experiment, version, method=method)
            for method in methods
        ]
        for plan in plans:
            assert not plan.ready and plan.configuration is None
            assert "no groups" in plan.issues[-1].message
            assert "Run Correlation" in plan.issues[-1].user_action


def test_choices_that_cannot_be_planned(project, tmp_path):
    projects, root = project
    analyses = stub_service()
    with projects.open_project(root) as session:
        experiment, version, ids = plots(session, tmp_path)
        assert analyses.measured_variables(session, experiment, version) == [
            (ids["x"], "x"), (ids["y"], "y"), (ids["z"], "z"),
        ]  # fmt: skip
        plan = analyses.plan_correlation(session, experiment, version, ids["x"], ids["unit_id"])
        assert codes(plan) == ["unmapped_variable"]
        plan = analyses.plan_correlation(session, experiment, version, ids["x"], ids["x"])
        assert codes(plan) == ["same_variable"]
        plan = analyses.plan_linear_regression(session, experiment, version, ids["y"], [])
        assert codes(plan) == ["no_predictors"]
        plan = analyses.plan_linear_regression(session, experiment, version, ids["y"], [ids["y"]])
        assert codes(plan) == ["response_is_predictor"]
        with pytest.raises(InvalidAnalysisError):
            analyses.run(session, plan)


def test_stub_runs_are_recorded_under_their_families(project, tmp_path):
    projects, root = project
    analyses = stub_service()
    with projects.open_project(root) as session:
        experiment, version, ids = plots(session, tmp_path)
        plan = analyses.plan_correlation(
            session, experiment, version, ids["x"], ids["y"], method="spearman"
        )
        assert plan.ready and plan.outcome_name == "x and y"
        rank = analyses.run(session, plan)
        assert rank.name.startswith("Spearman rank correlation: ")
        plan = analyses.plan_linear_regression(
            session, experiment, version, ids["y"], [ids["z"], ids["x"]]
        )
        assert plan.ready and plan.outcome_name == "y on z, x"
        fit = analyses.run(session, plan)
        assert fit.name.startswith("Linear regression: ")
    with projects.open_project(root) as session:
        stored = analyses.get_run(session, rank.analysis_id, 1)
        assert stored.configuration == rank.configuration and stored.result == rank.result
        assert isinstance(stored.configuration, CorrelationConfiguration)
        assert isinstance(stored.result, CorrelationResult)
        stored = analyses.get_run(session, fit.analysis_id, 1)
        assert stored.configuration == fit.configuration and stored.result == fit.result
        assert isinstance(stored.configuration, RegressionConfiguration)
        assert stored.configuration.predictor_names == ("z", "x")  # the order chosen
        assert isinstance(stored.result, RegressionResult)


@needs_r
def test_correlation_runs_persists_reruns_and_reports(project, tmp_path):
    projects, root = project
    analyses = services.create_analysis_service()
    graphs = services.create_graph_service()
    with projects.open_project(root) as session:
        experiment, version, ids = plots(session, tmp_path, missing=True)
        choice = (session, experiment, version, ids["x"], ids["y"])
        refused = analyses.plan_correlation(*choice)
        assert "incomplete_units" in codes(refused) and not refused.ready
        plan = analyses.plan_correlation(*choice, missing_value_policy=EXCLUDE)
        assert plan.ready and "incomplete_units_excluded" in codes(plan)
        run = analyses.run(session, plan)
        assert run.execution.status is ExecutionStatus.COMPLETED, run.execution.message
        keep = [i for i in range(8) if i != 2]
        expected = stats.pearsonr(np.array(X)[keep], np.array(Y)[keep])
        assert run.result.estimate.value == pytest.approx(expected.statistic, rel=1e-10)
        assert run.result.test.p_value == pytest.approx(expected.pvalue, rel=1e-10)
        assert run.result.n_units == 7 and run.result.excluded_units == ("P2",)

        again = analyses.rerun(session, run)
        assert again.revision == 2 and again.result.test == run.result.test
        assert again.result.excluded_units == ("P2",)

        draft = analyses.manuscript_text(session, run)
        assert "1 plot(s) without a value" in draft.methods and "(P2)" in draft.methods
        with pytest.raises(InvalidGraphicError, match="no groups to draw"):
            graphs.spec_from_analysis(session, run.analysis_id, 1, GraphType.MEAN_CI)
        spec = graphs.spec_from_analysis(session, run.analysis_id, 2, GraphType.SCATTER)
        resolved = graphs.resolve(session, spec)
        [points] = resolved.result.drawing.series
        assert len(points.x) == 7 and [i.code for i in resolved.result.issues] == ["missing_values"]
        assert resolved.result.drawing.heading.startswith("r = ")
        assert resolved.result.drawing.fit is None
        assert resolved.legend.startswith("Points: one plot each (n = 7)")
        view = run_view(run)
        assert view["result"]["family"] == "correlation"
        assert [t["title"] for t in view["tables"]][0] == "Pearson correlation: x and y"
        assert any(t["rows"] == [["P2"]] for t in view["tables"])


@needs_r
def test_regression_runs_persists_reruns_and_reports(project, tmp_path):
    projects, root = project
    analyses = services.create_analysis_service()
    graphs = services.create_graph_service()
    with projects.open_project(root) as session:
        experiment, version, ids = plots(session, tmp_path)
        plan = analyses.plan_linear_regression(
            session, experiment, version, ids["y"], [ids["x"], ids["z"]], alpha=0.1
        )
        run = analyses.run(session, plan)
        assert run.execution.status is ExecutionStatus.COMPLETED, run.execution.message
        design = np.column_stack([np.ones(8), X, Z])
        expected = np.linalg.lstsq(design, np.array(Y), rcond=None)[0]
        assert [c.estimate for c in run.result.coefficients] == pytest.approx(
            list(expected), rel=1e-9
        )
        again = analyses.rerun(session, run)
        assert again.revision == 2
        assert again.result.coefficients == run.result.coefficients
        assert again.configuration == run.configuration
        draft = analyses.manuscript_text(session, run)
        assert "y was regressed on x and z" in draft.methods and "90%" in draft.methods
        with pytest.raises(InvalidGraphicError, match="2 predictors has no single line"):
            graphs.spec_from_analysis(session, run.analysis_id, 1, GraphType.SCATTER)
        assert run_view(run)["tables"][0]["title"].startswith("Coefficients for y")


@needs_r
def test_regression_graph_is_saved_exported_and_goes_stale(project, tmp_path):
    """ADR-025: the stored line survives the project file and the export records its source."""
    projects, root = project
    analyses, graphs = services.create_analysis_service(), services.create_graph_service()
    with projects.open_project(root) as session:
        experiment, version, ids = plots(session, tmp_path)
        plan = analyses.plan_linear_regression(session, experiment, version, ids["y"], [ids["x"]])
        run = analyses.run(session, plan)
        spec = graphs.spec_from_analysis(session, run.analysis_id, 1, GraphType.SCATTER)
        info = graphs.save(session, "Fit", spec)
    with projects.open_project(root) as session:
        assert graphs.get(session, info.graph_id).spec == spec
        drawing = graphs.resolve(session, spec).result.drawing
        assert drawing.fit.estimate == run.result.fitted_line.estimate
        expected = stats.linregress(X, Y)
        ends = [expected.intercept + expected.slope * x for x in (1.0, 8.0)]
        assert [drawing.fit.estimate[0], drawing.fit.estimate[-1]] == pytest.approx(ends, rel=1e-9)
        records = graphs.export(session, info.graph_id, [ExportFormat.PDF, ExportFormat.PNG])
        assert len(records) == 2
        assert records[0].metadata["analysis"]["result_id"] == run.result_id
        assert records[0].metadata["specification"]["spec_version"] == 2
        analyses.rerun(session, run)
        assert graphs.resolve(session, spec).stale
        newer = graphs.use_revision(session, spec)
        assert newer.analysis.revision == 2 and not graphs.resolve(session, newer).stale


def test_graphs_of_two_columns_from_a_dataset(project, tmp_path):
    projects, root = project
    graphs = services.create_graph_service()
    rows = [f"{t}{w},{w},{w * 2 + i},{t},note" for i, t in enumerate("ab") for w in range(3)]
    source = write(tmp_path / "time.csv", "unit_id,week,size,tree,text", rows)
    with projects.open_project(root) as session:
        _, version, ids, _ = measured(session, source, variables=("week", "size"))
        vid = version.dataset_version_id
        make = graphs.spec_from_dataset
        spec = make(session, vid, ids["week"], ids["size"], GraphType.LINE, ids["tree"])
        assert spec.levels == ("a", "b")
        drawn = graphs.resolve(session, spec).result.drawing
        assert [s.y for s in drawn.series] == [(0, 2, 4), (1, 3, 5)]
        graphs.save(session, "Growth", spec)
        pooled = make(session, vid, ids["week"], ids["size"], GraphType.LINE)
        assert codes(graphs.resolve(session, pooled).result) == ["repeated_position"]
        with pytest.raises(ProjectError):
            graphs.save(session, "Pooled", pooled)
        with pytest.raises(InvalidGraphicError, match="text does not hold numbers"):
            make(session, vid, ids["text"], ids["size"], GraphType.SCATTER)
        with pytest.raises(InvalidGraphicError, match="scatter or line"):
            make(session, vid, ids["tree"], ids["size"], GraphType.STRIP, ids["text"])
