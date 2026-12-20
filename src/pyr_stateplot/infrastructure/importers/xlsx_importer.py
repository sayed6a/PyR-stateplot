"""Excel workbook (.xlsx) reader.

Cells are turned into text so the same typed conversion applies as for
delimited files: numbers use Python's shortest round-trip representation, so
no precision is lost; booleans become TRUE/FALSE; dates become ISO 8601 text,
which the 'date' and 'date and time' types read with the YYYY-MM-DD format
(ADR-017). The workbook is read twice in parallel,
once for cached values and once for formulas, because a formula whose result
was never calculated and saved would otherwise look like a blank cell.
Fully empty rows are skipped, as empty lines are in delimited files.
"""

from __future__ import annotations

import datetime as dt
import re
import zipfile
import zlib
from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager
from itertools import zip_longest
from pathlib import Path
from typing import Any
from xml.etree.ElementTree import ParseError

import pyarrow as pa
from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException

from pyr_stateplot.domain.dataset import ImportIssue, ImportOptions
from pyr_stateplot.domain.errors import DatasetImportError
from pyr_stateplot.domain.project import Severity
from pyr_stateplot.infrastructure.importers.raw_table import CancelCheck, RawTable, check_cancel

_PADDED_FORMAT = re.compile(r"^0{2,}$")
_CANCEL_EVERY = 5000
# A workbook is a ZIP file, and a small one can unpack to many gigabytes. Sheets of real
# measurements shrink 5 to 30 times; only a part that is also large is judged by its ratio.
MAX_UNPACKED_BYTES = 1_000_000_000
MAX_RATIO = 200
_RATIO_FROM_BYTES = 50_000_000
_WORKBOOKS = {".xlsx", ".xlsm", ".xltx", ".xltm"}
# What openpyxl and Python raise for damaged or hostile content. Python's XML parser refuses
# entities that multiply or that name another file (ADR-003).
_DAMAGED = (
    ParseError, zipfile.BadZipFile, zlib.error, EOFError, OSError, NotImplementedError,
    KeyError, IndexError, ValueError, TypeError, AttributeError,
)  # fmt: skip


def _error(code: str, message: str, action: str) -> DatasetImportError:
    return DatasetImportError(
        message, [ImportIssue(Severity.ERROR, code, message, action)], user_action=action
    )


def _cell_text(value_cell: Any, formula_cell: Any) -> tuple[str, str]:
    """Return (text, kind) for one cell; kind is one of the source cell types."""
    value = getattr(value_cell, "value", None)
    is_formula = getattr(formula_cell, "data_type", None) == "f"
    if value is None:
        return "", "uncalculated_formula" if is_formula else "empty"
    if isinstance(value, bool):
        return ("TRUE" if value else "FALSE"), "boolean"
    if isinstance(value, int):
        return str(value), "number"
    if isinstance(value, float):
        return repr(value), "number"
    if isinstance(value, (dt.datetime, dt.date, dt.time)):
        return value.isoformat(), "date"
    if isinstance(value, dt.timedelta):
        return str(value), "duration"
    if getattr(value_cell, "data_type", None) == "e":
        return str(value), "error"
    return str(value), "text"


def _unreadable(exc: Exception) -> DatasetImportError:
    return _error(
        "unreadable_workbook",
        "The file is not a readable .xlsx workbook; it may be damaged, password-protected "
        f"or an older .xls file ({type(exc).__name__}: {exc})",
        "Open it in a spreadsheet program and save it as .xlsx or CSV.",
    )


