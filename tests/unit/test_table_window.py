"""The row cache behind the data grid reads blocks on demand and stays bounded."""

from pyr_stateplot.application.table_window import RowWindowCache
from pyr_stateplot.domain.dataset import DataType


class CountingReader:
    def __init__(self, rows: int) -> None:
        self.row_count = rows
        self.column_names = ("id", "value")
        self.data_types = (DataType.STRING, DataType.INT64)
        self.calls: list[tuple[int, int]] = []
        self.closed = False

    def read_rows(self, start, count):
        self.calls.append((start, count))
        return [(f"r{i}", i) for i in range(start, min(start + count, self.row_count))]

    def close(self):
        self.closed = True


def test_cells_are_read_in_blocks_only_when_asked_for():
    reader = CountingReader(1_000_000)
    cache = RowWindowCache(reader, block_size=100, max_blocks=3)
    assert reader.calls == []  # nothing is read up front
    assert cache.value(5, 1) == 5 and cache.value(99, 0) == "r99"
    assert reader.calls == [(0, 100)]
    assert cache.value(999_999, 1) == 999_999
    assert reader.calls[-1] == (999_900, 100)


def test_cache_size_is_bounded_whatever_the_dataset_size():
    reader = CountingReader(1_000_000)
    cache = RowWindowCache(reader, block_size=100, max_blocks=3)
    for row in range(0, 1_000_000, 50_000):
        cache.value(row, 0)
    assert cache.cached_rows <= 300
    assert cache.blocks_loaded == 20
    cache.value(950_000, 0)  # most recent block is still cached
    assert cache.blocks_loaded == 20
    cache.close()
    assert reader.closed and cache.cached_rows == 0


def test_metadata_comes_from_the_reader():
    cache = RowWindowCache(CountingReader(10))
    assert (cache.row_count, cache.column_count) == (10, 2)
    assert cache.column_names == ("id", "value")
    assert cache.data_types == (DataType.STRING, DataType.INT64)
