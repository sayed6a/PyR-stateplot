"""Data tables typed into the application (M10 slice 2, ADR-029).

A typed table is kept like an imported file: its cells, exactly as typed, are written
once as a UTF-8 CSV file, which becomes the preserved original with a checksum, and the
analytical copy is made from that file by the ordinary import. Nothing typed is changed
on the way: a blank cell is a missing value, a number stays the text that was typed in
the original, and a cell that is not a number in a number column is refused, never
dropped or guessed.

The kind of table (groups, two factors, paired, X–Y, measured variables, blank) says
which columns hold labels and which hold numbers. It is recorded with the dataset, so
that later slices can propose a design from it; this module makes no design itself.
"""

from __future__ import annotations

import csv
import io
import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from pyr_stateplot.domain.dataset import (
    MAX_COLUMN_NAME_LENGTH,
    ColumnSpec,
    DataType,
    ImportOptions,
    SourceFormat,
)
from pyr_stateplot.domain.errors import DatasetError

LAYOUT_VERSION = 1
MAX_TYPED_ROWS = 10_000
MAX_TYPED_COLUMNS = 200
MAX_CELL_LENGTH = 500

# A decimal number with a point: no thousands separators, no NaN or infinity.
_NUMBER = re.compile(r"^[+-]?([0-9]+(\.[0-9]*)?|\.[0-9]+)([eE][+-]?[0-9]+)?$")


class InvalidDataTableError(DatasetError):
    """The typed table cannot be stored; ``problems`` lists every blocking problem."""

    code = "invalid_data_table"

    def __init__(self, problems: Sequence[str]) -> None:
        first = problems[0] if problems else "The table is not valid"
        more = f" (and {len(problems) - 1} more)" if len(problems) > 1 else ""
        super().__init__(
            first + more,
            user_action="Correct the cells or column names shown, then save again.",
            details={"problems": list(problems)},
        )
        self.problems = list(problems)


class TableKind(StrEnum):
    GROUPS = "groups"
    TWO_FACTORS = "two_factors"
    PAIRED = "paired"
    XY = "xy"
    MEASURED_VARIABLES = "measured_variables"
    BLANK = "blank"


class ReplicateKind(StrEnum):
    """What the columns of one replicate set are (ADR-029, slice 3)."""

    UNITS = "units"  # each column is its own unit: a culture, an animal, a plant
    TECHNICAL = "technical"  # the columns are repeated readings of one unit: wells, re-reads


MAX_REPEATS_PER_GROUP = 20


class ColumnKind(StrEnum):
    LABEL = "label"  # text: a unit, a group or a factor level
    VALUE = "value"  # a number measured or counted
    X = "x"  # the number on the X axis: a dose, a time, a concentration
    FREE = "free"  # blank tables: a number column if every filled cell is a number


@dataclass(frozen=True)
class KindInfo:
    title: str
    description: str
    starting_columns: tuple[tuple[str, ColumnKind], ...]
    new_column: str | None  # name stem of an added column; None = the columns are fixed
    added_kind: ColumnKind = ColumnKind.VALUE


KINDS: dict[TableKind, KindInfo] = {
    TableKind.GROUPS: KindInfo(
        "Groups",
        "One column for each group; each row in a column is one independent unit.",
        (
            ("Group A", ColumnKind.VALUE),
            ("Group B", ColumnKind.VALUE),
            ("Group C", ColumnKind.VALUE),
        ),
        "Group",
    ),
    TableKind.TWO_FACTORS: KindInfo(
        "Two factors",
        "One row for each unit: its level of each factor and its value.",
        (
            ("Factor A", ColumnKind.LABEL),
            ("Factor B", ColumnKind.LABEL),
            ("Value", ColumnKind.VALUE),
        ),
        None,
    ),
    TableKind.PAIRED: KindInfo(
        "Paired / before–after",
        "One row for each unit, measured twice: before and after, or left and right.",
        (("Unit", ColumnKind.LABEL), ("Before", ColumnKind.VALUE), ("After", ColumnKind.VALUE)),
        None,
    ),
    TableKind.XY: KindInfo(
        "X–Y and time course",
        "An X column (dose, time, concentration) and one or more Y columns of readings.",
        (("X", ColumnKind.X), ("Y 1", ColumnKind.VALUE), ("Y 2", ColumnKind.VALUE)),
        "Y",
    ),
    TableKind.MEASURED_VARIABLES: KindInfo(
        "Measured variables",
        "One row for each unit and one column for each variable measured on it.",
        (
            ("Unit", ColumnKind.LABEL),
            ("Variable 1", ColumnKind.VALUE),
            ("Variable 2", ColumnKind.VALUE),
        ),
        "Variable",
    ),
    TableKind.BLANK: KindInfo(
        "Blank",
        "Columns of your own; a column is stored as numbers when every filled cell is one.",
        (
            ("Column 1", ColumnKind.FREE),
            ("Column 2", ColumnKind.FREE),
            ("Column 3", ColumnKind.FREE),
        ),
        "Column",
        ColumnKind.FREE,
    ),
}


