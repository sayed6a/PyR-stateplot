"""Delimited-text reader (CSV, TSV and other single-character delimiters).

Uses the Arrow CSV reader with every column forced to text: nothing is
inferred or converted here, blank cells stay empty strings and no value is
turned into a null. Quoted line breaks are supported. Empty lines are skipped,
as in the CSV convention; a row of only delimiters is kept as blank cells.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pyarrow as pa
import pyarrow.csv as pacsv

from pyr_stateplot.domain.dataset import ImportIssue, ImportOptions
from pyr_stateplot.domain.errors import DatasetImportError
from pyr_stateplot.domain.project import Severity
from pyr_stateplot.infrastructure.importers.raw_table import CancelCheck, RawTable, check_cancel

_OTHER_DELIMITERS = {",": "comma", ";": "semicolon", "\t": "tab", "|": "vertical bar"}
_UTF16_BOMS = (b"\xff\xfe", b"\xfe\xff")


@contextmanager
def _opened(path: Path) -> Iterator[pa.NativeFile]:
    """``path`` for the Arrow reader, closed for certain when the block ends.

    Given a path, Arrow keeps the file open until its reader is forgotten. Windows cannot
    rename or delete an open file, so a cancelled import could not remove its copy.
    """
    try:
        compression = pa.Codec.detect(path).name
    except (TypeError, ValueError):  # not a compressed file
        compression = "detect"  # finds none in a file that is already open
    with path.open("rb") as handle:
        yield pa.input_stream(handle, compression=compression)


def _read_options(options: ImportOptions) -> pacsv.ReadOptions:
    return pacsv.ReadOptions(
        autogenerate_column_names=True, skip_rows=options.skip_rows, encoding=options.encoding
    )


def _parse_options(options: ImportOptions, invalid_rows: list[str]) -> pacsv.ParseOptions:
    def record_invalid_row(row: pacsv.InvalidRow) -> str:
        invalid_rows.append(
            f"a row has {row.actual_columns} values but the table has {row.expected_columns} "
            f"columns: {row.text[:120]!r}"
        )
        return "error"

    return pacsv.ParseOptions(
        delimiter=options.delimiter,
        quote_char=options.quote_char,
        double_quote=True,
        escape_char=False,
        newlines_in_values=True,
        ignore_empty_lines=True,
        invalid_row_handler=record_invalid_row,
    )


def _convert_options(column_count: int) -> pacsv.ConvertOptions:
    return pacsv.ConvertOptions(
        column_types={f"f{i}": pa.string() for i in range(column_count)},
        strings_can_be_null=False,
        quoted_strings_can_be_null=False,
        null_values=[],
    )


def _error(code: str, message: str, action: str) -> DatasetImportError:
    issue = ImportIssue(Severity.ERROR, code, message, action)
    return DatasetImportError(message, [issue], user_action=action)


def _other_delimiters(text: str, options: ImportOptions) -> list[str]:
    return [n for d, n in _OTHER_DELIMITERS.items() if d != options.delimiter and d in text]


def _first_line(path: Path, options: ImportOptions) -> str:
    with path.open("rb") as handle:
        lines = handle.read(65536).decode(options.encoding, errors="replace").splitlines()
    return lines[options.skip_rows] if len(lines) > options.skip_rows else ""


def _encoding_error(options: ImportOptions, hint: str = "") -> DatasetImportError:
    return _error(
        "encoding_error",
        f"The file is not valid {options.encoding} text.{hint}",
        "Choose the encoding the file was saved with, for example windows-1252, latin-1 or utf-16.",
    )


def _translate(exc: Exception, path: Path, options: ImportOptions, invalid: list[str]) -> Exception:
    text = str(exc)
    if invalid:
        action = "Check the delimiter and quote character, or correct that row in the source file."
        others = _other_delimiters(_first_line(path, options), options)
        if others:
            action = f"The first row contains a {others[0]}; try it as the delimiter. " + action
        return _error(
            "inconsistent_columns", f"The file is not a consistent table: {invalid[0]}", action
        )
    if "Empty CSV file" in text:
        return _error("empty_file", "The file is empty", "Choose a file that contains data.")
    if isinstance(exc, UnicodeDecodeError) or "invalid UTF8" in text or "decode" in text.lower():
        return _encoding_error(options)
    return _error(
        "unreadable_file",
        f"The file could not be read as delimited text: {text[:300]}",
        "Check the delimiter, quote character, rows to skip and encoding.",
    )


def read_delimited(
    path: Path,
    options: ImportOptions,
    *,
    max_rows: int | None = None,
    cancel: CancelCheck | None = None,
) -> RawTable:
    """Read ``path`` as text columns. ``max_rows`` limits data rows (preview)."""
    invalid: list[str] = []
    header_rows = 1 if options.has_header else 0
    if options.encoding in ("utf-8", "utf-8-sig"):
        with path.open("rb") as handle:
            if handle.read(2) in _UTF16_BOMS:
                raise _encoding_error(
                    options, " It starts with a UTF-16 byte-order mark; choose 'utf-16'."
                )
    try:
        with (
            _opened(path) as source,
            pacsv.open_csv(
                source,
                read_options=_read_options(options),
                parse_options=_parse_options(options, invalid),
            ) as probe,
        ):
            column_count = len(probe.schema)
        check_cancel(cancel)
        convert = _convert_options(column_count)
        if max_rows is None:
            with _opened(path) as source:
                table = pacsv.read_csv(
                    source,
                    read_options=_read_options(options),
                    parse_options=_parse_options(options, invalid),
                    convert_options=convert,
                )
            truncated = False
        else:
            wanted = max_rows + header_rows
            batches: list[pa.RecordBatch] = []
            count = 0
            with (
                _opened(path) as source,
                pacsv.open_csv(
                    source,
                    read_options=_read_options(options),
                    parse_options=_parse_options(options, invalid),
                    convert_options=convert,
                ) as reader,
            ):
                schema = reader.schema
                for batch in reader:
                    batches.append(batch)
                    count += batch.num_rows
                    if count > wanted:
                        break
            table = pa.Table.from_batches(batches, schema=schema).slice(0, wanted)
            truncated = count > wanted
    except (pa.ArrowInvalid, UnicodeDecodeError) as exc:
        raise _translate(exc, path, options, invalid) from exc

    columns = [table.column(i).combine_chunks() for i in range(table.num_columns)]
    header: list[str] | None = None
    if options.has_header and table.num_rows:
        header = [column[0].as_py() for column in columns]
        columns = [column.slice(1) for column in columns]
    raw = RawTable(header=header, columns=columns, truncated=truncated)
    if column_count == 1:
        first = header[0] if header else (columns[0][0].as_py() if len(columns[0]) else "")
        others = _other_delimiters(first, options)
        if others:
            raw.issues.append(
                ImportIssue(
                    Severity.WARNING,
                    "possible_wrong_delimiter",
                    f"Only one column was found, but the first row contains a {others[0]}",
                    f"If the file is separated by a {others[0]}, choose it as the delimiter.",
                )
            )
    return raw
