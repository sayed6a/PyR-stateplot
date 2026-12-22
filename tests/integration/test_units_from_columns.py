"""One row per unit made from the cells of value columns (M10 slice 4, ADR-029)."""

from __future__ import annotations

import pytest

from pyr_stateplot.bootstrap import services
from pyr_stateplot.domain.data_tables import DataTableDraft, ReplicateKind, TableKind
from pyr_stateplot.domain.dataset import ColumnRole, DataType, MeasurementLevel
from pyr_stateplot.domain.errors import DuplicateDatasetNameError, TransformationError
from pyr_stateplot.domain.operations import UnitsFromColumns
from pyr_stateplot.domain.transformation import ReproductionStatus, TransformationKind
from pyr_stateplot.infrastructure.transform import units as units_module

# A Groups table: each filled cell is one unit; the groups have different sizes.
GROUP_ROWS = [("4.1", "5.0", "6.2"), ("4.4", "", "6.0"), ("", "5.3", "")]


@pytest.fixture
def session(tmp_path):
    projects = services.create_project_service()
    root = tmp_path / "Units"
    projects.create_project(root, "Units")
    with projects.open_project(root) as session:
        yield session, services.create_dataset_service()


def typed(session, kind, rows, name, replicates=None):
    session, datasets = session
    start = DataTableDraft.starting(kind)
    draft = DataTableDraft(kind, start.columns, tuple(rows), replicates)
    return datasets.create_data_table(session, draft, name)


def ids(version):
    return {c.name: c.column_id for c in version.columns}


def read(datasets, session, version):
    reader = datasets.open_table(session, version.dataset_version_id)
    try:
        return reader.column_values(list(reader.column_names))
    finally:
        reader.close()


def groups_operation(version, **changes):
    c = ids(version)
    values = dict(
        source_version_id=version.dataset_version_id,
        value_column_ids=(c["Group A"], c["Group B"], c["Group C"]),
        groups=("Group A", "Group B", "Group C"),
        keep_column_ids=(),
        unit_to="Unit",
        group_to="Group",
        value_to="Value",
        dataset_name="Units by group",
        note="one row per animal",
    )
    values.update(changes)
    return UnitsFromColumns(**values)


def test_a_groups_table_becomes_one_row_per_filled_cell(session):
    s, datasets = session
    version = typed(session, TableKind.GROUPS, GROUP_ROWS, "Weights")
    made = datasets.transform(s, groups_operation(version))
    assert made.dataset_id != version.dataset_id and made.dataset_name == "Units by group"
    assert [c.name for c in made.columns] == ["Unit", "Group", "Value"]
    unit, group, value = made.columns
    assert (unit.role, unit.data_type) == (ColumnRole.EXPERIMENTAL_UNIT_ID, DataType.STRING)
    assert (group.role, group.measurement_level) == (ColumnRole.GROUP, MeasurementLevel.NOMINAL)
    assert group.levels == ("Group A", "Group B", "Group C")
    assert (value.role, value.data_type) == (ColumnRole.OUTCOME, DataType.FLOAT64)
    values = read(datasets, s, made)
    assert values["Unit"] == [
        "Group A · row 1",
        "Group A · row 2",
        "Group B · row 1",
        "Group B · row 3",
        "Group C · row 1",
        "Group C · row 2",
    ]
    assert values["Group"] == ["Group A"] * 2 + ["Group B"] * 2 + ["Group C"] * 2
    assert values["Value"] == [4.1, 4.4, 5.0, 5.3, 6.2, 6.0]  # every value exactly as typed
    record = datasets.transformation_for(s, made.dataset_version_id)
    assert record.kind is TransformationKind.UNITS_FROM_COLUMNS
    assert record.parameters["note"] == "one row per animal"
    results = record.parameters["results"]
    assert results["rows"] == 6 and results["blank_cells_left_out"] == 3
    assert results["left_out_cells"] == [
        {"column": "Group A", "row": 3},
        {"column": "Group B", "row": 2},
        {"column": "Group C", "row": 3},
    ]
    assert results["left_out_cells_listed_in_full"] is True
    assert len(datasets.list_versions(s, version.dataset_id)) == 1  # the table is unchanged
    result = datasets.reproduce(s, made.dataset_version_id)
    assert result.status is ReproductionStatus.REPRODUCED, result.differences


