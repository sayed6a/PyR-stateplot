"""Source readers and typed conversion, without a project."""

import math

import pyarrow as pa
import pytest

from pyr_stateplot.domain.dataset import ColumnSpec, DataType, ImportOptions, SourceFormat
from pyr_stateplot.domain.errors import DatasetImportError, ImportCancelledError
from pyr_stateplot.infrastructure.importers.conversion import (
    convert_table,
    prepare,
    suggest_names,
    suggest_type,
)
from pyr_stateplot.infrastructure.importers.csv_importer import read_delimited
from pyr_stateplot.infrastructure.importers.raw_table import RawTable
from pyr_stateplot.infrastructure.importers.xlsx_importer import read_xlsx, sheet_names
from pyr_stateplot.infrastructure.storage.file_store import safe_file_name

CSV = ImportOptions(SourceFormat.DELIMITED).validated()
XLSX = ImportOptions(SourceFormat.XLSX).validated()


def opts(**changes):
    return ImportOptions(SourceFormat.DELIMITED, **changes).validated()


def text_column(*values):
    return pa.array(list(values), type=pa.string())


def codes(exc_info):
    return [issue.code for issue in exc_info.value.issues]


# ------------------------------------------------------------------ delimited text
def test_reference_csv_reads_as_text(data_files):
    raw = read_delimited(data_files["reference_groups.csv"], CSV)
    assert raw.header == ["unit_id", "group", "response"]
    assert raw.row_count == 18 and raw.column_count == 3
    assert raw.columns[2].to_pylist()[:3] == ["10", "11", "9"]
    assert all(c.type == pa.string() and c.null_count == 0 for c in raw.columns)


def test_preview_limits_rows(data_files):
    raw = read_delimited(data_files["reference_groups.csv"], CSV, max_rows=5)
    assert raw.row_count == 5 and raw.truncated
    full = read_delimited(data_files["reference_groups.csv"], CSV, max_rows=18)
    assert full.row_count == 18 and not full.truncated


@pytest.mark.parametrize(
    ("name", "options"),
    [
        ("reference_groups.tsv", opts(delimiter="\t")),
        ("reference_semicolon_comma.csv", opts(delimiter=";", decimal_separator=",")),
        ("preamble.csv", opts(skip_rows=2)),
    ],
)
def test_delimiters_and_skipped_rows(data_files, name, options):
    raw = read_delimited(data_files[name], options)
    assert raw.header == ["unit_id", "group", "response"]
    assert raw.row_count == 18


def test_no_header_option(data_files):
    raw = read_delimited(data_files["no_header.csv"], opts(has_header=False))
    assert raw.header is None and raw.row_count == 18
    assert suggest_names(None, 3)[0] == ["column_1", "column_2", "column_3"]


def test_quoted_fields_keep_line_breaks_commas_and_quotes(data_files):
    raw = read_delimited(data_files["quoted_fields.csv"], CSV)
    assert raw.columns[1].to_pylist() == ["two\nlines", "has, comma", 'say "hi"']


def test_encodings(data_files):
    with pytest.raises(DatasetImportError) as excinfo:
        read_delimited(data_files["latin1.csv"], CSV)
    assert codes(excinfo) == ["encoding_error"]
    raw = read_delimited(data_files["latin1.csv"], opts(encoding="latin-1"))
    assert raw.columns[0].to_pylist() == ["Zürich", "Mälmo"]
    assert read_delimited(data_files["utf8_bom.csv"], CSV).header == ["site", "count"]
    with pytest.raises(DatasetImportError) as excinfo:
        read_delimited(data_files["utf16.csv"], CSV)
    assert "utf-16" in excinfo.value.issues[0].message
    assert read_delimited(data_files["utf16.csv"], opts(encoding="utf-16")).header == [
        "site",
        "count",
    ]


@pytest.mark.parametrize(
    ("name", "code"),
    [("ragged.csv", "inconsistent_columns"), ("empty_file.csv", "empty_file")],
)
def test_malformed_delimited_files(data_files, name, code):
    with pytest.raises(DatasetImportError) as excinfo:
        read_delimited(data_files[name], CSV)
    assert codes(excinfo) == [code]
    assert excinfo.value.issues[0].user_action


