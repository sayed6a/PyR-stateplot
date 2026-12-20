"""Read-only views of a stored version: sort order, matching rows and text search.

Views never change data. The filter view uses the same condition code as the Filter Rows
transformation, so the rows shown are the rows a saved filter would keep.
"""

from __future__ import annotations

import pyarrow as pa
import pyarrow.compute as pc

from pyr_stateplot.domain.dataset import DatasetVersionInfo, DataType
from pyr_stateplot.domain.errors import TransformationError
from pyr_stateplot.domain.operation_plans import condition_problem
from pyr_stateplot.domain.operations import RowCondition, value_text
from pyr_stateplot.infrastructure.transform.engine import matching_rows

MAX_MATCHES = 10_000


def _column(version: DatasetVersionInfo, column_id: str):
    for column in version.columns:
        if column.column_id == column_id:
            return column
    raise TransformationError("The column is not part of this version", ["unknown column"])


def sort_order(
    version: DatasetVersionInfo, table: pa.Table, column_id: str, descending: bool
) -> list[int]:
    """Row positions ordered by one column; missing values last; ties keep stored order."""
    column = _column(version, column_id)
    values = table.column(column.position)
    if column.levels is not None:  # ordinal and declared categories sort by level order
        text = values if column.data_type is DataType.STRING else pc.cast(values, pa.string())
        values = pc.index_in(text, value_set=pa.array(list(column.levels)))
    order = "descending" if descending else "ascending"
    # Missing values last, set per key (pyarrow 25 deprecated the SortOptions setting).
    return pc.sort_indices(pa.table({"v": values}), sort_keys=[("v", order, "at_end")]).to_pylist()


def filtered_rows(
    version: DatasetVersionInfo, table: pa.Table, conditions: tuple[RowCondition, ...]
) -> list[int]:
    problems = [p for c in conditions if (p := condition_problem(c, _column(version, c.column_id)))]
    if problems:
        raise TransformationError("Some conditions cannot be used", problems)
    return pc.indices_nonzero(matching_rows(conditions, version, table)).to_pylist()


def find_cells(version: DatasetVersionInfo, table: pa.Table, text: str) -> list[tuple[int, int]]:
    """Cells whose shown text contains ``text`` (ignoring case), row by row."""
    if not text:
        return []
    hits: list[tuple[int, int]] = []
    for column in version.columns:
        values = table.column(column.position).combine_chunks()
        if column.data_type in (DataType.STRING, DataType.INT64, DataType.DATE):
            shown = values if column.data_type is DataType.STRING else pc.cast(values, pa.string())
            mask = pc.match_substring(shown, text, ignore_case=True)
            rows = pc.indices_nonzero(pc.fill_null(mask, False)).to_pylist()
        else:  # decimals, TRUE/FALSE and date-times as the grid shows them
            needle = text.casefold()
            rows = [
                r
                for r, v in enumerate(values.to_pylist())
                if v is not None and needle in value_text(v).casefold()
            ]
        hits.extend((r, column.position) for r in rows)
    hits.sort()
    return hits[:MAX_MATCHES]
