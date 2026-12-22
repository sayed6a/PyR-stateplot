"""Descriptive statistics and the guided rules through the services (M5 slice 5, ADR-024):
every design, missing values, persistence, rerun, draft text, views and refusals; and that no
method the rules offer is refused by that method's own planner because of the design."""

from __future__ import annotations

import dataclasses
import itertools

import numpy as np
import pytest

from pyr_stateplot.bootstrap import services
from pyr_stateplot.domain.analysis import ExecutionStatus
from pyr_stateplot.domain.dataset import MeasurementLevel
from pyr_stateplot.domain.descriptives import (
    DescriptivesConfiguration,
    DescriptivesResult,
    SeriesKind,
)
from pyr_stateplot.domain.errors import InvalidAnalysisError, InvalidGraphicError
from pyr_stateplot.domain.experiment import DesignType
from pyr_stateplot.domain.graph import GraphType
from pyr_stateplot.domain.guidance import Aim, Answers, Method, OutcomeKind, advise
from pyr_stateplot.domain.project import Severity
from pyr_stateplot.interfaces.jsonl.views import run_view
from tests.fixtures.analysis import REAL_RSCRIPT
from tests.integration.test_comparison_service import CTRL, TRT, independent, paired
from tests.integration.test_migration_006 import analysis_service as stub_service
from tests.integration.test_two_way_service import SIZES, crossed
from tests.integration.test_variables_service import X, Y, plots

needs_r = pytest.mark.skipif(REAL_RSCRIPT is None, reason="Rscript not on PATH: NOT RUN")


@pytest.fixture
def project(tmp_path):
    projects = services.create_project_service()
    root = tmp_path / "Described"
    projects.create_project(root, "Described")
    return projects, root


def validated(session, ids):
    services.create_experiment_service().validate(session, *ids)
    return ids


def codes(plan):
    return [i.code for i in plan.issues]


@needs_r
def test_groups_are_described_stored_rerun_and_reported(project, tmp_path):
    projects, root = project
    analyses = services.create_analysis_service()
    with projects.open_project(root) as session:
        ids = validated(session, independent(session, tmp_path))
        plan = analyses.plan_descriptives(session, *ids)
        assert plan.ready and plan.outcome_name == "response"
        run = analyses.run(session, plan)
        assert run.execution.status is ExecutionStatus.COMPLETED, run.execution.message
        assert run.name == "Descriptive statistics: Plants 2 · response"
        for series, values in zip(run.result.series, (CTRL, TRT), strict=True):
            assert (series.kind, series.n) == (SeriesKind.GROUP, 10)
            assert series.mean == pytest.approx(np.mean(values), rel=1e-12)
            assert series.sd == pytest.approx(np.std(values, ddof=1), rel=1e-12)
        text = analyses.manuscript_text(session, run).as_text()
        assert "Response is described by group with the mean (sample standard deviation)" in text
        assert "plant (20 in all)" in text and "No hypothesis was tested" in text
        assert "ctrl: 5.032 (0.5831), n = 10; trt: 4.661 (0.7937), n = 10." in text
        assert "standard error" not in text.lower() and " p = " not in text
        view = run_view(run)
        (table,) = view["tables"]
        assert table["headers"][:5] == ["Group", "n", "Missing", "Mean", "SD"]
        assert table["headers"][-1] == "95% CI of the mean"
        assert [row[:3] for row in table["rows"]] == [["ctrl", "10", "0"], ["trt", "10", "0"]]
    with projects.open_project(root) as session:
        stored = analyses.get_run(session, run.analysis_id, 1)
        assert isinstance(stored.configuration, DescriptivesConfiguration)
        assert isinstance(stored.result, DescriptivesResult) and stored.result == run.result
        again = analyses.rerun(session, stored)
        assert (again.revision, again.result.series) == (2, run.result.series)
        assert again.configuration == stored.configuration
        for kind in (GraphType.MEAN_CI, GraphType.TIME_COURSE):  # over time: repeated only
            with pytest.raises(InvalidGraphicError, match="not linked to graphs"):
                services.create_graph_service().spec_from_analysis(
                    session, run.analysis_id, 1, kind
                )


@needs_r
def test_pairs_show_both_conditions_and_the_complete_differences(project, tmp_path):
    projects, root = project
    analyses = services.create_analysis_service()
    with projects.open_project(root) as session:
        experiment, version, before, after = paired(session, tmp_path)
        validated(session, (experiment, version))
        plan = analyses.plan_descriptives(session, experiment, version, summary="median_quartiles")
        assert "missing_values_stated" in codes(plan) and plan.ready
        run = analyses.run(session, plan)
        first, second, difference = run.result.series
        assert (first.n, first.missing) == (6, 0) and (second.n, second.missing) == (5, 1)
        assert (difference.n, difference.missing, difference.label) == (5, 1, "after − before")
        gaps = np.array(after[:5]) - np.array(before[:5])
        assert difference.mean == pytest.approx(gaps.mean(), rel=1e-12)
        text = analyses.manuscript_text(session, run).as_text()
        assert "median (lower to upper quartile, R type 7)" in text
        assert "Missing values are stated and were not replaced" in text
        assert "Within-pair difference (after − before):" in text and "n = 5, 1 missing" in text
        again = analyses.rerun(session, run)  # keeps the choice that is not the default
        assert again.configuration == run.configuration
        assert "median (lower to upper quartile" in analyses.manuscript_text(session, again).methods