def test_wrong_delimiter_is_flagged(data_files):
    raw = read_delimited(data_files["reference_groups.tsv"], CSV)
    assert raw.column_count == 1
    assert [i.code for i in raw.issues] == ["possible_wrong_delimiter"]
    with pytest.raises(DatasetImportError) as excinfo:
        read_delimited(data_files["reference_semicolon_comma.csv"], CSV)
    assert codes(excinfo) == ["inconsistent_columns"]
    assert "semicolon" in excinfo.value.issues[0].user_action


def test_header_only_file_has_no_rows(data_files):
    raw = read_delimited(data_files["empty_with_header.csv"], CSV)
    assert raw.header == ["unit_id", "group", "response"] and raw.row_count == 0


def test_cancellation_is_checked():
    with pytest.raises(ImportCancelledError):
        from pyr_stateplot.infrastructure.importers.raw_table import check_cancel

        check_cancel(lambda: True)


# --------------------------------------------------------------------------- XLSX
def test_reference_xlsx_reads_like_the_csv(data_files):
    xlsx = read_xlsx(data_files["reference_groups.xlsx"], XLSX)
    csv = read_delimited(data_files["reference_groups.csv"], CSV)
    assert xlsx.header == csv.header
    assert [c.to_pylist() for c in xlsx.columns] == [c.to_pylist() for c in csv.columns]
    assert xlsx.resolved_sheet == "Data" and xlsx.issues == []
    assert xlsx.cell_kinds[2] == {"number": 18}


def test_sheet_selection(data_files):
    path = data_files["two_sheets.xlsx"]
    assert sheet_names(path) == ("Notes", "Measurements")
    raw = read_xlsx(path, ImportOptions(SourceFormat.XLSX, sheet="Measurements").validated())
    assert raw.row_count == 18
    with pytest.raises(DatasetImportError) as excinfo:
        read_xlsx(path, ImportOptions(SourceFormat.XLSX, sheet="Missing").validated())
    assert codes(excinfo) == ["sheet_not_found"]


def test_xlsx_cell_types_are_reported(data_files):
    raw = read_xlsx(data_files["xlsx_cell_types.xlsx"], XLSX)
    assert raw.columns[0].to_pylist() == ["001", "7", "#N/A"]
    assert raw.columns[1].to_pylist() == ["0.1", "1.25", "3"]  # openpyxl stores 3.0 as 3
    assert raw.columns[2].to_pylist() == ["2026-01-02T03:04:05", "2026-01-03T00:00:00", ""]
    assert raw.columns[3].to_pylist() == ["TRUE", "FALSE", ""]
    found = {i.code for i in raw.issues}
    assert {
        "empty_rows_skipped",
        "mixed_cell_types",
        "dates_as_text",
        "error_cells",
        "padded_number_format",
    } <= found


@pytest.mark.parametrize(
    ("name", "code"),
    [
        ("formula_uncached.xlsx", "uncalculated_formula"),
        ("not_a_workbook.xlsx", "unreadable_workbook"),
        ("reference_groups.csv", "unsupported_workbook"),
    ],
)
def test_unreadable_workbooks(data_files, name, code):
    with pytest.raises(DatasetImportError) as excinfo:
        read_xlsx(data_files[name], XLSX)
    assert codes(excinfo) == [code]


# --------------------------------------------------------------------- suggestions
def suggestion(*values, **options):
    return suggest_type(
        prepare(text_column(*values), opts(**options)), opts(**options).decimal_separator
    )


@pytest.mark.parametrize(
    ("values", "options", "expected"),
    [
        (("10", "11", "-9", "+3"), {}, DataType.INT64),
        (("1.5", "2", "1e-07"), {}, DataType.FLOAT64),
        (("1,5", "2"), {"decimal_separator": ","}, DataType.FLOAT64),
        (("TRUE", "false"), {}, DataType.BOOLEAN),
        (("001", "002"), {}, DataType.STRING),
        (("U01", "U02"), {}, DataType.STRING),
        (("1", "NA"), {"missing_tokens": ("NA",)}, DataType.INT64),
        (("", ""), {}, DataType.STRING),
    ],
)
def test_type_suggestions(values, options, expected):
    assert suggestion(*values, **options)[0] is expected


def test_suggestions_explain_and_offer_missing_tokens():
    data_type, reason, tokens = suggestion("1", "2", "NA", "4")
    assert data_type is DataType.STRING and tokens == ("NA",)
    assert "missing-value tokens" in reason
    assert "leading zeros" in suggestion("007", "008")[1]
    assert "Trim spaces" in suggestion(" 1", "2", "3")[1]
    assert "censored" in suggestion("0.5", "<0.1", "0.7")[1]
    assert suggestion("0.5", "<0.1", "0.7")[2] == ()  # never suggested as missing


