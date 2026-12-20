"""Real-data check of correlation and linear regression (M5 slice 4, ADR-023).

Reads local sources already approved for the survey (no download) and works in a temporary
project that is deleted afterwards. Three sources have no table with one row per unit and an
identifier, so this script first writes one in the temporary folder; no value is changed:

* UCI concrete compressive strength (1,030 rows): a row number is added as the identifier.
  Regressions of strength on cement, and on all eight ingredient and age variables.
* UCI red wine quality (1,599 rows): a row number is added. Pearson: alcohol and density;
  Spearman: alcohol and the quality score (heavily tied, so the t approximation).
* Student's sleep data (10 patients): the two drugs' values put side by side. Pearson and
  Spearman (n = 10 without ties, so AS 89).
* Orange trees (5 trees): trunk circumference at 118 and at 1,582 days side by side.
  Spearman with ties, exact.

The concrete and wine rows are not known to be independent (the concrete table holds mixtures
tested at several ages, and both hold repeated rows), so their p-values exercise the method
and are not scientific findings. No published analysis of these exact models was available:
agreement is with independent implementations, not a reproduction of a published result.

References: SciPy ``pearsonr``, ``spearmanr`` and ``shapiro``; every ordering of the ranks
for the exact p-value and the counted null distribution for AS 89; for regression NumPy SVD
least squares with textbook formulas, the hat matrix from a QR decomposition, and refits
without each unit for studentized residuals and Cook's distance.

    uv run python scripts/validation/real_data_variables.py
"""

from __future__ import annotations

import csv
import dataclasses
import datetime as dt
import itertools
import json
import math
import sys
import tempfile
from pathlib import Path

import numpy as np
from scipy import stats

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))  # for tests.*

from tests.integration.test_r_correlation import _null_cumulative  # noqa: E402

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
RECORD = REPO / "docs" / "research" / "real_data_validation" / "variables.json"
REL = 1e-8  # declared before the run
P_REL = 1e-6  # declared before the run: p-values far in the tail lose digits
DELETED_REL = 1e-7  # declared before the run: leave-one-out quantities
SW_W, SW_P = 1e-6, 1e-4  # relative; p is compared absolutely when it underflows
AS89_ABS = 0.0012  # ADR-023: the recorded error of the series at n = 10


def table(path: Path, header: list[str], rows: list[list]) -> Path:
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(header)
        writer.writerows(rows)
    return path


def sources(tmp: Path) -> dict[str, tuple[Path, list[str], list[list[str]], str]]:
    """name -> (table written, variable names, rows of text values, unit type)."""
    out = {}
    concrete = SOURCES / "uci-concrete-strength" / "uci_data.csv"
    with concrete.open(newline="", encoding="utf-8-sig") as f:
        header, *rows = csv.reader(f)
    out["concrete"] = ([h.strip() for h in header], rows, "mixture row")
    wine = SOURCES / "uci-wine-quality" / "extracted" / "winequality-red.csv"
    with wine.open(newline="", encoding="utf-8-sig") as f:
        header, *rows = csv.reader(f, delimiter=";")
    out["wine"] = (header, rows, "wine")
    with (SOURCES / "r-sleep" / "sleep.csv").open(newline="") as f:
        sleep = {(r["ID"], r["group"]): r["extra"] for r in csv.DictReader(f)}
    people = list(dict.fromkeys(i for i, _ in sleep))
    out["sleep"] = (["drug_1", "drug_2"], [[sleep[i, "1"], sleep[i, "2"]] for i in people],
                    "patient")  # fmt: skip
    with (SOURCES / "orange-tree-growth" / "Orange.csv").open(newline="") as f:
        orange = {(r["Tree"], r["age"]): r["circumference"] for r in csv.DictReader(f)}
    trees = list(dict.fromkeys(t for t, _ in orange))
    out["orange"] = (["mm_at_118_days", "mm_at_1582_days"],
                     [[orange[t, "118"], orange[t, "1582"]] for t in trees], "tree")  # fmt: skip
    return {
        name: (
            table(tmp / f"{name}.csv", ["row_id", *header],
                  [[f"{name}-{i}", *r] for i, r in enumerate(rows, start=1)]),
            header, rows, unit,
        )
        for name, (header, rows, unit) in out.items()
    }  # fmt: skip


