"""Dataset import and storage value objects (standard library only).

Storage type (:class:`DataType`) is kept separate from the scientific
measurement level and the column's role (PRD v1.0 sections 6.3 and 8.2).
Inferred types are suggestions; the user confirms a :class:`ColumnSpec` for
every source column before anything is imported (PRD v1.0 section 8.4).
"""

from __future__ import annotations

import codecs
import unicodedata
from dataclasses import dataclass, field, replace
from enum import StrEnum
from pathlib import Path
from typing import Any

from pyr_stateplot.domain.errors import (
    InvalidColumnSpecError,
    InvalidImportOptionsError,
)
from pyr_stateplot.domain.project import Severity

MAX_SKIP_ROWS = 10_000
MAX_COLUMN_NAME_LENGTH = 256
MAX_DATASET_NAME_LENGTH = 200
MAX_UNIT_LENGTH = 64
MAX_DESCRIPTION_LENGTH = 2000
DEFAULT_PREVIEW_ROWS = 200


class DataType(StrEnum):
    """Physical storage type of a column in the analytical (Parquet) copy."""

    STRING = "string"
    INT64 = "int64"
    FLOAT64 = "float64"
    BOOLEAN = "boolean"
    DATE = "date"  # calendar date (Parquet date32)
    DATETIME = "datetime"  # date and time of day, no time zone (Parquet timestamp[us])


class MeasurementLevel(StrEnum):
    NOMINAL = "nominal"
    ORDINAL = "ordinal"
    INTERVAL = "interval"
    RATIO = "ratio"


class ColumnRole(StrEnum):
    """Scientific role of a column (PRD v1.0 section 8.2)."""

    IDENTIFIER = "identifier"
    EXPERIMENTAL_UNIT_ID = "experimental_unit_id"
    SUBJECT_ID = "subject_id"
    GROUP = "group"
    FACTOR = "factor"
    OUTCOME = "outcome"
    PREDICTOR = "predictor"
    COVARIATE = "covariate"
    TIME = "time"
    BATCH = "batch"


IDENTIFIER_ROLES = frozenset(
    {ColumnRole.IDENTIFIER, ColumnRole.EXPERIMENTAL_UNIT_ID, ColumnRole.SUBJECT_ID}
)
NUMERIC_TYPES = frozenset({DataType.INT64, DataType.FLOAT64})
TEMPORAL_TYPES = frozenset({DataType.DATE, DataType.DATETIME})
QUANTITATIVE_LEVELS = frozenset({MeasurementLevel.INTERVAL, MeasurementLevel.RATIO})
CATEGORICAL_LEVELS = frozenset({MeasurementLevel.NOMINAL, MeasurementLevel.ORDINAL})
LEVEL_TYPES = frozenset({DataType.STRING, DataType.INT64})  # types that may declare levels
MAX_LEVELS = 1000
MAX_LEVEL_LENGTH = 256

# Date formats a column may declare (ADR-017). The day/month order is never guessed: every
# date column names one of these. Day and month may have one or two digits except in the
# ISO form; years always have four. A date-and-time column uses the same date part
# followed by a time of day (HH:MM, HH:MM:SS or HH:MM:SS.ffffff); ISO allows "T" or a space.
DATE_FORMATS: dict[str, str] = {
    "YYYY-MM-DD": "YYYY-MM-DD (ISO 8601)",
    "YYYY/MM/DD": "YYYY/MM/DD",
    "DD/MM/YYYY": "DD/MM/YYYY (day first)",
    "DD.MM.YYYY": "DD.MM.YYYY (day first)",
    "DD-MM-YYYY": "DD-MM-YYYY (day first)",
    "MM/DD/YYYY": "MM/DD/YYYY (month first)",
}
ISO_DATE_FORMAT = "YYYY-MM-DD"


class SourceFormat(StrEnum):
    DELIMITED = "delimited"  # CSV, TSV and other single-character delimiters
    XLSX = "xlsx"


def _has_control_chars(text: str) -> bool:
    return any(unicodedata.category(ch) == "Cc" for ch in text)


