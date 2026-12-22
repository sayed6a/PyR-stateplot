"""Parquet storage for analytical dataset versions (ADR-003).

Writing: to a staged path, flushed to disk, read back and compared with the
in-memory table, then checksummed. The caller renames the staged file into
place. Reading: :class:`ParquetTableReader` serves rows on demand from row
groups (65,536 rows each) with a small cache, so a table view never needs the
whole dataset in memory as Python objects.

A metadata revision shares its source version's file but may rename columns
(ADR-017), so a reader can be given the version's column names; columns are then
matched by position, and the stored types must agree with the version's.
"""

from __future__ import annotations

import bisect
import itertools
import os
from collections import OrderedDict
from collections.abc import Sequence
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from pyr_stateplot.domain.dataset import DataType
from pyr_stateplot.domain.errors import DatasetFileError
from pyr_stateplot.infrastructure.storage.checksums import sha256_file

ROW_GROUP_SIZE = 65_536
COMPRESSION = "zstd"
VERSION_KEY = b"pyr_stateplot.dataset_version_id"

_ARROW_TO_DATA_TYPE = {
    pa.string(): DataType.STRING,
    pa.int64(): DataType.INT64,
    pa.float64(): DataType.FLOAT64,
    pa.bool_(): DataType.BOOLEAN,
    pa.date32(): DataType.DATE,
    pa.timestamp("us"): DataType.DATETIME,
}


def write_parquet_staged(table: pa.Table, staged: Path, dataset_version_id: str) -> tuple[str, int]:
    """Write, verify and checksum ``table`` at ``staged``. Returns (sha256, size)."""
    metadata = dict(table.schema.metadata or {})
    metadata[VERSION_KEY] = dataset_version_id.encode()
    table = table.replace_schema_metadata(metadata)
    try:
        pq.write_table(
            table,
            staged,
            row_group_size=ROW_GROUP_SIZE,
            compression=COMPRESSION,
            write_statistics=True,
        )
        with staged.open("r+b") as handle:  # Windows flushes only a file open for writing
            os.fsync(handle.fileno())
        with pq.ParquetFile(staged) as written:  # closed again: Windows renames no open file
            check = written.read()
        if not check.equals(table, check_metadata=True):
            raise DatasetFileError(
                "The Parquet file did not read back identically to the imported data",
                user_action="Try the import again; check free disk space.",
            )
        return sha256_file(staged), staged.stat().st_size
    except BaseException:
        staged.unlink(missing_ok=True)
        raise


class ParquetTableReader:
    """Row-window access to one Parquet file. Not thread-safe; use from one thread."""

    def __init__(
        self,
        path: Path,
        *,
        cached_row_groups: int = 4,
        column_names: Sequence[str] | None = None,
    ) -> None:
        try:
            self._file = pq.ParquetFile(path)
            schema = self._file.schema_arrow
        except (pa.ArrowException, OSError) as exc:
            raise DatasetFileError(
                f"The dataset file cannot be read: {exc}",
                user_action="Restore the project from a backup or import the source again.",
            ) from exc
        metadata = self._file.metadata
        self.row_count: int = metadata.num_rows
        self._stored_names: tuple[str, ...] = tuple(schema.names)
        if column_names is not None and len(column_names) != len(self._stored_names):
            self._file.close()
            raise DatasetFileError("The dataset file does not match its recorded columns")
        self.column_names: tuple[str, ...] = tuple(column_names or self._stored_names)
        self.data_types: tuple[DataType, ...] = tuple(
            _ARROW_TO_DATA_TYPE.get(field.type, DataType.STRING) for field in schema
        )
        sizes = [metadata.row_group(i).num_rows for i in range(metadata.num_row_groups)]
        self._starts = [0, *itertools.accumulate(sizes)][: len(sizes)]
        self._cache: OrderedDict[int, pa.Table] = OrderedDict()
        self._cache_limit = max(1, cached_row_groups)
        self.row_groups_read = 0  # instrumentation for tests and benchmarks

    def _row_group(self, index: int) -> pa.Table:
        table = self._cache.get(index)
        if table is None:
            try:
                table = self._file.read_row_group(index)
            except (pa.ArrowException, OSError) as exc:
                raise DatasetFileError(f"The dataset file is damaged: {exc}") from exc
            self.row_groups_read += 1
            self._cache[index] = table
            while len(self._cache) > self._cache_limit:
                self._cache.popitem(last=False)
        else:
            self._cache.move_to_end(index)
        return table

    @property
    def cached_row_groups(self) -> int:
        return len(self._cache)

    def read_rows(self, start: int, count: int) -> list[tuple[object, ...]]:
        """Rows ``start`` .. ``start + count - 1`` as tuples of Python values (None = missing)."""
        start = max(0, start)
        stop = min(self.row_count, start + max(0, count))
        rows: list[tuple[object, ...]] = []
        position = start
        while position < stop:
            index = bisect.bisect_right(self._starts, position) - 1
            table = self._row_group(index)
            offset = position - self._starts[index]
            take = min(stop - position, table.num_rows - offset)
            window = table.slice(offset, take)
            rows.extend(zip(*(column.to_pylist() for column in window.columns), strict=True))
            position += take
        return rows

    def column_values(self, names: list[str]) -> dict[str, list[object]]:
        """Whole columns as Python lists (only the named columns are read)."""
        unknown = [n for n in names if n not in self.column_names]
        if unknown:
            raise DatasetFileError(f"The dataset has no column(s) {unknown}")
        stored = {
            name: self._stored_names[self.column_names.index(name)] for name in dict.fromkeys(names)
        }
        try:
            table = self._file.read(columns=list(stored.values()))
        except (pa.ArrowException, OSError) as exc:
            raise DatasetFileError(f"The dataset file is damaged: {exc}") from exc
        return {name: table.column(stored[name]).to_pylist() for name in names}

    def close(self) -> None:
        self._cache.clear()
        self._file.close()
