"""Block cache that serves table cells on demand from a :class:`DatasetTableReader`.

A table view asks for one cell at a time. Rows are fetched in blocks and only
the most recently used blocks are kept, so the number of rows held as Python
objects stays bounded (``block_size * max_blocks``) whatever the dataset size.
"""

from __future__ import annotations

from collections import OrderedDict

from pyr_stateplot.application.ports import DatasetTableReader
from pyr_stateplot.domain.dataset import DataType


def cell_text(value: object) -> str | None:
    """Display text of a cell, or None when it is missing.

    Floats use the shortest exact representation, so nothing is rounded out of sight.
    """
    if value is None:
        return None
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, float):
        return repr(value)
    return str(value)


class RowWindowCache:
    def __init__(
        self, reader: DatasetTableReader, *, block_size: int = 256, max_blocks: int = 64
    ) -> None:
        self._reader = reader
        self._block_size = block_size
        self._max_blocks = max_blocks
        self._blocks: OrderedDict[int, list[tuple[object, ...]]] = OrderedDict()
        self.row_count = reader.row_count
        self.column_names: tuple[str, ...] = tuple(reader.column_names)
        self.data_types: tuple[DataType, ...] = tuple(reader.data_types)
        self.blocks_loaded = 0  # instrumentation for tests and benchmarks

    @property
    def column_count(self) -> int:
        return len(self.column_names)

    @property
    def cached_rows(self) -> int:
        return sum(len(block) for block in self._blocks.values())

    def row(self, row: int) -> tuple[object, ...]:
        index, offset = divmod(row, self._block_size)
        block = self._blocks.get(index)
        if block is None:
            block = self._reader.read_rows(index * self._block_size, self._block_size)
            self.blocks_loaded += 1
            self._blocks[index] = block
            while len(self._blocks) > self._max_blocks:
                self._blocks.popitem(last=False)
        else:
            self._blocks.move_to_end(index)
        return block[offset]

    def value(self, row: int, column: int) -> object:
        return self.row(row)[column]

    def close(self) -> None:
        self._blocks.clear()
        self._reader.close()
