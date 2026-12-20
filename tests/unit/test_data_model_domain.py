"""M2 domain rules: date formats, declared levels, limits and metadata revisions."""

from __future__ import annotations

from dataclasses import replace

import pytest

from pyr_stateplot.domain.dataset import (
    DATE_FORMATS,
    ISO_DATE_FORMAT,
    MAX_LEVELS,
    ColumnInfo,
    ColumnLimits,
    ColumnRole,
    ColumnSpec,
    DatasetVersionInfo,
    DataType,
    MeasurementLevel,
    validate_column_specs,
)
from pyr_stateplot.domain.errors import InvalidColumnSpecError
from pyr_stateplot.domain.transformation import (
    ColumnMetadata,
    MetadataRevision,
    TransformationInput,
    validate_metadata_revision,
)

NOM = MeasurementLevel.NOMINAL
ORD = MeasurementLevel.ORDINAL


def check(**fields) -> ColumnSpec:
    spec = ColumnSpec(
        0, fields.pop("name", "x"), fields.pop("data_type", DataType.STRING), **fields
    )
    return validate_column_specs((spec,), 1)[0]


def problems(**fields) -> list[str]:
    with pytest.raises(InvalidColumnSpecError) as caught:
        check(**fields)
    return caught.value.details["problems"]


# --- dates -----------------------------------------------------------------------------


@pytest.mark.parametrize("data_type", [DataType.DATE, DataType.DATETIME])
def test_date_columns_need_a_known_format(data_type):
    for fmt in DATE_FORMATS:
        assert check(data_type=data_type, date_format=fmt).date_format == fmt
    assert "never guessed" in problems(data_type=data_type)[0]
    assert "never guessed" in problems(data_type=data_type, date_format="YY-MM-DD")[0]


def test_date_format_is_refused_on_other_types():
    assert (
        "only to date columns" in problems(data_type=DataType.STRING, date_format="YYYY-MM-DD")[0]
    )


def test_iso_is_one_of_the_formats_and_day_month_orders_are_both_offered():
    assert ISO_DATE_FORMAT in DATE_FORMATS
    assert {"DD/MM/YYYY", "MM/DD/YYYY"} <= set(DATE_FORMATS)


def test_dates_may_be_interval_but_not_ratio():
    spec = check(data_type=DataType.DATE, date_format=ISO_DATE_FORMAT, measurement_level="interval")
    assert spec.measurement_level is MeasurementLevel.INTERVAL
    found = problems(
        data_type=DataType.DATE, date_format=ISO_DATE_FORMAT, measurement_level="ratio"
    )
    assert "numeric type" in found[0]


# --- levels ----------------------------------------------------------------------------


def test_ordinal_text_needs_levels_but_nominal_text_does_not():
    assert "levels in order" in problems(measurement_level=ORD)[0]
    assert check(measurement_level=NOM).levels is None
    # An ordinal whole-number column is ordered by its numbers.
    assert check(data_type=DataType.INT64, measurement_level=ORD).levels is None


def test_levels_are_trimmed_and_kept_in_the_given_order():
    spec = check(measurement_level=ORD, levels=(" low", "medium ", "high"))
    assert spec.levels == ("low", "medium", "high")


def test_whole_number_levels_are_canonical():
    spec = check(data_type=DataType.INT64, measurement_level=ORD, levels=("+3", "-1", "007"))
    assert spec.levels == ("3", "-1", "7")
    assert any(
        "same number" in p
        for p in problems(data_type=DataType.INT64, measurement_level=NOM, levels=("7", "07"))
    )
    assert any(
        "not a whole number" in p
        for p in problems(data_type=DataType.INT64, measurement_level=NOM, levels=("1.5",))
    )


@pytest.mark.parametrize(
    ("fields", "expected"),
    [
        ({"levels": ("a",)}, "nominal or ordinal"),
        ({"levels": ("a",), "measurement_level": "interval"}, "nominal or ordinal"),
        ({"data_type": DataType.FLOAT64, "levels": ("1",), "measurement_level": NOM}, "text or"),
        ({"levels": (), "measurement_level": NOM}, "at least one level"),
        ({"levels": ("a", " a"), "measurement_level": NOM}, "more than once"),
        ({"levels": ("a", "  "), "measurement_level": NOM}, "non-empty"),
        ({"levels": ("a\x07",), "measurement_level": NOM}, "control characters"),
        ({"levels": ("x" * 257,), "measurement_level": NOM}, "too long"),
        ({"levels": tuple(map(str, range(MAX_LEVELS + 1))), "measurement_level": NOM}, "at most"),
    ],
)
def test_invalid_levels_are_explained(fields, expected):
    assert any(expected in p for p in problems(**fields)), problems(**fields)


# --- limits ----------------------------------------------------------------------------


def test_limits_are_kept_as_floats_on_numeric_columns():
    spec = check(data_type=DataType.FLOAT64, limits=ColumnLimits(1, 2, 10))
    assert spec.limits == ColumnLimits(1.0, 2.0, 10.0)
    assert (
        check(data_type=DataType.INT64, limits=ColumnLimits(detection=0.5)).limits.detection == 0.5
    )
    assert check(data_type=DataType.FLOAT64, limits=ColumnLimits()).limits is None