def test_duplicate_and_blank_headers_are_renamed_and_reported():
    names, issues = suggest_names(["value", "value", "", " note "], 4)
    assert names == ["value", "value_2", "column_3", "note"]
    assert [i.code for i in issues] == ["duplicate_column_name", "blank_column_name"]


# ---------------------------------------------------------------------- conversion
def convert(values, data_type, **options):
    raw = RawTable(header=["x"], columns=[text_column(*values)])
    return convert_table(raw, (ColumnSpec(0, "x", data_type),), opts(**options))


def test_conversion_keeps_identifiers_and_counts_missing_kinds():
    table, stats, _ = convert(["001", "", "NA", "010"], DataType.STRING, missing_tokens=("NA",))
    assert table.column(0).to_pylist() == ["001", None, None, "010"]
    assert stats[0] == {
        "blank_count": 1,
        "missing_token_counts": {"NA": 1},
        "missing_count": 2,
        "non_missing_count": 2,
    }


def test_numeric_conversion_is_exact():
    values = ["0.1", "1e-07", "5e-324", "1.7976931348623157e308", "-0", "+2.5"]
    table, _, _ = convert(values, DataType.FLOAT64)
    result = table.column(0).to_pylist()
    assert result == [0.1, 1e-07, 5e-324, 1.7976931348623157e308, -0.0, 2.5]
    assert math.copysign(1, result[4]) == -1
    table, _, _ = convert(["1,5", "-2,25"], DataType.FLOAT64, decimal_separator=",")
    assert table.column(0).to_pylist() == [1.5, -2.25]
    table, _, _ = convert(["+5", "-0", "9223372036854775807"], DataType.INT64)
    assert table.column(0).to_pylist() == [5, 0, 9223372036854775807]
    table, _, _ = convert(["TRUE", "false", ""], DataType.BOOLEAN)
    assert table.column(0).to_pylist() == [True, False, None]


@pytest.mark.parametrize(
    ("values", "data_type", "options", "fragment"),
    [
        (["1", "abc", "3"], DataType.INT64, {}, "'abc' (row 2)"),
        (["1", "2.5"], DataType.INT64, {}, "decimals"),
        (["1.5", "nan", "inf"], DataType.FLOAT64, {}, "'nan' (row 2)"),
        (["1.5"], DataType.FLOAT64, {"decimal_separator": ","}, "'1.5' (row 1)"),
        (["1,000"], DataType.FLOAT64, {}, "1,000"),
        ([" 1"], DataType.INT64, {}, "Trim spaces"),
        (["1e999"], DataType.FLOAT64, {}, "representable range"),
        (["1e-999"], DataType.FLOAT64, {}, "representable range"),
        (["99999999999999999999"], DataType.INT64, {}, "64-bit"),
        (["yes"], DataType.BOOLEAN, {}, "TRUE/FALSE"),
    ],
)
def test_type_mismatches_stop_the_import(values, data_type, options, fragment):
    with pytest.raises(DatasetImportError) as excinfo:
        convert(values, data_type, **options)
    issue = excinfo.value.issues[0]
    assert issue.code == "type_mismatch" and fragment in issue.message + (issue.user_action or "")


def test_trim_option_and_zero_values():
    table, _, _ = convert([" 1", "2 "], DataType.INT64, trim_whitespace=True)
    assert table.column(0).to_pylist() == [1, 2]
    table, _, _ = convert(["0", "0.0", "0e5", ".0"], DataType.FLOAT64)
    assert table.column(0).to_pylist() == [0.0, 0.0, 0.0, 0.0]


def test_empty_dataset_warning():
    raw = RawTable(header=["x"], columns=[text_column()])
    table, _, warnings = convert_table(raw, (ColumnSpec(0, "x", DataType.INT64),), CSV)
    assert table.num_rows == 0 and [w.code for w in warnings] == ["empty_dataset"]


def test_safe_file_names():
    assert safe_file_name("data 2026.csv") == "data 2026.csv"
    assert safe_file_name('a<b>:c"d|e?f*.csv') == "a_b__c_d_e_f_.csv"
    assert safe_file_name("CON.csv") == "source.csv"
    assert safe_file_name("...") == "source"
    assert len(safe_file_name("x" * 300 + ".csv")) == 120
