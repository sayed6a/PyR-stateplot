"""M3 domain rules for edits and transformations (ADR-018)."""

from __future__ import annotations

import datetime as dt

import pytest

from pyr_stateplot.domain.dataset import (
    ColumnInfo,
    ColumnLimits,
    ColumnRole,
    DatasetVersionInfo,
    DataType,
    MeasurementLevel,
)
from pyr_stateplot.domain.errors import InvalidColumnSpecError, TransformationError
from pyr_stateplot.domain.operation_plans import (
    KINDS,
    from_parameters,
    plan,
    to_parameters,
)
from pyr_stateplot.domain.operations import (
    CellEdit,
    ChangeType,
    ConditionOp,
    DeriveColumn,
    DeriveOperation,
    EditCells,
    FilterRows,
    MissingRepeats,
    MissingTimes,
    RepeatSet,
    RepeatStatistic,
    ReshapeLonger,
    ReshapeWider,
    RowCondition,
    SummariseRepeats,
    SummaryMeasure,
    SummaryMeasures,
    UnitsFromColumns,
    decode_value,
    encode_value,
    parse_cell_text,
    value_problem,
    value_text,
)
from pyr_stateplot.domain.transformation import TransformationKind


def col(position, name, data_type, **fields):
    return ColumnInfo(
        f"c{position}",
        position,
        name,
        data_type,
        fields.pop("role", None),
        fields.pop("measurement_level", None),
        fields.pop("unit", None),
        None,
        {},
        **fields,
    )


COLUMNS = (
    col(0, "unit", DataType.STRING, role=ColumnRole.EXPERIMENTAL_UNIT_ID),
    col(
        1,
        "dose",
        DataType.STRING,
        measurement_level=MeasurementLevel.ORDINAL,
        levels=("low", "high"),
    ),
    col(2, "score", DataType.INT64),
    col(3, "conc", DataType.FLOAT64, unit="ng/mL", limits=ColumnLimits(0.1, None, None)),
    col(4, "ok", DataType.BOOLEAN),
    col(5, "visit", DataType.DATE, date_format="DD/MM/YYYY"),
    col(6, "taken", DataType.DATETIME, date_format="YYYY-MM-DD"),
    col(7, "repeat", DataType.FLOAT64, unit="ng/mL", limits=ColumnLimits(0.1, None, None)),
)
VERSION = DatasetVersionInfo(
    "d", "Data", None, "v1", 1, "parquet", "x.parquet", 3, len(COLUMNS), "0" * 64, 1, "t",
    None, {}, COLUMNS,
)  # fmt: skip
BY_NAME = {c.name: c for c in COLUMNS}


@pytest.mark.parametrize(
    "name, text, value",
    [
        ("unit", " U01 ", " U01 "),  # text is kept exactly
        ("score", "+7", 7),
        ("score", " -3 ", -3),
        ("conc", "1e-3", 0.001),
        ("conc", ".5", 0.5),
        ("ok", "true", True),
        ("ok", "FALSE", False),
        ("visit", "2026-02-28", dt.date(2026, 2, 28)),
        ("taken", "2026-02-28 07:05", dt.datetime(2026, 2, 28, 7, 5)),
        ("taken", "2026-02-28T07:05:09.25", dt.datetime(2026, 2, 28, 7, 5, 9, 250000)),
        ("dose", "high", "high"),
        ("conc", "", None),
    ],
)
def test_typed_text_becomes_values_of_the_column_type(name, text, value):
    parsed = parse_cell_text(text, BY_NAME[name])
    assert parsed == value and type(parsed) is type(value)


@pytest.mark.parametrize(
    "name, text, message",
    [
        ("score", "1.5", "whole numbers"),
        ("score", "99999999999999999999", "64-bit whole number"),
        ("conc", "1,5", "written with '.'"),
        ("conc", "1e999", "too large"),
        ("conc", "nan", "decimal numbers"),
        ("ok", "yes", "TRUE or FALSE"),
        ("visit", "28/02/2026", "YYYY-MM-DD"),  # the grid shows ISO, so ISO is typed
        ("visit", "2026-02-30", "real calendar date"),
        ("taken", "2026-02-28 25:00", "real date and time"),
        ("taken", "2026-02-28T07:05Z", "YYYY-MM-DD HH:MM"),
        ("dose", "medium", "not one of the levels"),
    ],
)
def test_text_that_is_not_a_value_of_the_column_is_refused(name, text, message):
    with pytest.raises(ValueError, match=message):
        parse_cell_text(text, BY_NAME[name])


