"""Real-data check of scatter and line graphs (M6 slice 1, ADR-025).

Reads local sources already approved for the survey (no download) in a temporary project that
is deleted afterwards. The numbers handed to the renderer are compared with the source files,
read again here with Python's ``csv`` module, and with SciPy:

* Penguins (palmerpenguins): bill length and depth by species, two birds without measurements.
  Every complete row must be one point of its own species; the incomplete rows must be reported.
* Orange trees: circumference by age, one line for each tree. Each line must be the tree's own
  values in order of age. Without the tree column the graph must be refused.
* sleepstudy (lme4): reaction time by day for each subject, drawn the same way.
* Concrete: strength on cement with the stored line and band. The band is compared with the
  textbook formula from SciPy's ``linregress`` and Student's t at every stored position.
* Student's sleep data: the correlation printed on the graph must be SciPy's, rounded.

Each graph is saved and exported in all four formats, which are read back and checked.

The rows of the concrete table are not known to be independent: the band exercises the method
and is not a scientific finding.

    uv run python scripts/validation/real_data_xy_graphs.py
"""

from __future__ import annotations

import csv
import dataclasses
import datetime as dt
import json
import math
import tempfile
from pathlib import Path

import numpy as np
from real_data_variables import SOURCES, import_numbers, sources  # same folder
from scipy import stats

from pyr_stateplot.bootstrap import services
from pyr_stateplot.domain.dataset import (
    ColumnRole,
    DataType,
    ImportOptions,
    ImportRequest,
    SourceFormat,
)
from pyr_stateplot.domain.experiment import DatasetMapping
from pyr_stateplot.domain.graph import GraphType
from pyr_stateplot.domain.graphics import ExportFormat

REPO = Path(__file__).resolve().parents[2]
RECORD = REPO / "docs" / "research" / "real_data_validation" / "xy_graphs.json"
REL = 1e-8  # line and band, declared before the run; points must be equal exactly
OUT: list[dict] = []


def check(case: str, what: str, passed: bool, detail: object = None) -> None:
    OUT.append({"case": case, "check": what, "passed": bool(passed), "detail": detail})


