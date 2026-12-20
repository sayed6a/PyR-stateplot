"""Deterministic data-file fixtures for import tests and benchmarks.

The canonical reference CSV (``prototype_data/reference_groups.csv``, PRD v1.1
section 12.2) is copied byte for byte and never modified; every variant is
generated from its rows. XLSX files are generated with fixed document
properties; their ZIP timestamps vary, so tests compare cell content, not bytes.

Regenerate into a folder for inspection with::

    uv run python -m tests.fixtures.data_files OUTPUT_FOLDER
"""

from __future__ import annotations

import csv
import datetime as dt
import hashlib
import io
import random
import sys
from collections.abc import Callable
from pathlib import Path

from openpyxl import Workbook

REPO_ROOT = Path(__file__).resolve().parents[2]
REFERENCE_CSV = REPO_ROOT / "prototype_data" / "reference_groups.csv"
REFERENCE_SHA256 = "b2548c917fae5ade395c0765695b265255172093b178db2e81eb37f61a07dadb"
FIXED_TIME = dt.datetime(2026, 11, 15, 12, 0, 0)


def reference_rows() -> list[list[str]]:
    """Header and rows of the canonical fixture, after verifying its checksum."""
    data = REFERENCE_CSV.read_bytes()
    if hashlib.sha256(data).hexdigest() != REFERENCE_SHA256:
        raise RuntimeError("prototype_data/reference_groups.csv has changed; it must not")
    return list(csv.reader(io.StringIO(data.decode("utf-8"))))


def _csv_text(rows: list[list[str]], delimiter: str = ",") -> str:
    buffer = io.StringIO()
    csv.writer(buffer, delimiter=delimiter, lineterminator="\n").writerows(rows)
    return buffer.getvalue()


def _write(path: Path, text: str, encoding: str = "utf-8") -> Path:
    path.write_bytes(text.encode(encoding))
    return path


def _workbook(path: Path, rows: list[list[object]], title: str = "Data") -> Path:
    workbook = Workbook()
    workbook.properties.created = FIXED_TIME
    workbook.properties.modified = FIXED_TIME
    sheet = workbook.active
    sheet.title = title
    for row in rows:
        sheet.append(row)
    workbook.save(path)
    return path


def _typed(rows: list[list[str]]) -> list[list[object]]:
    """Reference rows with the response column as numbers, as a spreadsheet stores it."""
    return [rows[0], *[[r[0], r[1], int(r[2])] for r in rows[1:]]]


