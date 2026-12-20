"""M2 conversion: dates in a declared format, date-times without time zone, levels."""

from __future__ import annotations

import datetime as dt

import pyarrow as pa
import pytest

from pyr_stateplot.domain.dataset import (
    ColumnSpec,
    DataType,
    ImportOptions,
    MeasurementLevel,
    SourceFormat,
)
from pyr_stateplot.domain.errors import DatasetImportError
from pyr_stateplot.infrastructure.importers.conversion import convert_table, prepare, suggest_type
from pyr_stateplot.infrastructure.importers.raw_table import RawTable

D, DT = DataType.DATE, DataType.DATETIME


def opts(**changes):
    return ImportOptions(SourceFormat.DELIMITED, **changes).validated()


def convert(values, data_type, *, date_format=None, levels=None, level=None, **options):
    raw = RawTable(header=["x"], columns=[pa.array(list(values), type=pa.string())])
    spec = ColumnSpec(
        0, "x", data_type, measurement_level=level, levels=levels, date_format=date_format
    )
    table, _, _ = convert_table(raw, (spec,), opts(**options))
    return table.column(0)


def failure(*args, **kwargs):
    with pytest.raises(DatasetImportError) as caught:
        convert(*args, **kwargs)
    issue = caught.value.issues[0]
    return issue, issue.message + " " + (issue.user_action or "")


# --- dates -----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("fmt", "written"),
    [
        ("YYYY-MM-DD", ["2026-03-04", "1999-12-31"]),
        ("YYYY/MM/DD", ["2026/3/4", "1999/12/31"]),
        ("DD/MM/YYYY", ["4/3/2026", "31/12/1999"]),
        ("DD.MM.YYYY", ["04.03.2026", "31.12.1999"]),
        ("DD-MM-YYYY", ["4-03-2026", "31-12-1999"]),
        ("MM/DD/YYYY", ["3/4/2026", "12/31/1999"]),
    ],
)
def test_each_format_reads_the_day_and_month_it_declares(fmt, written):
    column = convert([*written, ""], D, date_format=fmt)
    assert column.type == pa.date32()
    assert column.to_pylist() == [dt.date(2026, 3, 4), dt.date(1999, 12, 31), None]


def test_the_same_text_gives_different_dates_under_each_order():
    assert convert(["03/04/2026"], D, date_format="DD/MM/YYYY")[0].as_py() == dt.date(2026, 4, 3)
    assert convert(["03/04/2026"], D, date_format="MM/DD/YYYY")[0].as_py() == dt.date(2026, 3, 4)


def test_excel_midnight_is_accepted_for_iso_dates_only():
    column = convert(
        ["2026-01-05T00:00:00", "2026-01-06T00:00", "2026-01-07"], D, date_format="YYYY-MM-DD"
    )
    assert column.to_pylist() == [dt.date(2026, 1, 5), dt.date(2026, 1, 6), dt.date(2026, 1, 7)]
    issue, text = failure(["2026-01-05T08:30:00"], D, date_format="YYYY-MM-DD")
    assert issue.code == "type_mismatch" and "date and time" in text  # the time is not dropped


@pytest.mark.parametrize(
    ("valid", "impossible", "data_type", "fmt"),
    [
        ("2024-02-29", "2026-02-30", D, "YYYY-MM-DD"),  # Arrow alone would give 2 March
        ("29/02/2024", "29/02/2025", D, "DD/MM/YYYY"),  # not a leap year
        ("30/04/2026", "31/04/2026", D, "DD/MM/YYYY"),
        ("0001-01-01", "0000-01-01", D, "YYYY-MM-DD"),
        ("2026-12-01", "2026-13-01", D, "YYYY-MM-DD"),
        ("2026-01-01 23:00", "2026-01-01 25:00", DT, "YYYY-MM-DD"),
        ("2026-01-01 12:59", "2026-01-01 12:60", DT, "YYYY-MM-DD"),
        ("2026-12-31 23:59:59", "2026-12-31 23:59:60", DT, "YYYY-MM-DD"),  # no leap seconds
    ],
)
def test_impossible_dates_and_times_are_refused(valid, impossible, data_type, fmt):
    issue, text = failure([valid, impossible], data_type, date_format=fmt)
    assert issue.code == "type_mismatch"
    assert "real calendar" in text and f"'{impossible}' (row 2)" in text
    assert "(row 1)" not in text


def test_leap_day_is_a_real_date():
    assert convert(["29/02/2024"], D, date_format="DD/MM/YYYY")[0].as_py() == dt.date(2024, 2, 29)


