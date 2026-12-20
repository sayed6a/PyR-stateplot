"""Real-data check of histograms and heatmaps (M6 slice 3, ADR-025).

Reads local sources already approved for the survey (no download) in a temporary project that
is deleted afterwards. The bars and cells handed to the renderer are compared with the source
files read again here with Python's ``csv`` module and exact decimal numbers, and with NumPy:

* palmerpenguins: histograms of flipper length (whole mm), bill length (0.1 mm) and body mass
  (25 g steps), with automatic bins, and bill length with bins of 2.5 mm from 30 mm. Two birds
  have no measurements and must be reported.
* sleepstudy: reaction time of 18 subjects on 10 days, one value per cell.
* ChickWeight: 50 chicks by 12 days; chicks that died early leave cells without a value.
* palmerpenguins again: body mass by island and species has many birds per cell, which must be
  refused and not averaged.

Each graph is saved and exported in all four formats, which are read back and checked. These
cases exercise the drawing; they are not analysis plans (repeated measures are not independent).

    uv run python scripts/validation/real_data_histogram_heatmap.py
"""

from __future__ import annotations

import csv
import dataclasses
import datetime as dt
import json
import tempfile
from decimal import Decimal
from pathlib import Path

import numpy as np
from real_data_designs import CHICK, import_with_roles  # same folder; puts the repository on path

from pyr_stateplot.bootstrap import services
from pyr_stateplot.domain.graph import (
    AxisSpec,
    BinSpec,
    ColourAxis,
    ColourScale,
    GraphStyle,
    GraphType,
)
from pyr_stateplot.domain.graphics import ExportFormat

REPO = Path(__file__).resolve().parents[2]
SOURCES = REPO / "validation_data" / "sources"
PENGUINS = SOURCES / "palmerpenguins" / "penguins.csv"
SLEEP = SOURCES / "sleepstudy-lme4" / "sleepstudy.csv"
RECORD = REPO / "docs" / "research" / "real_data_validation" / "histogram_heatmap.json"
OUT: list[dict] = []
# Declared before the run: counts and cells must be equal exactly. An automatic width must be the
# member of 1, 2, 2.5 and 5 times a power of ten with the smallest ratio to NumPy's
# Freedman-Diaconis width. (Until 2026-12-18 it was rounded up; the owner chose the nearest.)
# All these columns are recorded finely enough for every candidate width to fit.


def check(case: str, what: str, passed: bool, detail: object = None) -> None:
    OUT.append({"case": case, "check": what, "passed": bool(passed), "detail": detail})


