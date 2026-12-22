"""Edits and transformations of stored datasets (PRD v1.0 sections 8.1, 8.3, 8.5; ADR-018).

Each operation is a typed, immutable request. It names its input version and refers to
columns by column ID, so its parameters say exactly what was done and can be run again.
Running one never changes the input: it makes a new dataset version (a new dataset for a
reshape) whose transformation record holds the parameters given here and the results.

Values are stored in parameters as JSON: text, whole numbers, decimal numbers and
TRUE/FALSE as themselves, dates as ``YYYY-MM-DD`` and date-times as
``YYYY-MM-DDTHH:MM:SS.ffffff`` (no time zone).
"""

from __future__ import annotations

import datetime as dt
import math
import re
from dataclasses import dataclass
from enum import StrEnum

from pyr_stateplot.domain.dataset import (
    ColumnInfo,
    ColumnLimits,
    ColumnRole,
    DataType,
    MeasurementLevel,
)

INT64_MIN, INT64_MAX = -(2**63), 2**63 - 1
EXACT_FLOAT_INTEGER = 2**53  # larger whole numbers are not exact as decimal numbers
MAX_EDITS = 100_000
MAX_CONDITIONS = 20
MAX_WIDER_COLUMNS = 1000

_INT_TEXT = re.compile(r"^[+-]?[0-9]+$")
_FLOAT_TEXT = re.compile(r"^[+-]?([0-9]+(\.[0-9]*)?|\.[0-9]+)([eE][+-]?[0-9]+)?$")
_DATE_TEXT = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
_DATETIME_TEXT = re.compile(
    r"^([0-9]{4}-[0-9]{2}-[0-9]{2})[T ]([0-9]{2}):([0-9]{2})(?::([0-9]{2})(?:\.([0-9]{1,6}))?)?$"
)


class DeriveOperation(StrEnum):
    ADD = "add"
    SUBTRACT = "subtract"
    MULTIPLY = "multiply"
    DIVIDE = "divide"
    LOG = "log"  # natural logarithm
    LOG10 = "log10"
    LOG2 = "log2"
    STANDARDISE = "standardise"  # (x - mean) / sample SD


ARITHMETIC = frozenset(
    {
        DeriveOperation.ADD,
        DeriveOperation.SUBTRACT,
        DeriveOperation.MULTIPLY,
        DeriveOperation.DIVIDE,
    }
)
LOGARITHMS = frozenset({DeriveOperation.LOG, DeriveOperation.LOG10, DeriveOperation.LOG2})


class ConditionOp(StrEnum):
    EQUAL = "="
    NOT_EQUAL = "!="
    LESS = "<"
    LESS_EQUAL = "<="
    GREATER = ">"
    GREATER_EQUAL = ">="
    IS_MISSING = "is missing"
    NOT_MISSING = "is not missing"


ORDERING_OPS = frozenset(
    {ConditionOp.LESS, ConditionOp.LESS_EQUAL, ConditionOp.GREATER, ConditionOp.GREATER_EQUAL}
)
MISSING_OPS = frozenset({ConditionOp.IS_MISSING, ConditionOp.NOT_MISSING})


# ------------------------------------------------------------------------- values
def value_problem(value: object, column: ColumnInfo) -> str | None:
    """Why ``value`` cannot be stored in ``column`` (None = it can). None means missing."""
    if value is None:
        return None
    kind = column.data_type
    if kind is DataType.STRING:
        ok = isinstance(value, str)
    elif kind is DataType.INT64:
        ok = type(value) is int and INT64_MIN <= value <= INT64_MAX
    elif kind is DataType.FLOAT64:
        ok = type(value) is float and math.isfinite(value)
    elif kind is DataType.BOOLEAN:
        ok = type(value) is bool
    elif kind is DataType.DATE:
        ok = type(value) is dt.date
    else:
        ok = type(value) is dt.datetime and value.tzinfo is None
    if not ok:
        return f"{value!r} is not a valid {_type_words(kind)} for {column.name!r}"
    if column.levels is not None:
        text = str(value)
        if text not in column.levels:
            return f"{value!r} is not one of the levels of {column.name!r}"
    return None


def _type_words(kind: DataType) -> str:
    return {
        DataType.STRING: "text value",
        DataType.INT64: "64-bit whole number",
        DataType.FLOAT64: "finite decimal number",
        DataType.BOOLEAN: "TRUE/FALSE value",
        DataType.DATE: "date",
        DataType.DATETIME: "date and time without a time zone",
    }[kind]


