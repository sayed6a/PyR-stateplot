"""Real-data check of two-way ANOVA (M5 slice 2, ADR-021).

Reads one local source already approved for the survey (no download) and works in a
temporary project that is deleted afterwards:

pbc (survival 3.8.6; Fleming & Harrington 1991): serum albumin by treatment (trt: 1
D-penicillamine, 2 placebo) and sex, in the 312 randomised patients. The 106 patients who
were followed but not randomised have no treatment value; they are left out by a recorded
row filter (``trt`` is missing), never silently. The cells are very unbalanced (137, 139,
21 and 15 patients), so Type II and Type III differ. Both are run through the app (R)
and compared with the independent Python implementation in
``tests/fixtures/two_way_reference.py`` (cell-means hypotheses for Type III, nested NumPy
least squares for Type II, SciPy for p-values, intervals and diagnostics), on the plain CSV.

Albumin was measured at entry, before treatment could act, and sex was not randomised, so
these data exercise the method; they are not an analysis plan, and no published two-way
analysis of these variables was available here. Agreement is with an independent
implementation, not a reproduction of a published result.

    uv run python scripts/validation/real_data_two_way.py
"""

from __future__ import annotations

import csv
import dataclasses
import datetime as dt
import json
import math
import sys
import tempfile
from collections import defaultdict
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))  # for tests.fixtures.two_way_reference

from real_data_designs import import_with_roles  # noqa: E402  (same folder)
from tests.fixtures.two_way_reference import Cells, reference  # noqa: E402

from pyr_stateplot.bootstrap import services  # noqa: E402
from pyr_stateplot.domain.dataset import ColumnRole  # noqa: E402
from pyr_stateplot.domain.experiment import DatasetMapping  # noqa: E402
from pyr_stateplot.domain.operations import ConditionOp, FilterRows, RowCondition  # noqa: E402
from pyr_stateplot.domain.two_way import SumsOfSquares  # noqa: E402

PBC = REPO / "validation_data" / "sources" / "pbc-survival" / "pbc.csv"
RECORD = REPO / "docs" / "research" / "real_data_validation" / "two_way.json"
REL = 1e-9  # declared before the run: relative agreement for SS, F, p, eta and means
ETA_ABS = 1e-7  # declared before the run: partial eta squared interval bounds
SW_W_ABS, SW_P_ABS = 1e-6, 1e-4  # as for the one-way diagnostics


def pbc_cells() -> Cells:
    with PBC.open(newline="") as f:
        rows = [r for r in csv.DictReader(f) if r["trt"] != ""]
    values: dict[tuple[str, str], list[float]] = defaultdict(list)
    for r in rows:
        values[(r["trt"], r["sex"])].append(float(r["albumin"]))
    return Cells(("1", "2"), ("f", "m"), dict(values))


def record(run) -> dict:
    r = run.result
    return {
        "analysis": f"{run.analysis_id}/{run.revision}",
        "status": str(run.execution.status),
        "sums_of_squares": str(r.sums_of_squares),
        "balanced": r.balanced,
        "terms": [t.__dict__ for t in r.terms],
        "residual": r.residual.__dict__,
        "effect_sizes": [e.__dict__ for e in r.effect_sizes],
        "cells": [c.__dict__ for c in r.cell_summaries],
        "warnings": list(r.warnings),
        "diagnostics": [d.__dict__ | {"df": list(d.df)} for d in r.diagnostics],
        "model": r.model,
        "environment": r.environment,
    }


def checks_for(run, cells: Cells, ss: SumsOfSquares) -> dict:
    ref = reference(cells, str(ss))
    r = run.result
    label = f"pbc {ss.value}"
    out: dict = {f"{label} status": (str(run.execution.status), "completed")}
    for t in r.terms:
        e = ref["terms"][t.term]
        out |= {
            f"{label} {t.term} df": (t.df, e["df"]),
            f"{label} {t.term} SS": (t.sum_sq, e["sum_sq"]),
            f"{label} {t.term} F": (t.f, e["f"]),
            f"{label} {t.term} p": (t.p_value, e["p"]),
            f"{label} {t.term} partial eta squared": (r.effect(t.term).value, e["eta"]),
            f"{label} {t.term} eta CI lower": (r.effect(t.term).ci_lower, e["eta_ci"][0]),
            f"{label} {t.term} eta CI upper": (r.effect(t.term).ci_upper, e["eta_ci"][1]),
        }
    df_res, rss, _ = ref["residual"]
    out |= {
        f"{label} residual df": (r.residual.df, df_res),
        f"{label} residual SS": (r.residual.sum_sq, rss),
    }
    return out