def test_an_x_y_table_keeps_x_beside_each_reading(session):
    s, datasets = session
    rows = [("0", "1.0", "1.1"), ("5", "2.0", ""), ("10", "", "3.2")]
    version = typed(session, TableKind.XY, rows, "Dose", ReplicateKind.UNITS)
    c = ids(version)
    operation = UnitsFromColumns(
        version.dataset_version_id,
        (c["Y 1"], c["Y 2"]),
        ("Y", "Y"),
        (c["X"],),
        "Unit",
        None,
        "Y",
        "Dose units",
    )
    made = datasets.transform(s, operation)
    assert [c.name for c in made.columns] == ["Unit", "X", "Y"]
    values = read(datasets, s, made)
    assert values["Unit"] == ["Y 1 · row 1", "Y 1 · row 2", "Y 2 · row 1", "Y 2 · row 3"]
    assert values["X"] == [0.0, 5.0, 0.0, 10.0]
    assert values["Y"] == [1.0, 2.0, 1.1, 3.2]
    assert made.columns[1].column_id != c["X"]  # a new dataset has its own column ids
    result = datasets.reproduce(s, made.dataset_version_id)
    assert result.status is ReproductionStatus.REPRODUCED, result.differences


def test_only_the_first_cells_left_out_are_listed(session, monkeypatch):
    s, datasets = session
    monkeypatch.setattr(units_module, "LISTED", 2)
    version = typed(session, TableKind.GROUPS, GROUP_ROWS, "Weights")
    made = datasets.transform(s, groups_operation(version))
    results = datasets.transformation_for(s, made.dataset_version_id).parameters["results"]
    assert results["blank_cells_left_out"] == 3 and len(results["left_out_cells"]) == 2
    assert results["left_out_cells_listed_in_full"] is False


@pytest.mark.parametrize(
    ("changes", "match"),
    [
        (lambda c: {"value_column_ids": (), "groups": ()}, "at least one value column"),
        (lambda c: {"groups": ("Group A", "Group B")}, "one group for each value column"),
        (lambda c: {"groups": ("Group A", " ", "Group C")}, "needs a group"),
        (lambda c: {"group_to": None}, "a group column is needed"),
        (lambda c: {"keep_column_ids": (c["Group A"],)}, "both kept and a value column"),
        (lambda c: {"value_to": "unit"}, "'unit' is used twice"),
        (lambda c: {"group_to": " "}, "needs a name"),
    ],
)
def test_choices_that_do_not_make_units_are_refused(session, changes, match):
    s, datasets = session
    version = typed(session, TableKind.GROUPS, GROUP_ROWS, "Weights")
    with pytest.raises(TransformationError) as caught:
        datasets.transform(s, groups_operation(version, **changes(ids(version))))
    error = caught.value
    assert any(match in text for text in [error.message, *error.problems]), error
    assert [d.dataset_name for d in datasets.list_datasets(s)] == ["Weights"]  # nothing stored


def test_a_dataset_name_already_used_is_refused(session):
    s, datasets = session
    version = typed(session, TableKind.GROUPS, GROUP_ROWS, "Weights")
    with pytest.raises(DuplicateDatasetNameError):
        datasets.transform(s, groups_operation(version, dataset_name="Weights"))


def test_value_columns_of_different_measurements_are_refused(session):
    s, datasets = session
    rows = [("a", "1", "x"), ("b", "2", "y")]
    version = typed(session, TableKind.BLANK, rows, "Mixed")
    c = ids(version)
    operation = UnitsFromColumns(
        version.dataset_version_id,
        (c["Column 2"], c["Column 3"]),
        ("G", "G"),
        (),
        "Unit",
        None,
        "Value",
        "Mixed units",
    )
    with pytest.raises(TransformationError) as caught:
        datasets.transform(s, operation)
    assert "'Column 3' does not hold numbers" in caught.value.problems


# ---------------------------------------------------------------- one unit per column (M11)
# A growth curve as a plate reader exports it: one row per time, one column per culture.
CURVE_ROWS = [
    "0,0.051,0.049,0.052",
    "5,0.080,0.071,",
    "10,0.150,0.122,0.090",
    "15,0.260,0.210,0.130",
]


def imported(session, header, rows, name):
    from tests.fixtures.demo import import_csv
    from tests.integration.test_measured_variables_design import write

    s, _ = session
    return import_csv(s, write(s.root / f"{name}.csv", header, rows), name)


def curve_operation(version, **changes):
    c = ids(version)
    values = dict(
        source_version_id=version.dataset_version_id,
        value_column_ids=(c["C1"], c["C2"], c["T1"]),
        groups=("Control", "Control", "Treated"),
        keep_column_ids=(c["time_min"],),
        unit_to="Culture",
        group_to="Group",
        value_to="OD",
        dataset_name="Cultures over time",
        unit_per_column=True,
    )
    values.update(changes)
    return UnitsFromColumns(**values)


