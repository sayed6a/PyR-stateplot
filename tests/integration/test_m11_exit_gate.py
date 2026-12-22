"""M11 exit gate: a growth curve is designed, described, drawn over time, reduced to one area
per culture and compared with a Release 1 test, with graphs drawn only from stored results
(ADR-030).

The data are synthetic, in the long layout the owner's growth-curve experiment would take:
one row per culture and time, three control and three treated cultures, optical density at
seven unequally spaced times, one reading missing. The owner's own data are not used until
the owner allows it (Release 2 proposal §6, item 5); this gate is therefore no real-data
validation.

Path: import, closed and opened again → the design assistant's answers → the
repeated-measures design from its columns → the description at each time (real R) →
Values over time from the stored description → Summary Measures (area under the curve)
→ a design from the new dataset → Welch's t test (real R) → a graph linked to it → lineage,
reproduction and the project opened again.

References: NumPy (``np.mean``, ``np.std`` with ddof 1, ``np.trapezoid``) on the raw values
and SciPy ``ttest_ind(equal_var=False)`` on the areas computed here. Tolerances, fixed
before comparing: relative 1e-12 for means, SDs and areas, 1e-10 for t and its degrees of
freedom, 1e-9 for p.

Skipped (reported as not run, never as passed) when Rscript is not on PATH.
"""

from __future__ import annotations

import dataclasses
import math
from pathlib import Path

import numpy as np
import pytest
from scipy import stats

from pyr_stateplot.bootstrap import services
from pyr_stateplot.domain.analysis import AnalysisMethod, ExecutionStatus
from pyr_stateplot.domain.descriptives import DescriptivesResult
from pyr_stateplot.domain.design_assistant import AssistantAnswers, RowsDiffer, advise
from pyr_stateplot.domain.experiment import DatasetMapping, DesignType, ValidationStatus
from pyr_stateplot.domain.graph import GraphType
from pyr_stateplot.domain.operations import MissingTimes, SummaryMeasure, SummaryMeasures
from pyr_stateplot.domain.transformation import ReproductionStatus, TransformationKind
from pyr_stateplot.infrastructure.statistics.r_engine import REngine
from tests.fixtures.analysis import REAL_RSCRIPT
from tests.fixtures.demo import import_csv
from tests.integration.test_analysis_service import service_for
from tests.integration.test_measured_variables_design import write

pytestmark = pytest.mark.skipif(REAL_RSCRIPT is None, reason="Rscript not on PATH: NOT RUN")
REL, REL_T, REL_P = 1e-12, 1e-10, 1e-9
DONE = (ExecutionStatus.COMPLETED, ExecutionStatus.COMPLETED_WITH_WARNINGS)
TIMES = (0, 2, 4, 6, 8, 12, 24)  # hours, unequally spaced: the trapezoids differ in width
CULTURES = {"C1": "Control", "C2": "Control", "C3": "Control", "T1": "Treated", "T2": "Treated",
            "T3": "Treated"}  # fmt: skip
MISSING = {("T2", 8)}  # one reading lost: a gap in the curve, never filled in


def od(culture: str, hour: int) -> float:
    """A logistic-like curve from an inoculum that differs a little between cultures; the
    treated cultures grow more slowly. Rounded to 3 places, as a plate reader prints."""
    k = int(culture[1])
    start = 0.04 + 0.004 * k + (0.002 if culture[0] == "T" else 0.0)
    rate = (0.45 if culture[0] == "C" else 0.30) + 0.02 * k
    top = 1.2 + 0.05 * k
    return round(
        start + top / (1 + math.exp(-rate * (hour - 6))) - top / (1 + math.exp(rate * 6)), 3
    )


def rows():
    out = []
    for hour in reversed(TIMES):  # not in time order: the order comes from the values
        for culture, group in CULTURES.items():
            if (culture, hour) not in MISSING:
                out.append(f"{culture},{group},{hour},{od(culture, hour)}")
    return out


def present(culture):
    return [(h, od(culture, h)) for h in TIMES if (culture, h) not in MISSING]


def area(culture):
    hours, values = zip(*present(culture), strict=True)
    return float(np.trapezoid(values, hours))


