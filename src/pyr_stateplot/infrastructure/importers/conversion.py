"""Column naming, advisory type suggestions and strict typed conversion.

Rules (CLAUDE.md section 4, PRD v1.0 section 8.4):

* Blank cells are missing and counted separately from configured
  missing-value tokens; no other value is ever turned into a missing value.
* A value that does not match the declared type stops the import with the
  affected rows listed. Nothing is coerced to zero, NaN or missing.
* Numbers must match an explicit pattern. ``nan``, ``inf``, thousands
  separators and surrounding spaces are rejected unless the user turns on
  whitespace trimming or declares them as missing-value tokens.
* Values that look like identifiers (leading zeros, such as ``007``) are
  suggested as text. Suggestions never set a scientific role or level.
* Dates are suggested only when every value is an ISO 8601 date (as Excel date cells
  are read). Other date forms stay text with a note, because the order of day and
  month must be chosen, never guessed (ADR-017).
* A column with declared levels accepts only those values; any other value stops the
  import with the rows listed.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

import pyarrow as pa
import pyarrow.compute as pc

from pyr_stateplot.domain.dataset import (
    ISO_DATE_FORMAT,
    TEMPORAL_TYPES,
    ColumnSpec,
    ColumnSuggestion,
    DataType,
    ImportIssue,
    ImportOptions,
)
from pyr_stateplot.domain.errors import DatasetImportError
from pyr_stateplot.domain.project import Severity
from pyr_stateplot.infrastructure.importers import temporal
from pyr_stateplot.infrastructure.importers.raw_table import CancelCheck, RawTable, check_cancel

INT_PATTERN = r"^[+-]?[0-9]+$"
LEADING_ZERO_PATTERN = r"^[+-]?0[0-9]"
CENSORED_PATTERN = r"^\s*[<>≤≥]=?\s*[0-9]"
COMMON_MISSING_MARKERS = (
    "NA", "N/A", "n/a", "na", "NaN", "nan", "NULL", "null", "None", "#N/A", ".", "-", "?",
    "missing",
)  # fmt: skip
EXAMPLES = 5
INT64_MAX = 2**63 - 1


def float_pattern(decimal: str) -> str:
    d = re.escape(decimal)
    return rf"^[+-]?([0-9]+({d}[0-9]*)?|{d}[0-9]+)([eE][+-]?[0-9]+)?$"


def zero_pattern(decimal: str) -> str:
    d = re.escape(decimal)
    return rf"^[+-]?(0+({d}0*)?|{d}0+)([eE][+-]?[0-9]+)?$"


def _count(mask: pa.Array) -> int:
    return int(pc.sum(mask).as_py() or 0)


@dataclass
class PreparedColumn:
    values: pa.Array  # text after optional trimming
    missing: pa.Array  # boolean: blank or a missing-value token
    blank_count: int
    token_counts: dict[str, int]

    @property
    def missing_count(self) -> int:
        return _count(self.missing)

    def present(self) -> pa.Array:
        return pc.filter(self.values, pc.invert(self.missing))


def prepare(column: pa.Array, options: ImportOptions) -> PreparedColumn:
    values = pc.utf8_trim_whitespace(column) if options.trim_whitespace else column
    blank = pc.equal(values, "")
    missing = blank
    counts: dict[str, int] = {}
    for token in options.missing_tokens:
        hit = pc.equal(values, token)
        counts[token] = _count(hit)
        missing = pc.or_(missing, hit)
    return PreparedColumn(values, missing, _count(blank), counts)


# --------------------------------------------------------------------------- names
def suggest_names(
    header: list[str] | None, column_count: int
) -> tuple[list[str], list[ImportIssue]]:
    """Column names from the header row, made unique; every change is reported."""
    issues: list[ImportIssue] = []
    if header is None:
        names = [f"column_{i + 1}" for i in range(column_count)]
        return names, issues
    names = []
    used: set[str] = set()
    for i, cell in enumerate(header):
        base = cell.strip()
        if not base:
            base = f"column_{i + 1}"
            issues.append(
                ImportIssue(
                    Severity.WARNING,
                    "blank_column_name",
                    f"Column {i + 1} has no header; suggested name {base!r}",
                    "Enter a name for the column.",
                    column=base,
                )
            )
        name = base
        n = 2
        while name in used:
            name = f"{base}_{n}"
            n += 1
        if name != base:
            issues.append(
                ImportIssue(
                    Severity.WARNING,
                    "duplicate_column_name",
                    f"Header {base!r} appears more than once; column {i + 1} is suggested "
                    f"as {name!r} (the original header is kept in the column metadata)",
                    "Give each column a distinct name.",
                    column=name,
                )
            )
        used.add(name)
        names.append(name)
    return names, issues


# --------------------------------------------------------------------- suggestion
def _examples(values: pa.Array, mask: pa.Array) -> list[str]:
    distinct = pc.unique(pc.filter(values, mask))
    return [str(v) for v in distinct.slice(0, EXAMPLES).to_pylist()]


def suggest_type(prepared: PreparedColumn, decimal: str) -> tuple[DataType, str, tuple[str, ...]]:
    """Advisory storage type for one column, the reason and suggested missing tokens."""
    present = prepared.present()
    if len(present) == 0:
        return DataType.STRING, "no values in the preview rows; choose the type yourself", ()
    lower = pc.utf8_lower(present)
    if pc.all(pc.is_in(lower, value_set=pa.array(["true", "false"]))).as_py():
        return DataType.BOOLEAN, "every value is TRUE or FALSE", ()
    is_int = pc.match_substring_regex(present, INT_PATTERN)
    if pc.all(is_int).as_py():
        if pc.any(pc.match_substring_regex(present, LEADING_ZERO_PATTERN)).as_py():
            return (
                DataType.STRING,
                "values with leading zeros (such as '007') look like identifiers, so they "
                "are kept as text",
                (),
            )
        return DataType.INT64, "every value is a whole number", ()
    is_number = pc.match_substring_regex(present, float_pattern(decimal))
    if pc.all(is_number).as_py():
        return DataType.FLOAT64, "every value is a number", ()
    if pc.all(pc.match_substring_regex(present, temporal.ISO_DATE_PATTERN)).as_py():
        return DataType.DATE, "every value is a date written YYYY-MM-DD (ISO 8601)", ()
    if pc.all(pc.match_substring_regex(present, temporal.ISO_DATETIME_PATTERN)).as_py():
        return (
            DataType.DATETIME,
            "every value is a date and time written YYYY-MM-DD HH:MM (ISO 8601); no time "
            "zone is stored",
            (),
        )
    looks_like_date = pc.match_substring_regex(present, temporal.LOOKS_LIKE_DATE_PATTERN)
    if pc.all(looks_like_date).as_py():
        example = present[0].as_py()
        return (
            DataType.STRING,
            f"values look like dates (such as {example!r}); choose 'date' and say whether "
            "the day or the month comes first, which is never guessed",
            (),
        )

    not_number = pc.invert(is_number)
    others = _examples(present, not_number)
    reason = "contains text values such as " + ", ".join(repr(v) for v in others)
    tokens: tuple[str, ...] = ()
    if _count(is_number) >= len(present) / 2:
        tokens = tuple(v for v in others if v in COMMON_MISSING_MARKERS)
        if tokens:
            reason += (
                "; if " + ", ".join(repr(t) for t in tokens) + " mean missing, add them as "
                "missing-value tokens and choose a numeric type"
            )
        trimmed = pc.utf8_trim_whitespace(present)
        if pc.any(
            pc.and_(not_number, pc.match_substring_regex(trimmed, float_pattern(decimal)))
        ).as_py():
            reason += "; some numbers have surrounding spaces (turn on 'Trim spaces')"
        if pc.any(pc.match_substring_regex(present, CENSORED_PATTERN)).as_py():
            reason += (
                "; values such as '<0.1' look like detection-limit (censored) values and are "
                "kept as text, because censored values must not be treated as missing"
            )
    return DataType.STRING, reason, tokens


def suggest_columns(
    raw: RawTable, options: ImportOptions, names: list[str]
) -> list[ColumnSuggestion]:
    suggestions = []
    for i, column in enumerate(raw.columns):
        prepared = prepare(column, options)
        data_type, reason, tokens = suggest_type(prepared, options.decimal_separator)
        include = True
        if raw.row_count and prepared.blank_count == raw.row_count:
            if raw.truncated:
                # Only the first rows were read: later rows may hold values, so keep it.
                reason = (
                    f"Blank in the first {raw.row_count} rows; imported because later rows "
                    "were not previewed. Untick to leave it out."
                )
            else:
                include = False
                reason = (
                    "Blank in every row, so it is left out. Tick to import it anyway; the "
                    "original file keeps it either way."
                )
        date_format = ISO_DATE_FORMAT if data_type in TEMPORAL_TYPES else None
        suggestions.append(
            ColumnSuggestion(
                spec=ColumnSpec(i, names[i], data_type, include=include, date_format=date_format),
                source_name=raw.header[i] if raw.header is not None else None,
                reason=reason,
                values_examined=len(prepared.values) - prepared.missing_count,
                blank_count=prepared.blank_count,
                missing_token_counts={t: c for t, c in prepared.token_counts.items() if c},
                suggested_missing_tokens=tokens,
            )
        )
    return suggestions


# --------------------------------------------------------------------- conversion
def _mismatch(
    spec: ColumnSpec, values: pa.Array, bad: pa.Array, what: str, hint: str
) -> ImportIssue:
    rows = pc.indices_nonzero(bad).slice(0, EXAMPLES).to_pylist()
    shown = ", ".join(f"{values[r].as_py()!r} (row {r + 1})" for r in rows)
    total = _count(bad)
    return ImportIssue(
        Severity.ERROR,
        "type_mismatch",
        f"Column {spec.name!r} is set to {what}, but {total} value(s) are not: {shown}",
        hint,
        column=spec.name,
        row=rows[0] + 1,
    )


_NUMBER_HINT = (
    "Choose 'text' for this column, add the values as missing-value tokens if they mean "
    "missing, or correct the source file."
)


def _null_where(mask: pa.Array, values: pa.Array) -> pa.Array:
    return pc.if_else(mask, pa.scalar(None, values.type), values)


def convert_column(
    prepared: PreparedColumn, spec: ColumnSpec, decimal: str
) -> tuple[pa.Array, ImportIssue | None]:
    array, issue = _convert_type(prepared, spec, decimal)
    if issue is None and spec.levels is not None:
        issue = _unexpected_levels(prepared, spec, array)
    return array, issue


def _unexpected_levels(
    prepared: PreparedColumn, spec: ColumnSpec, array: pa.Array
) -> ImportIssue | None:
    """Values outside the declared levels (compared as stored: whole numbers as digits)."""
    assert spec.levels is not None
    text = array if spec.data_type is DataType.STRING else pc.cast(array, pa.string())
    present = pc.invert(prepared.missing)
    allowed = pc.fill_null(pc.is_in(text, value_set=pa.array(list(spec.levels))), False)
    bad = pc.and_(present, pc.invert(allowed))
    total = _count(bad)
    if not total:
        return None
    rows = pc.indices_nonzero(bad).slice(0, EXAMPLES).to_pylist()
    shown = ", ".join(f"{prepared.values[r].as_py()!r} (row {r + 1})" for r in rows)
    distinct = pc.unique(pc.filter(prepared.values, bad)).to_pylist()
    return ImportIssue(
        Severity.ERROR,
        "unexpected_level",
        f"Column {spec.name!r} allows only its declared levels, but {total} value(s) are "
        f"not among them: {shown}",
        f"Add the level(s) {', '.join(repr(v) for v in distinct[:EXAMPLES])} if they are "
        "valid, declare them as missing-value tokens if they mean missing, or correct the "
        "source file.",
        column=spec.name,
        row=rows[0] + 1,
    )


def _convert_temporal(
    prepared: PreparedColumn, spec: ColumnSpec
) -> tuple[pa.Array, ImportIssue | None]:
    values, missing = prepared.values, prepared.missing
    assert spec.date_format is not None
    present = pc.invert(missing)
    form = temporal.matches(values, spec.data_type, spec.date_format)
    bad = pc.and_(present, pc.invert(form))
    what = temporal.describe(spec.data_type, spec.date_format)
    if _count(bad):
        hint = "Choose the format the file uses, choose 'text', or correct the source file."
        if spec.data_type is DataType.DATE and _count(
            pc.and_(
                bad,
                pc.fill_null(
                    pc.match_substring_regex(values, temporal.ISO_DATETIME_PATTERN), False
                ),
            )
        ):
            hint = (
                "Some values include a time of day; choose 'date and time' so it is not "
                "lost. " + hint
            )
        elif spec.date_format != ISO_DATE_FORMAT and _count(
            pc.and_(
                bad,
                pc.fill_null(pc.match_substring_regex(values, temporal.ISO_DATE_PATTERN), False),
            )
        ):
            hint = (
                "Some values are written YYYY-MM-DD, as Excel stores date cells; choose that "
                "format. " + hint
            )
        return values, _mismatch(spec, values, bad, what, hint)
    result, impossible = temporal.parse(values, present, spec.data_type, spec.date_format)
    if _count(impossible):
        return values, _mismatch(
            spec,
            values,
            impossible,
            f"real calendar {what}",
            "These dates or times do not exist (for example 30 February or 25:00); check "
            "the day/month order and the source file.",
        )
    return result, None


def _convert_type(
    prepared: PreparedColumn, spec: ColumnSpec, decimal: str
) -> tuple[pa.Array, ImportIssue | None]:
    values, missing = prepared.values, prepared.missing
    if spec.data_type is DataType.STRING:
        return _null_where(missing, values), None

    if spec.data_type in TEMPORAL_TYPES:
        return _convert_temporal(prepared, spec)

    if spec.data_type is DataType.BOOLEAN:
        lower = pc.utf8_lower(values)
        valid = pc.is_in(lower, value_set=pa.array(["true", "false"]))
        bad = pc.and_(pc.invert(missing), pc.invert(valid))
        if _count(bad):
            return values, _mismatch(spec, values, bad, "TRUE/FALSE values", _NUMBER_HINT)
        return _null_where(missing, pc.equal(lower, "true")), None

    pattern = INT_PATTERN if spec.data_type is DataType.INT64 else float_pattern(decimal)
    valid = pc.match_substring_regex(values, pattern)
    bad = pc.and_(pc.invert(missing), pc.invert(valid))
    if _count(bad):
        if spec.data_type is DataType.INT64:
            what, hint = "whole numbers (int64)", _NUMBER_HINT
            if pc.any(
                pc.and_(bad, pc.match_substring_regex(values, float_pattern(decimal)))
            ).as_py():
                hint = "Some values have decimals; choose 'decimal number (float64)'. " + hint
        else:
            what, hint = f"numbers with '{decimal}' as decimal separator (float64)", _NUMBER_HINT
        if (
            not prepared_trimmed(values)
            and pc.any(
                pc.and_(bad, pc.match_substring_regex(pc.utf8_trim_whitespace(values), pattern))
            ).as_py()
        ):
            hint = "Some values have surrounding spaces; turn on 'Trim spaces'. " + hint
        return values, _mismatch(spec, values, bad, what, hint)

    cleaned = pc.replace_substring_regex(values, r"^\+", "")
    if spec.data_type is DataType.FLOAT64 and decimal == ",":
        cleaned = pc.replace_substring(cleaned, ",", ".")
    cleaned = _null_where(missing, cleaned)
    if spec.data_type is DataType.INT64:
        try:
            return pc.cast(cleaned, pa.int64()), None
        except pa.ArrowInvalid:
            too_big = pa.array(
                [v is not None and abs(int(v)) > INT64_MAX for v in cleaned.to_pylist()]
            )
            return values, _mismatch(
                spec, values, too_big, "64-bit whole numbers", "Choose 'decimal number' or 'text'."
            )
    result = pc.cast(cleaned, pa.float64())
    present = pc.invert(missing)
    overflow = pc.and_(present, pc.is_inf(result))
    underflow = pc.and_(
        pc.and_(present, pc.equal(result, 0.0)),
        pc.invert(pc.match_substring_regex(values, zero_pattern(decimal))),
    )
    out_of_range = pc.fill_null(pc.or_(overflow, underflow), False)
    if _count(out_of_range):
        return values, _mismatch(
            spec,
            values,
            out_of_range,
            "64-bit decimal numbers within the representable range",
            "Choose 'text' for this column or correct the values.",
        )
    return result, None


def prepared_trimmed(values: pa.Array) -> bool:
    """True when no value has surrounding whitespace (cheap check used for hints)."""
    return bool(pc.all(pc.equal(values, pc.utf8_trim_whitespace(values))).as_py())


def convert_table(
    raw: RawTable,
    specs: tuple[ColumnSpec, ...],
    options: ImportOptions,
    cancel: CancelCheck | None = None,
) -> tuple[pa.Table, list[dict[str, Any]], list[ImportIssue]]:
    """Convert every included column to its declared type, or raise with all mismatches.

    Columns left out (``include`` False) are not converted or stored; the warnings report
    any that hold values, which remain in the preserved original file.
    """
    arrays: list[pa.Array] = []
    stats: list[dict[str, Any]] = []
    problems: list[ImportIssue] = []
    warnings: list[ImportIssue] = []
    for spec in specs:
        check_cancel(cancel)
        if not spec.include:
            filled = excluded_value_count(raw, spec.source_position)
            if filled:
                warnings.append(
                    ImportIssue(
                        Severity.WARNING,
                        "excluded_column_has_values",
                        f"Column {spec.source_position + 1} ({spec.name or 'no header'}) was "
                        f"left out at your choice but holds {filled:,} value(s); they are not "
                        "in the dataset and remain in the preserved original file",
                        "Import the file again with the column ticked if you need them.",
                        column=spec.name or None,
                    )
                )
            continue
        prepared = prepare(raw.columns[spec.source_position], options)
        array, issue = convert_column(prepared, spec, options.decimal_separator)
        if issue is not None:
            problems.append(issue)
        arrays.append(array)
        column_stats: dict[str, Any] = {
            "blank_count": prepared.blank_count,
            "missing_token_counts": prepared.token_counts,
            "missing_count": prepared.missing_count,
            "non_missing_count": len(prepared.values) - prepared.missing_count,
        }
        if raw.cell_kinds is not None:
            column_stats["source_cell_types"] = raw.cell_kinds[spec.source_position]
        stats.append(column_stats)
    if problems:
        raise DatasetImportError(
            f"{len(problems)} column(s) contain values that do not match the chosen type",
            problems,
            user_action=problems[0].user_action,
        )
    if raw.row_count == 0:
        warnings.append(
            ImportIssue(
                Severity.WARNING,
                "empty_dataset",
                "The source has column headers but no data rows; an empty dataset was imported",
            )
        )
    table = pa.table(arrays, names=[spec.name for spec in specs if spec.include])
    return table, stats, warnings


def excluded_value_count(raw: RawTable, position: int) -> int:
    """Non-blank cells in a source column (whitespace-only cells count as blank)."""
    column = raw.columns[position]
    blank = pc.equal(pc.utf8_trim_whitespace(column), "")
    return len(column) - _count(pc.fill_null(blank, True))