@needs_r
def test_combinations_and_variables(project, tmp_path):
    projects, root = project
    analyses = services.create_analysis_service()
    with projects.open_project(root) as session:
        run = analyses.run(
            session, analyses.plan_descriptives(session, *crossed(session, tmp_path)[:2])
        )
        assert {s.label: s.n for s in run.result.series} == {
            f"{a} × {b}": n for (a, b), n in SIZES.items()
        }
        assert "by drug and light" in analyses.manuscript_text(session, run).methods

        ids = plots(session, tmp_path, missing=True)[:2]
        run = analyses.run(session, analyses.plan_descriptives(session, *ids))
        assert [(s.label, s.n, s.missing) for s in run.result.series] == [
            ("x", 8, 0), ("y", 7, 1), ("z", 8, 0),
        ]  # fmt: skip
        assert run.result.independent_units == 8
        assert run.result.series[1].mean == pytest.approx(np.mean(Y[:2] + Y[3:]), rel=1e-12)
        assert run.result.series[0].mean == pytest.approx(np.mean(X), rel=1e-12)
        assert "X, y, z are described with" in analyses.manuscript_text(session, run).methods


def test_an_unvalidated_design_is_not_described(project, tmp_path, monkeypatch):
    projects, root = project
    analyses = stub_service()
    with projects.open_project(root) as session:
        ids = independent(session, tmp_path)
        store = type(analyses._experiments(session.root))
        monkeypatch.setattr(store, "latest_validation", lambda *_a: None)
        plan = analyses.plan_descriptives(session, *ids)
        assert codes(plan) == ["design_not_validated"] and plan.data is None
        with pytest.raises(InvalidAnalysisError):
            analyses.run(session, plan)
        facts = analyses.design_facts(session, *ids)
        assert facts.counts == ()
        advice = advise(facts, Answers(Aim.COMPARE, OutcomeKind.QUANTITY))
        assert advice.recommended.method is Method.WELCH_T
        assert any("not been validated" in c for c in advice.cautions)


def test_the_declared_measurement_level_is_respected(project, tmp_path, monkeypatch):
    projects, root = project
    analyses = stub_service()
    with projects.open_project(root) as session:
        ids = validated(session, independent(session, tmp_path))
        assert analyses.design_facts(session, *ids).declared_outcome is None
        store = type(analyses._datasets(session.root))
        original = store.get_version

        def declare(level):
            def get_version(self, version_id):
                version = original(self, version_id)
                columns = tuple(
                    dataclasses.replace(c, measurement_level=level) if c.name == "response" else c
                    for c in version.columns
                )
                return dataclasses.replace(version, columns=columns)

            monkeypatch.setattr(store, "get_version", get_version)

        declare(MeasurementLevel.ORDINAL)
        plan = analyses.plan_descriptives(session, *ids)
        assert codes(plan) == ["ordinal_outcome"] and plan.ready
        assert codes(analyses.plan_descriptives(session, *ids, summary="median_quartiles")) == []
        assert analyses.design_facts(session, *ids).declared_outcome is OutcomeKind.ORDERED
        declare(MeasurementLevel.NOMINAL)
        plan = analyses.plan_descriptives(session, *ids)
        assert codes(plan) == ["nominal_outcome"] and not plan.ready
        facts = analyses.design_facts(session, *ids)
        assert facts.nominal and facts.problems == ()
        assert advise(facts, Answers(Aim.DESCRIBE)).suggestions == ()


def planner(analyses, session, ids, method):
    """The ordinary plan for an advised method, as its dialog would make it."""
    one_way = {
        Method.WELCH_ANOVA: ("welch", "games_howell"),
        Method.CLASSICAL_ANOVA: ("equal", "tukey_hsd"),
        Method.DUNNETT: ("equal", "dunnett"),
    }
    if method in one_way:
        model, posthoc = one_way[method]
        return analyses.plan_one_way_anova(session, *ids, variance_model=model, posthoc=posthoc)
    if method is Method.DESCRIPTIVES:
        return analyses.plan_descriptives(session, *ids)
    if method is Method.KRUSKAL_WALLIS:
        return analyses.plan_kruskal_wallis(session, *ids)
    if method is Method.TWO_WAY_ANOVA:
        return analyses.plan_two_way_anova(session, *ids)
    if method in (Method.PEARSON, Method.SPEARMAN, Method.REGRESSION):
        (x, _), (y, _), *_rest = analyses.measured_variables(session, *ids)
        if method is Method.REGRESSION:
            return analyses.plan_linear_regression(session, *ids, y, [x])
        return analyses.plan_correlation(session, *ids, x, y, method=str(method))
    return analyses.plan_comparison(session, *ids, method=str(method))