@dataclass(frozen=True)
class ImportIssue:
    """A problem found while previewing or importing. Rows are 1-based data rows."""

    severity: Severity
    code: str
    message: str
    user_action: str | None = None
    column: str | None = None
    row: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "severity": self.severity.value,
            "code": self.code,
            "message": self.message,
            "user_action": self.user_action,
            "column": self.column,
            "row": self.row,
        }


@dataclass(frozen=True)
class ImportOptions:
    """How to read a source file. Every option is explicit and recorded with the import."""

    source_format: SourceFormat
    has_header: bool = True
    skip_rows: int = 0
    missing_tokens: tuple[str, ...] = ()
    trim_whitespace: bool = False
    # Delimited text only
    delimiter: str = ","
    encoding: str = "utf-8"
    decimal_separator: str = "."
    quote_char: str = '"'
    # XLSX only (None = first sheet; the preview resolves it to a name)
    sheet: str | None = None

    def validated(self) -> ImportOptions:
        """Return normalised options or raise :class:`InvalidImportOptionsError`."""
        problems: list[str] = []
        try:
            source_format = SourceFormat(self.source_format)
        except ValueError:
            raise InvalidImportOptionsError(
                f"Unsupported source format: {self.source_format!r}"
            ) from None
        if type(self.skip_rows) is not int or not 0 <= self.skip_rows <= MAX_SKIP_ROWS:
            problems.append(f"rows to skip must be a whole number from 0 to {MAX_SKIP_ROWS}")
        tokens: list[str] = []
        for token in self.missing_tokens:
            if not isinstance(token, str) or token == "":
                problems.append(
                    "missing-value tokens must be non-empty text (blank cells are always "
                    "treated as missing and counted separately)"
                )
            elif "\n" in token or "\r" in token:
                problems.append(f"missing-value token {token!r} contains a line break")
            elif token not in tokens:
                tokens.append(token)
        encoding = self.encoding
        if source_format is SourceFormat.DELIMITED:
            if len(self.delimiter) != 1 or self.delimiter in "\r\n":
                problems.append("the delimiter must be a single character other than a line break")
            if len(self.quote_char) != 1 or self.quote_char in "\r\n":
                problems.append("the quote character must be a single character")
            elif self.quote_char == self.delimiter:
                problems.append("the quote character must differ from the delimiter")
            if self.decimal_separator not in (".", ","):
                problems.append("the decimal separator must be '.' or ','")
            try:
                encoding = codecs.lookup(self.encoding).name
                "test".encode(encoding).decode(encoding)
            except (LookupError, TypeError):
                problems.append(f"unknown text encoding {self.encoding!r}")
        elif self.sheet is not None and (not isinstance(self.sheet, str) or not self.sheet):
            problems.append("the sheet name must be non-empty text")
        if problems:
            raise InvalidImportOptionsError(
                "Invalid import options: " + "; ".join(problems),
                user_action="Correct the highlighted import options.",
                details={"problems": problems},
            )
        return replace(
            self, source_format=source_format, missing_tokens=tuple(tokens), encoding=encoding
        )

    def to_dict(self) -> dict[str, Any]:
        """The options that apply to this format, as recorded with the import."""
        data: dict[str, Any] = {
            "source_format": str(self.source_format),
            "has_header": self.has_header,
            "skip_rows": self.skip_rows,
            "missing_tokens": list(self.missing_tokens),
            "trim_whitespace": self.trim_whitespace,
        }
        if self.source_format == SourceFormat.DELIMITED:
            data.update(
                delimiter=self.delimiter,
                encoding=self.encoding,
                decimal_separator=self.decimal_separator,
                quote_char=self.quote_char,
            )
        else:
            data["sheet"] = self.sheet
        return data


@dataclass(frozen=True)
class ColumnLimits:
    """Detection and quantification limits of a measurement, in the column's unit.

    Recorded as metadata only (PRD v1.0 section 8.2); values are never changed or
    censored because of them. Censoring states per value are a later milestone.
    """

    detection: float | None = None  # limit of detection (LOD)
    lower_quantification: float | None = None  # LLOQ
    upper_quantification: float | None = None  # ULOQ

    def is_empty(self) -> bool:
        return (self.detection, self.lower_quantification, self.upper_quantification) == (
            None,
            None,
            None,
        )

    def to_dict(self) -> dict[str, float | None]:
        return {
            "detection": self.detection,
            "lower_quantification": self.lower_quantification,
            "upper_quantification": self.upper_quantification,
        }


