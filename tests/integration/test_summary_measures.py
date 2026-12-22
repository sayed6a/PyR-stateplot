"""Summary measures: each unit's measurements over time become one value (M11 slice 2).

Expected values are worked out by hand below and cross-checked with NumPy
(``np.trapezoid``, ``np.polyfit``); tolerance relative 1e-12, fixed before comparing.
"""

from __future__ import annotations

import dataclasses
import math

import numpy as np
import pytest

from pyr_stateplot.bootstrap import services
from pyr_stateplot.domain.analysis import AnalysisMethod
from pyr_stateplot.domain.dataset import ColumnRole, DataType
from pyr_stateplot.domain.errors import TransformationError
from pyr_stateplot.domain.experiment import DatasetMapping
from pyr_stateplot.domain.operations import MissingTimes, SummaryMeasure, SummaryMeasures
from pyr_stateplot.domain.transformation import ReproductionStatus, TransformationKind
from tests.fixtures.demo import import_csv
from tests.integration.test_measured_variables_design import write
from tests.integration.test_migration_006 import analysis_service as stub_service

REL = 1e-12
# chick, day, diet, weight. C2 has no row on day 4; C3 has a row on day 0 with no weight;
# C4 reaches its maximum (60) on days 2 and 4.
ROWS = [
    "C1,0,A,40", "C1,2,A,50", "C1,4,A,70", "C1,10,A,100",
    "C2,0,A,42", "C2,2,A,48", "C2,10,A,90",
    "C3,0,B,", "C3,2,B,55", "C3,4,B,80", "C3,10,B,120",
    "C4,10,B,58", "C4,0,B,41", "C4,2,B,60", "C4,4,B,60",
]  # fmt: skip


@pytest.fixture
def table(tmp_path):
    projects = services.create_project_service()
    projects.create_project(tmp_path / "Curves", "Curves")
    with projects.open_project(tmp_path / "Curves") as session:
        source = write(tmp_path / "curves.csv", "chick,day,diet,weight", ROWS)
        version = import_csv(session, source, "Curves")
        yield session, services.create_dataset_service(), version


def ids(version):
    return {c.name: c.column_id for c in version.columns}


def operation(version, measure, missing=MissingTimes.USE_PRESENT, **changes):
    c = ids(version)
    values = dict(
        source_version_id=version.dataset_version_id,
        unit_column_id=c["chick"],
        time_column_id=c["day"],
        value_column_id=c["weight"],
        group_column_id=c["diet"],
        measure=measure,
        missing=missing,
        summary_to="Weight summary",
        dataset_name=f"Chicks {measure} {missing}",
    )
    values.update(changes)
    return SummaryMeasures(**values)


def summarise(table, measure, missing=MissingTimes.USE_PRESENT, **changes):
    session, datasets, version = table
    made = datasets.transform(session, operation(version, measure, missing, **changes))
    reader = datasets.open_table(session, made.dataset_version_id)
    try:
        values = reader.column_values(list(reader.column_names))
    finally:
        reader.close()
    return made, values


def close(got, want):
    assert len(got) == len(want)
    for g, w in zip(got, want, strict=True):
        assert (g is None and w is None) or math.isclose(g, w, rel_tol=REL), (got, want)


def test_the_area_under_each_curve_with_the_times_present(table):
    session, datasets, version = table
    made, values = summarise(table, SummaryMeasure.AREA)
    assert made.dataset_name == "Chicks area use_present" and made.dataset_id != version.dataset_id
    assert [c.name for c in made.columns] == [
        "chick", "diet", "Weight summary", "Weight summary (times used)",
    ]  # fmt: skip
    unit, diet, summary, count = made.columns
    assert unit.role is ColumnRole.EXPERIMENTAL_UNIT_ID and diet.role is ColumnRole.GROUP
    assert summary.role is ColumnRole.OUTCOME and summary.data_type is DataType.FLOAT64
    assert summary.description.startswith("The area under the curve (trapezoid rule)")
    assert values["chick"] == ["C1", "C2", "C3", "C4"]
    assert values["diet"] == ["A", "A", "B", "B"]
    # C1: 2(40+50)/2 + 2(50+70)/2 + 6(70+100)/2; C2 joins day 2 to day 10; C3 lacks day 0,
    # so its area would need extrapolation and is missing.
    close(values["Weight summary"], [720.0, 642.0, None, 575.0])
    assert values["Weight summary (times used)"] == [4, 3, 3, 4]
    c1 = np.trapezoid([40, 50, 70, 100], [0, 2, 4, 10])
    assert math.isclose(values["Weight summary"][0], c1, rel_tol=REL)
    record = datasets.transformation_for(session, made.dataset_version_id)
    assert record.kind is TransformationKind.SUMMARY_MEASURES
    results = record.parameters["results"]
    assert results["times_in_range"] == ["0", "2", "4", "10"]
    assert results["units_without_summary"] == 1 and results["units_with_missing_times"] == 2
    assert results["missing_times"] == [
        {"unit": "C2", "missing_times": ["4"]},
        {"unit": "C3", "missing_times": ["0"]},
    ]
    assert len(datasets.list_versions(session, version.dataset_id)) == 1  # source unchanged
    result = datasets.reproduce(session, made.dataset_version_id)
    assert result.status is ReproductionStatus.REPRODUCED, result.differences


