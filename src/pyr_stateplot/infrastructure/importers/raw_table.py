"""The common text representation every source format is read into.

Each column is an Arrow string array without nulls: blank cells are empty
strings, so blank cells and missing-value tokens can be told apart later.
Typed conversion happens only after the user has confirmed column types
(:mod:`pyr_stateplot.infrastructure.importers.conversion`).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

import pyarrow as pa

from pyr_stateplot.domain.dataset import ImportIssue
from pyr_stateplot.domain.errors import ImportCancelledError

CancelCheck = Callable[[], bool]


@dataclass
class RawTable:
    header: list[str] | None
    columns: list[pa.Array]
    truncated: bool = False
    issues: list[ImportIssue] = field(default_factory=list)
    cell_kinds: list[dict[str, int]] | None = None  # XLSX only: source cell types per column
    sheet_names: tuple[str, ...] = ()
    resolved_sheet: str | None = None

    @property
    def row_count(self) -> int:
        return len(self.columns[0]) if self.columns else 0

    @property
    def column_count(self) -> int:
        return len(self.columns)


def check_cancel(cancel: CancelCheck | None) -> None:
    if cancel is not None and cancel():
        raise ImportCancelledError("The import was cancelled", user_action=None)