def test_values_are_checked_by_exact_type():
    assert value_problem(True, BY_NAME["score"]) is not None  # a boolean is not a number
    assert value_problem(1, BY_NAME["conc"]) is not None  # decimals must be floats
    assert value_problem(float("inf"), BY_NAME["conc"]) is not None
    assert value_problem(dt.datetime(2026, 1, 1), BY_NAME["visit"]) is not None
    aware = dt.datetime(2026, 1, 1, tzinfo=dt.UTC)
    assert value_problem(aware, BY_NAME["taken"]) is not None
    assert value_problem(None, BY_NAME["dose"]) is None  # missing is always storable


@pytest.mark.parametrize(
    "value, kind",
    [
        (dt.date(2026, 1, 5), DataType.DATE),
        (dt.datetime(2026, 1, 5, 8, 30, 0, 1), DataType.DATETIME),
        (0.1, DataType.FLOAT64),
        (-3, DataType.INT64),
        (False, DataType.BOOLEAN),
        ("NA", DataType.STRING),
        (None, DataType.FLOAT64),
    ],
)
def test_values_round_trip_through_json(value, kind):
    assert decode_value(encode_value(value), kind) == value


def test_value_text_matches_the_grid():
    assert value_text(0.1) == "0.1"
    assert value_text(True) == "TRUE"
    assert value_text(dt.datetime(2026, 1, 5, 8, 30)) == "2026-01-05 08:30:00"
    assert value_text(None) == ""


OPERATIONS = [
    EditCells("v1", (CellEdit(0, "c3", 0.5), CellEdit(2, "c5", dt.date(2026, 1, 2))), "n"),
    ChangeType("v1", "c2", DataType.FLOAT64, measurement_level=MeasurementLevel.RATIO),
    DeriveColumn("v1", "log", DeriveOperation.LOG2, "c3", unit=None, note="why"),
    DeriveColumn("v1", "sum", DeriveOperation.ADD, "c3", other_column_id="c7"),
    FilterRows(
        "v1",
        (
            RowCondition("c6", ConditionOp.LESS, dt.datetime(2026, 1, 2, 3, 4)),
            RowCondition("c3", ConditionOp.IS_MISSING),
        ),
        False,
        "reason",
    ),
    ReshapeLonger("v1", ("c0",), ("c3", "c7"), "name", "value", "Long"),
    ReshapeWider("v1", ("c0",), "c1", "c3", "Wide"),
    SummariseRepeats(
        "v1", (RepeatSet("S", ("c3", "c7")),), RepeatStatistic.MEDIAN, MissingRepeats.REQUIRE_ALL
    ),
    UnitsFromColumns("v1", ("c3", "c7"), ("A", "B"), ("c0",), "Cell", "Group", "Value", "U", "w"),
    UnitsFromColumns("v1", ("c3",), ("A",), (), "Unit", None, "Value", "One group"),
    SummaryMeasures(
        "v1",
        "c0",
        "c2",
        "c3",
        "c1",
        SummaryMeasure.AREA,
        MissingTimes.USE_PRESENT,
        "AUC",
        "Per unit",
        start=0.0,
        end=14.0,
    ),  # fmt: skip
    SummaryMeasures(
        "v1",
        "c0",
        "c1",
        "c3",
        None,
        SummaryMeasure.VALUE_AT,
        MissingTimes.REQUIRE_ALL,
        "At",
        "At high",
        at="high",
    ),  # fmt: skip
]


@pytest.mark.parametrize("operation", OPERATIONS, ids=lambda o: type(o).__name__)
def test_parameters_rebuild_the_same_operation(operation):
    kind = KINDS[type(operation)]
    parameters = {**to_parameters(operation), "note": operation.note}
    assert from_parameters(kind, parameters, VERSION) == operation
    plan(operation, VERSION)  # and each is valid


def test_an_import_record_is_not_an_operation():
    with pytest.raises(TransformationError, match="cannot be run"):
        from_parameters(TransformationKind.IMPORT, {}, VERSION)