def write_fixtures(folder: Path) -> dict[str, Path]:
    """Write every fixture into ``folder`` and return them by name."""
    folder.mkdir(parents=True, exist_ok=True)
    rows = reference_rows()
    header, body = rows[0], rows[1:]
    out: dict[str, Path] = {}

    def add(name: str, make: Callable[[Path], Path]) -> None:
        out[name] = make(folder / name)

    add("reference_groups.csv", lambda p: _write(p, REFERENCE_CSV.read_text(encoding="utf-8")))
    add("reference_groups.tsv", lambda p: _write(p, _csv_text(rows, "\t")))
    add("reference_groups.xlsx", lambda p: _workbook(p, _typed(rows)))
    add("reference_semicolon_comma.csv", lambda p: _write(
        p, _csv_text([header, *[[a, b, f"{c},5"] for a, b, c in body]], ";")
    ))  # fmt: skip
    add("missing_response_blank.csv", lambda p: _write(
        p, _csv_text([header, *body[:3], [body[3][0], body[3][1], ""], *body[4:]])
    ))  # fmt: skip
    add("missing_response_token.csv", lambda p: _write(
        p, _csv_text([header, *body[:3], [body[3][0], body[3][1], "NA"], *body[4:]])
    ))  # fmt: skip
    add("duplicate_unit_id.csv", lambda p: _write(p, _csv_text([header, *body, body[0]])))
    add("unknown_group.csv", lambda p: _write(
        p, _csv_text([header, *body, ["U19", "Treatment_Z", "14"]])
    ))  # fmt: skip
    add("non_numeric_response.csv", lambda p: _write(
        p, _csv_text([header, *body[:6], [body[6][0], body[6][1], "abc"], *body[7:]])
    ))  # fmt: skip
    add("unequal_groups.csv", lambda p: _write(p, _csv_text([header, *body[:4], *body[6:]])))
    add("missing_unit_id.csv", lambda p: _write(
        p, _csv_text([header, *body[:9], ["", body[9][1], body[9][2]], *body[10:]])
    ))  # fmt: skip
    add("conflicting_group.csv", lambda p: _write(
        p, _csv_text([header, *body[:6], [body[6][0], "Control", body[6][2]], *body[7:]])
    ))  # fmt: skip
    add("missing_group.csv", lambda p: _write(
        p, _csv_text([header, *body[:2], [body[2][0], "", body[2][2]], *body[3:]])
    ))  # fmt: skip
    add("empty_with_header.csv", lambda p: _write(p, _csv_text([header])))
    add("empty_file.csv", lambda p: _write(p, ""))
    add("repeated_measures.csv", lambda p: _write(p, _csv_text(
        [["unit_id", "group", "timepoint", "response"]]
        + [[f"U{u:02d}", "Control" if u <= 3 else "Treatment_A", f"T{t}", str(10 + u + t)]
           for u in range(1, 7) for t in range(1, 4)]
    )))  # fmt: skip
    add("leading_zero_ids.csv", lambda p: _write(
        p, _csv_text([["sample_id", "value"], ["001", "1.5"], ["002", "2.5"], ["010", "3.5"]])
    ))  # fmt: skip
    add("latin1.csv", lambda p: _write(p, "site,count\nZürich,3\nMälmo,4\n", "latin-1"))
    add("utf8_bom.csv", lambda p: _write(p, "﻿site,count\nZürich,3\n"))
    add("utf16.csv", lambda p: _write(p, "site,count\nZürich,3\n", "utf-16"))
    add("ragged.csv", lambda p: _write(p, "a,b\n1,2\n3,4,5\n"))
    add("duplicate_headers.csv", lambda p: _write(p, "value,value,,note\n1,2,3,x\n"))
    add("no_header.csv", lambda p: _write(p, _csv_text(body)))
    add("preamble.csv", lambda p: _write(
        p, "Instrument: Plate reader 7\nExported 2026-11-15\n" + _csv_text(rows)
    ))  # fmt: skip
    add("quoted_fields.csv", lambda p: _write(
        p, 'id,comment\nA,"two\nlines"\nB,"has, comma"\nC,"say ""hi"""\n'
    ))  # fmt: skip
    add("special_numbers.csv", lambda p: _write(p, _csv_text(
        [["x"], ["0.1"], ["1e-07"], ["5e-324"], ["1.7976931348623157e308"], ["-0"], ["+2.5"]]
    )))  # fmt: skip
    add("out_of_range.csv", lambda p: _write(p, "x\n1.5\n1e999\n"))
    add("booleans.csv", lambda p: _write(p, "flag\nTRUE\nfalse\n\nTrue\n"))
    add("censored.csv", lambda p: _write(p, "conc\n0.5\n<0.1\n0.7\n"))
    add("spaces.csv", lambda p: _write(p, "x\n 1\n2 \n"))
    add("formula_uncached.xlsx", lambda p: _workbook(
        p, [["a", "b"], [1, "=A2*2"], [2, "=A3*2"]]
    ))  # fmt: skip
    add("not_a_workbook.xlsx", lambda p: _write(p, "this is not a zip file"))
    add("two_sheets.xlsx", _two_sheets)
    add("xlsx_cell_types.xlsx", _cell_types)
    add("blank_columns.xlsx", lambda p: _workbook(p, _with_blank_columns(_typed(rows))))
    return out


def _with_blank_columns(rows: list[list[object]]) -> list[list[object]]:
    """The reference sheet as often received: an empty first column, an empty column between
    the data, a headed column with no values, and an unheaded column with two notes.

    Columns: A blank | unit_id | group | D blank | response | notes (header only) | G 2 values.
    """
    out = []
    for i, (unit, group, response) in enumerate(rows):
        header = i == 0
        note = "re-weighed" if i in (3, 11) else None
        out.append([None, unit, group, None, response, "notes" if header else None, note])
    return out


def _two_sheets(path: Path) -> Path:
    workbook = Workbook()
    workbook.properties.created = workbook.properties.modified = FIXED_TIME
    first = workbook.active
    first.title = "Notes"
    first.append(["notes only"])
    second = workbook.create_sheet("Measurements")
    for row in _typed(reference_rows()):
        second.append(row)
    workbook.save(path)
    return path


def _cell_types(path: Path) -> Path:
    workbook = Workbook()
    workbook.properties.created = workbook.properties.modified = FIXED_TIME
    sheet = workbook.active
    sheet.title = "Data"
    sheet.append(["id", "value", "when", "flag", "mixed"])
    sheet.append(["001", 0.1, dt.datetime(2026, 1, 2, 3, 4, 5), True, 5])
    sheet.append([7, 1.25, dt.date(2026, 1, 3), False, "6"])
    sheet["A3"].number_format = "000"
    sheet.append([None, None, None, None, None])
    sheet.append(["#N/A", 3.0, None, None, 8])
    workbook.save(path)
    return path


def write_large_csv(path: Path, rows: int, seed: int = 20261115) -> Path:
    """Deterministic benchmark file: unit id, group, integer and decimal measurements."""
    generator = random.Random(seed)
    groups = ("Control", "Treatment_A", "Treatment_B")
    with path.open("w", encoding="utf-8", newline="") as handle:
        handle.write("unit_id,group,count,response\n")
        for i in range(rows):
            handle.write(
                f"U{i:07d},{groups[i % 3]},{generator.randint(0, 500)},"
                f"{generator.gauss(10.0, 2.0)!r}\n"
            )
    return path


if __name__ == "__main__":
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("fixture_output")
    for name, file in sorted(write_fixtures(target).items()):
        print(f"{name}\t{file.stat().st_size} bytes")