def rows_of(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def number(text: str) -> float | None:
    return None if text in ("", "NA") else float(text)


def import_table(session, source: Path, name: str, numeric: tuple[str, ...]):
    """Named columns as decimal, the others as text; ``NA`` is missing, as the source says."""
    datasets = services.create_dataset_service()
    options = ImportOptions(SourceFormat.DELIMITED, missing_tokens=("NA",))
    preview = datasets.preview_import(session, source, options)
    columns = tuple(
        dataclasses.replace(
            spec, role=None, data_type=DataType.FLOAT64 if spec.name in numeric else DataType.STRING
        )
        for spec in preview.suggested_specs()
    )
    request = ImportRequest(source, preview.options, columns, name, None, preview.sha256)
    return datasets.import_dataset(session, request)


def exported(case: str, session, graphs, spec, *, warnings: int) -> None:
    info = graphs.save(session, case, spec)
    records = graphs.export(
        session, info.graph_id, list(ExportFormat), dpi=300, acknowledge_warnings=warnings > 0
    )
    check(case, "exports of the four formats, read back and checked", len(records) == 4,
          {str(r.format): r.size_bytes for r in records})  # fmt: skip


def by_series(rows, series: str, x: str, y: str) -> dict[str, list[tuple[float, float]]]:
    found: dict[str, list[tuple[float, float]]] = {}
    for row in rows:
        a, b = number(row[x]), number(row[y])
        if a is not None and b is not None:
            found.setdefault(row[series], []).append((a, b))
    return found


def grouped(session, graphs, case, source, series, x, y, kind) -> None:
    rows = rows_of(source)
    version = import_table(session, source, case, (x, y))
    ids = {c.name: c.column_id for c in version.columns}
    vid = version.dataset_version_id
    spec = graphs.spec_from_dataset(session, vid, ids[x], ids[y], kind, ids[series])
    result = graphs.resolve(session, spec).result
    expected = by_series(rows, series, x, y)
    if kind is GraphType.LINE:
        expected = {k: sorted(v) for k, v in expected.items()}
    drawn = {s.level: list(zip(s.x, s.y, strict=True)) for s in result.drawing.series}
    points = sum(map(len, expected.values()))
    check(case, "every complete row is one point of its own series, unchanged", drawn == expected,
          {"series": len(expected), "points": points, "rows": len(rows)})  # fmt: skip
    missing = len(rows) - points
    told = [i.message for i in result.issues]
    check(case, "rows left out are reported",
          told == ([f"{missing} row(s) are not drawn: they lack a value on one of the axes"]
                   if missing else []), told)  # fmt: skip
    if kind is GraphType.LINE:
        check(case, "each series is one unbroken line",
              all(s.runs == ((0, len(s.x)),) for s in result.drawing.series))  # fmt: skip
        pooled = graphs.spec_from_dataset(session, vid, ids[x], ids[y], kind)
        refused = [i.code for i in graphs.resolve(session, pooled).result.errors]
        check(case, "refused without the series column", refused == ["repeated_position"], refused)
    exported(case, session, graphs, spec, warnings=len(told))


def linked(session, graphs, tmp: Path) -> None:
    analyses, experiments = services.create_analysis_service(), services.create_experiment_service()
    tables = sources(tmp)
    for name, x_at, y_at in (("concrete", 0, -1), ("sleep", 0, 1)):
        path, header, rows, unit = tables[name]
        x_name, y_name = header[x_at], header[y_at]
        version = import_numbers(session, path, name)
        ids = {c.name: c.column_id for c in version.columns}
        assert version.columns[0].role is ColumnRole.EXPERIMENTAL_UNIT_ID
        proposal = experiments.propose_measured_variables_design(
            session, version.dataset_version_id, ids["row_id"], name=name, unit_type=unit
        )
        design = dataclasses.replace(proposal.design, independence_confirmed=True)
        mapping = DatasetMapping(
            version.dataset_version_id, ids["row_id"], (), (ids[x_name], ids[y_name])
        )
        info = experiments.create_experiment(session, design, mapping)
        x = np.array([float(r[x_at]) for r in rows])
        y = np.array([float(r[y_at]) for r in rows])
        target = (session, info.experiment_id, version.dataset_version_id)
        if name == "concrete":
            plan = analyses.plan_linear_regression(*target, ids[y_name], [ids[x_name]])
        else:
            plan = analyses.plan_correlation(*target, ids[x_name], ids[y_name])
        run = analyses.run(session, plan)
        assert run.result is not None, run.execution.message
        spec = graphs.spec_from_analysis(session, run.analysis_id, 1, GraphType.SCATTER)
        drawing = graphs.resolve(session, spec).result.drawing
        [series] = drawing.series
        check(name, "every row is one point, unchanged",
              series.x == tuple(x) and series.y == tuple(y), {"points": len(x)})  # fmt: skip
        if name == "concrete":
            fit = stats.linregress(x, y)
            at, n = np.array(drawing.fit.x), len(x)
            mean = fit.intercept + fit.slope * at
            s = math.sqrt(((y - fit.intercept - fit.slope * x) ** 2).sum() / (n - 2))
            spread = np.sqrt(1 / n + (at - x.mean()) ** 2 / ((x - x.mean()) ** 2).sum())
            half = stats.t.ppf(0.975, n - 2) * s * spread
            for what, found, reference in (
                ("line", drawing.fit.estimate, mean),
                ("lower band", drawing.fit.lower, mean - half),
                ("upper band", drawing.fit.upper, mean + half),
            ):
                worst = float(np.max(np.abs(np.array(found) / reference - 1)))
                check(name, f"{what} equals the textbook formula", worst <= REL, worst)
            check(name, "drawn over the observed range only", (at[0], at[-1]) == (x.min(), x.max()))
        else:
            r = stats.pearsonr(x, y)
            interval = r.confidence_interval(0.95)
            p = f"{r.pvalue:.2g}"
            text = (
                f"r = {r.statistic:.4g}, 95% CI {interval.low:.4g} to {interval.high:.4g}\n"
                f"p = {p}, n = {len(x)}"
            )
            check(name, "printed correlation equals SciPy's, rounded", drawing.heading == text,
                  {"printed": drawing.heading, "reference": text})  # fmt: skip
        exported(name, session, graphs, spec, warnings=0)


def main() -> int:
    projects, graphs = services.create_project_service(), services.create_graph_service()
    with tempfile.TemporaryDirectory() as folder:
        tmp = Path(folder)
        projects.create_project(tmp / "P", "Graphs")
        with projects.open_project(tmp / "P") as session:
            for case, source, series, x, y, kind in (
                ("penguins", "palmerpenguins/penguins.csv", "species", "bill_length_mm",
                 "bill_depth_mm", GraphType.SCATTER),
                ("orange trees", "orange-tree-growth/Orange.csv", "Tree", "age", "circumference",
                 GraphType.LINE),
                ("sleepstudy", "sleepstudy-lme4/sleepstudy.csv", "Subject", "Days", "Reaction",
                 GraphType.LINE),
            ):  # fmt: skip
                grouped(session, graphs, case, SOURCES / source, series, x, y, kind)
            linked(session, graphs, tmp)
    failed = [c for c in OUT if not c["passed"]]
    report = {"run_on": dt.date.today().isoformat(), "relative_tolerance": REL, "checks": OUT,
              "failed": len(failed)}  # fmt: skip
    RECORD.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    for c in OUT:
        print("ok  " if c["passed"] else "FAIL", c["case"], "|", c["check"], "|", c["detail"])
    print(f"{len(OUT) - len(failed)} of {len(OUT)} checks agree")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
