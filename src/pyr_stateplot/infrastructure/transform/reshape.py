"""Wide-to-long and long-to-wide reshapes (PRD v1.0 section 8.3, ADR-018).

Both keep every value: a missing value stays a missing row (longer) or cell (wider). A
long-to-wide reshape never combines rows: a repeated identifier-and-name pair is
refused with its rows listed. Output order is fixed: longer goes row by row through the
value columns in the order chosen; wider keeps the first appearance of each identifier,
and orders new columns by the names column's levels if it has them, else by first
appearance.
"""

from __future__ import annotations

from typing import Any

import pyarrow as pa

from pyr_stateplot.domain.dataset import ColumnSpec, DatasetVersionInfo
from pyr_stateplot.domain.errors import TransformationError
from pyr_stateplot.domain.operation_plans import OperationPlan, wider_columns
from pyr_stateplot.domain.operations import (
    MAX_WIDER_COLUMNS,
    ReshapeLonger,
    ReshapeWider,
    value_text,
)

SHOWN = 5


def _left_out(version: DatasetVersionInfo, used: set[str]) -> list[dict[str, str]]:
    return [
        {"column_id": c.column_id, "name": c.name}
        for c in version.columns
        if c.column_id not in used
    ]


def longer(
    operation: ReshapeLonger, version: DatasetVersionInfo, table: pa.Table, plan: OperationPlan
) -> tuple[pa.Table, dict[str, Any]]:
    by_id = {c.column_id: c for c in version.columns}
    ids = [by_id[i] for i in operation.id_column_ids]
    values = [by_id[i] for i in operation.value_column_ids]
    n, k = table.num_rows, len(values)
    repeat = pa.array([row for row in range(n) for _ in range(k)], pa.int64())
    arrays = [table.column(c.position).combine_chunks().take(repeat) for c in ids]
    arrays.append(pa.array([c.name for c in values] * n, pa.string()))
    stacked = pa.concat_arrays([table.column(c.position).combine_chunks() for c in values])
    order = pa.array([j * n + row for row in range(n) for j in range(k)], pa.int64())
    value_array = stacked.take(order)
    arrays.append(value_array)
    results = {
        "rows": n * k,
        "missing_values": value_array.null_count,
        "left_out_columns": _left_out(
            version, {*operation.id_column_ids, *operation.value_column_ids}
        ),
    }
    return pa.table(arrays, names=[spec.name for spec in plan.columns]), results


def wider(
    operation: ReshapeWider, version: DatasetVersionInfo, table: pa.Table
) -> tuple[pa.Table, dict[str, Any], tuple[ColumnSpec, ...], tuple[str | None, ...]]:
    by_id = {c.column_id: c for c in version.columns}
    ids = [by_id[i] for i in operation.id_column_ids]
    names_from = by_id[operation.names_from_column_id]
    values_from = by_id[operation.values_from_column_id]
    id_values = [table.column(c.position).to_pylist() for c in ids]
    keys = table.column(names_from.position).to_pylist()
    problems = []
    missing_ids = [r for r in range(table.num_rows) if any(col[r] is None for col in id_values)]
    if missing_ids:
        problems.append("rows with a missing identifier: " + _rows(missing_ids))
    missing_keys = [r for r, key in enumerate(keys) if key is None]
    if missing_keys:
        problems.append(f"rows with a missing {names_from.name!r}: " + _rows(missing_keys))
    if problems:
        raise TransformationError(
            "Every row needs its identifiers and a name for its new column",
            problems,
            user_action="Fill in or filter out these rows first.",
        )
    present = list(dict.fromkeys(value_text(key) for key in keys))
    if names_from.levels is not None:
        names = [level for level in names_from.levels if level in set(present)]
    else:
        names = present
    if len(names) > MAX_WIDER_COLUMNS:
        raise TransformationError(
            f"{names_from.name!r} has {len(names):,} different values; at most "
            f"{MAX_WIDER_COLUMNS} new columns can be made",
            [f"{len(names):,} names"],
        )
    columns, origins = wider_columns(operation, version, names)
    position = {name: i for i, name in enumerate(names)}
    rows: dict[tuple[object, ...], int] = {}
    first_rows: list[int] = []
    seen: dict[tuple[tuple[object, ...], str], int] = {}
    duplicates: list[str] = []
    cells: list[list[object]] = [[] for _ in names]
    values = table.column(values_from.position).to_pylist()
    for r in range(table.num_rows):
        identity = tuple(col[r] for col in id_values)
        key = value_text(keys[r])
        if (identity, key) in seen:
            if len(duplicates) < SHOWN:
                duplicates.append(f"rows {seen[(identity, key)] + 1} and {r + 1} ({key})")
            else:
                duplicates.append("")
            continue
        seen[(identity, key)] = r
        if identity not in rows:
            rows[identity] = len(first_rows)
            first_rows.append(r)
            for cell in cells:
                cell.append(None)
        cells[position[key]][rows[identity]] = values[r]
    if duplicates:
        shown = [d for d in duplicates if d]
        raise TransformationError(
            "Some identifiers have the same name more than once, so their values would "
            "have to be combined; nothing is combined",
            [f"{len(duplicates):,} repeated pair(s): " + "; ".join(shown)],
            user_action="Add an identifier column that tells these rows apart, or filter "
            "out the repeats first.",
        )
    take = pa.array(first_rows, pa.int64())
    arrays = [table.column(c.position).combine_chunks().take(take) for c in ids]
    value_type = table.schema.field(values_from.position).type
    new = [pa.array(cell, value_type) for cell in cells]
    absent = len(names) * len(first_rows) - len(seen)
    results = {
        "rows": len(first_rows),
        "new_columns": names,
        "absent_combinations": absent,
        "missing_values": sum(a.null_count for a in new) - absent,
        "left_out_columns": _left_out(
            version,
            {*operation.id_column_ids, names_from.column_id, values_from.column_id},
        ),
    }
    output = pa.table([*arrays, *new], names=[spec.name for spec in columns])
    return output, results, columns, origins


def _rows(rows: list[int]) -> str:
    shown = ", ".join(str(r + 1) for r in rows[:SHOWN])
    more = f" and {len(rows) - SHOWN:,} more" if len(rows) > SHOWN else ""
    return shown + more
