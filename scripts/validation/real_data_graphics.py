"""Real-data check of graphs and figures (P5): what is drawn is compared with R.

Uses the local validation project (git-ignored; run ``real_data_survey.py`` first). For each
dataset the numbers handed to the renderer are compared with R called directly on the source
file: quartiles with ``quantile(type = 7)``, whiskers with the 1.5 IQR rule, and group
intervals with ``t.test``. R is an independent implementation for the box statistics, which
PyR calculates in Python; the intervals come from R in both cases, by a different R function.
A two-panel PlantGrowth figure is then exported and its files checked.

    uv run python scripts/validation/real_data_graphics.py
"""

from __future__ import annotations

import datetime as dt
import json
import shutil
import subprocess
from pathlib import Path

from pyr_stateplot.bootstrap import services
from pyr_stateplot.domain.graph import GraphType
from pyr_stateplot.domain.graphics import ExportFormat

REPO = Path(__file__).resolve().parents[2]
WORK = REPO / "validation_data"
PROJECT_ROOT = WORK / "projects" / "Real-data validation"
RECORD = REPO / "docs" / "research" / "real_data_validation" / "graphics.json"
TOLERANCE = 1e-12  # relative; fixed before the first comparison

# dataset name, source file, group column, value column
CASES = (
    ("PlantGrowth (R datasets)", "r-plantgrowth/PlantGrowth.csv", "group", "weight"),
    ("InsectSprays (R datasets)", "r-insectsprays/InsectSprays.csv", "spray", "count"),
)
R_CODE = """
args <- commandArgs(trailingOnly = TRUE)
d <- utils::read.csv(args[[1]], check.names = FALSE)
out <- lapply(split(d[[args[[3]]]], as.character(d[[args[[2]]]])), function(v) {
  q <- unname(stats::quantile(v, c(0.25, 0.5, 0.75), type = 7))
  inside <- v[v >= q[1] - 1.5 * (q[3] - q[1]) & v <= q[3] + 1.5 * (q[3] - q[1])]
  ci <- if (stats::sd(v) > 0) as.numeric(stats::t.test(v)$conf.int) else c(NA, NA)
  list(n = length(v), q1 = q[1], median = q[2], q3 = q[3], low = min(inside),
       high = max(inside), mean = mean(v), ci_lower = ci[1], ci_upper = ci[2])
})
cat(jsonlite::toJSON(out, auto_unbox = TRUE, digits = I(17), na = "null"))
"""


def r_reference(path: Path, group: str, value: str) -> dict:
    rscript = shutil.which("Rscript")
    if rscript is None:
        raise SystemExit("Rscript not on PATH")
    done = subprocess.run(  # noqa: S603 (argument list, no shell)
        [rscript, "--vanilla", "-e", R_CODE, str(path), group, value],
        check=True, capture_output=True, text=True,
    )  # fmt: skip
    return json.loads(done.stdout)


def difference(found: float, expected: float) -> float:
    return abs(found - expected) / max(abs(expected), 1e-300) if found != expected else 0.0


def main() -> int:
    projects = services.create_project_service()
    if projects.inspect_project(PROJECT_ROOT).pending_migrations:
        projects.migrate_project(PROJECT_ROOT)
    session = projects.open_project(PROJECT_ROOT)
    graphs = services.create_graph_service()
    figures = services.create_figure_service(graphs)
    analyses = services.create_analysis_service()
    report: dict = {"run_on": dt.date.today().isoformat(), "tolerance": TOLERANCE, "cases": []}
    failures = []
    try:
        versions = {
            v.dataset_name: v for v in services.create_dataset_service().list_datasets(session)
        }
        for name, source, group, value in CASES:
            version = versions[name]
            columns = {c.name: c.column_id for c in version.columns}
            reference = r_reference(WORK / "sources" / source, group, value)
            spec = graphs.spec_from_dataset(
                session, version.dataset_version_id, columns[group], columns[value], GraphType.BOX
            )
            resolved = graphs.resolve(session, spec)
            largest = 0.0
            for g in resolved.result.drawing.groups:
                r = reference[g.level]
                pairs = [
                    (len(g.values), r["n"]), (g.box.q1, r["q1"]), (g.box.median, r["median"]),
                    (g.box.q3, r["q3"]), (g.box.whisker_low, r["low"]),
                    (g.box.whisker_high, r["high"]),
                ]  # fmt: skip
                largest = max(largest, *(difference(a, b) for a, b in pairs))
            case = {
                "dataset": name,
                "groups": len(resolved.result.drawing.groups),
                "observations_drawn": sum(len(g.values) for g in resolved.result.drawing.groups),
                "observations_in_dataset": version.row_count,
                "warnings": [i.message for i in resolved.result.issues],
                "box_largest_relative_difference": largest,
            }
            if largest > TOLERANCE or case["observations_drawn"] != version.row_count:
                failures.append(name)
            report["cases"].append(case)

        # PlantGrowth: stored Welch result, group intervals and the two-panel figure.
        version = versions["PlantGrowth (R datasets)"]
        run = [
            r
            for r in analyses.list_runs(session)
            if r.configuration.dataset_version_id == version.dataset_version_id
            and r.configuration.welch
            and r.result is not None
            and r.result.group_summaries[0].ci_lower is not None
        ][-1]
        reference = r_reference(WORK / "sources" / CASES[0][1], "group", "weight")
        existing = {g.name: g for g in graphs.list(session)}
        saved = {}
        for label, kind in (("raw", GraphType.STRIP), ("means", GraphType.MEAN_CI)):
            spec = graphs.spec_from_analysis(session, run.analysis_id, run.revision, kind)
            name = f"PlantGrowth {label}"
            old = existing.get(name)
            saved[label] = old
            if old is None or old.spec != spec:
                saved[label] = graphs.save(session, name, spec, old.graph_id if old else None)
        resolved = graphs.resolve(session, saved["means"].spec)
        drawing = resolved.result.drawing
        largest = max(
            difference(a, b)
            for g in drawing.groups
            for a, b in (
                (g.centre, reference[g.level]["mean"]),
                (g.lower, reference[g.level]["ci_lower"]),
                (g.upper, reference[g.level]["ci_upper"]),
            )
        )
        if largest > TOLERANCE:
            failures.append("PlantGrowth intervals")
        name = "PlantGrowth two-panel"
        figure = next((f for f in figures.list(session) if f.name == name), None)
        if figure is None:
            figure = figures.create_two_panel(
                session, name, saved["raw"].graph_id, saved["means"].graph_id,
                title="Plant weight by treatment",
            )  # fmt: skip
        records = figures.export(session, figure.figure_id, list(ExportFormat), dpi=300)
        report["plantgrowth_figure"] = {
            "analysis_revision": run.revision,
            "result_id": run.result_id,
            "interval_largest_relative_difference": largest,
            "annotations": [drawing.heading, *(b.text for b in drawing.brackets)],
            "warnings": [i.message for i in resolved.result.issues],
            "notes": list(resolved.result.notes),
            "legend": figures.resolve(session, figure.page, figure.objects).legend,
            "exports": [
                {"format": str(r.format), "size_bytes": r.size_bytes, "width_mm": r.width_mm,
                 "height_mm": r.height_mm, "dpi": r.dpi}
                for r in records
            ],
            "renderer": records[0].renderer,
        }  # fmt: skip
    finally:
        session.close()
    report["failures"] = failures
    RECORD.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
