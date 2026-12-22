"""Technical repeats summarised per unit: the mean or median of each row's repeats (ADR-029).

The mean is the correctly rounded sum (:func:`math.fsum`) divided by the number of
values, and the median is the middle value or the mean of the two middle values, so the
result is the same on every system. Which repeats were missing, and so how many each
summary used, is kept in a count column beside it.
"""

from __future__ import annotations

import math
from typing import Any

import pyarrow as pa

from pyr_stateplot.domain.dataset import DatasetVersionInfo
from pyr_stateplot.domain.errors import TransformationError
from pyr_stateplot.domain.operation_plans import OperationPlan
from pyr_stateplot.domain.operations import MissingRepeats, RepeatStatistic, SummariseRepeats


def summarise(
    operation: SummariseRepeats,
    version: DatasetVersionInfo,
    table: pa.Table,
    checked: OperationPlan,
) -> tuple[pa.Table, dict[str, Any]]:
    names = {c.column_id: c.name for c in version.columns}
    by_first: dict[str, tuple[str, list[str]]] = {}
    in_sets: set[str] = set()
    for repeat_set in operation.sets:
        columns = [names[i] for i in repeat_set.column_ids]
        first = min(columns, key=table.column_names.index)
        by_first[first] = (repeat_set.name, columns)
        in_sets |= set(columns)
    require_all = MissingRepeats(operation.missing) is MissingRepeats.REQUIRE_ALL
    median = RepeatStatistic(operation.statistic) is RepeatStatistic.MEDIAN
    arrays: list[pa.Array] = []
    with_missing = missing_results = 0
    for name in table.column_names:
        if name in by_first:
            _, columns = by_first[name]
            rows = zip(*(table.column(c).to_pylist() for c in columns), strict=True)
            summaries: list[float | None] = []
            counts: list[int] = []
            for row in rows:
                present = [float(v) for v in row if v is not None]
                counts.append(len(present))
                if len(present) < len(row):
                    with_missing += 1
                if not present or (require_all and len(present) < len(row)):
                    summaries.append(None)
                    missing_results += 1
                else:
                    summaries.append(_median(present) if median else _mean(present))
            if any(v is not None and not math.isfinite(v) for v in summaries):
                raise TransformationError("Some summaries are too large to store")
            arrays += [pa.array(summaries, pa.float64()), pa.array(counts, pa.int64())]
        elif name not in in_sets:
            arrays.append(table.column(name).combine_chunks())
    output = pa.table(arrays, names=[spec.name for spec in checked.columns])
    results = {
        "rows": table.num_rows,
        "repeat_sets": len(operation.sets),
        "units_with_missing_repeats": with_missing,
        "missing_results": missing_results,
    }
    return output, results


def _mean(values: list[float]) -> float:
    return math.fsum(values) / len(values)


def _median(values: list[float]) -> float:
    ordered = sorted(values)
    middle = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[middle]
    return math.fsum(ordered[middle - 1 : middle + 1]) / 2