def _check_size(path: Path) -> None:
    """Refuse a workbook that would fill the memory, before any of it is unpacked.

    The sizes come from the file itself; reading stops at them, so they cannot be too low.
    """
    with zipfile.ZipFile(path) as archive:
        parts = archive.infolist()
    total = sum(part.file_size for part in parts)
    packed_tightly = any(
        part.file_size > _RATIO_FROM_BYTES and part.file_size > MAX_RATIO * part.compress_size
        for part in parts
    )
    if total > MAX_UNPACKED_BYTES or packed_tightly:
        raise _error(
            "workbook_too_large",
            f"The workbook unpacks to {total / 1e6:,.0f} MB, which is "
            + ("more than can be read" if total > MAX_UNPACKED_BYTES else "far more than its size"),
            "If you trust the file, save the sheet as CSV and import that copy.",
        )


def sheet_names(path: Path) -> tuple[str, ...]:
    with _opened(path, data_only=True) as workbook:
        return tuple(workbook.sheetnames)


@contextmanager
def _opened(path: Path, *, data_only: bool) -> Iterator[Any]:
    """The workbook, from a file that is closed in every case.

    openpyxl leaves the file open when it finds damage, and Windows does not let anyone move
    or delete an open file.
    """
    try:
        if path.suffix.lower() not in _WORKBOOKS:
            load_workbook(path)  # refuses the file type with an explanation, without reading
        _check_size(path)
        handle = path.open("rb")
    except InvalidFileException as exc:
        raise _error(
            "unsupported_workbook",
            f"This file type cannot be read as an Excel workbook: {exc}",
            "Save the file as .xlsx or CSV in a spreadsheet program and import that copy.",
        ) from exc
    except _DAMAGED as exc:
        raise _unreadable(exc) from exc
    with handle:
        try:
            workbook = load_workbook(handle, read_only=True, data_only=data_only)
        except _DAMAGED as exc:
            raise _unreadable(exc) from exc
        try:
            yield workbook
        finally:
            workbook.close()


def read_xlsx(
    path: Path,
    options: ImportOptions,
    *,
    max_rows: int | None = None,
    cancel: CancelCheck | None = None,
) -> RawTable:
    """Read one sheet as text columns. ``max_rows`` limits data rows (preview)."""
    try:
        return _read_sheet(path, options, max_rows, cancel)
    except _DAMAGED as exc:  # sheets are read piece by piece, so damage shows up late
        raise _unreadable(exc) from exc