@dataclass(frozen=True)
class TableColumn:
    name: str
    kind: ColumnKind
    replicate_set: str | None = None  # columns of one set are replicates of one measurement


@dataclass(frozen=True)
class DataTableDraft:
    """The table as typed: column names and kinds, and every cell as text."""

    kind: TableKind
    columns: tuple[TableColumn, ...]
    rows: tuple[tuple[str, ...], ...]
    replicates: ReplicateKind | None = None  # declared when a set has two or more columns

    @classmethod
    def starting(cls, kind: TableKind, rows: int = 0, repeats: int = 1) -> DataTableDraft:
        kind = TableKind(kind)
        info = KINDS[kind]
        columns = tuple(
            TableColumn(name, ck, "Y" if kind is TableKind.XY and ck is ColumnKind.VALUE else None)
            for name, ck in info.starting_columns
        )
        draft = cls(kind, columns, tuple(("",) * len(columns) for _ in range(rows)))
        return with_repeats(draft, repeats) if repeats > 1 else draft

    def replicate_sets(self) -> dict[str, list[str]]:
        """Each set of two or more replicate columns, by set name, with its column names."""
        sets: dict[str, list[str]] = {}
        for column in self.columns:
            if column.replicate_set is not None:
                sets.setdefault(column.replicate_set, []).append(column.name)
        return {name: columns for name, columns in sets.items() if len(columns) >= 2}

    def repeats_per_group(self) -> int:
        """Replicate columns per group of a Groups table (1 when there are none)."""
        if self.kind is not TableKind.GROUPS:
            return 1
        sizes = {len(c) for c in self.replicate_sets().values()}
        return max(sizes, default=1)

    # ----------------------------------------------------------------- checking
    def filled_rows(self) -> tuple[tuple[str, ...], ...]:
        """The rows up to the last one with any filled cell; spare empty rows after it go."""
        last = max((i for i, row in enumerate(self.rows) if any(row)), default=-1)
        return self.rows[: last + 1]

    def problems(self) -> list[str]:
        """Every reason the table cannot be stored, in reading order; empty when it can."""
        problems = self._column_problems()
        if self.replicate_sets() and self.replicates is None:
            problems.append(
                "Say whether the replicate columns are separate units or technical repeats "
                "of one unit"
            )
        rows = self.filled_rows()
        if any(len(row) != len(self.columns) for row in self.rows):
            return [*problems, "Every row must have one cell for each column"]
        if not rows:
            problems.append("The table has no values yet")
        if len(rows) > MAX_TYPED_ROWS:
            problems.append(f"A typed table can have at most {MAX_TYPED_ROWS:,} rows")
            return problems
        for r, row in enumerate(rows, start=1):
            if not any(row):
                problems.append(f"Row {r} is empty: delete it or fill it in")
                continue
            for column, cell in zip(self.columns, row, strict=True):
                problems.extend(_cell_problems(r, column, cell))
            problems.extend(self._label_problems(r, row))
        return problems

    def _column_problems(self) -> list[str]:
        problems: list[str] = []
        info = KINDS[self.kind]
        if not self.columns:
            problems.append("The table has no columns")
        if len(self.columns) > MAX_TYPED_COLUMNS:
            problems.append(f"A typed table can have at most {MAX_TYPED_COLUMNS} columns")
        if info.new_column is None:
            expected = tuple(ck for _, ck in info.starting_columns)
            if tuple(c.kind for c in self.columns) != expected:
                problems.append(f"A {info.title} table has fixed columns")
        else:
            fixed = tuple(ck for _, ck in info.starting_columns if ck != info.added_kind)
            if tuple(c.kind for c in self.columns[: len(fixed)]) != fixed or any(
                c.kind != info.added_kind for c in self.columns[len(fixed) :]
            ):
                problems.append(f"The columns do not fit a {info.title} table")
            if len(self.columns) == len(fixed):
                problems.append(f"Add at least one {info.new_column.lower()} column")
        seen: set[str] = set()
        for position, column in enumerate(self.columns, start=1):
            name = column.name
            if not name.strip():
                problems.append(f"Column {position} has no name")
            elif name != name.strip():
                problems.append(f"Column name {name!r} starts or ends with a space")
            elif len(name) > MAX_COLUMN_NAME_LENGTH or _has_control_chars(name):
                problems.append(
                    f"Column name {name[:40]!r} must be at most {MAX_COLUMN_NAME_LENGTH} "
                    "characters without line breaks or tabs"
                )
            folded = name.strip().casefold()
            if folded and folded in seen:
                problems.append(f"Two columns are named {name.strip()!r}")
            seen.add(folded)
        return problems

    def _label_problems(self, r: int, row: tuple[str, ...]) -> list[str]:
        """A row with values must say which unit, group or level they belong to."""
        has_value = any(
            cell for column, cell in zip(self.columns, row, strict=True)
            if column.kind in (ColumnKind.VALUE, ColumnKind.X)
        )  # fmt: skip
        if not has_value:
            return []
        return [
            f"Row {r} has values but no {column.name!r}"
            for column, cell in zip(self.columns, row, strict=True)
            if column.kind is ColumnKind.LABEL and not cell
        ]

    def validated(self) -> DataTableDraft:
        problems = self.problems()
        if problems:
            raise InvalidDataTableError(problems)
        return DataTableDraft(self.kind, self.columns, self.filled_rows(), self.replicates)

    # -------------------------------------------------------------- storing it
    def storage_types(self) -> tuple[DataType, ...]:
        """The type each column is stored as: text for labels, numbers for values."""
        rows = self.filled_rows()
        types = []
        for position, column in enumerate(self.columns):
            if column.kind is ColumnKind.LABEL:
                types.append(DataType.STRING)
            elif column.kind is ColumnKind.FREE:
                cells = [row[position] for row in rows if row[position]]
                numeric = bool(cells) and all(_NUMBER.match(c) for c in cells)
                types.append(DataType.FLOAT64 if numeric else DataType.STRING)
            else:
                types.append(DataType.FLOAT64)
        return tuple(types)

    def to_csv_bytes(self) -> bytes:
        """The preserved original: the header and every filled row, cells as typed.

        UTF-8 without a byte-order mark, comma-separated, quotes only where needed and
        ``\\n`` line ends, so the same table always gives the same bytes and checksum.
        """
        table = self.validated()
        out = io.StringIO()
        writer = csv.writer(out, lineterminator="\n", quoting=csv.QUOTE_MINIMAL)
        writer.writerow([c.name for c in table.columns])
        writer.writerows(table.rows)
        return out.getvalue().encode("utf-8")

    def import_options(self) -> ImportOptions:
        """Read the original back exactly: a blank cell is missing, nothing else is."""
        return ImportOptions(
            source_format=SourceFormat.DELIMITED,
            has_header=True,
            delimiter=",",
            encoding="utf-8",
            decimal_separator=".",
            quote_char='"',
            missing_tokens=(),
            trim_whitespace=False,
        )

    def column_specs(self) -> tuple[ColumnSpec, ...]:
        """Names and types only; roles are left for the design, which the user confirms."""
        return tuple(
            ColumnSpec(position, column.name, data_type)
            for position, (column, data_type) in enumerate(
                zip(self.columns, self.storage_types(), strict=True)
            )
        )

    def layout(self) -> dict[str, Any]:
        """What the table is, recorded with the dataset for later slices."""
        table = self.validated()
        sets = table.replicate_sets()
        return {
            "layout_version": LAYOUT_VERSION,
            "kind": table.kind.value,
            "columns": [
                {"name": c.name, "kind": c.kind.value}
                | ({"replicate_set": c.replicate_set} if c.replicate_set in sets else {})
                for c in table.columns
            ],
            "rows": len(table.rows),
            "replicate_sets": sets,
            "replicates": None if not sets or table.replicates is None else table.replicates.value,
        }