def parse_cell_text(text: str, column: ColumnInfo) -> object:
    """The typed value of text typed or pasted into a cell. Empty text means missing.

    Text is kept exactly as written. Numbers use '.' as the decimal separator; dates and
    date-times are read in ISO form, as the grid shows them, so day and month are never
    ambiguous. Raises ``ValueError`` with a message naming the column.
    """
    if text == "":
        return None
    kind = column.data_type
    value: object
    if kind is DataType.STRING:
        value = text
    elif kind is DataType.INT64:
        stripped = text.strip()
        if not _INT_TEXT.match(stripped):
            raise ValueError(f"{column.name!r} holds whole numbers; {text!r} is not one")
        value = int(stripped)
    elif kind is DataType.FLOAT64:
        stripped = text.strip()
        if not _FLOAT_TEXT.match(stripped):
            raise ValueError(
                f"{column.name!r} holds decimal numbers written with '.'; {text!r} is not one"
            )
        value = float(stripped)
        if not math.isfinite(value):
            raise ValueError(f"{text!r} is too large for {column.name!r}")
    elif kind is DataType.BOOLEAN:
        lowered = text.strip().lower()
        if lowered not in ("true", "false"):
            raise ValueError(f"{column.name!r} holds TRUE or FALSE; {text!r} is neither")
        value = lowered == "true"
    elif kind is DataType.DATE:
        value = _parse_date(text.strip(), column.name)
    else:
        value = _parse_datetime(text.strip(), column.name)
    problem = value_problem(value, column)
    if problem is not None:
        raise ValueError(problem)
    return value


def _parse_date(text: str, name: str) -> dt.date:
    if not _DATE_TEXT.match(text):
        raise ValueError(f"{name!r} holds dates written YYYY-MM-DD; {text!r} is not one")
    try:
        value = dt.date.fromisoformat(text)
    except ValueError:
        raise ValueError(f"{text!r} is not a real calendar date ({name!r})") from None
    return value


def _parse_datetime(text: str, name: str) -> dt.datetime:
    match = _DATETIME_TEXT.match(text)
    if match is None:
        raise ValueError(
            f"{name!r} holds dates and times written YYYY-MM-DD HH:MM[:SS]; {text!r} is not one"
        )
    day, hour, minute, second, fraction = match.groups()
    try:
        date = dt.date.fromisoformat(day)
        value = dt.datetime(
            date.year,
            date.month,
            date.day,
            int(hour),
            int(minute),
            int(second or 0),
            int((fraction or "0").ljust(6, "0")),
        )
    except ValueError:
        raise ValueError(f"{text!r} is not a real date and time ({name!r})") from None
    return value


def encode_value(value: object) -> object:
    """A typed cell value as JSON."""
    if isinstance(value, dt.datetime):
        return value.isoformat(timespec="microseconds")
    if isinstance(value, dt.date):
        return value.isoformat()
    return value


def decode_value(raw: object, kind: DataType) -> object:
    """The typed cell value of JSON written by :func:`encode_value`."""
    if raw is None:
        return None
    if kind is DataType.DATE and isinstance(raw, str):
        return dt.date.fromisoformat(raw)
    if kind is DataType.DATETIME and isinstance(raw, str):
        return dt.datetime.fromisoformat(raw)
    if kind is DataType.FLOAT64 and type(raw) is int:
        return float(raw)
    return raw