@dataclass(frozen=True)
class ColumnSpec:
    """The user-confirmed definition of one source column.

    ``include`` False leaves the column out of the stored dataset. The choice is explicit
    and recorded with the dataset version; the values stay in the preserved original file.
    ``levels`` are the permitted values of a categorical column, in order for an ordinal
    one. ``date_format`` is required for date and date-and-time columns.
    """

    source_position: int
    name: str
    data_type: DataType
    role: ColumnRole | None = None
    measurement_level: MeasurementLevel | None = None
    unit: str | None = None
    description: str | None = None
    include: bool = True
    levels: tuple[str, ...] | None = None
    date_format: str | None = None
    limits: ColumnLimits | None = None


def _clean_optional(
    value: str | None, limit: int, label: str, problems: list[str], *, multiline: bool = False
) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    if len(cleaned) > limit:
        problems.append(f"{label} is longer than {limit} characters")
    if _has_control_chars(cleaned.replace("\n", "") if multiline else cleaned):
        problems.append(f"{label} contains control characters")
    return cleaned or None


def validate_column_specs(
    specs: tuple[ColumnSpec, ...], column_count: int
) -> tuple[ColumnSpec, ...]:
    """Check that ``specs`` define every source column exactly once, consistently.

    Every source column must be listed, including those left out (``include`` False), so
    leaving a column out is always an explicit choice. Only included columns are checked
    for names, types and roles; at least one must be included.

    Returns normalised specs (names and units trimmed). Raises
    :class:`InvalidColumnSpecError` listing every problem.
    """
    problems: list[str] = []
    if column_count == 0:
        problems.append("the source has no columns")
    positions = [spec.source_position for spec in specs]
    if sorted(positions) != list(range(column_count)):
        problems.append(
            f"every one of the {column_count} source columns must be defined exactly once"
        )
    if specs and column_count and not any(spec.include is not False for spec in specs):
        problems.append("choose at least one column to import")
    normalised: list[ColumnSpec] = []
    seen: dict[str, int] = {}
    for spec in sorted(specs, key=lambda s: s.source_position):
        label = f"column {spec.source_position + 1}"
        if type(spec.include) is not bool:
            problems.append(f"{label}: include must be true or false")
            continue
        if not spec.include:
            name = spec.name.strip() if isinstance(spec.name, str) else ""
            normalised.append(replace(spec, name=name))
            continue
        name = spec.name.strip() if isinstance(spec.name, str) else ""
        if not name:
            problems.append(f"{label} has no name")
        elif len(name) > MAX_COLUMN_NAME_LENGTH:
            problems.append(f"{label} name is longer than {MAX_COLUMN_NAME_LENGTH} characters")
        elif _has_control_chars(name):
            problems.append(f"{label} name contains control characters")
        elif name in seen:
            problems.append(f"column name {name!r} is used more than once")
        seen.setdefault(name, spec.source_position)
        try:
            data_type = DataType(spec.data_type)
            role = ColumnRole(spec.role) if spec.role is not None else None
            level = (
                MeasurementLevel(spec.measurement_level)
                if spec.measurement_level is not None
                else None
            )
        except ValueError as exc:
            problems.append(f"{label}: {exc}")
            continue
        if role in IDENTIFIER_ROLES and data_type is not DataType.STRING:
            problems.append(
                f"{name or label} is an identifier and must be stored as text, so values "
                "such as 001 keep their leading zeros"
            )
        shown = name or label
        if level is MeasurementLevel.RATIO and data_type not in NUMERIC_TYPES:
            problems.append(f"{shown}: ratio measurements need a numeric type")
        elif level is MeasurementLevel.INTERVAL and data_type not in NUMERIC_TYPES | TEMPORAL_TYPES:
            problems.append(f"{shown}: interval measurements need a numeric or date type")
        date_format = _checked_date_format(spec.date_format, data_type, shown, problems)
        levels = _checked_levels(spec.levels, data_type, level, shown, problems)
        limits = _checked_limits(spec.limits, data_type, shown, problems)
        unit = _clean_optional(spec.unit, MAX_UNIT_LENGTH, f"{name or label} unit", problems)
        description = _clean_optional(
            spec.description,
            MAX_DESCRIPTION_LENGTH,
            f"{name or label} description",
            problems,
            multiline=True,
        )
        normalised.append(
            ColumnSpec(
                spec.source_position,
                name,
                data_type,
                role,
                level,
                unit,
                description,
                levels=levels,
                date_format=date_format,
                limits=limits,
            )
        )
    if problems:
        raise InvalidColumnSpecError(
            "Invalid column definitions: " + "; ".join(problems),
            user_action="Review the column names, types and roles.",
            details={"problems": problems},
        )
    return tuple(normalised)


