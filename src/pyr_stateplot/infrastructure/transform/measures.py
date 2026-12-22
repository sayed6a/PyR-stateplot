"""One summary value per unit from its measurements over time (ADR-030, M11 slice 2).

The times of the range are the distinct times measured in the whole column within it.
A unit's measurements are never averaged or filled in: two rows of a unit at one time,
a row without a unit or a time, and a unit with two treatments stop the step with the
rows named. Sums use ``math.fsum`` so that the result does not depend on the order.
"""

from __future__ import annotations

import math
from typing import Any

import pyarrow as pa

from pyr_stateplot.domain.dataset import NUMERIC_TYPES, DatasetVersionInfo
from pyr_stateplot.domain.errors import TransformationError
from pyr_stateplot.domain.operation_plans import OperationPlan
from pyr_stateplot.domain.operations import (
    MissingTimes,
    SummaryMeasure,
    SummaryMeasures,
    value_text,
)

LISTED = 1000
SHOWN = 5

Point = tuple[Any, float | None]  # (time, value)


def _shown(items: list[str]) -> str:
    more = f" and {len(items) - SHOWN:,} more" if len(items) > SHOWN else ""
    return ", ".join(items[:SHOWN]) + more


def _time_text(time: Any) -> str:
    return f"{time:g}" if isinstance(time, float) else str(time)


def trapezoid(points: list[tuple[float, float]]) -> float:
    """Area under the line through ``points`` (sorted by time)."""
    return math.fsum(
        (t2 - t1) * (y1 + y2) / 2 for (t1, y1), (t2, y2) in zip(points, points[1:], strict=False)
    )


def slope(points: list[tuple[float, float]]) -> float | None:
    """Least-squares slope of value on time; None when the times do not vary."""
    n = len(points)
    mean_t = math.fsum(t for t, _ in points) / n
    mean_y = math.fsum(y for _, y in points) / n
    spread = math.fsum((t - mean_t) ** 2 for t, _ in points)
    if spread == 0:
        return None
    return math.fsum((t - mean_t) * (y - mean_y) for t, y in points) / spread


def _summary(
    operation: SummaryMeasures, times: list[Any], by_time: dict[Any, float | None]
) -> tuple[float | None, int]:
    """The unit's summary and the number of times with a value it used."""
    measure = operation.measure
    if measure is SummaryMeasure.VALUE_AT:
        value = by_time.get(times[0])
        return value, int(value is not None)
    present = [(t, by_time[t]) for t in times if by_time.get(t) is not None]
    used = len(present)
    if operation.missing is MissingTimes.REQUIRE_ALL and used < len(times):
        return None, used
    if not present:
        return None, 0
    values = [v for _, v in present]
    if measure is SummaryMeasure.MAXIMUM:
        return max(values), used
    if measure is SummaryMeasure.TIME_OF_MAXIMUM:
        top = max(values)
        return float(next(t for t, v in present if v == top)), used
    points = [(float(t), float(v)) for t, v in present]  # type: ignore[arg-type]
    if measure is SummaryMeasure.AREA:
        if present[0][0] != times[0] or present[-1][0] != times[-1] or used < 2:
            return None, used  # nothing is extrapolated beyond the measured ends
        return trapezoid(points), used
    if used < 2:
        return None, used
    return slope(points), used