@pytest.mark.parametrize(
    ("limits", "expected"),
    [
        (ColumnLimits(3, 2, None), "must not exceed"),
        (ColumnLimits(None, 5, 5), "above the lower"),
        (ColumnLimits(5, None, 4), "above the lower"),
        (ColumnLimits(float("nan")), "finite"),
        (ColumnLimits(None, float("inf")), "finite"),
        (ColumnLimits(True), "finite"),
    ],
)
def test_invalid_limits_are_explained(limits, expected):
    assert any(expected in p for p in problems(data_type=DataType.FLOAT64, limits=limits))


def test_limits_need_a_numeric_column():
    assert "numeric column" in problems(limits=ColumnLimits(1))[0]


# --- transformation inputs -------------------------------------------------------------


def test_an_input_is_exactly_one_of_a_version_or_a_raw_file():
    TransformationInput(dataset_version_id="v")
    TransformationInput(raw_file_id="r")
    with pytest.raises(ValueError):
        TransformationInput()
    with pytest.raises(ValueError):
        TransformationInput("v", "r")


# --- metadata revisions ----------------------------------------------------------------


def column(position, name, data_type, **fields) -> ColumnInfo:
    defaults = dict(role=None, measurement_level=None, unit=None, description=None, metadata={})
    defaults.update(fields)
    return ColumnInfo(f"c{position}", position, name, data_type, **defaults)


VERSION = DatasetVersionInfo(
    "d",
    "Study",
    None,
    "v1",
    1,
    "parquet",
    "data/v1.parquet",
    3,
    3,
    "0" * 64,
    10,
    "2026-12-12T00:00:00.000Z",
    None,
    {"operation": "import"},
    (
        column(
            0,
            "group",
            DataType.STRING,
            role=ColumnRole.FACTOR,
            measurement_level=NOM,
            levels=("a", "b"),
        ),
        column(
            1,
            "conc",
            DataType.FLOAT64,
            role=ColumnRole.OUTCOME,
            unit="ng/mL",
            limits=ColumnLimits(0.1, 0.5, None),
        ),
        column(2, "day", DataType.DATE, date_format="DD/MM/YYYY"),
    ),
)


def unchanged() -> list[ColumnMetadata]:
    return [ColumnMetadata.of(c) for c in VERSION.columns]


def revise(columns, note=None):
    return validate_metadata_revision(VERSION, MetadataRevision("v1", tuple(columns), note))


def test_a_revision_reports_each_changed_field():
    columns = unchanged()
    columns[0] = replace(columns[0], name="treatment", measurement_level=ORD, levels=("b", "a"))
    columns[1] = replace(columns[1], unit="µg/L", limits=None)
    result, changes = revise(columns, "  corrected units  ")
    assert [c.name for c in result] == ["treatment", "conc", "day"]
    assert [(c.column_id, c.field) for c in changes] == [
        ("c0", "name"),
        ("c0", "measurement_level"),
        ("c0", "levels"),
        ("c1", "unit"),
        ("c1", "limits"),
    ]
    assert changes[2].to_dict()["before"] == ["a", "b"]
    assert changes[4].before == {
        "detection": 0.1,
        "lower_quantification": 0.5,
        "upper_quantification": None,
    }
    assert changes[4].after is None


def test_a_revision_that_changes_nothing_is_refused():
    with pytest.raises(InvalidColumnSpecError) as caught:
        revise(reversed(unchanged()))  # order of listing does not matter
    assert caught.value.code == "no_metadata_change"
    # Trimming to the same value is not a change either.
    columns = unchanged()
    columns[1] = replace(columns[1], unit=" ng/mL ")
    with pytest.raises(InvalidColumnSpecError):
        revise(columns)


def test_a_revision_must_list_every_column_once():
    columns = unchanged()
    for wrong in (
        columns[:2],
        [*columns, columns[0]],
        [*columns[:2], replace(columns[2], column_id="zz")],
    ):
        with pytest.raises(InvalidColumnSpecError, match="exactly once"):
            revise(wrong)
    with pytest.raises(InvalidColumnSpecError, match="different dataset version"):
        validate_metadata_revision(VERSION, MetadataRevision("v2", tuple(columns)))


def test_a_revision_follows_the_import_rules_and_keeps_types():
    columns = unchanged()
    columns[0] = replace(columns[0], measurement_level=ORD, levels=None)
    with pytest.raises(InvalidColumnSpecError, match="levels in order"):
        revise(columns)
    columns = unchanged()
    columns[2] = replace(columns[2], limits=ColumnLimits(1))  # a date has no limits
    with pytest.raises(InvalidColumnSpecError, match="numeric column"):
        revise(columns)
    columns = unchanged()
    columns[1] = replace(columns[1], name="group")
    with pytest.raises(InvalidColumnSpecError, match="more than once"):
        revise(columns)
    columns = unchanged()
    columns[2] = replace(columns[2], description="sampling day")
    result, _ = revise(columns)
    assert result[2].description == "sampling day"


def test_a_revision_reason_is_limited():
    columns = unchanged()
    columns[2] = replace(columns[2], unit="d")
    with pytest.raises(InvalidColumnSpecError, match="reason is longer"):
        revise(columns, "x" * 5000)