def _checked_date_format(
    value: str | None, data_type: DataType, shown: str, problems: list[str]
) -> str | None:
    if data_type in TEMPORAL_TYPES:
        if value not in DATE_FORMATS:
            problems.append(
                f"{shown}: choose a date format ({', '.join(DATE_FORMATS)}); the order of day "
                "and month is never guessed"
            )
            return None
        return value
    if value is not None:
        problems.append(f"{shown}: a date format applies only to date columns")
    return None


def _checked_levels(
    value: tuple[str, ...] | None,
    data_type: DataType,
    level: MeasurementLevel | None,
    shown: str,
    problems: list[str],
) -> tuple[str, ...] | None:
    if value is None:
        if level is MeasurementLevel.ORDINAL and data_type is DataType.STRING:
            problems.append(
                f"{shown}: an ordinal text column needs its levels in order (lowest first)"
            )
        return None
    if data_type not in LEVEL_TYPES:
        problems.append(f"{shown}: levels can be declared only for text or whole-number columns")
        return None
    if level not in CATEGORICAL_LEVELS:
        problems.append(f"{shown}: levels need the measurement level nominal or ordinal")
        return None
    if not isinstance(value, (tuple, list)) or not value:
        problems.append(f"{shown}: give at least one level, or none at all")
        return None
    if len(value) > MAX_LEVELS:
        problems.append(f"{shown}: at most {MAX_LEVELS} levels")
        return None
    cleaned: list[str] = []
    for item in value:
        text = item.strip() if isinstance(item, str) else ""
        if not text:
            problems.append(f"{shown}: levels must be non-empty text")
        elif len(text) > MAX_LEVEL_LENGTH or _has_control_chars(text):
            problems.append(f"{shown}: level {text[:40]!r} is too long or has control characters")
        elif text in cleaned:
            problems.append(f"{shown}: level {text!r} is listed more than once")
        elif data_type is DataType.INT64 and not _is_whole_number(text):
            problems.append(f"{shown}: level {text!r} is not a whole number")
        else:
            cleaned.append(str(int(text)) if data_type is DataType.INT64 else text)
    if data_type is DataType.INT64 and len(set(cleaned)) != len(cleaned):
        problems.append(f"{shown}: two levels are the same number")
    return tuple(cleaned)


def _is_whole_number(text: str) -> bool:
    body = text[1:] if text[:1] in "+-" else text
    return body.isascii() and body.isdigit()


def _checked_limits(
    value: ColumnLimits | None, data_type: DataType, shown: str, problems: list[str]
) -> ColumnLimits | None:
    if value is None or value.is_empty():
        return None
    if data_type not in NUMERIC_TYPES:
        problems.append(f"{shown}: detection and quantification limits need a numeric column")
        return None
    numbers = value.to_dict()
    for key, number in numbers.items():
        if number is not None and (
            isinstance(number, bool)
            or not isinstance(number, (int, float))
            or number != number
            or number in (float("inf"), float("-inf"))
        ):
            problems.append(f"{shown}: the {key.replace('_', ' ')} limit must be a finite number")
            return None
    lod, lloq, uloq = (
        numbers[k] for k in ("detection", "lower_quantification", "upper_quantification")
    )
    if lod is not None and lloq is not None and lod > lloq:
        problems.append(
            f"{shown}: the detection limit must not exceed the lower quantification limit"
        )
    lower = lloq if lloq is not None else lod
    if lower is not None and uloq is not None and lower >= uloq:
        problems.append(f"{shown}: the upper quantification limit must be above the lower limits")
    return ColumnLimits(
        None if lod is None else float(lod),
        None if lloq is None else float(lloq),
        None if uloq is None else float(uloq),
    )