def test_each_column_of_a_time_course_becomes_one_unit_at_every_time(session):
    from pyr_stateplot.domain.operation_plans import from_parameters, to_parameters

    s, datasets = session
    version = imported(session, "time_min,C1,C2,T1", CURVE_ROWS, "Plate")
    made = datasets.transform(s, curve_operation(version))
    assert [c.name for c in made.columns] == ["Culture", "Group", "time_min", "OD"]
    unit, group, time, od = made.columns
    assert unit.role is ColumnRole.EXPERIMENTAL_UNIT_ID
    assert unit.description == "The name of the value column: each column is one unit"
    assert group.role is ColumnRole.GROUP and od.role is ColumnRole.OUTCOME
    assert time.data_type is version.columns[0].data_type  # the time keeps its type
    values = read(datasets, s, made)
    assert values["Culture"] == ["C1"] * 4 + ["C2"] * 4 + ["T1"] * 3  # T1 at 5 min is blank
    assert values["Group"] == ["Control"] * 8 + ["Treated"] * 3
    assert values["time_min"] == [0, 5, 10, 15, 0, 5, 10, 15, 0, 10, 15]
    assert values["OD"] == [0.051, 0.08, 0.15, 0.26, 0.049, 0.071, 0.122, 0.21, 0.052, 0.09, 0.13]
    record = datasets.transformation_for(s, made.dataset_version_id)
    results = record.parameters["results"]
    assert (results["units"], results["missing_readings"]) == (3, 1)
    assert "blank_cells_left_out" not in results
    assert results["left_out_cells"] == [{"column": "T1", "row": 2}]
    assert record.parameters["unit_per_column"] is True
    rebuilt = from_parameters(record.kind, record.parameters, version)
    assert rebuilt.unit_per_column is True
    assert to_parameters(curve_operation(version))["unit_per_column"] is True
    assert datasets.reproduce(s, made.dataset_version_id).status is ReproductionStatus.REPRODUCED


def test_a_record_made_before_the_per_column_choice_still_rebuilds_cell_units(session):
    from pyr_stateplot.domain.operation_plans import from_parameters, to_parameters

    s, _ = session
    version = typed(session, TableKind.GROUPS, GROUP_ROWS, "Weights")
    parameters = to_parameters(groups_operation(version))
    del parameters["unit_per_column"]  # as stored by M10
    rebuilt = from_parameters(TransformationKind.UNITS_FROM_COLUMNS, parameters, version)
    assert rebuilt.unit_per_column is False


def test_wells_of_one_culture_are_summarised_first_then_each_culture_is_one_unit(session):
    from pyr_stateplot.domain.operations import (
        MissingRepeats,
        RepeatSet,
        RepeatStatistic,
        SummariseRepeats,
    )

    s, datasets = session
    rows = ["0,0.05,0.06,0.04,0.05,0.05,0.05", "5,0.10,0.12,0.11,0.07,0.08,0.06"]
    plate = imported(session, "time_min,C_w1,C_w2,C_w3,T_w1,T_w2,T_w3", rows, "Wells")
    c = ids(plate)
    sets = (
        RepeatSet("Control", (c["C_w1"], c["C_w2"], c["C_w3"])),
        RepeatSet("Treated", (c["T_w1"], c["T_w2"], c["T_w3"])),
    )
    summary = datasets.transform(
        s,
        SummariseRepeats(
            plate.dataset_version_id, sets, RepeatStatistic.MEAN, MissingRepeats.REQUIRE_ALL
        ),
    )
    m = ids(summary)
    made = datasets.transform(
        s,
        UnitsFromColumns(
            summary.dataset_version_id, (m["Control"], m["Treated"]), ("Control", "Treated"),
            (m["time_min"],), "Culture", "Group", "OD", "Cultures", unit_per_column=True,
        ),
    )  # fmt: skip
    values = read(datasets, s, made)
    assert values["Culture"] == ["Control", "Control", "Treated", "Treated"]  # 2 units, not 6
    assert values["OD"] == pytest.approx([0.05, 0.11, 0.05, 0.07], rel=1e-12)
    record = datasets.transformation_for(s, made.dataset_version_id)
    assert record.parameters["results"]["units"] == 2


@pytest.mark.parametrize(
    ("rows", "match"),
    [
        (["0,1,2,3", "5,1,2,3", "5,2,3,4"], "names 1 row"),
        (["0,1,2,3", ",1,2,3"], "1 row"),
    ],
)
def test_a_time_column_that_does_not_name_each_row_once_is_refused(session, rows, match):
    s, datasets = session
    version = imported(session, "time_min,C1,C2,T1", rows, "Bad")
    with pytest.raises(TransformationError, match=match) as refused:
        datasets.transform(s, curve_operation(version))
    assert refused.value.user_action
    assert len(datasets.list_datasets(s)) == 1  # nothing stored


def test_each_column_as_a_unit_needs_the_time_column(session):
    s, datasets = session
    version = imported(session, "time_min,C1,C2,T1", CURVE_ROWS, "Plate")
    with pytest.raises(TransformationError, match="keep the column that says the time"):
        datasets.transform(s, curve_operation(version, keep_column_ids=()))
