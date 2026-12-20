"""Functional smoke test of a frozen build (M0; every method, reports and archives since M9).

Runs the reference workflow through the application services inside a PyInstaller build: import,
declared designs, one analysis with each R script (and Dunnett, which needs mvtnorm), graphs in
every format, a figure with a shape, a report, and an archive that is opened again. It proves
that the bundled files work when frozen. It does not replace the test suite.

    frozen-smoke <empty folder> <reference CSV> <expected JSON> <results JSON>

The results file holds every stored number. The same script run from the checkout must write an
identical file. R is found as in the application. Exit status 0 when every check passes.
"""

import dataclasses
import json
import math
import sys
from pathlib import Path

from tests.fixtures.demo import create_reference_project, import_csv

from pyr_stateplot.bootstrap import services
from pyr_stateplot.domain.analysis import AnalysisMethod, ExecutionStatus
from pyr_stateplot.domain.experiment import DatasetMapping
from pyr_stateplot.domain.figure import FigureObject, ObjectType
from pyr_stateplot.domain.graph import GraphType, linked_types
from pyr_stateplot.domain.graphics import ExportFormat
from pyr_stateplot.infrastructure.statistics.r_engine import R_SCRIPTS
from pyr_stateplot.shared.ids import new_id

TWO_GROUPS = "unit_id,group,response\n" + "".join(
    f"{g}{i},{g},{10 + 3 * (g == 'trt') + (i * 7 % 5) / 2}\n" for g in ("ctrl", "trt")
    for i in range(8)
)  # fmt: skip
CROSSED = "unit_id,drug,light,response\n" + "".join(
    f"{d}-{li}-{i},{d},{li},{5 + 2 * (d == 'a') + (li == 'dark') + (i * 3 % 4) / 4}\n"
    for d in ("a", "none") for li in ("light", "dark") for i in range(4)
)  # fmt: skip
PLOTS = "unit_id,x,y\n" + "".join(
    f"P{i},{i / 2},{2 + i * 0.7 + (i * 5 % 7) / 5}\n" for i in range(12)
)


def declare(session, folder: Path, name: str, text: str, factors=()):
    """Import a small table and declare its design. Returns the links and the column IDs."""
    source = folder / f"{name}.csv"
    source.write_text(text, encoding="utf-8")
    version = import_csv(session, source, name)
    ids = {c.name: c.column_id for c in version.columns}
    experiments = services.create_experiment_service()
    start = (session, version.dataset_version_id, ids["unit_id"])
    if len(factors) == 2:
        columns = (ids[factors[0]], ids[factors[1]])
        proposal = experiments.propose_two_factor_design(*start, columns, name=name)
    elif factors:
        proposal = experiments.propose_design(*start, ids[factors[0]], name=name)
    else:
        proposal = experiments.propose_measured_variables_design(*start, name=name)
    outcomes = (ids["response"],) if factors else (ids["x"], ids["y"])
    info = experiments.create_experiment(
        session,
        dataclasses.replace(proposal.design, independence_confirmed=True),
        DatasetMapping(
            version.dataset_version_id, ids["unit_id"], tuple((f, ids[f]) for f in factors),
            outcomes,
        ),
    )  # fmt: skip
    return (session, info.experiment_id, version.dataset_version_id), ids