def test_requiring_every_time_leaves_incomplete_units_without_a_summary(table):
    _, values = summarise(table, SummaryMeasure.AREA, MissingTimes.REQUIRE_ALL)
    close(values["Weight summary"], [720.0, None, None, 575.0])
    _, values = summarise(table, SummaryMeasure.MAXIMUM, MissingTimes.REQUIRE_ALL)
    close(values["Weight summary"], [100.0, None, None, 60.0])


def test_maximum_its_time_and_the_value_at_a_time(table):
    _, values = summarise(table, SummaryMeasure.MAXIMUM)
    close(values["Weight summary"], [100.0, 90.0, 120.0, 60.0])
    _, values = summarise(table, SummaryMeasure.TIME_OF_MAXIMUM)
    close(values["Weight summary"], [10.0, 10.0, 10.0, 2.0])  # C4: the earlier of two maxima
    _, values = summarise(table, SummaryMeasure.VALUE_AT, at=4)
    close(values["Weight summary"], [70.0, None, 80.0, 60.0])
    assert values["Weight summary (times used)"] == [1, 0, 1, 1]


def test_the_slope_and_a_range(table):
    _, values = summarise(table, SummaryMeasure.SLOPE)
    expected = []
    for chick in ("C1", "C2", "C3", "C4"):
        points = sorted(
            (float(r.split(",")[1]), float(r.split(",")[3]))
            for r in ROWS
            if r.startswith(chick + ",") and r.split(",")[3]
        )
        expected.append(np.polyfit(*zip(*points, strict=True), 1)[0])
    close(values["Weight summary"], expected)
    assert math.isclose(values["Weight summary"][0], 340 / 56, rel_tol=REL)  # by hand
    _, values = summarise(table, SummaryMeasure.AREA, start=2.0, end=4.0)
    close(values["Weight summary"], [120.0, None, 135.0, 120.0])  # C2 lacks day 4


@pytest.mark.parametrize(
    ("changes", "match"),
    [
        ({"measure": SummaryMeasure.VALUE_AT}, "Choose the time"),
        ({"measure": SummaryMeasure.VALUE_AT, "at": 5}, "No unit was measured at 5"),
        ({"at": 4}, "Only the value at a time"),
        ({"start": 4.0, "end": 2.0}, "start before it ends"),
        ({"start": 4.0, "end": 9.0}, "holds 1 measured time"),
        ({"summary_to": "chick"}, "already taken"),
        ({"summary_to": " "}, "Name the summary column"),
        ({"time_column_id": "weight"}, "different columns"),
    ],
)
def test_choices_that_do_not_summarise_are_refused(table, changes, match):
    session, datasets, version = table
    c = ids(version)
    changes = {k: c.get(v, v) if k.endswith("_id") else v for k, v in changes.items()}
    measure = changes.pop("measure", SummaryMeasure.AREA)
    with pytest.raises(TransformationError) as caught:
        datasets.transform(session, operation(version, measure, **changes))
    error = caught.value
    assert any(match in text for text in [error.message, *error.problems]), error
    assert len(datasets.list_datasets(session)) == 1  # nothing stored


@pytest.mark.parametrize(
    ("extra", "match"),
    [
        (["C1,4,A,71"], "never averaged"),
        (["C5,0,A,40", "C5,2,B,41"], "one diet on every row"),
        (["C6,,A,40"], "have no day"),
        ([",4,A,40"], "have no unit"),
    ],
)
def test_rows_that_do_not_fit_one_value_per_unit_and_time_are_refused(tmp_path, extra, match):
    projects = services.create_project_service()
    projects.create_project(tmp_path / "Bad", "Bad")
    with projects.open_project(tmp_path / "Bad") as session:
        source = write(tmp_path / "bad.csv", "chick,day,diet,weight", ROWS + extra)
        version = import_csv(session, source, "Bad")
        datasets = services.create_dataset_service()
        with pytest.raises(TransformationError, match=match):
            datasets.transform(session, operation(version, SummaryMeasure.MAXIMUM))


def test_a_text_time_allows_only_the_value_at_a_time_and_the_maximum(tmp_path):
    projects = services.create_project_service()
    projects.create_project(tmp_path / "Text", "Text")
    rows = ["U1,before,A,1", "U1,after,A,3", "U2,before,B,2", "U2,after,B,5"]
    with projects.open_project(tmp_path / "Text") as session:
        version = import_csv(session, write(tmp_path / "t.csv", "chick,day,diet,weight", rows), "T")
        datasets = services.create_dataset_service()
        with pytest.raises(TransformationError, match="needs times stored as numbers"):
            datasets.transform(session, operation(version, SummaryMeasure.AREA))
        made = datasets.transform(
            session, operation(version, SummaryMeasure.VALUE_AT, at="after", dataset_name="At")
        )
        assert made.row_count == 2


def test_the_summary_goes_on_to_a_release_1_comparison(table):
    session, datasets, version = table
    made, _ = summarise(table, SummaryMeasure.MAXIMUM)
    m = ids(made)
    experiments = services.create_experiment_service()
    proposal = experiments.propose_design(
        session, made.dataset_version_id, m["chick"], m["diet"], name="Max", reference_level="A"
    )
    assert not proposal.has_errors and len(proposal.design.units) == 4
    design = dataclasses.replace(proposal.design, independence_confirmed=True)
    mapping = DatasetMapping(
        made.dataset_version_id, m["chick"], (("diet", m["diet"]),), (m["Weight summary"],)
    )
    experiment = experiments.create_experiment(session, design, mapping).experiment_id
    plan = stub_service().plan_comparison(
        session, experiment, made.dataset_version_id, method=AnalysisMethod.WELCH_T
    )
    assert plan.ready, [i.message for i in plan.issues]