@pytest.mark.parametrize(
    "operation, message",
    [
        (EditCells("v1", ()), "No cell was changed"),
        (EditCells("v1", (CellEdit(0, "c3", 1.0), CellEdit(0, "c3", 2.0))), "changed twice"),
        (EditCells("v1", (CellEdit(3, "c3", 1.0),)), "not a row"),
        (EditCells("v1", (CellEdit(0, "nope", 1.0),)), "not a column"),
        (EditCells("v2", (CellEdit(0, "c3", 1.0),)), "different dataset version"),
        (ChangeType("v1", "c2", DataType.INT64), "already stored"),
        (ChangeType("v1", "c4", DataType.INT64), "cannot be changed directly"),
        (DeriveColumn("v1", "x", DeriveOperation.DIVIDE, "c3", constant=0.0), "zero"),
        (DeriveColumn("v1", "x", DeriveOperation.ADD, "c3"), "second column or a number"),
        (DeriveColumn("v1", "x", DeriveOperation.LOG, "c3", constant=2.0), "one column only"),
        (DeriveColumn("v1", "x", DeriveOperation.ADD, "c3", constant=float("nan")), "finite"),
        (DeriveColumn("v1", "x", DeriveOperation.LOG, "c4"), "not numeric"),
        (FilterRows("v1", (), True, "r"), "at least one condition"),
        (FilterRows("v1", (RowCondition("c0", ConditionOp.EQUAL, "U1"),), True, ""), "reason"),
        (
            FilterRows("v1", (RowCondition("c3", ConditionOp.IS_MISSING, 1.0),), True, "r"),
            "takes no value",
        ),
        (FilterRows("v1", (RowCondition("c3", ConditionOp.LESS),), True, "r"), "give a value"),
        (
            FilterRows("v1", (RowCondition("c3", ConditionOp.LESS, "1"),), True, "r"),
            "not a valid finite decimal",
        ),
        (ReshapeLonger("v1", ("c0",), ("c3",), "n", "v", "L"), "at least two"),
        (ReshapeLonger("v1", ("c3",), ("c3", "c7"), "n", "v", "L"), "both an identifier"),
        (ReshapeLonger("v1", ("c0",), ("c3", "c2"), "n", "v", "L"), "same kind"),
        (ReshapeLonger("v1", ("c0",), ("c3", "c7"), "n", "v", " "), "name"),
        (ReshapeWider("v1", (), "c1", "c3", "W"), "at least one identifier"),
        (ReshapeWider("v1", ("c0",), "c3", "c2", "W"), "text or whole numbers"),
        (ReshapeWider("v1", ("c0",), "c1", "c1", "W"), "different columns"),
        (ReshapeWider("v1", ("c0",), "c0", "c3", "W"), "cannot also be identifiers"),
    ],
)
def test_operations_are_checked_before_any_value_is_read(operation, message):
    with pytest.raises((TransformationError, InvalidColumnSpecError)) as caught:
        plan(operation, VERSION)
    error = caught.value
    texts = [error.message, *getattr(error, "problems", [])]
    assert any(message in text for text in texts), texts


def test_wide_to_long_never_mixes_units():
    from dataclasses import replace

    columns = tuple(replace(c, unit="µg/mL") if c.name == "repeat" else c for c in COLUMNS)
    version = replace(VERSION, columns=columns)
    with pytest.raises(TransformationError) as caught:
        plan(ReshapeLonger("v1", ("c0",), ("c3", "c7"), "n", "v", "L"), version)
    assert any("unit" in p for p in caught.value.problems), caught.value.problems


def test_ordering_needs_an_ordered_column():
    ordinal = FilterRows("v1", (RowCondition("c1", ConditionOp.GREATER, "low"),), True, "r")
    plan(ordinal, VERSION)  # ordinal with levels
    nominal = FilterRows("v1", (RowCondition("c0", ConditionOp.GREATER, "U1"),), True, "r")
    with pytest.raises(TransformationError, match="cannot be used"):
        plan(nominal, VERSION)


def test_plans_carry_metadata_and_lineage():
    derived = plan(
        DeriveColumn(
            "v1",
            "log_conc",
            DeriveOperation.LOG10,
            "c3",
            measurement_level=MeasurementLevel.INTERVAL,
        ),
        VERSION,
    )
    assert derived.columns[-1].data_type is DataType.FLOAT64
    assert derived.columns[-1].unit is None  # never copied: log units are not ng/mL
    assert derived.origins == (*(c.column_id for c in COLUMNS), None)
    longer = plan(ReshapeLonger("v1", ("c0",), ("c3", "c7"), "name", "value", "Long"), VERSION)
    assert longer.new_dataset_name == "Long"
    assert [c.name for c in longer.columns] == ["unit", "name", "value"]
    assert longer.columns[1].levels == ("conc", "repeat")
    assert longer.columns[2].unit == "ng/mL" and longer.columns[2].limits == ColumnLimits(0.1)
    changed = plan(ChangeType("v1", "c3", DataType.STRING), VERSION)
    assert changed.columns[3].data_type is DataType.STRING
    assert changed.columns[3].limits is None  # dropped because the change said so
