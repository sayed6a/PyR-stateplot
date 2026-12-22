"""Run an edit or transformation on its input table (ADR-018).

:func:`run` is the only code that computes a derived version, both when it is made and
when its record is run again to check it reproduces. It is deterministic: the same
operation on the same input gives the same table and results. Nothing is dropped,
imputed or rounded silently; a value that cannot be computed exactly refuses the whole
operation with its rows listed.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import pyarrow as pa
import pyarrow.compute as pc

from pyr_stateplot.domain.dataset import (
    ColumnInfo,
    ColumnSpec,
    DatasetVersionInfo,
    DataType,
    ImportOptions,
    SourceFormat,
)
from pyr_stateplot.domain.errors import TransformationError
from pyr_stateplot.domain.operation_plans import OperationPlan, plan
from pyr_stateplot.domain.operations import (
    EXACT_FLOAT_INTEGER,
    ChangeType,
    ConditionOp,
    DeriveColumn,
    DeriveOperation,
    EditCells,
    FilterRows,
    Operation,
    ReshapeLonger,
    ReshapeWider,
    RowCondition,
    SummariseRepeats,
    SummaryMeasures,
    UnitsFromColumns,
    encode_value,
    value_text,
)
from pyr_stateplot.infrastructure.importers.conversion import convert_column, prepare
from pyr_stateplot.infrastructure.transform.measures import measures
from pyr_stateplot.infrastructure.transform.repeats import summarise
from pyr_stateplot.infrastructure.transform.reshape import longer, wider
from pyr_stateplot.infrastructure.transform.units import units

ARROW_TYPES = {
    DataType.STRING: pa.string(),
    DataType.INT64: pa.int64(),
    DataType.FLOAT64: pa.float64(),
    DataType.BOOLEAN: pa.bool_(),
    DataType.DATE: pa.date32(),
    DataType.DATETIME: pa.timestamp("us"),
}
LISTED_ROWS = 10_000  # removed rows listed in a filter record; the conditions define them all
SHOWN = 5


@dataclass(frozen=True)
class EngineResult:
    table: pa.Table
    columns: tuple[ColumnSpec, ...]
    origins: tuple[str | None, ...]
    results: dict[str, Any]  # what the run found, stored in the record and checked on reproduction
    plan: OperationPlan


def _rows(mask: pa.Array) -> list[int]:
    return pc.indices_nonzero(pc.fill_null(mask, False)).to_pylist()


def rows_text(rows: list[int], values: list[object] | None = None) -> str:
    shown = []
    for i, row in enumerate(rows[:SHOWN]):
        prefix = "" if values is None else f"{value_text(values[i])!r} "
        shown.append(f"{prefix}(row {row + 1})")
    more = f" and {len(rows) - SHOWN:,} more" if len(rows) > SHOWN else ""
    return ", ".join(shown) + more


def _refuse_rows(message: str, column: str, mask: pa.Array, values: pa.Array, action: str) -> None:
    rows = _rows(mask)
    shown = values.take(pa.array(rows[:SHOWN], pa.int64())).to_pylist()
    problem = f"{column}: {len(rows):,} value(s): {rows_text(rows, shown)}"
    raise TransformationError(
        message, [problem], user_action=action, details={"rows": [r + 1 for r in rows[:100]]}
    )


def run(operation: Operation, version: DatasetVersionInfo, table: pa.Table) -> EngineResult:
    """Apply ``operation`` to ``table``, the stored values of ``version``."""
    checked = plan(operation, version)
    if table.num_rows != version.row_count or table.column_names != [
        c.name for c in version.columns
    ]:
        raise TransformationError("The input table does not match its dataset version")
    columns, origins = checked.columns, checked.origins
    if isinstance(operation, EditCells):
        output, results = _edit(operation, version, table)
    elif isinstance(operation, ChangeType):
        output, results = _change_type(operation, version, table, checked)
    elif isinstance(operation, DeriveColumn):
        output, results = _derive(operation, version, table, checked)
    elif isinstance(operation, FilterRows):
        output, results = _filter(operation, version, table)
    elif isinstance(operation, ReshapeLonger):
        output, results = longer(operation, version, table, checked)
    elif isinstance(operation, SummariseRepeats):
        output, results = summarise(operation, version, table, checked)
    elif isinstance(operation, UnitsFromColumns):
        output, results = units(operation, version, table, checked)
    elif isinstance(operation, SummaryMeasures):
        output, results = measures(operation, version, table, checked)
    else:
        assert isinstance(operation, ReshapeWider)
        output, results, columns, origins = wider(operation, version, table)
    names = [spec.name for spec in columns]
    output = pa.table(
        [output.column(i).combine_chunks() for i in range(output.num_columns)], names=names
    )
    for spec, field in zip(columns, output.schema, strict=True):
        if field.type != ARROW_TYPES[spec.data_type]:
            raise TransformationError(f"Internal error: {spec.name!r} has the wrong type")
    return EngineResult(output, columns, origins, results, checked)


def _column(version: DatasetVersionInfo, column_id: str) -> ColumnInfo:
    return next(c for c in version.columns if c.column_id == column_id)


# ------------------------------------------------------------------------- edits
def _edit(
    operation: EditCells, version: DatasetVersionInfo, table: pa.Table
) -> tuple[pa.Table, dict[str, Any]]:
    by_column: dict[str, list[tuple[int, object]]] = {}
    for edit in operation.edits:
        by_column.setdefault(edit.column_id, []).append((edit.row, edit.value))
    arrays = list(table.columns)
    before: dict[tuple[int, str], object] = {}
    changed = 0
    for column_id, edits in by_column.items():
        column = _column(version, column_id)
        edits.sort(key=lambda item: item[0])
        current = table.column(column.position).combine_chunks()
        rows = pa.array([row for row, _ in edits], pa.int64())
        old = current.take(rows).to_pylist()
        for (row, value), previous in zip(edits, old, strict=True):
            before[(row, column_id)] = previous
            changed += value != previous or (value is None) != (previous is None)
        mask = pc.is_in(pa.array(range(len(current)), pa.int64()), value_set=rows)
        replacements = pa.array([value for _, value in edits], ARROW_TYPES[column.data_type])
        arrays[column.position] = pc.replace_with_mask(current, mask, replacements)
    if not changed:
        raise TransformationError(
            "Every edited cell already holds that value, so no new version was made",
            ["no value changed"],
        )
    results = {
        "changed_cells": changed,
        "before": [encode_value(before[(e.row, e.column_id)]) for e in operation.edits],
    }
    return pa.table(arrays, names=table.column_names), results


# ------------------------------------------------------------------- type change
def _change_type(
    operation: ChangeType, version: DatasetVersionInfo, table: pa.Table, checked: OperationPlan
) -> tuple[pa.Table, dict[str, Any]]:
    column = _column(version, operation.column_id)
    spec = checked.columns[column.position]
    values = table.column(column.position).combine_chunks()
    target = spec.data_type
    source = column.data_type
    action = "Correct these values first (edit the cells), or keep the column as it is."
    if target is DataType.STRING:
        converted = pa.array([None if v is None else value_text(v) for v in values.to_pylist()])
    elif source is DataType.STRING:
        prepared = prepare(pc.fill_null(values, ""), ImportOptions(SourceFormat.DELIMITED))
        converted, issue = convert_column(prepared, spec, ".")
        if issue is not None:
            raise TransformationError(
                f"{column.name!r} cannot be stored as {target}",
                [issue.message],
                user_action=issue.user_action or action,
            )
    elif (source, target) == (DataType.INT64, DataType.FLOAT64):
        inexact = pc.greater(pc.abs(values), EXACT_FLOAT_INTEGER)
        if pc.any(pc.fill_null(inexact, False)).as_py():
            _refuse_rows(
                f"Some whole numbers in {column.name!r} are too large to be exact decimals",
                column.name,
                inexact,
                values,
                action,
            )
        converted = pc.cast(values, pa.float64())
    elif (source, target) == (DataType.FLOAT64, DataType.INT64):
        fractional = pc.not_equal(pc.floor(values), values)
        limit = float(2**63)  # int64 holds -2**63 .. 2**63 - 1
        out_of_range = pc.or_(pc.less(values, -limit), pc.greater_equal(values, limit))
        bad = pc.or_(fractional, out_of_range)
        if pc.any(pc.fill_null(bad, False)).as_py():
            _refuse_rows(
                f"Some values in {column.name!r} are not whole numbers; nothing is rounded",
                column.name,
                bad,
                values,
                action,
            )
        converted = pc.cast(values, pa.int64())
    elif (source, target) == (DataType.DATE, DataType.DATETIME):
        converted = pc.cast(values, pa.timestamp("us"))
    else:
        midnight = pc.cast(pc.cast(values, pa.date32()), pa.timestamp("us"))
        timed = pc.not_equal(midnight, values)
        if pc.any(pc.fill_null(timed, False)).as_py():
            _refuse_rows(
                f"Some values in {column.name!r} have a time of day, which would be lost",
                column.name,
                timed,
                values,
                action,
            )
        converted = pc.cast(values, pa.date32())
    if spec.levels is not None:
        text = converted if target is DataType.STRING else pc.cast(converted, pa.string())
        outside = pc.and_(
            pc.is_valid(text), pc.invert(pc.is_in(text, value_set=pa.array(list(spec.levels))))
        )
        if pc.any(outside).as_py():
            _refuse_rows(
                f"Some values in {column.name!r} are not among the levels given",
                column.name,
                outside,
                values,
                "Add the missing levels; values are never changed to fit them.",
            )
    arrays = list(table.columns)
    arrays[column.position] = converted
    results = {"converted_values": len(values) - values.null_count, "from_type": str(source)}
    return pa.table(arrays, names=table.column_names), results


# ---------------------------------------------------------------- derived column
def _as_float(values: pa.Array, name: str) -> pa.Array:
    if values.type == pa.int64():
        inexact = pc.greater(pc.abs(values), EXACT_FLOAT_INTEGER)
        if pc.any(pc.fill_null(inexact, False)).as_py():
            _refuse_rows(
                f"Some whole numbers in {name!r} are too large to calculate with exactly",
                name,
                inexact,
                values,
                "Use another column.",
            )
        return pc.cast(values, pa.float64())
    return values


def _derive(
    operation: DeriveColumn, version: DatasetVersionInfo, table: pa.Table, checked: OperationPlan
) -> tuple[pa.Table, dict[str, Any]]:
    first = _column(version, operation.column_id)
    x = _as_float(table.column(first.position).combine_chunks(), first.name)
    kind = DeriveOperation(operation.operation)
    results: dict[str, Any] = {}
    if kind in (
        DeriveOperation.ADD,
        DeriveOperation.SUBTRACT,
        DeriveOperation.MULTIPLY,
        DeriveOperation.DIVIDE,
    ):
        if operation.other_column_id is not None:
            second = _column(version, operation.other_column_id)
            y: pa.Array | pa.Scalar = _as_float(
                table.column(second.position).combine_chunks(), second.name
            )
            if kind is DeriveOperation.DIVIDE:
                zero = pc.equal(y, 0.0)
                if pc.any(pc.fill_null(zero, False)).as_py():
                    _refuse_rows(
                        "Dividing by zero is not defined; no value is made up",
                        second.name,
                        zero,
                        y,  # type: ignore[arg-type]
                        "Filter out these rows first, or correct the values.",
                    )
        else:
            y = pa.scalar(float(operation.constant or 0.0), pa.float64())
        function = {
            DeriveOperation.ADD: pc.add,
            DeriveOperation.SUBTRACT: pc.subtract,
            DeriveOperation.MULTIPLY: pc.multiply,
            DeriveOperation.DIVIDE: pc.divide,
        }[kind]
        result = function(x, y)
    elif kind is DeriveOperation.STANDARDISE:
        present = [v for v in x.to_pylist() if v is not None]
        if len(present) < 2:
            raise TransformationError(
                f"Standardising {first.name!r} needs at least two values",
                [f"{len(present)} value(s) present"],
            )
        n = len(present)
        mean = math.fsum(present) / n
        sd = math.sqrt(math.fsum((v - mean) ** 2 for v in present) / (n - 1))
        if sd == 0 or not math.isfinite(sd):
            raise TransformationError(
                f"Every value of {first.name!r} is the same, so it cannot be standardised",
                ["standard deviation 0"],
            )
        result = pc.divide(pc.subtract(x, mean), sd)
        results.update(n=n, mean=mean, standard_deviation=sd, sd_divisor="n - 1")
    else:
        positive = pc.greater(x, 0.0)
        not_positive = pc.and_(pc.is_valid(x), pc.invert(pc.fill_null(positive, False)))
        if pc.any(not_positive).as_py():
            _refuse_rows(
                "The logarithm is defined only for values above zero; no value is made up",
                first.name,
                not_positive,
                x,
                "Filter out these rows first, or choose another calculation.",
            )
        function = {
            DeriveOperation.LOG: pc.ln,
            DeriveOperation.LOG10: pc.log10,
            DeriveOperation.LOG2: pc.log2,
        }[kind]
        result = function(x)
    infinite = pc.invert(pc.fill_null(pc.is_finite(result), True))
    if pc.any(infinite).as_py():
        _refuse_rows(
            "Some results are too large to store",
            operation.name,
            infinite,
            x,
            "Check the input values.",
        )
    results["missing_results"] = result.null_count
    names = [*table.column_names, checked.columns[-1].name]
    return pa.table([*table.columns, result], names=names), results


# ---------------------------------------------------------------------- filter
def condition_mask(condition: RowCondition, column: ColumnInfo, values: pa.Array) -> pa.Array:
    """Rows that meet one condition; a missing value meets only the missing tests."""
    op = ConditionOp(condition.op)
    if op is ConditionOp.IS_MISSING:
        return pc.is_null(values)
    if op is ConditionOp.NOT_MISSING:
        return pc.is_valid(values)
    target: Any = condition.value
    if column.levels is not None and op not in (ConditionOp.EQUAL, ConditionOp.NOT_EQUAL):
        text = values if column.data_type is DataType.STRING else pc.cast(values, pa.string())
        values = pc.index_in(text, value_set=pa.array(list(column.levels)))
        target = column.levels.index(str(condition.value))
    else:
        target = pa.scalar(condition.value, ARROW_TYPES[column.data_type])
    function = {
        ConditionOp.EQUAL: pc.equal,
        ConditionOp.NOT_EQUAL: pc.not_equal,
        ConditionOp.LESS: pc.less,
        ConditionOp.LESS_EQUAL: pc.less_equal,
        ConditionOp.GREATER: pc.greater,
        ConditionOp.GREATER_EQUAL: pc.greater_equal,
    }[op]
    return pc.fill_null(function(values, target), False)


def matching_rows(
    conditions: tuple[RowCondition, ...], version: DatasetVersionInfo, table: pa.Table
) -> pa.Array:
    mask = pa.array([True] * table.num_rows, pa.bool_())
    for condition in conditions:
        column = _column(version, condition.column_id)
        values = table.column(column.position).combine_chunks()
        mask = pc.and_(mask, condition_mask(condition, column, values))
    return mask


def _filter(
    operation: FilterRows, version: DatasetVersionInfo, table: pa.Table
) -> tuple[pa.Table, dict[str, Any]]:
    mask = matching_rows(operation.conditions, version, table)
    keep = mask if operation.keep else pc.invert(mask)
    kept = int(pc.sum(keep).as_py() or 0)
    removed_rows = _rows(pc.invert(keep))
    if not removed_rows:
        raise TransformationError(
            "No row would be removed, so no new version was made", ["every row is kept"]
        )
    if kept == 0:
        raise TransformationError(
            "Every row would be removed",
            ["no row is left"],
            user_action="Check the conditions and whether matching rows are kept or removed.",
        )
    results = {
        "kept_rows": kept,
        "removed_rows": len(removed_rows),
        "removed_row_numbers": [r + 1 for r in removed_rows[:LISTED_ROWS]],
        "removed_rows_listed_in_full": len(removed_rows) <= LISTED_ROWS,
    }
    return table.filter(keep), results
