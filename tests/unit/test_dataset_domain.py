"""Dataset domain rules: import options, column definitions and names."""

import pytest

from pyr_stateplot.domain.dataset import (
    ColumnRole,
    ColumnSpec,
    DataType,
    ImportOptions,
    MeasurementLevel,
    SourceFormat,
    validate_column_specs,
    validate_dataset_name,
)
from pyr_stateplot.domain.errors import InvalidColumnSpecError, InvalidImportOptionsError

CSV = SourceFormat.DELIMITED


def test_options_are_normalised():
    options = ImportOptions(CSV, encoding="UTF8", missing_tokens=("NA", "NA", "n/a")).validated()
    assert options.encoding == "utf-8"
    assert options.missing_tokens == ("NA", "n/a")
    assert options.to_dict() == {
        "source_format": "delimited",
        "has_header": True,
        "skip_rows": 0,
        "missing_tokens": ["NA", "n/a"],
        "trim_whitespace": False,
        "delimiter": ",",
        "encoding": "utf-8",
        "decimal_separator": ".",
        "quote_char": '"',
    }
    assert ImportOptions(SourceFormat.XLSX, sheet="S").validated().to_dict()["sheet"] == "S"


@pytest.mark.parametrize(
    "changes",
    [
        {"delimiter": ";;"},
        {"delimiter": "\n"},
        {"quote_char": ","},
        {"decimal_separator": ";"},
        {"encoding": "no-such-encoding"},
        {"encoding": "hex"},
        {"skip_rows": -1},
        {"skip_rows": 10_001},
        {"missing_tokens": ("",)},
        {"missing_tokens": ("a\nb",)},
    ],
)
def test_invalid_options_are_rejected(changes):
    with pytest.raises(InvalidImportOptionsError) as excinfo:
        ImportOptions(CSV, **changes).validated()
    assert excinfo.value.details["problems"]


def test_unknown_source_format_is_rejected():
    with pytest.raises(InvalidImportOptionsError):
        ImportOptions("parquet").validated()  # type: ignore[arg-type]


def specs(*items):
    return tuple(
        ColumnSpec(i, name, data_type, *rest) for i, (name, data_type, *rest) in enumerate(items)
    )


def test_valid_column_specs_are_trimmed():
    result = validate_column_specs(
        specs(
            (" unit_id ", DataType.STRING, ColumnRole.EXPERIMENTAL_UNIT_ID),
            ("response", DataType.FLOAT64, ColumnRole.OUTCOME, MeasurementLevel.RATIO, " mg "),
        ),
        2,
    )
    assert [s.name for s in result] == ["unit_id", "response"]
    assert result[1].unit == "mg"


@pytest.mark.parametrize(
    ("columns", "count", "fragment"),
    [
        (specs(("a", DataType.STRING)), 2, "exactly once"),
        (specs(("a", DataType.STRING), ("a", DataType.INT64)), 2, "more than once"),
        (specs(("", DataType.STRING)), 1, "has no name"),
        (specs(("a\tb", DataType.STRING)), 1, "control characters"),
        (specs(("id", DataType.INT64, ColumnRole.IDENTIFIER)), 1, "leading zeros"),
        (specs(("unit", DataType.FLOAT64, ColumnRole.SUBJECT_ID)), 1, "identifier"),
        (specs(("x", DataType.STRING, None, MeasurementLevel.RATIO)), 1, "numeric type"),
        (specs(("x", DataType.STRING, None, None, "a\nb")), 1, "control characters"),
    ],
)
def test_invalid_column_specs_are_rejected(columns, count, fragment):
    with pytest.raises(InvalidColumnSpecError, match=fragment):
        validate_column_specs(columns, count)


def test_left_out_columns_are_kept_in_the_definition_but_not_checked():
    from dataclasses import replace

    columns = specs(("", DataType.STRING), ("a", DataType.STRING), ("a", DataType.INT64))
    # Column 1 has no name and column 3 repeats a name: fine, because both are left out.
    chosen = (replace(columns[0], include=False), columns[1], replace(columns[2], include=False))
    result = validate_column_specs(chosen, 3)
    assert [(s.source_position, s.include) for s in result] == [(0, False), (1, True), (2, False)]


@pytest.mark.parametrize(
    ("include", "fragment"),
    [((False, False), "at least one column"), (("no", True), "true or false")],
)
def test_column_choice_must_be_explicit(include, fragment):
    from dataclasses import replace

    columns = specs(("a", DataType.STRING), ("b", DataType.STRING))
    chosen = tuple(replace(c, include=flag) for c, flag in zip(columns, include, strict=True))
    with pytest.raises(InvalidColumnSpecError, match=fragment):
        validate_column_specs(chosen, 2)


def test_dataset_name_rules():
    assert validate_dataset_name("  Reference ") == "Reference"
    for bad in ("", "   ", "a\nb", "x" * 201):
        with pytest.raises(InvalidColumnSpecError):
            validate_dataset_name(bad)
