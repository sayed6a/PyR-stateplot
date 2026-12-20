"""Real-data check of descriptive statistics (M5 slice 5, ADR-024).

Reads local sources already approved for the survey (no download) and works in a temporary
project that is deleted afterwards. Where a table has no unit identifier, a row number is
added; no value is changed.

* palmerpenguins (344 rows, real missing values): body mass by species, and the four body
  measurements as measured variables. The rows are not known to be 344 different birds, so
  the intervals exercise the method and are not scientific findings.
* PlantGrowth (30 plants): weight by group.
* Student's sleep data (10 patients): both drugs and the within-patient differences; the mean
  difference is also compared with the figure printed in Student (1908), and the SD with the
  printed one (which divides by n, so it is converted).

References: NumPy (mean, ddof = 1 SD, linear quantiles) and SciPy (t interval), on the source
file read independently with the csv module. Tolerances are declared below, before the run.

    uv run python scripts/validation/real_data_descriptives.py
"""

from __future__ import annotations

import csv
import dataclasses
import datetime as dt
import json
import math
import sys
import tempfile
from pathlib import Path

import numpy as np
from scipy import stats

REPO = Path(__file__).resolve().parents[2]

from pyr_stateplot.bootstrap import services  # noqa: E402
from pyr_stateplot.domain.dataset import (  # noqa: E402
    ColumnRole,
    DataType,
    ImportOptions,
    ImportRequest,
    SourceFormat,
)
from pyr_stateplot.domain.experiment import DatasetMapping  # noqa: E402

SOURCES = REPO / "validation_data" / "sources"
RECORD = REPO / "docs" / "research" / "real_data_validation" / "descriptives.json"
REL = 1e-10  # declared before the run
PRINTED = 0.005  # half a unit in the second printed decimal (declared before the run)
STUDENT_1908 = {"mean": 1.58, "sd_n": 1.17}  # as in real_data_comparisons.py
MEASURES = ["bill_length_mm", "bill_depth_mm", "flipper_length_mm", "body_mass_g"]


def read(*parts: str) -> list[dict[str, str]]:
    with SOURCES.joinpath(*parts).open(newline="", encoding="utf-8-sig") as handle:
        return list(csv.DictReader(handle))


def write(path: Path, header: list[str], rows: list[list[str]]) -> Path:
    with path.open("w", newline="", encoding="utf-8") as handle:
        csv.writer(handle).writerows([header, *rows])
    return path


def load(session, source: Path, numbers: set[str]):
    datasets = services.create_dataset_service()
    options = ImportOptions(SourceFormat.DELIMITED)
    preview = datasets.preview_import(session, source, options)
    specs = tuple(
        dataclasses.replace(
            s,
            role=ColumnRole.EXPERIMENTAL_UNIT_ID if s.name == "unit" else None,
            data_type=DataType.FLOAT64 if s.name in numbers else DataType.STRING,
        )
        for s in preview.suggested_specs()
    )
    request = ImportRequest(source, preview.options, specs, source.stem, None, preview.sha256)
    version = datasets.import_dataset(session, request)
    return version.dataset_version_id, {c.name: c.column_id for c in version.columns}


class Checks:
    def __init__(self) -> None:
        self.records: dict[str, dict] = {}

    def add(self, name: str, app, reference, rel: float = 0.0, absolute: float = 0.0) -> None:
        if isinstance(app, float):
            reference = float(reference)
            agrees = math.isclose(app, reference, rel_tol=rel, abs_tol=absolute)
        else:
            agrees = app == reference
        self.records[name] = {"app": app, "reference": reference, "relative_tolerance": rel,
                              "absolute_tolerance": absolute, "agrees": agrees}  # fmt: skip

    def series(self, where: str, found, values: list[float | None]) -> None:
        x = np.array([v for v in values if v is not None])
        n, at = len(x), f"{where} {found.label}"
        self.add(f"{at} n", found.n, n)
        self.add(f"{at} missing", found.missing, len(values) - n)
        sd = x.std(ddof=1)
        low, high = stats.t.interval(0.95, n - 1, loc=x.mean(), scale=sd / math.sqrt(n))
        expected = {"mean": x.mean(), "sd": sd, "median": np.quantile(x, 0.5),
                    "q1": np.quantile(x, 0.25), "q3": np.quantile(x, 0.75),
                    "ci_lower": low, "ci_upper": high}  # fmt: skip
        for name, value in expected.items():
            self.add(f"{at} {name}", getattr(found, name), value, rel=REL)
        self.add(f"{at} minimum", found.minimum, x.min())
        self.add(f"{at} maximum", found.maximum, x.max())


def number(text: str) -> float | None:
    return None if text in ("NA", "") else float(text)