@pytest.mark.parametrize(
    ("values", "fmt", "hint"),
    [
        (["2026-01-05", "05/01/2026"], "YYYY-MM-DD", "'05/01/2026' (row 2)"),
        (["2026-01-05"], "DD/MM/YYYY", "as Excel stores date cells"),
        (["5 Jan 2026"], "DD/MM/YYYY", "Choose the format the file uses"),
        (["05/01/26"], "DD/MM/YYYY", "'05/01/26' (row 1)"),  # two-digit years are refused
        (["2026-1-5"], "YYYY-MM-DD", "'2026-1-5'"),  # ISO needs two digits
    ],
)
def test_values_not_in_the_declared_form_are_listed(values, fmt, hint):
    issue, text = failure(values, D, date_format=fmt)
    assert issue.code == "type_mismatch" and hint in text


def test_date_times_keep_the_written_clock_and_fraction():
    column = convert(
        [
            "2026-03-04T05:06",
            "2026-03-04 05:06:07",
            "2026-03-04 05:06:07.5",
            "2026-03-04 05:06:07.000123",
            "NA",
        ],
        DT,
        date_format="YYYY-MM-DD",
        missing_tokens=("NA",),
    )
    assert column.type == pa.timestamp("us")  # no time zone
    assert column.to_pylist() == [
        dt.datetime(2026, 3, 4, 5, 6),
        dt.datetime(2026, 3, 4, 5, 6, 7),
        dt.datetime(2026, 3, 4, 5, 6, 7, 500000),
        dt.datetime(2026, 3, 4, 5, 6, 7, 123),
        None,
    ]
    column = convert(["31/12/1999 23:59:59"], DT, date_format="DD/MM/YYYY")
    assert column.to_pylist() == [dt.datetime(1999, 12, 31, 23, 59, 59)]


def test_date_time_with_a_time_zone_is_refused():
    issue, _ = failure(["2026-03-04T05:06:07Z"], DT, date_format="YYYY-MM-DD")
    assert issue.code == "type_mismatch"
    issue, _ = failure(["2026-03-04T05:06:07+01:00"], DT, date_format="YYYY-MM-DD")
    assert issue.code == "type_mismatch"


# --- suggestions -----------------------------------------------------------------------


def suggest(*values):
    return suggest_type(prepare(pa.array(list(values), type=pa.string()), opts()), ".")


def test_only_iso_values_are_suggested_as_dates():
    assert suggest("2026-01-05", "2026-01-06")[0] is D
    assert suggest("2026-01-05T00:00:00", "2026-01-06T00:00:00")[0] is D  # Excel date cells
    assert suggest("2026-01-05 10:00", "2026-01-06T11:30:15")[0] is DT
    data_type, reason, _ = suggest("05/01/2026", "06/01/2026")
    assert data_type is DataType.STRING and "never guessed" in reason
    assert suggest("2026-01-05", "soon")[0] is DataType.STRING


# --- levels ----------------------------------------------------------------------------


def test_values_outside_the_levels_stop_the_import_with_rows():
    issue, text = failure(
        ["low", "high", "mid", "", "Low", "mid"],
        DataType.STRING,
        levels=("low", "high"),
        level=MeasurementLevel.ORDINAL,
    )
    assert issue.code == "unexpected_level" and issue.row == 3
    assert "3 value(s)" in text and "'Low' (row 5)" in text
    assert "'mid', 'Low'" in text  # each missing level offered once


def test_values_inside_the_levels_and_missing_tokens_pass():
    column = convert(
        ["low", "NA", "high", ""],
        DataType.STRING,
        levels=("low", "high"),
        level=MeasurementLevel.NOMINAL,
        missing_tokens=("NA",),
    )
    assert column.to_pylist() == ["low", None, "high", None]


def test_whole_number_levels_compare_numbers_not_text():
    column = convert(
        ["+1", "2", "01"], DataType.INT64, levels=("1", "2"), level=MeasurementLevel.ORDINAL
    )
    assert column.to_pylist() == [1, 2, 1]
    issue, text = failure(
        ["1", "3"], DataType.INT64, levels=("1", "2"), level=MeasurementLevel.ORDINAL
    )
    assert issue.code == "unexpected_level" and "'3' (row 2)" in text


def test_type_errors_are_reported_before_level_errors():
    issue, _ = failure(["1", "x"], DataType.INT64, levels=("1",), level=MeasurementLevel.NOMINAL)
    assert issue.code == "type_mismatch"