def validate_dataset_name(name: str) -> str:
    cleaned = name.strip() if isinstance(name, str) else ""
    if not cleaned:
        raise InvalidColumnSpecError(
            "Dataset name is empty", code="invalid_dataset_name", user_action="Enter a name."
        )
    if len(cleaned) > MAX_DATASET_NAME_LENGTH or _has_control_chars(cleaned):
        raise InvalidColumnSpecError(
            f"Dataset name must be at most {MAX_DATASET_NAME_LENGTH} characters without "
            "control characters",
            code="invalid_dataset_name",
            user_action="Shorten the name or remove line breaks and tabs.",
        )
    return cleaned


@dataclass(frozen=True)
class ColumnSuggestion:
    """An advisory column definition derived from the preview rows."""

    spec: ColumnSpec
    source_name: str | None
    reason: str
    values_examined: int
    blank_count: int
    missing_token_counts: dict[str, int] = field(default_factory=dict)
    suggested_missing_tokens: tuple[str, ...] = ()


@dataclass(frozen=True)
class ImportPreview:
    """First rows of a source file as text, with suggested column definitions and issues."""

    source_path: str
    source_name: str
    size_bytes: int
    sha256: str
    options: ImportOptions
    sheet_names: tuple[str, ...]
    source_names: tuple[str | None, ...]
    rows: tuple[tuple[str, ...], ...]
    rows_truncated: bool
    suggestions: tuple[ColumnSuggestion, ...]
    issues: tuple[ImportIssue, ...]
    already_imported_as: tuple[str, ...] = ()

    @property
    def column_count(self) -> int:
        return len(self.suggestions)

    @property
    def has_errors(self) -> bool:
        return any(issue.severity is Severity.ERROR for issue in self.issues)

    def suggested_specs(self) -> tuple[ColumnSpec, ...]:
        return tuple(s.spec for s in self.suggestions)


@dataclass(frozen=True)
class ImportRequest:
    source_path: Path
    options: ImportOptions
    columns: tuple[ColumnSpec, ...]
    dataset_name: str
    description: str | None = None
    expected_sha256: str | None = None  # from the preview; detects a changed source
    # Set for a table typed into the app (ADR-029): the source is a file the app wrote,
    # so no outside path is recorded, and the table's layout is kept with the version.
    typed_table: dict[str, Any] | None = None


@dataclass(frozen=True)
class ColumnInfo:
    column_id: str
    position: int
    name: str
    data_type: DataType
    role: ColumnRole | None
    measurement_level: MeasurementLevel | None
    unit: str | None
    description: str | None
    metadata: dict[str, Any]
    levels: tuple[str, ...] | None = None
    date_format: str | None = None
    limits: ColumnLimits | None = None


@dataclass(frozen=True)
class RawFileInfo:
    raw_file_id: str
    original_name: str
    relative_path: str
    media_type: str
    size_bytes: int
    sha256: str
    imported_at: str


@dataclass(frozen=True)
class DatasetVersionInfo:
    dataset_id: str
    dataset_name: str
    description: str | None
    dataset_version_id: str
    version_number: int
    storage_format: str
    relative_path: str
    row_count: int
    column_count: int
    sha256: str
    size_bytes: int | None
    created_at: str
    raw_file: RawFileInfo | None
    transformation: dict[str, Any]
    columns: tuple[ColumnInfo, ...]
    warnings: tuple[ImportIssue, ...] = ()
    source_dataset_version_id: str | None = None  # the version this one was derived from


@dataclass(frozen=True)
class InterruptedImport:
    operation_id: str
    source_name: str
    started_at: str
    staged_paths: tuple[str, ...]