def measures(
    operation: SummaryMeasures,
    version: DatasetVersionInfo,
    table: pa.Table,
    checked: OperationPlan,
) -> tuple[pa.Table, dict[str, Any]]:
    columns = {c.column_id: c for c in version.columns}
    unit_col = columns[operation.unit_column_id]
    time_col = columns[operation.time_column_id]
    value_col = columns[operation.value_column_id]
    group_col = columns.get(operation.group_column_id or "")
    numeric_time = time_col.data_type in NUMERIC_TYPES
    units = table.column(unit_col.name).to_pylist()
    raw_times = table.column(time_col.name).to_pylist()
    values = table.column(value_col.name).to_pylist()
    groups = table.column(group_col.name).to_pylist() if group_col else [None] * len(units)
    times = [float(t) if numeric_time and t is not None else t for t in raw_times]
    if numeric_time and any(t is not None and not math.isfinite(t) for t in times):
        raise TransformationError(f"{time_col.name!r} holds a time that is not a finite number")

    no_unit = [i + 1 for i, u in enumerate(units) if u is None or str(u).strip() == ""]
    no_time = [i + 1 for i, t in enumerate(times) if t is None or str(t).strip() == ""]
    for rows, what in ((no_unit, "unit"), (no_time, time_col.name)):
        if rows:
            raise TransformationError(
                f"{len(rows):,} row(s) have no {what}, so they cannot be placed",
                [f"rows {_shown([str(r) for r in rows])}"],
                user_action="Correct the rows or filter them out with a recorded reason first.",
                details={"rows": rows[:100]},
            )

    order: dict[Any, dict[Any, float | None]] = {}
    unit_group: dict[Any, Any] = {}
    repeated: list[str] = []
    conflicting: list[str] = []
    for unit, time, value, group in zip(units, times, values, groups, strict=True):
        cells = order.setdefault(unit, {})
        if time in cells:
            repeated.append(f"{value_text(unit)} at {_time_text(time)}")
        cells[time] = value
        if group_col is not None:
            if unit in unit_group and unit_group[unit] != group:
                conflicting.append(value_text(unit))
            unit_group.setdefault(unit, group)
    if repeated:
        raise TransformationError(
            f"{len(repeated):,} unit-and-time combination(s) have more than one row; "
            "measurements are never averaged without a record",
            [_shown(sorted(set(repeated)))],
            user_action="Summarise technical repeats per unit first, or correct duplicated rows.",
        )
    no_group = [value_text(u) for u, g in unit_group.items() if g is None]
    if conflicting or no_group:
        found = sorted(set(conflicting)) or no_group
        raise TransformationError(
            f"Each unit must have one {group_col.name if group_col else 'treatment'} on "
            f"every row; {len(found):,} unit(s) do not",
            [_shown(found)],
            user_action="Correct the treatment of these units.",
        )

    measured = list(dict.fromkeys(times))
    if numeric_time:
        measured.sort()
    if operation.measure is SummaryMeasure.VALUE_AT:
        at = float(operation.at) if numeric_time else str(operation.at)  # type: ignore[arg-type]
        if at not in measured:
            raise TransformationError(
                f"No unit was measured at {_time_text(at)}",
                [f"times measured: {_shown([_time_text(t) for t in measured])}"],
            )
        in_range = [at]
    else:
        low = -math.inf if operation.start is None else operation.start
        high = math.inf if operation.end is None else operation.end
        in_range = [t for t in measured if not numeric_time or low <= t <= high]
        needed = 2 if operation.measure in (SummaryMeasure.AREA, SummaryMeasure.SLOPE) else 1
        if len(in_range) < needed:
            raise TransformationError(
                f"The range holds {len(in_range)} measured time(s); this measure needs "
                f"at least {needed}",
                [f"times measured: {_shown([_time_text(t) for t in measured])}"],
            )

    summaries: list[float | None] = []
    counts: list[int] = []
    gaps: list[dict[str, Any]] = []
    for unit, by_time in order.items():
        summary, used = _summary(operation, in_range, by_time)
        summaries.append(summary)
        counts.append(used)
        missing = [_time_text(t) for t in in_range if by_time.get(t) is None]
        if missing:
            gaps.append({"unit": value_text(unit), "missing_times": missing[:20]})

    unit_type = table.schema.field(unit_col.name).type
    arrays = [pa.array(list(order), unit_type)]
    if group_col is not None:
        arrays.append(
            pa.array([unit_group[u] for u in order], table.schema.field(group_col.name).type)
        )
    arrays.append(pa.array(summaries, pa.float64()))
    arrays.append(pa.array(counts, pa.int64()))
    output = pa.table(arrays, names=[spec.name for spec in checked.columns])
    results = {
        "rows": len(order),
        "times_in_range": [_time_text(t) for t in in_range][:LISTED],
        "units_without_summary": sum(1 for s in summaries if s is None),
        "units_with_missing_times": len(gaps),
        "missing_times": gaps[:LISTED],
        "missing_times_listed_in_full": len(gaps) <= LISTED,
    }
    return output, results