def ids(version):
    return {c.name: c.column_id for c in version.columns}


def lineage(datasets, session, version_id):
    kinds = []
    while version_id:
        record = datasets.transformation_for(session, version_id)
        kinds.append(record.kind)
        inputs = [i.dataset_version_id for i in record.inputs if i.dataset_version_id]
        version_id = inputs[0] if inputs else None
    return kinds


def test_a_growth_curve_reaches_a_release_1_test_through_the_area_under_the_curve(tmp_path):
    projects = services.create_project_service()
    root = tmp_path / "Growth gate"
    projects.create_project(root, "Growth gate")
    datasets = services.create_dataset_service()
    experiments = services.create_experiment_service()
    analyses = service_for(REngine(Path(REAL_RSCRIPT)))
    graphs = services.create_graph_service()
    source = write(tmp_path / "growth.csv", "culture,group,time_h,OD", rows())
    with projects.open_project(root) as session:
        imported = import_csv(session, source, "Growth curve")
        assert imported.row_count == 6 * 7 - 1

    with projects.open_project(root) as session:  # opened again: nothing held in memory
        version = datasets.get_version(session, imported.dataset_version_id)
        c = ids(version)

        # The assistant: one culture is one unit; its rows differ by time; group is fixed.
        profile = experiments.profile_for_assistant(
            session, version.dataset_version_id, c["culture"]
        )
        assert (profile.rows, profile.units, profile.most_rows_per_unit) == (41, 6, 7)
        assert [col.name for col in profile.columns] == ["group", "time_h", "OD"]
        asked = advise(AssistantAnswers(c["culture"], group_column_id=c["group"]), profile)
        assert asked.design_type is None and asked.question  # several rows: it asks first
        advice = advise(
            AssistantAnswers(
                c["culture"], RowsDiffer.TIMES, time_column_id=c["time_h"],
                group_column_id=c["group"],
            ),
            profile,
        )  # fmt: skip
        assert advice.ready and advice.design_type is DesignType.REPEATED_MEASURES
        time_id, group_id = advice.factor_column_ids
        assert (time_id, group_id) == (c["time_h"], c["group"])

        proposal = experiments.propose_repeated_measures_design(
            session, version.dataset_version_id, c["culture"], time_id, name="Growth",
            treatment_column_id=group_id, reference_level="Control", unit_type="culture",
        )  # fmt: skip
        assert not proposal.has_errors, [i.message for i in proposal.issues]
        design = dataclasses.replace(proposal.design, independence_confirmed=True)
        assert len(design.units) == 6  # cultures, not 41 readings
        mapping = DatasetMapping(
            version.dataset_version_id, c["culture"],
            (("time_h", time_id), ("group", group_id)), (c["OD"],),
        )  # fmt: skip
        growth = experiments.create_experiment(session, design, mapping).experiment_id
        stored = experiments.latest_validation(session, growth, version.dataset_version_id)
        assert stored.validation.status is not ValidationStatus.INVALID

        # The description at each time, in real R, against NumPy on the raw values.
        plan = analyses.plan_descriptives(session, growth, version.dataset_version_id)
        assert plan.ready, [i.message for i in plan.issues]
        described = analyses.run(session, plan)
        assert described.execution.status in DONE, described.execution
        assert isinstance(described.result, DescriptivesResult)
        series = {s.label: s for s in described.result.series}
        assert len(series) == 2 * 7
        for group in ("Control", "Treated"):
            for hour in TIMES:
                raw = [
                    od(u, hour)
                    for u, g in CULTURES.items()
                    if g == group and (u, hour) not in MISSING
                ]
                summary = series[f"{group} × {hour}"]
                assert summary.n == len(raw)
                assert math.isclose(summary.mean, np.mean(raw), rel_tol=REL)
                assert math.isclose(summary.sd, np.std(raw, ddof=1), rel_tol=REL)

        # Values over time, drawn only from the stored description.
        spec = graphs.spec_from_analysis(
            session, described.analysis_id, described.revision, GraphType.TIME_COURSE
        )
        resolved = graphs.resolve(session, spec)
        assert resolved.result.errors == [], resolved.result.errors
        drawing = resolved.result.drawing
        assert drawing.tick_positions == tuple(float(h) for h in TIMES)
        for drawn in drawing.groups:
            assert (drawn.centre, drawn.lower, drawn.upper) == (
                series[drawn.level].mean, series[drawn.level].ci_lower,
                series[drawn.level].ci_upper,
            )  # fmt: skip
        gap = next(s for s in drawing.series if len(s.x) == 6)  # T2, without 8 h
        assert 8.0 not in gap.x and len(gap.runs) == 2
        assert "no test is shown" in resolved.legend
        course = graphs.save(session, "Growth over time", spec)

        # One area per culture, by a recorded step; then a Release 1 test on the areas.
        areas = datasets.transform(
            session,
            SummaryMeasures(
                version.dataset_version_id, c["culture"], time_id, c["OD"], group_id,
                SummaryMeasure.AREA, MissingTimes.USE_PRESENT, "OD area", "Growth areas",
            ),
        )  # fmt: skip
        assert areas.row_count == 6
        a = ids(areas)
        reader = datasets.open_table(session, areas.dataset_version_id)
        try:
            values = reader.column_values(["culture", "OD area"])
        finally:
            reader.close()
        got = dict(zip(values["culture"], values["OD area"], strict=True))
        for culture in CULTURES:
            assert math.isclose(got[culture], area(culture), rel_tol=REL), culture

        proposal = experiments.propose_design(
            session, areas.dataset_version_id, a["culture"], a["group"], name="Growth areas",
            reference_level="Control", unit_type="culture",
        )  # fmt: skip
        assert not proposal.has_errors
        design = dataclasses.replace(proposal.design, independence_confirmed=True)
        mapping = DatasetMapping(
            areas.dataset_version_id, a["culture"], (("group", a["group"]),), (a["OD area"],)
        )
        compared = experiments.create_experiment(session, design, mapping).experiment_id
        plan = analyses.plan_comparison(
            session, compared, areas.dataset_version_id, method=AnalysisMethod.WELCH_T
        )
        assert plan.ready, [i.message for i in plan.issues]
        welch = analyses.run(session, plan)
        assert welch.execution.status in DONE, welch.execution
        assert welch.result.experimental_units == 6
        control = [area(u) for u, g in CULTURES.items() if g == "Control"]
        treated = [area(u) for u, g in CULTURES.items() if g == "Treated"]
        ref = stats.ttest_ind(control, treated, equal_var=False)
        test = welch.result.test
        assert math.isclose(abs(test.statistic), abs(ref.statistic), rel_tol=REL_T), test
        assert math.isclose(test.df, ref.df, rel_tol=REL_T), test
        assert math.isclose(test.p_value, ref.pvalue, rel_tol=REL_P), test

        spec = graphs.spec_from_analysis(
            session, welch.analysis_id, welch.revision, GraphType.STRIP
        )
        linked = graphs.resolve(session, spec)
        assert linked.result.errors == [], linked.result.errors
        graphs.save(session, "Growth areas", spec)

        assert lineage(datasets, session, areas.dataset_version_id) == [
            TransformationKind.SUMMARY_MEASURES,
            TransformationKind.IMPORT,
        ]
        record = datasets.transformation_for(session, areas.dataset_version_id)
        assert record.parameters["measure"] == "area"
        assert record.parameters["results"]["missing_times"] == [
            {"unit": "T2", "missing_times": ["8"]}
        ]
        reproduced = datasets.reproduce(session, areas.dataset_version_id)
        assert reproduced.status is ReproductionStatus.REPRODUCED, reproduced.differences

    with projects.open_project(root) as session:  # everything is read back from the project
        saved = {g.name: g for g in graphs.list(session)}
        assert set(saved) == {"Growth over time", "Growth areas"}
        again = graphs.resolve(session, graphs.get(session, course.graph_id).spec)
        assert again.result.errors == [] and again.result.drawing.groups == drawing.groups
        names = {e.design.name for e in experiments.list_experiments(session)}
        assert names == {"Growth", "Growth areas"}