def main() -> int:
    report: dict = {
        "run_at": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
        "tolerances": {"relative": REL, "eta_interval_absolute": ETA_ABS,
                       "shapiro_w_absolute": SW_W_ABS, "shapiro_p_absolute": SW_P_ABS},
    }  # fmt: skip
    projects = services.create_project_service()
    datasets = services.create_dataset_service()
    experiments = services.create_experiment_service()
    analyses = services.create_analysis_service()
    cells = pbc_cells()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "M5 two-way"
        projects.create_project(root, "M5 two-way")
        session = projects.open_project(root)
        try:
            v1 = import_with_roles(
                session, PBC, "pbc",
                {"id": ColumnRole.EXPERIMENTAL_UNIT_ID, "trt": ColumnRole.GROUP,
                 "sex": ColumnRole.FACTOR, "albumin": ColumnRole.OUTCOME},
                missing=("NA",),
            )  # fmt: skip
            ids = {c.name: c.column_id for c in v1.columns}
            v2 = datasets.transform(
                session,
                FilterRows(
                    v1.dataset_version_id,
                    (RowCondition(ids["trt"], ConditionOp.IS_MISSING),),
                    keep=False,
                    note="Randomised patients only: the 106 followed but not randomised "
                    "patients have no treatment (M5 real-data check of two-way ANOVA)",
                ),
            )
            ids = {c.name: c.column_id for c in v2.columns}
            proposal = experiments.propose_two_factor_design(
                session, v2.dataset_version_id, ids["id"], (ids["trt"], ids["sex"]),
                name="pbc treatment x sex", unit_type="patient",
            )  # fmt: skip
            factors = tuple(
                dataclasses.replace(f, reference_level=ref)
                for f, ref in zip(proposal.design.factors, ("1", "f"), strict=True)
            )
            design = dataclasses.replace(
                proposal.design, factors=factors, independence_confirmed=True
            )
            mapping = DatasetMapping(
                v2.dataset_version_id, ids["id"],
                (("trt", ids["trt"]), ("sex", ids["sex"])), (ids["albumin"],),
            )  # fmt: skip
            info = experiments.create_experiment(session, design, mapping)
            validation = experiments.validate(session, info.experiment_id, v2.dataset_version_id)
            runs = {}
            for ss in SumsOfSquares:
                plan = analyses.plan_two_way_anova(
                    session, info.experiment_id, v2.dataset_version_id, sums_of_squares=ss
                )
                runs[ss] = analyses.run(session, plan)
            report["pbc"] = {
                "rows_before_filter": v1.row_count,
                "rows_after_filter": v2.row_count,
                "design_validation": str(validation.validation.status),
                **{str(ss): record(r) for ss, r in runs.items()},
                "draft_text_type_ii": analyses.manuscript_text(
                    session, runs[SumsOfSquares.TYPE_II]
                ).as_text(),
            }
        finally:
            session.close()

    ref = reference(cells, "type_ii")
    first = runs[SumsOfSquares.TYPE_II].result
    diagnostics = {d.diagnostic_id: d for d in first.diagnostics}
    checks: dict = {
        "pbc rows after filter": (report["pbc"]["rows_after_filter"], cells.n),
        "pbc cell sizes": (
            [c.n for c in first.cell_summaries],
            [len(cells.values[k]) for k in cells.keys],
        ),
        "pbc Brown-Forsythe F": (diagnostics["brown_forsythe"].statistic,
                                 ref["brown_forsythe"][0]),
        "pbc Brown-Forsythe p": (diagnostics["brown_forsythe"].p_value,
                                 ref["brown_forsythe"][1]),
        "pbc cell SD ratio": (diagnostics["cell_sd_ratio"].statistic, ref["sd_ratio"]),
    }  # fmt: skip
    for c, (_key, _n, mean, sd, low, high) in zip(first.cell_summaries, ref["cells"], strict=True):
        checks |= {
            f"pbc mean {c.group}": (c.mean, mean),
            f"pbc SD {c.group}": (c.sd, sd),
            f"pbc CI lower {c.group}": (c.ci_lower, low),
            f"pbc CI upper {c.group}": (c.ci_upper, high),
        }
    for ss, run in runs.items():
        checks |= checks_for(run, cells, ss)
    shapiro = diagnostics["shapiro_wilk_residuals"]
    approximate = {
        "pbc Shapiro-Wilk W": (shapiro.statistic, ref["shapiro"][0], SW_W_ABS),
        "pbc Shapiro-Wilk p": (shapiro.p_value, ref["shapiro"][1], SW_P_ABS),
    }

    def agrees(name: str, app, independent) -> bool:
        if isinstance(app, float) and isinstance(independent, float):
            if "eta CI" in name:
                return abs(app - independent) <= ETA_ABS
            return math.isclose(app, independent, rel_tol=REL, abs_tol=1e-15)
        return app == independent

    failures = [name for name, (a, b) in checks.items() if not agrees(name, a, b)]
    failures += [name for name, (a, b, tol) in approximate.items() if abs(a - b) > tol]
    report["checks"] = {name: {"app": a, "independent": b} for name, (a, b) in checks.items()}
    report["checks"] |= {
        name: {"app": a, "independent": b, "absolute_tolerance": tol}
        for name, (a, b, tol) in approximate.items()
    }
    report["failures"] = failures
    RECORD.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(report["checks"], indent=2, ensure_ascii=False))
    print(f"{len(report['checks'])} checks; failures:", failures)
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