def _read_sheet(
    path: Path, options: ImportOptions, max_rows: int | None, cancel: CancelCheck | None
) -> RawTable:
    with (
        _opened(path, data_only=True) as values_book,
        _opened(path, data_only=False) as formulas_book,
    ):
        names = tuple(values_book.sheetnames)
        sheet = options.sheet or names[0]
        if sheet not in names:
            raise _error(
                "sheet_not_found",
                f"The workbook has no sheet named {sheet!r}",
                f"Choose one of: {', '.join(names)}.",
            )
        values_sheet, formulas_sheet = values_book[sheet], formulas_book[sheet]
        # Read-only mode trusts the stored sheet dimensions, which some programs get wrong.
        values_sheet.reset_dimensions()
        formulas_sheet.reset_dimensions()

        header_rows = 1 if options.has_header else 0
        limit = None if max_rows is None else max_rows + header_rows
        rows: list[list[str]] = []
        kinds: list[list[str]] = []
        padded: Counter[int] = Counter()
        uncalculated: list[tuple[int, int]] = []
        empty_rows = 0
        truncated = False
        pairs = zip_longest(values_sheet.iter_rows(), formulas_sheet.iter_rows(), fillvalue=())
        for sheet_row, (value_row, formula_row) in enumerate(pairs, start=1):
            if sheet_row % _CANCEL_EVERY == 0:
                check_cancel(cancel)
            if sheet_row <= options.skip_rows:
                continue
            texts: list[str] = []
            row_kinds: list[str] = []
            for col, (value_cell, formula_cell) in enumerate(
                zip_longest(value_row, formula_row, fillvalue=None)
            ):
                text, kind = _cell_text(value_cell, formula_cell)
                texts.append(text)
                row_kinds.append(kind)
                if kind == "uncalculated_formula":
                    uncalculated.append((sheet_row, col))
                elif kind == "number" and isinstance(getattr(value_cell, "value", None), int):
                    if _PADDED_FORMAT.match(str(getattr(value_cell, "number_format", ""))):
                        padded[col] += 1
            while texts and row_kinds[-1] == "empty":
                texts.pop()
                row_kinds.pop()
            if not texts:
                empty_rows += 1
                continue
            if limit is not None and len(rows) >= limit:
                truncated = True
                break
            rows.append(texts)
            kinds.append(row_kinds)

    if uncalculated:
        row, col = uncalculated[0]
        raise _error(
            "uncalculated_formula",
            f"{len(uncalculated)} formula cell(s) have no saved result (first at sheet row "
            f"{row}, column {col + 1}); importing them would turn results into blanks",
            "Open the workbook in a spreadsheet program, let it calculate, save it, and "
            "import it again (or export the sheet as CSV).",
        )
    if not rows:
        raise _error("empty_sheet", f"Sheet {sheet!r} has no data", "Choose another sheet.")

    width = max(len(r) for r in rows)
    header: list[str] | None = None
    if options.has_header:
        header = rows[0] + [""] * (width - len(rows[0]))
        rows, kinds = rows[1:], kinds[1:]
    columns = [
        pa.array([r[c] if c < len(r) else "" for r in rows], type=pa.string()) for c in range(width)
    ]
    cell_kinds: list[dict[str, int]] = []
    for c in range(width):
        counts = Counter(k[c] if c < len(k) else "empty" for k in kinds)
        cell_kinds.append(dict(sorted(counts.items())))
    raw = RawTable(
        header=header,
        columns=columns,
        truncated=truncated,
        cell_kinds=cell_kinds,
        sheet_names=names,
        resolved_sheet=sheet,
    )
    if empty_rows:
        raw.issues.append(
            ImportIssue(
                Severity.WARNING,
                "empty_rows_skipped",
                f"{empty_rows} completely empty sheet row(s) were skipped",
            )
        )
    _kind_warnings(raw, padded)
    return raw


def _kind_warnings(raw: RawTable, padded: Counter[int]) -> None:
    assert raw.cell_kinds is not None
    for c, counts in enumerate(raw.cell_kinds):
        label = (raw.header[c] if raw.header else "") or f"column {c + 1}"
        if counts.get("number") and counts.get("text"):
            raw.issues.append(
                ImportIssue(
                    Severity.WARNING,
                    "mixed_cell_types",
                    f"{label}: {counts['number']} number cell(s) and {counts['text']} text "
                    "cell(s); numbers stored as text in Excel are a common data-entry problem",
                    "Check the column in the workbook before choosing its type.",
                    column=label,
                )
            )
        if counts.get("date"):
            raw.issues.append(
                ImportIssue(
                    Severity.WARNING,
                    "dates_as_text",
                    f"{label}: {counts['date']} date/time cell(s) are read as ISO 8601 text "
                    "(YYYY-MM-DDTHH:MM:SS)",
                    "Choose 'date' or 'date and time' with the YYYY-MM-DD format to store "
                    "them as dates; cells holding only a time of day stay text.",
                    column=label,
                )
            )
        if counts.get("error"):
            raw.issues.append(
                ImportIssue(
                    Severity.WARNING,
                    "error_cells",
                    f"{label}: {counts['error']} cell(s) contain Excel errors such as #N/A",
                    "Declare them as missing-value tokens if they mean missing, or fix the "
                    "workbook.",
                    column=label,
                )
            )
        if padded.get(c):
            raw.issues.append(
                ImportIssue(
                    Severity.WARNING,
                    "padded_number_format",
                    f"{label}: {padded[c]} number cell(s) are displayed with leading zeros in "
                    "Excel (for example 007) but stored as plain numbers (7); the stored value "
                    "is imported",
                    "If these are identifiers, store them as text in the workbook so the "
                    "leading zeros are part of the value.",
                    column=label,
                )
            )