def main(argv: list[str]) -> int:
    folder, source, expected_file, results_file = (Path(a).resolve() for a in argv)
    expected = json.loads(expected_file.read_text(encoding="utf-8"))["anova"]
    failures: list[str] = []

    def check(name: str, ok: bool, detail: object = "") -> None:
        print(f"[{'OK' if ok else 'FAIL':4}] {name} {detail}")
        if not ok:
            failures.append(name)

    print(f"frozen: {getattr(sys, 'frozen', False)}  python: {sys.version.split()[0]}")
    folder.mkdir(parents=True, exist_ok=True)
    root = folder / "Project"
    made = create_reference_project(root, source)
    check("project, import and design", bool(made["experiment_id"]))

    projects, analyses = services.create_project_service(), services.create_analysis_service()
    graphs = services.create_graph_service()
    figures = services.create_figure_service(graphs)
    reports = services.create_report_service(
        graphs, figures, analyses, services.create_dataset_service()
    )
    results: dict[str, object] = {}
    with projects.open_project(root) as session:
        reference = (session, made["experiment_id"], made["dataset_version_id"])
        two, _ = declare(session, folder, "Two groups", TWO_GROUPS, ("group",))
        crossed, _ = declare(session, folder, "Crossed", CROSSED, ("drug", "light"))
        plots, ids = declare(session, folder, "Plots", PLOTS)
        plans = {
            "one-way ANOVA": analyses.plan_one_way_anova(*reference, variance_model="equal"),
            "Dunnett": analyses.plan_one_way_anova(
                *reference, variance_model="equal", posthoc="dunnett"
            ),
            "Kruskal-Wallis": analyses.plan_kruskal_wallis(*reference),
            "descriptives": analyses.plan_descriptives(*reference),
            "Welch t": analyses.plan_comparison(*two, method=AnalysisMethod.WELCH_T),
            "two-way ANOVA": analyses.plan_two_way_anova(*crossed),
            "correlation": analyses.plan_correlation(*plots, ids["x"], ids["y"]),
            "regression": analyses.plan_linear_regression(*plots, ids["y"], [ids["x"]]),
        }
        runs, scripts = {}, set()
        for name, plan in plans.items():
            if not plan.ready:
                check(name, False, plan.issues)
                continue
            run = runs[name] = analyses.run(session, plan)
            execution = run.execution
            good = execution.status in (
                ExecutionStatus.COMPLETED, ExecutionStatus.COMPLETED_WITH_WARNINGS,
            )  # fmt: skip
            check(name, good and run.result is not None, execution.message or "")
            scripts.add(execution.runtime.get("script_sha256"))
            if run.result is not None:
                stored = run.result.to_dict()
                stored.pop("environment", None)
                results[name] = stored
        check("every R script was run", len(scripts) == len(R_SCRIPTS), len(scripts))
        runtime = runs["one-way ANOVA"].execution.runtime
        print(f"       R: {runtime.get('version')}  lock: {runtime.get('lock_status')}")
        print(f"       Rscript: {runtime.get('executable')}")
        test = runs["one-way ANOVA"].result.test
        for label, value, wanted, tolerance in (
            ("F statistic", test.statistic, expected["f_statistic"], 1e-10),
            ("p value", test.p_value, expected["p_value"], 1e-12),
            ("df", test.df_denominator, expected["df_within"], 0),
        ):
            check(label, math.isclose(value, wanted, rel_tol=0, abs_tol=tolerance), value)

        def written(label: str, records) -> None:
            for record in records:
                size = (root / record.relative_path).stat().st_size
                check(label, size == record.size_bytes > 0, f"{size} bytes")

        saved = []
        for name, run in runs.items():
            for kind in linked_types(run.configuration)[:1]:
                spec = graphs.spec_from_analysis(session, run.analysis_id, run.revision, kind)
                saved.append(graphs.save(session, name, spec))
                written(
                    f"graph of {name}",
                    graphs.export(
                        session, saved[-1].graph_id, list(ExportFormat), acknowledge_warnings=True
                    ),
                )
        bins = graphs.spec_from_dataset(
            session, made["dataset_version_id"], made["columns"]["response"], "",
            GraphType.HISTOGRAM,
        )  # fmt: skip
        histogram = graphs.save(session, "Histogram", bins)
        written("histogram", graphs.export(session, histogram.graph_id, list(ExportFormat)))
        figure = figures.create_two_panel(
            session, "Figure 1", saved[0].graph_id, saved[1].graph_id, title="Reference"
        )
        arrow = FigureObject(new_id(), ObjectType.ARROW, 10, 80, 30, 5)
        figure = figures.save(
            session, figure.name, figure.page, [*figure.objects, arrow], figure.figure_id
        )
        written(
            "figure with an arrow",
            figures.export(
                session, figure.figure_id, list(ExportFormat), acknowledge_warnings=True
            ),
        )
        for name, run in runs.items():
            report = reports.save(
                session, name, reports.spec_from_analysis(session, run.analysis_id, run.revision)
            )
            written(
                f"report of {name}",
                [reports.export(session, report.report_id, acknowledge_warnings=True)],
            )
        archives = services.create_archive_service()
        archives.export(session, folder / "Project.zip")
    archives.import_archive(folder / "Project.zip", folder / "Copy")
    check("archive opens again", projects.inspect_project(folder / "Copy").ok)
    with projects.open_project(folder / "Copy") as session:
        check("results in the copy", len(analyses.list_runs(session)) == len(runs))

    results_file.write_text(json.dumps(results, indent=1, sort_keys=True), encoding="utf-8")
    print("PASS" if not failures else f"FAILED: {', '.join(failures)}")
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
