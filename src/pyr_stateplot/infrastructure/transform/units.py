"""One row per unit from the cells of value columns (ADR-029, M10 slice 4), or one unit per
value column measured on every row (ADR-030, M11 slice 5).

Rows are made column by column, in the order the value columns are given, and row by
row within a column, so the output order is fixed. A blank cell is no unit: it makes
no row, and the cells left out are counted and listed (up to :data:`LISTED`) in the
record.
"""

from __future__ import annotations

from typing import Any

import pyarrow as pa

from pyr_stateplot.domain.dataset import DatasetVersionInfo
from pyr_stateplot.domain.errors import TransformationError
from pyr_stateplot.domain.operation_plans import OperationPlan
from pyr_stateplot.domain.operations import UnitsFromColumns

LISTED = 1000
SHOWN = 5


def unit_label(column: str, row: int) -> str:
    """The label of the unit in ``row`` (counted from 1) of ``column``."""
    return f"{column} · row {row}"


def _check_rows_named(column: str, values: list[object]) -> None:
    """Each column is one unit, so each row must be one time: named once, never blank."""
    blank = [i for i, v in enumerate(values, start=1) if v is None or str(v).strip() == ""]
    if blank:
        raise TransformationError(
            f"{len(blank):,} row(s) have no {column}, so their readings cannot be placed",
            [f"rows {', '.join(str(r) for r in blank[:SHOWN])}"],
            user_action="Correct the rows or filter them out with a recorded reason first.",
            details={"rows": blank[:100]},
        )
    seen: dict[str, int] = {}
    repeated = []
    for row, value in enumerate(values, start=1):
        key = str(value)
        if key in seen:
            repeated.append(f"{key} (rows {seen[key]} and {row})")
        seen.setdefault(key, row)
    if repeated:
        raise TransformationError(
            f"{column} names {len(repeated):,} row(s) twice, so a unit would have two "
            "readings at one time",
            repeated[:SHOWN],
            user_action="Two readings at one time are repeats: summarise them first, or "
            "correct the time column. They are never averaged here.",
            details={"repeated": repeated[:100]},
        )


def units(
    operation: UnitsFromColumns,
    version: DatasetVersionInfo,
    table: pa.Table,
    checked: OperationPlan,
) -> tuple[pa.Table, dict[str, Any]]:
    names = {c.column_id: c.name for c in version.columns}
    kept = [names[i] for i in operation.keep_column_ids]
    kept_values = {name: table.column(name).to_pylist() for name in kept}
    if operation.unit_per_column:
        _check_rows_named(kept[0], kept_values[kept[0]])
    labels: list[str] = []
    groups: list[str] = []
    kept_out: dict[str, list[object]] = {name: [] for name in kept}
    values: list[object] = []
    left_out: list[dict[str, object]] = []
    for column_id, group in zip(operation.value_column_ids, operation.groups, strict=True):
        name = names[column_id]
        for row, value in enumerate(table.column(name).to_pylist(), start=1):
            if value is None:
                left_out.append({"column": name, "row": row})
                continue
            labels.append(name if operation.unit_per_column else unit_label(name, row))
            groups.append(group.strip())
            for k in kept:
                kept_out[k].append(kept_values[k][row - 1])
            values.append(value)
    value_type = table.schema.field(names[operation.value_column_ids[0]]).type
    arrays = [pa.array(labels, pa.string())]
    if operation.group_to is not None:
        arrays.append(pa.array(groups, pa.string()))
    arrays += [pa.array(kept_out[k], table.schema.field(k).type) for k in kept]
    arrays.append(pa.array(values, value_type))
    output = pa.table(arrays, names=[spec.name for spec in checked.columns])
    results = {
        "rows": len(labels),
        "units": len(set(labels)),
        # each column a unit: a blank is a missing reading; else a blank cell is no unit
        ("missing_readings" if operation.unit_per_column else "blank_cells_left_out"): len(
            left_out
        ),
        "left_out_cells": left_out[:LISTED],
        "left_out_cells_listed_in_full": len(left_out) <= LISTED,
    }
    return output, results
