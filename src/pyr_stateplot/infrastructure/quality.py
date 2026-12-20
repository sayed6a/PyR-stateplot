"""Data-quality checks on a stored dataset version (PRD v1.0 section 8.6, ADR-018).

:func:`check_quality` reads nothing but the given table and the version's declared
metadata, and changes nothing. Each finding lists the affected rows (0-based) so the grid
can select them.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict

import pyarrow as pa
import pyarrow.compute as pc

from pyr_stateplot.domain.dataset import (
    CATEGORICAL_LEVELS,
    IDENTIFIER_ROLES,
    NUMERIC_TYPES,
    ColumnInfo,
    ColumnRole,
    DatasetVersionInfo,
    DataType,
    MeasurementLevel,
)
from pyr_stateplot.domain.operations import value_text
from pyr_stateplot.domain.quality import (
    MAX_LISTED_ROWS,
    Concern,
    QualityCheck,
    QualityIssue,
    QualityReport,
)

NUMBER = r"^\s*[+-]?([0-9]+([.,][0-9]*)?|[.,][0-9]+)([eE][+-]?[0-9]+)?\s*$"
MEASUREMENT_ROLES = frozenset({ColumnRole.OUTCOME, ColumnRole.COVARIATE, ColumnRole.PREDICTOR})
CATEGORY_ROLES = frozenset({ColumnRole.GROUP, ColumnRole.FACTOR, ColumnRole.BATCH})
SHOWN = 5


def _rows(mask: pa.Array) -> list[int]:
    return pc.indices_nonzero(pc.fill_null(mask, False)).to_pylist()


def _issue(
    check: QualityCheck,
    concern: Concern,
    message: str,
    columns: tuple[str, ...],
    rows: list[int],
    action: str | None = None,
) -> QualityIssue:
    return QualityIssue(
        check, concern, message, columns, tuple(rows[:MAX_LISTED_ROWS]), len(rows), action
    )


def _where(rows: list[int]) -> str:
    shown = ", ".join(str(r + 1) for r in rows[:SHOWN])
    more = f" and {len(rows) - SHOWN:,} more" if len(rows) > SHOWN else ""
    return f"row{'s' if len(rows) > 1 else ''} {shown}{more}"


def check_quality(version: DatasetVersionInfo, table: pa.Table) -> QualityReport:
    values = {c.name: table.column(c.position).combine_chunks() for c in version.columns}
    issues: list[QualityIssue] = []
    issues += _missing(version, values)
    issues += _duplicate_rows(table)
    issues += _identifiers(version, values)
    issues += _unit_groups(version, values)
    for column in version.columns:
        array = values[column.name]
        issues += _variants(column, array)
        issues += _text_numbers(column, array)
        issues += _levels(column, array)
        issues += _limits(column, array)
        issues += _constant(column, array, table.num_rows)
    issues += _metadata(version)
    order = {Concern.PROBLEM: 0, Concern.WARNING: 1, Concern.NOTE: 2}
    issues.sort(key=lambda i: (order[i.concern], list(QualityCheck).index(i.check)))
    return QualityReport(version.dataset_version_id, table.num_rows, tuple(issues))


def _missing(version: DatasetVersionInfo, values: dict[str, pa.Array]) -> list[QualityIssue]:
    found = []
    for column in version.columns:
        array = values[column.name]
        if not array.null_count:
            continue
        rows = _rows(pc.is_null(array))
        key = column.role in IDENTIFIER_ROLES | {ColumnRole.GROUP, ColumnRole.OUTCOME}
        found.append(
            _issue(
                QualityCheck.MISSING_VALUES,
                Concern.WARNING if key else Concern.NOTE,
                f"{column.name!r} has {len(rows):,} missing value(s): {_where(rows)}",
                (column.name,),
                rows,
                "Check whether each is truly missing. Values are never filled in for you."
                if key
                else None,
            )
        )
    return found


def _duplicate_rows(table: pa.Table) -> list[QualityIssue]:
    if table.num_rows < 2 or table.num_columns == 0:
        return []
    first: dict[tuple[object, ...], int] = {}
    repeats: list[int] = []
    pairs: list[str] = []
    lists = [column.to_pylist() for column in table.columns]
    for row, key in enumerate(zip(*lists, strict=True)):
        earlier = first.setdefault(key, row)
        if earlier != row:
            repeats.append(row)
            if len(pairs) < SHOWN:
                pairs.append(f"{row + 1} repeats {earlier + 1}")
    if not repeats:
        return []
    return [
        _issue(
            QualityCheck.DUPLICATE_ROWS,
            Concern.WARNING,
            f"{len(repeats):,} row(s) repeat an earlier row exactly (row {', '.join(pairs)})",
            tuple(table.column_names),
            repeats,
            "Check whether each repeat is a real second measurement or a copy. To remove "
            "copies, filter them out with a reason.",
        )
    ]


def _identifiers(version: DatasetVersionInfo, values: dict[str, pa.Array]) -> list[QualityIssue]:
    found = []
    for column in version.columns:
        if column.role not in IDENTIFIER_ROLES:
            continue
        counts = Counter(v for v in values[column.name].to_pylist() if v is not None)
        repeated = {v for v, n in counts.items() if n > 1}
        if not repeated:
            continue
        rows = [r for r, v in enumerate(values[column.name].to_pylist()) if v in repeated]
        shown = ", ".join(repr(v) for v in sorted(repeated, key=str)[:SHOWN])
        if column.role is ColumnRole.IDENTIFIER:
            concern, action = Concern.WARNING, "A row identifier should be unique."
        else:
            concern = Concern.NOTE
            action = (
                "Expected when units are measured more than once; then the rows are not "
                "independent and the design must say so (pseudoreplication)."
            )
        found.append(
            _issue(
                QualityCheck.DUPLICATE_IDENTIFIERS,
                concern,
                f"{len(repeated):,} value(s) of {column.name!r} appear on more than one row "
                f"({shown})",
                (column.name,),
                rows,
                action,
            )
        )
    return found


def _unit_groups(version: DatasetVersionInfo, values: dict[str, pa.Array]) -> list[QualityIssue]:
    units = [c for c in version.columns if c.role is ColumnRole.EXPERIMENTAL_UNIT_ID]
    groups = [c for c in version.columns if c.role is ColumnRole.GROUP]
    found = []
    for unit in units:
        unit_values = values[unit.name].to_pylist()
        for group in groups:
            seen: dict[object, set[object]] = defaultdict(set)
            for u, g in zip(unit_values, values[group.name].to_pylist(), strict=True):
                if u is not None and g is not None:
                    seen[u].add(g)
            conflicting = {u for u, gs in seen.items() if len(gs) > 1}
            if not conflicting:
                continue
            rows = [r for r, u in enumerate(unit_values) if u in conflicting]
            example = sorted(conflicting, key=str)[0]
            found.append(
                _issue(
                    QualityCheck.UNIT_GROUP_CONFLICT,
                    Concern.WARNING,
                    f"{len(conflicting):,} unit(s) of {unit.name!r} are in more than one "
                    f"{group.name!r} (for example {example!r}: "
                    f"{', '.join(sorted(map(str, seen[example])))})",
                    (unit.name, group.name),
                    rows,
                    "A unit belongs to one group in an independent-groups design. Correct the "
                    "cells, or use a design in which units receive several treatments.",
                )
            )
    return found


def _normal(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip()).casefold()


def _variants(column: ColumnInfo, array: pa.Array) -> list[QualityIssue]:
    if column.data_type is not DataType.STRING:
        return []
    categorical = (
        column.measurement_level in CATEGORICAL_LEVELS
        or column.role in CATEGORY_ROLES | IDENTIFIER_ROLES
    )
    if not categorical:
        return []
    counts = Counter(v for v in array.to_pylist() if v is not None)
    spellings: dict[str, list[str]] = defaultdict(list)
    for value in counts:
        spellings[_normal(value)].append(value)
    clashes = [sorted(group, key=lambda v: (-counts[v], v)) for group in spellings.values()]
    clashes = [group for group in clashes if len(group) > 1]
    if not clashes:
        return []
    rare = {v for group in clashes for v in group[1:]}
    rows = [r for r, v in enumerate(array.to_pylist()) if v in rare]
    shown = "; ".join(" / ".join(repr(v) for v in group) for group in clashes[:SHOWN])
    return [
        _issue(
            QualityCheck.CATEGORY_VARIANTS,
            Concern.WARNING,
            f"{column.name!r} has values that differ only in capitals or spaces: {shown}",
            (column.name,),
            rows,
            "They count as different categories. If they are the same, edit the cells.",
        )
    ]


def _text_numbers(column: ColumnInfo, array: pa.Array) -> list[QualityIssue]:
    if column.data_type is not DataType.STRING or column.role in IDENTIFIER_ROLES:
        return []
    present = pc.is_valid(array)
    total = int(pc.sum(present).as_py() or 0)
    numeric = pc.fill_null(pc.match_substring_regex(array, NUMBER), False)
    numbers = int(pc.sum(numeric).as_py() or 0)
    if total < 3 or numbers == total or numbers < 0.8 * total:
        return []
    rows = _rows(pc.and_(present, pc.invert(numeric)))
    examples = ", ".join(f"{array[r].as_py()!r} (row {r + 1})" for r in rows[:SHOWN])
    return [
        _issue(
            QualityCheck.TEXT_IN_NUMBER_COLUMN,
            Concern.WARNING,
            f"{column.name!r} is stored as text; {numbers:,} of {total:,} values are numbers "
            f"but {len(rows):,} are not: {examples}",
            (column.name,),
            rows,
            "If these mean 'below a limit' or 'missing', record that explicitly; then change "
            "the column to a number type. Nothing is converted for you.",
        )
    ]


def _levels(column: ColumnInfo, array: pa.Array) -> list[QualityIssue]:
    if column.levels is None:
        return []
    text = array if column.data_type is DataType.STRING else pc.cast(array, pa.string())
    outside = pc.and_(
        pc.is_valid(text), pc.invert(pc.is_in(text, value_set=pa.array(list(column.levels))))
    )
    rows = _rows(outside)
    if not rows:
        return []
    return [
        _issue(
            QualityCheck.OUTSIDE_LEVELS,
            Concern.PROBLEM,
            f"{column.name!r} holds {len(rows):,} value(s) outside its levels: {_where(rows)}",
            (column.name,),
            rows,
            "Add the levels or correct the cells.",
        )
    ]


def _limits(column: ColumnInfo, array: pa.Array) -> list[QualityIssue]:
    limits = column.limits
    if limits is None or column.data_type not in NUMERIC_TYPES:
        return []
    found = []
    unit = f" {column.unit}" if column.unit else ""
    if limits.detection is not None:
        rows = _rows(pc.less(array, limits.detection))
        if rows:
            found.append(
                _issue(
                    QualityCheck.BELOW_DETECTION_LIMIT,
                    Concern.NOTE,
                    f"{len(rows):,} value(s) of {column.name!r} are below the detection limit "
                    f"({limits.detection:g}{unit}): {_where(rows)}",
                    (column.name,),
                    rows,
                    "They are stored as measured, not censored. Decide how the analysis should "
                    "treat them.",
                )
            )
    lower = limits.lower_quantification
    upper = limits.upper_quantification
    mask = None
    if lower is not None:
        below = pc.less(array, lower)
        if limits.detection is not None:
            below = pc.and_(below, pc.greater_equal(array, limits.detection))
        mask = below
    if upper is not None:
        above = pc.greater(array, upper)
        mask = above if mask is None else pc.or_(mask, above)
    if mask is not None:
        rows = _rows(mask)
        if rows:
            span = (
                f"{'' if lower is None else f'{lower:g}'}–{'' if upper is None else f'{upper:g}'}"
            )
            found.append(
                _issue(
                    QualityCheck.OUTSIDE_QUANTIFICATION_RANGE,
                    Concern.NOTE,
                    f"{len(rows):,} value(s) of {column.name!r} are outside the quantification "
                    f"range ({span}{unit}): {_where(rows)}",
                    (column.name,),
                    rows,
                    "They are stored as measured; their precision may not be validated.",
                )
            )
    return found


def _constant(column: ColumnInfo, array: pa.Array, row_count: int) -> list[QualityIssue]:
    present = len(array) - array.null_count
    if row_count < 2 or present < 2 or column.role in IDENTIFIER_ROLES:
        return []
    if len(pc.unique(pc.drop_null(array))) != 1:
        return []
    value = value_text(pc.drop_null(array)[0].as_py())
    return [
        QualityIssue(
            QualityCheck.CONSTANT_COLUMN,
            Concern.NOTE,
            f"{column.name!r} holds the same value ({value!r}) in every row that has one",
            (column.name,),
        )
    ]


def _metadata(version: DatasetVersionInfo) -> list[QualityIssue]:
    found = []
    for column in version.columns:
        if (
            column.data_type in NUMERIC_TYPES
            and column.role in MEASUREMENT_ROLES
            and column.measurement_level not in (MeasurementLevel.NOMINAL, MeasurementLevel.ORDINAL)
            and not column.unit
        ):
            found.append(
                QualityIssue(
                    QualityCheck.MEASUREMENT_WITHOUT_UNIT,
                    Concern.NOTE,
                    f"{column.name!r} is a {column.role} measurement without a unit",
                    (column.name,),
                    user_action="Add the unit in the column details (use '1' for unitless "
                    "ratios) so it is reported with results.",
                )
            )
    if version.columns and not any(
        c.role is ColumnRole.EXPERIMENTAL_UNIT_ID for c in version.columns
    ):
        found.append(
            QualityIssue(
                QualityCheck.NO_UNIT_IDENTIFIER,
                Concern.NOTE,
                "No column is marked as the experimental-unit identifier, so rows cannot be "
                "checked for independence",
                user_action="Mark the column that identifies each independent unit in the "
                "column details.",
            )
        )
    return found