def rows_of(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def exported(case: str, session, graphs, spec, *, warnings: int = 0) -> None:
    info = graphs.save(session, case, spec)
    records = graphs.export(
        session, info.graph_id, list(ExportFormat), dpi=300, acknowledge_warnings=warnings > 0
    )
    check(case, "exports of the four formats, read back and checked", len(records) == 4,
          {str(r.format): r.size_bytes for r in records})  # fmt: skip


def histograms(session, graphs, version) -> None:
    ids = {c.name: c.column_id for c in version.columns}
    for column, label, bins in (
        ("flipper_length_mm", "Flipper length (mm)", BinSpec()),
        ("bill_length_mm", "Bill length (mm)", BinSpec()),
        ("body_mass_g", "Body mass (g)", BinSpec()),
        ("bill_length_mm", "Bill length (mm)", BinSpec(2.5, 30.0)),
    ):
        case = f"penguins {column}" + (", bins of 2.5 from 30" if bins.width else "")
        texts = [r[column] for r in rows_of(PENGUINS)]
        exact = [Decimal(t) for t in texts if t != "NA"]
        spec = graphs.spec_from_dataset(
            session, version.dataset_version_id, ids[column], "", GraphType.HISTOGRAM
        )
        spec = dataclasses.replace(
            spec, bins=bins, axes=AxisSpec(label, "Number of penguins", grid=True)
        )
        result = graphs.resolve(session, spec).result
        found = result.drawing.bins
        edges = [(Decimal(repr(b.low)), Decimal(repr(b.high))) for b in found]
        counts = [sum(low <= v < high for v in exact) for low, high in edges]
        width = edges[0][1] - edges[0][0]
        check(case, "every bar equals an exact count", [b.count for b in found] == counts, counts)
        check(case, "every value is in one bar and bins follow on", sum(counts) == len(exact)
              and all(a[1] == b[0] for a, b in zip(edges[:-1], edges[1:], strict=True)),
              {"values": len(exact)})  # fmt: skip
        if bins.width is None:
            values = np.array([float(v) for v in exact])
            fd = 2 * np.subtract(*np.percentile(values, [75, 25])) / len(values) ** (1 / 3)
            check(case, "automatic width follows from the Freedman-Diaconis rule",
                  float(width) == min((f * 10.0**k for k in range(-3, 5) for f in (1, 2, 2.5, 5)),
                                      key=lambda w: abs(np.log(w / fd))),
                  {"rule": float(fd), "used": float(width)})  # fmt: skip
        missing = len(texts) - len(exact)
        told = [i.message for i in result.issues]
        check(case, "missing values are reported",
              [i.code for i in result.issues] == ["missing_values"] and str(missing) in told[0],
              told)  # fmt: skip
        exported(case, session, graphs, spec, warnings=len(told))


def cells_agree(case, session, graphs, spec, rows, x, y, value) -> None:
    result = graphs.resolve(session, spec).result
    drawing = result.drawing
    source = {(r[y], r[x]): float(r[value]) for r in rows}
    assert len(source) == len(rows)  # the file itself has one row for each cell
    found = {
        (row, column): drawing.heat.cells[i][j]
        for i, row in enumerate(drawing.heat.rows)
        for j, column in enumerate(drawing.ticks)
    }
    filled = {k: v for k, v in found.items() if v is not None}
    check(case, "every cell equals its row of the file", filled == source, {"cells": len(source)})
    empty = len(found) - len(source)
    check(case, "cells without a row are marked, not filled",
          sum(v is None for v in found.values()) == empty
          and (empty == 0 or any(n.startswith(f"{empty} cell(s)") for n in result.notes)),
          {"empty": empty})  # fmt: skip
    check(case, "columns follow in numeric order",
          list(drawing.ticks) == sorted(drawing.ticks, key=float), list(drawing.ticks))  # fmt: skip
    check(case, "nothing else is reported", result.issues == (), [i.code for i in result.issues])
    exported(case, session, graphs, spec)


def sleep(session, graphs) -> None:
    version = import_with_roles(session, SLEEP, "sleepstudy", {})
    ids = {c.name: c.column_id for c in version.columns}
    spec = graphs.spec_from_dataset(
        session, version.dataset_version_id, ids["Days"], ids["Subject"], GraphType.HEATMAP,
        value_column_id=ids["Reaction"],
    )  # fmt: skip
    rows = rows_of(SLEEP)
    labelled = dataclasses.replace(spec, colour=ColourAxis(label="Reaction time (ms)"))
    cells_agree("sleepstudy", session, graphs, labelled, rows, "Days", "Subject", "Reaction")
    values = [float(r["Reaction"]) for r in rows]
    heat = graphs.resolve(session, labelled).result.drawing.heat
    check("sleepstudy", "colours run from the lowest to the highest value",
          (heat.low, heat.high) == (min(values), max(values)), [heat.low, heat.high])  # fmt: skip
    centred = dataclasses.replace(
        labelled,
        colour=ColourAxis(ColourScale.PURPLE_ORANGE, centre=300.0, label="Reaction time (ms)"),
        show_points=True, style=GraphStyle(width_mm=120, height_mm=100),
    )  # fmt: skip
    heat = graphs.resolve(session, centred).result.drawing.heat
    reach = max(abs(v - 300) for v in values)
    check("sleepstudy, centred", "colours reach equally far on both sides of the centre",
          np.allclose([heat.low, heat.high], [300 - reach, 300 + reach], rtol=1e-12, atol=0),
          [heat.low, heat.high])  # fmt: skip
    cells_agree("sleepstudy, centred", session, graphs, centred, rows, "Days", "Subject",
                "Reaction")  # fmt: skip


def chicks(session, graphs) -> None:
    version = import_with_roles(session, CHICK, "ChickWeight", {})
    ids = {c.name: c.column_id for c in version.columns}
    spec = graphs.spec_from_dataset(
        session, version.dataset_version_id, ids["Time"], ids["Chick"], GraphType.HEATMAP,
        value_column_id=ids["weight"],
    )  # fmt: skip
    spec = dataclasses.replace(
        spec, style=GraphStyle(width_mm=100, height_mm=190), colour=ColourAxis(label="Weight (g)")
    )
    cells_agree("ChickWeight", session, graphs, spec, rows_of(CHICK), "Time", "Chick", "weight")


def refused(session, graphs, version) -> None:
    ids = {c.name: c.column_id for c in version.columns}
    spec = graphs.spec_from_dataset(
        session, version.dataset_version_id, ids["island"], ids["species"], GraphType.HEATMAP,
        value_column_id=ids["body_mass_g"],
    )  # fmt: skip
    result = graphs.resolve(session, spec).result
    check("penguins by island and species", "several birds in one cell are refused, not averaged",
          result.drawing is None and [i.code for i in result.errors] == ["repeated_position"],
          [i.message for i in result.errors])  # fmt: skip


def main() -> int:
    projects, graphs = services.create_project_service(), services.create_graph_service()
    with tempfile.TemporaryDirectory() as folder:
        projects.create_project(Path(folder) / "P", "Histograms and heatmaps")
        with projects.open_project(Path(folder) / "P") as session:
            penguins = import_with_roles(session, PENGUINS, "penguins", {}, missing=("NA",))
            histograms(session, graphs, penguins)
            sleep(session, graphs)
            chicks(session, graphs)
            refused(session, graphs, penguins)
    failed = [c for c in OUT if not c["passed"]]
    report = {"run_on": dt.date.today().isoformat(), "rule": "exact equality", "checks": OUT,
              "failed": len(failed)}  # fmt: skip
    RECORD.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    for c in OUT:
        print("ok  " if c["passed"] else "FAIL", c["case"], "|", c["check"], "|", c["detail"])
    print(f"{len(OUT) - len(failed)} of {len(OUT)} checks agree")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
