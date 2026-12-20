"""Compare a re-run transformation with the stored version it should reproduce (ADR-018)."""

from __future__ import annotations

import math
from typing import Any

import pyarrow as pa
import pyarrow.compute as pc

from pyr_stateplot.domain.dataset import ColumnSpec, DatasetVersionInfo
from pyr_stateplot.domain.transformation import REPRODUCTION_TOLERANCE

_FIELDS = (
    ("name", "name"),
    ("type", "data_type"),
    ("role", "role"),
    ("measurement level", "measurement_level"),
    ("unit", "unit"),
    ("description", "description"),
    ("levels", "levels"),
    ("date format", "date_format"),
    ("limits", "limits"),
)


def _limits(value: Any) -> Any:
    return None if value is None or value.is_empty() else value


def compare_columns(version: DatasetVersionInfo, columns: tuple[ColumnSpec, ...]) -> list[str]:
    if len(columns) != len(version.columns):
        return [f"{len(columns)} columns instead of the stored {len(version.columns)}"]
    differences = []
    for stored, spec in zip(version.columns, columns, strict=True):
        for label, attribute in _FIELDS:
            old, new = getattr(stored, attribute), getattr(spec, attribute)
            if attribute == "limits":
                old, new = _limits(old), _limits(new)
            if old != new:
                differences.append(f"column {stored.name!r}: {label} {new!r} instead of {old!r}")
    return differences


def _close(a: float, b: float) -> bool:
    return math.isclose(a, b, rel_tol=REPRODUCTION_TOLERANCE, abs_tol=0.0)


def compare_tables(stored: pa.Table, table: pa.Table) -> tuple[list[str], bool]:
    """Differences between the stored and re-computed values, and whether they are exact."""
    if stored.num_rows != table.num_rows:
        return [f"{table.num_rows:,} rows instead of the stored {stored.num_rows:,}"], False
    if stored.num_columns != table.num_columns:
        return [f"{table.num_columns} columns instead of {stored.num_columns}"], False
    differences: list[str] = []
    exact = True
    for name, old, new in zip(stored.column_names, stored.columns, table.columns, strict=True):
        old, new = old.combine_chunks(), new.combine_chunks()
        if old.type != new.type:
            differences.append(f"column {name!r}: type {new.type} instead of {old.type}")
            continue
        if old.equals(new):
            continue
        same_missing = pc.all(pc.equal(pc.is_null(old), pc.is_null(new))).as_py()
        if old.type == pa.float64() and same_missing:
            pairs = zip(old.to_pylist(), new.to_pylist(), strict=True)
            far = [i for i, (a, b) in enumerate(pairs) if a is not None and not _close(a, b)]
            if not far:
                exact = False
                continue
            differences.append(f"column {name!r}: values differ from row {far[0] + 1}")
            continue
        unequal = pc.invert(pc.fill_null(pc.equal(old, new), False))
        both_missing = pc.and_(pc.is_null(old), pc.is_null(new))
        rows = pc.indices_nonzero(pc.and_(unequal, pc.invert(both_missing))).to_pylist()
        first = rows[0] + 1 if rows else 1
        differences.append(f"column {name!r}: values differ from row {first}")
    return differences, exact


def compare_results(stored: Any, computed: Any, path: str = "results") -> tuple[list[str], bool]:
    """Recorded results against re-computed ones; decimals within the tolerance."""
    if isinstance(stored, float) and isinstance(computed, float):
        if stored == computed:
            return [], True
        return (
            ([], False)
            if _close(stored, computed)
            else (
                [f"{path}: {computed!r} instead of {stored!r}"],
                False,
            )
        )
    if isinstance(stored, dict) and isinstance(computed, dict):
        differences: list[str] = []
        exact = True
        for key in sorted(set(stored) | set(computed)):
            found, same = compare_results(stored.get(key), computed.get(key), f"{path}.{key}")
            differences += found
            exact = exact and same
        return differences, exact
    if isinstance(stored, list) and isinstance(computed, list) and len(stored) == len(computed):
        differences = []
        exact = True
        for i, (a, b) in enumerate(zip(stored, computed, strict=True)):
            found, same = compare_results(a, b, f"{path}[{i}]")
            differences += found
            exact = exact and same
        return differences, exact
    if stored == computed and type(stored) is type(computed):
        return [], True
    return [f"{path}: {computed!r} instead of {stored!r}"], False
