"""M11 exit gate: a plate-reader growth curve is summarised, designed, described, drawn over
time, reduced to one area per culture and compared with a Release 1 test, with graphs drawn
only from stored results (ADR-030).

The layout is the owner's (described 2026-12-22; their data are not used): one row per time
in minutes (0, 5, 10 …), and for each culture three columns, the wells of that culture, which
are technical repeats. The values are synthetic. Two cases:

- the owner's experiment, one culture per group (Control, Treated): the curves are described
  and drawn, but the groups cannot be compared, because each has one unit; the comparison
  is refused and says why;
- three independently grown cultures per group: the same route reaches Welch's t test.

Route: import, closed and opened again → Summarise Technical Repeats (wells of each culture)
→ One Row per Unit with each column as one unit → the design assistant → the repeated-
measures design → the description at each time (real R) → Values over time → Summary
Measures (area under the curve) → a design from the areas → Welch's t test (real R) → a
graph linked to it → lineage, reproduction and the project opened again.

References: NumPy (``np.mean``, ``np.std`` with ddof 1, ``np.trapezoid``) on values
recomputed here from the formula, and SciPy ``ttest_ind(equal_var=False)`` on the areas.
Tolerances, fixed before comparing: relative 1e-12 for well means, means, SDs and areas,
1e-10 for t and its degrees of freedom, 1e-9 for p. This is no real-data validation.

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
from pyr_stateplot.domain.operations import (
    MissingRepeats,
    MissingTimes,
    RepeatSet,
    RepeatStatistic,
    SummariseRepeats,
    SummaryMeasure,
    SummaryMeasures,
    UnitsFromColumns,
)
from pyr_stateplot.domain.transformation import ReproductionStatus, TransformationKind
from pyr_stateplot.infrastructure.statistics.r_engine import REngine
from tests.fixtures.analysis import REAL_RSCRIPT
from tests.fixtures.demo import import_csv
from tests.integration.test_analysis_service import service_for
from tests.integration.test_measured_variables_design import write

pytestmark = pytest.mark.skipif(REAL_RSCRIPT is None, reason="Rscript not on PATH: NOT RUN")
REL, REL_T, REL_P = 1e-12, 1e-10, 1e-9
DONE = (ExecutionStatus.COMPLETED, ExecutionStatus.COMPLETED_WITH_WARNINGS)
MINUTES = (0, 5, 10, 15, 20, 30, 45, 60)
WELLS = (1, 2, 3)
GROUPS = ("Control", "Treated")


def well_od(group: str, culture: int, well: int, minute: int) -> float:
    """A logistic-like curve per culture, the treated growing more slowly, with a small
    difference between wells. Rounded to 3 places, as a plate reader prints."""
    rate = (0.12 if group == "Control" else 0.07) + 0.01 * culture
    top = 1.1 + 0.05 * culture
    start = 0.04 + 0.004 * culture
    curve = top / (1 + math.exp(-rate * (minute - 30))) - top / (1 + math.exp(rate * 30))
    return round(start + curve + 0.003 * (well - 2) * (1 + minute / 60), 3)


class Plate:
    """The wide table and what the app should make of it, worked out here."""

    def __init__(self, cultures: int, *, blank_well=None, blank_culture=None):
        self.cultures = [(g, c) for g in GROUPS for c in range(1, cultures + 1)]
        self.blank_well = blank_well  # (group, culture, well, minute): one well not read
        self.blank_culture = blank_culture  # (group, culture, minute): no well read
        self.header = ["time_min"] + [self.well(g, c, w) for g, c in self.cultures for w in WELLS]

    @staticmethod
    def name(group, culture):
        return f"{group} {culture}"

    def well(self, group, culture, w):
        return f"{self.name(group, culture)} w{w}"

    def cell(self, group, culture, w, minute):
        if (group, culture, w, minute) == self.blank_well:
            return None
        if (group, culture, minute) == self.blank_culture:
            return None
        return well_od(group, culture, w, minute)

    def rows(self):
        out = []
        for minute in MINUTES:
            cells = [self.cell(g, c, w, minute) for g, c in self.cultures for w in WELLS]
            out.append(",".join([str(minute), *("" if v is None else str(v) for v in cells)]))
        return out

    def culture_value(self, group, culture, minute):
        """The mean of the wells that were read; none when no well was read."""
        read = [self.cell(group, culture, w, minute) for w in WELLS]
        read = [v for v in read if v is not None]
        return float(np.mean(read)) if read else None

    def curve(self, group, culture):
        pairs = [(m, self.culture_value(group, culture, m)) for m in MINUTES]
        return [(m, v) for m, v in pairs if v is not None]

    def area(self, group, culture):
        minutes, values = zip(*self.curve(group, culture), strict=True)
        return float(np.trapezoid(values, minutes))


def ids(version):
    return {c.name: c.column_id for c in version.columns}


def read(datasets, session, version, columns):
    reader = datasets.open_table(session, version.dataset_version_id)
    try:
        return reader.column_values(columns)
    finally:
        reader.close()


def lineage(datasets, session, version_id):
    kinds = []
    while version_id:
        record = datasets.transformation_for(session, version_id)
        kinds.append(record.kind)
        inputs = [i.dataset_version_id for i in record.inputs if i.dataset_version_id]
        version_id = inputs[0] if inputs else None
    return kinds


class Route:
    """The route of the gate up to the areas, shared by both cases."""

    def __init__(self, tmp_path, plate: Plate):
        self.plate = plate
        self.projects = services.create_project_service()
        self.root = tmp_path / "Growth gate"
        self.projects.create_project(self.root, "Growth gate")
        self.datasets = services.create_dataset_service()
        self.experiments = services.create_experiment_service()
        self.analyses = service_for(REngine(Path(REAL_RSCRIPT)))
        self.graphs = services.create_graph_service()
        source = write(tmp_path / "plate.csv", ",".join(plate.header), plate.rows())
        with self.projects.open_project(self.root) as session:
            self.imported = import_csv(session, source, "Plate reader")
        assert self.imported.row_count == len(MINUTES)

    def to_cultures(self, session):
        """Wells summarised per culture, then each culture column made one unit."""
        plate, datasets = self.plate, self.datasets
        version = datasets.get_version(session, self.imported.dataset_version_id)
        c = ids(version)
        sets = tuple(
            RepeatSet(plate.name(g, k), tuple(c[plate.well(g, k, w)] for w in WELLS))
            for g, k in plate.cultures
        )
        summary = datasets.transform(
            session,
            SummariseRepeats(
                version.dataset_version_id, sets, RepeatStatistic.MEAN, MissingRepeats.USE_PRESENT
            ),
        )
        s = ids(summary)
        names = [plate.name(g, k) for g, k in plate.cultures]
        self.cultures = datasets.transform(
            session,
            UnitsFromColumns(
                summary.dataset_version_id, tuple(s[n] for n in names),
                tuple(g for g, _ in plate.cultures), (s["time_min"],), "Culture", "Group",
                "OD", "Cultures over time", unit_per_column=True,
            ),
        )  # fmt: skip
        got = read(datasets, session, self.cultures, ["Culture", "time_min", "OD"])
        expected = [
            (plate.name(g, k), m, v) for g, k in plate.cultures for m, v in plate.curve(g, k)
        ]
        assert len(got["OD"]) == len(expected)
        for unit, minute, value, (e_unit, e_minute, e_value) in zip(
            got["Culture"], got["time_min"], got["OD"], expected, strict=True
        ):
            assert (unit, minute) == (e_unit, e_minute)
            assert math.isclose(value, e_value, rel_tol=REL), (unit, minute)
        return self.cultures

    def design(self, session):
        version, experiments = self.cultures, self.experiments
        c = ids(version)
        profile = experiments.profile_for_assistant(
            session, version.dataset_version_id, c["Culture"]
        )
        assert [col.name for col in profile.columns] == ["Group", "time_min", "OD"]
        n_units = len(self.plate.cultures)
        assert (profile.units, profile.most_rows_per_unit) == (n_units, len(MINUTES))
        asked = advise(AssistantAnswers(c["Culture"], group_column_id=c["Group"]), profile)
        assert asked.design_type is None and asked.question  # several rows: it asks first
        advice = advise(
            AssistantAnswers(
                c["Culture"], RowsDiffer.TIMES, time_column_id=c["time_min"],
                group_column_id=c["Group"],
            ),
            profile,
        )  # fmt: skip
        assert advice.ready and advice.design_type is DesignType.REPEATED_MEASURES
        time_id, group_id = advice.factor_column_ids
        assert (time_id, group_id) == (c["time_min"], c["Group"])
        proposal = experiments.propose_repeated_measures_design(
            session, version.dataset_version_id, c["Culture"], time_id, name="Growth",
            treatment_column_id=group_id, reference_level="Control", unit_type="culture",
        )  # fmt: skip
        assert not proposal.has_errors, [i.message for i in proposal.issues]
        design = dataclasses.replace(proposal.design, independence_confirmed=True)
        assert len(design.units) == n_units  # cultures, not wells or readings
        mapping = DatasetMapping(
            version.dataset_version_id, c["Culture"],
            (("time_min", time_id), ("Group", group_id)), (c["OD"],),
        )  # fmt: skip
        growth = experiments.create_experiment(session, design, mapping).experiment_id
        stored = experiments.latest_validation(session, growth, version.dataset_version_id)
        assert stored.validation.status is not ValidationStatus.INVALID
        return growth

    def describe_and_draw(self, session, growth):
        plate, version = self.plate, self.cultures
        plan = self.analyses.plan_descriptives(session, growth, version.dataset_version_id)
        assert plan.ready, [i.message for i in plan.issues]
        described = self.analyses.run(session, plan)
        assert described.execution.status in DONE, described.execution
        assert isinstance(described.result, DescriptivesResult)
        series = {s.label: s for s in described.result.series}
        assert len(series) == len(GROUPS) * len(MINUTES)
        for group in GROUPS:
            for minute in MINUTES:
                raw = [plate.culture_value(g, k, minute) for g, k in plate.cultures if g == group]
                raw = [v for v in raw if v is not None]
                summary = series[f"{group} × {minute}"]
                assert summary.n == len(raw)
                assert math.isclose(summary.mean, np.mean(raw), rel_tol=REL)
                if len(raw) > 1:
                    assert math.isclose(summary.sd, np.std(raw, ddof=1), rel_tol=REL)
                else:
                    assert summary.sd is None  # one unit has no spread, never 0
        spec = self.graphs.spec_from_analysis(
            session, described.analysis_id, described.revision, GraphType.TIME_COURSE
        )
        resolved = self.graphs.resolve(session, spec)
        assert resolved.result.errors == [], resolved.result.errors
        drawing = resolved.result.drawing
        assert drawing.tick_positions == tuple(float(m) for m in MINUTES)
        for drawn in drawing.groups:
            stored = series[drawn.level]
            assert (drawn.centre, drawn.lower, drawn.upper) == (
                stored.mean, stored.ci_lower, stored.ci_upper,
            )  # fmt: skip
        assert "no test is shown" in resolved.legend
        self.course = self.graphs.save(session, "Growth over time", spec)
        return resolved

    def areas(self, session):
        plate, datasets, version = self.plate, self.datasets, self.cultures
        c = ids(version)
        areas = datasets.transform(
            session,
            SummaryMeasures(
                version.dataset_version_id, c["Culture"], c["time_min"], c["OD"], c["Group"],
                SummaryMeasure.AREA, MissingTimes.USE_PRESENT, "OD area", "Growth areas",
            ),
        )  # fmt: skip
        got = read(datasets, session, areas, ["Culture", "OD area"])
        got = dict(zip(got["Culture"], got["OD area"], strict=True))
        assert len(got) == len(plate.cultures)
        for g, k in plate.cultures:
            assert math.isclose(got[plate.name(g, k)], plate.area(g, k), rel_tol=REL)
        a = ids(areas)
        proposal = self.experiments.propose_design(
            session, areas.dataset_version_id, a["Culture"], a["Group"], name="Growth areas",
            reference_level="Control", unit_type="culture",
        )  # fmt: skip
        design = dataclasses.replace(proposal.design, independence_confirmed=True)
        mapping = DatasetMapping(
            areas.dataset_version_id, a["Culture"], (("Group", a["Group"]),), (a["OD area"],)
        )
        compared = self.experiments.create_experiment(session, design, mapping).experiment_id
        return areas, compared


def test_three_cultures_per_group_reach_a_release_1_test_through_the_area(tmp_path):
    plate = Plate(3, blank_well=("Treated", 2, 3, 20), blank_culture=("Control", 1, 45))
    route = Route(tmp_path, plate)
    projects, datasets, graphs = route.projects, route.datasets, route.graphs
    with projects.open_project(route.root) as session:  # opened again: nothing in memory
        cultures = route.to_cultures(session)
        record = datasets.transformation_for(session, cultures.dataset_version_id)
        assert record.parameters["results"]["missing_readings"] == 1  # Control 1 at 45 min
        growth = route.design(session)
        resolved = route.describe_and_draw(session, growth)
        gap = next(s for s in resolved.result.drawing.series if len(s.x) == len(MINUTES) - 1)
        assert 45.0 not in gap.x and len(gap.runs) == 2  # never bridged
        areas, compared = route.areas(session)

        plan = route.analyses.plan_comparison(
            session, compared, areas.dataset_version_id, method=AnalysisMethod.WELCH_T
        )
        assert plan.ready, [i.message for i in plan.issues]
        welch = route.analyses.run(session, plan)
        assert welch.execution.status in DONE, welch.execution
        assert welch.result.experimental_units == 6  # cultures, not 18 wells
        control = [plate.area("Control", k) for k in (1, 2, 3)]
        treated = [plate.area("Treated", k) for k in (1, 2, 3)]
        ref = stats.ttest_ind(control, treated, equal_var=False)
        test = welch.result.test
        assert math.isclose(abs(test.statistic), abs(ref.statistic), rel_tol=REL_T), test
        assert math.isclose(test.df, ref.df, rel_tol=REL_T), test
        assert math.isclose(test.p_value, ref.pvalue, rel_tol=REL_P), test
        spec = graphs.spec_from_analysis(
            session, welch.analysis_id, welch.revision, GraphType.STRIP
        )
        assert graphs.resolve(session, spec).result.errors == []
        graphs.save(session, "Growth areas", spec)

        assert lineage(datasets, session, areas.dataset_version_id) == [
            TransformationKind.SUMMARY_MEASURES,
            TransformationKind.UNITS_FROM_COLUMNS,
            TransformationKind.SUMMARISE_REPEATS,
            TransformationKind.IMPORT,
        ]
        for version in (areas, cultures):
            reproduced = datasets.reproduce(session, version.dataset_version_id)
            assert reproduced.status is ReproductionStatus.REPRODUCED, reproduced.differences
        drawing = resolved.result.drawing

    with projects.open_project(route.root) as session:  # read back from the project
        assert {g.name for g in graphs.list(session)} == {"Growth over time", "Growth areas"}
        again = graphs.resolve(session, graphs.get(session, route.course.graph_id).spec)
        assert again.result.errors == [] and again.result.drawing.groups == drawing.groups


def test_one_culture_per_group_is_described_but_never_compared(tmp_path):
    """The owner's experiment: three wells of one culture per group are one unit each."""
    route = Route(tmp_path, Plate(1))
    with route.projects.open_project(route.root) as session:
        route.to_cultures(session)
        growth = route.design(session)
        resolved = route.describe_and_draw(session, growth)
        assert all(g.lower is None and g.upper is None for g in resolved.result.drawing.groups)
        assert resolved.result.notes  # the missing bars are said, not hidden
        areas, compared = route.areas(session)
        plan = route.analyses.plan_comparison(
            session, compared, areas.dataset_version_id, method=AnalysisMethod.WELCH_T
        )
        assert not plan.ready
        assert any("single experimental unit" in i.message for i in plan.issues), [
            i.message for i in plan.issues
        ]