def _has_control_chars(text: str) -> bool:
    return any(unicodedata.category(ch) == "Cc" for ch in text)


def _cell_problems(r: int, column: TableColumn, cell: str) -> list[str]:
    if len(cell) > MAX_CELL_LENGTH:
        return [f"Row {r}, {column.name!r}: at most {MAX_CELL_LENGTH} characters in a cell"]
    if _has_control_chars(cell):
        return [f"Row {r}, {column.name!r}: line breaks and tabs cannot be stored in a cell"]
    if cell and cell != cell.strip():
        return [f"Row {r}, {column.name!r}: {cell!r} starts or ends with a space"]
    if column.kind in (ColumnKind.VALUE, ColumnKind.X) and cell and not _NUMBER.match(cell):
        return [
            f"Row {r}, {column.name!r}: {cell!r} is not a number "
            "(use a point for decimals; leave the cell empty for a missing value)"
        ]
    return []


def add_column(draft: DataTableDraft, name: str | None = None) -> DataTableDraft:
    """A new column of the kind the table adds, with a free name such as "Group D"."""
    info = KINDS[draft.kind]
    if info.new_column is None:
        raise InvalidDataTableError([f"A {info.title} table has fixed columns"])
    repeats = draft.repeats_per_group()
    if name is None:
        taken = {c.name.casefold() for c in draft.columns} | {
            (c.replicate_set or "").casefold() for c in draft.columns
        }
        letters = draft.kind is TableKind.GROUPS
        n = 1
        while True:
            suffix = _letters(n) if letters else str(n)
            name = f"{info.new_column} {suffix}"
            if name.casefold() not in taken:
                break
            n += 1
    if repeats > 1:
        added = tuple(
            TableColumn(f"{name} {i}", info.added_kind, name) for i in range(1, repeats + 1)
        )
    else:
        added = (TableColumn(name, info.added_kind, "Y" if draft.kind is TableKind.XY else None),)
    columns = (*draft.columns, *added)
    rows = tuple((*row, *("",) * len(added)) for row in draft.rows)
    return DataTableDraft(draft.kind, columns, rows, draft.replicates)