def import_numbers(session, source: Path, name: str):
    """Import with ``row_id`` as the unit identifier and every other column as decimal: the
    type suggested from the first rows can be a whole number where later rows are not."""
    datasets = services.create_dataset_service()
    preview = datasets.preview_import(session, source, ImportOptions(SourceFormat.DELIMITED))
    columns = tuple(
        dataclasses.replace(spec, role=ColumnRole.EXPERIMENTAL_UNIT_ID, data_type=DataType.STRING)
        if spec.name == "row_id"
        else dataclasses.replace(spec, role=None, data_type=DataType.FLOAT64)
        for spec in preview.suggested_specs()
    )
    request = ImportRequest(source, preview.options, columns, name, None, preview.sha256)
    return datasets.import_dataset(session, request)


def spearman_reference(x, y) -> tuple[float, float, float]:
    """(rho, p, absolute tolerance for p or 0 for the relative one)."""
    n, rho = len(x), float(stats.spearmanr(x, y).statistic)
    rx, ry = stats.rankdata(x), stats.rankdata(y)
    if n <= 9:
        dx, dy = [int(v) for v in 2 * rx], [int(v) for v in 2 * ry]
        centre = n * (n + 1) ** 2
        observed = abs(sum(a * b for a, b in zip(dx, dy, strict=True)) - centre)
        count = sum(
            abs(sum(a * b for a, b in zip(dx, p, strict=True)) - centre) >= observed
            for p in itertools.permutations(dy)
        )
        return rho, count / math.factorial(n), 0.0
    if len(set(x)) == len(set(y)) == n:
        d = round(float(((rx - ry) ** 2).sum()))
        lower = min(d, (n**3 - n) // 3 - d)
        return rho, min(1.0, 2 * int(_null_cumulative(n)[lower]) / math.factorial(n)), AS89_ABS
    t = abs(rho) * math.sqrt((n - 2) / (1 - rho * rho))
    return rho, float(2 * stats.t.sf(t, n - 2)), 0.0


def fit(x: np.ndarray, y: np.ndarray):
    """Least squares by SVD on centred, scaled predictors: (intercept and slopes, residuals,
    diagonal of the inverse cross-product matrix)."""
    mean, sd = x.mean(axis=0), x.std(axis=0)
    z = (x - mean) / sd
    g = np.linalg.lstsq(z, y - y.mean(), rcond=None)[0]
    inverse = np.linalg.inv(z.T @ z) / np.outer(sd, sd)
    b = np.array([y.mean() - mean @ (g / sd), *(g / sd)])
    diagonal = np.array([1 / len(y) + mean @ inverse @ mean, *np.diag(inverse)])
    return b, (y - y.mean()) - z @ g, diagonal


def regression_reference(x: np.ndarray, y: np.ndarray, alpha: float) -> dict:
    n, p = x.shape
    df = n - p - 1
    b, e, diagonal = fit(x, y)
    rss, tss = float(e @ e), float(((y - y.mean()) ** 2).sum())
    se = np.sqrt(rss / df * diagonal)
    margin = stats.t.ppf(1 - alpha / 2, df) * se
    f = ((tss - rss) / p) / (rss / df)
    q = np.linalg.qr(np.column_stack([np.ones(n), (x - x.mean(axis=0)) / x.std(axis=0)]))[0]
    leverage = (q**2).sum(axis=1)
    studentized, cook = np.empty(n), np.empty(n)
    for i in range(n):
        keep = np.arange(n) != i
        bi, ei, _ = fit(x[keep], y[keep])
        studentized[i] = abs(e[i]) / math.sqrt(ei @ ei / (df - 1) * (1 - leverage[i]))
        moved = (b[0] - bi[0]) + x @ (b[1:] - bi[1:])
        cook[i] = moved @ moved / ((p + 1) * rss / df)
    vif = np.diag(np.linalg.inv(np.corrcoef(x, rowvar=False))) if p > 1 else [None]
    return {
        "b": b, "se": se, "t": b / se, "p": 2 * stats.t.sf(abs(b / se), df),
        "low": b - margin, "high": b + margin, "vif": [None, *vif], "df": df,
        "r2": 1 - rss / tss, "adjusted": 1 - (rss / df) / (tss / (n - 1)),
        "s": math.sqrt(rss / df), "f": f, "f_p": float(stats.f.sf(f, p, df)),
        "influence": [studentized, leverage, cook], "shapiro": stats.shapiro(e),
    }  # fmt: skip


class Checks:
    def __init__(self) -> None:
        self.records: dict[str, dict] = {}

    def add(self, name: str, app, independent, *, rel: float = 0.0, absolute: float = 0.0):
        if isinstance(app, float) and not isinstance(independent, str):
            independent = float(independent)
            agrees = math.isclose(app, independent, rel_tol=rel, abs_tol=absolute or 1e-300)
        else:
            agrees = app == independent
        self.records[name] = {
            "app": app, "independent": independent, "relative_tolerance": rel,
            "absolute_tolerance": absolute, "agrees": agrees,
        }  # fmt: skip


def check_correlation(checks: Checks, label: str, run, x, y) -> None:
    r = run.result
    if r.estimate.name == "r":
        ref = stats.pearsonr(x, y)
        ci = ref.confidence_interval(1 - run.configuration.alpha)
        checks.add(f"{label} r", r.estimate.value, ref.statistic, rel=REL)
        checks.add(f"{label} p", r.test.p_value, ref.pvalue, rel=P_REL)
        checks.add(f"{label} CI lower", r.estimate.ci_lower, ci.low, rel=REL)
        checks.add(f"{label} CI upper", r.estimate.ci_upper, ci.high, rel=REL)
        for d, values in zip(r.diagnostics, (x, y), strict=True):
            w = stats.shapiro(values)
            checks.add(f"{label} {d.label} W", d.statistic, w.statistic, rel=SW_W)
            checks.add(f"{label} {d.label} p", d.p_value, w.pvalue, rel=SW_P, absolute=1e-15)
    else:
        rho, p, absolute = spearman_reference(x, y)
        checks.add(f"{label} rho", r.estimate.value, rho, rel=REL)
        checks.add(f"{label} p", r.test.p_value, p, rel=P_REL, absolute=absolute)


def check_regression(checks: Checks, label: str, run, x, y) -> None:
    r, ref = run.result, regression_reference(x, y, run.configuration.alpha)
    for i, c in enumerate(r.coefficients):
        at = f"{label} {c.term}"
        checks.add(f"{at} estimate", c.estimate, ref["b"][i], rel=REL)
        checks.add(f"{at} SE", c.standard_error, ref["se"][i], rel=REL)
        checks.add(f"{at} t", c.t, ref["t"][i], rel=REL)
        checks.add(f"{at} p", c.p_value, ref["p"][i], rel=P_REL)
        checks.add(f"{at} CI lower", c.ci_lower, ref["low"][i], rel=REL)
        checks.add(f"{at} CI upper", c.ci_upper, ref["high"][i], rel=REL)
        checks.add(f"{at} VIF", c.vif, ref["vif"][i], rel=REL)
    checks.add(f"{label} residual df", r.fit.df_residual, ref["df"])
    checks.add(f"{label} R squared", r.fit.r_squared, ref["r2"], rel=REL)
    checks.add(f"{label} adjusted R squared", r.fit.adjusted_r_squared, ref["adjusted"], rel=REL)
    checks.add(f"{label} residual SE", r.fit.residual_standard_error, ref["s"], rel=REL)
    checks.add(f"{label} F", r.fit.f_statistic, ref["f"], rel=REL)
    checks.add(f"{label} F p", r.fit.p_value, ref["f_p"], rel=P_REL)
    for record, values in zip(r.influence, ref["influence"], strict=True):
        checks.add(f"{label} {record.name}", record.value, values.max(), rel=DELETED_REL)
        # tied maxima (repeated rows) may name any of the units that share the value
        i = int(record.unit_id.rsplit("-", 1)[1]) - 1
        checks.add(f"{label} {record.name} unit", float(values[i]), values.max(), rel=DELETED_REL)
    w = ref["shapiro"]
    d = r.diagnostics[0]
    checks.add(f"{label} residual Shapiro W", d.statistic, w.statistic, rel=SW_W)
    checks.add(f"{label} residual Shapiro p", d.p_value, w.pvalue, rel=SW_P, absolute=1e-15)


def main() -> int:
    checks, runs, design_status = Checks(), {}, {}
    projects = services.create_project_service()
    experiments = services.create_experiment_service()
    analyses = services.create_analysis_service()
    with tempfile.TemporaryDirectory() as folder:
        tmp = Path(folder)
        projects.create_project(tmp / "M5 variables", "M5 variables")
        session = projects.open_project(tmp / "M5 variables")
        try:
            for name, (path, header, rows, unit_type) in sources(tmp).items():
                version = import_numbers(session, path, name)
                ids = {c.name: c.column_id for c in version.columns}
                proposal = experiments.propose_measured_variables_design(
                    session, version.dataset_version_id, ids["row_id"], name=name,
                    unit_type=unit_type,
                )  # fmt: skip
                design = dataclasses.replace(proposal.design, independence_confirmed=True)
                mapping = DatasetMapping(
                    version.dataset_version_id, ids["row_id"], (), tuple(ids[h] for h in header)
                )
                info = experiments.create_experiment(session, design, mapping)
                at = (session, info.experiment_id, version.dataset_version_id)
                design_status[name] = str(experiments.validate(*at).validation.status)
                values = {h: np.array([float(r[i]) for r in rows]) for i, h in enumerate(header)}

                def correlate(a, b, method, at=at, ids=ids, values=values, name=name):
                    run = analyses.run(
                        session, analyses.plan_correlation(*at, ids[a], ids[b], method=method)
                    )
                    runs[f"{name} {method}: {a}, {b}"] = run
                    checks.add(f"{name} {method} status", str(run.execution.status), "completed")
                    check_correlation(checks, f"{name} {method}", run, values[a], values[b])

                def regress(label, response, predictors, at=at, ids=ids, values=values):
                    plan = analyses.plan_linear_regression(
                        *at, ids[response], [ids[p] for p in predictors]
                    )
                    run = analyses.run(session, plan)
                    runs[label] = run
                    checks.add(f"{label} status", str(run.execution.status), "completed")
                    x = np.column_stack([values[p] for p in predictors])
                    check_regression(checks, label, run, x, values[response])

                if name == "concrete":
                    regress("concrete: strength on Cement", header[-1], header[:1])
                    regress("concrete: strength on all eight", header[-1], header[:-1])
                elif name == "wine":
                    correlate("alcohol", "density", "pearson")
                    correlate("alcohol", "quality", "spearman")
                    correlate("alcohol", "quality", "pearson")
                else:
                    correlate(*header, "pearson")
                    correlate(*header, "spearman")
            text = analyses.manuscript_text(session, runs["concrete: strength on all eight"])
        finally:
            session.close()
    failures = [name for name, c in checks.records.items() if not c["agrees"]]
    report = {
        "run_at": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
        "tolerances": {"relative": REL, "p_relative": P_REL, "leave_one_out": DELETED_REL,
                       "as89_absolute": AS89_ABS},
        "design_validation": design_status,
        "results": {name: run.result.to_dict() for name, run in runs.items()},
        "draft_text_concrete": text.as_text(),
        "checks": checks.records,
        "failures": failures,
    }  # fmt: skip
    RECORD.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    for name, run in runs.items():
        r = run.result
        if hasattr(r, "fit"):
            print(name, r.fit)
            for c in r.coefficients:
                print("   ", c.term, c.estimate, c.ci_lower, c.ci_upper, c.p_value, c.vif)
            print("   ", [(i.name, i.value, i.unit_id) for i in r.influence])
        else:
            print(name, "n", r.n_units, r.estimate, r.test)
    print(f"{len(checks.records)} checks; failures:", failures)
    for name in failures:
        print("  ", name, checks.records[name])
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