def repeated(session, tmp_path):
    from tests.integration.test_repeated_measures_design import (
        create,
        growth,
        growth_rows,
        propose,
    )

    version, ids = growth(session, tmp_path, growth_rows())
    info, _ = create(session, version, ids, propose(session, version, ids))
    return info.experiment_id, version.dataset_version_id


@needs_r
def test_each_time_of_a_repeated_measures_design_is_described(project, tmp_path):
    """Each chick counts once at each time; a missing time is counted, never filled in."""
    from tests.integration.test_repeated_measures_design import (
        create,
        growth,
        growth_rows,
        propose,
    )

    projects, root = project
    analyses = services.create_analysis_service()
    with projects.open_project(root) as session:
        version, ids = growth(session, tmp_path, growth_rows(drop={(2, 4)}))
        info, _ = create(session, version, ids, propose(session, version, ids))
        plan = analyses.plan_descriptives(session, info.experiment_id, version.dataset_version_id)
        assert plan.ready, codes(plan)
        assert plan.data.independent_units == 6
        run = analyses.run(session, plan)
        assert run.execution.status is ExecutionStatus.COMPLETED, run.execution.message
        weights = {  # the same formula as growth_rows, written out again
            (diet, day): [40 + c + day * (3 if diet == "A" else 4) for c in chicks
                          if (c, day) != (2, 4)]
            for diet, chicks in (("A", (1, 2, 3)), ("B", (4, 5, 6))) for day in (0, 2, 4, 10)
        }  # fmt: skip
        assert [s.label for s in run.result.series] == [f"{d} × {t}" for d, t in weights]
        for series, values in zip(run.result.series, weights.values(), strict=True):
            assert series.kind is SeriesKind.TIME and series.n == len(values)
            assert series.missing == 3 - len(values)
            assert series.mean == pytest.approx(np.mean(values), rel=1e-12)
            assert series.sd == pytest.approx(np.std(values, ddof=1), rel=1e-12)
        text = analyses.manuscript_text(session, run).as_text()
        assert "Weight is described by day and diet" in text
        assert "chick (6 in all)" in text
        assert "summaries at different times are not independent of one another" in text
        assert "Missing values are stated and were not replaced." in text
        (table,) = run_view(run)["tables"]
        assert table["headers"][0] == "diet × day"
        assert table["rows"][2][:3] == ["A × 4", "2", "1"]


def test_a_time_course_without_a_treatment_is_described_by_time(project, tmp_path):
    from tests.integration.test_repeated_measures_design import (
        create,
        growth,
        growth_rows,
        propose,
    )

    projects, root = project
    with projects.open_project(root) as session:
        version, ids = growth(session, tmp_path, growth_rows())
        proposal = propose(session, version, ids, treatment=False)
        info, _ = create(session, version, ids, proposal, treatment=False)
        plan = stub_service().plan_descriptives(
            session, info.experiment_id, version.dataset_version_id
        )
        assert plan.ready, codes(plan)
        assert [(s.label, len(s.present)) for s in plan.data.series] == [
            ("0", 6), ("2", 6), ("4", 6), ("10", 6),
        ]  # fmt: skip
        assert plan.data.independent_units == 6


def test_no_offered_method_is_refused_by_its_own_planner(project, tmp_path):
    projects, root = project
    analyses = stub_service()
    with projects.open_project(root) as session:
        designs = [
            validated(session, independent(session, tmp_path)),
            validated(session, independent(session, tmp_path, ("ctrl", "trt", "extra"))),
            validated(session, paired(session, tmp_path, drop_last=False)[:2]),
            crossed(session, tmp_path)[:2],
            plots(session, tmp_path)[:2],
            repeated(session, tmp_path),
        ]
        seen, offered = set(), set()
        for ids in designs:
            facts = analyses.design_facts(session, *ids)
            seen.add(facts.design_type)
            for aim, outcome in itertools.product(Aim, (None, *OutcomeKind)):
                for suggestion in advise(facts, Answers(aim, outcome)).suggestions:
                    plan = planner(analyses, session, ids, suggestion.method)
                    errors = [i.message for i in plan.issues if i.severity is Severity.ERROR]
                    assert plan.ready, (facts.design_type, suggestion.method, errors)
                    offered.add(suggestion.method)
        assert seen == set(DesignType) and offered == set(Method)


def test_facts_count_units_not_rows(project, tmp_path):
    projects, root = project
    analyses = stub_service()
    with projects.open_project(root) as session:
        facts = analyses.design_facts(session, *validated(session, paired(session, tmp_path)[:2]))
        assert (facts.independent_units, facts.levels, facts.control) == (6, 2, "before")
        assert [(c.with_value, c.missing, c.difference) for c in facts.counts] == [
            (6, 0, False), (5, 1, False), (5, 1, True),
        ]  # fmt: skip