def group_names(draft: DataTableDraft) -> list[str]:
    """The groups of a Groups table, in order: a set's name, or a single column's."""
    names: list[str] = []
    for column in draft.columns:
        name = column.replicate_set or column.name
        if name not in names:
            names.append(name)
    return names


def with_repeats(draft: DataTableDraft, repeats: int) -> DataTableDraft:
    """A Groups table with ``repeats`` replicate columns per group; typed cells are kept.

    Column ``i`` of a group keeps its cells; cells of columns that no longer exist go,
    so the dialog asks first when any of them is filled.
    """
    if draft.kind is not TableKind.GROUPS:
        raise InvalidDataTableError(["Only a Groups table has replicates per group"])
    if not 1 <= repeats <= MAX_REPEATS_PER_GROUP:
        raise InvalidDataTableError(
            [f"A group can have 1 to {MAX_REPEATS_PER_GROUP} replicate columns"]
        )
    old: dict[tuple[str, int], int] = {}
    counters: dict[str, int] = {}
    for position, column in enumerate(draft.columns):
        group = column.replicate_set or column.name
        counters[group] = counters.get(group, 0) + 1
        old[(group, counters[group])] = position
    columns: list[TableColumn] = []
    sources: list[int | None] = []
    for group in group_names(draft):
        for i in range(1, repeats + 1):
            if repeats == 1:
                columns.append(TableColumn(group, ColumnKind.VALUE))
            else:
                columns.append(TableColumn(f"{group} {i}", ColumnKind.VALUE, group))
            sources.append(old.get((group, i)))
    rows = tuple(
        tuple("" if source is None else row[source] for source in sources) for row in draft.rows
    )
    return DataTableDraft(draft.kind, tuple(columns), rows, draft.replicates)


def lost_cells(draft: DataTableDraft, repeats: int) -> int:
    """How many filled cells :func:`with_repeats` would drop."""
    kept = with_repeats(draft, repeats)
    return sum(1 for row in draft.rows for cell in row if cell) - sum(
        1 for row in kept.rows for cell in row if cell
    )


def rename_group(draft: DataTableDraft, position: int, name: str) -> DataTableDraft:
    """Rename one column, or the whole group of replicate columns it belongs to."""
    target = draft.columns[position]
    if target.replicate_set is None or draft.kind is not TableKind.GROUPS:
        columns = list(draft.columns)
        columns[position] = TableColumn(name, target.kind, target.replicate_set)
        return DataTableDraft(draft.kind, tuple(columns), draft.rows, draft.replicates)
    columns = []
    counter = 0
    for column in draft.columns:
        if column.replicate_set == target.replicate_set:
            counter += 1
            columns.append(TableColumn(f"{name} {counter}", column.kind, name))
        else:
            columns.append(column)
    return DataTableDraft(draft.kind, tuple(columns), draft.rows, draft.replicates)


def _letters(n: int) -> str:
    text = ""
    while n:
        n, rest = divmod(n - 1, 26)
        text = chr(ord("A") + rest) + text
    return text