def value_text(value: object) -> str:
    """Canonical text of a value: what the grid shows and what a change to text stores."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, float):
        return repr(value)
    return str(value)  # dates and date-times in ISO form, as the grid shows them


# --------------------------------------------------------------------- operations
@dataclass(frozen=True)
class CellEdit:
    row: int  # 0-based row of the input version
    column_id: str
    value: object  # typed for the column; None = missing


@dataclass(frozen=True)
class EditCells:
    """Changed cell values, saved together as one new version."""

    source_version_id: str
    edits: tuple[CellEdit, ...]
    note: str | None = None


@dataclass(frozen=True)
class ChangeType:
    """Store one column with another type; every value must convert exactly.

    The column's measurement level, levels and limits after the change are given
    explicitly, so nothing about the column's meaning is dropped silently.
    """

    source_version_id: str
    column_id: str
    to_type: DataType
    date_format: str | None = None  # how text is written, when converting text to dates
    measurement_level: MeasurementLevel | None = None
    levels: tuple[str, ...] | None = None
    limits: ColumnLimits | None = None
    note: str | None = None


@dataclass(frozen=True)
class DeriveColumn:
    """A new decimal-number column computed from numeric columns; appended at the end."""

    source_version_id: str
    name: str
    operation: DeriveOperation
    column_id: str
    other_column_id: str | None = None  # second operand of arithmetic: a column…
    constant: float | None = None  # …or a number
    unit: str | None = None
    role: ColumnRole | None = None
    measurement_level: MeasurementLevel | None = None
    description: str | None = None
    note: str | None = None


@dataclass(frozen=True)
class RowCondition:
    column_id: str
    op: ConditionOp
    value: object = None  # typed for the column; None for the missing tests


@dataclass(frozen=True)
class FilterRows:
    """Keep (or remove) the rows that meet every condition. A reason is required.

    A comparison with a missing value is not met, so with ``keep`` False rows whose value
    is missing stay unless a condition tests for missing values.
    """

    source_version_id: str
    conditions: tuple[RowCondition, ...]
    keep: bool
    note: str


@dataclass(frozen=True)
class ReshapeLonger:
    """Wide to long: each value column becomes rows of one name column and one value column.

    Columns that are neither identifiers nor values are left out, explicitly. The output
    is a new dataset.
    """

    source_version_id: str
    id_column_ids: tuple[str, ...]
    value_column_ids: tuple[str, ...]
    names_to: str
    values_to: str
    dataset_name: str
    note: str | None = None


@dataclass(frozen=True)
class ReshapeWider:
    """Long to wide: each value of ``names_from`` becomes a column of ``values_from`` values.

    Rows are identified by the identifier columns; a repeated identifier-and-name pair is
    refused rather than combined. The output is a new dataset.
    """

    source_version_id: str
    id_column_ids: tuple[str, ...]
    names_from_column_id: str
    values_from_column_id: str
    dataset_name: str
    note: str | None = None


class RepeatStatistic(StrEnum):
    MEAN = "mean"
    MEDIAN = "median"


class MissingRepeats(StrEnum):
    USE_PRESENT = "use_present"  # summarise the repeats that have a value; the count says how many
    REQUIRE_ALL = "require_all"  # a unit with any repeat missing gets a missing summary


@dataclass(frozen=True)
class RepeatSet:
    """Columns that are technical repeats of one measurement on the same unit."""

    name: str  # the name of the summary column
    column_ids: tuple[str, ...]


@dataclass(frozen=True)
class SummariseRepeats:
    """Technical repeats become one value per unit: their mean or median (ADR-029).

    Each set of repeat columns is replaced, where its first column stood, by the summary
    and by the number of repeats it used. The statistic and the treatment of missing
    repeats are chosen, never assumed, and are recorded; the repeats stay in the
    earlier version and in the original file.
    """

    source_version_id: str
    sets: tuple[RepeatSet, ...]
    statistic: RepeatStatistic
    missing: MissingRepeats
    note: str | None = None


@dataclass(frozen=True)
class UnitsFromColumns:
    """Cells of value columns become one row per unit, labelled by column and row (ADR-029).

    For tables with no unit column, such as a Groups table (each cell is one unit) or an
    X–Y table: each filled cell of a value column becomes a row with a unit label
    "<column> · row <n>", the group of its column (when ``group_to`` is given), the
    columns in ``keep_column_ids`` repeated, and the value. A blank cell is no unit and
    makes no row; how many there were and where is recorded. The output is a new dataset.

    With ``unit_per_column`` each value column is one unit measured on every row (a time
    course with one column per culture and one row per time): the unit is named by its
    column, the first kept column (the time) must name each row once, and a blank cell is
    a missing reading of that unit, left out and recorded, never filled in (ADR-030).
    """

    source_version_id: str
    value_column_ids: tuple[str, ...]
    groups: tuple[str, ...]  # the group of each value column, in the same order
    keep_column_ids: tuple[str, ...]
    unit_to: str
    group_to: str | None  # None: every value column is the same group, so no group column
    value_to: str
    dataset_name: str
    note: str | None = None
    unit_per_column: bool = False


class SummaryMeasure(StrEnum):
    """One value per unit from its measurements over time (ADR-030)."""

    VALUE_AT = "value_at"  # the value at a chosen time
    MAXIMUM = "maximum"
    TIME_OF_MAXIMUM = "time_of_maximum"  # the earliest time at which the maximum occurs
    AREA = "area"  # area under the curve, trapezoid rule over the range
    SLOPE = "slope"  # least-squares slope over the range


# Measures that use the times as numbers (differences between times).
NUMERIC_TIME_MEASURES = frozenset(
    {SummaryMeasure.TIME_OF_MAXIMUM, SummaryMeasure.AREA, SummaryMeasure.SLOPE}
)


class MissingTimes(StrEnum):
    REQUIRE_ALL = "require_all"  # a unit missing any time in the range has no summary
    USE_PRESENT = "use_present"  # the times with a value are used (the area needs both ends)


@dataclass(frozen=True)
class SummaryMeasures:
    """Each unit's measurements over time become one value (ADR-030). A new dataset.

    One row per unit with its treatment (when given), the summary and the number of times
    used. Two rows of one unit at the same time stop the step: they are never averaged.
    ``start`` and ``end`` limit the range (None: the first or last time measured);
    ``at`` is the time of a value-at measure. Nothing is filled in or extrapolated.
    """

    source_version_id: str
    unit_column_id: str
    time_column_id: str
    value_column_id: str
    group_column_id: str | None
    measure: SummaryMeasure
    missing: MissingTimes
    summary_to: str
    dataset_name: str
    at: float | str | None = None
    start: float | None = None
    end: float | None = None
    note: str | None = None


Operation = (
    EditCells
    | ChangeType
    | DeriveColumn
    | FilterRows
    | ReshapeLonger
    | ReshapeWider
    | SummariseRepeats
    | UnitsFromColumns
    | SummaryMeasures
)
NEW_DATASET_OPERATIONS = (ReshapeLonger, ReshapeWider, UnitsFromColumns, SummaryMeasures)
