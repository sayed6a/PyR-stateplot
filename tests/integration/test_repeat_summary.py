"""Technical repeats summarised per unit, as a recorded step (M10 slice 3, ADR-029)."""

from __future__ import annotations

import math
import statistics

import pytest

from pyr_stateplot.bootstrap import services
from pyr_stateplot.domain.data_tables import ColumnKind, DataTableDraft, TableColumn, TableKind
from pyr_stateplot.domain.dataset import DataType
from pyr_stateplot.domain.errors import TransformationError
from pyr_stateplot.domain.operations import (
    MissingRepeats,
    RepeatSet,
    RepeatStatistic,
    SummariseRepeats,
)
from pyr_stateplot.domain.transformation import ReproductionStatus, TransformationKind

# One unit per row; three technical repeats (wells) of one optical density reading each.
ROWS = [
    ("S1", "0.10", "0.12", "0.11", "7"),
    ("S2", "0.20", "", "0.26", "8"),
    ("S3", "", "", "", "9"),
    ("S4", "0.1", "0.2", "0.3", "10"),
    ("S5", "1e-1", "0.7", "0.4", ""),
]


@pytest.fixture
def table(tmp_path):
    projects = services.create_project_service()
    root = tmp_path / "Repeats"
    projects.create_project(root, "Repeats")
    datasets = services.create_dataset_service()
    columns = (
        TableColumn("Sample", ColumnKind.LABEL),
        TableColumn("OD 1", ColumnKind.VALUE),
        TableColumn("OD 2", ColumnKind.VALUE),
        TableColumn("OD 3", ColumnKind.VALUE),
        TableColumn("Age", ColumnKind.VALUE),
    )
    draft = DataTableDraft(TableKind.MEASURED_VARIABLES, columns, tuple(ROWS))
    with projects.open_project(root) as session:
        version = datasets.create_data_table(session, draft, "Wells")
        yield session, datasets, version


def ids(version):
    return {c.name: c.column_id for c in version.columns}


def read(datasets, session, version):
    reader = datasets.open_table(session, version.dataset_version_id)
    try:
        return reader.column_values(list(reader.column_names))
    finally:
        reader.close()


def od_set(version, name="OD"):
    c = ids(version)
    return RepeatSet(name, (c["OD 1"], c["OD 2"], c["OD 3"]))


def present(row):
    return [float(v) for v in row[1:4] if v]


def test_the_mean_of_the_repeats_present_with_their_number(table):
    session, datasets, version = table
    operation = SummariseRepeats(
        version.dataset_version_id,
        (od_set(version),),
        RepeatStatistic.MEAN,
        MissingRepeats.USE_PRESENT,
        "three wells per sample",
    )
    summarised = datasets.transform(session, operation)
    assert summarised.dataset_id == version.dataset_id and summarised.version_number == 2
    assert [c.name for c in summarised.columns] == ["Sample", "OD", "OD (repeats used)", "Age"]
    od, count = summarised.columns[1], summarised.columns[2]
    assert od.data_type is DataType.FLOAT64 and count.data_type is DataType.INT64
    assert od.description == "Mean of the technical repeats OD 1, OD 2, OD 3"
    values = read(datasets, session, summarised)
    expected = [statistics.fmean(present(r)) if present(r) else None for r in ROWS]
    for got, want in zip(values["OD"], expected, strict=True):
        assert (got is None and want is None) or math.isclose(got, want, rel_tol=1e-15)
    assert values["OD (repeats used)"] == [3, 2, 0, 3, 3]
    assert values["Sample"] == ["S1", "S2", "S3", "S4", "S5"]
    assert values["Age"] == [7.0, 8.0, 9.0, 10.0, None]  # other columns unchanged
    record = datasets.transformation_for(session, summarised.dataset_version_id)
    assert record.kind is TransformationKind.SUMMARISE_REPEATS
    assert record.parameters["statistic"] == "mean"
    assert record.parameters["missing"] == "use_present"
    assert record.parameters["note"] == "three wells per sample"
    assert record.parameters["results"]["units_with_missing_repeats"] == 2
    assert record.parameters["results"]["missing_results"] == 1
    # the repeats stay in the earlier version
    assert [c.name for c in datasets.get_version(session, version.dataset_version_id).columns][
        1:4
    ] == ["OD 1", "OD 2", "OD 3"]
    result = datasets.reproduce(session, summarised.dataset_version_id)
    assert result.status is ReproductionStatus.REPRODUCED, result.differences


def test_the_median_and_units_with_a_missing_repeat_left_without_a_summary(table):
    session, datasets, version = table
    operation = SummariseRepeats(
        version.dataset_version_id,
        (od_set(version, "OD median"),),
        RepeatStatistic.MEDIAN,
        MissingRepeats.REQUIRE_ALL,
    )
    summarised = datasets.transform(session, operation)
    values = read(datasets, session, summarised)
    assert values["OD median"] == [0.11, None, None, 0.2, 0.4]
    assert values["OD median (repeats used)"] == [3, 2, 0, 3, 3]
    assert summarised.columns[1].description.startswith("Median of the technical repeats")
    result = datasets.reproduce(session, summarised.dataset_version_id)
    assert result.status is ReproductionStatus.REPRODUCED, result.differences


def test_an_even_number_of_repeats_has_the_mean_of_the_middle_two_as_median(table):
    session, datasets, version = table
    c = ids(version)
    operation = SummariseRepeats(
        version.dataset_version_id,
        (RepeatSet("Two", (c["OD 1"], c["OD 3"])),),
        RepeatStatistic.MEDIAN,
        MissingRepeats.USE_PRESENT,
    )
    values = read(datasets, session, datasets.transform(session, operation))
    pairs = [[float(v) for v in (r[1], r[3]) if v] for r in ROWS]
    assert values["Two"] == [statistics.median(p) if p else None for p in pairs]
    assert values["Two"][3] == 0.2  # (0.1 + 0.3) / 2, the exact binary result


@pytest.mark.parametrize(
    ("sets", "match"),
    [
        (lambda c: (), "at least one set"),
        (lambda c: (RepeatSet("OD", (c["OD 1"],)),), "between 2 and"),
        (lambda c: (RepeatSet("X", (c["Sample"], c["OD 1"])),), "'Sample' does not hold numbers"),
        (
            lambda c: (
                RepeatSet("A", (c["OD 1"], c["OD 2"])),
                RepeatSet("B", (c["OD 2"], c["OD 3"])),
            ),
            "already in another set",
        ),
        (lambda c: (RepeatSet("Age", (c["OD 1"], c["OD 2"])),), "'Age' is already taken"),
        (lambda c: (RepeatSet("OD", (c["OD 1"], c["OD 1"])),), "chosen twice"),
        (lambda c: (RepeatSet(" ", (c["OD 1"], c["OD 2"])),), "no name"),
    ],
)
def test_sets_that_are_not_technical_repeats_are_refused(table, sets, match):
    session, datasets, version = table
    operation = SummariseRepeats(
        version.dataset_version_id,
        sets(ids(version)),
        RepeatStatistic.MEAN,
        MissingRepeats.USE_PRESENT,
    )
    with pytest.raises(TransformationError) as caught:
        datasets.transform(session, operation)
    error = caught.value
    assert any(match in text for text in [error.message, *error.problems]), error
    assert len(datasets.list_versions(session, version.dataset_id)) == 1  # nothing stored