def main() -> int:
    checks, runs, texts = Checks(), {}, {}
    experiments = services.create_experiment_service()
    analyses = services.create_analysis_service()
    projects = services.create_project_service()

    def describe(session, name, proposal, mapping):
        design = dataclasses.replace(proposal.design, independence_confirmed=True)
        info = experiments.create_experiment(session, design, mapping)
        at = (session, info.experiment_id, mapping.dataset_version_id)
        run = analyses.run(session, analyses.plan_descriptives(*at))
        checks.add(f"{name} status", str(run.execution.status), "completed")
        runs[name] = run
        texts[name] = analyses.manuscript_text(session, run).as_text()
        return run.result.series

    def grouped(session, tmp, name, rows, group, outcome, unit_type):
        source = write(tmp / f"{name}.csv", ["unit", group, outcome],
                       [[f"{name}-{i}", r[group], "" if r[outcome] == "NA" else r[outcome]]
                        for i, r in enumerate(rows, start=1)])  # fmt: skip
        version, ids = load(session, source, {outcome})
        proposal = experiments.propose_design(
            session, version, ids["unit"], ids[group], name=name, unit_type=unit_type
        )
        mapping = DatasetMapping(version, ids["unit"], ((group, ids[group]),), (ids[outcome],))
        for found in describe(session, name, proposal, mapping):
            values = [number(r[outcome]) for r in rows if r[group] == found.label]
            checks.series(name, found, values)

    with tempfile.TemporaryDirectory() as folder:
        tmp = Path(folder)
        projects.create_project(tmp / "M5 descriptives", "M5 descriptives")
        with projects.open_project(tmp / "M5 descriptives") as session:
            penguins = read("palmerpenguins", "penguins.csv")
            grouped(session, tmp, "penguins", penguins, "species", "body_mass_g", "penguin row")
            plants = read("r-plantgrowth", "PlantGrowth.csv")
            grouped(session, tmp, "PlantGrowth", plants, "group", "weight", "plant")

            rows = [[f"p{i}", *("" if r[m] == "NA" else r[m] for m in MEASURES)]
                    for i, r in enumerate(penguins, start=1)]  # fmt: skip
            source = write(tmp / "measures.csv", ["unit", *MEASURES], rows)
            version, ids = load(session, source, set(MEASURES))
            proposal = experiments.propose_measured_variables_design(
                session, version, ids["unit"], name="penguin measures", unit_type="penguin row"
            )
            mapping = DatasetMapping(version, ids["unit"], (), tuple(ids[m] for m in MEASURES))
            for found in describe(session, "penguin measures", proposal, mapping):
                checks.series("penguin measures", found, [number(r[found.label]) for r in penguins])

            sleep = read("r-sleep", "sleep.csv")
            source = write(tmp / "sleep.csv", ["unit", "drug", "extra"],
                           [[r["ID"], r["group"], r["extra"]] for r in sleep])  # fmt: skip
            version, ids = load(session, source, {"extra"})
            proposal = experiments.propose_paired_design(
                session, version, ids["unit"], ids["drug"], name="sleep", unit_type="patient",
                expected_levels=["1", "2"], reference_level="1",
            )  # fmt: skip
            mapping = DatasetMapping(
                version, ids["unit"], (("drug", ids["drug"]),), (ids["extra"],)
            )
            values = {(r["ID"], r["group"]): float(r["extra"]) for r in sleep}
            people = list(dict.fromkeys(r["ID"] for r in sleep))
            one, two = ([values[p, g] for p in people] for g in ("1", "2"))
            series = describe(session, "sleep", proposal, mapping)
            gaps = [b - a for a, b in zip(one, two, strict=True)]
            for found, expected in zip(series, (one, two, gaps), strict=True):
                checks.series("sleep", found, expected)
            difference = series[2]
            checks.add("Student (1908) mean difference", difference.mean, STUDENT_1908["mean"],
                       absolute=PRINTED)  # fmt: skip
            checks.add("Student (1908) SD of the differences (divisor n)",
                       difference.sd * math.sqrt((difference.n - 1) / difference.n),
                       STUDENT_1908["sd_n"], absolute=PRINTED)  # fmt: skip
    failures = [name for name, c in checks.records.items() if not c["agrees"]]
    report = {
        "run_at": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
        "tolerances": {"relative": REL, "printed_absolute": PRINTED},
        "results": {name: run.result.to_dict() for name, run in runs.items()},
        "draft_texts": texts,
        "checks": checks.records,
        "failures": failures,
    }
    RECORD.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    for name, run in runs.items():
        print(name, run.result.independent_units)
        for s in run.result.series:
            print("  ", s.label, s.n, s.missing, s.mean, s.sd, s.ci_lower, s.ci_upper, s.median)
    print(texts["penguins"], "\n")
    print(texts["sleep"], "\n")
    print(f"{len(checks.records)} checks; failures:", failures)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
